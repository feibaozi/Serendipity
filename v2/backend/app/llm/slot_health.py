"""Sanitized LLM key-slot health telemetry (SOP 11 Package P3).

SECURITY RED LINE:
- NEVER read, log, slice, prefix, hash, or return any API key value!
- Only inspect boolean presence (configured: bool) of known environment variable names,
  combined with local DB execution telemetry (llm_task_run_v2 / news_screening_call_v2)
  and optional in-memory runtime error markers.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import sqlite3
from threading import Lock
from typing import Any

from app.llm.profile_store import list_profiles_payload
from app.news_policy.model_transport import settings

_runtime_slot_lock = Lock()
_runtime_slot_overrides: dict[tuple[str, int], dict[str, Any]] = {}


def record_runtime_slot_status(provider: str, slot_index: int, health_status: str) -> None:
    """Record an in-memory slot status event (e.g. 402 quota exhaustion) without touching secrets."""
    with _runtime_slot_lock:
        _runtime_slot_overrides[(provider, int(slot_index))] = {
            "health_status": str(health_status),
            "last_checked_at": datetime.now(timezone.utc).isoformat(),
        }


def clear_runtime_slot_overrides() -> None:
    """Test helper: clear in-memory runtime slot health markers."""
    with _runtime_slot_lock:
        _runtime_slot_overrides.clear()


def record_task_result_slot_status(
    result: dict[str, Any] | None,
    *,
    default_provider: str = "deepseek",
    default_slot_index: int = 1,
) -> None:
    """Record sanitized slot health from a router task result without touching secrets."""
    if not isinstance(result, dict):
        return
    slot_raw = str(result.get("key_slot") or result.get("model") or default_provider).lower()
    if "deepseek" in slot_raw:
        provider = "deepseek"
    elif "qwen" in slot_raw or "dashscope" in slot_raw:
        provider = "qwen"
    elif "ark" in slot_raw or "volc" in slot_raw:
        provider = "volcengine_ark"
    elif "jev" in slot_raw or "typesafe" in slot_raw:
        provider = "typesafe_jev"
    else:
        provider = default_provider

    slot_index = int(result.get("deepseek_slot_index") or default_slot_index or 1)
    status = str(result.get("status") or "").lower()
    if status in {"success", "succeeded", "ok"}:
        record_runtime_slot_status(provider, slot_index, "healthy")
        return

    error_category = str(result.get("error_category") or "").lower()
    error_text = str(result.get("error_text") or result.get("error") or "")
    combined = f"{error_category} {error_text}".lower()
    if "402" in combined or "account_unavailable" in combined or "insufficient" in combined or "balance" in combined or "quota" in combined:
        record_runtime_slot_status(provider, slot_index, "quota_exhausted_402")
    elif "401" in combined or "403" in combined or "authentication_failed" in combined or "forbidden" in combined or "unauthorized" in combined:
        record_runtime_slot_status(provider, slot_index, "auth_forbidden_403")
    elif "429" in combined or "rate_limited" in combined or "rate limit" in combined or "too many" in combined:
        record_runtime_slot_status(provider, slot_index, "rate_limited_429")


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _classify_error_text(text: str) -> str:
    lower = (text or "").lower()
    if "402" in lower or "insufficient" in lower or "balance" in lower or "quota" in lower:
        return "quota_exhausted_402"
    if "403" in lower or "forbidden" in lower or "unauthorized" in lower or "401" in lower:
        return "auth_forbidden_403"
    if "429" in lower or "rate_limit" in lower or "too many" in lower:
        return "rate_limited_429"
    return "error"


def _discover_slot_defs(config: dict[str, str]) -> list[tuple[str, int, str, str]]:
    """Return list of (provider, slot_index, env_key_name, display_label) using ONLY env key names."""
    ark_key = "ARK_READING_API_KEY" if (config.get("ARK_READING_API_KEY") or "").strip() else "VOLCENGINE_API_KEY"
    defs: list[tuple[str, int, str, str]] = [
        ("deepseek", 1, "DEEPSEEK_API_KEY", "DeepSeek 官方 #1"),
        ("deepseek", 2, "DEEPSEEK_API_KEY_2", "DeepSeek 官方 #2"),
        ("qwen", 1, "DASHSCOPE_API_KEY", "百炼 Qwen #1"),
        ("volcengine_ark", 1, ark_key, "火山方舟 Ark #1"),
        ("zhipu", 1, "ZHIPU_API_KEY", "智谱 GLM #1"),
        ("typesafe_jev", 1, "TYPESAFE_API_KEY", "Typesafe / JEV #1"),
    ]
    # Also surface any additional numbered DeepSeek slots (e.g. _3, _4) if present in config keys
    for idx in (3, 4):
        key_name = f"DEEPSEEK_API_KEY_{idx}"
        if (config.get(key_name) or "").strip():
            defs.append(("deepseek", idx, key_name, f"DeepSeek 官方 #{idx}"))
    return defs


def get_llm_slot_health(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Build sanitized slot health summary strictly without exposing any secret values."""
    config = settings()
    slot_defs = _discover_slot_defs(config)
    cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()

    # Aggregate 7-day telemetry from llm_task_run_v2 if available
    db_stats: dict[str, dict[str, Any]] = {}
    if conn is not None and _table_exists(conn, "llm_task_run_v2"):
        rows = conn.execute(
            """
            SELECT model, key_slot, status, error_category, created_at
            FROM llm_task_run_v2
            WHERE created_at >= ?
            ORDER BY created_at DESC
            LIMIT 2000
            """,
            (cutoff_iso,),
        ).fetchall()
        for r in rows:
            slot_raw = str(r["key_slot"] or r["model"] or "").lower()
            if "deepseek" in slot_raw:
                provider = "deepseek"
            elif "qwen" in slot_raw or "dashscope" in slot_raw:
                provider = "qwen"
            elif "ark" in slot_raw or "volc" in slot_raw:
                provider = "volcengine_ark"
            elif "zhipu" in slot_raw or "glm" in slot_raw:
                provider = "zhipu"
            elif "jev" in slot_raw or "typesafe" in slot_raw:
                provider = "typesafe_jev"
            else:
                continue

            entry = db_stats.setdefault(
                provider,
                {"calls": 0, "errors": 0, "last_checked_at": None, "last_error_status": None, "last_status": None},
            )
            entry["calls"] += 1
            st = str(r["status"] or "").lower()
            is_err = st not in {"succeeded", "success", "ok", "cached"}
            if is_err:
                entry["errors"] += 1
            if entry["last_checked_at"] is None:
                entry["last_checked_at"] = str(r["created_at"] or "")
                entry["last_status"] = st
                if is_err:
                    entry["last_error_status"] = _classify_error_text(str(r["error_category"] or st))

    slots: list[dict[str, Any]] = []
    with _runtime_slot_lock:
        overrides = dict(_runtime_slot_overrides)

    for provider, slot_index, env_key_name, label in slot_defs:
        configured = bool((config.get(env_key_name) or "").strip())
        ov = overrides.get((provider, slot_index))
        prov_stat = db_stats.get(provider) if slot_index == 1 else None

        recent_calls = int(prov_stat["calls"]) if prov_stat else 0
        recent_errors = int(prov_stat["errors"]) if prov_stat else 0
        last_checked = (ov or {}).get("last_checked_at") or (prov_stat or {}).get("last_checked_at")

        if not configured:
            health_status = "unverified"
        elif ov is not None:
            health_status = str(ov["health_status"])
        elif prov_stat and prov_stat.get("last_error_status"):
            health_status = str(prov_stat["last_error_status"])
        elif prov_stat and recent_calls > 0 and recent_errors == 0:
            health_status = "healthy"
        else:
            health_status = "unverified"

        slots.append(
            {
                "provider": provider,
                "slot_index": slot_index,
                "label": label,
                "env_key_name": env_key_name,
                "configured": configured,
                "health_status": health_status,
                "last_checked_at": last_checked,
                "recent_calls_7d": recent_calls,
                "recent_errors_7d": recent_errors,
            }
        )

    slot_by_provider: dict[str, dict[str, Any]] = {}
    for s in slots:
        prov = str(s["provider"])
        existing = slot_by_provider.get(prov)
        if existing is None or (not existing["configured"] and s["configured"]) or (
            existing["health_status"] != "healthy" and s["health_status"] == "healthy"
        ):
            slot_by_provider[prov] = s

    ui_payload = list_profiles_payload()
    ui_profiles = ui_payload.get("profiles") or []
    ui_by_id = {str(p["profile_id"]): p for p in ui_profiles}
    ui_active_by_provider = {
        str(p["provider"]): p for p in ui_profiles if p.get("is_active") and p.get("configured")
    }
    ui_task_routes = ui_payload.get("task_routes") or {}

    _TASK_ALIASES: dict[str, tuple[str, ...]] = {
        "object_graph_build": ("object_identity_resolve_v1", "object_profile_extract_v1", "object_relation_proposal_v1"),
        "news_screening": ("screening", "navigation", "source"),
        "text_research_ask": ("research",),
        "research_event_ai_report": ("L5_research_event_report", "L5_daily_brief_comment"),
    }

    def _task_entry(
        task_id: str,
        label: str,
        module: str,
        primary_provider: str,
        *,
        fallback_enabled: bool,
        confirm_paid_llm_required: bool,
        notes: str,
    ) -> dict[str, Any]:
        route_ov = ui_task_routes.get(task_id) if isinstance(ui_task_routes, dict) else None
        if not route_ov and isinstance(ui_task_routes, dict):
            for alias in _TASK_ALIASES.get(task_id, ()):
                if ui_task_routes.get(alias):
                    route_ov = ui_task_routes.get(alias)
                    break
        bound_profile = ui_by_id.get(str(route_ov.get("profile_id") or "")) if isinstance(route_ov, dict) else None
        active_prov_profile = ui_active_by_provider.get(primary_provider)
        effective_profile = bound_profile or active_prov_profile
        effective_provider = str(effective_profile["provider"]) if effective_profile else primary_provider
        slot_info = slot_by_provider.get(effective_provider) or {}
        eff_configured = bool(effective_profile["configured"]) if effective_profile else bool(slot_info.get("configured", False))
        eff_label = (
            f"{effective_profile['name']} (UI · {effective_profile['model_name']})"
            if effective_profile
            else (slot_info.get("label") or primary_provider)
        )
        return {
            "task_id": task_id,
            "label": label,
            "module": module,
            "primary_provider": effective_provider,
            "primary_slot_label": eff_label,
            "bound_profile_id": str(bound_profile["profile_id"]) if bound_profile else None,
            "active_profile_source": (
                "ui_task_route"
                if bound_profile
                else ("ui_active_profile" if active_prov_profile else "env_fallback")
            ),
            "fallback_enabled": (
                bool(route_ov.get("fallback_enabled"))
                if isinstance(route_ov, dict)
                else fallback_enabled
            ),
            "confirm_paid_llm_required": confirm_paid_llm_required,
            "slot_configured": eff_configured,
            "slot_health_status": str(slot_info.get("health_status") or "unverified"),
            "notes": notes,
        }

    task_routing_summary: list[dict[str, Any]] = [
        _task_entry(
            "L0a_domain_wizard",
            "领域配置向导",
            "M2 领域配置",
            "deepseek",
            fallback_enabled=False,
            confirm_paid_llm_required=True,
            notes="DeepSeek 单槽直连无跨厂商 fallback，未确认返回 403",
        ),
        _task_entry(
            "object_graph_build",
            "全局标准对象建图 (身份/画像/关系)",
            "M2 对象图谱",
            "deepseek",
            fallback_enabled=False,
            confirm_paid_llm_required=True,
            notes="DeepSeek 单槽无 fallback，支持 402 自动轮转健康槽位",
        ),
        _task_entry(
            "object_edge_role_classify_v1",
            "rev=4 边角色与正负极性补标",
            "M2 对象图谱",
            "deepseek",
            fallback_enabled=False,
            confirm_paid_llm_required=True,
            notes="mode=heuristic 0 LLM；mode=llm 强制 confirm_paid_llm=true (403)",
        ),
        _task_entry(
            "news_screening",
            "新闻四通道筛选与轻导航",
            "M3 新闻情报",
            "deepseek",
            fallback_enabled=False,
            confirm_paid_llm_required=True,
            notes="手选 1–5 篇盘后触发或单篇断点重试，402 自动切健康槽位",
        ),
        _task_entry(
            "text_research_ask",
            "新闻按需多轮精读问答",
            "M3 新闻情报",
            "qwen",
            fallback_enabled=False,
            confirm_paid_llm_required=True,
            notes="默认百炼 Qwen（可显式切 DeepSeek），未确认返回 403",
        ),
        _task_entry(
            "research_event_ai_report",
            "研究事件 AI 复盘与每日简评",
            "M4 研究跟踪",
            "deepseek",
            fallback_enabled=False,
            confirm_paid_llm_required=True,
            notes="/ai-report 与 /daily-brief-comment 均强制 confirm_paid_llm=true (403)",
        ),
        _task_entry(
            "quant_copilot",
            "量化工作坊 AI 副驾四件套",
            "M9 量化工作坊",
            "deepseek",
            fallback_enabled=False,
            confirm_paid_llm_required=True,
            notes="Paper-to-Factor / 投委会诊断 / Alpha-Evolve / BL 草案强制 403 门禁",
        ),
        _task_entry(
            "single_agent_lab",
            "单 Agent 量化研究实验室",
            "M5 研究实验室",
            "deepseek",
            fallback_enabled=False,
            confirm_paid_llm_required=True,
            notes="方案 A .venv 桥接，强制 confirm_paid_llm=true 与 submit_plan 人工审批",
        ),
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": 7,
        "slots": slots,
        "task_routing_summary": task_routing_summary,
        "security_note": "仅返回脱敏槽位编号、配置布尔值、运行态健康状态与任务门禁摘要，严禁输出任何 API Key 明文或前缀。",
    }
