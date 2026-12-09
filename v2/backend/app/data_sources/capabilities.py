"""Read-only source capability contract for the V2 data layer.

The registry describes what a provider is expected to return. The latest audit
only supplies observed status; it never turns an untested source into a usable
source and it never writes business facts.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.data_sources.probes import PROBE_SPECS
from app.db.connection import get_conn, init_db


_CATEGORY_META: dict[str, dict[str, Any]] = {
    "stock_basic": {
        "group_id": "market_core",
        "label": "股票身份与状态",
        "data_layer": "source_fact",
        "history_requirement": "当前身份；历史状态需按交易日物化",
        "business_uses": ["市场宇宙", "股票候选", "历史回测准入"],
    },
    "history_state": {
        "group_id": "market_core",
        "label": "历史股票状态",
        "data_layer": "source_fact",
        "history_requirement": "按交易日保存名称、ST 和停牌状态，不允许用当前状态回填历史",
        "business_uses": ["历史宇宙", "回测准入", "停牌处理"],
    },
    "stock_daily": {
        "group_id": "market_core",
        "label": "个股日行情",
        "data_layer": "source_fact",
        "history_requirement": "按交易日完整覆盖开高低收、成交量和成交额",
        "business_uses": ["市场异动", "个股评分", "收益结算"],
    },
    "financial": {
        "group_id": "fundamental",
        "label": "财务与估值",
        "data_layer": "source_fact",
        "history_requirement": "按报告期和披露日保存，不以交易日替代报告期",
        "business_uses": ["个股事实评分", "产业链供给证据", "估值约束"],
    },
    "sector_daily": {
        "group_id": "sector",
        "label": "板块与行业",
        "data_layer": "board_capability",
        "history_requirement": "板块身份、日行情和口径必须可按日期复现",
        "business_uses": ["全市场板块", "异动雷达", "产业链节点映射"],
    },
    "market_breadth": {
        "group_id": "market_core",
        "label": "市场宽度",
        "data_layer": "source_fact",
        "history_requirement": "按 A 股交易日保存市场级宽度字段及字段来源",
        "business_uses": ["市场环境", "每日闭环", "风险提示"],
    },
    "capital_events": {
        "group_id": "market_core",
        "label": "资金与资本事件",
        "data_layer": "source_fact",
        "history_requirement": "按事件日保存龙虎榜、互联互通等资金事实",
        "business_uses": ["主力行为", "异动归因", "动作信号"],
    },
    "news_policy": {
        "group_id": "news_external",
        "label": "新闻与政策",
        "data_layer": "evidence_fact",
        "history_requirement": "必须保留发布时间、事件日、来源、摘要和原文定位",
        "business_uses": ["催化事件", "题材解释", "评分证据"],
    },
    "commodity_overseas": {
        "group_id": "news_external",
        "label": "海外商品与宏观",
        "data_layer": "low_frequency_extension",
        "history_requirement": "按外部市场观测日保存序列、单位和来源",
        "business_uses": ["海外映射", "大宗商品信号", "宏观环境"],
    },
    "realtime_quote": {
        "group_id": "market_core",
        "label": "实时行情",
        "data_layer": "source_fact",
        "history_requirement": "仅用于盘中观察，不承担历史回放输入",
        "business_uses": ["盘中监控", "异动确认"],
    },
    "llm_json": {
        "group_id": "llm_support",
        "label": "结构化生成能力",
        "data_layer": "evidence_fact",
        "history_requirement": "按请求保存模型、提示版本和结构化输出校验结果",
        "business_uses": ["领域创建", "催化结构化", "解释层"],
    },
}

_GROUP_META: dict[str, dict[str, Any]] = {
    "market_core": {
        "label": "市场核心事实",
        "description": "决定每日闭环、市场环境和回测基础的国内市场事实。",
    },
    "sector": {
        "label": "板块与行业能力",
        "description": "提供板块身份、历史成分和板块行情，支撑正向与反向产业链路径。",
    },
    "fundamental": {
        "label": "财务与估值",
        "description": "提供可追溯的报告期财务事实和估值输入。",
    },
    "news_external": {
        "label": "新闻与外部市场",
        "description": "提供催化事件、海外商品和宏观映射所需的外部证据。",
    },
    "llm_support": {
        "label": "LLM 结构化能力",
        "description": "只负责结构化生成和解释，不替代事实来源。",
    },
}


def _source_id(provider: str, endpoint: str | None) -> str:
    return f"{provider}/{endpoint}" if endpoint else provider


def _latest_audit() -> tuple[str | None, str | None, list[dict[str, Any]]]:
    init_db()
    conn = get_conn()
    try:
        run = conn.execute(
            """
            SELECT run_id, started_at, finished_at
            FROM data_source_audit_run
            ORDER BY started_at DESC
            LIMIT 1
            """
        ).fetchone()
        if run is None:
            return None, None, []
        rows = conn.execute(
            """
            SELECT category, provider, endpoint, status, latest_date, row_count,
                   source_score, recommendation, error_type, error_message,
                   created_at
            FROM data_source_audit_item
            WHERE run_id=?
            ORDER BY category, provider, endpoint
            """,
            (run["run_id"],),
        ).fetchall()
        audit_at = str(run["finished_at"] or run["started_at"] or "") or None
        return str(run["run_id"]), audit_at, [dict(row) for row in rows]
    finally:
        conn.close()


def _observed_status(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "untested"
    statuses = {str(row.get("status") or "").lower() for row in rows}
    if "passed" in statuses and statuses == {"passed"}:
        return "passed"
    if "passed" in statuses or "degraded" in statuses:
        return "degraded"
    if "failed" in statuses:
        return "failed"
    return "untested"


def _group_status(statuses: list[str]) -> str:
    normalized = set(statuses)
    if not normalized or normalized == {"untested"}:
        return "untested"
    if normalized == {"passed"}:
        return "passed"
    if "passed" in normalized or "degraded" in normalized:
        return "degraded"
    return "failed"


def get_source_capability_matrix() -> dict[str, Any]:
    """Return the registered capability contract with latest audit evidence."""

    audit_run_id, audited_at, audit_rows = _latest_audit()
    audit_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in audit_rows:
        audit_by_source[_source_id(str(row["provider"]), row.get("endpoint"))].append(row)

    sources: list[dict[str, Any]] = []
    for spec in PROBE_SPECS:
        category = spec.category.value
        meta = _CATEGORY_META.get(category, {})
        source_id = _source_id(spec.provider, spec.endpoint)
        observed_rows = audit_by_source.get(source_id, [])
        latest = observed_rows[0] if observed_rows else {}
        status = _observed_status(observed_rows)
        sources.append(
            {
                "source_id": source_id,
                "provider": spec.provider,
                "endpoint": spec.endpoint,
                "category": category,
                "category_label": meta.get("label", category),
                "group_id": meta.get("group_id", "other"),
                "data_layer": meta.get("data_layer", "source_fact"),
                "required_fields": list(spec.required_fields),
                "freshness_rule": spec.freshness_rule,
                "history_requirement": meta.get("history_requirement", "由业务使用方定义"),
                "business_uses": list(meta.get("business_uses") or []),
                "status": status,
                "latest_date": latest.get("latest_date"),
                "row_count": latest.get("row_count"),
                "source_score": latest.get("source_score"),
                "recommendation": latest.get("recommendation") or "unassessed",
                "error_type": latest.get("error_type"),
                "error_message": latest.get("error_message"),
                "audited_at": latest.get("created_at") or audited_at,
            }
        )

    groups: list[dict[str, Any]] = []
    for group_id, meta in _GROUP_META.items():
        group_sources = [item for item in sources if item["group_id"] == group_id]
        status_counts: dict[str, int] = defaultdict(int)
        for item in group_sources:
            status_counts[item["status"]] += 1
        groups.append(
            {
                "group_id": group_id,
                "label": meta["label"],
                "description": meta["description"],
                "status": _group_status([item["status"] for item in group_sources]),
                "source_count": len(group_sources),
                "status_counts": dict(status_counts),
                "categories": sorted({item["category"] for item in group_sources}),
            }
        )

    return {
        "audit_run_id": audit_run_id,
        "audited_at": audited_at,
        "groups": groups,
        "sources": sources,
        "policy": {
            "untested_status": "未完成来源审计，不得作为可用主源",
            "source_audit_only": "能力矩阵只读读取审计证据，不触发网络请求、不写入事实表",
            "fact_boundary": "能力通过不等于业务数据已完整；正式使用仍需通过日期、字段和业务覆盖校验",
        },
    }


__all__ = ["get_source_capability_matrix"]
