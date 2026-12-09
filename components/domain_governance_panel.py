"""Governance review panel for domain management."""

import pandas as pd
import streamlit as st

from components.candidate_review import render_chain_candidate_review, render_stock_candidate_review
from core.domain.candidate_registry import (
    get_domain_governance_summary,
    list_chain_candidates,
    list_domain_change_reports,
    list_stock_candidates,
    list_theme_registry,
    refresh_domain_governance,
)
from core.domain.change_report import set_domain_change_report_status
from core.domain.followup_tasks import get_followup_summary, list_followup_tasks, set_followup_task_status
from core.domain.formal_merge import (
    approve_theme_candidate,
    reject_theme_candidate,
)
from core.domain.governance_labels import SECTION_LABELS_WITH_REPORTS
from utils.governance_feedback import FeedbackSurface, action_result_details, feedback_key, normalize_action_result, result_details, set_feedback


def _short_batch_item_label(value, max_len: int = 80) -> str:
    text = str(value or "").strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "..."


def _execute_governance_batch(action_label: str, selected_items: list, handler, *, feedback_key_value: str) -> None:
    if not selected_items:
        set_feedback(feedback_key_value, "warning", "\u8bf7\u5148\u52fe\u9009\u9700\u8981\u6279\u91cf\u5904\u7406\u7684\u5019\u9009\u9879\u3002")
        return
    successes: list[str] = []
    errors: list[str] = []
    for item in selected_items:
        try:
            handler(item)
            successes.append(_short_batch_item_label(item))
        except Exception as exc:
            errors.append(f"{_short_batch_item_label(item)}: {exc}")
    if errors:
        details = [f"\u6210\u529f\uff1a{len(successes)} \u9879", f"\u5931\u8d25\uff1a{len(errors)} \u9879"] + errors[:8]
        if len(errors) > 8:
            details.append(f"\u8fd8\u6709 {len(errors) - 8} \u9879\u9519\u8bef\u672a\u5c55\u793a")
        set_feedback(feedback_key_value, "error", f"{action_label}\u672a\u5168\u90e8\u5b8c\u6210\u3002", details)
    else:
        set_feedback(feedback_key_value, "success", f"{action_label}\u5df2\u5b8c\u6210\uff0c\u5171\u5904\u7406 {len(successes)} \u9879\u3002")
    st.rerun()


def render_governance_panel(domain_id: str) -> None:
    feedback_key_value = feedback_key(FeedbackSurface.DOMAIN_MANAGEMENT)
    summary = get_domain_governance_summary(domain_id)
    theme_counts = summary.get("themes", {})
    chain_counts = summary.get("chain_candidates", {})
    stock_counts = summary.get("stock_candidates", {})
    followup_summary = get_followup_summary(domain_id)
    followup_counts = followup_summary.get("counts", {})

    st.caption("\u6cbb\u7406\u5de5\u4f5c\u53f0")
    g1, g2, g3, g4, g5 = st.columns(5)
    g1.metric("\u6b63\u5f0f\u9898\u6750", theme_counts.get("official", 0))
    g2.metric("\u5019\u9009\u9898\u6750", theme_counts.get("candidate", 0))
    g3.metric("\u5f85\u5ba1\u94fe\u8282", chain_counts.get("pending", 0))
    g4.metric("\u5f85\u5ba1\u4e2a\u80a1", stock_counts.get("pending", 0))
    g5.metric("\u5f85\u56de\u586b\u4efb\u52a1", followup_counts.get("pending", 0))

    action_col1, action_col2 = st.columns(2)
    with action_col1:
        if st.button("\u5237\u65b0\u8fd1 7 \u65e5\u5019\u9009", key=f"governance_sync_{domain_id}", width="stretch"):
            result = refresh_domain_governance(domain_id, lookback_days=7, auto_report=True)
            theme_result = result.get("themes") or {}
            chain_result = result.get("chain_candidates") or {}
            stock_result = result.get("stock_candidates") or {}
            normalized = normalize_action_result(
                {
                    "ok": True,
                    "steps": [
                        f"\u5019\u9009\u9898\u6750\u65b0\u589e: {theme_result.get('inserted', 0)}",
                        f"\u94fe\u8282\u70b9\u65b0\u589e: {chain_result.get('inserted', 0)}",
                        f"\u4e2a\u80a1\u65b0\u589e: {stock_result.get('inserted', 0)}",
                    ],
                    "details": result_details((result.get("report") or {}).get("summary") or {}),
                }
            )
            set_feedback(feedback_key_value, "success", f"\u5df2\u5237\u65b0 {domain_id} \u7684\u6cbb\u7406\u5019\u9009\u6c60\u3002", action_result_details(normalized))
            st.rerun()
    with action_col2:
        if st.button("\u751f\u6210\u6cbb\u7406\u62a5\u544a", key=f"governance_report_{domain_id}", width="stretch"):
            report = refresh_domain_governance(domain_id, lookback_days=7, auto_report=True).get("report") or {}
            normalized = normalize_action_result({"ok": True, "details": result_details(report.get("summary") or {})})
            set_feedback(feedback_key_value, "success", f"\u5df2\u751f\u6210 {domain_id} \u7684\u6cbb\u7406\u62a5\u544a\u3002", action_result_details(normalized))
            st.rerun()

    theme_rows = list_theme_registry(domain_id, statuses=["candidate"])
    chain_rows = list_chain_candidates(domain_id, statuses=["pending"])
    stock_rows = list_stock_candidates(domain_id, statuses=["pending"])
    report_rows = list_domain_change_reports(domain_id, limit=10)
    followup_rows = list_followup_tasks(domain_id, statuses=["pending", "completed", "waived"], limit=20)

    section_labels = SECTION_LABELS_WITH_REPORTS
    selected_section = st.radio("\u6cbb\u7406\u5206\u7c7b", list(section_labels.values()), horizontal=True, key=f"governance_section_{domain_id}", label_visibility="collapsed")

    if selected_section == section_labels["themes"]:
        if not theme_rows:
            st.caption("\u5f53\u524d\u6ca1\u6709\u5f85\u5904\u7406\u5019\u9009\u9898\u6750\u3002")
            return
        options = [row["theme_name"] for row in theme_rows]
        selected = st.multiselect("\u6279\u91cf\u9009\u62e9\u5f85\u5904\u7406\u9898\u6750", options, key=f"governance_theme_batch_select_{domain_id}")
        st.dataframe(pd.DataFrame(theme_rows), width="stretch", hide_index=True)
        c1, c2 = st.columns(2)
        if c1.button("\u6279\u91cf\u901a\u8fc7\u9898\u6750", key=f"governance_theme_batch_approve_{domain_id}", width="stretch"):
            _execute_governance_batch("\u6279\u91cf\u901a\u8fc7\u9898\u6750", selected, lambda name: approve_theme_candidate(domain_id, name, note="batch approval"), feedback_key_value=feedback_key_value)
        if c2.button("\u6279\u91cf\u62d2\u7edd\u9898\u6750", key=f"governance_theme_batch_reject_{domain_id}", width="stretch"):
            _execute_governance_batch("\u6279\u91cf\u62d2\u7edd\u9898\u6750", selected, lambda name: reject_theme_candidate(domain_id, name, note="batch rejection"), feedback_key_value=feedback_key_value)

    elif selected_section == section_labels["chains"]:
        render_chain_candidate_review(
            chain_rows,
            feedback_key=feedback_key_value,
            key_prefix=f"governance_{domain_id}",
            note="系统管理批量处理链节点候选",
            empty_message="当前没有待处理链节点。",
            limit=50,
        )

    elif selected_section == section_labels["stocks"]:
        render_stock_candidate_review(
            stock_rows,
            feedback_key=feedback_key_value,
            key_prefix=f"governance_{domain_id}",
            note="系统管理批量处理个股候选",
            empty_message="当前没有待处理个股。",
            limit=50,
        )

    elif selected_section == section_labels["reports"]:
        st.caption("\u6700\u8fd1\u6cbb\u7406\u5237\u65b0\u8fd0\u884c")
        if report_rows:
            st.caption("\u6700\u8fd1\u6cbb\u7406\u5237\u65b0\u5ba1\u8ba1")
            st.dataframe(pd.DataFrame(report_rows), width="stretch", hide_index=True)
            latest = report_rows[0]
            report_id = latest.get("id")
            c1, c2 = st.columns(2)
            if c1.button("\u6807\u8bb0\u62a5\u544a\u5df2\u5904\u7406", key=f"governance_report_done_{domain_id}", width="stretch") and report_id:
                set_domain_change_report_status(int(report_id), "reviewed", note="manual review")
                st.rerun()
            if c2.button("\u6682\u4e0d\u5904\u7406\u62a5\u544a", key=f"governance_report_defer_{domain_id}", width="stretch") and report_id:
                set_domain_change_report_status(int(report_id), "deferred", note="manual defer")
                st.rerun()
        else:
            st.caption("\u5f53\u524d\u8fd8\u6ca1\u6709\u751f\u6210\u6cbb\u7406\u62a5\u544a\u3002")

    elif selected_section == section_labels["followups"]:
        if followup_rows:
            st.dataframe(pd.DataFrame(followup_rows), width="stretch", hide_index=True)
            pending = [row for row in followup_rows if row.get("status") == "pending"]
            if pending:
                option_map = {f"#{row.get('id')} {row.get('title') or row.get('entity_key')}": int(row.get("id")) for row in pending}
                selected_label = st.selectbox("\u5f85\u5904\u7406\u4efb\u52a1", list(option_map.keys()), key=f"governance_followup_select_{domain_id}")
                task_id = option_map[selected_label]
                c1, c2 = st.columns(2)
                if c1.button("\u6807\u8bb0\u4e3a\u5df2\u5b8c\u6210", key=f"governance_followup_done_{domain_id}", width="stretch"):
                    set_followup_task_status(task_id, "completed", note="manual completion")
                    st.rerun()
                if c2.button("\u6682\u4e0d\u5904\u7406", key=f"governance_followup_waive_{domain_id}", width="stretch"):
                    set_followup_task_status(task_id, "waived", note="manual waiver")
                    st.rerun()
        else:
            st.caption("\u5f53\u524d\u6ca1\u6709\u5f85\u5904\u7406\u56de\u586b\u4efb\u52a1\u3002")
