from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel

from app.market_discovery.anomaly import calculate_sector_anomaly
from app.market_discovery.candidates import (
    create_candidate_from_qdc_boards,
    create_candidate_from_snapshot,
    create_candidate_from_snapshots,
    get_candidate_draft,
    list_candidate_drafts,
)
from app.platform_data.query_facade import (
    get_qdc_sector_rotation,
    get_qdc_sector_rotation_dynamics,
)
from app.market_discovery.candidate_validation import validate_candidate
from app.market_discovery.collaboration import (
    get_candidate_collaboration,
    govern_candidate,
    run_candidate_chat,
)
from app.market_discovery.evaluation import (
    DEFAULT_COMPARISON_PROFILE_IDS,
    DEFAULT_COMPARISON_THRESHOLDS,
    compare_historical_reverse_discovery,
    evaluate_historical_reverse_discovery,
)
from app.market_discovery.readiness import get_market_discovery_readiness
from app.market_discovery.snapshots import (
    get_sector_anomaly_snapshot,
    list_sector_anomaly_snapshots,
)
from app.scheduler.runs import create_daily_run, execute_daily_run, get_pipeline_run
from app.market_universe.sector_source_contract import (
    DEFAULT_SECTOR_SOURCE_ID,
    default_business_sector_source,
)
from app.platform_data.board_runtime import configured_published_board_reader


class MarketDiscoveryResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


router = APIRouter(prefix="/market-discovery", tags=["market-discovery"])


class MarketDiscoveryAnomalyRunRequest(BaseModel):
    trade_date: str
    sector_type: str = "all"
    profile_id: str = "market_confirmation"
    sector_limit: int = 5000
    sector_source_id: str | None = None


class MarketDiscoveryCandidateRequest(BaseModel):
    snapshot_id: str


class MarketDiscoveryJointCandidateRequest(BaseModel):
    snapshot_ids: list[str]


class MarketDiscoveryQdcCandidateRequest(BaseModel):
    trade_date: str
    board_codes: list[str]
    note: str | None = None


class MarketDiscoveryCandidateChatRequest(BaseModel):
    user_message: str


class MarketDiscoveryCandidateGovernanceRequest(BaseModel):
    action: str
    reason: str = ""


@router.get("/historical-evaluation", response_model=MarketDiscoveryResponse)
def historical_reverse_discovery_evaluation(
    start_date: str = Query(..., min_length=8, max_length=10),
    end_date: str = Query(..., min_length=8, max_length=10),
    sector_type: str = Query(default="all", pattern="^(all|industry|concept)$"),
    profile_id: str = Query(default="market_confirmation", pattern="^(market_confirmation|capital_driven|industrial_spread|conservative)$"),
    min_signal_score: float = Query(default=55.0, ge=0, le=100),
    limit: int = Query(default=500, ge=1, le=2000),
    sector_source_id: str | None = Query(default=None, pattern="^(eastmoney|choice/sector)$"),
) -> MarketDiscoveryResponse:
    try:
        resolved_source = sector_source_id or default_business_sector_source()
        data = evaluate_historical_reverse_discovery(
            start_date=start_date,
            end_date=end_date,
            sector_type=sector_type,
            profile_id=profile_id,
            min_signal_score=min_signal_score,
            limit=limit,
            sector_source_id=resolved_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.get("/historical-evaluation/compare", response_model=MarketDiscoveryResponse)
def compare_historical_reverse_discovery_evaluation(
    start_date: str = Query(..., min_length=8, max_length=10),
    end_date: str = Query(..., min_length=8, max_length=10),
    sector_type: str = Query(default="all", pattern="^(all|industry|concept)$"),
    profiles: str = Query(default=",".join(DEFAULT_COMPARISON_PROFILE_IDS), min_length=1),
    thresholds: str = Query(default=",".join(str(item) for item in DEFAULT_COMPARISON_THRESHOLDS), min_length=1),
    limit: int = Query(default=500, ge=1, le=2000),
    sector_source_id: str | None = Query(default=None, pattern="^(eastmoney|choice/sector)$"),
) -> MarketDiscoveryResponse:
    try:
        resolved_source = sector_source_id or default_business_sector_source()
        profile_ids = tuple(item.strip() for item in profiles.split(",") if item.strip())
        threshold_values = tuple(float(item.strip()) for item in thresholds.split(",") if item.strip())
        data = compare_historical_reverse_discovery(
            start_date=start_date,
            end_date=end_date,
            sector_type=sector_type,
            profile_ids=profile_ids,
            thresholds=threshold_values,
            limit=limit,
            sector_source_id=resolved_source,
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


def published_board_reader():
    return configured_published_board_reader()


@router.get("/readiness", response_model=MarketDiscoveryResponse)
def market_discovery_readiness(
    trade_date: str = Query(..., min_length=8, max_length=10),
    sector_type: str = Query(default="all", pattern="^(all|industry|concept)$"),
    sector_code: str | None = Query(default=None, min_length=1, max_length=100),
    sector_source_id: str | None = Query(default=None, pattern="^(eastmoney|choice/sector)$"),
    published_reader=Depends(published_board_reader),
) -> MarketDiscoveryResponse:
    try:
        data = get_market_discovery_readiness(
            trade_date,
            sector_type=sector_type,
            sector_code=sector_code,
            sector_source_id=sector_source_id,
            published_reader=published_reader,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.get("/anomalies", response_model=MarketDiscoveryResponse)
def market_discovery_anomaly(
    trade_date: str = Query(..., min_length=8, max_length=10),
    sector_type: str = Query(..., pattern="^(industry|concept|all)$"),
    sector_code: str = Query(..., min_length=1, max_length=100),
    profile_id: str = Query(default="market_confirmation", pattern="^(market_confirmation|capital_driven|industrial_spread|conservative)$"),
    sector_source_id: str | None = Query(default=None, pattern="^(eastmoney|choice/sector)$"),
) -> MarketDiscoveryResponse:
    try:
        resolved_source = sector_source_id or default_business_sector_source()
        data = calculate_sector_anomaly(
            trade_date,
            sector_type=sector_type,
            sector_code=sector_code,
            profile_id=profile_id,
            sector_source_id=resolved_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.post("/anomaly-runs", response_model=MarketDiscoveryResponse)
def create_market_discovery_anomaly_run(
    request: MarketDiscoveryAnomalyRunRequest,
    background_tasks: BackgroundTasks,
) -> MarketDiscoveryResponse:
    try:
        resolved_source = request.sector_source_id or default_business_sector_source()
        run = create_daily_run(
            symbols=[],
            full_market=False,
            start_date=request.trade_date,
            end_date=request.trade_date,
            profile="market_discovery",
            task_names=["market_discovery_anomaly_snapshot"],
            market_discovery_sector_type=request.sector_type,
            market_discovery_profile_id=request.profile_id,
            market_discovery_sector_limit=request.sector_limit,
            market_discovery_sector_source_id=resolved_source,
        )
    except ValueError as exc:
        return MarketDiscoveryResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_daily_run, run["run_id"])
    return MarketDiscoveryResponse(ok=True, data=run, error=None)


@router.get("/anomaly-snapshots", response_model=MarketDiscoveryResponse)
def list_market_discovery_anomaly_snapshots(
    trade_date: str = Query(..., min_length=8, max_length=10),
    sector_type: str = Query(default="all", pattern="^(all|industry|concept)$"),
    profile_id: str = Query(default="market_confirmation", min_length=1, max_length=50),
    quality_status: str | None = Query(default=None, pattern="^(passed|partial|blocked)$"),
    limit: int = Query(default=100, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    sector_source_id: str | None = Query(default=None, pattern="^(eastmoney|choice/sector)$"),
) -> MarketDiscoveryResponse:
    try:
        resolved_source = sector_source_id or default_business_sector_source()
        data = list_sector_anomaly_snapshots(
            trade_date=trade_date,
            sector_type=sector_type,
            profile_id=profile_id,
            quality_status=quality_status,
            limit=limit,
            offset=offset,
            sector_source_id=resolved_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.get("/anomaly-snapshots/{snapshot_id}", response_model=MarketDiscoveryResponse)
def get_market_discovery_anomaly_snapshot(snapshot_id: str) -> MarketDiscoveryResponse:
    data = get_sector_anomaly_snapshot(snapshot_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Anomaly snapshot not found")
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.post("/candidates", response_model=MarketDiscoveryResponse)
def create_market_discovery_candidate(request: MarketDiscoveryCandidateRequest) -> MarketDiscoveryResponse:
    try:
        data = create_candidate_from_snapshot(request.snapshot_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.post("/candidates/merge", response_model=MarketDiscoveryResponse)
def create_market_discovery_joint_candidate(request: MarketDiscoveryJointCandidateRequest) -> MarketDiscoveryResponse:
    try:
        data = create_candidate_from_snapshots(request.snapshot_ids)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.get("/candidates", response_model=MarketDiscoveryResponse)
def list_market_discovery_candidates(
    trigger_date: str | None = Query(default=None, min_length=8, max_length=10),
    status: str = Query(default="all", pattern="^(all|draft|blocked|in_review|approved|rejected|merged)$"),
    limit: int = Query(default=100, ge=1, le=500),
) -> MarketDiscoveryResponse:
    try:
        data = list_candidate_drafts(trigger_date=trigger_date, status=status, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.get("/candidates/{candidate_id}/collaboration", response_model=MarketDiscoveryResponse)
def get_market_discovery_candidate_collaboration(candidate_id: str) -> MarketDiscoveryResponse:
    data = get_candidate_collaboration(candidate_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Market discovery candidate not found")
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.get("/candidates/{candidate_id}/validation", response_model=MarketDiscoveryResponse)
def validate_market_discovery_candidate(
    candidate_id: str,
    revision_id: str | None = Query(default=None, min_length=1, max_length=100),
) -> MarketDiscoveryResponse:
    data = validate_candidate(candidate_id, revision_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Market discovery candidate not found")
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.post("/candidates/{candidate_id}/chat", response_model=MarketDiscoveryResponse)
def chat_market_discovery_candidate(
    candidate_id: str,
    request: MarketDiscoveryCandidateChatRequest,
) -> MarketDiscoveryResponse:
    try:
        data = run_candidate_chat(candidate_id, request.user_message)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.post("/candidates/{candidate_id}/governance", response_model=MarketDiscoveryResponse)
def govern_market_discovery_candidate(
    candidate_id: str,
    request: MarketDiscoveryCandidateGovernanceRequest,
) -> MarketDiscoveryResponse:
    try:
        data = govern_candidate(candidate_id, request.action, request.reason)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.get("/candidates/{candidate_id}", response_model=MarketDiscoveryResponse)
def get_market_discovery_candidate(candidate_id: str) -> MarketDiscoveryResponse:
    data = get_candidate_draft(candidate_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Market discovery candidate not found")
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.get("/anomaly-runs/{run_id}", response_model=MarketDiscoveryResponse)
def get_market_discovery_anomaly_run(run_id: str) -> MarketDiscoveryResponse:
    run = get_pipeline_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Anomaly run not found")
    return MarketDiscoveryResponse(ok=True, data=run, error=None)


@router.get("/qdc-sector-rotation", response_model=MarketDiscoveryResponse)
def get_market_discovery_qdc_sector_rotation(
    trade_date: str | None = Query(default=None, min_length=8, max_length=10),
    sector_type: str = Query(default="all", pattern="^(all|industry|concept)$"),
    limit: int = Query(default=100, ge=1, le=1500),
    sort_by: str = Query(
        default="ret_1d",
        pattern="^(ret_1d|ret_5d|ret_10d|ret_20d|excess_1d|excess_5d|main_net_amount_1d|main_net_amount_5d|advance_ratio_pct)$",
    ),
) -> MarketDiscoveryResponse:
    try:
        data = get_qdc_sector_rotation(
            trade_date=trade_date,
            sector_type=sector_type,
            limit=limit,
            sort_by=sort_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.get("/qdc-sector-rotation/dynamics", response_model=MarketDiscoveryResponse)
def get_market_discovery_qdc_sector_rotation_dynamics(
    trade_date: str | None = Query(default=None, min_length=8, max_length=10),
    sector_type: str = Query(default="industry", pattern="^(all|industry|concept)$"),
    window_days: int = Query(default=15, ge=5, le=30),
    top_n: int = Query(default=15, ge=6, le=30),
    select_by: str = Query(default="amount", pattern="^(amount|ret_5d|ret_1d)$"),
    exclude_meta_boards: bool = Query(default=True),
) -> MarketDiscoveryResponse:
    try:
        data = get_qdc_sector_rotation_dynamics(
            trade_date=trade_date,
            sector_type=sector_type,
            window_days=window_days,
            top_n=top_n,
            select_by=select_by,
            exclude_meta_boards=exclude_meta_boards,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)


@router.post("/qdc-candidates", response_model=MarketDiscoveryResponse)
def create_market_discovery_qdc_candidate(
    request: MarketDiscoveryQdcCandidateRequest,
) -> MarketDiscoveryResponse:
    try:
        data = create_candidate_from_qdc_boards(
            trade_date=request.trade_date,
            board_codes=request.board_codes,
            note=request.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketDiscoveryResponse(ok=True, data=data, error=None)
