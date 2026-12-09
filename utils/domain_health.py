"""UI helpers for domain health banners."""

from __future__ import annotations

import streamlit as st

from core.domain.domain_health import get_domain_health_snapshot


@st.cache_data(ttl=60, show_spinner=False)
def _cached_domain_health_snapshot(domain_id: str, include_data: bool = True):
    return get_domain_health_snapshot(domain_id, include_data=include_data)


def render_domain_health_banner(domain_id: str, *, include_data: bool = True, expanded: bool = False):
    snapshot = _cached_domain_health_snapshot(domain_id, include_data=include_data)
    if snapshot["status"] == "ok":
        return snapshot

    message = (
        f"{snapshot['headline']}\u3002"
        f" \u5f53\u524d\u6709 {snapshot['error_count']} \u4e2a\u9519\u8bef\u3001{snapshot['warning_count']} \u4e2a\u8b66\u544a\uff0c"
        f"{snapshot['progress_summary']}"
    )
    if snapshot["status"] == "error":
        st.error(message)
    else:
        st.warning(message)

    next_action = str(snapshot.get("next_action") or "").strip()
    if next_action:
        st.caption(f"\u5efa\u8bae\u4e0b\u4e00\u6b65\uff1a{next_action}")

    with st.expander("\u67e5\u770b\u9886\u57df\u5065\u5eb7\u8be6\u60c5", expanded=expanded):
        readiness = snapshot.get("readiness") or {}
        label = str(readiness.get("label") or "\u672a\u8bc4\u4f30")
        readiness_message = str(readiness.get("message") or "")
        st.write(f"- \u5f53\u524d\u5c31\u7eea\u72b6\u6001\uff1a{label} {readiness_message}".strip())
        for issue in snapshot["issues"]:
            detail = f" - {issue.detail}" if issue.detail else ""
            st.write(f"- [{issue.severity}] `{issue.category}` {issue.message}{detail}")

    return snapshot
