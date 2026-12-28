"""Controlled Quant AI Copilot LLM Gateway (SOP 16 Package Q6A, ADR-20).

Security & Governance Red Lines:
1. Every LLM-invoking write request MUST explicitly pass ``confirm_paid_llm=True``,
   otherwise ``CopilotPermissionError`` (HTTP 403) is raised before touching any transport.
2. Reuses existing DeepSeek / Qwen channels without ever reading, logging, storing,
   or returning any API key plaintext or prefix.
3. Automatically fails over to the next healthy slot on HTTP 402 (and 401/403/429 when
   alternative slots exist) while reporting live slot health via
   ``app.llm.slot_health.record_runtime_slot_status``.
4. Supports dependency-injected ``mock_transport`` (and process-level test hook) so all
   automated unit tests & isolated browser verifications run strictly at ``llm_calls=0``.
5. Persists full sanitized audit metadata into ``quant_copilot_run_v1`` with zero secret leakage.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
import threading
from time import perf_counter
from typing import Any, Callable
import uuid

from app.db.connection import get_conn
from app.llm.slot_health import get_llm_slot_health, record_runtime_slot_status
from app.news_policy.model_transport import account_pool, settings
from app.quant_studio.config import utc_now_iso


ALLOWED_PROVIDERS = ("deepseek", "qwen", "volcengine_ark", "zhipu", "custom")
ALLOWED_TASK_TYPES = ("paper_to_factor", "postmortem", "bl_views_draft", "alpha_evolve")
SUB_TASK_TO_DB_TASK_TYPE: dict[str, str] = {
    "factor_dossier_memo": "postmortem",
    "strategy_architect": "bl_views_draft",
}
ALL_LOGICAL_TASK_TYPES = ALLOWED_TASK_TYPES + tuple(SUB_TASK_TO_DB_TASK_TYPE.keys())

_PROVIDER_CONFIG: dict[str, dict[str, Any]] = {
    "deepseek": {
        "env_base": "DEEPSEEK_API_KEY",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "extra_body": {"thinking": {"type": "disabled"}},
    },
    "qwen": {
        "env_base": "DASHSCOPE_API_KEY",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
        "extra_body": {"enable_thinking": False},
    },
    "volcengine_ark": {
        "env_base": "ARK_READING_API_KEY",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "default_model": "deepseek-v3-250324",
        "extra_body": {},
    },
    "zhipu": {
        "env_base": "ZHIPU_API_KEY",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4.7-flash",
        "extra_body": {},
    },
    "custom": {
        "env_base": "DEEPSEEK_API_KEY",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "gpt-4o-mini",
        "extra_body": {},
    },
}

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{6,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.]{6,}"),
    re.compile(r"(?i)(?:api[_-]?key|token|secret)\s*[:=]\s*['\"]?[A-Za-z0-9_\-\.]{6,}['\"]?"),
)

_default_mock_lock = threading.Lock()
_default_mock_transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None


class CopilotPermissionError(PermissionError):
    """Raised when a paid LLM copilot endpoint is called without confirm_paid_llm=True."""


class CopilotTransportError(RuntimeError):
    """Raised when LLM transport fails across all available slots."""

    def __init__(self, provider: str, attempts: list[dict[str, Any]], message: str | None = None) -> None:
        self.provider = provider
        self.attempts = attempts
        summary = message or f"{provider} copilot transport failed ({len(attempts)} attempt(s))"
        super().__init__(summary)


@dataclass(frozen=True)
class CopilotCallResult:
    provider: str
    model: str
    slot_index: int
    is_mock: bool
    raw_text: str
    parsed_json: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    attempts: list[dict[str, Any]]


def set_default_mock_transport(
    transport: Callable[[dict[str, Any]], dict[str, Any]] | None,
) -> None:
    """Register or clear a process-wide mock transport for isolated E2E / test runs (llm_calls=0)."""
    global _default_mock_transport
    with _default_mock_lock:
        _default_mock_transport = transport


def get_default_mock_transport() -> Callable[[dict[str, Any]], dict[str, Any]] | None:
    with _default_mock_lock:
        return _default_mock_transport


def sanitize_copilot_text(text: str | None, secret_values: list[str] | None = None) -> str:
    """Strip any accidental API key / bearer token / secret substring from logged strings."""
    if not text:
        return ""
    cleaned = str(text)
    for secret in secret_values or []:
        if secret and len(secret) >= 6:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    for pat in _SECRET_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    return cleaned


def sanitize_copilot_obj(obj: Any, secret_values: list[str] | None = None) -> Any:
    """Recursively sanitize dicts/lists/strings before persisting to SQLite or returning to API."""
    if isinstance(obj, str):
        return sanitize_copilot_text(obj, secret_values)
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            k_lower = str(k).lower()
            if any(tok in k_lower for tok in ("api_key", "secret", "password", "authorization")):
                out[str(k)] = "[REDACTED]"
            else:
                out[str(k)] = sanitize_copilot_obj(v, secret_values)
        return out
    if isinstance(obj, list):
        return [sanitize_copilot_obj(item, secret_values) for item in obj]
    if isinstance(obj, tuple):
        return [sanitize_copilot_obj(item, secret_values) for item in obj]
    return obj


def _discover_numbered_slots(config: dict[str, str], env_base: str) -> list[tuple[int, str]]:
    """Return sorted list of ``(slot_index, key_value)`` without ever logging key_value."""
    slots: list[tuple[int, str]] = []
    seen_values: set[str] = set()
    pattern = re.compile(re.escape(env_base) + r"(?:_([2-9]|[1-9][0-9]+))?")
    for name, value in config.items():
        m = pattern.fullmatch(str(name))
        if m and value and str(value).strip():
            idx = int(m.group(1) or 1)
            val = str(value).strip()
            slots.append((idx, val))
    slots.sort(key=lambda item: item[0])
    deduped: list[tuple[int, str]] = []
    for idx, val in slots:
        if val not in seen_values:
            seen_values.add(val)
            deduped.append((idx, val))
    return deduped


def _extract_http_status(error: Exception) -> int | None:
    status = getattr(error, "status_code", None)
    if status is None:
        resp = getattr(error, "response", None)
        status = getattr(resp, "status_code", None)
    if status is None:
        return None
    try:
        return int(status)
    except (TypeError, ValueError):
        return None


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    """Parse strict JSON object from LLM text, tolerating fenced ```json ... ``` blocks."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty LLM response")
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            obj = json.loads(text[start : end + 1])
        else:
            raise
    if not isinstance(obj, dict):
        raise ValueError("LLM JSON response must be a JSON object")
    return obj


class CopilotGateway:
    """Unified controlled LLM gateway for Quant Studio Q6 copilot tasks."""

    def __init__(
        self,
        *,
        provider: str = "deepseek",
        model: str | None = None,
        mock_transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        mock_slot_indices: list[int] | None = None,
    ) -> None:
        prov = (provider or "deepseek").strip().lower()
        if prov not in _PROVIDER_CONFIG:
            raise ValueError(f"Unsupported copilot provider '{provider}'; allowed: {list(ALLOWED_PROVIDERS)}")
        self.provider = prov
        self._cfg = _PROVIDER_CONFIG[prov]
        self.model = (model or "").strip() or str(self._cfg["default_model"])
        self._mock_transport = mock_transport or get_default_mock_transport()
        self._mock_slot_indices = list(mock_slot_indices) if mock_slot_indices else (
            [1, 2] if prov == "deepseek" else [1]
        )

    def invoke_json(
        self,
        *,
        task_type: str,
        system_prompt: str,
        user_prompt: str,
        confirm_paid_llm: bool,
        temperature: float = 0.0,
        max_tokens: int = 2048,
        extra_messages: list[dict[str, str]] | None = None,
    ) -> CopilotCallResult:
        """Invoke LLM with strict confirm_paid_llm gate, 402 failover & slot_health reporting."""
        if task_type not in ALL_LOGICAL_TASK_TYPES:
            raise ValueError(f"Unknown copilot task_type: {task_type}")
        if confirm_paid_llm is not True:
            raise CopilotPermissionError(
                "Paid LLM copilot call blocked: explicit confirm_paid_llm=true is required (ADR-20)."
            )

        messages: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        if extra_messages:
            messages.extend(extra_messages)

        t0 = perf_counter()
        if self._mock_transport is not None:
            return self._invoke_via_mock(
                task_type=task_type,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                t0=t0,
            )
        return self._invoke_via_live(
            task_type=task_type,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            t0=t0,
        )

    def _invoke_via_mock(
        self,
        *,
        task_type: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        t0: float,
    ) -> CopilotCallResult:
        attempts: list[dict[str, Any]] = []
        disabled_slots: set[int] = set()
        slot_list = list(self._mock_slot_indices)

        for attempt_idx, slot_index in enumerate(slot_list):
            if slot_index in disabled_slots:
                continue
            req = {
                "provider": self.provider,
                "model": self.model,
                "slot_index": slot_index,
                "task_type": task_type,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "attempt_index": attempt_idx,
            }
            try:
                resp = self._mock_transport(req)  # type: ignore[misc]
            except Exception as exc:
                status = _extract_http_status(exc)
                attempt = {
                    "key_slot": slot_index,
                    "http_status": status,
                    "error_type": type(exc).__name__,
                }
                attempts.append(attempt)
                if status == 402:
                    record_runtime_slot_status(self.provider, slot_index, "quota_exhausted_402")
                    disabled_slots.add(slot_index)
                    continue
                if status in {401, 403}:
                    record_runtime_slot_status(self.provider, slot_index, "auth_forbidden_403")
                    disabled_slots.add(slot_index)
                    continue
                if status == 429:
                    record_runtime_slot_status(self.provider, slot_index, "rate_limited_429")
                    disabled_slots.add(slot_index)
                    continue
                raise CopilotTransportError(self.provider, attempts) from exc

            record_runtime_slot_status(self.provider, slot_index, "healthy")
            if isinstance(resp, dict) and "json" in resp and isinstance(resp["json"], dict):
                parsed = dict(resp["json"])
                raw_text = json.dumps(parsed, ensure_ascii=False)
            elif isinstance(resp, dict) and "content" in resp:
                raw_text = str(resp["content"])
                parsed = _parse_json_object(raw_text)
            elif isinstance(resp, dict) and "raw" in resp:
                raw_text = str(resp["raw"])
                parsed = _parse_json_object(raw_text)
            elif isinstance(resp, dict):
                parsed = dict(resp)
                raw_text = json.dumps(parsed, ensure_ascii=False)
            else:
                raw_text = str(resp)
                parsed = _parse_json_object(raw_text)

            usage = resp.get("usage") if isinstance(resp, dict) and isinstance(resp.get("usage"), dict) else {}
            return CopilotCallResult(
                provider=self.provider,
                model=str(resp.get("model") if isinstance(resp, dict) and resp.get("model") else self.model),
                slot_index=slot_index,
                is_mock=True,
                raw_text=raw_text,
                parsed_json=parsed,
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
                attempts=attempts,
            )

        raise CopilotTransportError(
            self.provider,
            attempts or [{"error_type": "all_keys_exhausted"}],
            f"{self.provider} all slots exhausted",
        )

    def _invoke_via_live(
        self,
        *,
        task_type: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        t0: float,
    ) -> CopilotCallResult:
        from openai import OpenAI
        from app.llm.profile_store import build_extra_body_for_profile, resolve_runtime_candidates
        from app.shared.llm.observation import send

        ui_candidates = resolve_runtime_candidates(task_id="quant_copilot", provider_hint=self.provider)
        if ui_candidates:
            attempts_ui: list[dict[str, Any]] = []
            for idx, cand in enumerate(ui_candidates):
                extra_ui = build_extra_body_for_profile(cand)
                try:
                    with OpenAI(
                        api_key=cand["api_key"],
                        base_url=cand["base_url"],
                        max_retries=0,
                        timeout=120,
                    ) as client:
                        call_kw: dict[str, Any] = dict(
                            model=cand["model_name"],
                            temperature=temperature,
                            max_tokens=int(cand["max_tokens"]),
                            response_format={"type": "json_object"},
                            messages=messages,
                        )
                        if extra_ui:
                            call_kw["extra_body"] = extra_ui
                        response = send(client.chat.completions.create, **call_kw)
                except Exception as exc:
                    status = _extract_http_status(exc)
                    attempts_ui.append({
                        "profile_id": cand["profile_id"],
                        "http_status": status,
                        "error_type": type(exc).__name__,
                    })
                    if status == 402:
                        record_runtime_slot_status(cand["provider"], idx + 1, "quota_exhausted_402")
                    elif status in {401, 403}:
                        record_runtime_slot_status(cand["provider"], idx + 1, "auth_forbidden_403")
                    elif status == 429:
                        record_runtime_slot_status(cand["provider"], idx + 1, "rate_limited_429")
                    if status in {402, 429} and idx + 1 < len(ui_candidates):
                        continue
                    raise CopilotTransportError(cand["provider"], attempts_ui) from None
                record_runtime_slot_status(cand["provider"], idx + 1, "healthy")
                choice = response.choices[0]
                raw_text = str(choice.message.content or "")
                parsed = _parse_json_object(raw_text)
                usage = response.usage.model_dump() if response.usage else {}
                return CopilotCallResult(
                    provider=cand["provider"],
                    model=str(response.model or cand["model_name"]),
                    slot_index=idx + 1,
                    is_mock=False,
                    raw_text=raw_text,
                    parsed_json=parsed,
                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                    completion_tokens=int(usage.get("completion_tokens") or 0),
                    latency_ms=round((perf_counter() - t0) * 1000.0, 2),
                    attempts=attempts_ui,
                )

        cfg_map = settings()
        slots = _discover_numbered_slots(cfg_map, str(self._cfg["env_base"]))
        if not slots:
            raise CopilotTransportError(
                self.provider,
                [{"error_type": "provider_keys_missing"}],
                f"No configured API keys for provider '{self.provider}'",
            )

        keys_only = [val for _, val in slots]
        pool = account_pool(self.provider, keys_only)
        disabled_accounts: set[str] = set()
        attempts: list[dict[str, Any]] = []

        while True:
            if len(disabled_accounts) >= len(slots):
                raise CopilotTransportError(
                    self.provider,
                    attempts or [{"error_type": "all_keys_exhausted"}],
                    f"{self.provider} all slots exhausted",
                )
            with pool.lease(timeout=300, excluded=set(disabled_accounts)) as account:
                acct_idx = int(account)
                slot_index, api_key = slots[acct_idx]
                try:
                    with OpenAI(
                        api_key=api_key,
                        base_url=str(self._cfg["base_url"]),
                        max_retries=0,
                        timeout=120,
                    ) as client:
                        response = send(
                            client.chat.completions.create,
                            model=self.model,
                            temperature=temperature,
                            max_tokens=max_tokens,
                            response_format={"type": "json_object"},
                            extra_body=dict(self._cfg["extra_body"]),
                            messages=messages,
                        )
                except Exception as exc:
                    status = _extract_http_status(exc)
                    attempt = {
                        "key_slot": slot_index,
                        "http_status": status,
                        "error_type": type(exc).__name__,
                    }
                    attempts.append(attempt)
                    if status == 402:
                        record_runtime_slot_status(self.provider, slot_index, "quota_exhausted_402")
                        disabled_accounts.add(account)
                        if len(disabled_accounts) < len(slots):
                            continue
                        raise CopilotTransportError(self.provider, attempts) from None
                    if status in {401, 403}:
                        record_runtime_slot_status(self.provider, slot_index, "auth_forbidden_403")
                        disabled_accounts.add(account)
                        if len(disabled_accounts) < len(slots):
                            continue
                        raise CopilotTransportError(self.provider, attempts) from None
                    if status == 429:
                        record_runtime_slot_status(self.provider, slot_index, "rate_limited_429")
                        disabled_accounts.add(account)
                        if len(disabled_accounts) < len(slots):
                            continue
                        raise CopilotTransportError(self.provider, attempts) from None
                    raise CopilotTransportError(self.provider, attempts) from None

                record_runtime_slot_status(self.provider, slot_index, "healthy")
                choice = response.choices[0]
                raw_text = str(choice.message.content or "")
                parsed = _parse_json_object(raw_text)
                usage = response.usage.model_dump() if response.usage else {}
                return CopilotCallResult(
                    provider=self.provider,
                    model=str(response.model or self.model),
                    slot_index=slot_index,
                    is_mock=False,
                    raw_text=raw_text,
                    parsed_json=parsed,
                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                    completion_tokens=int(usage.get("completion_tokens") or 0),
                    latency_ms=round((perf_counter() - t0) * 1000.0, 2),
                    attempts=attempts,
                )


def record_copilot_run(
    *,
    task_type: str,
    sub_task: str | None = None,
    provider: str,
    model: str,
    slot_index: int | None,
    confirm_paid_llm: bool,
    is_mock: bool,
    status: str,
    repair_rounds: int = 0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    latency_ms: float = 0.0,
    request_summary: dict[str, Any] | None = None,
    response_summary: dict[str, Any] | None = None,
    attempts: list[dict[str, Any]] | None = None,
    error_message: str | None = None,
    run_id: str | None = None,
) -> str:
    """Persist a sanitized copilot execution audit record into quant_copilot_run_v1.

    Zero-migration CHECK compatibility: maps new logical sub-tasks
    (``factor_dossier_memo -> 'postmortem'``, ``strategy_architect -> 'bl_views_draft'``)
    into existing CHECK-valid ``task_type`` while persisting the real ``sub_task`` in
    ``request_summary_json`` and ``response_summary_json``.
    """
    rid = run_id or f"qcop_{uuid.uuid4().hex[:14]}"
    now_iso = utc_now_iso()

    if task_type in SUB_TASK_TO_DB_TASK_TYPE:
        db_task_type = SUB_TASK_TO_DB_TASK_TYPE[task_type]
        eff_sub_task: str | None = sub_task or task_type
    else:
        if task_type not in ALLOWED_TASK_TYPES:
            raise ValueError(f"Unsupported copilot task_type: {task_type}")
        db_task_type = task_type
        eff_sub_task = sub_task

    # Collect configured secret values solely for redaction (never stored or returned)
    cfg_map = settings()
    secret_vals: list[str] = []
    for base in ("DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "VOLCENGINE_API_KEY", "TYPESAFE_API_KEY"):
        for _, val in _discover_numbered_slots(cfg_map, base):
            secret_vals.append(val)

    req_dict = dict(request_summary or {})
    resp_dict = dict(response_summary or {})
    if eff_sub_task:
        req_dict["sub_task"] = eff_sub_task
        resp_dict["sub_task"] = eff_sub_task

    safe_req = sanitize_copilot_obj(req_dict, secret_vals)
    safe_resp = sanitize_copilot_obj(resp_dict, secret_vals)
    safe_attempts = sanitize_copilot_obj(attempts or [], secret_vals)
    safe_err = sanitize_copilot_text(error_message, secret_vals) if error_message else None

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_copilot_run_v1 (
                run_id, task_type, provider, model, slot_index,
                confirm_paid_llm, is_mock, status, repair_rounds,
                prompt_tokens, completion_tokens, latency_ms,
                request_summary_json, response_summary_json, attempts_json,
                error_message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rid,
                db_task_type,
                provider,
                model,
                slot_index,
                1 if confirm_paid_llm else 0,
                1 if is_mock else 0,
                status,
                int(repair_rounds),
                int(prompt_tokens),
                int(completion_tokens),
                float(latency_ms),
                json.dumps(safe_req, ensure_ascii=False),
                json.dumps(safe_resp, ensure_ascii=False),
                json.dumps(safe_attempts, ensure_ascii=False),
                safe_err,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return rid


def list_copilot_runs(
    *,
    limit: int = 50,
    task_type: str | None = None,
) -> list[dict[str, Any]]:
    """List recent sanitized copilot audit runs from quant_copilot_run_v1 with display_task_type."""
    conn = get_conn()
    try:
        filter_sub_task: str | None = None
        db_filter: str | None = None
        if task_type:
            if task_type in SUB_TASK_TO_DB_TASK_TYPE:
                db_filter = SUB_TASK_TO_DB_TASK_TYPE[task_type]
                filter_sub_task = task_type
            else:
                db_filter = task_type

        fetch_limit = int(limit) * 4 if filter_sub_task else int(limit)
        if db_filter:
            rows = conn.execute(
                """
                SELECT * FROM quant_copilot_run_v1
                WHERE task_type = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (db_filter, fetch_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM quant_copilot_run_v1
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (fetch_limit,),
            ).fetchall()
        items: list[dict[str, Any]] = []
        for r in rows:
            req_sum = json.loads(r["request_summary_json"] or "{}")
            resp_sum = json.loads(r["response_summary_json"] or "{}")
            sub_t = req_sum.get("sub_task") or resp_sum.get("sub_task")
            display_t = str(sub_t) if sub_t else str(r["task_type"])
            if filter_sub_task and sub_t != filter_sub_task:
                continue
            items.append(
                {
                    "run_id": r["run_id"],
                    "task_type": r["task_type"],
                    "sub_task": sub_t,
                    "display_task_type": display_t,
                    "provider": r["provider"],
                    "model": r["model"],
                    "slot_index": r["slot_index"],
                    "confirm_paid_llm": bool(r["confirm_paid_llm"]),
                    "is_mock": bool(r["is_mock"]),
                    "status": r["status"],
                    "repair_rounds": int(r["repair_rounds"]),
                    "prompt_tokens": int(r["prompt_tokens"]),
                    "completion_tokens": int(r["completion_tokens"]),
                    "latency_ms": float(r["latency_ms"]),
                    "request_summary": req_sum,
                    "response_summary": resp_sum,
                    "attempts": json.loads(r["attempts_json"] or "[]"),
                    "error_message": r["error_message"],
                    "created_at": r["created_at"],
                }
            )
            if len(items) >= int(limit):
                break
        return items
    finally:
        conn.close()


def get_copilot_status() -> dict[str, Any]:
    """Return sanitized copilot status, slot_health summary, and governance guardrails."""
    conn = get_conn()
    try:
        slot_health = get_llm_slot_health(conn)
        total_runs = 0
        try:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM quant_copilot_run_v1").fetchone()
            total_runs = int(row["cnt"]) if row else 0
        except Exception:
            total_runs = 0
    finally:
        conn.close()

    copilot_slots = [
        s for s in slot_health.get("slots", [])
        if s.get("provider") in ALLOWED_PROVIDERS
    ]
    return {
        "generated_at": utc_now_iso(),
        "confirm_paid_llm_required": True,
        "auto_submit_allowed": False,
        "mock_transport_active": get_default_mock_transport() is not None,
        "supported_providers": list(ALLOWED_PROVIDERS),
        "default_provider": "deepseek",
        "total_copilot_runs": total_runs,
        "copilot_slots": copilot_slots,
        "slot_health": slot_health,
        "security_note": (
            "所有付费副驾写请求强制校验 confirm_paid_llm=true；"
            "仅返回脱敏槽位状态，严禁输出或存储任何 API Key 明文或前缀。"
        ),
    }
