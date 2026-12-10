from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional

from app.db.connection import get_conn
from app.shared.logger import logger

from app.shared.llm.cache_control import invalidate_empty_cached_success_rows, reconcile_llm_routing_cache_signature
from app.shared.llm.key_pool import KeyPool
from app.shared.llm.llm_gateway import LLMGateway, get_gateway

CACHE_SLOT_ID = "router_cache"
CACHE_STATUS = "success"

LLM_ERROR_CATEGORY_LABELS = {
    "policy_rejected": "策略拒绝",
    "parameter_unsupported": "参数不兼容",
    "empty_response": "空响应",
    "timeout": "超时",
    "account_unavailable": "账户/订阅问题",
    "authentication_failed": "凭证问题",
    "rate_limited": "限流",
    "network_error": "网络错误",
    "compatibility": "兼容性",
    "provider_error": "其他",
}
NON_RETRYABLE_ERROR_CATEGORIES = {"policy_rejected", "parameter_unsupported"}


def classify_llm_error(error_text: object) -> str:
    """把供应商原始错误归一为路由层可处理的分类码。"""
    text = str(error_text or "").lower()
    if any(marker in text for marker in ("prompt was flagged", "usage policy", "content policy", "safety policy", "moderation")):
        return "policy_rejected"
    if any(marker in text for marker in ("prompt_cache_retention", "unsupported parameter", "parameter is not supported", "not supported on this model")):
        return "parameter_unsupported"
    if any(marker in text for marker in ("subscription_not_found", "subscription request not allowed", "insufficient balance", "account balance")):
        return "account_unavailable"
    if "empty content returned" in text or "empty response" in text:
        return "empty_response"
    if "timed out" in text or "timeout" in text:
        return "timeout"
    if any(marker in text for marker in ("api key", "credential", "no_key", "missing credentials", "env var", "not set")):
        return "authentication_failed"
    if "rate limit" in text or "too many requests" in text or "429" in text:
        return "rate_limited"
    if any(marker in text for marker in ("network", "connection", "unreachable", "dns")):
        return "network_error"
    if "incompatible" in text or "compatibility" in text:
        return "compatibility"
    return "provider_error"


def llm_error_label(category: str) -> str:
    return LLM_ERROR_CATEGORY_LABELS.get(str(category or ""), "其他")


def _select_terminal_error_category(categories: List[str]) -> str:
    priority = [
        "policy_rejected",
        "parameter_unsupported",
        "account_unavailable",
        "authentication_failed",
        "rate_limited",
        "timeout",
        "network_error",
        "compatibility",
        "empty_response",
        "provider_error",
    ]
    category_set = set(categories)
    return next((category for category in priority if category in category_set), "provider_error")


def _parse_cache_hit_note(error_text: str) -> Dict[str, object]:
    text = str(error_text or "")
    if not text.startswith("cache_hit_from:"):
        return {"source_slot": "", "source_run_id": 0}
    payload = text[len("cache_hit_from:"):]
    source_slot, _, tail = payload.partition("#")
    try:
        source_run_id = int(tail or 0)
    except ValueError:
        source_run_id = 0
    return {
        "source_slot": str(source_slot or "").strip(),
        "source_run_id": source_run_id,
    }


@dataclass
class LLMTask:
    task_type: str
    messages: List[Dict[str, str]]
    domain_id: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: int = 2000
    preferred_models: List[str] = field(default_factory=list)
    metadata: Dict[str, object] = field(default_factory=dict)
    prompt_version: str = "legacy"
    schema_version: str = "legacy"

    def payload_hash(self) -> str:
        payload = {
            "task_type": self.task_type,
            "domain_id": self.domain_id,
            "messages": self.messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "preferred_models": self.preferred_models,
            "response_format": self.metadata.get("response_format"),
            "prompt_version": self.prompt_version,
            "schema_version": self.schema_version,
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class LLMTaskRouter:
    def __init__(self, gateway: Optional[LLMGateway] = None, config_path: str = "config/llm_routing.yaml") -> None:
        self.gateway = gateway or get_gateway()
        self.config_path = str(config_path)
        self.pool = KeyPool(gateway=self.gateway, config_path=self.config_path)
        self.runtime = self.pool.get_runtime_settings()
        self.cache_reconcile = reconcile_llm_routing_cache_signature(self.config_path)
        self.cache_hygiene = {"empty_invalidated": invalidate_empty_cached_success_rows()}

    def _insert_run(self, task: LLMTask, model: str, key_slot: str, status: str, selection_reason: str = "") -> int:
        conn = get_conn()
        try:
            cur = conn.execute(
                """INSERT INTO llm_task_run
                   (task_type, domain_id, payload_hash, model, key_slot, status, selection_reason)
                   VALUES (?,?,?,?,?,?,?)""",
                (task.task_type, task.domain_id, task.payload_hash(), model, key_slot, status, selection_reason),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()

    def _update_run(self, run_id: int, status: str, latency_ms: int = 0, error_text: str = "") -> None:
        conn = get_conn()
        try:
            stored_error = str(error_text or "")
            if status != "success":
                stored_error = stored_error[:2000]
            conn.execute(
                "UPDATE llm_task_run SET status=?, latency_ms=?, error_text=? WHERE id=?",
                (status, latency_ms, stored_error, run_id),
            )
            conn.commit()
        finally:
            conn.close()

    def _build_result(
        self,
        task: LLMTask,
        status: str,
        content: str = "",
        model: str = "",
        key_slot: str = "",
        latency_ms: int = 0,
        error_text: str = "",
        *,
        cache_hit: bool = False,
        cache_age_sec: int = 0,
        selection_reason: str = "",
        error_category: str = "",
        fallback_used: bool = False,
        run_id: int | None = None,
    ) -> Dict[str, object]:
        cache_source = _parse_cache_hit_note(error_text) if cache_hit else {"source_slot": "", "source_run_id": 0}
        return {
            "task_type": task.task_type,
            "domain_id": task.domain_id,
            "payload_hash": task.payload_hash(),
            "run_id": run_id,
            "status": status,
            "content": content,
            "model": model,
            "key_slot": key_slot,
            "latency_ms": latency_ms,
            "error_text": error_text,
            "metadata": dict(task.metadata or {}),
            "cache_hit": cache_hit,
            "cache_age_sec": cache_age_sec,
            "selection_reason": selection_reason,
            "error_category": error_category,
            "fallback_used": fallback_used,
            "cache_source_slot": cache_source.get("source_slot", ""),
            "cache_source_run_id": cache_source.get("source_run_id", 0),
        }

    def _cache_enabled(self) -> bool:
        return bool(self.runtime.get("cache_enabled", True))

    def _cache_ttl_sec(self) -> int:
        return max(0, int(self.runtime.get("cache_ttl_sec", 900) or 0))

    def _lookup_cached_result(self, task: LLMTask) -> Optional[Dict[str, object]]:
        if not self._cache_enabled() or self._cache_ttl_sec() <= 0:
            return None
        conn = get_conn()
        try:
            row = conn.execute(
                """SELECT id, model, key_slot, selection_reason, latency_ms, error_text, created_at
                   FROM llm_task_run
                   WHERE task_type=?
                     AND COALESCE(domain_id, '') = COALESCE(?, '')
                     AND payload_hash=?
                     AND status=?
                     AND key_slot != ?
                   ORDER BY id DESC
                   LIMIT 1""",
                (task.task_type, task.domain_id, task.payload_hash(), CACHE_STATUS, CACHE_SLOT_ID),
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return None
        cached_text = str(row["error_text"] or "")
        if cached_text.startswith("cache_store:"):
            cached_body = cached_text[len("cache_store:"):]
            if not cached_body.strip():
                return None
            if cached_body.lstrip().startswith("[Degraded] LLM unavailable"):
                return None
        created_at = datetime.fromisoformat(str(row["created_at"])).replace(tzinfo=timezone.utc)
        age_sec = int((datetime.now(timezone.utc) - created_at).total_seconds())
        if age_sec > self._cache_ttl_sec():
            return None
        return {
            "run_id": int(row["id"]),
            "model": str(row["model"] or ""),
            "key_slot": str(row["key_slot"] or ""),
            "latency_ms": int(row["latency_ms"] or 0),
            "error_text": str(row["error_text"] or ""),
            "cache_age_sec": max(0, age_sec),
            "selection_reason": str(row["selection_reason"] or ""),
        }

    def _record_cache_hit(self, task: LLMTask, cached: Dict[str, object]) -> Dict[str, object]:
        run_id = self._insert_run(task, str(cached.get("model") or ""), CACHE_SLOT_ID, "running", selection_reason="router_cache")
        note = f"cache_hit_from:{cached.get('key_slot') or '-'}#{cached.get('run_id') or 0}"
        self._update_run(run_id, CACHE_STATUS, latency_ms=0, error_text=note)
        return self._build_result(
            task,
            status=CACHE_STATUS,
            content=str(cached.get("error_text") or ""),
            model=str(cached.get("model") or ""),
            key_slot=CACHE_SLOT_ID,
            latency_ms=0,
            error_text=note,
            cache_hit=True,
            cache_age_sec=int(cached.get("cache_age_sec") or 0),
            selection_reason="router_cache",
            run_id=run_id,
        )

    def _allow_gateway_fallback(self, task: LLMTask) -> bool:
        return True

    def run_task(self, task: LLMTask) -> Dict[str, object]:
        cached = self._lookup_cached_result(task)
        if cached:
            content = str(cached.get("error_text") or "")
            if content.startswith("cache_store:"):
                content = content[len("cache_store:"):]
                cached["error_text"] = content
            return self._record_cache_hit(task, cached)

        timeout = float(self.runtime.get("default_timeout_sec", 90))
        retry_count = int(self.runtime.get("retry_count", 1))
        retry_backoff_sec = float(self.runtime.get("retry_backoff_sec", 1.5))
        model_candidates = list(task.preferred_models or self.gateway.get_task_chain(task.task_type))

        attempts: List[str] = []
        error_categories: List[str] = []
        tried_slot_ids: set[str] = set()
        for attempt in range(retry_count + 1):
            eligible_slots = self.pool.eligible_slots(task.task_type, task.domain_id, model_candidates)
            slot = next((candidate for candidate in eligible_slots if candidate.slot_id not in tried_slot_ids), None)
            if slot is None:
                attempts.append("no_eligible_slot")
                break
            tried_slot_ids.add(slot.slot_id)
            selection_reason = self.pool.get_selection_reason(slot, task.task_type, task.domain_id, model_candidates)
            run_id = self._insert_run(task, slot.model_id, slot.slot_id, "running", selection_reason=selection_reason)
            acquired = False
            start = time.time()
            try:
                acquired = slot.acquire(timeout=timeout)
                if not acquired:
                    raise TimeoutError(f"Slot {slot.slot_id} acquire timed out")
                slot.wait_for_rate_window()
                content = self.gateway.call_model(
                    slot.model_id,
                    task.messages,
                    temperature=task.temperature,
                    task_id=task.task_type,
                    max_tokens=task.max_tokens,
                    response_format=task.metadata.get("response_format"),
                )
                if not str(content or "").strip():
                    raise RuntimeError("Empty content returned")
                latency_ms = int((time.time() - start) * 1000)
                self._update_run(run_id, "success", latency_ms=latency_ms, error_text=f"cache_store:{content}")
                slot.record_success()
                return self._build_result(
                    task,
                    status="success",
                    content=content,
                    model=slot.model_id,
                    key_slot=slot.slot_id,
                    latency_ms=latency_ms,
                    selection_reason=selection_reason,
                    run_id=run_id,
                )
            except Exception as exc:
                latency_ms = int((time.time() - start) * 1000)
                error_text = str(exc)
                attempts.append(f"{slot.slot_id}:{error_text}")
                self._update_run(run_id, "failed", latency_ms=latency_ms, error_text=error_text)
                logger.warning(f"[LLMRouter] {task.task_type} via {slot.slot_id} failed: {exc}")
                category = classify_llm_error(error_text)
                error_categories.append(category)
                if category not in NON_RETRYABLE_ERROR_CATEGORIES:
                    slot.record_failure(error_text)
                else:
                    logger.info(f"[LLMRouter] {task.task_type} via {slot.slot_id} is non-retryable: {category}")
                if attempt < retry_count and category not in NON_RETRYABLE_ERROR_CATEGORIES:
                    time.sleep(retry_backoff_sec * (attempt + 1))
            finally:
                if acquired:
                    slot.release()

        terminal_category = _select_terminal_error_category(error_categories)
        if (not self._allow_gateway_fallback(task)
                or any(category in NON_RETRYABLE_ERROR_CATEGORIES for category in error_categories)):
            return self._build_result(
                task,
                status="failed",
                model="",
                key_slot="",
                error_text="; ".join(attempts),
                error_category=terminal_category,
                selection_reason=("non_retryable_error" if self._allow_gateway_fallback(task)
                                  else "explicit_route_exhausted"),
            )

        run_id = self._insert_run(task, "gateway:auto", "gateway_fallback", "running", selection_reason="gateway_fallback")
        start = time.time()
        try:
            content = self.gateway.chat(
                task.task_type,
                task.messages,
                temperature=task.temperature,
                max_tokens=task.max_tokens,
                response_format=task.metadata.get("response_format"),
            )
            if not str(content or "").strip():
                raise RuntimeError("Empty content returned")
            latency_ms = int((time.time() - start) * 1000)
            if str(content or "").lstrip().startswith("[Degraded] LLM unavailable"):
                error_text = "; ".join(attempts + [str(content)])
                self._update_run(run_id, "failed", latency_ms=latency_ms, error_text=error_text)
                return self._build_result(
                    task,
                    status="failed",
                    model="gateway:auto",
                    key_slot="gateway_fallback",
                    latency_ms=latency_ms,
                    error_text=error_text,
                    error_category=terminal_category,
                    selection_reason="gateway_fallback",
                    fallback_used=True,
                )
            self._update_run(run_id, "success", latency_ms=latency_ms, error_text=f"cache_store:{content}")
            return self._build_result(
                task,
                status="success",
                content=content,
                model="gateway:auto",
                key_slot="gateway_fallback",
                latency_ms=latency_ms,
                error_text="; ".join(attempts),
                selection_reason="gateway_fallback",
                fallback_used=True,
                run_id=run_id,
            )
        except Exception as exc:
            latency_ms = int((time.time() - start) * 1000)
            error_text = str(exc)
            self._update_run(run_id, "failed", latency_ms=latency_ms, error_text=error_text)
            error_categories.append(classify_llm_error(error_text))
            return self._build_result(
                task,
                status="failed",
                model="gateway:auto",
                key_slot="gateway_fallback",
                latency_ms=latency_ms,
                error_text="; ".join(attempts + [error_text]),
                selection_reason="gateway_fallback",
                error_category=_select_terminal_error_category(error_categories),
                fallback_used=True,
            )

    def run_batch(self, tasks: Iterable[LLMTask]) -> List[Dict[str, object]]:
        items = list(tasks)
        if not items:
            return []

        deduped: Dict[str, LLMTask] = {}
        for task in items:
            key = task.payload_hash()
            if key not in deduped:
                deduped[key] = task

        results_by_hash: Dict[str, Dict[str, object]] = {}
        worker_count = max(1, min(int(self.runtime.get("max_workers", 4) or 4), len(deduped)))
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="llm-router") as executor:
            future_map = {executor.submit(self.run_task, task): payload_hash for payload_hash, task in deduped.items()}
            for future in as_completed(future_map):
                payload_hash = future_map[future]
                results_by_hash[payload_hash] = future.result()

        ordered_results: List[Dict[str, object]] = []
        for task in items:
            result = dict(results_by_hash[task.payload_hash()])
            result["metadata"] = dict(task.metadata or {})
            ordered_results.append(result)
        return ordered_results


def get_task_router(config_path: str = "config/llm_routing.yaml") -> LLMTaskRouter:
    return LLMTaskRouter(gateway=get_gateway(), config_path=config_path)


def list_task_runs(limit: int = 50, task_types: Optional[List[str]] = None, domain_id: Optional[str] = None, statuses: Optional[List[str]] = None, failure_reasons: Optional[List[str]] = None) -> List[Dict[str, object]]:
    conn = get_conn()
    try:
        sql = """SELECT id, task_type, domain_id, payload_hash, model, key_slot, selection_reason, status, latency_ms, error_text, created_at
                 FROM llm_task_run
                 WHERE 1=1"""
        params: List[object] = []
        if task_types:
            placeholders = ",".join("?" for _ in task_types)
            sql += f" AND task_type IN ({placeholders})"
            params.extend(task_types)
        if domain_id:
            sql += " AND domain_id=?"
            params.append(domain_id)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            sql += f" AND status IN ({placeholders})"
            params.extend(statuses)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, int(limit)))
        rows = [dict(row) for row in conn.execute(sql, params).fetchall()]
        for row in rows:
            row["failure_reason"] = _categorize_failure(row) if row.get("status") == "failed" else ""
            row["error_category"] = classify_llm_error(row.get("error_text")) if row.get("status") == "failed" else ""
            row["cache_hit"] = str(row.get("key_slot") or "") == CACHE_SLOT_ID
            row["selection_reason"] = str(row.get("selection_reason") or ("router_cache" if row["cache_hit"] else ""))
            cache_source = _parse_cache_hit_note(str(row.get("error_text") or "")) if row["cache_hit"] else {"source_slot": "", "source_run_id": 0}
            row["cache_source_slot"] = cache_source.get("source_slot", "")
            row["cache_source_run_id"] = cache_source.get("source_run_id", 0)
        if failure_reasons:
            allowed = set(failure_reasons)
            rows = [row for row in rows if row.get("failure_reason") in allowed]
        return rows
    finally:
        conn.close()


def _categorize_failure(row: Dict[str, object]) -> str:
    status = str(row.get("status") or "").lower()
    if status != "failed":
        return "non_failed"
    error_text = str(row.get("error_text") or "").lower()
    key_slot = str(row.get("key_slot") or "").lower()
    model = str(row.get("model") or "").lower()

    category = classify_llm_error(error_text)
    if category in LLM_ERROR_CATEGORY_LABELS:
        return llm_error_label(category)
    if "gateway_fallback" in key_slot or "gateway:auto" in model:
        return "回退失败"
    return "其他"


def summarize_task_runs(limit: int = 200, task_types: Optional[List[str]] = None, domain_id: Optional[str] = None, statuses: Optional[List[str]] = None, failure_reasons: Optional[List[str]] = None) -> Dict[str, object]:
    rows = list_task_runs(limit=limit, task_types=task_types, domain_id=domain_id, statuses=statuses, failure_reasons=failure_reasons)
    if not rows:
        return {
            "total": 0,
            "success": 0,
            "failed": 0,
            "cache_hits": 0,
            "cache_hit_rate": 0.0,
            "success_rate": 0.0,
            "avg_latency_ms": 0,
            "by_task": [],
            "by_slot": [],
            "by_failure_reason": [],
            "by_selection_reason": [],
        }

    success_rows = [row for row in rows if row.get("status") == "success"]
    failed_rows = [row for row in rows if row.get("status") == "failed"]
    cache_hits = [row for row in rows if row.get("cache_hit")]
    avg_latency = int(sum(int(row.get("latency_ms") or 0) for row in success_rows if not row.get("cache_hit")) / max(1, len([row for row in success_rows if not row.get("cache_hit")])))

    task_stats: Dict[str, Dict[str, object]] = {}
    slot_stats: Dict[str, Dict[str, object]] = {}
    failure_reason_stats: Dict[str, Dict[str, object]] = {}
    selection_reason_stats: Dict[str, Dict[str, object]] = {}
    for row in rows:
        task_key = str(row.get("task_type") or "unknown")
        slot_key = str(row.get("key_slot") or "unknown")
        for bucket, bucket_key in ((task_stats, task_key), (slot_stats, slot_key)):
            current = bucket.setdefault(bucket_key, {"name": bucket_key, "total": 0, "success": 0, "failed": 0, "cache_hits": 0, "latency_sum": 0})
            current["total"] += 1
            if row.get("status") == "success":
                current["success"] += 1
                if row.get("cache_hit"):
                    current["cache_hits"] += 1
                else:
                    current["latency_sum"] += int(row.get("latency_ms") or 0)
            elif row.get("status") == "failed":
                current["failed"] += 1

        selection_key = str(row.get("selection_reason") or "unknown")
        selection_item = selection_reason_stats.setdefault(selection_key, {"name": selection_key, "total": 0})
        selection_item["total"] += 1

        if row.get("status") == "failed":
            reason_key = _categorize_failure(row)
            failure_item = failure_reason_stats.setdefault(reason_key, {"name": reason_key, "total": 0})
            failure_item["total"] += 1

    def _finalize(bucket: Dict[str, Dict[str, object]]) -> List[Dict[str, object]]:
        items = []
        for item in bucket.values():
            non_cache_success = max(1, int(item["success"]) - int(item["cache_hits"]))
            items.append({
                "name": item["name"],
                "total": item["total"],
                "success": item["success"],
                "failed": item["failed"],
                "cache_hits": item["cache_hits"],
                "avg_latency_ms": int(item["latency_sum"] / non_cache_success) if item["success"] > item["cache_hits"] else 0,
            })
        return sorted(items, key=lambda row: (-int(row["total"]), row["name"]))

    total = len(rows)
    return {
        "total": total,
        "success": len(success_rows),
        "failed": len(failed_rows),
        "cache_hits": len(cache_hits),
        "cache_hit_rate": round(len(cache_hits) / max(1, total), 4),
        "success_rate": round(len(success_rows) / max(1, total), 4),
        "avg_latency_ms": avg_latency,
        "by_task": _finalize(task_stats),
        "by_slot": _finalize(slot_stats),
        "by_failure_reason": sorted(({"name": item["name"], "total": item["total"]} for item in failure_reason_stats.values()), key=lambda row: (-int(row["total"]), row["name"])),
        "by_selection_reason": sorted(({"name": item["name"], "total": item["total"]} for item in selection_reason_stats.values()), key=lambda row: (-int(row["total"]), row["name"])),
    }
