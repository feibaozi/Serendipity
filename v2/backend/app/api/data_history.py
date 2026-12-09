from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from app.data_history.jobs import create_stock_daily_job, execute_stock_daily_job, get_stock_daily_job, list_stock_daily_jobs, retry_failed_stock_daily_job
from app.data_history.stock_basic import get_stock_basic_quality, list_stock_basic_records, upsert_stock_basic_records
from app.data_history.stock_financial import get_stock_financial_quality, list_stock_financial_records, upsert_stock_financial_records
from app.data_history.financial_coverage import get_financial_coverage, list_financial_period_calendar
from app.data_history.exceptions import (
    get_exception_case,
    get_exception_summary,
    list_exception_cases,
    sync_financial_exception_cases,
    update_exception_case,
)
from app.data_history.exception_investigation import investigate_exception_case
from app.data_history.sector_daily import list_sector_daily_records, upsert_sector_daily_records
from app.data_history.sector_daily_canonical import get_choice_sector_daily_quality
from app.data_history.sector_daily_canonical import (
    audit_sector_daily_recovery,
    get_system_sector_daily_quality,
    list_system_sector_daily_records,
    materialize_sector_daily_canonical,
)
from app.data_history.market_breadth_adapter import fetch_and_write_market_breadth
from app.data_history.market_breadth import get_market_breadth_quality, list_market_breadth_records, upsert_market_breadth_records
from app.data_history.market_context_jobs import (
    create_market_context_audit_job,
    execute_market_context_audit_job,
    get_market_context_audit_job,
    list_market_context_audit_jobs,
)
from app.data_history.market_context_repairs import (
    create_market_context_repair_job,
    execute_market_context_repair_job,
    get_market_context_repair_job,
    list_market_context_repair_jobs,
    rerun_market_context_repair_job,
)
from app.data_history.market_context_source_probe import (
    available_probe_candidates,
    create_market_context_source_probe_job,
    execute_market_context_source_probe_job,
    get_market_context_source_probe_job,
    list_market_context_source_probe_jobs,
    rerun_market_context_source_probe_job,
)
from app.data_history.source_baselines import approve_source_baselines, list_source_baselines
from app.data_history.source_governance import require_approved_baseline
from app.data_history.market_context_quality import get_market_context_quality
from app.data_history.news import get_news_quality, list_news_records, upsert_news_records
from app.data_history.market_snapshot import get_market_snapshot_quality, list_market_snapshots, upsert_market_snapshot
from app.data_history.market_environment import get_market_environment_quality
from app.data_history.capital_flow import get_market_moneyflow_quality
from app.catalysts.repository import get_catalyst_event_quality
from app.data_history.trade_calendar import (
    get_official_history_scope,
    get_trade_calendar_quality,
    list_trade_calendar_records,
    refresh_trade_calendar,
    upsert_trade_calendar_records,
)
from app.data_history.coverage import get_coverage_matrix, get_table_coverage
from app.data_history.gap_jobs import (
    create_coverage_gap_job,
    create_financial_coverage_gap_job,
    execute_coverage_gap_job,
    get_coverage_gap_job,
    list_coverage_gap_jobs,
)
from app.themes.snapshots import get_theme_score_snapshot_quality
from app.themes.stages import get_theme_stage_snapshot_quality
from app.themes.opportunities import get_chain_opportunity_snapshot_quality
from app.market_universe.daily_update import get_daily_update_quality
from app.market_universe.choice_industry_membership import get_choice_industry_membership_quality
from app.market_universe.service import get_universe_coverage
from app.db.connection import get_conn, init_db
from app.market_universe.sector_source_contract import DEFAULT_SECTOR_SOURCE_ID
from app.data_history.stock_daily import (
    get_stock_daily_quality,
    list_stock_daily_records,
    upsert_stock_daily_records,
)


class HistoryResponse(BaseModel):
    ok: bool
    data: dict | list | None = None
    error: str | None = None


class StockDailyWriteRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict[str, Any]] = Field(default_factory=list)
    fetched_at: str | None = None
    data_version: str = Field(default="v0", min_length=1, max_length=50)
    quality_status: str = Field(default="unknown", min_length=1, max_length=50)
    enforce_baseline: bool = False


class StockFinancialWriteRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict[str, Any]] = Field(default_factory=list)
    fetched_at: str | None = None
    data_version: str = Field(default="v0", min_length=1, max_length=50)
    quality_status: str = Field(default="unknown", min_length=1, max_length=50)


class SectorDailyWriteRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict[str, Any]] = Field(default_factory=list)
    fetched_at: str | None = None
    data_version: str = Field(default="v0", min_length=1, max_length=50)
    quality_status: str = Field(default="unknown", min_length=1, max_length=50)
    enforce_baseline: bool = False


class SectorDailyFetchWriteRequest(BaseModel):
    trade_date: str = Field(min_length=8, max_length=10)
    source_id: str = Field(default="tushare/ths_daily", min_length=1, max_length=200)
    limit: int = Field(default=5000, ge=1, le=5000)
    confirm_write: bool = False
    enforce_baseline: bool = True


class CanonicalSectorDailyMaterializeRequest(BaseModel):
    start_date: str = Field(min_length=8, max_length=10)
    end_date: str = Field(min_length=8, max_length=10)
    sector_codes: list[str] = Field(default_factory=list, max_length=2000)
    only_missing_raw: bool = True
    sector_source_id: str = Field(default=DEFAULT_SECTOR_SOURCE_ID, pattern="^choice/sector$")


class MarketBreadthFetchWriteRequest(BaseModel):
    trade_date: str = Field(min_length=8, max_length=10)
    source_id: str = Field(default="derived/stock_daily_v2", min_length=1, max_length=200)
    confirm_write: bool = False
    enforce_baseline: bool = True


class MarketBreadthWriteRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict[str, Any]] = Field(default_factory=list)
    fetched_at: str | None = None
    data_version: str = Field(default="v0", min_length=1, max_length=50)
    quality_status: str = Field(default="unknown", min_length=1, max_length=50)
    enforce_baseline: bool = False


class NewsWriteRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict[str, Any]] = Field(default_factory=list)
    fetched_at: str | None = None
    data_version: str = Field(default="v0", min_length=1, max_length=50)
    quality_status: str = Field(default="unknown", min_length=1, max_length=50)


class TradeCalendarWriteRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    market: str = Field(default="CN_A_SHARE", min_length=1, max_length=50)
    records: list[dict[str, Any]] = Field(default_factory=list)
    fetched_at: str | None = None
    data_version: str = Field(default="v0", min_length=1, max_length=50)
    quality_status: str = Field(default="unknown", min_length=1, max_length=50)


class TradeCalendarRefreshRequest(BaseModel):
    market: str = Field(default="CN_A_SHARE", min_length=1, max_length=50)
    start_date: str | None = None
    end_date: str | None = None


class StockDailyJobRequest(BaseModel):
    symbols: list[str] = Field(default_factory=list, max_length=5000)
    full_market: bool = False
    start_date: str | None = None
    end_date: str | None = None
    per_stock_limit: int = Field(default=500, ge=1, le=5000)
    batch_size: int = Field(default=20, ge=1, le=500)
    max_retries: int = Field(default=1, ge=0, le=3)


class CoverageGapJobRequest(BaseModel):
    table_key: str = Field(min_length=1, max_length=100)
    start_date: str = Field(min_length=8, max_length=20)
    end_date: str = Field(min_length=8, max_length=20)
    market: str = Field(default="CN_A_SHARE", min_length=1, max_length=50)
    source_id: str | None = Field(default=None, max_length=200)
    stock_code: str | None = Field(default=None, max_length=50)
    sector_code: str | None = Field(default=None, max_length=100)
    domain_id: str | None = Field(default=None, max_length=200)
    theme_id: str | None = Field(default=None, max_length=200)
    snapshot_type: str | None = Field(default=None, max_length=100)
    score_version: str | None = Field(default=None, max_length=100)
    max_symbols: int = Field(default=5000, ge=1, le=5000)
    max_retries: int = Field(default=1, ge=0, le=3)


class FinancialCoverageGapJobRequest(BaseModel):
    as_of: str | None = None
    start_period: str | None = None
    end_period: str | None = None
    stock_code: str | None = Field(default=None, max_length=50)
    stock_codes: list[str] = Field(default_factory=list, max_length=5000)
    max_symbols: int = Field(default=5000, ge=1, le=5000)
    max_retries: int = Field(default=1, ge=0, le=3)


class QualityGapRepairRequest(BaseModel):
    table_key: str = Field(min_length=1, max_length=100)


class DataExceptionUpdateRequest(BaseModel):
    resolution_state: str = Field(min_length=1, max_length=40)
    impact_scope: str | None = Field(default=None, max_length=40)
    blocking: bool | None = None
    retryable: bool | None = None
    evidence_ids: list[str] | None = Field(default=None, max_length=100)
    llm_run_id: str | None = Field(default=None, max_length=100)
    next_review_at: str | None = Field(default=None, max_length=40)
    resolution_note: str | None = Field(default=None, max_length=2000)


class MarketContextAuditJobRequest(BaseModel):
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)
    market: str = Field(default="CN_A_SHARE", min_length=1, max_length=50)


class MarketContextRepairJobRequest(BaseModel):
    start_date: str = Field(min_length=8, max_length=20)
    end_date: str = Field(min_length=8, max_length=20)
    market: str = Field(default="CN_A_SHARE", min_length=1, max_length=50)
    confirm_write: bool = False


class MarketContextSourceProbeJobRequest(BaseModel):
    start_date: str = Field(min_length=8, max_length=20)
    end_date: str = Field(min_length=8, max_length=20)
    market: str = Field(default="CN_A_SHARE", min_length=1, max_length=50)
    candidate_ids: list[str] = Field(default_factory=list, max_length=10)
    symbols: list[str] = Field(default_factory=list, max_length=20)
    max_dates: int = Field(default=31, ge=1, le=31)


class MarketContextSourceBaselineSelection(BaseModel):
    category: str = Field(min_length=1, max_length=50)
    primary_source_id: str = Field(min_length=1, max_length=200)


class MarketContextSourceBaselineRequest(BaseModel):
    job_id: str = Field(min_length=1, max_length=100)
    selections: list[MarketContextSourceBaselineSelection] = Field(min_length=1, max_length=10)
    approved_by: str = Field(default="user", min_length=1, max_length=100)


router = APIRouter(prefix="/history", tags=["history"])

_QUALITY_DIMENSIONS = {
    "stock_basic_v2": ("entity", "stock_count", "min_list_date", "max_list_date"),
    "stock_daily_v2": ("trade_date", "stock_count", "min_trade_date", "max_trade_date"),
    "stock_financial_v2": ("report_period", "stock_count", "min_report_period", "max_report_period"),
    "sector_daily_v2": ("trade_date", "sector_count", "min_trade_date", "max_trade_date"),
    "market_breadth_daily_v2": ("trade_date", None, "min_trade_date", "max_trade_date"),
    "market_moneyflow_daily_v2": ("trade_date", None, "min_trade_date", "max_trade_date"),
    "news_policy_raw_v2": ("event_date", None, "min_event_date", "max_event_date"),
    "market_snapshot_daily_v2": ("trade_date", None, "min_trade_date", "max_trade_date"),
    "market_environment_snapshot_v2": ("trade_date", None, "min_trade_date", "max_trade_date"),
    "catalyst_event_v2": ("event_date", None, "min_event_date", "max_event_date"),
    "theme_score_snapshot_v2": ("snapshot_date", "theme_count", "min_snapshot_date", "max_snapshot_date"),
    "theme_stage_snapshot_v2": ("snapshot_date", "theme_count", "min_snapshot_date", "max_snapshot_date"),
    "chain_opportunity_snapshot_v2": ("snapshot_date", "node_count", "min_snapshot_date", "max_snapshot_date"),
}

_QUALITY_DOMAIN_META = {
    "stock_basic_v2": {"domain_id": "stock_master", "label": "股票主数据", "category": "核心数据"},
    "stock_daily_v2": {"domain_id": "stock_daily", "label": "个股日行情", "category": "核心数据"},
    "stock_financial_v2": {"domain_id": "financial", "label": "财务数据", "category": "研究数据"},
    "sector_daily_v2": {"domain_id": "sector_daily", "label": "板块日行情", "category": "市场数据"},
    "market_breadth_daily_v2": {"domain_id": "market_breadth", "label": "市场宽度", "category": "市场数据"},
    "market_moneyflow_daily_v2": {"domain_id": "market_moneyflow", "label": "市场资金流", "category": "市场数据"},
    "news_policy_raw_v2": {"domain_id": "news_policy", "label": "新闻政策", "category": "资讯数据"},
    "market_snapshot_daily_v2": {"domain_id": "market_snapshot", "label": "市场日快照", "category": "市场数据"},
    "market_environment_snapshot_v2": {"domain_id": "market_environment", "label": "市场环境评分", "category": "决策数据"},
    "catalyst_event_v2": {"domain_id": "catalyst_event", "label": "催化事件", "category": "决策数据"},
    "theme_score_snapshot_v2": {"domain_id": "theme_score", "label": "题材评分", "category": "信号数据"},
    "theme_stage_snapshot_v2": {"domain_id": "theme_stage", "label": "题材阶段", "category": "决策数据"},
    "chain_opportunity_snapshot_v2": {"domain_id": "chain_opportunity", "label": "产业链机会", "category": "决策数据"},
}

_QUALITY_DATA_LAYER_META = {
    "source_fact": {
        "label": "源事实",
        "description": "来自数据源并经过字段标准化的原始业务事实。",
    },
    "board_capability": {
        "label": "板块能力",
        "description": "板块目录、成员、日行情和历史口径对照能力。",
    },
    "derived_materialization": {
        "label": "派生物化",
        "description": "基于源事实和规则生成的评分、阶段、信号与快照。",
    },
    "low_frequency_extension": {
        "label": "低频扩展",
        "description": "新闻、政策、宏观及其他非逐日核心资料。",
    },
}

_QUALITY_DATA_LAYER_BY_DOMAIN = {
    "trade_calendar": "source_fact",
    "core_universe": "derived_materialization",
    "stock_master": "source_fact",
    "stock_daily": "source_fact",
    "financial": "source_fact",
    "sector_daily": "board_capability",
    "market_breadth": "source_fact",
    "market_moneyflow": "source_fact",
    "news_policy": "low_frequency_extension",
    "market_snapshot": "derived_materialization",
    "market_environment": "derived_materialization",
    "catalyst_event": "derived_materialization",
    "theme_score": "derived_materialization",
    "theme_stage": "derived_materialization",
    "chain_opportunity": "derived_materialization",
    "industry_mapping": "board_capability",
    "universe_history": "derived_materialization",
}

_HISTORICAL_ONLY_COVERAGE_TABLES = frozenset(
    {
        "theme_score_snapshot_v2",
        "theme_stage_snapshot_v2",
        "chain_opportunity_snapshot_v2",
    }
)


def _quality_data_layer(domain_id: str) -> str:
    return _QUALITY_DATA_LAYER_BY_DOMAIN.get(domain_id, "source_fact")


def _is_historical_only_coverage_gap(
    table_key: str,
    coverage: dict[str, Any] | None,
) -> bool:
    """Return whether a date gap leaves the latest official day covered.

    Historical derived snapshots remain strict inputs for replay, but they do
    not block today's pipeline when the official end date itself is present.
    """

    if table_key not in _HISTORICAL_ONLY_COVERAGE_TABLES or not coverage:
        return False
    expected_end = str(
        coverage.get("expected_end_date") or coverage.get("end_date") or ""
    ).strip()
    if not expected_end:
        return False
    missing_dates = {
        str(value).strip()
        for value in coverage.get("missing_dates") or []
        if str(value).strip()
    }
    return expected_end not in missing_dates

_QUALITY_ACTION_META = {
    "trade_calendar": {"priority": "P0", "impact_scope": ["all_downstream"]},
    "core_universe": {"priority": "P0", "impact_scope": ["market_monitoring", "backtest", "all_downstream"]},
    "stock_master": {"priority": "P0", "impact_scope": ["universe", "all_downstream"]},
    "stock_daily": {"priority": "P0", "impact_scope": ["market_monitoring", "backtest", "stock_research"]},
    "financial": {"priority": "P1", "impact_scope": ["stock_scoring", "stock_research"]},
    "sector_daily": {"priority": "P1", "impact_scope": ["sector_monitoring", "industry_mapping"]},
    "market_breadth": {"priority": "P0", "impact_scope": ["market_monitoring", "market_sentiment"]},
    "market_moneyflow": {"priority": "P1", "impact_scope": ["market_monitoring", "capital_flow", "evidence_traceability"]},
    "news_policy": {"priority": "P2", "impact_scope": ["theme_discovery", "evidence_traceability"]},
    "market_snapshot": {"priority": "P0", "impact_scope": ["market_monitoring", "daily_review"]},
    "market_environment": {"priority": "P0", "impact_scope": ["market_monitoring", "decision_layer"]},
    "catalyst_event": {"priority": "P1", "impact_scope": ["theme_discovery", "theme_stage", "evidence_traceability"]},
    "theme_score": {"priority": "P1", "impact_scope": ["theme_discovery", "theme_review"]},
    "theme_stage": {"priority": "P1", "impact_scope": ["theme_review", "decision_layer"]},
    "chain_opportunity": {"priority": "P1", "impact_scope": ["industry_mapping", "theme_review", "decision_layer"]},
    "industry_mapping": {"priority": "P1", "impact_scope": ["industry_mapping", "backtest"]},
    "universe_history": {"priority": "P0", "impact_scope": ["backtest", "historical_state", "market_monitoring"]},
}


def _quality_action_contract(
    domain_id: str,
    status: str,
    blocking_reasons: list[str],
    quality_flags: list[str],
    retryable: bool,
) -> dict[str, Any]:
    """Return the shared next-action contract for a quality domain."""

    meta = _QUALITY_ACTION_META[domain_id]
    if status == "passed":
        action = "none"
        repairable = False
    elif status == "known_exception":
        action = "investigate_data_exceptions"
        repairable = False
    elif domain_id == "trade_calendar":
        action = "refresh_trade_calendar"
        repairable = retryable
    elif domain_id == "core_universe":
        action = "rerun_target_day"
        repairable = retryable
    elif domain_id == "stock_master":
        action = "refresh_stock_master"
        repairable = retryable
    elif domain_id == "financial":
        action = "create_financial_gap_job"
        repairable = retryable
    elif domain_id == "industry_mapping":
        action = "refresh_industry_membership" if retryable else "review_mapping_quality"
        repairable = False
    elif domain_id == "universe_history":
        action = "create_universe_backfill_job"
        repairable = False
    elif domain_id == "market_breadth" and any(flag.startswith("source_capability_gap:") for flag in quality_flags):
        action = "review_source_capability_gap"
        repairable = False
    elif domain_id in {"stock_daily", "market_snapshot", "theme_score"} and "date_coverage_incomplete" in blocking_reasons:
        action = "create_coverage_gap_job" if domain_id == "stock_daily" else "review_missing_dates"
        repairable = domain_id == "stock_daily" and retryable
    elif domain_id == "news_policy" and (
        "news_evidence_incomplete" in quality_flags
        or "source_capability_gap:news_url" in quality_flags
    ):
        action = "review_source_contract"
        repairable = False
    elif domain_id == "sector_daily":
        action = "review_missing_dates" if "date_coverage_incomplete" in blocking_reasons else "review_source_contract"
        repairable = False
    elif domain_id == "market_snapshot":
        action = "review_snapshot_quality"
        repairable = False
    elif domain_id == "theme_score":
        action = "refresh_theme_snapshot"
        repairable = retryable
    elif domain_id == "catalyst_event":
        action = "review_catalyst_mapping"
        repairable = False
    else:
        action = "review_quality_evidence"
        repairable = retryable
    return {
        "action_priority": meta["priority"],
        "impact_scope": list(meta["impact_scope"]),
        "recommended_action": action,
        "repairable": repairable,
        "data_layer": _quality_data_layer(domain_id),
        "data_layer_label": _QUALITY_DATA_LAYER_META[_quality_data_layer(domain_id)]["label"],
        "data_layer_description": _QUALITY_DATA_LAYER_META[_quality_data_layer(domain_id)]["description"],
    }


def _quality_domain_status(
    table_key: str,
    table: dict[str, Any],
    coverage: dict[str, Any] | None,
    financial_coverage: dict[str, Any] | None,
    exception_cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a stable, read-only status contract for one business data domain."""

    row_count = int(table.get("row_count") or 0)
    source_count = int(table.get("source_count") or 0)
    flags: list[str] = []
    blocking_reasons: list[str] = []
    retryable = False
    blocking_scope: str | None = None
    status = "passed"
    reason = "当前范围内数据可用"
    coverage_pct = None
    expected_date_count = None
    covered_date_count = None
    missing_date_count = None
    missing_items: list[str] = []

    if table_key == "stock_basic_v2":
        missing_name_count = int(table.get("missing_name_count") or 0)
        if row_count == 0:
            status = "missing"
            reason = "股票主数据为空"
            blocking_reasons.append("stock_master_empty")
        elif missing_name_count:
            status = "warning"
            reason = f"有 {missing_name_count} 条股票缺少名称"
            flags.append("missing_stock_name")
        else:
            reason = f"已覆盖 {row_count:,} 条股票主数据"
    elif table_key == "stock_financial_v2":
        financial = financial_coverage or {}
        financial_status = str(financial.get("coverage_status") or "pending")
        if financial_status in {"stock_universe_missing", "no_due_period"}:
            status = "pending"
            reason = "等待可适用的财务报告期或股票宇宙"
        elif financial_status in {"failed", "warning"}:
            status = "warning" if financial_status == "warning" else "failed"
            reason = str(financial.get("quality_note") or "财务覆盖存在缺口")
        elif financial_status == "passed":
            reason = "到期报告期和必需字段已通过覆盖校验"
        else:
            status = "pending" if row_count == 0 else "warning"
            reason = "财务覆盖规则尚未完成计算"
        coverage_pct = financial.get("coverage_pct")
        expected_date_count = int(financial.get("due_report_period_count") or 0) or None
        covered_date_count = int(financial.get("usable_cell_count") or 0) or None
        missing_date_count = int(financial.get("missing_overdue_count") or 0)
        active_exception_cases = [
            item
            for item in exception_cases or []
            if item.get("object_type") == "stock_financial"
            and item.get("exception_type") == "source_no_observation"
            and str(item.get("resolution_state") or "") in {"detected", "searching", "confirmed", "manual_review"}
        ]
        exception_codes = {
            str(item.get("object_key") or "").strip()
            for item in active_exception_cases
            if str(item.get("object_key") or "").strip()
        }
        missing_codes = {
            str(item).strip()
            for item in financial.get("missing_overdue_stock_codes") or []
            if str(item).strip()
        }
        reported_incomplete = int(financial.get("reported_incomplete_count") or 0)
        source_failed = int(financial.get("source_failed_count") or 0)
        all_missing_isolated = bool(missing_codes) and missing_codes.issubset(exception_codes)
        if missing_date_count:
            if all_missing_isolated:
                flags.append("known_exception:source_no_observation")
                if not reported_incomplete and not source_failed:
                    status = "known_exception"
                    reason = f"有 {len(missing_codes)} 只股票的目标报告期未从已验收来源观测到，已隔离为待核验特殊情况"
                else:
                    reason = (
                        f"已披露但字段不完整 {reported_incomplete} 条；另有 {len(missing_codes)} 只股票的源端无观测已隔离为特殊情况"
                    )
            else:
                blocking_reasons.append("financial_coverage_incomplete")
                retryable = True
        if source_failed:
            flags.append("financial_source_failed")
    elif coverage is not None:
        coverage_status = str(coverage.get("coverage_status") or "pending")
        coverage_pct = coverage.get("coverage_pct")
        expected_date_count = coverage.get("expected_date_count")
        covered_date_count = coverage.get("covered_date_count")
        missing_date_count = coverage.get("missing_date_count")
        missing_items = [str(item) for item in (coverage.get("missing_dates") or [])]
        if coverage_status == "passed":
            reason = "当前覆盖区间内无交易日缺口"
        elif coverage_status in {"pending_calendar", "calendar_missing", "calendar_out_of_range"}:
            status = "pending"
            reason = "等待交易日历或有效覆盖区间"
        elif coverage_status in {"failed", "warning"}:
            status = "failed" if coverage_status == "failed" else "warning"
            reason = f"覆盖缺口 {int(missing_date_count or 0)} 个交易日"
            blocking_reasons.append("date_coverage_incomplete")
            retryable = True
            blocking_scope = (
                "historical_replay"
                if _is_historical_only_coverage_gap(table_key, coverage)
                else "operational"
            )
        else:
            status = "pending"
            reason = "覆盖状态待计算"
    else:
        if row_count == 0:
            status = "missing"
            reason = "当前没有可用数据"
            blocking_reasons.append("no_data")
        elif table_key == "market_breadth_daily_v2":
            missing = sum(int(table.get(f"missing_{name}_count") or 0) for name in ("amount", "breadth", "limit", "broken_board"))
            if missing:
                status = "warning"
                reason = f"存在 {missing} 个市场宽度字段缺失"
                flags.append("missing_market_breadth_fields")
                if int(table.get("missing_broken_board_count") or 0) == row_count and row_count:
                    flags.append("source_capability_gap:broken_board_count")
                if int(table.get("missing_amount_count") or 0) == row_count and row_count:
                    flags.append("source_capability_gap:amount")
        elif table_key == "market_snapshot_daily_v2" and int(table.get("non_passed_count") or 0):
            status = "warning"
            reason = f"有 {int(table.get('non_passed_count') or 0)} 条快照质量未通过"
            flags.append("snapshot_quality_degraded")
        elif table_key == "market_environment_snapshot_v2" and int(table.get("partial_count") or 0):
            status = "warning"
            reason = f"存在 {int(table.get('partial_count') or 0)} 条市场环境评分缺少部分维度"
            flags.append("market_environment_partial")
        elif table_key == "catalyst_event_v2":
            warning_count = int(table.get("warning_count") or 0)
            unmapped_count = int(table.get("unmapped_count") or 0)
            if warning_count or unmapped_count:
                status = "warning"
                reason = f"有 {warning_count + unmapped_count} 条催化事件需要关联或复核"
                if unmapped_count:
                    flags.append("catalyst_relation_incomplete")
                if warning_count:
                    flags.append("catalyst_event_warning")
        elif table_key == "news_policy_raw_v2":
            missing_text = int(table.get("missing_text_count") or 0)
            missing_url = int(table.get("missing_url_count") or 0)
            missing_title = int(table.get("missing_title_count") or 0)
            if missing_text or missing_title:
                status = "warning"
                reason = f"存在 {missing_text + missing_title} 条资讯缺少正文或标题"
                flags.append("news_evidence_incomplete")
                if missing_url:
                    flags.append("source_capability_gap:news_url")
            elif missing_url:
                status = "warning"
                reason = f"有 {missing_url} 条资讯未提供原文 URL，但正文/标题可用"
                flags.append("source_capability_gap:news_url")
        reason = reason if status != "passed" else f"已记录 {row_count:,} 行数据"

    if table_key == "market_breadth_daily_v2" and row_count:
        if int(table.get("missing_broken_board_count") or 0) == row_count:
            if "source_capability_gap:broken_board_count" not in flags:
                flags.append("source_capability_gap:broken_board_count")
        if int(table.get("missing_amount_count") or 0) == row_count:
            if "source_capability_gap:amount" not in flags:
                flags.append("source_capability_gap:amount")

    meta = _QUALITY_DOMAIN_META[table_key]
    business_date_label = {
        "stock_basic_v2": "上市范围",
        "stock_financial_v2": "最新报告期",
        "news_policy_raw_v2": "最新事件日",
        "catalyst_event_v2": "最新事件日",
    }.get(table_key, "最新业务日")
    if table_key == "stock_basic_v2":
        rule_note = "按主数据行数和股票名称完整性判断；上市范围不等于最新交易日。"
    elif table_key == "stock_financial_v2":
        rule_note = "按适用报告期、披露截止日、上市日期和必需字段计算；不适用的历史单元不计入缺口。"
    elif coverage is not None:
        rule_note = "按交易日历的开放日集合，对比实际入库业务日期；缺口不会被静默补成通过。"
    elif table_key == "news_policy_raw_v2":
        rule_note = "按事件日期、标题、摘要/正文和来源链接完整性判断；资讯覆盖是事件型数据，不强行等同于逐日行情。"
    elif table_key == "catalyst_event_v2":
        rule_note = "仅由已确认文本证据关系正式物化；原始新闻和候选关系不会计入催化事件覆盖或正式评分。"
    else:
        rule_note = "按实际入库行数、字段完整性和来源质量判断。"
    source_details = [dict(item) for item in (table.get("sources") or []) if isinstance(item, dict)]
    observed_range = {
        "start": table.get("min_business_date"),
        "end": table.get("max_business_date"),
    }
    expected_range = {
        "start": (coverage.get("expected_start_date") or coverage.get("start_date")) if coverage else None,
        "end": (coverage.get("expected_end_date") or coverage.get("end_date")) if coverage else None,
    }
    if table_key == "stock_financial_v2":
        report_periods = [
            str(item.get("report_period"))
            for item in (financial_coverage or {}).get("report_periods") or []
            if item.get("report_period")
        ]
        if report_periods:
            expected_range = {"start": min(report_periods), "end": max(report_periods)}
    action_contract = _quality_action_contract(
        str(meta["domain_id"]),
        status,
        blocking_reasons,
        flags,
        retryable,
    )
    return {
        **meta,
        "table_key": table_key,
        "status": status,
        "status_reason": reason,
        "retryable": retryable,
        "blocking_scope": blocking_scope,
        **action_contract,
        "blocking_reasons": blocking_reasons,
        "quality_flags": flags,
        "row_count": row_count,
        "entity_count": table.get("entity_count"),
        "source_count": source_count,
        "source_ids": [str(item.get("source_id")) for item in (table.get("sources") or []) if item.get("source_id")],
        "business_date_label": business_date_label,
        "rule_note": rule_note,
        "source_details": source_details,
        "observed_range": observed_range,
        "expected_range": expected_range,
        "latest_business_date": table.get("latest_business_date"),
        "min_business_date": table.get("min_business_date"),
        "max_business_date": table.get("max_business_date"),
        "latest_ingested_at": table.get("latest_ingested_at"),
        "coverage_pct": coverage_pct,
        "expected_date_count": expected_date_count,
        "covered_date_count": covered_date_count,
        "missing_date_count": missing_date_count,
        "missing_items": missing_items[:20],
        "exception_count": len(active_exception_cases) if table_key == "stock_financial_v2" else 0,
        "exception_cases": active_exception_cases[:50] if table_key == "stock_financial_v2" else [],
    }


def _trade_calendar_quality_domain(quality: dict[str, Any]) -> dict[str, Any]:
    """Expose the official date basis as a first-class source-fact quality domain."""

    row_count = int(quality.get("row_count") or 0)
    open_date_count = int(quality.get("open_date_count") or 0)
    status = "passed" if quality.get("calendar_status") == "ready" and open_date_count else (
        "missing" if row_count == 0 else "warning"
    )
    blocking_reasons = [] if status == "passed" else ["trade_calendar_not_ready"]
    retryable = status != "passed"
    action_contract = _quality_action_contract(
        "trade_calendar", status, blocking_reasons, [], retryable
    )
    return {
        "domain_id": "trade_calendar",
        "label": "交易日历",
        "category": "核心数据",
        "table_key": "trade_calendar_v2",
        "status": status,
        "status_reason": "官方开市日集合可用" if status == "passed" else "官方开市日集合尚未准备好",
        "retryable": retryable,
        **action_contract,
        "blocking_reasons": blocking_reasons,
        "quality_flags": [],
        "row_count": row_count,
        "entity_count": 1,
        "source_count": int(quality.get("source_count") or 0),
        "source_ids": [
            str(item.get("source_id"))
            for item in quality.get("sources") or []
            if item.get("source_id")
        ],
        "business_date_label": "官方最新开市日",
        "rule_note": "所有逐日覆盖率、历史回放和回测准入均以 CN_A_SHARE 的开市日集合为日期基准。",
        "source_details": [dict(item) for item in quality.get("sources") or []],
        "observed_range": {
            "start": quality.get("min_trade_date"),
            "end": quality.get("max_trade_date"),
        },
        "expected_range": {
            "start": quality.get("min_trade_date"),
            "end": quality.get("max_trade_date"),
        },
        "latest_business_date": quality.get("max_trade_date"),
        "min_business_date": quality.get("min_trade_date"),
        "max_business_date": quality.get("max_trade_date"),
        "latest_ingested_at": quality.get("latest_fetched_at"),
        "coverage_pct": 100.0 if status == "passed" else None,
        "expected_date_count": open_date_count or None,
        "covered_date_count": open_date_count or 0,
        "missing_date_count": 0 if status == "passed" else None,
        "missing_items": blocking_reasons,
    }


def _core_universe_quality_domain(quality: dict[str, Any]) -> dict[str, Any]:
    """Adapt the strict daily universe report into the shared quality-domain contract."""

    history_state = quality.get("history_state") or {}
    daily_price = quality.get("daily_price") or {}
    snapshot = quality.get("universe_snapshot") or {}
    blocking_reasons = [str(item) for item in (quality.get("blocking_reasons") or [])]
    strict_ready = bool(quality.get("strict_ready"))
    status = "passed" if strict_ready else "failed"
    target_date = quality.get("as_of_date")
    coverage_values = [
        value for value in (history_state.get("coverage_pct"), daily_price.get("coverage_pct"))
        if isinstance(value, (int, float))
    ]
    source_details = [
        {
            "source_id": "stock_master_v2",
            "row_count": quality.get("stock_master_count") or 0,
            "latest_fetched_at": history_state.get("latest_fetched_at"),
            "quality_status": "passed" if (quality.get("stock_master_count") or 0) else "missing",
        },
        {
            "source_id": "history_state_v2",
            "row_count": history_state.get("row_count") or 0,
            "latest_fetched_at": history_state.get("latest_fetched_at"),
            "quality_status": "passed" if history_state.get("coverage_pct") == 100 else "warning",
        },
        {
            "source_id": "v2/stock_daily_v2",
            "row_count": daily_price.get("stock_count") or 0,
            "latest_fetched_at": daily_price.get("latest_fetched_at"),
            "quality_status": "passed" if daily_price.get("coverage_pct") == 100 and not daily_price.get("missing_close_count") else "warning",
        },
    ]
    retryable_reasons = {
        "history_state_missing",
        "history_state_not_strict",
        "universe_snapshot_missing",
        "daily_price_missing",
        "daily_price_scope_incomplete",
        "daily_price_close_missing",
    }


    action_contract = _quality_action_contract(
        "core_universe",
        status,
        blocking_reasons,
        [] if strict_ready else ["core_universe_blocked"],
        bool(set(blocking_reasons) & retryable_reasons),
    )
    return {
        "domain_id": "core_universe",
        "label": "核心市场宇宙",
        "category": "核心数据",
        "table_key": "market_universe_daily",
        "status": status,
        "status_reason": "核心宇宙严格可用于回测" if strict_ready else "；".join(blocking_reasons) or "核心宇宙尚未通过严格校验",
        "retryable": bool(set(blocking_reasons) & retryable_reasons),
        **action_contract,
        "blocking_reasons": blocking_reasons,
        "quality_flags": [] if strict_ready else ["core_universe_blocked"],
        "row_count": int(quality.get("stock_master_count") or 0),
        "entity_count": int(quality.get("stock_master_count") or 0),
        "source_count": len(source_details),
        "source_ids": [str(item["source_id"]) for item in source_details],
        "business_date_label": "最新开市日",
        "latest_business_date": target_date,
        "min_business_date": target_date,
        "max_business_date": target_date,
        "latest_ingested_at": max(
            [str(item["latest_fetched_at"]) for item in source_details if item.get("latest_fetched_at")]
            or [None]
        ),
        "coverage_pct": min(coverage_values) if coverage_values else None,
        "expected_date_count": 1 if target_date else None,
        "covered_date_count": 1 if strict_ready and target_date else 0 if target_date else None,
        "missing_date_count": 0 if strict_ready else 1 if target_date else None,
        "missing_items": blocking_reasons,
        "rule_note": "按目标开市日重建 BACKTEST_A 宇宙，并同时验证历史状态、快照和可交易成员日行情；严格通过才可用于回测。",
        "source_details": source_details,
        "observed_range": {"start": target_date, "end": target_date},
        "expected_range": {"start": target_date, "end": target_date},
        "snapshot_id": snapshot.get("snapshot_id"),
    }


def _industry_mapping_quality_domain(quality: dict[str, Any]) -> dict[str, Any]:
    row_count = int(quality.get("row_count") or 0)
    non_strict_count = int(quality.get("non_strict_row_count") or 0)
    status = "missing" if row_count == 0 else "warning" if non_strict_count else "passed"
    blocking_reasons = ["industry_membership_empty"] if row_count == 0 else []
    quality_flags = ["industry_membership_not_strict"] if non_strict_count else []
    retryable = row_count == 0
    action_contract = _quality_action_contract(
        "industry_mapping", status, blocking_reasons, quality_flags, retryable
    )
    return {
        "domain_id": "industry_mapping",
        "label": "历史行业映射",
        "category": "回测证据",
        "table_key": "sector_membership_interval_v2",
        "status": status,
        "status_reason": str(quality.get("quality_note") or "历史行业映射质量待检查"),
        "retryable": retryable,
        **action_contract,
        "blocking_reasons": blocking_reasons,
        "quality_flags": quality_flags,
        "row_count": row_count,
        "entity_count": quality.get("stock_count"),
        "source_count": int(quality.get("source_count") or 0),
        "source_ids": [str(item.get("source_id")) for item in quality.get("sources") or [] if item.get("source_id")],
        "business_date_label": "区间范围",
        "rule_note": "仅接受带有行业层级、起止日期和严格质量状态的历史区间；不会用当前行业标签回填过去。",
        "source_details": [dict(item) for item in quality.get("sources") or []],
        "observed_range": {"start": quality.get("min_in_date"), "end": quality.get("max_out_date")},
        "expected_range": {"start": None, "end": None},
        "latest_business_date": quality.get("max_out_date"),
        "min_business_date": quality.get("min_in_date"),
        "max_business_date": quality.get("max_out_date"),
        "latest_ingested_at": quality.get("latest_fetched_at"),
        "coverage_pct": (100.0 if status == "passed" else 0.0 if status == "missing" else None),
        "expected_date_count": None,
        "covered_date_count": quality.get("interval_start_count"),
        "missing_date_count": None,
        "missing_items": blocking_reasons,
    }


def _universe_history_quality_domain(coverage: dict[str, Any]) -> dict[str, Any]:
    missing_count = int(coverage.get("missing_date_count") or 0)
    expected_count = int(coverage.get("expected_date_count") or 0)
    covered_count = int(coverage.get("covered_date_count") or 0)
    status = "missing" if not coverage.get("snapshot_count") else "warning" if missing_count else "passed"
    blocking_reasons = ["universe_history_coverage_incomplete"] if missing_count else []
    quality_flags = ["universe_history_target_day_missing"] if "2026-08-14" in (coverage.get("missing_dates") or []) else []
    retryable = missing_count > 0
    action_contract = _quality_action_contract(
        "universe_history", status, blocking_reasons, quality_flags, retryable
    )
    return {
        "domain_id": "universe_history",
        "label": "历史宇宙覆盖",
        "category": "核心数据",
        "table_key": "market_universe_snapshot_v2",
        "status": status,
        "status_reason": f"历史宇宙覆盖 {covered_count} / {expected_count} 个开市日，缺口 {missing_count} 日",
        "retryable": retryable,
        "blocking_scope": "historical_replay" if blocking_reasons else None,
        **action_contract,
        "blocking_reasons": blocking_reasons,
        "quality_flags": quality_flags,
        "row_count": int(coverage.get("snapshot_count") or 0),
        "entity_count": coverage.get("master", {}).get("stock_count"),
        "source_count": int(coverage.get("calendar", {}).get("source_count") or 0),
        "source_ids": [str(item.get("source_id")) for item in coverage.get("calendar", {}).get("sources") or [] if item.get("source_id")],
        "business_date_label": "最新快照日",
        "rule_note": "按交易日历的开市日集合核对宇宙快照覆盖；历史状态、快照和个股日线缺一不可，不能用当前快照代替过去。",
        "source_details": [dict(item) for item in coverage.get("calendar", {}).get("sources") or []],
        "observed_range": {"start": coverage.get("start_date"), "end": coverage.get("latest_as_of_date")},
        "expected_range": {"start": coverage.get("start_date"), "end": coverage.get("end_date")},
        "latest_business_date": coverage.get("latest_as_of_date"),
        "min_business_date": coverage.get("start_date"),
        "max_business_date": coverage.get("latest_as_of_date"),
        "latest_ingested_at": coverage.get("latest_built_at"),
        "coverage_pct": round(covered_count / expected_count * 100, 4) if expected_count else None,
        "expected_date_count": expected_count or None,
        "covered_date_count": covered_count,
        "missing_date_count": missing_count,
        "missing_items": [str(item) for item in (coverage.get("missing_dates") or [])[:20]],
    }


def _normalize_quality_table(table_key: str, payload: dict[str, Any] | None) -> dict[str, Any]:
    result = dict(payload or {})
    dimension, entity_field, min_field, max_field = _QUALITY_DIMENSIONS.get(
        table_key, ("unknown", None, None, None)
    )
    result["table_key"] = table_key
    result["coverage_dimension"] = dimension
    result["entity_count"] = result.get(entity_field) if entity_field else None
    result["covered_date_count"] = result.get("date_count")
    result["latest_business_date"] = result.get(max_field) if max_field else None
    result["min_business_date"] = result.get(min_field) if min_field else None
    result["max_business_date"] = result.get(max_field) if max_field else None
    result["latest_ingested_at"] = result.get("latest_fetched_at")
    result["latest_update_at"] = (
        result.get("latest_updated_at")
        or result.get("latest_created_at")
        or result.get("latest_fetched_at")
    )
    result["expected_date_count"] = None
    result["missing_date_count"] = None
    result["missing_dates"] = []
    result["coverage_pct"] = None
    if dimension in {"trade_date", "snapshot_date"}:
        result["coverage_status"] = "pending_calendar"
    elif dimension in {"report_period", "event_date"}:
        result["coverage_status"] = "pending_rule"
    else:
        result["coverage_status"] = "entity_only"
    return result



@router.get("/trade-calendar", response_model=HistoryResponse)
def trade_calendar_history(
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
    source_id: str | None = None,
    open_only: bool = True,
    limit: int = Query(default=5000, ge=1, le=10000),
) -> HistoryResponse:
    try:
        records = list_trade_calendar_records(
            start_date=start_date,
            end_date=end_date,
            market=market,
            source_id=source_id,
            open_only=open_only,
            limit=limit,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data={"records": records, "count": len(records)}, error=None)


@router.post("/trade-calendar", response_model=HistoryResponse)
def write_trade_calendar(request: TradeCalendarWriteRequest) -> HistoryResponse:
    try:
        result = upsert_trade_calendar_records(
            request.records,
            source_id=request.source_id,
            market=request.market,
            fetched_at=request.fetched_at,
            data_version=request.data_version,
            quality_status=request.quality_status,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=result, error=None)


@router.post("/trade-calendar/refresh", response_model=HistoryResponse)
def refresh_trade_calendar_history(request: TradeCalendarRefreshRequest) -> HistoryResponse:
    result = refresh_trade_calendar(
        start_date=request.start_date,
        end_date=request.end_date,
        market=request.market,
    )
    return HistoryResponse(
        ok=bool(result.get("ok")),
        data=result,
        error=None if result.get("ok") else result.get("error"),
    )


@router.get("/quality/trade-calendar", response_model=HistoryResponse)
def trade_calendar_quality(market: str = "CN_A_SHARE") -> HistoryResponse:
    return HistoryResponse(ok=True, data=get_trade_calendar_quality(market=market), error=None)


@router.get("/quality/coverage", response_model=HistoryResponse)
def history_quality_coverage(
    table_key: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
    source_id: str | None = None,
    stock_code: str | None = None,
    sector_code: str | None = None,
    domain_id: str | None = None,
    theme_id: str | None = None,
    node_id: str | None = None,
    snapshot_type: str | None = None,
    score_version: str | None = None,
) -> HistoryResponse:
    try:
        data = (
            get_table_coverage(
                table_key,
                start_date=start_date,
                end_date=end_date,
                market=market,
                source_id=source_id,
                stock_code=stock_code,
                sector_code=sector_code,
                domain_id=domain_id,
                theme_id=theme_id,
                node_id=node_id,
                snapshot_type=snapshot_type,
                score_version=score_version,
            )
            if table_key
            else get_coverage_matrix(
                start_date=start_date,
                end_date=end_date,
                market=market,
            )
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)


@router.get("/quality/gaps", response_model=HistoryResponse)
def history_quality_gaps(
    table_key: str,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
    source_id: str | None = None,
    stock_code: str | None = None,
    sector_code: str | None = None,
    domain_id: str | None = None,
    theme_id: str | None = None,
    node_id: str | None = None,
    snapshot_type: str | None = None,
    score_version: str | None = None,
) -> HistoryResponse:
    try:
        data = get_table_coverage(
            table_key,
            start_date=start_date,
            end_date=end_date,
            market=market,
            source_id=source_id,
            stock_code=stock_code,
            sector_code=sector_code,
            domain_id=domain_id,
            theme_id=theme_id,
            node_id=node_id,
            snapshot_type=snapshot_type,
            score_version=score_version,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)


@router.get("/quality/gap-jobs", response_model=HistoryResponse)
def list_history_quality_gap_jobs(
    limit: int = Query(default=20, ge=1, le=100),
) -> HistoryResponse:
    return HistoryResponse(ok=True, data={"jobs": list_coverage_gap_jobs(limit=limit)}, error=None)


@router.post("/quality/gap-jobs", response_model=HistoryResponse)
def create_history_quality_gap_job(request: CoverageGapJobRequest) -> HistoryResponse:
    try:
        job = create_coverage_gap_job(**request.model_dump())
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=job, error=None)


@router.post("/quality/financial-gap-jobs", response_model=HistoryResponse)
def create_financial_history_quality_gap_job(
    request: FinancialCoverageGapJobRequest,
) -> HistoryResponse:
    try:
        job = create_financial_coverage_gap_job(**request.model_dump())
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/quality/gap-jobs/{job_id}", response_model=HistoryResponse)
def get_history_quality_gap_job(job_id: str) -> HistoryResponse:
    job = get_coverage_gap_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Coverage gap job not found")
    return HistoryResponse(ok=True, data=job, error=None)


@router.post("/quality/gap-jobs/{job_id}/run", response_model=HistoryResponse)
def run_history_quality_gap_job(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    job = get_coverage_gap_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Coverage gap job not found")
    if job["status"] not in {"queued", "failed", "partial"}:
        return HistoryResponse(ok=False, data=job, error=f"Job cannot run from status: {job['status']}")
    background_tasks.add_task(execute_coverage_gap_job, job_id)
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/stock-daily", response_model=HistoryResponse)
def stock_daily_history(
    symbol: str,
    start_date: str | None = None,
    end_date: str | None = None,
    source_id: str | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
) -> HistoryResponse:
    try:
        records = list_stock_daily_records(
            symbol,
            start_date=start_date,
            end_date=end_date,
            source_id=source_id,
            limit=limit,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data={"records": records, "count": len(records)}, error=None)


@router.post("/stock-daily", response_model=HistoryResponse)
def write_stock_daily(request: StockDailyWriteRequest) -> HistoryResponse:
    try:
        governance = require_approved_baseline("watch_quotes", request.source_id) if request.enforce_baseline else None
        result = upsert_stock_daily_records(
            request.records,
            source_id=request.source_id,
            fetched_at=request.fetched_at,
            data_version=request.data_version,
            quality_status=request.quality_status,
            baseline_id=governance.get("baseline_id") if governance else None,
            source_probe_job_id=governance.get("source_probe_job_id") if governance else None,
        )
    except ValueError as exc:
        return HistoryResponse(
            ok=False,
            data={"code": getattr(exc, "code", "write_rejected"), "message": str(exc)},
            error=str(exc),
        )
    return HistoryResponse(ok=True, data=result, error=None)


@router.get("/quality/stock-daily", response_model=HistoryResponse)
def stock_daily_quality(symbol: str | None = None) -> HistoryResponse:
    return HistoryResponse(ok=True, data=get_stock_daily_quality(stock_code=symbol), error=None)


@router.get("/stock-basic", response_model=HistoryResponse)
def stock_basic_history(limit: int = Query(default=5000, ge=1, le=10000)) -> HistoryResponse:
    records = list_stock_basic_records(limit=limit)
    return HistoryResponse(ok=True, data={"records": records, "count": len(records)}, error=None)


@router.get("/quality/stock-basic", response_model=HistoryResponse)
def stock_basic_quality() -> HistoryResponse:
    return HistoryResponse(ok=True, data=get_stock_basic_quality(), error=None)


@router.get("/stock-financial", response_model=HistoryResponse)
def stock_financial_history(
    symbol: str,
    start_date: str | None = None,
    end_date: str | None = None,
    source_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=5000),
) -> HistoryResponse:
    try:
        records = list_stock_financial_records(
            symbol,
            start_date=start_date,
            end_date=end_date,
            source_id=source_id,
            limit=limit,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data={"records": records, "count": len(records)}, error=None)


@router.post("/stock-financial", response_model=HistoryResponse)
def write_stock_financial(request: StockFinancialWriteRequest) -> HistoryResponse:
    try:
        result = upsert_stock_financial_records(
            request.records,
            source_id=request.source_id,
            fetched_at=request.fetched_at,
            data_version=request.data_version,
            quality_status=request.quality_status,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=result, error=None)


@router.get("/quality/stock-financial", response_model=HistoryResponse)
def stock_financial_quality(symbol: str | None = None) -> HistoryResponse:
    return HistoryResponse(ok=True, data=get_stock_financial_quality(stock_code=symbol), error=None)


@router.get("/sector-daily", response_model=HistoryResponse)
def sector_daily_history(
    trade_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    source_id: str | None = None,
    limit: int = Query(default=200, ge=1, le=5000),
) -> HistoryResponse:
    try:
        records = list_sector_daily_records(
            trade_date=trade_date,
            start_date=start_date,
            end_date=end_date,
            source_id=source_id,
            limit=limit,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data={"records": records, "count": len(records)}, error=None)


@router.get("/sector-daily/system", response_model=HistoryResponse)
def system_sector_daily_history(
    trade_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    sector_code: str | None = None,
    sector_source_id: str = Query(default=DEFAULT_SECTOR_SOURCE_ID, pattern="^choice/sector$"),
    limit: int = Query(default=500, ge=1, le=5000),
) -> HistoryResponse:
    try:
        records = list_system_sector_daily_records(
            trade_date=trade_date,
            start_date=start_date,
            end_date=end_date,
            sector_code=sector_code,
            limit=limit,
            sector_source_id=sector_source_id,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data={"records": records, "count": len(records)}, error=None)


@router.get("/quality/sector-daily/system", response_model=HistoryResponse)
def system_sector_daily_quality(
    trade_date: str | None = None,
    sector_source_id: str = Query(default=DEFAULT_SECTOR_SOURCE_ID, pattern="^choice/sector$"),
) -> HistoryResponse:
    try:
        data = get_system_sector_daily_quality(
            trade_date=trade_date,
            sector_source_id=sector_source_id,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)


@router.post("/sector-daily/system/audit", response_model=HistoryResponse)
def audit_system_sector_daily(request: CanonicalSectorDailyMaterializeRequest) -> HistoryResponse:
    try:
        data = audit_sector_daily_recovery(
            start_date=request.start_date,
            end_date=request.end_date,
            sector_codes=request.sector_codes,
            sector_source_id=request.sector_source_id,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)


@router.post("/sector-daily/system/materialize", response_model=HistoryResponse)
def materialize_system_sector_daily(request: CanonicalSectorDailyMaterializeRequest) -> HistoryResponse:
    try:
        data = materialize_sector_daily_canonical(
            start_date=request.start_date,
            end_date=request.end_date,
            sector_codes=request.sector_codes,
            only_missing_raw=request.only_missing_raw,
            sector_source_id=request.sector_source_id,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)


@router.post("/sector-daily", response_model=HistoryResponse)
def write_sector_daily(request: SectorDailyWriteRequest) -> HistoryResponse:
    try:
        governance = require_approved_baseline("sector_daily", request.source_id) if request.enforce_baseline else None
        result = upsert_sector_daily_records(
            request.records,
            source_id=request.source_id,
            fetched_at=request.fetched_at,
            data_version=request.data_version,
            quality_status=request.quality_status,
            baseline_id=governance.get("baseline_id") if governance else None,
            source_probe_job_id=governance.get("source_probe_job_id") if governance else None,
        )
    except ValueError as exc:
        return HistoryResponse(
            ok=False,
            data={"code": getattr(exc, "code", "write_rejected"), "message": str(exc)},
            error=str(exc),
        )
    return HistoryResponse(ok=True, data=result, error=None)


@router.get("/quality/financial-coverage", response_model=HistoryResponse)
def financial_coverage_quality(
    as_of: str | None = None,
    start_period: str | None = None,
    end_period: str | None = None,
    symbol: str | None = None,
    detail_limit: int = Query(default=100, ge=1, le=500),
) -> HistoryResponse:
    try:
        data = get_financial_coverage(
            as_of=as_of,
            start_period=start_period,
            end_period=end_period,
            stock_code=symbol,
            detail_limit=detail_limit,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)


@router.get("/financial-period-calendar", response_model=HistoryResponse)
def financial_period_calendar(
    as_of: str | None = None,
    start_period: str | None = None,
    end_period: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
) -> HistoryResponse:
    try:
        rows = list_financial_period_calendar(
            as_of=as_of,
            start_period=start_period,
            end_period=end_period,
            limit=limit,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data={"records": rows, "count": len(rows)}, error=None)


@router.get("/quality/sector-daily", response_model=HistoryResponse)
def sector_daily_quality(trade_date: str | None = None) -> HistoryResponse:
    return HistoryResponse(ok=True, data=get_choice_sector_daily_quality(trade_date=trade_date), error=None)


@router.get("/market-breadth", response_model=HistoryResponse)
def market_breadth_history(
    trade_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    source_id: str | None = None,
    limit: int = Query(default=200, ge=1, le=5000),
) -> HistoryResponse:
    try:
        records = list_market_breadth_records(
            trade_date=trade_date,
            start_date=start_date,
            end_date=end_date,
            source_id=source_id,
            limit=limit,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data={"records": records, "count": len(records)}, error=None)


@router.post("/market-breadth", response_model=HistoryResponse)
def write_market_breadth(request: MarketBreadthWriteRequest) -> HistoryResponse:
    try:
        governance = require_approved_baseline("broken_board", request.source_id) if request.enforce_baseline else None
        result = upsert_market_breadth_records(
            request.records,
            source_id=request.source_id,
            fetched_at=request.fetched_at,
            data_version=request.data_version,
            quality_status=request.quality_status,
            baseline_id=governance.get("baseline_id") if governance else None,
            source_probe_job_id=governance.get("source_probe_job_id") if governance else None,
        )
    except ValueError as exc:
        return HistoryResponse(
            ok=False,
            data={"code": getattr(exc, "code", "write_rejected"), "message": str(exc)},
            error=str(exc),
        )
    return HistoryResponse(ok=True, data=result, error=None)


@router.get("/quality/market-breadth", response_model=HistoryResponse)
def market_breadth_quality(trade_date: str | None = None) -> HistoryResponse:
    return HistoryResponse(ok=True, data=get_market_breadth_quality(trade_date=trade_date), error=None)


@router.get("/quality/market-context", response_model=HistoryResponse)
def market_context_quality(
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
) -> HistoryResponse:
    try:
        data = get_market_context_quality(
            start_date=start_date,
            end_date=end_date,
            market=market,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)


@router.get("/quality/market-context/jobs", response_model=HistoryResponse)
def list_market_context_quality_jobs(
    limit: int = Query(default=20, ge=1, le=100),
) -> HistoryResponse:
    jobs = list_market_context_audit_jobs(limit=limit)
    return HistoryResponse(
        ok=True,
        data={"jobs": jobs, "count": len(jobs)},
        error=None,
    )


@router.post("/quality/market-context/jobs", response_model=HistoryResponse)
def create_market_context_quality_job(
    request: MarketContextAuditJobRequest,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    try:
        job = create_market_context_audit_job(**request.model_dump())
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_market_context_audit_job, job["job_id"])
    return HistoryResponse(ok=True, data=job, error=None)


def _official_quality_date_range() -> tuple[str, str]:
    scope = get_official_history_scope(market="CN_A_SHARE")
    start_date = str(scope.get("start_date") or "").strip()
    end_date = str(scope.get("end_date") or "").strip()
    if not start_date or not end_date:
        raise ValueError("官方历史时间线没有可用的起止日期，暂不能创建一键修复任务")
    return start_date, end_date


def _active_coverage_job(table_key: str) -> dict[str, Any] | None:
    return next(
        (
            job
            for job in list_coverage_gap_jobs(limit=100)
            if job.get("table_key") == table_key
            and job.get("status") in {"queued", "running"}
        ),
        None,
    )


@router.post("/quality/repair", response_model=HistoryResponse)
def repair_history_quality_gap(
    request: QualityGapRepairRequest,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    """Start the single repair path used by the quality-gap ledger.

    The ledger only sends a logical object key.  This endpoint resolves the
    authoritative date scope, chooses the corresponding executor, starts it
    in the background, and returns the same job envelope used by the existing
    progress panels.  No user-selected dates or hidden frontend parameters
    are required.
    """

    table_key = str(request.table_key or "").strip()
    resolved_table_key = "sector_daily_v2" if table_key == "daily" else table_key
    if table_key == "trade_calendar_v2":
        try:
            start_date, end_date = _official_quality_date_range()
            result = refresh_trade_calendar(
                start_date=start_date,
                end_date=end_date,
                market="CN_A_SHARE",
            )
        except Exception as exc:
            return HistoryResponse(
                ok=False,
                data=None,
                error=f"{exc.__class__.__name__}: {exc}",
            )
        if not result.get("ok"):
            return HistoryResponse(ok=False, data=result, error=result.get("error"))
        job_id = f"calendar-{uuid.uuid4().hex[:12]}"
        return HistoryResponse(
            ok=True,
            data={
                "job_type": "immediate",
                "job_id": job_id,
                "message": f"交易日历已刷新：{start_date} → {end_date}。请重新读取质量台账。",
                "result": result,
            },
            error=None,
        )
    coverage_tables = {
        "stock_daily_v2",
        "sector_daily_v2",
        "market_moneyflow_daily_v2",
    }
    if resolved_table_key in coverage_tables:
        active = _active_coverage_job(resolved_table_key)
        if active:
            return HistoryResponse(
                ok=True,
                data={
                    "job_type": "coverage",
                    "job_id": active["job_id"],
                    "job": active,
                    "message": f"已有 {resolved_table_key} 修复任务 {str(active['job_id'])[:8]} 正在执行，无需重复创建。",
                },
                error=None,
            )
        try:
            start_date, end_date = _official_quality_date_range()
            job = create_coverage_gap_job(
                table_key=resolved_table_key,
                start_date=start_date,
                end_date=end_date,
                market="CN_A_SHARE",
                max_symbols=5000,
                max_retries=1,
            )
        except ValueError as exc:
            return HistoryResponse(ok=False, data=None, error=str(exc))
        background_tasks.add_task(execute_coverage_gap_job, job["job_id"])
        return HistoryResponse(
            ok=True,
            data={
                "job_type": "coverage",
                "job_id": job["job_id"],
                "job": job,
                "message": f"已启动 {resolved_table_key} 缺口修复，范围 {start_date} → {end_date}。",
            },
            error=None,
        )

    if table_key == "stock_financial_v2":
        active = _active_coverage_job(table_key)
        if active:
            return HistoryResponse(
                ok=True,
                data={
                    "job_type": "coverage",
                    "job_id": active["job_id"],
                    "job": active,
                    "message": f"已有财务数据修复任务 {str(active['job_id'])[:8]} 正在执行，无需重复创建。",
                },
                error=None,
            )
        try:
            _, end_date = _official_quality_date_range()
            financial = get_financial_coverage(as_of=end_date, detail_limit=20)
            periods = sorted(
                {
                    str(row.get("report_period") or "").strip()
                    for row in (financial.get("report_periods") or [])
                    if str(row.get("report_period") or "").strip()
                }
            )
            if not financial.get("universe_ready"):
                raise ValueError("股票基础信息为空，暂不能创建财务数据修复任务")
            if not periods or not financial.get("detail_count"):
                raise ValueError("当前没有可执行的财务报告期缺口")
            if not financial.get("missing_overdue_stock_codes"):
                raise ValueError(
                    "当前没有可自动修复的逾期财务源记录；已有报告期字段不完整项请人工复核"
                )
            job = create_financial_coverage_gap_job(
                as_of=end_date,
                start_period=periods[0],
                end_period=periods[-1],
                max_symbols=5000,
                max_retries=1,
            )
        except ValueError as exc:
            return HistoryResponse(ok=False, data=None, error=str(exc))
        background_tasks.add_task(execute_coverage_gap_job, job["job_id"])
        return HistoryResponse(
            ok=True,
            data={
                "job_type": "coverage",
                "job_id": job["job_id"],
                "job": job,
                "message": f"已启动财务数据缺口修复，报告期 {periods[0]} → {periods[-1]}。",
            },
            error=None,
        )

    if table_key in {"full_market_sector", "current_membership"}:
        from app.market_universe.sectors import get_choice_full_market_sector_coverage
        from app.scheduler.runs import create_daily_run, execute_daily_run, list_pipeline_runs

        try:
            coverage = get_choice_full_market_sector_coverage()
            as_of_date = coverage.get("as_of_date") or coverage.get("daily_trade_date")
            if not as_of_date:
                raise ValueError("板块质量概览没有可用的最新交易日")
            active = next(
                (
                    run
                    for run in list_pipeline_runs(limit=50)
                    if run.get("status") in {"pending", "running"}
                    and (
                        "choice_sector_membership_update" in (run.get("task_names") or [])
                        or "choice_sector_canonical_update" in (run.get("task_names") or [])
                    )
                ),
                None,
            )
            if active:
                return HistoryResponse(
                    ok=True,
                    data={
                        "job_type": "scheduler",
                        "job_id": active["run_id"],
                        "pipeline_run": active,
                        "message": f"已有 Choice 板块更新任务 {str(active['run_id'])[:8]} 正在执行，无需重复创建。",
                    },
                    error=None,
                )
            job = create_daily_run(
                symbols=[],
                full_market=False,
                task_names=["choice_sector_membership_update", "choice_sector_canonical_update"],
                profile="legacy",
                choice_sector_as_of_date=str(as_of_date),
                choice_sector_dry_run=False,
                choice_sector_max_retries=2,
            )
        except ValueError as exc:
            return HistoryResponse(ok=False, data=None, error=str(exc))
        background_tasks.add_task(execute_daily_run, job["run_id"])
        return HistoryResponse(
            ok=True,
            data={
                "job_type": "scheduler",
                "job_id": job["run_id"],
                "pipeline_run": job,
                "message": f"已启动 Choice 板块成员和 canonical 修复，基准日 {as_of_date}。",
            },
            error=None,
        )

    scheduler_tasks = {
        "market_universe_daily": [
            "market_universe_daily_update",
            "market_universe_quality_scan",
            "quality_summary",
        ],
        "stock_basic_v2": ["stock_basic_update", "quality_summary"],
        "market_breadth_daily_v2": ["market_breadth_update", "quality_summary"],
        "market_snapshot_daily_v2": ["market_snapshot_update", "quality_summary"],
        "market_environment_snapshot_v2": [
            "market_snapshot_update",
            "market_environment_update",
            "quality_summary",
        ],
        "news_policy_raw_v2": ["news_policy_update", "quality_summary"],
        "theme_score_snapshot_v2": ["theme_score_snapshot_update", "quality_summary"],
        "theme_stage_snapshot_v2": ["theme_stage_snapshot_update", "quality_summary"],
        "chain_opportunity_snapshot_v2": [
            "chain_opportunity_snapshot_update",
            "quality_summary",
        ],
        "catalyst_event_v2": ["catalyst_event_update", "quality_summary"],
    }
    tasks = scheduler_tasks.get(table_key)
    if not tasks:
        return HistoryResponse(
            ok=False,
            data=None,
            error=f"{table_key} 当前没有可验证的一键修复执行器，请保留为待办。",
        )

    from app.scheduler.runs import create_daily_run, execute_daily_run, list_pipeline_runs

    # Core-universe repair must use the same official end date as the ledger.
    # Otherwise a historical quality review can silently start a current-day run.
    core_target_date = None
    if table_key == "market_universe_daily":
        try:
            _, core_target_date = _official_quality_date_range()
        except ValueError as exc:
            return HistoryResponse(ok=False, data=None, error=str(exc))

    active_run = next(
        (
            run
            for run in list_pipeline_runs(limit=100)
            if run.get("status") in {"queued", "running"}
        ),
        None,
    )
    if active_run:
        return HistoryResponse(
            ok=True,
            data={
                "job_type": "scheduler",
                "job_id": active_run["run_id"],
                "pipeline_run": active_run,
                "message": f"已有调度任务 {str(active_run['run_id'])[:8]} 正在执行，无需重复创建。",
            },
            error=None,
        )
    try:
        run = create_daily_run(
            symbols=[],
            full_market=True,
            start_date=core_target_date,
            end_date=core_target_date,
            task_names=tasks,
            profile="legacy",
            theme_limit=100,
            theme_workers=2,
            chain_node_limit=200,
            universe_as_of_date=core_target_date,
            universe_daily_dry_run=False if core_target_date else True,
            universe_scan_start_date=core_target_date,
            universe_scan_end_date=core_target_date,
            universe_scan_scope="target_day" if core_target_date else None,
            analysis_stock_limit=20,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_daily_run, run["run_id"])
    return HistoryResponse(
        ok=True,
        data={
            "job_type": "scheduler",
            "job_id": run["run_id"],
            "pipeline_run": run,
            "message": f"已启动 {table_key} 修复调度，任务 {str(run['run_id'])[:8]}。",
        },
        error=None,
    )


@router.get("/quality/market-context/jobs/{job_id}", response_model=HistoryResponse)
def get_market_context_quality_job(job_id: str) -> HistoryResponse:
    job = get_market_context_audit_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Market context audit job not found")
    return HistoryResponse(ok=True, data=job, error=None)


@router.post("/quality/market-context/jobs/{job_id}/run", response_model=HistoryResponse)
def rerun_market_context_quality_job(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    job = get_market_context_audit_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Market context audit job not found")
    if job.get("status") in {"queued", "running"}:
        return HistoryResponse(ok=False, data=job, error="Market context audit is already active")
    if job.get("status") not in {"failed", "partial"}:
        return HistoryResponse(ok=False, data=job, error="Only failed or partial audit jobs can be rerun")
    background_tasks.add_task(execute_market_context_audit_job, job_id)
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/quality/market-context/repairs", response_model=HistoryResponse)
def list_market_context_repairs(
    limit: int = Query(default=20, ge=1, le=100),
) -> HistoryResponse:
    jobs = list_market_context_repair_jobs(limit=limit)
    return HistoryResponse(ok=True, data={"jobs": jobs, "count": len(jobs)}, error=None)


@router.post("/quality/market-context/repairs", response_model=HistoryResponse)
def create_market_context_repair(
    request: MarketContextRepairJobRequest,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    try:
        job = create_market_context_repair_job(**request.model_dump())
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_market_context_repair_job, job["job_id"])
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/quality/market-context/repairs/{job_id}", response_model=HistoryResponse)
def get_market_context_repair(job_id: str) -> HistoryResponse:
    job = get_market_context_repair_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Market context repair job not found")
    return HistoryResponse(ok=True, data=job, error=None)


@router.post("/quality/market-context/repairs/{job_id}/run", response_model=HistoryResponse)
def rerun_market_context_repair(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    job = get_market_context_repair_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Market context repair job not found")
    if job.get("status") in {"queued", "running"}:
        return HistoryResponse(ok=False, data=job, error="Market context repair is already active")
    try:
        queued = rerun_market_context_repair_job(job_id)
    except ValueError as exc:
        return HistoryResponse(ok=False, data=job, error=str(exc))
    background_tasks.add_task(execute_market_context_repair_job, job_id)
    return HistoryResponse(ok=True, data=queued, error=None)


@router.get("/quality/market-context/source-probes/candidates", response_model=HistoryResponse)
def list_market_context_source_probe_candidates() -> HistoryResponse:
    return HistoryResponse(
        ok=True,
        data={"candidates": available_probe_candidates()},
        error=None,
    )


@router.get("/quality/market-context/source-probes", response_model=HistoryResponse)
def list_market_context_source_probes(
    limit: int = Query(default=20, ge=1, le=100),
) -> HistoryResponse:
    return HistoryResponse(
        ok=True,
        data={"jobs": list_market_context_source_probe_jobs(limit=limit)},
        error=None,
    )


@router.post("/quality/market-context/source-probes", response_model=HistoryResponse)
def create_market_context_source_probe(
    request: MarketContextSourceProbeJobRequest,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    try:
        job = create_market_context_source_probe_job(**request.model_dump())
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_market_context_source_probe_job, job["job_id"])
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/quality/market-context/source-probes/{job_id}", response_model=HistoryResponse)
def get_market_context_source_probe(job_id: str) -> HistoryResponse:
    job = get_market_context_source_probe_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Historical source probe job not found")
    return HistoryResponse(ok=True, data=job, error=None)


@router.post("/quality/market-context/source-probes/{job_id}/run", response_model=HistoryResponse)
def rerun_market_context_source_probe(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    job = get_market_context_source_probe_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Historical source probe job not found")
    if job.get("status") in {"queued", "running"}:
        return HistoryResponse(ok=False, data=job, error="Historical source probe is already active")
    try:
        queued = rerun_market_context_source_probe_job(job_id)
    except ValueError as exc:
        return HistoryResponse(ok=False, data=job, error=str(exc))
    background_tasks.add_task(execute_market_context_source_probe_job, job_id)
    return HistoryResponse(ok=True, data=queued, error=None)


@router.get("/quality/market-context/source-baselines", response_model=HistoryResponse)
def list_market_context_source_baselines(
    limit: int = Query(default=20, ge=1, le=100),
) -> HistoryResponse:
    return HistoryResponse(
        ok=True,
        data={"baselines": list_source_baselines(limit=limit)},
        error=None,
    )


@router.post("/quality/market-context/source-baselines", response_model=HistoryResponse)
def approve_market_context_source_baselines(
    request: MarketContextSourceBaselineRequest,
) -> HistoryResponse:
    try:
        result = approve_source_baselines(
            job_id=request.job_id,
            selections=[item.model_dump() for item in request.selections],
            approved_by=request.approved_by,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=result, error=None)


@router.post("/sector-daily/fetch-write", response_model=HistoryResponse)
def fetch_write_sector_daily(request: SectorDailyFetchWriteRequest) -> HistoryResponse:
    return HistoryResponse(
        ok=False,
        data={"code": "legacy_sector_daily_writer_disabled", "replacement": "choice_sector_canonical_update"},
        error="旧 THS/SW 板块日行情写入入口已停用。请使用 Choice 成员更新和 canonical 物化任务。",
    )


@router.post("/market-breadth/fetch-write", response_model=HistoryResponse)
def fetch_write_market_breadth(request: MarketBreadthFetchWriteRequest) -> HistoryResponse:
    if not request.confirm_write:
        return HistoryResponse(
            ok=False,
            data={"code": "write_confirmation_required"},
            error="Formal market breadth write requires explicit confirm_write=true",
        )
    try:
        result = fetch_and_write_market_breadth(
            request.trade_date,
            source_id=request.source_id,
            enforce_baseline=request.enforce_baseline,
        )
    except ValueError as exc:
        return HistoryResponse(
            ok=False,
            data={"code": getattr(exc, "code", "write_rejected"), "message": str(exc)},
            error=str(exc),
        )
    return HistoryResponse(ok=True, data=result, error=None)


@router.get("/news-policy", response_model=HistoryResponse)
def news_history(
    symbol: str | None = None,
    event_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    source_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=5000),
) -> HistoryResponse:
    try:
        records = list_news_records(
            stock_code=symbol,
            event_date=event_date,
            start_date=start_date,
            end_date=end_date,
            source_id=source_id,
            limit=limit,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data={"records": records, "count": len(records)}, error=None)


@router.post("/news-policy", response_model=HistoryResponse)
def write_news(request: NewsWriteRequest) -> HistoryResponse:
    try:
        result = upsert_news_records(
            request.records,
            source_id=request.source_id,
            fetched_at=request.fetched_at,
            data_version=request.data_version,
            quality_status=request.quality_status,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=result, error=None)


@router.get("/quality/news-policy", response_model=HistoryResponse)
def news_quality(symbol: str | None = None) -> HistoryResponse:
    return HistoryResponse(ok=True, data=get_news_quality(stock_code=symbol), error=None)


@router.get("/market-snapshots", response_model=HistoryResponse)
def market_snapshot_history(
    start_date: str | None = None,
    end_date: str | None = None,
    snapshot_type: str | None = None,
    limit: int = Query(default=90, ge=1, le=3650),
) -> HistoryResponse:
    return HistoryResponse(
        ok=True,
        data={"snapshots": list_market_snapshots(start_date=start_date, end_date=end_date, snapshot_type=snapshot_type, limit=limit)},
        error=None,
    )


@router.post("/market-snapshots", response_model=HistoryResponse)
def write_market_snapshot(
    snapshot: dict[str, Any],
    snapshot_type: str = "close",
) -> HistoryResponse:
    try:
        result = upsert_market_snapshot(snapshot, snapshot_type=snapshot_type)
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=result, error=None)


@router.get("/quality/market-snapshot", response_model=HistoryResponse)
def market_snapshot_quality() -> HistoryResponse:
    return HistoryResponse(ok=True, data=get_market_snapshot_quality(), error=None)


def _latest_audit_summary() -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT run_id, started_at, finished_at, overall_status, summary_json
            FROM data_source_audit_run ORDER BY started_at DESC LIMIT 1
            """
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    try:
        summary = json.loads(row["summary_json"] or "{}")
    except json.JSONDecodeError:
        summary = {}
    return {
        "run_id": row["run_id"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "status": row["overall_status"],
        "summary": summary,
    }


def _compact_job(job: dict[str, Any]) -> dict[str, Any]:
    compact = dict(job)
    symbols = compact.pop("symbols", []) or []
    summary = compact.get("summary") or {}
    compact["symbols_count"] = len(symbols)
    compact["failed_symbols_count"] = len(summary.get("failed_symbols") or [])
    compact["failed_periods_count"] = len(summary.get("failed_periods") or [])
    return compact


@router.get("/quality/overview", response_model=HistoryResponse)
def history_quality_overview() -> HistoryResponse:
    jobs = list_stock_daily_jobs(limit=20)
    table_getters = {
        "stock_basic_v2": get_stock_basic_quality,
        "stock_daily_v2": get_stock_daily_quality,
        "stock_financial_v2": get_stock_financial_quality,
        "sector_daily_v2": get_choice_sector_daily_quality,
        "market_breadth_daily_v2": get_market_breadth_quality,
        "market_moneyflow_daily_v2": get_market_moneyflow_quality,
        "news_policy_raw_v2": get_news_quality,
        "market_snapshot_daily_v2": get_market_snapshot_quality,
        "market_environment_snapshot_v2": get_market_environment_quality,
        "catalyst_event_v2": get_catalyst_event_quality,
        "theme_score_snapshot_v2": get_theme_score_snapshot_quality,
        "theme_stage_snapshot_v2": get_theme_stage_snapshot_quality,
        "chain_opportunity_snapshot_v2": get_chain_opportunity_snapshot_quality,
    }
    tables = {
        key: _normalize_quality_table(key, getter())
        for key, getter in table_getters.items()
    }
    official_scope = get_official_history_scope()
    calendar = get_trade_calendar_quality()
    industry_mapping_quality = get_choice_industry_membership_quality()
    universe_history_quality = get_universe_coverage(rule_id="BACKTEST_A", market="A_SHARE")
    financial_as_of = str(official_scope.get("end_date") or "").strip()
    financial_coverage = get_financial_coverage(
        as_of=financial_as_of or None,
        detail_limit=50,
    )
    exception_cases = list_exception_cases(limit=200)
    exception_summary = get_exception_summary()
    try:
        coverage_matrix = get_coverage_matrix(
            start_date=official_scope.get("start_date"),
            end_date=official_scope.get("end_date"),
        ) if official_scope.get("calendar_available") else {}
        coverage_by_table = {
            str(row.get("table_key")): row
            for row in (coverage_matrix.get("tables") or [])
            if row.get("table_key")
        }
    except (KeyError, ValueError):
        coverage_matrix = {}
        coverage_by_table = {}
    try:
        core_universe_quality = get_daily_update_quality(
            as_of_date=str(official_scope.get("end_date") or "").strip() or None,
            market="A_SHARE",
        )
    except ValueError as exc:
        core_universe_quality = {
            "quality_status": "blocked",
            "strict_ready": False,
            "blocking_reasons": [str(exc)],
            "as_of_date": None,
        }
    quality_domains = [
        _trade_calendar_quality_domain(calendar),
        _core_universe_quality_domain(core_universe_quality),
        *[
        _quality_domain_status(
            table_key,
            table,
            coverage_by_table.get(table_key),
            financial_coverage,
            exception_cases,
        )
        for table_key, table in tables.items()
        ],
        _industry_mapping_quality_domain(industry_mapping_quality),
        _universe_history_quality_domain(universe_history_quality),
    ]
    for item in quality_domains:
        if "blocking_scope" not in item:
            item["blocking_scope"] = (
                "operational" if item.get("blocking_reasons") else None
            )
    domain_status_counts = {
        status: sum(1 for item in quality_domains if item["status"] == status)
        for status in ("passed", "warning", "failed", "pending", "missing", "known_exception")
    }
    action_priority_counts = {
        priority: sum(1 for item in quality_domains if item.get("action_priority") == priority)
        for priority in ("P0", "P1", "P2")
    }
    recommended_action_counts: dict[str, int] = {}
    for item in quality_domains:
        action = str(item.get("recommended_action") or "none")
        recommended_action_counts[action] = recommended_action_counts.get(action, 0) + 1
    business_dates = [
        row["latest_business_date"]
        for row in tables.values()
        if row.get("latest_business_date")
    ]
    update_times = [
        row["latest_update_at"]
        for row in tables.values()
        if row.get("latest_update_at")
    ]
    data_layer_counts = {
        layer: sum(1 for item in quality_domains if item.get("data_layer") == layer)
        for layer in _QUALITY_DATA_LAYER_META
    }
    strict_incomplete_statuses = ("warning", "failed", "pending", "missing", "known_exception")
    known_exception_count = domain_status_counts["known_exception"]
    blocking_domain_count = sum(
        1 for item in quality_domains if item.get("blocking_reasons")
    )
    operational_blocking_domain_count = sum(
        1
        for item in quality_domains
        if item.get("blocking_reasons")
        and item.get("blocking_scope") != "historical_replay"
    )
    historical_blocking_domain_count = sum(
        1
        for item in quality_domains
        if item.get("blocking_reasons")
        and item.get("blocking_scope") == "historical_replay"
    )
    attention_domain_count = sum(
        domain_status_counts.get(status, 0) for status in ("warning", "pending")
    )
    strict_complete = all(
        domain_status_counts.get(status, 0) == 0
        for status in strict_incomplete_statuses
    )
    system_health_status = (
        "blocked"
        if operational_blocking_domain_count
        else "attention"
        if historical_blocking_domain_count or attention_domain_count
        else "passed_with_exceptions"
        if known_exception_count
        else "passed"
    )
    summary = {
        "table_count": len(tables),
        "tables_with_data": sum(1 for row in tables.values() if (row.get("row_count") or 0) > 0),
        "latest_business_date": max(business_dates) if business_dates else None,
        "latest_update_at": max(update_times) if update_times else None,
        "calendar_status": calendar.get("calendar_status") or "pending",
        "coverage_ready": bool(calendar.get("open_date_count")),
        "missing_date_count": None,
        "calendar_latest_date": official_scope.get("end_date") or calendar.get("max_trade_date"),
        "calendar_observed_latest_date": calendar.get("max_trade_date"),
        "calendar_source_count": calendar.get("source_count") or 0,
        "official_history_scope": official_scope,
        "quality_domain_count": len(quality_domains),
        "quality_domain_passed_count": domain_status_counts["passed"],
        "quality_domain_attention_count": attention_domain_count,
        "quality_domain_blocked_count": sum(domain_status_counts.get(status, 0) for status in ("failed", "missing")),
        "quality_domain_known_exception_count": known_exception_count,
        "quality_domain_status_counts": domain_status_counts,
        "quality_domain_action_priority_counts": action_priority_counts,
        "quality_domain_data_layer_counts": data_layer_counts,
        "quality_domain_recommended_action_counts": recommended_action_counts,
        "quality_domain_repairable_count": sum(1 for item in quality_domains if item.get("repairable")),
        "quality_domain_manual_review_count": sum(
            1 for item in quality_domains
            if item.get("status") != "passed" and not item.get("repairable")
        ),
        "core_universe_status": "passed" if core_universe_quality.get("strict_ready") else "blocked",
        "core_universe_strict_ready": bool(core_universe_quality.get("strict_ready")),
        "all_quality_domains_complete": strict_complete,
        "all_quality_domains_status": (
            "passed"
            if strict_complete
            else "passed_with_exceptions"
            if known_exception_count and not any(domain_status_counts.get(status, 0) for status in ("warning", "failed", "pending", "missing"))
            else "attention"
        ),
        "system_health_status": system_health_status,
        "system_blocking_domain_count": blocking_domain_count,
        "operational_blocking_domain_count": operational_blocking_domain_count,
        "historical_blocking_domain_count": historical_blocking_domain_count,
        "known_exception_count": int(exception_summary.get("active_count") or 0),
        "exception_case_total_count": int(exception_summary.get("total_count") or 0),
        "pending_exception_count": int(exception_summary.get("pending_count") or 0),
    }
    return HistoryResponse(
        ok=True,
        data={
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary": summary,
            "tables": tables,
            "quality_domains": quality_domains,
            "coverage_matrix": coverage_matrix or None,
            "financial_coverage": financial_coverage,
            "exceptions": {
                "summary": exception_summary,
                "cases": exception_cases,
            },
            "jobs": {
                "stock_daily_update": {
                    "latest": _compact_job(jobs[0]) if jobs else None,
                    "recent": [_compact_job(job) for job in jobs],
                }
            },
            "data_source_audit": _latest_audit_summary(),
            "official_history_scope": official_scope,
        },
        error=None,
    )


@router.get("/quality/exceptions", response_model=HistoryResponse)
def list_data_exception_cases(
    status: str | None = None,
    object_type: str | None = None,
    object_key: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> HistoryResponse:
    return HistoryResponse(
        ok=True,
        data={
            "summary": get_exception_summary(),
            "cases": list_exception_cases(
                status=status,
                object_type=object_type,
                object_key=object_key,
                limit=limit,
            ),
        },
        error=None,
    )


@router.post("/quality/exceptions/reconcile", response_model=HistoryResponse)
def reconcile_data_exception_cases(
    as_of: str | None = None,
    symbol: str | None = None,
    detail_limit: int = Query(default=500, ge=1, le=500),
) -> HistoryResponse:
    """Refresh the object-scoped ledger from the current financial coverage view."""

    effective_as_of = as_of or get_official_history_scope().get("end_date")
    try:
        coverage = get_financial_coverage(
            as_of=effective_as_of or None,
            stock_code=symbol,
            detail_limit=detail_limit,
        )
        result = sync_financial_exception_cases(coverage)
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=result, error=None)


@router.post("/quality/exceptions/{case_id}/investigate", response_model=HistoryResponse)
def investigate_data_exception_case(case_id: str) -> HistoryResponse:
    """Run one bounded public-evidence investigation for an isolated case."""

    try:
        result = investigate_exception_case(case_id)
    except ValueError as exc:
        if "case not found" in str(exc):
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=result, error=None)


@router.get("/quality/exceptions/{case_id}", response_model=HistoryResponse)
def get_data_exception_case(case_id: str) -> HistoryResponse:
    case = get_exception_case(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Data exception case not found")
    return HistoryResponse(ok=True, data=case, error=None)


@router.post("/quality/exceptions/{case_id}", response_model=HistoryResponse)
def update_data_exception_case(
    case_id: str,
    request: DataExceptionUpdateRequest,
) -> HistoryResponse:
    try:
        case = update_exception_case(case_id, **request.model_dump())
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=case, error=None)


@router.get("/jobs/stock-daily", response_model=HistoryResponse)
def list_stock_daily_update_jobs(limit: int = Query(default=20, ge=1, le=100)) -> HistoryResponse:
    jobs = list_stock_daily_jobs(limit=limit)
    return HistoryResponse(ok=True, data={"jobs": jobs, "count": len(jobs)}, error=None)


@router.post("/jobs/stock-daily", response_model=HistoryResponse)
def create_stock_daily_update_job(
    request: StockDailyJobRequest,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    if not request.symbols and not request.full_market:
        return HistoryResponse(
            ok=False,
            data=None,
            error="symbols is required unless full_market=true is explicitly set",
        )
    job = create_stock_daily_job(
        symbols=request.symbols,
        start_date=request.start_date,
        end_date=request.end_date,
        per_stock_limit=request.per_stock_limit,
        batch_size=request.batch_size,
        max_retries=request.max_retries,
    )
    background_tasks.add_task(execute_stock_daily_job, job["job_id"])
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/jobs/stock-daily/{job_id}", response_model=HistoryResponse)
def get_stock_daily_update_job(job_id: str) -> HistoryResponse:
    job = get_stock_daily_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Historical data job not found")
    return HistoryResponse(ok=True, data=job, error=None)



@router.post("/jobs/stock-daily/{job_id}/retry", response_model=HistoryResponse)
def retry_stock_daily_update_job(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    try:
        retry_job = retry_failed_stock_daily_job(job_id)
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_stock_daily_job, retry_job["job_id"])
    return HistoryResponse(ok=True, data=retry_job, error=None)


@router.post("/jobs/stock-daily/{job_id}/run", response_model=HistoryResponse)
def run_stock_daily_update_job(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    job = get_stock_daily_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Historical data job not found")
    if job["status"] not in {"queued", "failed", "partial"}:
        return HistoryResponse(ok=False, data=job, error=f"Job cannot run from status: {job['status']}")
    background_tasks.add_task(execute_stock_daily_job, job_id)
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/qdc-watermarks", response_model=HistoryResponse)
def history_qdc_watermarks() -> HistoryResponse:
    """Read-only QDC 9-domain watermark overview (zero DB writes, zero full-table scans)."""
    from app.platform_data.query_facade import get_qdc_watermarks_overview

    try:
        data = get_qdc_watermarks_overview()
    except (OSError, ValueError) as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)
