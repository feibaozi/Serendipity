from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.catalysts.effects import FORMAL_CATALYST_ORIGIN
from app.db.connection import get_conn, init_db


class DataBrowserResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


_DATASETS: tuple[dict[str, Any], ...] = (
    {
        "dataset": "stock_master",
        "label": "股票主数据",
        "description": "市场宇宙使用的标准股票身份和上市状态。",
        "table": "stock_master_v2",
        "date_field": "updated_at",
        "entity_field": "stock_code",
        "category": "市场基础",
    },
    {
        "dataset": "stock_basic",
        "label": "股票基础信息",
        "description": "股票代码、名称、交易所和上市状态的来源事实。",
        "table": "stock_basic_v2",
        "date_field": "fetched_at",
        "entity_field": "stock_code",
        "category": "市场基础",
    },
    {
        "dataset": "stock_daily",
        "label": "个股日行情",
        "description": "按股票和交易日保存的开高低收、成交量和成交额。",
        "table": "stock_daily_v2",
        "date_field": "trade_date",
        "entity_field": "stock_code",
        "category": "行情事实",
    },
    {
        "dataset": "stock_financial",
        "label": "个股财务数据",
        "description": "按报告期保存的财务指标和披露日期。",
        "table": "stock_financial_v2",
        "date_field": "report_period",
        "entity_field": "stock_code",
        "category": "基本面事实",
    },
    {
        "dataset": "stock_valuation",
        "label": "个股估值日数据",
        "description": "按股票和交易日保存的市盈率、市净率、市值和换手率。",
        "table": "stock_valuation_daily_v2",
        "date_field": "trade_date",
        "entity_field": "stock_code",
        "category": "基本面事实",
    },
    {
        "dataset": "financial_period_calendar",
        "label": "财务报告期日历",
        "description": "财务报告期、预计披露节点和来源质量状态。",
        "table": "financial_period_calendar_v2",
        "date_field": "report_period",
        "entity_field": "period_type",
        "category": "基本面事实",
    },
    {
        "dataset": "sector_daily",
        "label": "旧来源板块日行情（THS/SW 审计）",
        "description": "历史 THS/SW 来源原始事实，仅用于追溯和差异审计；当前业务不读取此表。",
        "table": "sector_daily_v2",
        "date_field": "trade_date",
        "entity_field": "sector_code",
        "category": "历史审计",
    },
    {
        "dataset": "choice_sector_registry",
        "label": "Choice 板块目录",
        "description": "固定 Choice 893 条板块目录身份、层级和目录质量状态。",
        "table": "choice_sector_registry_v2",
        "date_field": "updated_at",
        "entity_field": "sector_code",
        "category": "板块事实",
    },
    {
        "dataset": "choice_sector_observation",
        "label": "Choice 板块日观察",
        "description": "Choice 板块在具体交易日的源响应、成员映射、空值复核和重试结果。",
        "table": "choice_sector_observation_v2",
        "date_field": "as_of_date",
        "entity_field": "sector_code",
        "category": "板块事实",
    },
    {
        "dataset": "choice_sector_membership",
        "label": "Choice 板块成员",
        "description": "按交易日保存的 Choice 板块与 A 股成员关系，只读展示真实成员事实。",
        "table": "choice_sector_membership_v2",
        "date_field": "as_of_date",
        "entity_field": "stock_code",
        "category": "板块事实",
    },
    {
        "dataset": "sector_daily_canonical",
        "label": "Choice 板块日行情（系统口径）",
        "description": "当前业务使用的 Choice 固定目录、历史成员和个股日线物化指标，保留 Choice 来源证据。",
        "table": "sector_daily_canonical_v2",
        "date_field": "trade_date",
        "entity_field": "sector_code",
        "category": "板块事实",
    },
    {
        "dataset": "market_breadth",
        "label": "市场宽度",
        "description": "全市场成交额、涨跌家数、涨停和跌停等日度事实。",
        "table": "market_breadth_daily_v2",
        "date_field": "trade_date",
        "entity_field": "source_id",
        "category": "市场事实",
    },
    {
        "dataset": "evidence_relation",
        "label": "证据关系",
        "description": "证据与领域、题材、产业链节点、个股和事件之间的候选或已确认关系。",
        "table": "evidence_relation_v2",
        "date_field": "created_at",
        "entity_field": "target_id",
        "category": "证据治理",
    },
    {
        "dataset": "market_snapshot",
        "label": "市场快照",
        "description": "某一交易日的市场状态、强势板块、观察行情和来源证据。",
        "table": "market_snapshot_daily_v2",
        "date_field": "trade_date",
        "entity_field": "snapshot_type",
        "category": "市场事实",
    },
    {
        "dataset": "market_environment",
        "label": "市场环境评分",
        "description": "由市场事实派生的风险偏好、环境分数和因子拆解。",
        "table": "market_environment_snapshot_v2",
        "date_field": "trade_date",
        "entity_field": "score_version",
        "category": "评分快照",
    },
    {
        "dataset": "market_moneyflow",
        "label": "市场资金流",
        "description": "北向、南向及沪深港通资金流向日度事实。",
        "table": "market_moneyflow_daily_v2",
        "date_field": "trade_date",
        "entity_field": "source_id",
        "category": "市场事实",
    },
    {
        "dataset": "universe_market_metric",
        "label": "宇宙市场指标",
        "description": "指定市场宇宙作用域下的涨跌、成交额和覆盖质量指标。",
        "table": "universe_market_metric_daily_v2",
        "date_field": "as_of_date",
        "entity_field": "universe_snapshot_id",
        "category": "市场事实",
    },
    {
        "dataset": "trade_calendar",
        "label": "交易日历",
        "description": "市场开闭市状态及交易日历来源。",
        "table": "trade_calendar_v2",
        "date_field": "trade_date",
        "entity_field": "market",
        "category": "市场基础",
    },
    {
        "dataset": "stock_connect_calendar",
        "label": "沪深港通适用日历",
        "description": "区分 A 股开市日与沪深港通可用日；港股休市或连接暂停日明确标记为不适用。",
        "table": "stock_connect_calendar_v2",
        "date_field": "trade_date",
        "entity_field": "status",
        "category": "市场基础",
    },
    {
        "dataset": "market_universe_snapshot",
        "label": "市场宇宙快照",
        "description": "某一时点按规则构建的股票范围、成员数量和状态质量。",
        "table": "market_universe_snapshot_v2",
        "date_field": "as_of_date",
        "entity_field": "snapshot_id",
        "category": "市场基础",
    },
    {
        "dataset": "stock_master_history",
        "label": "股票历史状态",
        "description": "按历史日期保存的上市、ST、停牌等股票状态。",
        "table": "stock_master_history_v2",
        "date_field": "as_of_date",
        "entity_field": "stock_code",
        "category": "市场基础",
    },
    {
        "dataset": "theme_score",
        "label": "题材评分",
        "description": "领域内题材的动态评分、评级、作用域和评分依据。",
        "table": "theme_score_snapshot_v2",
        "date_field": "snapshot_date",
        "entity_field": "theme_id",
        "category": "评分快照",
    },
    {
        "dataset": "theme_stage",
        "label": "题材阶段",
        "description": "题材观察、发酵、高潮或退潮等阶段判断及特征。",
        "table": "theme_stage_snapshot_v2",
        "date_field": "snapshot_date",
        "entity_field": "theme_id",
        "category": "评分快照",
    },
    {
        "dataset": "chain_opportunity",
        "label": "产业链机会",
        "description": "产业链节点机会分、瓶颈、映射和来源证据。",
        "table": "chain_opportunity_snapshot_v2",
        "date_field": "snapshot_date",
        "entity_field": "node_id",
        "category": "评分快照",
    },
    {
        "dataset": "stock_score",
        "label": "个股评分",
        "description": "个股在题材、产业链和动作体系中的评分快照及评分依据。",
        "table": "stock_score_snapshot_v2",
        "date_field": "snapshot_date",
        "entity_field": "stock_code",
        "category": "评分快照",
    },
    {
        "dataset": "trade_signal",
        "label": "动作信号",
        "description": "股票在领域、题材和产业链作用域下的动作标签与评分。",
        "table": "trade_signal_snapshot_v2",
        "date_field": "snapshot_date",
        "entity_field": "stock_code",
        "category": "评分快照",
    },
    {
        "dataset": "trade_signal_review",
        "label": "动作信号复盘",
        "description": "历史动作信号的入场、结算收益、回撤和质量状态。",
        "table": "trade_signal_review_v2",
        "date_field": "snapshot_date",
        "entity_field": "stock_code",
        "category": "复盘事实",
    },
    {
        "dataset": "catalyst_event",
        "label": "催化事件",
        "description": "仅展示由已确认文本证据关系正式物化的事件、方向、影响范围和关联对象。",
        "table": "catalyst_event_v2",
        "date_field": "event_date",
        "entity_field": "event_id",
        "category": "证据事实",
    },
    {
        "dataset": "research_event",
        "label": "研究事件",
        "description": "用户确认后的研究起点、来源、篮子作用域和事件状态。",
        "table": "research_event_v2",
        "date_field": "event_time",
        "entity_field": "research_event_id",
        "category": "研究事实",
    },
    {
        "dataset": "research_basket",
        "label": "研究篮子",
        "description": "研究事件中的个股、权重、入场日期和选择理由。",
        "table": "research_basket_v2",
        "date_field": "entry_trade_date",
        "entity_field": "stock_code",
        "category": "研究事实",
    },
    {
        "dataset": "research_return",
        "label": "研究收益结算",
        "description": "研究事件各周期的篮子收益、基准、超额和回撤事实。",
        "table": "research_basket_return_v2",
        "date_field": "calc_date",
        "entity_field": "research_event_id",
        "category": "研究事实",
    },
    {
        "dataset": "historical_signal_replay",
        "label": "历史信号回放",
        "description": "按过去交易日重放动作信号并记录输入覆盖和结算状态。",
        "table": "historical_signal_replay_v2",
        "date_field": "replay_date",
        "entity_field": "domain_id",
        "category": "复盘事实",
    },
    {
        "dataset": "daily_brief_comment",
        "label": "每日简报短评",
        "description": "按交易日和领域保存的简报短评、输入质量和来源表。",
        "table": "daily_brief_comment_v2",
        "date_field": "trade_date",
        "entity_field": "domain_id",
        "category": "研究事实",
    },
    {
        "dataset": "research_event_ai_report",
        "label": "研究事件 AI 复盘",
        "description": "研究事件复盘报告、输入签名、结算状态和引用事实表。",
        "table": "research_event_ai_report_v2",
        "date_field": "created_at",
        "entity_field": "research_event_id",
        "category": "研究事实",
    },
    {
        "dataset": "news_policy",
        "label": "新闻政策原文",
        "description": "资讯标题、摘要、正文、发布时间和来源凭证。",
        "table": "news_policy_raw_v2",
        "date_field": "event_date",
        "entity_field": "stock_code",
        "category": "证据事实",
    },
    {
        "dataset": "raw_evidence",
        "label": "原始证据",
        "description": "评分和解释引用的原始来源、摘要、关联对象和可靠性。",
        "table": "raw_evidence_v2",
        "date_field": "fetched_at",
        "entity_field": "evidence_id",
        "category": "证据事实",
    },
    {
        "dataset": "score_evidence_link",
        "label": "评分证据关联",
        "description": "评分记录与原始证据之间的可追溯关联及贡献分值。",
        "table": "score_evidence_link_v2",
        "date_field": "created_at",
        "entity_field": "score_table",
        "category": "证据事实",
    },
    {
        "dataset": "stock_limit_event",
        "label": "涨跌停事件",
        "description": "个股涨停、跌停、开板和封单过程日度事实。",
        "table": "stock_limit_event_v2",
        "date_field": "trade_date",
        "entity_field": "stock_code",
        "category": "行情事实",
    },
    {
        "dataset": "stock_moneyflow",
        "label": "个股资金流",
        "description": "按股票和交易日保存的分档资金流与净流入。",
        "table": "stock_moneyflow_daily_v2",
        "date_field": "trade_date",
        "entity_field": "stock_code",
        "category": "行情事实",
    },
    {
        "dataset": "capital_event",
        "label": "资金事件",
        "description": "龙虎榜等资金异动事件及其来源字段。",
        "table": "capital_event_v2",
        "date_field": "trade_date",
        "entity_field": "stock_code",
        "category": "行情事实",
    },
    {
        "dataset": "overseas_commodity",
        "label": "海外商品行情",
        "description": "海外商品序列的开高低收、成交量和结算价。",
        "table": "overseas_commodity_daily_v2",
        "date_field": "trade_date",
        "entity_field": "series_id",
        "category": "外部市场事实",
    },
    {
        "dataset": "macro_series",
        "label": "宏观序列",
        "description": "按交易日或观测日保存的宏观指标序列。",
        "table": "macro_series_daily_v2",
        "date_field": "trade_date",
        "entity_field": "series_id",
        "category": "外部市场事实",
    },
    {
        "dataset": "stock_adjustment_factor",
        "label": "复权因子",
        "description": "按股票和交易日保存的复权因子，用于价格口径追溯。",
        "table": "stock_adjustment_factor_daily_v2",
        "date_field": "trade_date",
        "entity_field": "stock_code",
        "category": "行情事实",
    },
    {
        "dataset": "stock_corporate_action",
        "label": "公司行为",
        "description": "分红、送转和除权除息等公司行为及日期。",
        "table": "stock_corporate_action_v2",
        "date_field": "ex_date",
        "entity_field": "stock_code",
        "category": "基本面事实",
    },
    {
        "dataset": "benchmark_daily",
        "label": "基准指数行情",
        "description": "回测和复盘使用的基准指数日行情。",
        "table": "benchmark_daily_v2",
        "date_field": "trade_date",
        "entity_field": "benchmark_code",
        "category": "行情事实",
    },
)

_DATASET_BY_ID = {item["dataset"]: item for item in _DATASETS}


def _dataset_scope(dataset: str) -> tuple[list[str], list[Any]]:
    if dataset == "catalyst_event":
        return (
            ["json_valid(features_json)=1", "json_extract(features_json, '$.formal_origin')=?"],
            [FORMAL_CATALYST_ORIGIN],
        )
    return [], []


def _json_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def _row_to_browser_item(row: Any) -> dict[str, Any]:
    item = dict(row)
    for key, value in list(item.items()):
        if key.endswith("_json"):
            item[key.removesuffix("_json")] = _json_value(value)
            del item[key]
    return item


def _table_columns(conn: Any, table: str) -> list[dict[str, Any]]:
    return [
        {
            "name": str(row[1]),
            "type": str(row[2] or ""),
            "required": bool(row[3]),
        }
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    ]


def _table_exists(conn: Any, table: str) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
    )


def list_data_browser_catalog() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        datasets: list[dict[str, Any]] = []
        for definition in _DATASETS:
            table = str(definition["table"])
            columns = _table_columns(conn, table) if _table_exists(conn, table) else []
            available = bool(columns)
            date_field = str(definition["date_field"])
            latest_field = "updated_at" if any(item["name"] == "updated_at" for item in columns) else "created_at"
            if not any(item["name"] == latest_field for item in columns):
                latest_field = date_field
            summary = {"row_count": 0, "min_date": None, "max_date": None, "latest_updated_at": None}
            if available:
                scope, scope_params = _dataset_scope(str(definition["dataset"]))
                where = f" WHERE {' AND '.join(scope)}" if scope else ""
                row = conn.execute(
                    f"SELECT COUNT(*) AS row_count, MIN({date_field}) AS min_date, "
                    f"MAX({date_field}) AS max_date, MAX({latest_field}) AS latest_updated_at "
                    f"FROM {table}{where}",
                    scope_params,
                ).fetchone()
                summary = dict(row)
            datasets.append(
                {
                    **definition,
                    "available": available,
                    "columns": columns,
                    **summary,
                }
            )
    finally:
        conn.close()
    return {
        "datasets": datasets,
        "dataset_count": len(datasets),
        "available_count": sum(1 for item in datasets if item["available"]),
        "read_only": True,
        "policy": "只读取现有 V2 事实表，不触发更新、不创建快照、不改变任何数据。",
    }


def list_data_browser_records(
    dataset: str,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    domain_id: str | None = None,
    entity: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    definition = _DATASET_BY_ID.get(dataset)
    if definition is None:
        raise ValueError(f"Unknown data browser dataset: {dataset}")
    init_db()
    safe_limit = max(1, min(int(limit), 5000))
    safe_offset = max(0, min(int(offset), 100000))
    table = str(definition["table"])
    date_field = str(definition["date_field"])
    entity_field = str(definition["entity_field"])
    conn = get_conn()
    try:
        columns = {item["name"] for item in _table_columns(conn, table)}
    finally:
        conn.close()
    if not columns:
        raise ValueError(f"Data browser table is unavailable: {table}")
    if date_field not in columns or entity_field not in columns:
        raise ValueError(f"Data browser schema is incomplete: {table}")
    if domain_id and "domain_id" not in columns:
        raise ValueError(f"Dataset does not support domain_id filter: {dataset}")
    clauses, params = _dataset_scope(dataset)
    if start_date:
        clauses.append(f"substr({date_field}, 1, 10) >= ?")
        params.append(str(start_date)[:10])
    if end_date:
        clauses.append(f"substr({date_field}, 1, 10) <= ?")
        params.append(str(end_date)[:10])
    if domain_id:
        clauses.append("domain_id=?")
        params.append(domain_id)
    if entity:
        clauses.append(f"{entity_field}=?")
        params.append(entity)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = get_conn()
    try:
        total = int(conn.execute(f"SELECT COUNT(*) FROM {table}{where}", params).fetchone()[0])
        order_field = date_field
        columns = {item["name"] for item in _table_columns(conn, table)}
        order_sql = f"{order_field} DESC"
        if "updated_at" in columns and order_field != "updated_at":
            order_sql += ", updated_at DESC"
        rows = conn.execute(
            f"SELECT * FROM {table}{where} ORDER BY {order_sql} LIMIT ? OFFSET ?",
            [*params, safe_limit, safe_offset],
        ).fetchall()
    finally:
        conn.close()
    records = [_row_to_browser_item(row) for row in rows]
    return {
        "dataset": dataset,
        "label": definition["label"],
        "table": table,
        "date_field": date_field,
        "entity_field": entity_field,
        "records": records,
        "record_count": len(records),
        "total_count": total,
        "offset": safe_offset,
        "limit": safe_limit,
        "has_more": safe_offset + len(records) < total,
        "filters": {
            "start_date": start_date,
            "end_date": end_date,
            "domain_id": domain_id,
            "entity": entity,
        },
        "read_only": True,
    }


router = APIRouter(prefix="/data-browser", tags=["data-browser"])


@router.get("/catalog", response_model=DataBrowserResponse)
def data_browser_catalog() -> DataBrowserResponse:
    return DataBrowserResponse(ok=True, data=list_data_browser_catalog(), error=None)


@router.get("/records", response_model=DataBrowserResponse)
def data_browser_records(
    dataset: str = Query(..., min_length=1, max_length=80),
    start_date: str | None = Query(default=None, max_length=10),
    end_date: str | None = Query(default=None, max_length=10),
    domain_id: str | None = Query(default=None, max_length=120),
    entity: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=100, ge=1, le=5000),
    offset: int = Query(default=0, ge=0, le=100000),
) -> DataBrowserResponse:
    try:
        data = list_data_browser_records(
            dataset,
            start_date=start_date,
            end_date=end_date,
            domain_id=domain_id,
            entity=entity,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        return DataBrowserResponse(ok=False, data=None, error=str(exc))
    return DataBrowserResponse(ok=True, data=data, error=None)


__all__ = [
    "data_browser_catalog",
    "data_browser_records",
    "list_data_browser_catalog",
    "list_data_browser_records",
    "router",
]
