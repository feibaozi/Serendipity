from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Query
from pydantic import BaseModel, Field
from app.platform_data.eod_update import QdcEodUpdateSettings
from app.platform_data.personal_backup import create_personal_backup, list_personal_backups
from app.platform_data.sync_engine import QdcMarketSyncSettings

from app.scheduler.runs import (
    DEFAULT_TASKS,
    SCHEDULE_RULES,
    create_daily_run,
    create_quality_repair_run,
    execute_daily_run,
    get_pipeline_run,
    list_pipeline_runs,
    retry_daily_run,
)
from app.scheduler.rollout import (
    get_core_daily_rollout_assessment,
    get_daily_closeout_stability_assessment,
)
from app.scheduler.runtime import get_runtime_state, start_runtime, stop_runtime
from app.signals.historical_replay import list_historical_signal_replay_results
from app.signals.historical_replay_readiness import inspect_historical_replay_readiness
from app.signals.historical_recompute import recompute_historical_decision
from app.signals.historical_linkage_recompute import recompute_historical_scoring_linkage
from app.signals.historical_materialization import materialize_historical_scoring_linkage
from app.signals.historical_linkage_replay import replay_historical_scoring_linkage
from app.signals.historical_analysis_readiness import inspect_historical_analysis_readiness
from app.signals.historical_materialized_replay import replay_historical_materialized_analysis
from app.signals.historical_research_event_linkage import build_historical_research_event_linkage
from app.themes.historical_chain_recompute import recompute_historical_chain_opportunity
from app.themes.historical_linkage_audit import audit_historical_scoring_linkage
from app.themes.historical_stage_recompute import recompute_historical_theme_stage
from app.themes.historical_score_readiness import inspect_historical_theme_score_readiness
from app.themes.historical_theme_v2_readiness import inspect_historical_theme_v2_readiness
from app.themes.historical_theme_v2_input_refill import (
    create_historical_theme_v2_daily_refill_job,
    create_historical_theme_v2_financial_refill_job,
)
from app.themes.historical_theme_v2_materialization import (
    materialize_historical_theme_v2_scores,
)
from app.themes.historical_stock_alpha import run_historical_stock_alpha_backfill
from app.themes.historical_theme_score import recompute_historical_theme_score
from app.market_discovery.snapshots import (
    get_sector_anomaly_snapshot,
    list_sector_anomaly_snapshots,
)

class PipelineRunRequest(BaseModel):
    qdc_market: QdcMarketSyncSettings | None = None
    qdc_eod: QdcEodUpdateSettings | None = None
    symbols: list[str] = Field(default_factory=list, max_length=5000)
    full_market: bool = False
    start_date: str | None = None
    end_date: str | None = None
    batch_size: int = Field(default=20, ge=1, le=500)
    max_retries: int = Field(default=1, ge=0, le=3)
    profile: str = Field(default="legacy", pattern="^(legacy|core_daily|analysis_snapshot|daily_closeout|historical_replay|historical_theme_v2_batch|historical_analysis_materialization_batch|market_discovery|qdc_platform_sync|qdc_eod_update)$")
    tasks: list[str] = Field(default_factory=lambda: list(DEFAULT_TASKS), max_length=12)
    theme_domain_ids: list[str] = Field(default_factory=list, max_length=100)
    text_observation_mode: str | None = Field(default=None, pattern="^(daily|historical)$")
    theme_limit: int = Field(default=100, ge=1, le=500)
    theme_workers: int = Field(default=2, ge=1, le=10)
    chain_node_limit: int = Field(default=200, ge=1, le=2000)
    financial_as_of: str | None = None
    financial_start_period: str | None = None
    financial_end_period: str | None = None
    financial_max_symbols: int = Field(default=5000, ge=1, le=5000)
    financial_mode: str | None = Field(default=None, pattern="^(daily_incremental|full_gap_refill)$")
    universe_market: str = Field(default="A_SHARE", min_length=1, max_length=50)
    universe_as_of_date: str | None = Field(default=None, max_length=20)
    universe_daily_dry_run: bool = True
    choice_sector_as_of_date: str | None = Field(default=None, max_length=20)
    choice_sector_dry_run: bool | None = None
    choice_sector_max_retries: int = Field(default=2, ge=0, le=3)
    universe_scan_start_date: str | None = Field(default=None, max_length=20)
    universe_scan_end_date: str | None = Field(default=None, max_length=20)
    universe_scan_max_dates: int = Field(default=31, ge=1, le=500)
    universe_scan_scope: str | None = Field(default=None, pattern="^(target_day|rolling_window)$")
    universe_auto_retry: bool = False
    universe_retry_dry_run: bool = True
    enforce_source_baseline: bool = False
    # ``None`` lets the core_daily profile apply its controlled default. An
    # explicit false remains available for compatibility and dry-run flows.
    formal_market_breadth_write: bool | None = None
    analysis_stock_limit: int = Field(default=20, ge=1, le=500)
    analysis_universe_snapshot_id: str | None = Field(default=None, max_length=120)
    replay_mode: str = Field(default="strict", pattern="^(strict|partial)$")
    replay_horizons: list[int] = Field(default_factory=lambda: [5, 10, 20], min_length=1, max_length=5)
    market_discovery_sector_type: str = Field(default="all", pattern="^(all|industry|concept)$")
    market_discovery_profile_id: str = Field(default="market_confirmation", min_length=1, max_length=50)
    market_discovery_sector_limit: int = Field(default=5000, ge=1, le=5000)


class RuntimeUpdateRequest(BaseModel):
    enabled: bool
    poll_seconds: int = Field(default=30, ge=5, le=3600)


class SchedulerRepairRequest(BaseModel):
    action_id: str = Field(min_length=1, max_length=100)


class HistoricalStockAlphaBackfillRequest(BaseModel):
    trade_date: str = Field(min_length=8, max_length=20)
    domain_id: str = Field(min_length=1, max_length=120)
    universe_snapshot_id: str = Field(min_length=1, max_length=120)
    lookback_sessions: int = Field(default=20, ge=20, le=120)
    persist: bool = False


class HistoricalSignalMaterializationRequest(BaseModel):
    trade_date: str = Field(min_length=8, max_length=20)
    domain_id: str = Field(min_length=1, max_length=120)
    universe_snapshot_id: str = Field(min_length=1, max_length=120)


class HistoricalThemeV2InputRefillRequest(BaseModel):
    trade_date: str = Field(min_length=8, max_length=20)
    domain_id: str = Field(min_length=1, max_length=120)
    universe_snapshot_id: str = Field(min_length=1, max_length=120)
    lookback_sessions: int = Field(default=20, ge=1, le=120)
    max_retries: int = Field(default=2, ge=0, le=3)


class HistoricalThemeV2MaterializationRequest(BaseModel):
    trade_date: str = Field(min_length=8, max_length=20)
    domain_id: str = Field(min_length=1, max_length=120)
    universe_snapshot_id: str = Field(min_length=1, max_length=120)
    lookback_sessions: int = Field(default=20, ge=1, le=120)


class HistoricalThemeV2BatchRequest(BaseModel):
    start_date: str = Field(min_length=8, max_length=20)
    end_date: str = Field(min_length=8, max_length=20)
    domain_id: str = Field(min_length=1, max_length=120)
    universe_snapshot_id: str | None = Field(default=None, max_length=120)
    lookback_sessions: int = Field(default=20, ge=1, le=120)
    resume: bool = True


class HistoricalAnalysisMaterializationBatchRequest(BaseModel):
    start_date: str = Field(min_length=8, max_length=20)
    end_date: str = Field(min_length=8, max_length=20)
    domain_id: str = Field(min_length=1, max_length=120)
    universe_snapshot_id: str | None = Field(default=None, max_length=120)
    lookback_sessions: int = Field(default=20, ge=1, le=120)
    resume: bool = True


class MarketDiscoveryAnomalyRunRequest(BaseModel):
    trade_date: str = Field(min_length=8, max_length=20)
    sector_type: str = Field(default="all", pattern="^(all|industry|concept)$")
    profile_id: str = Field(default="market_confirmation", min_length=1, max_length=50)
    sector_limit: int = Field(default=5000, ge=1, le=5000)


class SchedulerResponse(BaseModel):
    ok: bool
    data: dict[str, Any] | list[Any] | None = None
    error: str | None = None


router = APIRouter(prefix="/scheduler", tags=["scheduler"])


@router.get("/status", response_model=SchedulerResponse)
def scheduler_status() -> SchedulerResponse:
    runs = list_pipeline_runs(limit=20)
    active = next((run for run in runs if run["status"] in {"queued", "running"}), None)
    return SchedulerResponse(
        ok=True,
        data={
            "mode": "manual_until_validated",
            "rules": SCHEDULE_RULES,
            "active_run": active,
            "latest_run": runs[0] if runs else None,
            "runtime": get_runtime_state(),
        },
    )


@router.get("/runtime", response_model=SchedulerResponse)
def runtime_status() -> SchedulerResponse:
    return SchedulerResponse(ok=True, data=get_runtime_state())


@router.post("/runtime", response_model=SchedulerResponse)
def update_runtime(request: RuntimeUpdateRequest) -> SchedulerResponse:
    state = start_runtime(poll_seconds=request.poll_seconds) if request.enabled else stop_runtime()
    return SchedulerResponse(ok=True, data=state)


@router.get("/qdc-watermarks", response_model=SchedulerResponse)
def scheduler_qdc_watermarks() -> SchedulerResponse:
    """Read-only QDC 9-domain watermark overview + quant_lake PIT status (zero DB writes)."""
    from app.platform_data.eod_update import get_quant_lake_status
    from app.platform_data.query_facade import get_qdc_watermarks_overview

    try:
        data = dict(get_qdc_watermarks_overview())
        data["quant_lake_status"] = get_quant_lake_status()
        data.setdefault("universe_snapshot_id", "qdc_native_all_a")
        data.setdefault("scope_status", "qdc_native")
    except (OSError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/runs", response_model=SchedulerResponse)
def scheduler_runs(limit: int = Query(default=20, ge=1, le=100)) -> SchedulerResponse:
    rows = list_pipeline_runs(limit=limit)
    return SchedulerResponse(ok=True, data={"runs": rows, "count": len(rows)})


@router.get("/rollout-assessment", response_model=SchedulerResponse)
def scheduler_rollout_assessment(limit: int = Query(default=100, ge=30, le=100)) -> SchedulerResponse:
    return SchedulerResponse(ok=True, data=get_core_daily_rollout_assessment(limit=limit))


@router.get("/daily-closeout-assessment", response_model=SchedulerResponse)
def scheduler_daily_closeout_assessment(limit: int = Query(default=100, ge=30, le=100)) -> SchedulerResponse:
    return SchedulerResponse(ok=True, data=get_daily_closeout_stability_assessment(limit=limit))


def _normalize_qdc_native_diagnostic(data: Any) -> Any:
    """Eliminate legacy scope_missing diagnostic noise when old universe table is empty."""
    if not isinstance(data, dict):
        return data
    out = dict(data)
    if out.get("scope_status") == "scope_missing" or (
        not out.get("universe_snapshot_id") and out.get("status") == "blocked"
    ):
        out["universe_snapshot_id"] = out.get("universe_snapshot_id") or "qdc_native_all_a"
        out["scope_status"] = "qdc_native"
    return out


@router.get("/historical-replay/readiness", response_model=SchedulerResponse)
def historical_replay_readiness(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    domain_ids: list[str] = Query(default=[]),
    universe_snapshot_id: str | None = Query(default=None, max_length=120),
    market: str = Query(default="CN_A_SHARE", min_length=1, max_length=50),
) -> SchedulerResponse:
    try:
        data = inspect_historical_replay_readiness(
            start_date=start_date,
            end_date=end_date,
            domain_ids=domain_ids,
            universe_snapshot_id=universe_snapshot_id,
            market=market,
        )
    except ValueError as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    return SchedulerResponse(ok=True, data=_normalize_qdc_native_diagnostic(data))


@router.get("/historical-replay/theme-score-readiness", response_model=SchedulerResponse)
def historical_theme_score_readiness(
    trade_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str = Query(..., min_length=1, max_length=120),
    lookback_sessions: int = Query(default=20, ge=1, le=120),
) -> SchedulerResponse:
    try:
        data = inspect_historical_theme_score_readiness(
            trade_date=trade_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
            lookback_sessions=lookback_sessions,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/historical-replay/theme-score-v2-readiness", response_model=SchedulerResponse)
def historical_theme_score_v2_readiness(
    trade_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str = Query(..., min_length=1, max_length=120),
    lookback_sessions: int = Query(default=20, ge=1, le=120),
) -> SchedulerResponse:
    try:
        data = inspect_historical_theme_v2_readiness(
            trade_date=trade_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
            lookback_sessions=lookback_sessions,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.post("/historical-replay/theme-score-v2-input-refill", response_model=SchedulerResponse)
def historical_theme_score_v2_input_refill(request: HistoricalThemeV2InputRefillRequest) -> SchedulerResponse:
    try:
        data = create_historical_theme_v2_daily_refill_job(**request.model_dump())
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.post("/historical-replay/theme-score-v2-financial-refill", response_model=SchedulerResponse)
def historical_theme_score_v2_financial_refill(request: HistoricalThemeV2InputRefillRequest) -> SchedulerResponse:
    try:
        data = create_historical_theme_v2_financial_refill_job(
            trade_date=request.trade_date,
            domain_id=request.domain_id,
            universe_snapshot_id=request.universe_snapshot_id,
            max_retries=request.max_retries,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.post("/historical-replay/theme-score-v2-materialize", response_model=SchedulerResponse)
def historical_theme_score_v2_materialize(request: HistoricalThemeV2MaterializationRequest) -> SchedulerResponse:
    try:
        data = materialize_historical_theme_v2_scores(**request.model_dump())
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.post("/historical-replay/theme-score-v2-batch", response_model=SchedulerResponse)
def historical_theme_score_v2_batch(
    request: HistoricalThemeV2BatchRequest,
    background_tasks: BackgroundTasks,
) -> SchedulerResponse:
    try:
        run = create_daily_run(
            symbols=[],
            full_market=False,
            start_date=request.start_date,
            end_date=request.end_date,
            profile="historical_theme_v2_batch",
            historical_theme_v2_domain_id=request.domain_id,
            historical_theme_v2_universe_snapshot_id=request.universe_snapshot_id,
            historical_theme_v2_lookback_sessions=request.lookback_sessions,
            historical_theme_v2_resume=request.resume,
        )
    except ValueError as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_daily_run, run["run_id"])
    return SchedulerResponse(ok=True, data=run)


@router.post("/historical-replay/analysis-materialization-batch", response_model=SchedulerResponse)
def historical_analysis_materialization_batch(
    request: HistoricalAnalysisMaterializationBatchRequest,
    background_tasks: BackgroundTasks,
) -> SchedulerResponse:
    try:
        run = create_daily_run(
            symbols=[],
            full_market=False,
            start_date=request.start_date,
            end_date=request.end_date,
            profile="historical_analysis_materialization_batch",
            historical_analysis_domain_id=request.domain_id,
            historical_analysis_universe_snapshot_id=request.universe_snapshot_id,
            historical_analysis_lookback_sessions=request.lookback_sessions,
            historical_analysis_resume=request.resume,
        )
    except ValueError as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_daily_run, run["run_id"])
    return SchedulerResponse(ok=True, data=run)


@router.get("/historical-replay/theme-score-recompute", response_model=SchedulerResponse)
def historical_theme_score_recompute(
    trade_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str = Query(..., min_length=1, max_length=120),
    lookback_sessions: int = Query(default=20, ge=20, le=120),
) -> SchedulerResponse:
    try:
        data = recompute_historical_theme_score(
            trade_date=trade_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
            lookback_sessions=lookback_sessions,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/historical-replay/linkage-recompute", response_model=SchedulerResponse)
def historical_scoring_linkage_recompute(
    trade_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str = Query(..., min_length=1, max_length=120),
) -> SchedulerResponse:
    try:
        data = recompute_historical_scoring_linkage(
            trade_date=trade_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.post("/historical-replay/linkage-materialize", response_model=SchedulerResponse)
def historical_scoring_linkage_materialize(request: HistoricalSignalMaterializationRequest) -> SchedulerResponse:
    try:
        data = materialize_historical_scoring_linkage(
            trade_date=request.trade_date,
            domain_id=request.domain_id,
            universe_snapshot_id=request.universe_snapshot_id,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/historical-replay/linkage-replay", response_model=SchedulerResponse)
def historical_scoring_linkage_replay(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str = Query(..., min_length=1, max_length=120),
    mode: str = Query(default="strict", pattern="^(strict|partial)$"),
) -> SchedulerResponse:
    try:
        data = replay_historical_scoring_linkage(
            start_date=start_date,
            end_date=end_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
            mode=mode,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/historical-replay/research-event-preview", response_model=SchedulerResponse)
def historical_research_event_preview(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str = Query(..., min_length=1, max_length=120),
    mode: str = Query(default="partial", pattern="^(strict|partial)$"),
    theme_id: str | None = Query(default=None, max_length=160),
    stock_code: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=200, ge=1, le=200),
) -> SchedulerResponse:
    try:
        replay = replay_historical_materialized_analysis(
            start_date=start_date,
            end_date=end_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
            mode=mode,
        )
        data = build_historical_research_event_linkage(
            replay,
            theme_id=theme_id,
            stock_code=stock_code,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/historical-replay/analysis-materialization-readiness", response_model=SchedulerResponse)
def historical_analysis_materialization_readiness(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str = Query(..., min_length=1, max_length=120),
) -> SchedulerResponse:
    try:
        data = inspect_historical_analysis_readiness(
            start_date=start_date,
            end_date=end_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.post("/historical-replay/stock-alpha-backfill", response_model=SchedulerResponse)
def historical_stock_alpha_backfill(request: HistoricalStockAlphaBackfillRequest) -> SchedulerResponse:
    try:
        data = run_historical_stock_alpha_backfill(
            trade_date=request.trade_date,
            domain_id=request.domain_id,
            universe_snapshot_id=request.universe_snapshot_id,
            lookback_sessions=request.lookback_sessions,
            persist=request.persist,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SchedulerResponse(ok=False, data=None, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/historical-replay/recompute", response_model=SchedulerResponse)
def historical_decision_recompute(
    trade_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str | None = Query(default=None, max_length=120),
    market: str = Query(default="CN_A_SHARE", min_length=1, max_length=50),
) -> SchedulerResponse:
    try:
        data = recompute_historical_decision(
            trade_date=trade_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
            market=market,
        )
    except ValueError as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/historical-replay/stage-recompute", response_model=SchedulerResponse)
def historical_theme_stage_recompute(
    trade_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str | None = Query(default=None, max_length=120),
) -> SchedulerResponse:
    try:
        data = recompute_historical_theme_stage(
            trade_date=trade_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
        )
    except ValueError as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/historical-replay/chain-recompute", response_model=SchedulerResponse)
def historical_chain_opportunity_recompute(
    trade_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str | None = Query(default=None, max_length=120),
) -> SchedulerResponse:
    try:
        data = recompute_historical_chain_opportunity(
            trade_date=trade_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
        )
    except ValueError as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.get("/historical-replay/linkage-audit", response_model=SchedulerResponse)
def historical_scoring_linkage_audit(
    trade_date: str = Query(..., min_length=8, max_length=20),
    domain_id: str = Query(..., min_length=1, max_length=120),
    universe_snapshot_id: str | None = Query(default=None, max_length=120),
) -> SchedulerResponse:
    try:
        data = audit_historical_scoring_linkage(
            trade_date=trade_date,
            domain_id=domain_id,
            universe_snapshot_id=universe_snapshot_id,
        )
    except ValueError as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.post("/runs", response_model=SchedulerResponse)
def create_scheduler_run(
    request: PipelineRunRequest,
    background_tasks: BackgroundTasks,
) -> SchedulerResponse:
    try:
        run = create_daily_run(
            symbols=request.symbols,
            qdc_market=request.qdc_market.model_dump(mode='json') if request.qdc_market else None,
            qdc_eod=request.qdc_eod.model_dump(mode='json') if request.qdc_eod else None,
            full_market=request.full_market,
            start_date=request.start_date,
            end_date=request.end_date,
            batch_size=request.batch_size,
            max_retries=request.max_retries,
            task_names=request.tasks,
            profile=request.profile,
            theme_domain_ids=request.theme_domain_ids,
            text_observation_mode=request.text_observation_mode,
            theme_limit=request.theme_limit,
            theme_workers=request.theme_workers,
            chain_node_limit=request.chain_node_limit,
            financial_as_of=request.financial_as_of,
            financial_start_period=request.financial_start_period,
            financial_end_period=request.financial_end_period,
            financial_max_symbols=request.financial_max_symbols,
            financial_mode=request.financial_mode,
            universe_market=request.universe_market,
            universe_as_of_date=request.universe_as_of_date,
            universe_daily_dry_run=request.universe_daily_dry_run,
            choice_sector_as_of_date=request.choice_sector_as_of_date,
            choice_sector_dry_run=request.choice_sector_dry_run,
            choice_sector_max_retries=request.choice_sector_max_retries,
            universe_scan_start_date=request.universe_scan_start_date,
            universe_scan_end_date=request.universe_scan_end_date,
            universe_scan_max_dates=request.universe_scan_max_dates,
            universe_scan_scope=request.universe_scan_scope,
            universe_auto_retry=request.universe_auto_retry,
            universe_retry_dry_run=request.universe_retry_dry_run,
            enforce_source_baseline=request.enforce_source_baseline,
            formal_market_breadth_write=request.formal_market_breadth_write,
            analysis_stock_limit=request.analysis_stock_limit,
            analysis_universe_snapshot_id=request.analysis_universe_snapshot_id,
            replay_mode=request.replay_mode,
            replay_horizons=request.replay_horizons,
            market_discovery_sector_type=request.market_discovery_sector_type,
            market_discovery_profile_id=request.market_discovery_profile_id,
            market_discovery_sector_limit=request.market_discovery_sector_limit,
        )
    except ValueError as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    background_tasks.add_task(execute_daily_run, run["run_id"])
    return SchedulerResponse(ok=True, data=run)


@router.post("/runs/{run_id}/retry", response_model=SchedulerResponse)
def retry_scheduler_run(
    run_id: str,
    background_tasks: BackgroundTasks,
) -> SchedulerResponse:
    try:
        run = retry_daily_run(run_id)
    except ValueError as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    background_tasks.add_task(execute_daily_run, run["run_id"])
    return SchedulerResponse(ok=True, data=run)


@router.post("/runs/{run_id}/repair", response_model=SchedulerResponse)
def repair_scheduler_run(
    run_id: str,
    request: SchedulerRepairRequest,
    background_tasks: BackgroundTasks,
) -> SchedulerResponse:
    try:
        run = create_quality_repair_run(run_id, request.action_id)
    except ValueError as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    background_tasks.add_task(execute_daily_run, run["run_id"])
    return SchedulerResponse(ok=True, data=run)


@router.get("/runs/{run_id}", response_model=SchedulerResponse)
def get_scheduler_run(run_id: str) -> SchedulerResponse:
    run = get_pipeline_run(run_id)
    if run is None:
        return SchedulerResponse(ok=False, error="Pipeline run not found")
    return SchedulerResponse(ok=True, data=run)


@router.get("/runs/{run_id}/historical-replay", response_model=SchedulerResponse)
def get_historical_replay_results(run_id: str, limit: int = Query(default=5000, ge=1, le=20000)) -> SchedulerResponse:
    return SchedulerResponse(
        ok=True,
        data={
            "run_id": run_id,
            "results": list_historical_signal_replay_results(run_id, limit=limit),
        },
    )


@router.get("/personal-backups", response_model=SchedulerResponse)
def get_personal_backups() -> SchedulerResponse:
    try:
        data = list_personal_backups()
    except ValueError as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    return SchedulerResponse(ok=True, data=data)


@router.post("/personal-backups/create", response_model=SchedulerResponse)
def trigger_personal_backup() -> SchedulerResponse:
    try:
        data = create_personal_backup()
    except (ValueError, RuntimeError, OSError) as exc:
        return SchedulerResponse(ok=False, error=str(exc))
    return SchedulerResponse(ok=True, data=data)
