"""Shared UI helpers for governance approval feedback."""

from __future__ import annotations

from typing import Any

import streamlit as st

class FeedbackSurface:
    DASHBOARD = "dashboard"
    WORKBENCH = "workbench"
    DOMAIN_MANAGEMENT = "domain_management"
    STOCK_DESK = "stock_desk"


_FEEDBACK_KEYS = {
    FeedbackSurface.DASHBOARD: "dashboard_feedback",
    FeedbackSurface.WORKBENCH: "workbench_feedback",
    FeedbackSurface.DOMAIN_MANAGEMENT: "dw_config_feedback",
    FeedbackSurface.STOCK_DESK: "stock_desk_feedback",
}


def feedback_key(surface: str) -> str:
    """Return the canonical Streamlit session_state key for a feedback surface."""
    return _FEEDBACK_KEYS.get(str(surface or "").strip(), str(surface or "").strip())




def normalize_action_result(result: dict[str, Any] | None, *, default_ok: bool = True) -> dict[str, Any]:
    """Normalize action payloads into a common UI shape: ok, steps, errors, details."""
    payload = dict(result or {})
    errors = [str(item) for item in payload.get("errors", []) if str(item).strip()]
    steps = [str(item) for item in payload.get("steps", []) if str(item).strip()]
    details = [str(item) for item in payload.get("details", []) if str(item).strip()]

    if "ok" in payload:
        ok = bool(payload.get("ok")) and not errors
    else:
        ok = bool(default_ok) and not errors

    return {**payload, "ok": ok, "steps": steps, "errors": errors, "details": details}


def action_result_details(result: dict[str, Any] | None) -> list[str]:
    """Build stable feedback detail lines from a normalized action result."""
    payload = normalize_action_result(result)
    details = list(payload.get("details") or [])
    details.extend(payload.get("steps") or [])
    details.extend(payload.get("errors") or [])
    for key, label in [
        ("project_count", "\u9879\u76ee\u6570"),
        ("synced", "\u5df2\u540c\u6b65"),
        ("changed_count", "\u5df2\u66f4\u65b0"),
        ("processed_count", "\u5df2\u5904\u7406"),
    ]:
        if key in payload:
            details.insert(0, f"{label}: {payload.get(key)}")
    return [str(item) for item in details if str(item).strip()]


def set_feedback(key: str, level: str, message: str, details: list[str] | None = None) -> None:
    st.session_state[key] = {
        "level": level or "info",
        "message": message,
        "details": list(details or []),
    }


def render_feedback(key: str) -> None:
    payload = st.session_state.pop(key, None) or {}
    if not payload:
        return

    level = str(payload.get("level") or "info")
    message = str(payload.get("message") or "").strip()
    details = [str(item).strip() for item in (payload.get("details") or []) if str(item).strip()]
    if not message:
        return

    if level == "success":
        st.success(message)
    elif level == "warning":
        st.warning(message)
    elif level == "error":
        st.error(message)
    else:
        st.info(message)

    if details:
        with st.expander("查看处理详情", expanded=False):
            for item in details:
                st.caption(item)


def result_details(result: dict[str, Any] | None) -> list[str]:
    if not result:
        return []

    details: list[str] = []
    domain_id = result.get("domain_id")
    if domain_id:
        details.append(f"领域: {domain_id}")

    if result.get("theme_name"):
        details.append(f"题材: {result['theme_name']}")
    if result.get("node_name"):
        details.append(f"节点: {result['node_name']}")
    if result.get("stock_code") or result.get("stock_name"):
        stock_line = f"标的: {result.get('stock_name', '')} {result.get('stock_code', '')}".strip()
        details.append(stock_line)
    if result.get("target_subchain_id"):
        details.append(f"子产业链: {result['target_subchain_id']}")
    if result.get("formal_artifact"):
        details.append(f"正式配置已更新: {result['formal_artifact']}")
    if result.get("watchlist_status"):
        details.append(f"个股跟踪状态: {result['watchlist_status']}")
    if result.get("graph_backfilled"):
        details.append("图谱衍生产物已重建")
    if result.get("followup_status"):
        details.append(f"后续回填状态: {result['followup_status']}")
    if result.get("followup_task_id"):
        details.append(f"后续任务 ID: {result['followup_task_id']}")
    if result.get("report_date"):
        details.append(f"关联报告日期: {result['report_date']}")
    return details
