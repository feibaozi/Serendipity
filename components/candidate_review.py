"""Reusable candidate review widgets for chain nodes and stocks."""

from __future__ import annotations

from typing import Any, Callable

import pandas as pd
import streamlit as st

from core.domain.formal_merge import (
    approve_chain_candidate,
    approve_stock_candidate,
    reject_chain_candidate,
    reject_stock_candidate,
)
from utils.governance_feedback import set_feedback


def _short_label(value: Any, max_len: int = 80) -> str:
    text = str(value or "").strip()
    return text if len(text) <= max_len else text[: max_len - 1] + "..."


def _batch_action(
    *,
    action_label: str,
    selected_ids: list[int],
    handler: Callable[[int], dict[str, Any]],
    feedback_key: str,
) -> None:
    if not selected_ids:
        set_feedback(feedback_key, "warning", "\u8bf7\u5148\u52fe\u9009\u9700\u8981\u5904\u7406\u7684\u5019\u9009\u9879\u3002")
        return

    successes: list[str] = []
    errors: list[str] = []
    for row_id in selected_ids:
        try:
            result = handler(row_id) or {}
            label = result.get("node_name") or result.get("stock_name") or result.get("stock_code") or row_id
            successes.append(_short_label(label))
        except Exception as exc:
            errors.append(f"#{row_id}: {exc}")

    if errors:
        details = [f"\u6210\u529f\uff1a{len(successes)} \u9879", f"\u5931\u8d25\uff1a{len(errors)} \u9879"] + errors[:8]
        if len(errors) > 8:
            details.append(f"\u8fd8\u6709 {len(errors) - 8} \u9879\u9519\u8bef\u672a\u5c55\u793a")
        set_feedback(feedback_key, "error", f"{action_label}\u672a\u5168\u90e8\u5b8c\u6210\u3002", details)
    else:
        set_feedback(feedback_key, "success", f"{action_label}\u5df2\u5b8c\u6210\uff0c\u5171\u5904\u7406 {len(successes)} \u9879\u3002", successes[:8])
    st.rerun()


def render_chain_candidate_review(
    rows: list[dict[str, Any]],
    *,
    feedback_key: str,
    key_prefix: str,
    note: str,
    empty_message: str = "\u5f53\u524d\u6ca1\u6709\u5f85\u5ba1\u6279\u7684\u94fe\u8282\u70b9\u5019\u9009\u3002",
    limit: int = 20,
) -> None:
    if not rows:
        st.info(empty_message)
        return

    visible_rows = rows[:limit]
    table_rows = [
        {
            "ID": int(row.get("id") or 0),
            "\u8282\u70b9": row.get("node_name", ""),
            "\u5c42\u7ea7": row.get("target_scope", ""),
            "\u5b50\u94fe": row.get("target_subchain_id", ""),
            "\u539f\u56e0": row.get("reason", ""),
            "\u7f6e\u4fe1\u5ea6": row.get("confidence", 0),
        }
        for row in visible_rows
    ]
    option_map = {f"#{item['ID']} {item['\u8282\u70b9']} ({item['\u5c42\u7ea7']})": item["ID"] for item in table_rows if item["ID"]}
    selected_labels = st.multiselect("\u9009\u62e9\u94fe\u8282\u70b9\u5019\u9009", list(option_map.keys()), key=f"{key_prefix}_chain_select")
    selected_ids = [option_map[label] for label in selected_labels]
    st.dataframe(pd.DataFrame(table_rows), width="stretch", hide_index=True)
    c1, c2 = st.columns(2)
    if c1.button("\u5408\u5e76\u8fdb\u6b63\u5f0f\u4ea7\u4e1a\u94fe", key=f"{key_prefix}_chain_apply", width="stretch", disabled=not selected_ids):
        _batch_action(
            action_label="\u94fe\u8282\u70b9\u5019\u9009\u5408\u5e76",
            selected_ids=selected_ids,
            handler=lambda row_id: approve_chain_candidate(row_id, note=note),
            feedback_key=feedback_key,
        )
    if c2.button("\u62d2\u7edd\u94fe\u8282\u70b9", key=f"{key_prefix}_chain_reject", width="stretch", disabled=not selected_ids):
        _batch_action(
            action_label="\u94fe\u8282\u70b9\u5019\u9009\u62d2\u7edd",
            selected_ids=selected_ids,
            handler=lambda row_id: reject_chain_candidate(row_id, note=note),
            feedback_key=feedback_key,
        )


def render_stock_candidate_review(
    rows: list[dict[str, Any]],
    *,
    feedback_key: str,
    key_prefix: str,
    note: str,
    empty_message: str = "\u5f53\u524d\u6ca1\u6709\u5f85\u5ba1\u6279\u7684\u4e2a\u80a1\u5019\u9009\u3002",
    limit: int = 20,
) -> None:
    if not rows:
        st.info(empty_message)
        return

    visible_rows = rows[:limit]
    table_rows = [
        {
            "ID": int(row.get("id") or 0),
            "\u80a1\u7968": f"{row.get('stock_name', '')} {row.get('stock_code', '')}".strip(),
            "\u9898\u6750": row.get("theme_name", ""),
            "\u94fe\u8282\u70b9": row.get("chain_node_id", ""),
            "\u539f\u56e0": row.get("reason", ""),
            "\u7f6e\u4fe1\u5ea6": row.get("confidence", 0),
        }
        for row in visible_rows
    ]
    option_map = {f"#{item['ID']} {item['\u80a1\u7968']} | {item['\u9898\u6750']}": item["ID"] for item in table_rows if item["ID"]}
    selected_labels = st.multiselect("\u9009\u62e9\u4e2a\u80a1\u5019\u9009", list(option_map.keys()), key=f"{key_prefix}_stock_select")
    selected_ids = [option_map[label] for label in selected_labels]
    st.dataframe(pd.DataFrame(table_rows), width="stretch", hide_index=True)
    c1, c2 = st.columns(2)
    if c1.button("\u7eb3\u5165\u6b63\u5f0f\u8ddf\u8e2a\u6c60", key=f"{key_prefix}_stock_apply", width="stretch", disabled=not selected_ids):
        _batch_action(
            action_label="\u4e2a\u80a1\u5019\u9009\u7eb3\u5165",
            selected_ids=selected_ids,
            handler=lambda row_id: approve_stock_candidate(row_id, note=note),
            feedback_key=feedback_key,
        )
    if c2.button("\u62d2\u7edd\u4e2a\u80a1", key=f"{key_prefix}_stock_reject", width="stretch", disabled=not selected_ids):
        _batch_action(
            action_label="\u4e2a\u80a1\u5019\u9009\u62d2\u7edd",
            selected_ids=selected_ids,
            handler=lambda row_id: reject_stock_candidate(row_id, note=note),
            feedback_key=feedback_key,
        )
