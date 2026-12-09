"""Reusable runtime data quality panel."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st


STATUS_LABELS = {
    "ok": "\u6b63\u5e38",
    "coverage_gap": "\u8986\u76d6\u7f3a\u53e3",
    "stale": "\u6570\u636e\u504f\u65e7",
    "pending": "\u5f85\u521d\u59cb\u5316",
    "missing": "\u7f3a\u5931",
    "empty": "\u7a7a\u8868",
    "future": "\u672a\u6765\u65e5\u671f",
    "degraded": "\u964d\u7ea7\u53ef\u7528",
}

GAP_LABELS = {
    "missing_stock_daily": "\u7f3a\u884c\u60c5",
    "missing_financial_data": "\u7f3a\u8d22\u52a1",
    "missing_stock_score": "\u7f3a\u8bc4\u5206",
    "score_market_not_complete": "\u8bc4\u5206\u884c\u60c5\u8fc7\u65e7",
}

GAP_ACTION_HINTS = {
    "missing_stock_daily": "\u5148\u56de\u586b\u4e2a\u80a1\u65e5\u884c\u60c5\uff0c\u518d\u91cd\u7b97\u4e2a\u80a1\u8bc4\u5206",
    "missing_financial_data": "\u56de\u586b\u8d22\u52a1\u6570\u636e\uff0c\u518d\u91cd\u7b97\u4e2a\u80a1\u8bc4\u5206",
    "missing_stock_score": "\u751f\u6210\u4e2a\u80a1\u4e94\u7ef4\u8bc4\u5206",
    "score_market_not_complete": "\u5237\u65b0\u4e2a\u80a1\u65e5\u884c\u60c5\u540e\u91cd\u7b97\u4e2a\u80a1\u8bc4\u5206\uff0c\u6216\u8fd0\u884c\u4e2a\u80a1\u8d28\u91cf\u95f8\u95e8",
}

GAP_SEVERITY = {
    "missing_stock_daily": "blocking",
    "missing_financial_data": "blocking",
    "missing_stock_score": "blocking",
    "score_market_not_complete": "degraded",
}


def runtime_quality_label(status: str | None) -> str:
    return STATUS_LABELS.get(str(status or ""), str(status or "-"))


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return default


def _market_source_attempts_summary(attempts: Any) -> str:
    if not isinstance(attempts, list) or not attempts:
        return ""
    parts: list[str] = []
    for item in attempts[:5]:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "-")
        status = str(item.get("status") or "-")
        detail = str(item.get("detail") or item.get("error") or "")
        if detail:
            detail = detail.replace("\n", " ").strip()
            if len(detail) > 32:
                detail = f"{detail[:32]}..."
            parts.append(f"{source}:{status}({detail})")
        else:
            parts.append(f"{source}:{status}")
    remaining = len(attempts) - len(parts)
    if remaining > 0:
        parts.append(f"+{remaining}")
    return "; ".join(parts)


def _domain_display_rows(domain_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in domain_rows:
        rows.append({
            "\u72b6\u6001": runtime_quality_label(row.get("quality_status")),
            "\u9886\u57df": row.get("domain_name") or row.get("domain_id"),
            "\u9898\u6750\u70ed\u5ea6\u6700\u65b0": row.get("theme_hot_latest_date") or "-",
            "\u9898\u6750\u53ef\u4fe1\u5ea6": row.get("theme_sector_credibility") or "-",
            "\u65e5\u884c\u60c5\u652f\u6491": f"{row.get('theme_sector_coverage_pct', 0)}%",
            "\u677f\u5757\u6c60\u8986\u76d6": f"{row.get('theme_sector_universe_coverage_pct', 0)}%",
            "\u672a\u914d\u7f6e\u9898\u6750": row.get("theme_sector_unconfigured_count", 0),
            "\u4e2a\u80a1\u8bc4\u5206\u6700\u65b0": row.get("stock_score_latest_date") or "-",
            "\u8bc4\u5206\u884c\u60c5\u65e5\u671f": row.get("score_market_max_date") or "-",
            "\u8bc4\u5206\u8d22\u52a1\u65e5\u671f": row.get("score_financial_max_date") or "-",
            "\u74f6\u9888\u8bc4\u5206\u6700\u65b0": row.get("bottleneck_latest_date") or "-",
            "\u94fe\u4e0aA\u80a1": row.get("chain_ticker_count", 0),
            "\u8d22\u52a1\u8986\u76d6": f"{row.get('financial_coverage_pct', 0)}%",
            "\u4e2a\u80a1\u8986\u76d6": f"{row.get('stock_score_coverage_pct', 0)}%",
            "\u8bc4\u5206\u884c\u60c5\u5b8c\u6574": f"{row.get('score_market_complete_pct', 0)}%",
            "\u7f3a\u8d22\u52a1": row.get("financial_missing_ticker_count", 0),
            "\u7f3a\u8bc4\u5206": row.get("stock_score_missing_ticker_count", 0),
            "\u6570\u636e\u7f3a\u53e3": row.get("data_gap_count", 0),
            "\u6cbb\u7406\u5f85\u529e": _to_int(row.get("pending_chain_nodes")) + _to_int(row.get("pending_stock_candidates")) + _to_int(row.get("pending_followups")),
        })
    return rows


def _theme_sector_quality_display_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    display_rows: list[dict[str, Any]] = []
    for row in rows:
        display_rows.append({
            "\u9886\u57df": row.get("domain_id") or "-",
            "\u9898\u6750\u6700\u65b0\u65e5\u671f": row.get("theme_hot_latest_date") or "-",
            "\u70ed\u5ea6\u6765\u6e90": row.get("source_quality") or "-",
            "\u677f\u5757\u6700\u65b0\u65e5\u671f": row.get("sector_latest_date") or "-",
            "\u9898\u6750\u6570": row.get("theme_count", 0),
            "\u6709\u677f\u5757\u652f\u6491": row.get("matched_sector_count", 0),
            "\u76f4\u63a5\u547d\u4e2d": row.get("direct_match_count", 0),
            "\u522b\u540d\u547d\u4e2d": row.get("alias_match_count", 0),
            "\u677f\u5757\u6c60\u547d\u4e2d": row.get("universe_match_count", 0),
            "\u672a\u914d\u7f6e\u9898\u6750": row.get("unconfigured_theme_count", 0),
            "\u7f3a\u5f53\u65e5\u884c\u60c5": row.get("missing_sector_count", 0),
            "\u65e5\u884c\u60c5\u8986\u76d6": f"{row.get('sector_coverage_pct', 0)}%",
            "\u677f\u5757\u6c60\u8986\u76d6": f"{row.get('sector_universe_coverage_pct', 0)}%",
            "\u53ef\u4fe1\u5ea6": row.get("credibility") or "-",
            "\u539f\u56e0": row.get("reason") or "-",
            "\u547d\u4e2d\u6837\u672c": row.get("matched_examples") or "-",
            "\u677f\u5757\u6c60\u6837\u672c": row.get("universe_examples") or "-",
            "\u672a\u914d\u7f6e\u6837\u672c": row.get("unconfigured_examples") or "-",
            "\u7f3a\u5931\u6837\u672c": row.get("missing_examples") or "-",
        })
    return display_rows


def _theme_sector_alias_suggestion_rows(theme_sector_quality_rows: list[dict[str, Any]], *, limit_per_theme: int = 3) -> list[dict[str, Any]]:
    try:
        from db.connection import get_conn
        from core.theme.sector_aliases import sector_alias_quality_tier, suggest_sector_aliases
        from core.theme.sector_universe import list_sector_universe_names

        conn = get_conn()
        try:
            sector_names = sorted(list_sector_universe_names(conn))
        finally:
            conn.close()
    except Exception:
        return []

    rows: list[dict[str, Any]] = []
    for quality in theme_sector_quality_rows:
        domain_id = str(quality.get("domain_id") or "")
        themes = quality.get("unconfigured_themes") or []
        if isinstance(themes, str):
            themes = [item.strip() for item in themes.split(",") if item.strip()]
        for theme in themes:
            suggestions = suggest_sector_aliases(str(theme), sector_names, limit=limit_per_theme)
            if not suggestions:
                rows.append({
                    "\u91c7\u7eb3": False,
                    "\u9886\u57df": domain_id,
                    "\u9898\u6750": str(theme),
                    "\u5efa\u8bae\u677f\u5757": "",
                    "\u7f6e\u4fe1\u5ea6": 0.0,
                    "\u5efa\u8bae\u5c42\u7ea7": sector_alias_quality_tier(0.0, "no_candidate"),
                    "\u539f\u56e0": "no_candidate",
                })
                continue
            for suggestion in suggestions:
                rows.append({
                    "\u91c7\u7eb3": False,
                    "\u9886\u57df": domain_id,
                    "\u9898\u6750": str(theme),
                    "\u5efa\u8bae\u677f\u5757": suggestion.get("sector_alias") or "",
                    "\u7f6e\u4fe1\u5ea6": suggestion.get("confidence") or 0.0,
                    "\u5efa\u8bae\u5c42\u7ea7": suggestion.get("quality_tier") or sector_alias_quality_tier(suggestion.get("confidence"), suggestion.get("reason") or ""),
                    "\u539f\u56e0": suggestion.get("reason") or "",
                })
    return rows


def _prepare_theme_sector_alias_editor_df(
    suggestion_rows: list[dict[str, Any]],
    *,
    selected_domains: list[str] | None = None,
    selected_tiers: list[str] | None = None,
    low_coverage_domains: set[str] | None = None,
    only_low_coverage: bool = False,
    auto_select_high: bool = False,
) -> pd.DataFrame:
    df = pd.DataFrame(suggestion_rows)
    if df.empty:
        return df
    domain_col = "\u9886\u57df"
    tier_col = "\u5efa\u8bae\u5c42\u7ea7"
    accept_col = "\u91c7\u7eb3"
    alias_col = "\u5efa\u8bae\u677f\u5757"
    if selected_domains and domain_col in df.columns:
        df = df[df[domain_col].isin(selected_domains)].copy()
    if only_low_coverage and low_coverage_domains and domain_col in df.columns:
        df = df[df[domain_col].isin(low_coverage_domains)].copy()
    if selected_tiers and tier_col in df.columns:
        df = df[df[tier_col].isin(selected_tiers)].copy()
    if auto_select_high and not df.empty and {accept_col, tier_col, alias_col}.issubset(df.columns):
        df.loc[(df[tier_col] == "high") & (df[alias_col].astype(str).str.len() > 0), accept_col] = True
    return df


def _theme_sector_alias_accepted_records(edited: pd.DataFrame) -> list[dict[str, Any]]:
    if not isinstance(edited, pd.DataFrame) or edited.empty:
        return []
    accept_col = "\u91c7\u7eb3"
    domain_col = "\u9886\u57df"
    theme_col = "\u9898\u6750"
    alias_col = "\u5efa\u8bae\u677f\u5757"
    confidence_col = "\u7f6e\u4fe1\u5ea6"
    tier_col = "\u5efa\u8bae\u5c42\u7ea7"
    required_cols = {accept_col, domain_col, theme_col, alias_col, tier_col}
    if not required_cols.issubset(edited.columns):
        return []

    selected = edited[edited[accept_col] == True].copy()
    records: list[dict[str, Any]] = []
    for _, row in selected.iterrows():
        tier = str(row.get(tier_col) or "").strip()
        alias = str(row.get(alias_col) or "").strip()
        domain_id = str(row.get(domain_col) or "").strip()
        theme_name = str(row.get(theme_col) or "").strip()
        if tier not in {"high", "medium"} or not alias or not domain_id or not theme_name:
            continue
        try:
            confidence = float(row.get(confidence_col) or 0)
        except (TypeError, ValueError):
            confidence = 0.0
        records.append({
            "domain_id": domain_id,
            "theme_name": theme_name,
            "sector_aliases": [alias],
            "confidence": confidence,
            "source": "ui_suggestion",
        })
    return records


def _theme_sector_coverage_by_domain(theme_sector_quality_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    coverage: dict[str, dict[str, Any]] = {}
    for row in theme_sector_quality_rows:
        domain_id = str(row.get("domain_id") or "").strip()
        if not domain_id:
            continue
        coverage[domain_id] = {
            "sector_coverage_pct": float(row.get("sector_coverage_pct") or 0),
            "sector_universe_coverage_pct": float(row.get("sector_universe_coverage_pct") or 0),
            "unconfigured_theme_count": int(row.get("unconfigured_theme_count") or 0),
        }
    return coverage


def _theme_sector_alias_change_rows(
    before: dict[str, dict[str, Any]],
    after: dict[str, dict[str, Any]],
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    touched: dict[str, int] = {}
    for record in records:
        domain_id = str(record.get("domain_id") or "").strip()
        if domain_id:
            touched[domain_id] = touched.get(domain_id, 0) + 1
    rows: list[dict[str, Any]] = []
    for domain_id in sorted(touched):
        before_row = before.get(domain_id, {})
        after_row = after.get(domain_id, {})
        rows.append({
            "\u9886\u57df": domain_id,
            "\u5199\u5165\u9898\u6750": touched[domain_id],
            "\u65e5\u884c\u60c5\u8986\u76d6\u524d": f"{before_row.get('sector_coverage_pct', 0)}%",
            "\u65e5\u884c\u60c5\u8986\u76d6\u540e": f"{after_row.get('sector_coverage_pct', 0)}%",
            "\u677f\u5757\u6c60\u8986\u76d6\u524d": f"{before_row.get('sector_universe_coverage_pct', 0)}%",
            "\u677f\u5757\u6c60\u8986\u76d6\u540e": f"{after_row.get('sector_universe_coverage_pct', 0)}%",
            "\u672a\u914d\u7f6e\u9898\u6750\u524d": before_row.get("unconfigured_theme_count", 0),
            "\u672a\u914d\u7f6e\u9898\u6750\u540e": after_row.get("unconfigured_theme_count", 0),
        })
    return rows


def _render_theme_sector_alias_governance(theme_sector_quality_rows: list[dict[str, Any]], *, key_prefix: str) -> None:
    suggestion_rows = _theme_sector_alias_suggestion_rows(theme_sector_quality_rows)
    if not suggestion_rows:
        st.caption("\u6682\u65e0\u9700\u8981\u8865\u5145\u7684\u9898\u6750-\u677f\u5757\u522b\u540d\u5efa\u8bae\u3002")
        return
    st.markdown("##### \u9898\u6750-\u677f\u5757\u522b\u540d\u5efa\u8bae")
    st.caption("\u7cfb\u7edf\u6839\u636e\u677f\u5757\u6c60\u540d\u79f0\u76f8\u4f3c\u5ea6\u751f\u6210\u5019\u9009\u522b\u540d\uff1b\u5efa\u8bae\u5148\u5ba1\u9605\uff0c\u518d\u6279\u91cf\u91c7\u7eb3\u3002")
    raw_suggestion_df = pd.DataFrame(suggestion_rows)
    tier_counts = raw_suggestion_df["\u5efa\u8bae\u5c42\u7ea7"].value_counts().to_dict() if "\u5efa\u8bae\u5c42\u7ea7" in raw_suggestion_df.columns else {}
    st.caption(f"\u9ad8\u7f6e\u4fe1 {tier_counts.get('high', 0)} / \u4e2d\u7f6e\u4fe1 {tier_counts.get('medium', 0)} / \u4f4e\u7f6e\u4fe1 {tier_counts.get('low', 0)} / \u65e0\u5019\u9009 {tier_counts.get('none', 0)}")
    domain_options = sorted(raw_suggestion_df["\u9886\u57df"].dropna().astype(str).unique().tolist()) if "\u9886\u57df" in raw_suggestion_df.columns else []
    low_coverage_domains = {
        str(row.get("domain_id") or "")
        for row in theme_sector_quality_rows
        if float(row.get("sector_coverage_pct") or 0) < 60 and int(row.get("unconfigured_theme_count") or 0) > 0
    }
    filter_col, tier_col, action_col = st.columns([1.4, 1.2, 1.0])
    selected_domains = filter_col.multiselect(
        "\u9886\u57df\u7b5b\u9009",
        options=domain_options,
        default=domain_options,
        key=f"{key_prefix}_theme_sector_alias_domains",
    )
    tier_options = tier_col.multiselect(
        "\u663e\u793a\u5c42\u7ea7",
        options=["high", "medium", "low", "none"],
        default=["high", "medium"],
        key=f"{key_prefix}_theme_sector_alias_tiers",
    )
    only_low_coverage = action_col.checkbox(
        "\u4ec5\u4f4e\u8986\u76d6\u9886\u57df",
        value=False,
        key=f"{key_prefix}_theme_sector_alias_only_low_coverage",
    )
    auto_select_high = action_col.checkbox(
        "\u9ad8\u7f6e\u4fe1\u9ed8\u8ba4\u52fe\u9009",
        value=False,
        key=f"{key_prefix}_theme_sector_alias_auto_select_high",
    )
    suggestion_df = _prepare_theme_sector_alias_editor_df(
        suggestion_rows,
        selected_domains=selected_domains,
        selected_tiers=tier_options,
        low_coverage_domains=low_coverage_domains,
        only_low_coverage=only_low_coverage,
        auto_select_high=auto_select_high,
    )
    if suggestion_df.empty:
        st.caption("\u5f53\u524d\u7b5b\u9009\u6761\u4ef6\u4e0b\u6ca1\u6709\u5019\u9009\u522b\u540d\u3002")
        return
    edited = st.data_editor(
        suggestion_df,
        key=f"{key_prefix}_theme_sector_alias_editor",
        width="stretch",
        hide_index=True,
        column_config={
            "\u91c7\u7eb3": st.column_config.CheckboxColumn("\u91c7\u7eb3"),
            "\u7f6e\u4fe1\u5ea6": st.column_config.NumberColumn("\u7f6e\u4fe1\u5ea6", min_value=0.0, max_value=1.0, step=0.01),
        },
        disabled=["\u9886\u57df", "\u9898\u6750", "\u5efa\u8bae\u677f\u5757", "\u7f6e\u4fe1\u5ea6", "\u5efa\u8bae\u5c42\u7ea7", "\u539f\u56e0"],
    )
    result_key = f"{key_prefix}_theme_sector_alias_accept_result"
    if st.button("\u6279\u91cf\u5199\u5165\u9009\u4e2d\u522b\u540d", key=f"{key_prefix}_accept_theme_sector_aliases", width="stretch"):
        records = _theme_sector_alias_accepted_records(edited)
        if not records:
            st.warning("\u8bf7\u5148\u52fe\u9009\u81f3\u5c11\u4e00\u6761\u9ad8/\u4e2d\u7f6e\u4fe1\u4e14\u5e26\u6709\u5efa\u8bae\u677f\u5757\u7684\u8bb0\u5f55\u3002")
            return
        from core.runtime_status import get_runtime_status
        from core.theme.sector_aliases import upsert_theme_sector_alias_records
        from core.theme.sector_universe import upsert_sector_universe_from_alias_config
        from db.connection import get_conn

        before = _theme_sector_coverage_by_domain(theme_sector_quality_rows)
        changed = upsert_theme_sector_alias_records(records)
        conn = get_conn()
        try:
            upsert_sector_universe_from_alias_config(conn)
            conn.commit()
        finally:
            conn.close()
        fresh_runtime = get_runtime_status()
        after_rows = ((fresh_runtime.get("quality_panel") or {}).get("theme_sector_quality_rows") or [])
        after = _theme_sector_coverage_by_domain(after_rows)
        changes = _theme_sector_alias_change_rows(before, after, records)
        st.session_state[result_key] = {"changed": changed, "record_count": len(records), "changes": changes}

    result = st.session_state.get(result_key)
    if isinstance(result, dict):
        st.success(f"\u5df2\u5199\u5165 {result.get('changed', 0)} \u4e2a\u9898\u6750\u7684\u677f\u5757\u522b\u540d\uff1b\u672c\u6b21\u91c7\u7eb3 {result.get('record_count', 0)} \u6761\u9ad8/\u4e2d\u7f6e\u4fe1\u5efa\u8bae\u3002")
        changes = result.get("changes") or []
        if changes:
            st.dataframe(pd.DataFrame(changes), width="stretch", hide_index=True)

def render_theme_sector_alias_governance_panel(*, key_prefix: str = "theme_sector_alias_governance") -> None:
    st.markdown("#### \u9898\u6750-\u677f\u5757\u6620\u5c04\u6cbb\u7406")
    try:
        from core.runtime_status import get_runtime_status

        runtime = get_runtime_status()
    except Exception as exc:
        st.warning(f"\u6682\u65f6\u65e0\u6cd5\u52a0\u8f7d\u9898\u6750-\u677f\u5757\u8bca\u65ad\u7ed3\u679c\uff1a{exc}")
        return
    rows = ((runtime.get("quality_panel") or {}).get("theme_sector_quality_rows") or [])
    if rows:
        _render_theme_sector_alias_governance(rows, key_prefix=key_prefix)
    else:
        st.info("\u6682\u65e0\u53ef\u7528\u7684\u9898\u6750-\u677f\u5757\u8986\u76d6\u8bca\u65ad\u7ed3\u679c\uff1b\u5148\u6267\u884c\u4e00\u952e\u66f4\u65b0\u6216\u751f\u6210\u9898\u6750\u70ed\u5ea6\u540e\u518d\u5904\u7406\u522b\u540d\u3002")


def _gap_summary_rows(data_gap_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in data_gap_rows:
        gap_type = str(row.get("gap_type") or "unknown")
        item = grouped.setdefault(gap_type, {"domains": set(), "stocks": set(), "nodes": set(), "count": 0})
        item["count"] += 1
        if row.get("domain_id"):
            item["domains"].add(str(row.get("domain_id")))
        if row.get("stock_code"):
            item["stocks"].add(str(row.get("stock_code")))
        node_key = row.get("node_id") or row.get("node_name")
        if node_key:
            item["nodes"].add(str(node_key))
    rows: list[dict[str, Any]] = []
    for gap_type, item in sorted(grouped.items(), key=lambda kv: (-int(kv[1]["count"]), kv[0])):
        rows.append({
            "\u7f3a\u53e3\u7c7b\u578b": GAP_LABELS.get(gap_type, gap_type),
            "\u4e25\u91cd\u6027": GAP_SEVERITY.get(gap_type, "unknown"),
            "\u660e\u7ec6\u6570": item["count"],
            "\u5f71\u54cd\u9886\u57df": len(item["domains"]),
            "\u5f71\u54cd\u4e2a\u80a1": len(item["stocks"]),
            "\u5f71\u54cd\u8282\u70b9": len(item["nodes"]),
            "\u5efa\u8bae\u52a8\u4f5c": GAP_ACTION_HINTS.get(gap_type, "\u67e5\u770b\u660e\u7ec6\u5e76\u8865\u9f50\u5bf9\u5e94\u6570\u636e"),
        })
    return rows


def _data_gap_overview(data_gap_rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary = _gap_summary_rows(data_gap_rows)
    blocking = sum(int(row.get("\u660e\u7ec6\u6570") or 0) for row in summary if row.get("\u4e25\u91cd\u6027") == "blocking")
    degraded = sum(int(row.get("\u660e\u7ec6\u6570") or 0) for row in summary if row.get("\u4e25\u91cd\u6027") == "degraded")
    return {
        "total": len(data_gap_rows),
        "blocking": blocking,
        "degraded": degraded,
        "summary_rows": summary,
    }


def _gap_display_rows(data_gap_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in data_gap_rows:
        rows.append({
            "\u7c7b\u578b": GAP_LABELS.get(row.get("gap_type"), row.get("gap_type")),
            "\u9886\u57df": row.get("domain_id"),
            "\u4ee3\u7801": row.get("stock_code"),
            "\u540d\u79f0": row.get("stock_name"),
            "\u94fe\u8282\u70b9": row.get("node_name") or row.get("node_id"),
            "\u6700\u65b0\u65e5\u671f": row.get("latest_date") or "-",
            "\u4e25\u91cd\u6027": GAP_SEVERITY.get(str(row.get("gap_type") or ""), "unknown"),
            "\u5efa\u8bae\u52a8\u4f5c": GAP_ACTION_HINTS.get(str(row.get("gap_type") or ""), ""),
            "\u8bf4\u660e": row.get("detail") or "",
        })
    return rows


def _gate_display_rows(stock_quality_gate_runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in stock_quality_gate_runs:
        rows.append({
            "\u8fd0\u884c\u65e5\u671f": row.get("run_date") or "-",
            "\u66f4\u65b0\u65f6\u95f4": row.get("updated_at") or "-",
            "\u72b6\u6001": row.get("status") or "-",
            "\u9886\u57df\u6570": row.get("domain_count", 0),
            "\u5df2\u4fee\u590d": row.get("repaired_count", 0),
            "\u5df2\u8df3\u8fc7": row.get("skipped_count", 0),
            "\u5f02\u5e38": row.get("error_count", 0),
            "\u9519\u8bef": row.get("error_text") or "",
        })
    return rows


def _table_action_hint(table: str, status: str) -> str:
    if status == "ok":
        return "-"
    if table == "task_queue":
        return "\u8fd0\u884c\u4e00\u952e\u66f4\u65b0\uff0c\u7cfb\u7edf\u4f1a\u81ea\u52a8\u786e\u4fdd\u57fa\u7840\u8868\u7ed3\u6784"
    if table in {"news_flash", "block_trade", "international_signal"}:
        return "\u8fd0\u884c\u4e00\u952e\u66f4\u65b0\uff1b\u82e5\u5931\u8d25\uff0c\u67e5\u770b\u6700\u8fd1\u66f4\u65b0\u8bb0\u5f55\u5e76\u91cd\u8bd5\u5931\u8d25\u6b65\u9aa4"
    if table == "financial_data":
        return "\u6309\u8d22\u62a5\u9891\u7387\u68c0\u67e5\uff0c\u4f18\u5148\u5173\u6ce8\u94fe\u4e0a\u4e2a\u80a1\u8986\u76d6\u7387"
    return "\u8fd0\u884c\u4e00\u952e\u66f4\u65b0\u6216\u68c0\u67e5\u5bf9\u5e94\u6570\u636e\u6e90"


def _table_display_rows(table_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in table_rows:
        table = str(row.get("table") or "")
        status = str(row.get("status") or "")
        rows.append({
            "\u72b6\u6001": runtime_quality_label(row.get("status")),
            "\u8fd0\u884c\u8868": table,
            "\u6700\u65b0\u65e5\u671f": row.get("last_date") or "-",
            "\u65e5\u671f\u5b57\u6bb5": row.get("date_column") or "-",
            "\u884c\u6570": row.get("rows", 0),
            "\u6309\u9886\u57df": "\u662f" if row.get("domain_scoped") else "\u5426",
            "\u5efa\u8bae\u52a8\u4f5c": _table_action_hint(table, status),
        })
    return rows

def _decode_step_result(item: dict[str, Any]) -> dict[str, Any]:
    raw = item.get("result_json") or "{}"
    if isinstance(raw, dict):
        return raw
    try:
        import json

        parsed = json.loads(str(raw or "{}"))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _step_log_display_rows(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in steps:
        parsed = _decode_step_result(item)
        rows.append({
            "\u6b65\u9aa4": item.get("step_name") or item.get("step") or item.get("table") or "-",
            "\u72b6\u6001": item.get("status") or "-",
            "\u5f00\u59cb\u65f6\u95f4": item.get("started_at") or "-",
            "\u5b8c\u6210\u65f6\u95f4": item.get("completed_at") or "-",
            "\u6700\u65b0\u65e5\u671f": item.get("latest_date") or "-",
            "\u6293\u53d6\u884c\u6570": parsed.get("fetched_rows", "-"),
            "\u5199\u5165\u884c\u6570": item.get("rows_written", "-") if item.get("rows_written") is not None else "-",
            "\u6570\u636e\u6e90": item.get("source") or "-",
            "\u8d28\u91cf": item.get("quality_status") or "-",
            "\u884c\u60c5\u6e90\u94fe\u8def": _market_source_attempts_summary(parsed.get("attempts")),
            "\u8bf4\u660e": parsed.get("detail") or "",
            "\u9519\u8bef": item.get("error_text") or item.get("error") or "",
        })
    return rows


TASK_TYPE_LABELS = {
    "daily_data_sync": "\u65e5\u9891\u884c\u60c5/\u8d22\u52a1\u540c\u6b65",
    "stock_quality_gate": "\u4e2a\u80a1\u8d28\u91cf\u95f8\u95e8",
}


def _latest_task_time(row: dict[str, Any]) -> str:
    return str(row.get("completed_at") or row.get("started_at") or row.get("created_at") or "-")


def _task_queue_health_summary_rows(task_rows_by_type: dict[str, list[dict[str, Any]]], *, worker_status: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for task_type, label in TASK_TYPE_LABELS.items():
        task_rows = task_rows_by_type.get(task_type) or []
        pending = sum(1 for row in task_rows if str(row.get("status") or "") == "pending")
        running = sum(1 for row in task_rows if str(row.get("status") or "") == "running")
        failed = sum(1 for row in task_rows if str(row.get("status") or "") == "failed")
        skipped = sum(1 for row in task_rows if str(row.get("status") or "") == "skipped")
        archived = sum(1 for row in task_rows if str(row.get("status") or "") == "archived")
        latest_success = next((row for row in task_rows if str(row.get("status") or "") == "done"), None)
        latest_failed = next((row for row in task_rows if str(row.get("status") or "") == "failed"), None)

        if failed > 0:
            health = "\u9700\u8981\u5904\u7406"
            action = "\u91cd\u8bd5\u5931\u8d25\u4efb\u52a1"
        elif running > 0 and worker_status != "ok":
            health = "\u7591\u4f3c\u4e2d\u65ad"
            action = "\u786e\u8ba4 Worker \u540e\u6062\u590d\u4e2d\u65ad\u4efb\u52a1"
        elif pending > 0 and worker_status != "ok":
            health = "\u7b49\u5f85 Worker"
            action = "\u542f\u52a8 Worker"
        elif pending > 0 or running > 0:
            health = "\u6267\u884c\u4e2d"
            action = "\u7b49\u5f85\u6267\u884c\u5b8c\u6210"
        elif latest_success:
            acceptance = _daily_data_sync_acceptance(latest_success) if task_type == "daily_data_sync" else {"status": "\u5408\u683c"}
            acceptance_status = str(acceptance.get("status") or "")
            if task_type == "daily_data_sync" and acceptance_status != "\u5408\u683c":
                health = acceptance_status or "\u9700\u8981\u590d\u6838"
                action = "\u67e5\u770b\u9a8c\u6536\u8bf4\u660e\u6216\u91cd\u65b0\u6267\u884c"
            else:
                health = "\u6b63\u5e38"
                action = "\u65e0\u9700\u5904\u7406"
        else:
            health = "\u672a\u8fd0\u884c"
            action = "\u6309\u9700\u63d0\u4ea4\u4efb\u52a1"

        rows.append({
            "\u540e\u53f0\u4efb\u52a1": label,
            "\u5065\u5eb7\u72b6\u6001": health,
            "\u5f85\u6267\u884c": pending,
            "\u8fd0\u884c\u4e2d": running,
            "\u5931\u8d25": failed,
            "\u5df2\u8df3\u8fc7": skipped,
            "\u5df2\u5f52\u6863": archived,
            "\u6700\u8fd1\u6210\u529f": _latest_task_time(latest_success) if latest_success else "-",
            "\u6700\u8fd1\u5931\u8d25": _latest_task_time(latest_failed) if latest_failed else "-",
            "\u5931\u8d25\u539f\u56e0": str((latest_failed or {}).get("error_message") or "")[:120],
            "\u5efa\u8bae\u52a8\u4f5c": action,
        })
    return rows


def _render_worker_execution_status(runtime: dict[str, Any]) -> None:
    worker = runtime.get("worker_health") or {}
    task_counts = runtime.get("task_counts") or {}
    status = str(worker.get("status") or "offline")
    if status == "ok":
        label = "\u5728\u7ebf"
    elif status == "warning":
        label = "\u5f02\u5e38"
    else:
        label = "\u672a\u8fde\u63a5"

    cols = st.columns(4)
    cols[0].metric("\u540e\u53f0 Worker", label)
    cols[1].metric("\u6392\u961f\u4efb\u52a1", task_counts.get("pending", 0))
    cols[2].metric("\u8fd0\u884c\u4e2d", task_counts.get("running", 0))
    cols[3].metric("\u5931\u8d25\u4efb\u52a1", task_counts.get("failed", 0))

    action_cols = st.columns([1, 1, 2])
    if action_cols[0].button("\u91cd\u65b0\u68c0\u6d4b Worker", key="runtime_worker_recheck", width="stretch"):
        st.rerun()

    if status != "ok":
        st.warning("\u540e\u53f0 Worker \u672a\u8fde\u63a5\uff1a\u6df1\u5ea6\u4e2a\u80a1\u8d28\u91cf\u95f8\u95e8\u7b49\u540e\u53f0\u4efb\u52a1\u53ef\u4ee5\u63d0\u4ea4\uff0c\u4f46\u9700\u8981 Worker \u5728\u7ebf\u540e\u624d\u4f1a\u6267\u884c\u3002")
        if action_cols[1].button("\u542f\u52a8 Worker", key="runtime_worker_start", width="stretch"):
            try:
                from core.worker.control import start_local_worker

                with st.spinner("\u6b63\u5728\u542f\u52a8 Worker \u5e76\u6267\u884c\u5065\u5eb7\u68c0\u67e5..."):
                    result = start_local_worker()
                if result.get("status") in {"started", "already_running"}:
                    st.success("Worker \u5df2\u5728\u7ebf\uff0c\u540e\u53f0\u4efb\u52a1\u53ef\u4ee5\u7ee7\u7eed\u6267\u884c\u3002")
                    st.rerun()
                else:
                    st.error(f"Worker \u542f\u52a8\u5931\u8d25\uff1a{result.get('error') or '-'}")
                    st.caption("\u53ef\u68c0\u67e5 logs/worker_control.log \u6216\u4f7f\u7528 start_serendipity.cmd / python run.py --mode dual \u542f\u52a8\u3002")
            except Exception as exc:
                st.error(f"Worker \u542f\u52a8\u5931\u8d25\uff1a{exc}")
    else:
        action_cols[1].success("Worker \u5065\u5eb7")


def _render_stock_basic_refresh_panel(key_prefix: str) -> None:
    result_key = f"{key_prefix}_stock_basic_refresh_result"
    with st.expander("\u80a1\u7968\u4e3b\u6570\u636e", expanded=False):
        st.caption("\u7ef4\u62a4\u80a1\u7968\u4ee3\u7801\u3001\u80a1\u7968\u540d\u79f0\u3001\u4ea4\u6613\u6240\u4e0e Tushare \u4ee3\u7801\u6620\u5c04\uff1b\u7528\u4e8e\u4e2a\u80a1\u5019\u9009\u3001\u884c\u60c5\u3001\u8d22\u52a1\u548c\u8bc4\u5206\u8868\u7684\u540d\u79f0\u7edf\u4e00\u56de\u586b\u3002")
        col_run, col_status = st.columns([1.1, 2.9])
        if col_run.button("\u5237\u65b0\u80a1\u7968\u4e3b\u6570\u636e", key=f"{key_prefix}_refresh_stock_basic", width="stretch"):
            with st.spinner("\u6b63\u5728\u5237\u65b0\u80a1\u7968\u4e3b\u6570\u636e\u5e76\u56de\u586b\u7a7a\u80a1\u7968\u540d\u79f0..."):
                try:
                    from core.data_update import refresh_stock_basic
                    from core.runtime_status import get_runtime_status

                    st.session_state[result_key] = refresh_stock_basic()
                    st.session_state[f"{key_prefix}_runtime_after_stock_basic"] = get_runtime_status()
                except Exception as exc:
                    st.session_state[result_key] = {"status": "failed", "error": str(exc)}
        try:
            from db.connection import get_conn

            conn = get_conn()
            try:
                row = conn.execute("SELECT COUNT(*), MAX(updated_at) FROM stock_basic").fetchone()
                count = int(row[0] or 0) if row else 0
                latest = str(row[1] or "")[:19] if row else ""
            finally:
                conn.close()
            col_status.caption(f"\u5f53\u524d\u4e3b\u6570\u636e\uff1a{count} \u6761\uff1b\u6700\u8fd1\u66f4\u65b0\uff1a{latest or '-'}")
        except Exception as exc:
            col_status.caption(f"\u5f53\u524d\u4e3b\u6570\u636e\u6682\u4e0d\u53ef\u8bfb\uff1a{exc}")

        result = st.session_state.get(result_key) or {}
        if result:
            if result.get("status") == "success":
                st.success(f"\u80a1\u7968\u4e3b\u6570\u636e\u5df2\u5237\u65b0\uff1a{result.get('table_rows', 0)} \u6761\uff0c\u56de\u586b {result.get('backfilled_rows', 0)} \u884c\u3002")
            else:
                st.error(f"\u80a1\u7968\u4e3b\u6570\u636e\u5237\u65b0\u5931\u8d25\uff1a{result.get('error') or '-'}")
            st.json(result, expanded=False)

def _render_data_update_run_logs(key_prefix: str) -> None:
    try:
        from core.data_update import list_data_update_runs, retry_failed_data_update_steps
        from core.runtime_status import get_runtime_status
    except Exception as exc:
        st.warning(f"\u66f4\u65b0\u8bb0\u5f55\u6682\u4e0d\u53ef\u7528\uff1a{exc}")
        return

    runs = list_data_update_runs(limit=5)
    with st.expander("\u6700\u8fd1\u4e00\u952e\u66f4\u65b0\u8bb0\u5f55", expanded=bool(runs and runs[0].get("status") == "failed")):
        if not runs:
            st.info("\u8fd8\u6ca1\u6709\u4e00\u952e\u66f4\u65b0\u8fd0\u884c\u8bb0\u5f55\u3002")
            return
        summary_rows = []
        for row in runs:
            summary_rows.append({
                "Run ID": row.get("run_id"),
                "\u8fd0\u884c\u65e5\u671f": row.get("run_date"),
                "\u72b6\u6001": row.get("status"),
                "\u5f00\u59cb\u65f6\u95f4": row.get("started_at") or "-",
                "\u5b8c\u6210\u65f6\u95f4": row.get("completed_at") or "-",
                "\u5931\u8d25\u6b65\u9aa4": row.get("failed_count", 0),
            })
        st.dataframe(pd.DataFrame(summary_rows), width="stretch", hide_index=True)

        latest = runs[0]
        failed_steps = [step for step in latest.get("steps") or [] if step.get("status") == "failed"]
        if failed_steps:
            if st.button(
                "\u53ea\u91cd\u8bd5\u6700\u8fd1\u5931\u8d25\u6b65\u9aa4",
                key=f"{key_prefix}_retry_failed_update_steps",
                width="stretch",
            ):
                with st.spinner("\u6b63\u5728\u91cd\u8bd5\u5931\u8d25\u6b65\u9aa4..."):
                    st.session_state[f"{key_prefix}_one_click_update_result"] = retry_failed_data_update_steps(str(latest.get("run_id") or ""))
                    st.session_state[f"{key_prefix}_runtime_after_retry"] = get_runtime_status()
                st.rerun()
        st.caption("\u6700\u8fd1\u4e00\u6b21\u8fd0\u884c\u6b65\u9aa4\u660e\u7ec6")
        step_df = pd.DataFrame(_step_log_display_rows(latest.get("steps") or []))
        if not step_df.empty:
            step_df = step_df.astype(str)
        st.dataframe(step_df, width="stretch", hide_index=True)



CREDIBILITY_LABELS = {
    "trusted": "\u5b9e\u65f6\u53ef\u4fe1",
    "delayed_trusted": "\u5ef6\u8fdf\u53ef\u4fe1",
    "cached_fallback": "\u7f13\u5b58\u56de\u9000",
    "partial": "\u90e8\u5206\u53ef\u4fe1",
    "missing": "\u7f3a\u5931",
    "abnormal": "\u5f02\u5e38",
}


def _market_snapshot_field_display_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    display_rows: list[dict[str, Any]] = []
    for row in rows:
        display_rows.append({
            "\u5b57\u6bb5": row.get("field") or "-",
            "\u5f53\u524d\u503c": row.get("value") if row.get("value") not in {None, ""} else "-",
            "\u53ef\u4fe1\u5ea6": row.get("credibility") or "-",
            "\u539f\u56e0": row.get("reason") or "-",
            "\u6570\u636e\u65e5\u671f": row.get("date") or "-",
            "\u6765\u6e90": row.get("source") or "-",
            "\u6765\u6e90\u5206\u7ea7": row.get("source_tier") or "-",
        })
    return display_rows


def _diagnostic_display_rows(rows: list[dict[str, Any]], *, row_type: str) -> list[dict[str, Any]]:
    display_rows: list[dict[str, Any]] = []
    for row in rows:
        if row_type == "dns":
            display_rows.append({
                "\u6570\u636e\u6e90": row.get("name") or row.get("source") or "-",
                "\u57df\u540d": row.get("host") or "-",
                "\u89e3\u6790\u5668": row.get("resolver") or "-",
                "\u72b6\u6001": row.get("status") or "-",
                "\u5730\u5740\u6837\u672c": ", ".join(row.get("addresses") or []) or "-",
                "\u8017\u65f6": f"{row.get('latency_ms', 0)} ms",
                "\u9519\u8bef": row.get("error") or "-",
            })
        else:
            display_rows.append({
                "\u6570\u636e\u6e90": row.get("name") or row.get("source") or "-",
                "\u57df\u540d": row.get("host") or "-",
                "\u72b6\u6001": row.get("status") or "-",
                "HTTP": row.get("http_status") or "-",
                "\u8017\u65f6": f"{row.get('latency_ms', 0)} ms",
                "\u6837\u672c\u5b57\u8282": row.get("bytes_sampled", 0),
                "\u9519\u8bef": row.get("error") or "-",
            })
    return display_rows


def _render_network_diagnostics_panel(key_prefix: str) -> None:
    result_key = f"{key_prefix}_network_diagnostics_result"
    with st.expander("\u5916\u90e8\u6570\u636e\u6e90\u8fde\u901a\u6027\u8bca\u65ad", expanded=False):
        st.caption("\u53ea\u8bfb\u68c0\u67e5 DNS\u3001HTTP \u548c\u5173\u952e\u6570\u636e\u6e90\u8fde\u901a\u6027\uff1b\u4e0d\u4f1a\u4fee\u6539\u7cfb\u7edf DNS\uff0c\u4e5f\u4e0d\u4f1a\u5199\u5165\u4e1a\u52a1\u6570\u636e\u3002")
        col_run, col_hint = st.columns([1.1, 2.9])
        if col_run.button("\u8fd0\u884c\u7f51\u7edc\u8bca\u65ad", key=f"{key_prefix}_run_network_diagnostics", width="stretch"):
            with st.spinner("\u6b63\u5728\u68c0\u67e5\u5916\u90e8\u6570\u636e\u6e90\u8fde\u901a\u6027..."):
                try:
                    from core.network_diagnostics import run_network_diagnostics

                    st.session_state[result_key] = run_network_diagnostics()
                except Exception as exc:
                    st.session_state[result_key] = {"status": "failed", "summary": str(exc), "dns_rows": [], "http_rows": [], "recommendations": [str(exc)]}
        col_hint.caption("\u5f53\u4e00\u952e\u66f4\u65b0\u663e\u793a\u7f13\u5b58\u964d\u7ea7\u6216\u5b9e\u65f6\u6e90\u4e3a\u7a7a\u65f6\uff0c\u5148\u8fd0\u884c\u8fd9\u91cc\u5224\u65ad\u662f DNS\u3001HTTP \u8bbf\u95ee\u8fd8\u662f\u63a5\u53e3\u6570\u636e\u95ee\u9898\u3002")

        result = st.session_state.get(result_key) or {}
        if not result:
            return
        status = str(result.get("status") or "")
        summary = str(result.get("summary") or "-")
        if status == "ok":
            st.success(summary)
        elif status == "failed":
            st.error(summary)
        else:
            st.warning(summary)
        recommendations = result.get("recommendations") or []
        if recommendations:
            st.markdown("**\u5904\u7406\u5efa\u8bae**")
            for item in recommendations:
                st.write(f"- {item}")
        dns_rows = result.get("dns_rows") or []
        http_rows = result.get("http_rows") or []
        if dns_rows:
            st.caption("DNS \u89e3\u6790\u7ed3\u679c")
            st.dataframe(pd.DataFrame(_diagnostic_display_rows(dns_rows, row_type="dns")).astype(str), width="stretch", hide_index=True)
        if http_rows:
            st.caption("HTTP \u8fde\u901a\u6027\u7ed3\u679c")
            st.dataframe(pd.DataFrame(_diagnostic_display_rows(http_rows, row_type="http")).astype(str), width="stretch", hide_index=True)

def _render_market_snapshot_refresh_panel(key_prefix: str) -> None:
    try:
        from core.data_update import get_latest_market_snapshot, refresh_market_snapshot
        from core.market_source_diagnostics import diagnose_market_sources
        from core.market_source_history import list_market_source_logs
    except Exception as exc:
        st.warning(f"\u5e02\u573a\u5feb\u7167\u6821\u9a8c\u6682\u4e0d\u53ef\u7528\uff1a{exc}")
        return

    with st.expander("\u5e02\u573a\u5feb\u7167\u5237\u65b0\u4e0e\u6821\u9a8c", expanded=False):
        st.caption("\u5355\u72ec\u5237\u65b0\u9886\u57df\u76d1\u63a7\u53f0\u9876\u90e8\u7684\u6210\u4ea4\u989d\u3001\u6da8\u505c\u3001\u8dcc\u505c\u3001\u70b8\u677f\u7387\u7b49\u6838\u5fc3\u5e02\u573a\u6570\u5b57\uff0c\u5e76\u5199\u5165\u8d28\u91cf\u6807\u8bb0\u3002")
        if st.button("\u5237\u65b0\u5e76\u6821\u9a8c\u5e02\u573a\u5feb\u7167", key=f"{key_prefix}_refresh_market_snapshot", width="stretch"):
            with st.spinner("\u6b63\u5728\u6293\u53d6\u5e76\u6821\u9a8c\u5e02\u573a\u5feb\u7167..."):
                try:
                    result = refresh_market_snapshot()
                    st.session_state[f"{key_prefix}_market_snapshot_result"] = result
                except Exception as exc:
                    st.session_state[f"{key_prefix}_market_snapshot_result"] = {"status": "failed", "error": str(exc)}
            st.rerun()

        if st.button("\u8bca\u65ad\u884c\u60c5\u6e90\u8fde\u63a5", key=f"{key_prefix}_diagnose_market_sources", width="stretch"):
            with st.spinner("\u6b63\u5728\u68c0\u67e5 AkShare\u3001EastMoney\u3001Tushare \u884c\u60c5\u6e90..."):
                st.session_state[f"{key_prefix}_market_source_diagnostics"] = diagnose_market_sources(persist=True)
            st.rerun()

        diagnostics = st.session_state.get(f"{key_prefix}_market_source_diagnostics") or {}
        if diagnostics:
            summary = diagnostics.get("summary") or {}
            dcols = st.columns(4)
            dcols[0].metric("\u53ef\u7528\u6e90", summary.get("ok", 0))
            dcols[1].metric("\u8b66\u544a\u6e90", summary.get("warning", 0))
            dcols[2].metric("\u5931\u8d25\u6e90", summary.get("failed", 0))
            dcols[3].metric("\u5f53\u524d\u6765\u6e90", summary.get("active_source", "-"), delta=summary.get("active_source_tier", "-"))
            diag_rows = []
            for item in diagnostics.get("rows") or []:
                diag_rows.append({
                    "\u6570\u636e\u6e90": item.get("source"),
                    "\u94fe\u8def": item.get("layer"),
                    "\u72b6\u6001": item.get("status"),
                    "\u8017\u65f6(ms)": item.get("latency_ms"),
                    "\u6837\u672c\u884c": item.get("sample_rows"),
                    "\u8bf4\u660e": item.get("detail"),
                    "\u5efa\u8bae": item.get("suggested_action"),
                })
            if diag_rows:
                st.dataframe(pd.DataFrame(diag_rows).astype(str), width="stretch", hide_index=True)

        result = st.session_state.get(f"{key_prefix}_market_snapshot_result") or {}
        if result:
            if result.get("status") == "success":
                st.success(f"\u5e02\u573a\u5feb\u7167\u5df2\u5237\u65b0\uff1a{result.get('latest_date', '-')}")
            else:
                st.error(f"\u5e02\u573a\u5feb\u7167\u5237\u65b0\u5931\u8d25\uff1a{result.get('error', '-')}")


        history_rows = []
        try:
            for item in list_market_source_logs(limit=8):
                rows_json = item.get("rows_json") or []
                history_rows.append({
                    "\u65f6\u95f4": item.get("generated_at") or "-",
                    "\u7c7b\u578b": item.get("event_type") or "-",
                    "\u72b6\u6001": item.get("status") or "-",
                    "\u91c7\u7528\u6e90": item.get("active_source") or "-",
                    "\u6765\u6e90\u5206\u7ea7": item.get("active_source_tier") or "-",
                    "\u6570\u636e\u65e5\u671f": item.get("active_date") or "-",
                    "\u8d28\u91cf": item.get("active_quality") or "-",
                    "\u94fe\u8def\u660e\u7ec6": _market_source_attempts_summary(rows_json),
                    "\u9519\u8bef": item.get("error_text") or "",
                })
        except Exception as exc:
            st.caption(f"\u884c\u60c5\u6e90\u5386\u53f2\u6682\u4e0d\u53ef\u7528\uff1a{exc}")
        if history_rows:
            st.caption("\u6700\u8fd1\u884c\u60c5\u6e90\u5237\u65b0/\u8bca\u65ad\u5386\u53f2")
            st.dataframe(pd.DataFrame(history_rows).astype(str), width="stretch", hide_index=True)

        latest = get_latest_market_snapshot()
        if latest:
            credibility = latest.get("credibility_status") or "missing"
            rows = [{
                "\u65e5\u671f": latest.get("date") or "-",
                "\u6574\u4f53\u53ef\u4fe1\u5ea6": CREDIBILITY_LABELS.get(str(credibility), str(credibility)),
                "\u6210\u4ea4\u989d(\u4ebf\u5143)": latest.get("total_volume") or 0,
                "\u6da8\u505c": latest.get("total_limit_up") or 0,
                "\u8dcc\u505c": latest.get("total_limit_down") or 0,
                "\u70b8\u677f\u7387": latest.get("limit_up_broken_rate") or 0,
                "\u5317\u5411\u51c0\u6d41\u5165(\u4ebf\u5143)": latest.get("north_net_flow") if latest.get("north_net_flow") is not None else "-",
                "\u6765\u6e90": latest.get("source") or "-",
                "\u6765\u6e90\u5206\u7ea7": latest.get("source_tier") or "-",
                "\u8d28\u91cf": latest.get("quality_status") or "-",
                "\u8bf4\u660e": latest.get("quality_detail") or "ok",
                "\u66f4\u65b0\u65f6\u95f4": latest.get("updated_at") or "-",
            }]
            st.caption("\u6700\u65b0\u5e02\u573a\u5feb\u7167\u603b\u89c8")
            st.dataframe(pd.DataFrame(rows).astype(str), width="stretch", hide_index=True)
            field_rows = _market_snapshot_field_display_rows(latest.get("field_credibility") or [])
            if field_rows:
                st.caption("\u5b57\u6bb5\u7ea7\u53ef\u4fe1\u5ea6\u6821\u9a8c")
                st.dataframe(pd.DataFrame(field_rows).astype(str), width="stretch", hide_index=True)
        else:
            st.info("\u8fd8\u6ca1\u6709\u5e02\u573a\u5feb\u7167\u6570\u636e\u3002")

def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return default


def _to_pct(numerator: Any, denominator: Any) -> float:
    den = _to_float(denominator)
    if den <= 0:
        return 0.0
    return round(_to_float(numerator) / den * 100, 1)


def _daily_data_sync_acceptance(row: dict[str, Any]) -> dict[str, str]:
    status = str(row.get("status") or "")
    result = row.get("result_json") or {}
    if status in {"pending", "running", "skipped", "archived"}:
        labels = {"pending": "\u5f85\u6267\u884c", "running": "\u6267\u884c\u4e2d", "skipped": "\u5df2\u8df3\u8fc7", "archived": "\u5df2\u5f52\u6863"}
        return {"status": labels.get(status, "-"), "detail": _task_queue_action_hint(row, "unknown")}
    if status == "failed":
        return {"status": "\u5931\u8d25", "detail": str(row.get("error_message") or "\u4efb\u52a1\u6267\u884c\u5931\u8d25")[:180]}
    if not isinstance(result, dict) or not result:
        return {"status": "\u672a\u77e5", "detail": "\u7f3a\u5c11\u7ed3\u6784\u5316\u7ed3\u679c\uff0c\u8bf7\u91cd\u65b0\u6267\u884c\u8be5\u4efb\u52a1"}

    stock = result.get("stock_daily") or {}
    financial = result.get("financial_data") or {}
    sector = result.get("sector_daily") or {}
    news = result.get("news_flash") or {}
    block = result.get("block_trade") or {}
    warnings = result.get("warnings") or []
    warning_groups = result.get("warning_groups") or {}

    blocking: list[str] = []
    degraded: list[str] = []
    info: list[str] = []

    blocking_warnings = warning_groups.get("blocking") or []
    degraded_warnings = warning_groups.get("degraded") or []
    informational_warnings = warning_groups.get("informational") or []
    if blocking_warnings:
        blocking.append(f"\u963b\u65ad\u8b66\u544a {len(blocking_warnings)} \u6761")
    if degraded_warnings:
        degraded.append(f"\u964d\u7ea7\u8b66\u544a {len(degraded_warnings)} \u6761")
    if informational_warnings:
        info.append(f"\u4fe1\u606f\u63d0\u793a {len(informational_warnings)} \u6761")

    stock_pct = _to_pct(stock.get("synced_stocks"), stock.get("target_stocks"))
    if stock.get("status") != "success" or stock_pct <= 0:
        blocking.append("\u884c\u60c5\u540c\u6b65\u5931\u8d25")
    elif stock_pct < 80:
        degraded.append(f"\u884c\u60c5\u8986\u76d6 {stock_pct}%")
    else:
        info.append(f"\u884c\u60c5 {stock.get('synced_stocks', 0)}/{stock.get('target_stocks', 0)}")

    fin_pct = _to_pct(financial.get("synced_codes"), financial.get("target_stocks"))
    if financial.get("status") != "success" or fin_pct <= 0:
        blocking.append("\u8d22\u52a1\u540c\u6b65\u5931\u8d25")
    elif fin_pct < 60:
        degraded.append(f"\u8d22\u52a1\u8986\u76d6 {fin_pct}%")
    else:
        info.append(f"\u8d22\u52a1 {financial.get('synced_codes', 0)}/{financial.get('target_stocks', 0)}")

    if sector.get("status") not in {"success", "pending", ""}:
        degraded.append("\u677f\u5757\u5feb\u7167\u672a\u66f4\u65b0")
    if news.get("status") == "failed":
        degraded.append("\u65b0\u95fb\u6293\u53d6\u5931\u8d25")
    elif news.get("status") == "success":
        info.append(f"\u65b0\u95fb\u6293\u53d6 {news.get('fetched_rows', 0)}")
    if block.get("status") == "failed":
        degraded.append("\u5927\u5b97\u4ea4\u6613\u6293\u53d6\u5931\u8d25")
    elif block.get("status") == "success":
        info.append(f"\u5927\u5b97\u6293\u53d6 {block.get('fetched_rows', 0)}")
    if warnings and not warning_groups:
        degraded.append(f"\u975e\u963b\u65ad\u8b66\u544a {len(warnings)} \u6761")

    if blocking:
        label = "\u5931\u8d25"
        detail = "\uff1b".join(blocking + degraded[:2])
    elif degraded:
        label = "\u90e8\u5206\u5408\u683c"
        detail = "\uff1b".join(degraded + info[:2])
    else:
        label = "\u5408\u683c"
        detail = "\uff1b".join(info) or "\u6838\u5fc3\u6570\u636e\u5df2\u6b63\u5e38\u540c\u6b65"
    return {"status": label, "detail": detail[:220]}


def _is_legacy_daily_sync_result(row: dict[str, Any]) -> bool:
    result = row.get("result_json") or {}
    return (
        str(row.get("task_type") or "") == "daily_data_sync"
        and isinstance(result, dict)
        and bool(result.get("warnings"))
        and not bool(result.get("warning_groups"))
    )


def _filter_task_rows_for_default_view(rows: list[dict[str, Any]], *, show_skipped: bool = False) -> list[dict[str, Any]]:
    if show_skipped:
        return rows
    hidden_statuses = {"skipped", "archived"}
    return [row for row in rows if str(row.get("status") or "") not in hidden_statuses]


def _task_queue_result_summary(row: dict[str, Any]) -> str:
    result = row.get("result_json") or {}
    if not isinstance(result, dict) or not result:
        return ""
    task_type = str(row.get("task_type") or "")
    if task_type == "daily_data_sync":
        stock = result.get("stock_daily") or {}
        financial = result.get("financial_data") or {}
        news = result.get("news_flash") or {}
        block = result.get("block_trade") or {}
        warning_groups = result.get("warning_groups") or {}
        warning_suffix = ""
        if warning_groups:
            warning_suffix = (
                f"; \u8b66\u544a B{len(warning_groups.get('blocking') or [])}"
                f"/D{len(warning_groups.get('degraded') or [])}"
                f"/I{len(warning_groups.get('informational') or [])}"
            )
        return (
            f"\u884c\u60c5 {stock.get('synced_stocks', 0)}/{stock.get('target_stocks', 0)} {stock.get('source') or '-'}; "
            f"\u8d22\u52a1 {financial.get('synced_codes', 0)}/{financial.get('target_stocks', 0)} \u884c {financial.get('rows_inserted', 0)}; "
            f"\u65b0\u95fb {news.get('rows_written', 0)}; \u5927\u5b97 {block.get('rows_written', 0)}"
            f"{warning_suffix}"
        )
    if result.get("status") == "failed":
        return str(result.get("error") or "failed")[:160]
    return str(result)[:160]


def _task_queue_action_hint(row: dict[str, Any], worker_status: str) -> str:
    status = str(row.get("status") or "")
    if status == "pending" and worker_status != "ok":
        return "Worker \u672a\u8fde\u63a5\uff0c\u9700\u8981\u7528 start_serendipity.cmd \u6216 python run.py --mode dual \u542f\u52a8"
    if status == "pending":
        return "\u5df2\u5165\u961f\uff0c\u7b49\u5f85 Worker \u62fe\u53d6"
    if status == "running" and worker_status != "ok":
        return "Worker \u672a\u8fde\u63a5\uff0c\u4efb\u52a1\u53ef\u80fd\u5df2\u4e2d\u65ad\uff1b\u91cd\u542f Worker \u540e\u4f1a\u6062\u590d\u4e3a pending \u5e76\u91cd\u8bd5"
    if status == "running":
        return "Worker \u6b63\u5728\u6267\u884c"
    if status == "done":
        return "\u5df2\u5b8c\u6210"
    if status == "failed":
        return "\u67e5\u770b\u9519\u8bef\u5217\u5e76\u91cd\u65b0\u63d0\u4ea4"
    if status == "skipped":
        return "\u5df2\u8df3\u8fc7"
    if status == "archived":
        return "\u5df2\u5f52\u6863"
    return "-"


def _task_queue_display_rows(rows: list[dict[str, Any]], *, worker_status: str = "unknown") -> list[dict[str, Any]]:
    display_rows: list[dict[str, Any]] = []
    for row in rows:
        acceptance = _daily_data_sync_acceptance(row) if str(row.get("task_type") or "") == "daily_data_sync" else {"status": "-", "detail": ""}
        display_rows.append({
            "Task ID": row.get("task_id"),
            "\u72b6\u6001": row.get("status"),
            "\u9a8c\u6536\u7ed3\u8bba": acceptance.get("status"),
            "\u9a8c\u6536\u8bf4\u660e": acceptance.get("detail"),
            "\u7ed3\u679c\u7248\u672c": "\u65e7\u7248\u7ed3\u679c" if _is_legacy_daily_sync_result(row) else "\u5f53\u524d\u7248",
            "\u6267\u884c\u5224\u65ad": _task_queue_action_hint(row, worker_status),
            "\u4f18\u5148\u7ea7": row.get("priority"),
            "\u8fdb\u5ea6": row.get("progress_pct"),
            "\u8bf4\u660e": row.get("progress_message") or "",
            "\u7ed3\u679c\u6458\u8981": _task_queue_result_summary(row),
            "\u9519\u8bef": row.get("error_message") or "",
            "\u521b\u5efa\u65f6\u95f4": row.get("created_at") or "-",
            "\u5f00\u59cb\u65f6\u95f4": row.get("started_at") or "-",
            "\u5b8c\u6210\u65f6\u95f4": row.get("completed_at") or "-",
        })
    return display_rows


BACKGROUND_TASK_CONFIGS = {
    "daily_data_sync": {
        "title": "\u65e5\u9891\u884c\u60c5/\u8d22\u52a1\u540e\u53f0\u540c\u6b65",
        "caption": "\u540c\u6b65\u4e2a\u80a1\u884c\u60c5\u548c\u8d22\u52a1\u57fa\u7840\u6570\u636e\uff0c\u8017\u65f6\u8f83\u957f\uff0c\u5df2\u4ece\u524d\u53f0\u4e00\u952e\u66f4\u65b0\u4e2d\u62c6\u51fa\u5230 Worker \u6267\u884c\u3002",
        "submit_label": "\u63d0\u4ea4\u65e5\u9891\u6570\u636e\u540e\u53f0\u540c\u6b65",
        "rerun_label": "\u91cd\u65b0\u6267\u884c\u65e5\u9891\u540c\u6b65",
        "reuse_label": "\u67e5\u770b/\u590d\u7528\u5df2\u6709\u65e5\u9891\u540c\u6b65\u4efb\u52a1",
        "empty_message": "\u8fd8\u6ca1\u6709\u53ef\u663e\u793a\u7684\u65e5\u9891\u6570\u636e\u540e\u53f0\u540c\u6b65\u4efb\u52a1\u3002",
        "limit": 12,
        "show_history_toggle": True,
        "show_acceptance": True,
    },
    "stock_quality_gate": {
        "title": "\u6df1\u5ea6\u4e2a\u80a1\u8d28\u91cf\u95f8\u95e8",
        "caption": "\u68c0\u67e5\u94fe\u4e0a\u4e2a\u80a1\u884c\u60c5\u3001\u8d22\u52a1\u548c\u8bc4\u5206\u7f3a\u53e3\uff0c\u8017\u65f6\u8f83\u957f\uff0c\u5df2\u62c6\u5206\u4e3a Worker \u540e\u53f0\u4efb\u52a1\u3002",
        "submit_label": "\u63d0\u4ea4\u6df1\u5ea6\u8d28\u91cf\u95f8\u95e8\u4efb\u52a1",
        "rerun_label": "\u518d\u6267\u884c\u6df1\u5ea6\u8d28\u91cf\u95f8\u95e8",
        "reuse_label": "\u67e5\u770b/\u590d\u7528\u5df2\u6709\u8d28\u91cf\u95f8\u95e8\u4efb\u52a1",
        "empty_message": "\u8fd8\u6ca1\u6709\u53ef\u663e\u793a\u7684\u6df1\u5ea6\u8d28\u91cf\u95f8\u95e8\u4efb\u52a1\u3002",
        "limit": 8,
        "show_history_toggle": False,
        "show_acceptance": False,
    },
}


def _render_task_status_reference() -> None:
    status_rows = [
        {"\u72b6\u6001": "pending", "\u542b\u4e49": "\u5df2\u5165\u961f\uff0c\u7b49\u5f85 Worker \u62fe\u53d6", "\u5904\u7406": "Worker \u79bb\u7ebf\u65f6\u9700\u5148\u542f\u52a8"},
        {"\u72b6\u6001": "running", "\u542b\u4e49": "Worker \u6b63\u5728\u6267\u884c", "\u5904\u7406": "Worker \u79bb\u7ebf\u4e14\u957f\u65f6\u95f4\u4e0d\u53d8\u65f6\u53ef\u6062\u590d"},
        {"\u72b6\u6001": "done", "\u542b\u4e49": "\u5df2\u5b8c\u6210", "\u5904\u7406": "\u901a\u5e38\u4e0d\u9700\u5904\u7406"},
        {"\u72b6\u6001": "failed", "\u542b\u4e49": "\u6267\u884c\u5931\u8d25", "\u5904\u7406": "\u67e5\u770b\u9519\u8bef\u540e\u91cd\u8bd5"},
        {"\u72b6\u6001": "skipped", "\u542b\u4e49": "\u7cfb\u7edf\u5224\u65ad\u6682\u4e0d\u9700\u6267\u884c", "\u5904\u7406": "\u53ef\u5f52\u6863\uff0c\u4e0d\u9ed8\u8ba4\u5c55\u793a"},
        {"\u72b6\u6001": "archived", "\u542b\u4e49": "\u5df2\u5f52\u6863\u7684\u5386\u53f2\u8bb0\u5f55", "\u5904\u7406": "\u52fe\u9009\u5386\u53f2\u5f00\u5173\u540e\u67e5\u770b"},
    ]
    with st.expander("\u4efb\u52a1\u72b6\u6001\u8bf4\u660e", expanded=False):
        st.dataframe(pd.DataFrame(status_rows), width="stretch", hide_index=True)


def _render_task_acceptance_notice(task_type: str, rows: list[dict[str, Any]]) -> None:
    if task_type != "daily_data_sync":
        return
    completed_rows = [row for row in rows if str(row.get("status") or "") in {"done", "failed"}]
    if not completed_rows:
        return
    latest_acceptance = _daily_data_sync_acceptance(completed_rows[0])
    label = latest_acceptance.get("status") or "-"
    detail = latest_acceptance.get("detail") or ""
    message = f"\u6700\u8fd1\u4e00\u6b21\u540c\u6b65\u9a8c\u6536\uff1a{label}\uff0c{detail}"
    if label == "\u5408\u683c":
        st.success(message)
    elif label == "\u90e8\u5206\u5408\u683c":
        st.warning(message)
    elif label == "\u5931\u8d25":
        st.error(message)
    else:
        st.info(message)


def _render_background_task_detail(
    key_prefix: str,
    *,
    task_type: str,
    config: dict[str, Any],
    rows: list[dict[str, Any]],
    worker_status: str,
    enqueue_task: Any,
) -> None:
    st.markdown(f"##### {config['title']}")
    st.caption(str(config.get("caption") or ""))
    if worker_status != "ok":
        st.warning("Worker \u672a\u8fde\u63a5\uff1a\u4efb\u52a1\u53ef\u4ee5\u5165\u961f\uff0c\u4f46\u4e0d\u4f1a\u5f00\u59cb\u6267\u884c\u3002\u8bf7\u7528 start_serendipity.cmd \u6216 python run.py --mode dual \u542f\u52a8\u3002")

    active_rows = [row for row in rows if str(row.get("status") or "") in {"pending", "running"}]
    completed_rows = [row for row in rows if str(row.get("status") or "") in {"done", "failed"}]
    action_label = str(config.get("rerun_label") if completed_rows and not active_rows else config.get("submit_label"))
    if active_rows:
        action_label = str(config.get("reuse_label") or action_label)
    if st.button(action_label, key=f"{key_prefix}_enqueue_{task_type}", width="stretch"):
        result = enqueue_task()
        st.success(f"\u5df2\u5904\u7406\u4efb\u52a1\uff1a{result.get('task_id')}\uff0c{result.get('detail', '')}")
        st.rerun()

    if config.get("show_acceptance"):
        _render_task_acceptance_notice(task_type, rows)

    skipped_count = sum(1 for row in rows if str(row.get("status") or "") == "skipped")
    failed_count = sum(1 for row in rows if str(row.get("status") or "") == "failed")
    running_count = sum(1 for row in rows if str(row.get("status") or "") == "running")
    maintenance_cols = st.columns([2, 1, 1, 1]) if config.get("show_history_toggle") else st.columns([1, 1, 1])
    show_skipped = False
    col_offset = 0
    if config.get("show_history_toggle"):
        with maintenance_cols[0]:
            show_skipped = st.checkbox(
                "\u663e\u793a\u5df2\u8df3\u8fc7/\u5df2\u5f52\u6863\u7684\u5386\u53f2\u4efb\u52a1",
                value=False,
                key=f"{key_prefix}_show_skipped_{task_type}",
            )
        col_offset = 1

    from core.data_update import archive_skipped_task_queue, recover_running_task_queue, retry_failed_task_queue

    with maintenance_cols[col_offset]:
        if st.button(
            f"\u91cd\u8bd5\u5931\u8d25 ({failed_count})",
            key=f"{key_prefix}_retry_failed_{task_type}",
            disabled=failed_count <= 0,
            width="stretch",
        ):
            result = retry_failed_task_queue(task_type)
            st.success(f"\u5df2\u91cd\u65b0\u5165\u961f {result.get('requeued_count', 0)} \u6761\u5931\u8d25\u4efb\u52a1")
            st.rerun()
    with maintenance_cols[col_offset + 1]:
        if st.button(
            f"\u6062\u590d\u4e2d\u65ad ({running_count})",
            key=f"{key_prefix}_recover_running_{task_type}",
            disabled=running_count <= 0 or worker_status == "ok",
            width="stretch",
        ):
            result = recover_running_task_queue(task_type)
            st.success(f"\u5df2\u6062\u590d {result.get('recovered_count', 0)} \u6761\u8fd0\u884c\u4e2d\u4efb\u52a1")
            st.rerun()
    with maintenance_cols[col_offset + 2]:
        if st.button(
            f"\u5f52\u6863\u8df3\u8fc7 ({skipped_count})",
            key=f"{key_prefix}_archive_skipped_{task_type}",
            disabled=skipped_count <= 0,
            width="stretch",
        ):
            result = archive_skipped_task_queue(task_type)
            st.success(f"\u5df2\u5f52\u6863 {result.get('archived_count', 0)} \u6761\u5df2\u8df3\u8fc7\u4efb\u52a1")
            st.rerun()

    visible_rows = _filter_task_rows_for_default_view(rows, show_skipped=show_skipped)
    legacy_rows = [row for row in visible_rows if _is_legacy_daily_sync_result(row)]
    if legacy_rows:
        st.info("\u68c0\u6d4b\u5230\u65e7\u7248\u540c\u6b65\u7ed3\u679c\uff1a\u53ef\u4ee5\u70b9\u51fb\u91cd\u65b0\u6267\u884c\uff0c\u83b7\u5f97\u5206\u7ea7\u9a8c\u6536\u548c warning \u5206\u7ec4\u3002")
    if visible_rows:
        st.dataframe(pd.DataFrame(_task_queue_display_rows(visible_rows, worker_status=worker_status)).astype(str), width="stretch", hide_index=True)
    else:
        st.info(str(config.get("empty_message") or "\u8fd8\u6ca1\u6709\u53ef\u663e\u793a\u7684\u540e\u53f0\u4efb\u52a1\u3002"))


def _render_background_task_center(key_prefix: str, *, runtime: dict[str, Any]) -> None:
    try:
        from core.data_update import enqueue_daily_data_sync_task, enqueue_stock_quality_gate_task, list_recent_task_queue
    except Exception as exc:
        st.warning(f"\u540e\u53f0\u4efb\u52a1\u4e2d\u5fc3\u6682\u4e0d\u53ef\u7528\uff1a{exc}")
        return

    worker_status = str((runtime.get("worker_health") or {}).get("status") or "offline")
    enqueue_map = {
        "daily_data_sync": enqueue_daily_data_sync_task,
        "stock_quality_gate": enqueue_stock_quality_gate_task,
    }
    task_rows_by_type = {
        task_type: list_recent_task_queue(task_type, limit=int(config.get("limit") or 10))
        for task_type, config in BACKGROUND_TASK_CONFIGS.items()
    }

    st.markdown("#### \u540e\u53f0\u4efb\u52a1\u4e2d\u5fc3")
    _render_worker_execution_status(runtime)
    rows = _task_queue_health_summary_rows(task_rows_by_type, worker_status=worker_status)
    need_action = [row for row in rows if row.get("\u5065\u5eb7\u72b6\u6001") in {"\u9700\u8981\u5904\u7406", "\u7591\u4f3c\u4e2d\u65ad", "\u7b49\u5f85 Worker", "\u90e8\u5206\u5408\u683c", "\u5931\u8d25", "\u672a\u77e5"}]
    if need_action:
        st.warning(f"\u68c0\u6d4b\u5230 {len(need_action)} \u7c7b\u540e\u53f0\u4efb\u52a1\u9700\u8981\u5173\u6ce8\u3002")
    else:
        st.success("\u540e\u53f0\u4efb\u52a1\u961f\u5217\u6682\u65e0\u963b\u65ad\u9879\u3002")
    st.dataframe(pd.DataFrame(rows).astype(str), width="stretch", hide_index=True)
    _render_task_status_reference()

    for task_type, config in BACKGROUND_TASK_CONFIGS.items():
        with st.expander(str(config["title"]), expanded=bool(any(str(row.get("status") or "") in {"pending", "running", "failed"} for row in task_rows_by_type.get(task_type, [])))):
            _render_background_task_detail(
                key_prefix,
                task_type=task_type,
                config=config,
                rows=task_rows_by_type.get(task_type, []),
                worker_status=worker_status,
                enqueue_task=enqueue_map[task_type],
            )


def _render_daily_data_sync_task_panel(key_prefix: str) -> None:
    try:
        from core.data_update import enqueue_daily_data_sync_task, list_recent_task_queue
        from core.runtime_status import get_worker_health
    except Exception as exc:
        st.warning(f"\u65e5\u9891\u6570\u636e\u540c\u6b65\u4efb\u52a1\u6682\u4e0d\u53ef\u7528\uff1a{exc}")
        return
    worker_status = str((get_worker_health() or {}).get("status") or "offline")
    rows = list_recent_task_queue("daily_data_sync", limit=int(BACKGROUND_TASK_CONFIGS["daily_data_sync"].get("limit") or 12))
    with st.expander(str(BACKGROUND_TASK_CONFIGS["daily_data_sync"]["title"]), expanded=False):
        _render_background_task_detail(
            key_prefix,
            task_type="daily_data_sync",
            config=BACKGROUND_TASK_CONFIGS["daily_data_sync"],
            rows=rows,
            worker_status=worker_status,
            enqueue_task=enqueue_daily_data_sync_task,
        )


def _render_stock_quality_gate_task_panel(key_prefix: str) -> None:
    try:
        from core.data_update import enqueue_stock_quality_gate_task, list_recent_task_queue
        from core.runtime_status import get_worker_health
    except Exception as exc:
        st.warning(f"\u4e2a\u80a1\u8d28\u91cf\u95f8\u95e8\u4efb\u52a1\u6682\u4e0d\u53ef\u7528\uff1a{exc}")
        return
    worker_status = str((get_worker_health() or {}).get("status") or "offline")
    rows = list_recent_task_queue("stock_quality_gate", limit=int(BACKGROUND_TASK_CONFIGS["stock_quality_gate"].get("limit") or 8))
    with st.expander(str(BACKGROUND_TASK_CONFIGS["stock_quality_gate"]["title"]), expanded=False):
        _render_background_task_detail(
            key_prefix,
            task_type="stock_quality_gate",
            config=BACKGROUND_TASK_CONFIGS["stock_quality_gate"],
            rows=rows,
            worker_status=worker_status,
            enqueue_task=enqueue_stock_quality_gate_task,
        )


def build_data_quality_report(runtime: dict[str, Any]) -> str:
    panel = runtime.get("quality_panel") or {}
    summary = panel.get("summary") or {}
    domain_rows = panel.get("domain_rows") or []
    table_issues = panel.get("table_issues") or []
    data_gap_rows = panel.get("data_gap_rows") or []
    theme_sector_quality_rows = panel.get("theme_sector_quality_rows") or []
    stock_quality_gate_runs = runtime.get("stock_quality_gate_runs") or []
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        "# \u6570\u636e\u8d28\u91cf\u68c0\u67e5\u62a5\u544a",
        "",
        f"- \u751f\u6210\u65f6\u95f4\uff1a{generated_at}",
        f"- \u5168\u5c40\u6700\u65b0\u65e5\u671f\uff1a{summary.get('latest_runtime_date') or '-'}",
        f"- \u9886\u57df\u6700\u65b0\u65e5\u671f\uff1a{summary.get('latest_domain_date') or '-'}",
        f"- \u5df2\u5c31\u7eea\u9886\u57df\uff1a{summary.get('ok_domain_count', 0)}",
        f"- \u5f85\u5173\u6ce8\u9886\u57df\uff1a{summary.get('issue_domain_count', 0)}",
        f"- \u5f02\u5e38\u8fd0\u884c\u8868\uff1a{summary.get('table_issue_count', 0)}",
        f"- \u5e73\u5747\u8d22\u52a1\u8986\u76d6\uff1a{summary.get('avg_financial_coverage_pct', 0)}%",
        f"- \u5e73\u5747\u4e2a\u80a1\u8bc4\u5206\u8986\u76d6\uff1a{summary.get('avg_stock_score_coverage_pct', 0)}%",
        f"- \u5e73\u5747\u8bc4\u5206\u884c\u60c5\u5b8c\u6574\uff1a{summary.get('avg_score_market_complete_pct', 0)}%",
        "",
        "## \u9886\u57df\u660e\u7ec6",
    ]
    for row in domain_rows:
        todo = _to_int(row.get("pending_chain_nodes")) + _to_int(row.get("pending_stock_candidates")) + _to_int(row.get("pending_followups"))
        lines.append(
            f"- {row.get('domain_name') or row.get('domain_id')} ({row.get('domain_id')}): "
            f"{runtime_quality_label(row.get('quality_status'))}; "
            f"\u6700\u65b0 {row.get('domain_latest_date') or '-'}; "
            f"\u94fe\u4e0aA\u80a1 {row.get('chain_ticker_count', 0)}; "
            f"\u8d22\u52a1 {row.get('financial_coverage_pct', 0)}%; "
            f"\u8bc4\u5206 {row.get('stock_score_coverage_pct', 0)}%; "
            f"\u5f85\u529e {todo}; \u7f3a\u53e3 {row.get('data_gap_count', 0)}"
        )

    lines.extend(["", "## \u8fd0\u884c\u8868\u95ee\u9898"])
    if table_issues:
        for row in table_issues:
            lines.append(f"- {row.get('table')}: {runtime_quality_label(row.get('status'))}, \u6700\u65b0\u65e5\u671f {row.get('last_date') or '-'}, \u884c\u6570 {row.get('rows', 0)}")
    else:
        lines.append("- \u672a\u53d1\u73b0\u8fd0\u884c\u8868\u95ee\u9898\u3002")

    lines.extend(["", "## \u4e2a\u80a1\u6570\u636e\u7f3a\u53e3"])
    if data_gap_rows:
        overview = _data_gap_overview(data_gap_rows)
        lines.append(f"- \u603b\u7f3a\u53e3 {overview.get('total', 0)} \u6761\uff1b\u963b\u65ad {overview.get('blocking', 0)} \u6761\uff1b\u964d\u7ea7 {overview.get('degraded', 0)} \u6761")
        for item in overview.get("summary_rows") or []:
            lines.append(f"- {item.get('\u7f3a\u53e3\u7c7b\u578b')}: {item.get('\u660e\u7ec6\u6570')} \u6761 / {item.get('\u5efa\u8bae\u52a8\u4f5c')}")
        for row in data_gap_rows[:30]:
            lines.append(f"- {row.get('domain_id')} {GAP_LABELS.get(row.get('gap_type'), row.get('gap_type'))}: {row.get('stock_code')} {row.get('stock_name') or ''} / {row.get('node_name') or row.get('node_id') or '-'}")
        if len(data_gap_rows) > 30:
            lines.append(f"- \u5176\u4f59 {len(data_gap_rows) - 30} \u6761\u8bf7\u5728\u9875\u9762\u8868\u683c\u4e2d\u67e5\u770b\u3002")
    else:
        lines.append("- \u672a\u53d1\u73b0\u94fe\u4e0a\u4e2a\u80a1\u884c\u60c5\u3001\u8d22\u52a1\u6216\u8bc4\u5206\u7f3a\u53e3\u3002")

    lines.extend(["", "## \u884c\u60c5\u6e90\u5237\u65b0\u4e0e\u8bca\u65ad\u5386\u53f2"])
    try:
        from core.market_source_history import list_market_source_logs

        market_logs = list_market_source_logs(limit=8)
    except Exception as exc:
        market_logs = []
        lines.append(f"- \u884c\u60c5\u6e90\u5386\u53f2\u6682\u4e0d\u53ef\u7528\uff1a{exc}")
    if market_logs:
        for item in market_logs:
            lines.append(
                f"- {item.get('generated_at') or '-'} / {item.get('event_type') or '-'} / "
                f"{item.get('status') or '-'} / \u91c7\u7528 {item.get('active_source') or '-'} "
                f"({item.get('active_source_tier') or '-'}) / \u65e5\u671f {item.get('active_date') or '-'} / "
                f"\u8d28\u91cf {item.get('active_quality') or '-'} / "
                f"\u94fe\u8def {_market_source_attempts_summary(item.get('rows_json') or []) or '-'}"
            )
    elif not any("\u884c\u60c5\u6e90\u5386\u53f2\u6682\u4e0d\u53ef\u7528" in line for line in lines):
        lines.append("- \u8fd8\u6ca1\u6709\u884c\u60c5\u6e90\u5237\u65b0\u6216\u8bca\u65ad\u8bb0\u5f55\u3002")

    lines.extend(["", "## \u8d28\u91cf\u95f8\u95e8"])
    if stock_quality_gate_runs:
        row = stock_quality_gate_runs[0]
        lines.append(f"- \u6700\u8fd1\u8fd0\u884c\uff1a{row.get('run_date') or '-'} / {row.get('status') or '-'} / \u5df2\u4fee\u590d {row.get('repaired_count', 0)} / \u5f02\u5e38 {row.get('error_count', 0)}")
    else:
        lines.append("- \u8fd8\u6ca1\u6709\u4e2a\u80a1\u6570\u636e\u8d28\u91cf\u95f8\u95e8\u8fd0\u884c\u8bb0\u5f55\u3002")

    return "\n".join(lines) + "\n"


def render_runtime_quality_panel(runtime: dict[str, Any], *, key_prefix: str = "runtime_quality") -> None:
    result_key = f"{key_prefix}_one_click_update_result"
    action_col, report_col = st.columns([1.2, 2.8])
    if action_col.button(
        "\u4e00\u952e\u66f4\u65b0\u4eca\u65e5\u6570\u636e",
        key=f"{key_prefix}_one_click_update",
        type="primary",
        width="stretch",
    ):
        with st.spinner("\u6b63\u5728\u6309\u987a\u5e8f\u66f4\u65b0\u4eca\u65e5\u6570\u636e..."):
            from core.data_update import run_one_click_data_update
            from core.runtime_status import get_runtime_status

            st.session_state[result_key] = run_one_click_data_update()
            runtime = get_runtime_status()
    report_col.caption("\u4e00\u952e\u66f4\u65b0\u4f1a\u5148\u5237\u65b0\u80a1\u7968\u4e3b\u6570\u636e\u3001\u5e02\u573a\u5feb\u7167\u3001\u76d8\u540e\u626b\u63cf\u3001\u5546\u54c1\u6570\u636e\u548c\u56fd\u9645\u4fe1\u53f7\uff1b\u8017\u65f6\u8f83\u957f\u7684\u65e5\u9891\u884c\u60c5/\u8d22\u52a1\u540c\u6b65\u548c\u6df1\u5ea6\u4e2a\u80a1\u8d28\u91cf\u95f8\u95e8\u4f1a\u62c6\u4e3a Worker \u540e\u53f0\u4efb\u52a1\u3002")

    _render_background_task_center(key_prefix, runtime=runtime)

    update_result = st.session_state.get(result_key) or {}
    if update_result:
        if update_result.get("status") == "success":
            st.success(f"\u4e00\u952e\u66f4\u65b0\u5b8c\u6210\uff1a{update_result.get('run_date', '-')}")
        else:
            st.warning(f"\u4e00\u952e\u66f4\u65b0\u5b8c\u6210\uff0c\u4f46\u6709 {update_result.get('failed_count', 0)} \u4e2a\u6b65\u9aa4\u5931\u8d25\u3002")
        step_rows = []
        for item in update_result.get("steps") or []:
            step_rows.append({
                "\u6b65\u9aa4": item.get("step") or item.get("table") or "-",
                "\u72b6\u6001": item.get("status") or "-",
                "\u6700\u65b0\u65e5\u671f": item.get("latest_date") or "-",
                "\u5199\u5165\u884c\u6570": item.get("rows_written", "-"),
                "\u6570\u636e\u6e90": item.get("source") or "-",
                "\u8d28\u91cf": item.get("quality_status") or "-",
                "\u884c\u60c5\u6e90\u94fe\u8def": _market_source_attempts_summary(item.get("attempts")),
                "\u9519\u8bef": item.get("error") or "",
            })
        if step_rows:
            st.dataframe(pd.DataFrame(step_rows).astype(str), width="stretch", hide_index=True)

    retry_runtime = st.session_state.pop(f"{key_prefix}_runtime_after_retry", None)
    if retry_runtime:
        runtime = retry_runtime
    stock_runtime = st.session_state.pop(f"{key_prefix}_runtime_after_stock_basic", None)
    if stock_runtime:
        runtime = stock_runtime
    _render_data_update_run_logs(key_prefix)
    _render_stock_basic_refresh_panel(key_prefix)
    _render_market_snapshot_refresh_panel(key_prefix)
    _render_network_diagnostics_panel(key_prefix)

    panel = runtime.get("quality_panel") or {}
    summary = panel.get("summary") or {}
    domain_rows = panel.get("domain_rows") or []
    table_rows = panel.get("table_rows") or []
    data_gap_rows = panel.get("data_gap_rows") or []
    stock_quality_gate_runs = runtime.get("stock_quality_gate_runs") or []
    domain_issues = panel.get("domain_issues") or []
    table_issues = panel.get("table_issues") or []

    st.markdown("#### \u5b9e\u65f6\u6570\u636e\u8d28\u91cf\u9762\u677f")
    q1, q2, q3, q4 = st.columns(4)
    q1.metric("\u5168\u5c40\u6700\u65b0\u65e5\u671f", summary.get("latest_runtime_date") or "-")
    q2.metric("\u677f\u5757\u6c60\u89c4\u6a21", summary.get("sector_universe_count", 0), delta=summary.get("sector_universe_latest_date") or "-")
    q3.metric("\u9898\u6750\u65e5\u884c\u60c5\u8986\u76d6", f"{summary.get('avg_theme_sector_coverage_pct', 0)}%", delta=f"\u677f\u5757\u6c60 {summary.get('avg_theme_sector_universe_coverage_pct', 0)}%")
    q4.metric("\u5e73\u5747\u4e2a\u80a1\u8986\u76d6", f"{summary.get('avg_stock_score_coverage_pct', 0)}%", delta=f"\u8d22\u52a1 {summary.get('avg_financial_coverage_pct', 0)}%")

    if domain_issues or table_issues:
        st.warning(f"\u68c0\u6d4b\u5230 {len(domain_issues)} \u4e2a\u9886\u57df\u548c {len(table_issues)} \u5f20\u8fd0\u884c\u8868\u9700\u8981\u5173\u6ce8\u3002")
    else:
        st.success("\u9886\u57df\u6838\u5fc3\u6570\u636e\u548c\u5168\u5c40\u8fd0\u884c\u8868\u5904\u4e8e\u53ef\u7528\u72b6\u6001\u3002")

    report_text = build_data_quality_report(runtime)
    st.download_button(
        "\u4e0b\u8f7d\u6570\u636e\u8d28\u91cf\u68c0\u67e5\u62a5\u544a",
        data=report_text.encode("utf-8"),
        file_name=f"serendipity_data_quality_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md",
        mime="text/markdown",
        key=f"{key_prefix}_download_report",
    )

    if domain_rows:
        st.dataframe(pd.DataFrame(_domain_display_rows(domain_rows)), width="stretch", hide_index=True)

    with st.expander("\u9898\u6750\u70ed\u5ea6\u53ef\u4fe1\u5ea6", expanded=False):
        if theme_sector_quality_rows:
            st.dataframe(pd.DataFrame(_theme_sector_quality_display_rows(theme_sector_quality_rows)), width="stretch", hide_index=True)
        else:
            st.info("\u8fd8\u6ca1\u6709\u9898\u6750\u70ed\u5ea6\u4e0e\u677f\u5757\u884c\u60c5\u7684\u53ef\u4fe1\u5ea6\u6821\u9a8c\u7ed3\u679c\u3002")

    st.markdown("#### \u9898\u6750-\u677f\u5757\u6620\u5c04\u6cbb\u7406")
    if theme_sector_quality_rows:
        _render_theme_sector_alias_governance(theme_sector_quality_rows, key_prefix=key_prefix)
    else:
        st.info("\u6682\u65e0\u53ef\u7528\u7684\u9898\u6750-\u677f\u5757\u8986\u76d6\u8bca\u65ad\u7ed3\u679c\uff1b\u5148\u6267\u884c\u4e00\u952e\u66f4\u65b0\u6216\u751f\u6210\u9898\u6750\u70ed\u5ea6\u540e\u518d\u5904\u7406\u522b\u540d\u3002")

    with st.expander("\u4e2a\u80a1\u6570\u636e\u7f3a\u53e3\u660e\u7ec6", expanded=bool(data_gap_rows)):
        if data_gap_rows:
            overview = _data_gap_overview(data_gap_rows)
            g1, g2, g3 = st.columns(3)
            g1.metric("\u7f3a\u53e3\u603b\u6570", overview.get("total", 0))
            g2.metric("\u963b\u65ad\u6027\u7f3a\u53e3", overview.get("blocking", 0))
            g3.metric("\u964d\u7ea7\u6027\u7f3a\u53e3", overview.get("degraded", 0))
            st.caption("\u7f3a\u53e3\u5f52\u56e0")
            st.dataframe(pd.DataFrame(overview.get("summary_rows") or []), width="stretch", hide_index=True)
            repair_col, hint_col = st.columns([1.2, 2.8])
            if repair_col.button("\u63d0\u4ea4\u4e2a\u80a1\u8d28\u91cf\u4fee\u590d\u4efb\u52a1", key=f"{key_prefix}_enqueue_stock_quality_from_gap", width="stretch"):
                try:
                    from core.data_update import enqueue_stock_quality_gate_task

                    st.session_state[f"{key_prefix}_stock_quality_gap_task"] = enqueue_stock_quality_gate_task(priority=2)
                except Exception as exc:
                    st.session_state[f"{key_prefix}_stock_quality_gap_task"] = {"status": "failed", "error": str(exc)}
            task_result = st.session_state.get(f"{key_prefix}_stock_quality_gap_task") or {}
            if task_result:
                if task_result.get("status") == "submitted":
                    hint_col.success(f"\u5df2\u63d0\u4ea4\u4efb\u52a1\uff1a{task_result.get('task_id')}\uff0c\u8bf7\u5728 Worker \u4efb\u52a1\u4e2d\u89c2\u5bdf\u6267\u884c\u8fdb\u5ea6\u3002")
                else:
                    hint_col.warning(f"\u4fee\u590d\u4efb\u52a1\u63d0\u4ea4\u5931\u8d25\uff1a{task_result.get('error') or task_result}")
            else:
                hint_col.caption("\u5f53\u524d\u7f3a\u53e3\u4e3b\u8981\u4f9d\u8d56\u4e2a\u80a1\u65e5\u884c\u60c5\u548c\u4e2a\u80a1\u4e94\u7ef4\u8bc4\u5206\u91cd\u7b97\uff1b\u4fee\u590d\u4efb\u52a1\u4f1a\u4ee5 Worker \u65b9\u5f0f\u540e\u53f0\u6267\u884c\u3002")
            st.caption("\u7f3a\u53e3\u660e\u7ec6")
            st.dataframe(pd.DataFrame(_gap_display_rows(data_gap_rows)), width="stretch", hide_index=True)
        else:
            st.success("\u6682\u672a\u53d1\u73b0\u94fe\u4e0a\u4e2a\u80a1\u7684\u884c\u60c5\u3001\u8d22\u52a1\u6216\u8bc4\u5206\u7f3a\u53e3\u3002")

    with st.expander("\u8d28\u91cf\u95f8\u95e8\u8fd0\u884c\u8bb0\u5f55", expanded=False):
        if stock_quality_gate_runs:
            st.dataframe(pd.DataFrame(_gate_display_rows(stock_quality_gate_runs)), width="stretch", hide_index=True)
        else:
            st.info("\u8fd8\u6ca1\u6709\u8d28\u91cf\u95f8\u95e8\u8fd0\u884c\u8bb0\u5f55\u3002")

    with st.expander("\u5168\u5c40\u8fd0\u884c\u8868\u6700\u65b0\u65e5\u671f", expanded=False):
        if table_rows:
            st.dataframe(pd.DataFrame(_table_display_rows(table_rows)), width="stretch", hide_index=True)
        else:
            st.info("\u6682\u65e0\u8fd0\u884c\u8868\u72b6\u6001\u3002")

