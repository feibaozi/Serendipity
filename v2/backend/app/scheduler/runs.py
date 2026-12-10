"""Scheduler pipeline orchestration and compatibility facade.

Lean QDC run lifecycle lives in ``app.scheduler.qdc_runs``; legacy multi-source
stage handlers live in ``app.scheduler.legacy_tasks``. All symbols remain
re-exported here for 100% caller and test compatibility.
"""
from __future__ import annotations
import json
import os
import time
import uuid
import psutil
import math
from app.scheduler.reading import read_rows
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any
from app.data_history.jobs import create_stock_daily_job, execute_stock_daily_job, get_stock_daily_job
from app.platform_data.eod_update import run_qdc_eod_update
from app.platform_data.sync_engine import run_qdc_platform_sync
from app.data_history.stock_basic import get_stock_basic_quality, upsert_stock_basic_records
from app.data_history.stock_daily import get_stock_daily_quality
from app.data_history.financial_coverage import get_financial_coverage
from app.data_history.exceptions import sync_financial_exception_cases
from app.data_history.market_breadth import get_market_breadth_quality, upsert_market_breadth_records
from app.data_history.market_breadth_adapter import fetch_and_write_market_breadth
from app.data_history.source_governance import require_approved_baseline
from app.data_history.news import get_news_quality, upsert_news_records
from app.data_history.datahubco_news_import import (
    DATAHUBCO_NEWS_SOURCE_ID,
    import_datahubco_news,
    _within_cutoff,
)
from app.data_history.news_incremental import collect_news_incremental
from app.data_history.sector_daily_canonical import get_system_sector_daily_quality
from app.data_history.capital_flow import get_market_moneyflow_quality
from app.data_history.stock_fact_refresh import refresh_stock_facts
from app.data_history.market_snapshot import get_market_snapshot_quality, upsert_market_snapshot
from app.data_history.overseas_facts import fetch_overseas_facts, persist_overseas_facts
from app.data_history.overseas_fact_metrics import materialize_overseas_fact_metrics
from app.data_history.overseas_fact_linkage import materialize_overseas_fact_context_links
from app.data_history.market_environment import (
    get_latest_market_environment_snapshot,
    get_market_environment_quality,
    persist_market_environment_score,
)
from app.data_history.market_environment_backfill import (
    DERIVED_SOURCE_ID as MARKET_ENVIRONMENT_BACKFILL_SOURCE_ID,
    _benchmark_context,
    backfill_market_environment_from_stock_daily,
)
from app.data_history.trade_calendar import get_open_trade_dates
from app.catalysts.repository import get_catalyst_event_quality
from app.news_policy.executors import run_configured_daily_news
from app.data_sources.router import get_market_breadth, get_news_policy, get_stock_basic
from app.data_sources.news_window import read_news_window
from app.data_history.gap_jobs import create_financial_coverage_gap_job, execute_coverage_gap_job, get_coverage_gap_job
from app.market_data.snapshot import build_market_snapshot
from app.data_history.market_breadth import list_market_breadth_records
from app.scoring.market_environment import compute_market_environment_score
from app.scoring.snapshots import get_stock_score_snapshot_quality
from app.themes.batch_snapshots import run_theme_score_snapshot_batch, run_trade_signal_snapshot_batch
from app.themes.historical_theme_v2_batch import run_historical_theme_v2_batch
from app.themes.stage_batch import run_theme_stage_snapshot_batch
from app.themes.snapshots import get_theme_score_snapshot_quality
from app.themes.stages import get_theme_stage_snapshot_quality
from app.themes.opportunities import (
    get_chain_opportunity_snapshot_quality,
    run_chain_opportunity_snapshot_batch,
)
from app.data_sources.audit import persist_audit_run, run_audit, write_audit_artifacts
from app.db.connection import get_conn, get_project_root, init_db
from app.market_universe.daily_update import (
    create_daily_update_job,
    execute_daily_update_job,
    get_daily_update_job,
    get_daily_update_quality,
)
from app.market_universe.choice_sector_daily_update import run_choice_sector_daily_update
from app.market_universe.choice_sector_canonical_daily_update import run_choice_sector_canonical_daily_update
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID
from app.market_universe.sectors import get_choice_full_market_sector_coverage
from app.market_universe.service import get_universe_coverage
from app.market_universe.daily_quality_scan import (
    classify_daily_quality_report,
    create_daily_quality_scan_job,
    create_retry_jobs_from_daily_quality_scan,
    execute_daily_quality_scan_job,
    execute_retry_jobs_and_refresh_scan,
    get_daily_quality_scan_job,
)
from app.market_universe.scope import resolve_universe_scope, resolve_universe_scope_for_trade_date
from app.market_discovery.snapshots import run_sector_anomaly_snapshot_batch
from app.domains.catalog import list_domains
from app.signals.historical_replay import run_historical_signal_replay
from app.signals.historical_analysis_batch import run_historical_analysis_batch
from app.research.daily_brief import build_daily_research_brief
from app.scheduler.quality_contract import (
    attach_root_cause,
    classify_source_attempts,
    collect_repair_actions,
    collect_root_causes,
    make_root_cause,
)

from app.scheduler.qdc_runs import (
    QDC_EOD_UPDATE_TASK,
    QDC_PLATFORM_SYNC_TASK,
    run_qdc_eod_update_stage,
    run_qdc_sync_stage,
    _utc_now,
    STALE_RUN_ERROR,
    _process_owner,
    _process_owner_status,
    _json_load,
    _row_to_run,
    _load_run,
    _observed_run,
    recover_stale_pipeline_runs,
    get_pipeline_run,
    list_pipeline_runs,
    _update_run,
    _pipeline_progress,
    _persist_pipeline_progress,
)

from app.scheduler.legacy_tasks import (
    _run_audit,
    _run_stock_basic_update,
    _run_market_breadth_update,
    _news_source_cutoff,
    _run_news_policy_update,
    _run_datahubco_news_daily_update,
    _run_market_snapshot_update,
    _resolve_overseas_fact_window,
    _run_overseas_fact_update,
    _run_overseas_fact_metrics_update,
    _run_overseas_fact_context_linkage_update,
    _run_theme_score_snapshot_update,
    _run_trade_signal_snapshot_update,
    _run_theme_stage_snapshot_update,
    _run_chain_opportunity_snapshot_update,
    _run_market_discovery_anomaly_snapshot,
    _run_financial_update,
    _run_historical_theme_v2_score_batch,
    _run_historical_analysis_materialization_batch,
    _run_theme_score_history_warmup,
    MARKET_ENVIRONMENT_LOOKBACK_SESSIONS,
    _market_breadth_completeness,
    _run_market_environment_inputs_backfill,
    _run_market_environment_update,
    _bind_analysis_scope,
    _run_standard_news_daily_update,
    _run_formal_market_breadth_update,
    _run_stock_daily_update,
    _run_stock_fact_update,
    _run_quality_summary,
    _status_values,
    _classify_target_quality,
    _run_domain_object_identity_initialize,
    _run_domain_object_profile_build,
    _run_domain_object_graph_complete,
    _run_quality_gap_review,
    _run_daily_brief_update,
    _daily_closeout_input_gate,
    _closeout_stage_status,
    _build_daily_closeout_gate,
    _run_historical_signal_replay,
    _run_market_universe_daily_update,
    _run_choice_sector_membership_update,
    _run_choice_sector_canonical_update,
    _run_market_universe_quality_scan,
)



DEFAULT_TASKS = ["source_audit_fast", "stock_basic_update", "market_breadth_update", "news_policy_update", "stock_daily_update", "stock_fact_update", "financial_update", "market_snapshot_update", "theme_score_snapshot_update", "quality_summary"]



OPTIONAL_MARKET_UNIVERSE_TASKS = ["market_universe_daily_update", "market_universe_quality_scan"]



CHOICE_SECTOR_TASK = "choice_sector_membership_update"



CHOICE_SECTOR_CANONICAL_TASK = "choice_sector_canonical_update"



DATAHUBCO_NEWS_IMPORT_TASK = "datahubco_news_import"



DATAHUBCO_NEWS_DAILY_TASK = "datahubco_news_daily_update"



STANDARD_NEWS_TASK = "standard_news_daily_update"



STANDARD_NEWS_REMATCH_TASK = "standard_news_graph_rematch"



OBJECT_IDENTITY_TASK = "domain_object_identity_initialize"



OBJECT_PROFILE_TASK = "domain_object_profile_build"



OBJECT_GRAPH_TASK = "domain_object_graph_complete"



DOMAIN_CREATION_TASKS = [OBJECT_IDENTITY_TASK, OBJECT_PROFILE_TASK, OBJECT_GRAPH_TASK]



OVERSEAS_DAILY_CONTEXT_TASKS = [
    "overseas_fact_update",
    "overseas_fact_metrics_update",
    "overseas_fact_context_linkage_update",
]



NON_BLOCKING_DAILY_CLOSEOUT_STAGES = {
    *OVERSEAS_DAILY_CONTEXT_TASKS,
}



OPTIONAL_FORMAL_TASKS = ["market_breadth_formal_update"]



ANALYSIS_SNAPSHOT_TASKS = ["market_snapshot_update", "market_environment_update", "theme_score_snapshot_update", "theme_stage_snapshot_update", "chain_opportunity_snapshot_update", "trade_signal_snapshot_update", "quality_summary"]



DAILY_CLOSEOUT_TASKS = [
    "source_audit_fast",
    "market_universe_daily_update",
    "market_breadth_formal_update",
    "market_universe_quality_scan",
    CHOICE_SECTOR_TASK,
    CHOICE_SECTOR_CANONICAL_TASK,
    *OVERSEAS_DAILY_CONTEXT_TASKS,
    DATAHUBCO_NEWS_DAILY_TASK,
    STANDARD_NEWS_TASK,
    "stock_fact_update",
    "financial_update",
    "market_snapshot_update",
    "quality_gap_review",
    "market_environment_update",
    "theme_score_snapshot_update",
    "theme_stage_snapshot_update",
    "chain_opportunity_snapshot_update",
    "trade_signal_snapshot_update",
    "quality_summary",
    "daily_brief_update",
]



ANALYSIS_SCOPE_REQUIRED_TASKS = {
    "theme_score_snapshot_update",
    "theme_stage_snapshot_update",
    "chain_opportunity_snapshot_update",
    "trade_signal_snapshot_update",
}



HISTORICAL_SIGNAL_REPLAY_TASKS = ["historical_signal_replay"]



HISTORICAL_THEME_V2_BATCH_TASKS = ["historical_theme_v2_score_batch"]



HISTORICAL_ANALYSIS_BATCH_TASKS = ["historical_analysis_materialization_batch"]



MARKET_DISCOVERY_TASKS = ["market_discovery_anomaly_snapshot"]



ALLOWED_TASKS = set(DEFAULT_TASKS) | set(OPTIONAL_MARKET_UNIVERSE_TASKS) | set(OPTIONAL_FORMAL_TASKS) | {CHOICE_SECTOR_TASK, CHOICE_SECTOR_CANONICAL_TASK, DATAHUBCO_NEWS_IMPORT_TASK, DATAHUBCO_NEWS_DAILY_TASK, STANDARD_NEWS_TASK, "market_environment_inputs_backfill", "market_environment_update", "theme_stage_snapshot_update", "chain_opportunity_snapshot_update", "trade_signal_snapshot_update", "quality_gap_review", "daily_brief_update", "materialize_theme_score_history", "historical_signal_replay", "overseas_fact_update", "overseas_fact_metrics_update", "overseas_fact_context_linkage_update", *HISTORICAL_THEME_V2_BATCH_TASKS, *HISTORICAL_ANALYSIS_BATCH_TASKS, *MARKET_DISCOVERY_TASKS}
ALLOWED_TASKS.add(STANDARD_NEWS_REMATCH_TASK)
ALLOWED_TASKS.add('qdc_platform_sync')
ALLOWED_TASKS.add('qdc_eod_update')
ALLOWED_TASKS.update(DOMAIN_CREATION_TASKS)


PIPELINE_PROFILES = {"legacy", "core_daily", "analysis_snapshot", "daily_closeout", "historical_replay", "historical_theme_v2_batch", "historical_analysis_materialization_batch", "market_discovery", "qdc_platform_sync", "qdc_eod_update", "domain_creation"}


AUTOMATIC_SOURCE_RETRY_PROFILES = {"core_daily", "daily_closeout"}



AUTOMATIC_SOURCE_RETRY_ROUNDS = 1



def _resolve_pipeline_tasks(
    task_names: list[str] | None,
    *,
    profile: str,
) -> list[str]:
    """Resolve a named daily profile without changing legacy callers.

    ``legacy`` keeps the historical task list exactly as before.  The
    ``core_daily`` profile replaces the duplicate stock-basic and stock-daily
    stages with the audited market-universe update, then adds its quality
    scan and the fixed Choice sector-membership update.  The Choice stage is
    added only when the named profile is using the default task list; an
    explicit task list remains authoritative.  The formal market-breadth
    stage is inserted later, after its write gate has been resolved, so the
    legacy profile remains untouched.
    """

    normalized_profile = str(profile or "legacy").strip().lower() or "legacy"
    if normalized_profile not in PIPELINE_PROFILES:
        raise ValueError(f"Unsupported pipeline profile: {normalized_profile}")

    if normalized_profile == "domain_creation":
        return list(DOMAIN_CREATION_TASKS)

    if normalized_profile == "historical_replay":
        return list(HISTORICAL_SIGNAL_REPLAY_TASKS)
    if normalized_profile == "historical_theme_v2_batch":
        return list(HISTORICAL_THEME_V2_BATCH_TASKS)
    if normalized_profile == "historical_analysis_materialization_batch":
        return list(HISTORICAL_ANALYSIS_BATCH_TASKS)
    if normalized_profile == "market_discovery":
        return list(MARKET_DISCOVERY_TASKS)
    if normalized_profile == "qdc_platform_sync":
        return ["qdc_platform_sync"]
    if normalized_profile == "qdc_eod_update":
        return ["qdc_eod_update"]
    if normalized_profile == "daily_closeout":
        return list(DAILY_CLOSEOUT_TASKS)

    uses_default_tasks = task_names is None or not task_names or list(task_names) == DEFAULT_TASKS
    tasks = list(dict.fromkeys(task_names or DEFAULT_TASKS))
    if normalized_profile == "analysis_snapshot":
        if not uses_default_tasks:
            return tasks
        return list(ANALYSIS_SNAPSHOT_TASKS)
    if normalized_profile != "core_daily":
        return tasks

    tasks = [
        task
        for task in tasks
        if task not in {"stock_basic_update", "stock_daily_update", "source_audit_fast"}
    ]
    tasks = ["source_audit_fast", *OPTIONAL_MARKET_UNIVERSE_TASKS, *tasks]
    if uses_default_tasks:
        insert_at = tasks.index("market_universe_quality_scan") + 1
        tasks.insert(insert_at, CHOICE_SECTOR_TASK)
        tasks.insert(insert_at + 1, CHOICE_SECTOR_CANONICAL_TASK)
    if "quality_summary" not in tasks:
        tasks.append("quality_summary")
    return list(dict.fromkeys(tasks))



SCHEDULE_RULES = [
    {
        "rule_id": "daily-data-refresh-after-close",
        "label": "Daily data refresh after close",
        "timezone": "Asia/Shanghai",
        "recommended_time": "17:30",
        "tasks": DEFAULT_TASKS,
        "enabled": False,
        "mode": "manual_until_validated",
    }
]



def create_daily_run(
    *,
    symbols: list[str],
    qdc_daily: dict[str, Any] | None = None,
    qdc_market: dict[str, Any] | None = None,
    qdc_eod: dict[str, Any] | None = None,
    full_market: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
    batch_size: int = 20,
    max_retries: int = 1,
    task_names: list[str] | None = None,
    profile: str = "legacy",
    theme_domain_ids: list[str] | None = None,
    object_identity_config_hash: str | None = None,
    analysis_cutoff: str | None = None,
    text_observation_mode: str | None = None,
    text_observation_cutoff: str | None = None,
    news_source_cutoff_at: str | None = None,
    collected_news_ids: list[str] | None = None,
    theme_limit: int = 100,
    theme_workers: int = 2,
    chain_node_limit: int = 200,
    financial_as_of: str | None = None,
    financial_start_period: str | None = None,
    financial_end_period: str | None = None,
    financial_max_symbols: int = 5000,
    financial_mode: str | None = None,
    universe_market: str = "A_SHARE",
    universe_as_of_date: str | None = None,
    universe_daily_dry_run: bool = True,
    choice_sector_as_of_date: str | None = None,
    choice_sector_dry_run: bool | None = None,
    choice_sector_max_retries: int = 2,
    universe_scan_start_date: str | None = None,
    universe_scan_end_date: str | None = None,
    universe_scan_max_dates: int = 31,
    universe_scan_scope: str | None = None,
    universe_auto_retry: bool = False,
    universe_retry_dry_run: bool = True,
    enforce_source_baseline: bool = False,
    formal_market_breadth_write: bool | None = None,
    analysis_stock_limit: int = 20,
    analysis_universe_snapshot_id: str | None = None,
    replay_mode: str = "strict",
    replay_horizons: list[int] | None = None,
    historical_theme_v2_domain_id: str | None = None,
    historical_theme_v2_universe_snapshot_id: str | None = None,
    historical_theme_v2_lookback_sessions: int = 20,
    historical_theme_v2_resume: bool = True,
    historical_analysis_domain_id: str | None = None,
    historical_analysis_universe_snapshot_id: str | None = None,
    historical_analysis_lookback_sessions: int = 20,
    historical_analysis_resume: bool = True,
    market_discovery_sector_type: str = "all",
    market_discovery_profile_id: str = "market_confirmation",
    market_discovery_sector_limit: int = 5000,
    market_discovery_sector_source_id: str | None = None,
    repair_of_run_id: str | None = None,
    repair_action_id: str | None = None,
    repair_attempt: int | None = None,
) -> dict[str, Any]:
    normalized_profile = str(profile or "legacy").strip().lower() or "legacy"
    if normalized_profile == "historical_replay" and (not start_date or not end_date):
        raise ValueError("historical_replay requires start_date and end_date")
    if normalized_profile == "historical_theme_v2_batch":
        if not start_date or not end_date:
            raise ValueError("historical_theme_v2_batch requires start_date and end_date")
        if not str(historical_theme_v2_domain_id or "").strip():
            raise ValueError("historical_theme_v2_batch requires domain")
        if historical_theme_v2_lookback_sessions < 1 or historical_theme_v2_lookback_sessions > 120:
            raise ValueError("historical_theme_v2_lookback_sessions must be between 1 and 120")
    if normalized_profile == "historical_analysis_materialization_batch":
        if not start_date or not end_date:
            raise ValueError("historical_analysis_materialization_batch requires start_date and end_date")
        if not str(historical_analysis_domain_id or "").strip():
            raise ValueError("historical_analysis_materialization_batch requires domain")
        if historical_analysis_lookback_sessions < 1 or historical_analysis_lookback_sessions > 120:
            raise ValueError("historical_analysis_lookback_sessions must be between 1 and 120")
    if normalized_profile == "market_discovery":
        if not str(start_date or "").strip():
            raise ValueError("market_discovery requires start_date as trade_date")
        if str(market_discovery_sector_type or "all").strip().lower() not in {"all", "industry", "concept"}:
            raise ValueError("market_discovery_sector_type must be all, industry, or concept")
        if market_discovery_sector_source_id not in {None, CHOICE_SECTOR_SOURCE_ID}:
            raise ValueError(f"Unsupported market_discovery_sector_source_id: {market_discovery_sector_source_id}")
    if normalized_profile == "daily_closeout" and not full_market:
        raise ValueError("daily_closeout requires full_market=true")
    # A full-market run explicitly using the new profile is the controlled
    # default path.  It enables the governed market-breadth writer while
    # preserving an explicit ``False`` escape hatch for compatibility tests
    # and operators who need to run only the universe stages.
    auto_formal_market_breadth = (
        normalized_profile in {"core_daily", "daily_closeout"}
        and bool(full_market)
        and formal_market_breadth_write is None
    )
    effective_formal_market_breadth = bool(
        formal_market_breadth_write is True or auto_formal_market_breadth
    )
    tasks = _resolve_pipeline_tasks(task_names, profile=normalized_profile)
    if DATAHUBCO_NEWS_IMPORT_TASK in tasks and (not str(start_date or "").strip() or not str(end_date or start_date or "").strip()):
        raise ValueError("datahubco_news_import requires start_date and end_date")
    if effective_formal_market_breadth:
        if normalized_profile not in {"core_daily", "daily_closeout"}:
            raise ValueError("formal_market_breadth_write requires the core_daily or daily_closeout profile")
        # Do not let the old routed writer and the governed writer both become
        # the apparent source of truth in one core run.
        tasks = [task for task in tasks if task != "market_breadth_update"]
        insert_at = tasks.index("market_universe_daily_update") + 1 if "market_universe_daily_update" in tasks else len(tasks)
        tasks.insert(insert_at, "market_breadth_formal_update")
        tasks = list(dict.fromkeys(tasks))
    invalid = [task for task in tasks if task not in ALLOWED_TASKS]
    if invalid:
        raise ValueError(f"Unsupported pipeline tasks: {invalid}")
    if 'qdc_platform_sync' in tasks:
        from app.platform_data.sync_engine import QdcMarketSyncSettings
        qdc_market = QdcMarketSyncSettings.model_validate(qdc_market or {}).model_dump(mode='json')
    if 'qdc_eod_update' in tasks:
        from app.platform_data.eod_update import QdcEodUpdateSettings
        qdc_eod = QdcEodUpdateSettings.model_validate(qdc_eod or {}).model_dump(mode='json')
    if normalized_profile != "domain_creation" and any(task in DOMAIN_CREATION_TASKS for task in tasks):
        raise ValueError("domain_creation_tasks_require_domain_creation_profile")
    if "stock_daily_update" in tasks and not symbols and not full_market:
        raise ValueError("symbols is required unless full_market=true is explicitly set")
    normalized_domain_ids = list(dict.fromkeys(
        str(domain_id).strip() for domain_id in (theme_domain_ids or []) if str(domain_id).strip()
    ))
    if normalized_profile == "domain_creation" and (
        len(normalized_domain_ids) != 1
        or not str(object_identity_config_hash or "").strip()
        or full_market
    ):
        raise ValueError("domain_creation_requires_one_domain_and_pinned_config")
    normalized_theme_limit = max(1, min(int(theme_limit), 100))
    normalized_theme_workers = max(1, min(int(theme_workers), 5))
    normalized_chain_node_limit = max(1, min(int(chain_node_limit), 500))
    normalized_analysis_stock_limit = max(1, min(int(analysis_stock_limit), 100))
    normalized_market_discovery_sector_type = str(market_discovery_sector_type or "all").strip().lower()
    normalized_market_discovery_profile_id = str(market_discovery_profile_id or "market_confirmation").strip()
    normalized_market_discovery_sector_limit = max(1, min(int(market_discovery_sector_limit or 5000), 5000))
    effective_choice_sector_dry_run = (
        bool(choice_sector_dry_run)
        if choice_sector_dry_run is not None
        else bool(universe_daily_dry_run)
    )

    init_db()
    run_id = str(uuid.uuid4())
    normalized_financial_mode = (
        str(financial_mode).strip().lower()
        if financial_mode is not None
        else (
            "daily_incremental"
            if normalized_profile in {"core_daily", "daily_closeout"} and full_market
            else "full_gap_refill"
        )
    )
    if normalized_financial_mode not in {"daily_incremental", "full_gap_refill"}:
        raise ValueError(f"Unsupported financial_mode: {normalized_financial_mode}")
    normalized_scan_scope = (
        str(universe_scan_scope).strip().lower()
        if universe_scan_scope is not None
        else ("target_day" if normalized_profile == "core_daily" else "rolling_window")
    )
    if normalized_scan_scope not in {"target_day", "rolling_window"}:
        raise ValueError(f"Unsupported universe_scan_scope: {normalized_scan_scope}")
    from app.scoring.context import analysis_cutoff_for_date, text_observation_for_date
    historical_profile = normalized_profile.startswith("historical_")
    observation_mode = text_observation_mode or ("historical" if analysis_cutoff or historical_profile else "daily")
    if observation_mode not in {"daily", "historical"} or (historical_profile and observation_mode != "historical"):
        raise ValueError("invalid text_observation_mode for this profile")
    observation_day = str(universe_as_of_date or end_date or start_date or "")[:10]
    if text_observation_cutoff:
        if not observation_day:
            raise ValueError("text observation requires a target date")
        text_observation_cutoff = text_observation_for_date(observation_day, text_observation_cutoff)
    if observation_mode == "historical" and observation_day:
        historical_cutoff = analysis_cutoff_for_date(observation_day, analysis_cutoff)
        if text_observation_cutoff and text_observation_cutoff != historical_cutoff:
            raise ValueError("historical text observation must equal the analysis cutoff")
        text_observation_cutoff = historical_cutoff
    recover_stale_pipeline_runs()
    config = {
        'process_owner': _process_owner(),
        "symbols": symbols,
        "qdc_daily": qdc_daily,
        "qdc_market": qdc_market,
        "qdc_eod": qdc_eod,
        "full_market": full_market,
        "start_date": start_date,
        "end_date": end_date,
        "batch_size": batch_size,
        "max_retries": max_retries,
        "profile": normalized_profile,
        "theme_domain_ids": normalized_domain_ids,
        "object_identity_config_hash": object_identity_config_hash,
        "analysis_cutoff": analysis_cutoff,
        "text_observation_mode": observation_mode,
        "text_observation_cutoff": text_observation_cutoff,
        "news_source_cutoff_at": news_source_cutoff_at,
        "collected_news_ids": collected_news_ids,
        "theme_limit": normalized_theme_limit,
        "theme_workers": normalized_theme_workers,
        "chain_node_limit": normalized_chain_node_limit,
        "analysis_stock_limit": normalized_analysis_stock_limit,
        "analysis_universe_snapshot_id": (
            str(analysis_universe_snapshot_id).strip()
            if analysis_universe_snapshot_id else None
        ),
        "replay_mode": str(replay_mode or "strict").strip().lower(),
        "replay_horizons": sorted({int(item) for item in (replay_horizons or [5, 10, 20]) if int(item) > 0}),
        "historical_theme_v2_domain_id": str(historical_theme_v2_domain_id or "").strip() or None,
        "historical_theme_v2_universe_snapshot_id": str(historical_theme_v2_universe_snapshot_id or "").strip() or None,
        "historical_theme_v2_lookback_sessions": int(historical_theme_v2_lookback_sessions),
        "historical_theme_v2_resume": bool(historical_theme_v2_resume),
        "historical_analysis_domain_id": str(historical_analysis_domain_id or "").strip() or None,
        "historical_analysis_universe_snapshot_id": str(historical_analysis_universe_snapshot_id or "").strip() or None,
        "historical_analysis_lookback_sessions": int(historical_analysis_lookback_sessions),
        "historical_analysis_resume": bool(historical_analysis_resume),
        "market_discovery_trade_date": start_date if normalized_profile == "market_discovery" else None,
        "market_discovery_sector_type": normalized_market_discovery_sector_type,
        "market_discovery_profile_id": normalized_market_discovery_profile_id,
        "market_discovery_sector_limit": normalized_market_discovery_sector_limit,
        "market_discovery_sector_source_id": (
            market_discovery_sector_source_id
            or (CHOICE_SECTOR_SOURCE_ID if normalized_profile == "market_discovery" else None)
        ),
        "persist_stock_scores": normalized_profile in {"analysis_snapshot", "daily_closeout"},
        "persist_trade_signals": False if normalized_profile in {"analysis_snapshot", "daily_closeout"} else None,
        "financial_as_of": financial_as_of,
        "financial_start_period": financial_start_period,
        "financial_end_period": financial_end_period,
        "financial_max_symbols": max(1, min(int(financial_max_symbols), 5000)),
        "financial_mode": normalized_financial_mode,
        "universe_market": str(universe_market or "A_SHARE").strip() or "A_SHARE",
        "universe_as_of_date": universe_as_of_date,
        "universe_daily_dry_run": bool(
            False if auto_formal_market_breadth else universe_daily_dry_run
        ),
        "choice_sector_as_of_date": choice_sector_as_of_date,
        "choice_sector_dry_run": effective_choice_sector_dry_run,
        "choice_sector_max_retries": max(0, min(int(choice_sector_max_retries), 3)),
        "universe_scan_start_date": universe_scan_start_date,
        "universe_scan_end_date": universe_scan_end_date,
        "universe_scan_max_dates": max(1, min(int(universe_scan_max_dates or 31), 500)),
        "universe_scan_scope": normalized_scan_scope,
        "universe_auto_retry": bool(universe_auto_retry),
        "universe_retry_dry_run": bool(universe_retry_dry_run),
        # A formal market-breadth write is never valid without the approved
        # source baseline. Make the invariant explicit at run creation so a
        # caller cannot enqueue a task that will block itself later.
        "enforce_source_baseline": bool(
            effective_formal_market_breadth or enforce_source_baseline
        ),
        "formal_market_breadth_write": effective_formal_market_breadth,
        "formal_market_breadth_mode": (
            "core_daily_default" if auto_formal_market_breadth
            else "explicit" if effective_formal_market_breadth
            else "disabled"
        ),
        "repair_of_run_id": str(repair_of_run_id or "").strip() or None,
        "repair_action_id": str(repair_action_id or "").strip() or None,
        "repair_attempt": max(1, int(repair_attempt)) if repair_attempt is not None else None,
    }
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            "SELECT run_id FROM pipeline_run_v2 WHERE status IN ('queued', 'running') LIMIT 1"
        ).fetchone()
        if active is not None:
            raise ValueError(f"Another pipeline run is active: {active[0]}")
        conn.execute(
            """
            INSERT INTO pipeline_run_v2
                (run_id, run_type, status, requested_at, task_names_json, config_json)
            VALUES (?, ?, 'queued', ?, ?, ?)
            """,
            (
                run_id,
                "domain_creation" if normalized_profile == "domain_creation"
                else "daily_analysis_closeout" if normalized_profile == "daily_closeout"
                else "daily_analysis_snapshot" if normalized_profile == "analysis_snapshot"
                else "historical_signal_replay" if normalized_profile == "historical_replay"
                else "historical_theme_v2_score_batch" if normalized_profile == "historical_theme_v2_batch"
                else "historical_analysis_materialization_batch" if normalized_profile == "historical_analysis_materialization_batch"
                else "market_discovery_anomaly_snapshot" if normalized_profile == "market_discovery"
                else "qdc_platform_sync" if normalized_profile == "qdc_platform_sync"
                else "qdc_eod_update" if normalized_profile == "qdc_eod_update"
                else "daily_data_refresh",
                _utc_now(),
                json.dumps(tasks),
                json.dumps(config),
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    result = _load_run(run_id)
    if result is None:
        raise RuntimeError("Created pipeline run cannot be loaded.")
    return result



def retry_daily_run(run_id: str) -> dict[str, Any]:
    recover_stale_pipeline_runs()
    previous = get_pipeline_run(run_id)
    if previous is None:
        raise ValueError(f"Pipeline run not found: {run_id}")
    if previous["status"] in {"queued", "running"}:
        raise ValueError("Cannot retry an active pipeline run")
    config = previous.get("config") or {}
    task_names = list(previous.get("task_names") or DEFAULT_TASKS)
    analysis_cutoff = config.get("analysis_cutoff")
    mode = config.get("text_observation_mode")
    if mode not in {"daily", "historical"}:
        raise ValueError("Run has no text observation mode; create a new run")
    return create_daily_run(
        symbols=list(config.get("symbols") or []),
        qdc_daily=config.get('qdc_daily'),
        qdc_market=config.get('qdc_market'),
        full_market=bool(config.get("full_market")),
        start_date=config.get("start_date"),
        end_date=config.get("end_date"),
        batch_size=int(config.get("batch_size") or 20),
        max_retries=int(config.get("max_retries", 1)),
        task_names=task_names,
        profile=str(config.get("profile") or "legacy"),
        theme_domain_ids=list(config.get("theme_domain_ids") or []),
        object_identity_config_hash=config.get("object_identity_config_hash"),
        analysis_cutoff=analysis_cutoff,
        text_observation_mode=mode,
        text_observation_cutoff=config.get("text_observation_cutoff") if mode == "historical" else None,
        news_source_cutoff_at=config.get("news_source_cutoff_at"),
        collected_news_ids=config.get("collected_news_ids"),
        theme_limit=int(config.get("theme_limit") or 20),
        theme_workers=int(config.get("theme_workers") or 2),
        analysis_stock_limit=int(config.get("analysis_stock_limit") or 5),
        analysis_universe_snapshot_id=config.get("analysis_universe_snapshot_id"),
        replay_mode=str(config.get("replay_mode") or "strict"),
        replay_horizons=list(config.get("replay_horizons") or [5, 10, 20]),
        historical_theme_v2_domain_id=config.get("historical_theme_v2_domain_id"),
        historical_theme_v2_universe_snapshot_id=config.get("historical_theme_v2_universe_snapshot_id"),
        historical_theme_v2_lookback_sessions=int(config.get("historical_theme_v2_lookback_sessions") or 20),
        historical_theme_v2_resume=bool(config.get("historical_theme_v2_resume", True)),
        historical_analysis_domain_id=config.get("historical_analysis_domain_id"),
        historical_analysis_universe_snapshot_id=config.get("historical_analysis_universe_snapshot_id"),
        historical_analysis_lookback_sessions=int(config.get("historical_analysis_lookback_sessions") or 20),
        historical_analysis_resume=bool(config.get("historical_analysis_resume", True)),
        market_discovery_sector_type=str(config.get("market_discovery_sector_type") or "all"),
        market_discovery_profile_id=str(config.get("market_discovery_profile_id") or "market_confirmation"),
        market_discovery_sector_limit=int(config.get("market_discovery_sector_limit") or 5000),
        market_discovery_sector_source_id=config.get("market_discovery_sector_source_id"),
        financial_as_of=config.get("financial_as_of"),
        financial_start_period=config.get("financial_start_period"),
        financial_end_period=config.get("financial_end_period"),
        financial_max_symbols=int(config.get("financial_max_symbols") or 5000),
        financial_mode=config.get("financial_mode"),
        universe_market=config.get("universe_market") or "A_SHARE",
        universe_as_of_date=config.get("universe_as_of_date"),
        universe_daily_dry_run=bool(config.get("universe_daily_dry_run", True)),
        choice_sector_as_of_date=config.get("choice_sector_as_of_date"),
        choice_sector_dry_run=config.get("choice_sector_dry_run"),
        choice_sector_max_retries=int(config.get("choice_sector_max_retries") or 2),
        universe_scan_start_date=config.get("universe_scan_start_date"),
        universe_scan_end_date=config.get("universe_scan_end_date"),
        universe_scan_max_dates=int(config.get("universe_scan_max_dates") or 31),
        universe_scan_scope=config.get("universe_scan_scope"),
        universe_auto_retry=bool(config.get("universe_auto_retry", False)),
        universe_retry_dry_run=bool(config.get("universe_retry_dry_run", True)),
        enforce_source_baseline=bool(config.get("enforce_source_baseline", False)),
        formal_market_breadth_write=bool(config.get("formal_market_breadth_write", False)),
        repair_of_run_id=config.get("repair_of_run_id"),
        repair_action_id=config.get("repair_action_id"),
        repair_attempt=(
            int(config.get("repair_attempt") or 1) + 1
            if config.get("repair_of_run_id") and config.get("repair_action_id")
            else None
        ),
    )



SUPPORTED_REPAIR_ACTIONS = {
    "retry_market_universe": {
        "profile": "legacy",
        "tasks": ["market_universe_daily_update", "quality_summary"],
    },
    "retry_choice_sector_membership": {
        "profile": "legacy",
        "tasks": [CHOICE_SECTOR_TASK, "quality_summary"],
    },
    "retry_choice_sector_canonical": {
        "profile": "legacy",
        "tasks": [CHOICE_SECTOR_CANONICAL_TASK, "quality_summary"],
    },
    "retry_news_for_target_date": {
        "profile": "legacy",
        "tasks": ["news_policy_update", "quality_summary"],
    },
    "retry_news_source": {
        "profile": "legacy",
        "tasks": ["news_policy_update", "quality_summary"],
    },
    "retry_financial_symbols": {
        "profile": "legacy",
        "tasks": ["financial_update", "quality_summary"],
    },
    "retry_stock_fact": {
        "profile": "legacy",
        "tasks": ["stock_fact_update", "quality_summary"],
    },
    "backfill_market_environment_inputs": {
        "profile": "legacy",
        "tasks": ["market_environment_inputs_backfill", "market_environment_update", "quality_summary"],
    },
    "materialize_theme_score_history": {
        "profile": "legacy",
        "tasks": [
            "stock_fact_update",
            "materialize_theme_score_history",
            "theme_stage_snapshot_update",
            "chain_opportunity_snapshot_update",
            "trade_signal_snapshot_update",
            "quality_summary",
        ],
    },
    "retry_theme_score_snapshot": {
        "profile": "analysis_snapshot",
        "tasks": ["theme_score_snapshot_update", "quality_summary"],
    },
    "retry_chain_opportunity_snapshot": {
        "profile": "analysis_snapshot",
        "tasks": ["chain_opportunity_snapshot_update", "quality_summary"],
    },
    "retry_trade_signal_snapshot": {
        "profile": "analysis_snapshot",
        "tasks": ["trade_signal_snapshot_update", "quality_summary"],
    },
    "retry_daily_brief": {
        "profile": "legacy",
        "tasks": ["daily_brief_update", "quality_summary"],
    },
}



MAX_REPAIR_ATTEMPTS = 3



THEME_SCORE_HISTORY_WARMUP_PRIOR_SESSIONS = 5



def _theme_score_history_warmup_window(target_date: str) -> tuple[str, str]:
    """Return five prior open sessions plus the target date."""

    target = date.fromisoformat(str(target_date or "")[:10])
    dates = [
        str(item)[:10]
        for item in get_open_trade_dates(
            (target - timedelta(days=60)).isoformat(),
            target.isoformat(),
            market="CN_A_SHARE",
        )
    ]
    if target.isoformat() not in dates:
        raise ValueError(f"目标日 {target.isoformat()} 不在 A 股开市日历中")
    if len(dates) < THEME_SCORE_HISTORY_WARMUP_PRIOR_SESSIONS + 1:
        raise ValueError("题材评分历史暖机至少需要目标日前 5 个开市日")
    return dates[-(THEME_SCORE_HISTORY_WARMUP_PRIOR_SESSIONS + 1)], target.isoformat()



def _list_repair_runs(source_run_id: str, action_id: str) -> list[dict[str, Any]]:
    """Read repair attempts from the existing pipeline ledger without a new table."""

    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM pipeline_run_v2 ORDER BY requested_at DESC"
        ).fetchall()
    finally:
        conn.close()
    matches: list[dict[str, Any]] = []
    for row in rows:
        run = _row_to_run(row)
        config = (run or {}).get("config") or {}
        if (
            isinstance(run, dict)
            and str(config.get("repair_of_run_id") or "") == source_run_id
            and str(config.get("repair_action_id") or "") == action_id
        ):
            matches.append(run)
    return matches



def _build_repair_outcome(
    source_run: dict[str, Any] | None,
    results: dict[str, Any],
    final_status: str,
    *,
    action_id: str | None,
    attempt: int | None,
) -> dict[str, Any]:
    """Summarize whether a repair removed the recorded root causes."""

    source_summary = (source_run or {}).get("summary") or {}
    source_gate = source_summary.get("closeout_gate") if isinstance(source_summary, dict) else None
    source_causes = (
        source_gate.get("root_causes")
        if isinstance(source_gate, dict)
        else []
    )
    source_codes = sorted({
        str(item.get("code") or "").strip()
        for item in source_causes or []
        if isinstance(item, dict) and str(item.get("code") or "").strip()
    })
    current_causes = collect_root_causes(results)
    current_codes = sorted({
        str(item.get("code") or "").strip()
        for item in current_causes
        if str(item.get("code") or "").strip()
    })
    if final_status == "succeeded" and not current_codes:
        outcome_status = "resolved"
    elif final_status in {"failed"} or any(
        isinstance(value, dict) and value.get("status") in {"failed", "blocked"}
        for value in results.values()
    ):
        outcome_status = "blocked"
    else:
        outcome_status = "partial"
    return {
        "status": outcome_status,
        "action_id": action_id,
        "attempt": attempt,
        "source_run_id": (source_run or {}).get("run_id"),
        "source_root_cause_codes": source_codes,
        "resolved_root_cause_codes": sorted(set(source_codes) - set(current_codes)),
        "remaining_root_cause_codes": current_codes,
        "updated_at": _utc_now(),
    }



def create_quality_repair_run(run_id: str, action_id: str) -> dict[str, Any]:
    """Create a guarded repair run from one recorded closeout action.

    The action must be present in the source closeout and marked retryable.
    Derived actions intentionally use the governed analysis profile so the
    same-day universe scope gate is evaluated again.
    """

    recover_stale_pipeline_runs()
    previous = get_pipeline_run(run_id)
    if previous is None:
        raise ValueError(f"Pipeline run not found: {run_id}")
    if previous.get("status") in {"queued", "running"}:
        raise ValueError("Cannot create a repair run while the source pipeline is active")
    action_key = str(action_id or "").strip()
    action = next(
        (
            item
            for item in ((previous.get("summary") or {}).get("closeout_gate") or {}).get("repair_actions") or []
            if isinstance(item, dict) and str(item.get("action_id") or "").strip() == action_key
        ),
        None,
    )
    if not isinstance(action, dict):
        raise ValueError("Repair action is not recorded in the selected closeout run")
    if not bool(action.get("retryable")):
        raise ValueError("Repair action is marked as non-retryable")
    definition = SUPPORTED_REPAIR_ACTIONS.get(action_key)
    if not definition:
        raise ValueError(f"Repair action has no safe executor yet: {action_key}")

    existing_repairs = _list_repair_runs(run_id, action_key)
    active_repair = next(
        (item for item in existing_repairs if item.get("status") in {"queued", "running"}),
        None,
    )
    if active_repair is not None:
        active_repair["repair_reused"] = True
        return active_repair
    successful_repair = next(
        (item for item in existing_repairs if item.get("status") == "succeeded"),
        None,
    )
    if successful_repair is not None:
        successful_repair["repair_reused"] = True
        return successful_repair
    if len(existing_repairs) >= MAX_REPAIR_ATTEMPTS:
        raise ValueError(
            f"Repair action reached the maximum of {MAX_REPAIR_ATTEMPTS} attempts: {action_key}"
        )

    config = previous.get("config") or {}
    if config.get("text_observation_mode") not in {"daily", "historical"}:
        raise ValueError("Run has no text observation mode; create a new run")
    target_date = str(
        config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10] or None
    profile = str(definition["profile"])
    is_closeout = profile == "daily_closeout"
    repair_start_date = target_date if is_closeout else None
    repair_end_date = target_date
    if action_key == "materialize_theme_score_history":
        if not target_date:
            raise ValueError("题材评分历史暖机需要原闭环目标日")
        repair_start_date, repair_end_date = _theme_score_history_warmup_window(target_date)
    choice_sector_dry_run = config.get("choice_sector_dry_run")
    if action_key in {"retry_choice_sector_membership", "retry_choice_sector_canonical"}:
        choice_sector_dry_run = False
    # Historical materialization is a completeness operation.  It must not
    # inherit the source run's small UI preview limit, otherwise downstream
    # stage and signal snapshots are created for only a few themes.
    effective_theme_limit = (
        100
        if action_key == "materialize_theme_score_history"
        else int(config.get("theme_limit") or 100)
    )
    repair = create_daily_run(
        symbols=[],
        full_market=is_closeout,
        start_date=repair_start_date,
        end_date=repair_end_date,
        max_retries=int(config.get("max_retries") or 1),
        task_names=definition.get("tasks"),
        profile=profile,
        theme_domain_ids=list(config.get("theme_domain_ids") or []),
        theme_limit=effective_theme_limit,
        theme_workers=int(config.get("theme_workers") or 2),
        chain_node_limit=int(config.get("chain_node_limit") or 200),
        analysis_stock_limit=int(config.get("analysis_stock_limit") or 20),
        analysis_universe_snapshot_id=config.get("analysis_universe_snapshot_id"),
        analysis_cutoff=config.get("analysis_cutoff"),
        news_source_cutoff_at=config.get("news_source_cutoff_at"),
        text_observation_mode=config.get("text_observation_mode"),
        text_observation_cutoff=(config.get("text_observation_cutoff")
                                 if config.get("text_observation_mode") == "historical" else None),
        financial_as_of=target_date,
        financial_mode="daily_incremental",
        universe_market=config.get("universe_market") or "A_SHARE",
        universe_as_of_date=(
            target_date
            if is_closeout or action_key == "retry_market_universe"
            else None
        ),
        universe_daily_dry_run=bool(config.get("universe_daily_dry_run", False)),
        choice_sector_as_of_date=(
            target_date if action_key == "retry_choice_sector_membership" else None
        ),
        choice_sector_dry_run=choice_sector_dry_run,
        choice_sector_max_retries=int(config.get("choice_sector_max_retries") or 2),
        enforce_source_baseline=bool(config.get("enforce_source_baseline", False)),
        formal_market_breadth_write=(
            bool(config.get("formal_market_breadth_write")) if is_closeout else None
        ),
        repair_of_run_id=run_id,
        repair_action_id=action_key,
        repair_attempt=len(existing_repairs) + 1,
    )
    repair["repair_reused"] = False
    return repair



def execute_daily_run(run_id: str) -> None:
    run = get_pipeline_run(run_id)
    if run is None:
        raise ValueError(f"Pipeline run not found: {run_id}")
    if run["status"] not in {"queued", "running"}:
        return
    task_names = list(run.get("task_names") or [])
    config = run.get("config") or {}
    config['process_owner'] = _process_owner()
    started_at = _utc_now()
    _update_run(
        run_id,
        status="running",
        started_at=started_at,
        error_message=None,
        config_json=config,
    )
    def remember_news_ids(news_ids):
        if not isinstance(news_ids, list) or any(
            not isinstance(news_id, str) or not news_id.strip() for news_id in news_ids
        ):
            raise ValueError("invalid_collected_news_ids")
        config["collected_news_ids"] = list(dict.fromkeys(
            [*(config.get("collected_news_ids") or []), *news_ids]
        ))
        _update_run(run_id, config_json=config)

    results: dict[str, Any] = {}
    current_task: str | None = None
    current_started_at: str | None = None
    try:
        if config.get("profile") in {"daily_closeout", "analysis_snapshot"}:
            target = str(config.get("analysis_as_of_date") or config.get("universe_as_of_date") or config.get("end_date") or "")[:10]
            if not target:
                target = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
            config["analysis_as_of_date"] = target
            _update_run(run_id, config_json=config)
        handlers = {
            'qdc_platform_sync': lambda: run_qdc_platform_sync(config),
            'qdc_eod_update': lambda: run_qdc_eod_update(config),
            OBJECT_IDENTITY_TASK: lambda: _run_domain_object_identity_initialize(config),
            OBJECT_PROFILE_TASK: lambda: _run_domain_object_profile_build(config),
            OBJECT_GRAPH_TASK: lambda: _run_domain_object_graph_complete(config),
            "source_audit_fast": _run_audit,
            "stock_basic_update": _run_stock_basic_update,
            "market_universe_daily_update": lambda: _run_market_universe_daily_update(config),
            CHOICE_SECTOR_TASK: lambda: _run_choice_sector_membership_update(config),
            CHOICE_SECTOR_CANONICAL_TASK: lambda: _run_choice_sector_canonical_update(config),
            DATAHUBCO_NEWS_IMPORT_TASK: lambda: import_datahubco_news(
                start_date=str(config.get("start_date") or "").strip(),
                end_date=str(config.get("end_date") or config.get("start_date") or "").strip(),
            ),
            DATAHUBCO_NEWS_DAILY_TASK: lambda: _run_datahubco_news_daily_update(
                config, on_news_ids=remember_news_ids, observation_batch_id=run_id),
            STANDARD_NEWS_TASK: lambda: _run_standard_news_daily_update(config, observation_batch_id=run_id),
            STANDARD_NEWS_REMATCH_TASK: lambda: _run_standard_news_daily_update(config, rematch_current_graph=True, observation_batch_id=run_id),
            "market_universe_quality_scan": lambda: _run_market_universe_quality_scan(config),
            # Keep the legacy zero-argument hook patchable. Only the explicit
            # governed path needs the run config for source validation.
            "market_breadth_update": (
                (lambda: _run_market_breadth_update(config))
                if bool(config.get("enforce_source_baseline", False))
                else _run_market_breadth_update
            ),
            "market_breadth_formal_update": lambda: _run_formal_market_breadth_update(config),
            "news_policy_update": lambda: _run_news_policy_update(config),
            "market_snapshot_update": (
                (lambda: _run_market_snapshot_update(config))
                if any(config.get(key) for key in ("analysis_as_of_date", "universe_as_of_date", "end_date"))
                else _run_market_snapshot_update
            ),
            "overseas_fact_update": lambda: _run_overseas_fact_update(config),
            "overseas_fact_metrics_update": lambda: _run_overseas_fact_metrics_update(config),
            "overseas_fact_context_linkage_update": lambda: _run_overseas_fact_context_linkage_update(config),
            "stock_fact_update": lambda: _run_stock_fact_update(config),
            "market_environment_inputs_backfill": lambda: _run_market_environment_inputs_backfill(config),
            "market_environment_update": lambda: _run_market_environment_update(config),
            "theme_score_snapshot_update": lambda: _run_theme_score_snapshot_update(config),
            "theme_stage_snapshot_update": lambda: _run_theme_stage_snapshot_update(config),
            "chain_opportunity_snapshot_update": lambda: _run_chain_opportunity_snapshot_update(config),
            "trade_signal_snapshot_update": lambda: _run_trade_signal_snapshot_update(config),
            "quality_gap_review": lambda: _run_quality_gap_review(config),
            "daily_brief_update": lambda: _run_daily_brief_update(config),
            "materialize_theme_score_history": lambda: _run_theme_score_history_warmup(config, run_id=run_id),
            "historical_signal_replay": lambda: _run_historical_signal_replay(config, run_id=run_id),
            "historical_theme_v2_score_batch": lambda: _run_historical_theme_v2_score_batch(config, run_id=run_id),
            "historical_analysis_materialization_batch": lambda: _run_historical_analysis_materialization_batch(config, run_id=run_id),
            "market_discovery_anomaly_snapshot": lambda: _run_market_discovery_anomaly_snapshot(config, run_id=run_id),
            "stock_daily_update": lambda: _run_stock_daily_update(config),
            "financial_update": lambda: _run_financial_update(config),
            "quality_summary": _run_quality_summary,
        }
        _persist_pipeline_progress(
            run_id,
            task_names,
            results,
            status="running",
        )
        if (
            config.get("profile") == "analysis_snapshot"
            and "market_environment_update" not in task_names
            and any(task in ANALYSIS_SCOPE_REQUIRED_TASKS for task in task_names)
        ):
            target_date = str(
                config.get("analysis_as_of_date")
                or config.get("end_date")
                or ""
            ).strip()[:10]
            existing_environment = (
                get_latest_market_environment_snapshot(trade_date=target_date)
                if target_date
                else None
            )
            results["analysis_scope_gate"] = _bind_analysis_scope(
                config,
                existing_environment,
            )
            _update_run(run_id, config_json=config)
        for task_name in task_names:
            if ((config.get("profile") in {"daily_closeout", "analysis_snapshot"} or config.get("repair_of_run_id"))
                    and task_name in (ANALYSIS_SCOPE_REQUIRED_TASKS | {"market_environment_update", "daily_brief_update"})):
                from app.scoring.context import analysis_cutoff_for_date, text_observation_for_date
                target = str(config.get("analysis_as_of_date") or config.get("end_date") or "")[:10]
                if not config.get("analysis_cutoff"):
                    config["analysis_cutoff"] = analysis_cutoff_for_date(target)
                if not config.get("text_observation_cutoff"):
                    mode = config.get("text_observation_mode")
                    if mode not in {"daily", "historical"}:
                        raise ValueError("Run has no text observation mode; create a new run")
                    config["text_observation_cutoff"] = (
                        config["analysis_cutoff"] if mode == "historical" else text_observation_for_date(target))
                _update_run(run_id, config_json=config)
            handler = handlers.get(task_name)
            if handler is None:
                raise ValueError(f"Unsupported pipeline task: {task_name}")
            current_task = task_name
            current_started_at = _utc_now()
            _persist_pipeline_progress(
                run_id,
                task_names,
                results,
                status="running",
                current_task=current_task,
                current_started_at=current_started_at,
            )
            closeout_input = results.get("daily_closeout_input_gate") or {}
            if (
                config.get("profile") == "daily_closeout"
                and task_name != "market_universe_daily_update"
                and closeout_input.get("status") == "not_applicable"
            ):
                results[task_name] = {
                    "status": "not_applicable",
                    "quality_status": "not_applicable",
                    "quality_state": "not_applicable",
                    "error_code": closeout_input.get("error_code") or "target_date_not_open",
                    "error": closeout_input.get("error") or "目标日不是 A 股开市日，本阶段不适用。",
                    "trade_date": closeout_input.get("target_date"),
                }
            elif task_name == "market_breadth_formal_update":
                universe_result = results.get("market_universe_daily_update")
                if not isinstance(universe_result, dict) or universe_result.get("status") != "succeeded":
                    results[task_name] = {
                        "status": "blocked",
                        "error_code": "universe_stage_not_succeeded",
                        "error": "formal market breadth write requires a succeeded market universe daily stage",
                    }
                else:
                    # The universe stage may resolve today's open date when
                    # the caller did not provide one. Pass that authoritative
                    # date to the downstream writer so the formal fact cannot
                    # drift to a stale configured date.
                    effective_config = dict(config)
                    effective_config["universe_as_of_date"] = (
                        universe_result.get("as_of_date")
                        or config.get("universe_as_of_date")
                        or config.get("end_date")
                    )
                    results[task_name] = _run_formal_market_breadth_update(effective_config)
            elif (
                config.get("profile") == "daily_closeout"
                and task_name == "market_environment_update"
                and (results.get("daily_closeout_input_gate") or {}).get("status") != "ready"
            ):
                input_gate = results.get("daily_closeout_input_gate") or _daily_closeout_input_gate(results)
                results[task_name] = {
                    "status": "blocked",
                    "quality_status": "blocked",
                    "error_code": input_gate.get("error_code") or "daily_closeout_core_data_not_ready",
                    "error": input_gate.get("error") or "每日闭环核心数据未就绪。",
                    "trade_date": input_gate.get("target_date"),
                }
            elif (
                config.get("profile") == "daily_closeout"
                and task_name == "daily_brief_update"
                and (results.get("analysis_scope_gate") or {}).get("status") != "ready"
            ):
                gate = results.get("analysis_scope_gate") or {
                    "error_code": "analysis_scope_not_bound",
                }
                results[task_name] = {
                    "status": "blocked",
                    "error_code": "daily_closeout_analysis_not_ready",
                    "blocking_reasons": [gate.get("error_code") or "analysis_scope_not_bound"],
                    "trade_date": gate.get("trade_date"),
                }
            elif (
                config.get("profile") in {"analysis_snapshot", "daily_closeout"}
                and task_name in ANALYSIS_SCOPE_REQUIRED_TASKS
                and (
                (results.get("analysis_scope_gate") or {}).get("status") != "ready"
                )
            ):
                gate = results.get("analysis_scope_gate") or {
                    "status": "blocked",
                    "error_code": "analysis_scope_not_bound",
                    "error": "analysis scope must be bound after market environment update",
                }
                results[task_name] = {
                    "status": "blocked",
                    "error_code": "analysis_scope_not_ready",
                    "blocking_reasons": [gate.get("error_code") or "analysis_scope_not_bound"],
                    "trade_date": gate.get("trade_date"),
                    "universe_snapshot_id": gate.get("universe_snapshot_id"),
                }
            else:
                if task_name in {"news_policy_update", DATAHUBCO_NEWS_DAILY_TASK, STANDARD_NEWS_TASK, STANDARD_NEWS_REMATCH_TASK}:
                    _news_source_cutoff(config)
                    _update_run(run_id, config_json=config)
                if task_name == DATAHUBCO_NEWS_DAILY_TASK:
                    from app.scheduler.news_scope import pending_collected_news_ids
                    conn = get_conn()
                    try:
                        pending_ids = pending_collected_news_ids(
                            conn, cutoff=_news_source_cutoff(config), exclude_run_id=run_id)
                    finally:
                        conn.close()
                    remember_news_ids(pending_ids)
                results[task_name] = handler()
                if task_name == DATAHUBCO_NEWS_DAILY_TASK:
                    collected = results[task_name].get("news_ids")
                    if isinstance(collected, list) and all(
                        isinstance(news_id, str) and news_id.strip() for news_id in collected
                    ):
                        remember_news_ids(collected)
            if (
                task_name == "market_environment_update"
                and config.get("profile") in {"analysis_snapshot", "daily_closeout"}
                and (
                    not isinstance(results[task_name], dict)
                    or results[task_name].get("status") != "not_applicable"
                )
            ):
                gate = _bind_analysis_scope(config, results[task_name])
                results["analysis_scope_gate"] = gate
                _update_run(run_id, config_json=config)
            if task_name == "market_universe_daily_update":
                resolved_as_of = results[task_name].get("as_of_date") if isinstance(results[task_name], dict) else None
                if resolved_as_of and not config.get("universe_as_of_date"):
                    # The target-day quality gate must follow the authoritative
                    # date selected by the universe stage, including "latest
                    # open day" requests that omitted an explicit date.
                    config["universe_as_of_date"] = resolved_as_of
                    _update_run(run_id, config_json=config)
                if config.get("profile") == "daily_closeout":
                    results["daily_closeout_input_gate"] = _daily_closeout_input_gate(results)
            elif (
                task_name == CHOICE_SECTOR_CANONICAL_TASK
                and config.get("profile") == "daily_closeout"
            ):
                results["daily_closeout_input_gate"] = _daily_closeout_input_gate(results)
            _persist_pipeline_progress(
                run_id,
                task_names,
                results,
                status="running",
            )
            current_task = None
            current_started_at = None
        partial = any(
            value.get("status") in {"partial", "degraded", "failed", "blocked"}
            for key, value in results.items()
            if key not in NON_BLOCKING_DAILY_CLOSEOUT_STAGES
            if isinstance(value, dict) and value.get("status")
        )
        final_status = "partial" if partial else "succeeded"
        final_results = dict(results)
        if config.get("profile") == "daily_closeout":
            final_results["closeout_gate"] = _build_daily_closeout_gate(results)
        if config.get("repair_of_run_id") and config.get("repair_action_id"):
            final_results["repair_outcome"] = _build_repair_outcome(
                _load_run(str(config["repair_of_run_id"])),
                results,
                final_status,
                action_id=str(config["repair_action_id"]),
                attempt=int(config.get("repair_attempt") or 1),
            )
        final_results["pipeline_progress"] = _pipeline_progress(
            task_names,
            results,
            status=final_status,
        )
        _update_run(
            run_id,
            status=final_status,
            finished_at=_utc_now(),
            summary_json=final_results,
        )
    except Exception as exc:
        message = f"{exc.__class__.__name__}: {exc}"[:1000]
        previous_run = _load_run(run_id)
        failed_results = dict((previous_run or {}).get("summary") or {})
        failed_results.update(results)
        if config.get("repair_of_run_id") and config.get("repair_action_id"):
            failed_results["repair_outcome"] = _build_repair_outcome(
                _load_run(str(config["repair_of_run_id"])),
                results,
                "failed",
                action_id=str(config["repair_action_id"]),
                attempt=int(config.get("repair_attempt") or 1),
            )
        failed_results["pipeline_progress"] = _pipeline_progress(
            task_names,
            results,
            status="failed",
            current_task=current_task,
            current_started_at=current_started_at,
            error_message=message,
        )
        _update_run(
            run_id,
            status="failed",
            finished_at=_utc_now(),
            summary_json=failed_results,
            error_message=message,
        )
        raise

