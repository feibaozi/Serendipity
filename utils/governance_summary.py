from __future__ import annotations

from typing import Any, Callable, Mapping

import streamlit as st

from utils.navigation import switch_page_safe

from core.domain.governance_labels import ADMIN_VIEW_LABEL, DEFAULT_FOCUS_SECTION, get_status_label


def render_governance_summary(
    report_payload: Mapping[str, Any],
    domain_id: str,
    *,
    jump_button_key: str,
    helper_text: str,
    resolve_target_page: Callable[[str], str],
) -> None:
    summary = report_payload.get("summary") or {}
    action_counts = report_payload.get("action_counts") or {}
    status_label = get_status_label(report_payload.get("derived_status") or report_payload.get("status"))
    focus_section = report_payload.get("focus_section", DEFAULT_FOCUS_SECTION)
    digest_lines = report_payload.get("digest_lines") or []
    llm_digest_text = str(report_payload.get("llm_digest_text") or "").strip()

    r1, r2, r3, r4, r5 = st.columns(5)
    r1.metric("最新报告日", report_payload.get("report_date", "--"))
    r2.metric("处理状态", status_label)
    r3.metric("新增候选数", summary.get("new_candidate_count", 0))
    r4.metric("待处理项", action_counts.get("total", 0))
    r5.metric("待回填任务", action_counts.get("followups", 0))

    st.caption(helper_text)
    for line in digest_lines[:3]:
        st.caption(line)
    if llm_digest_text:
        st.info("AI 摘要：" + llm_digest_text)

    if action_counts.get("total", 0) > 0:
        quick_col1, quick_col2 = st.columns([1, 4])
        with quick_col1:
            if st.button("前往", key=jump_button_key, width="stretch"):
                st.session_state.dw_admin_view = ADMIN_VIEW_LABEL
                st.session_state.dw_focus_domain_id = domain_id
                st.session_state.dw_governance_focus = focus_section
                switch_page_safe(resolve_target_page("07_"))
        with quick_col2:
            st.caption(f"建议优先处理 {focus_section}，系统管理页会自动定位到对应分区。")
