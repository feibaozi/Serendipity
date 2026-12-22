from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from app.domains.catalog import list_domains, load_domain_config
from app.domains.chain_heatmap import get_domain_chain_market_heatmap
from app.domains.configuration import save_domain_draft, validate_domain_draft
from app.domains.creation import build_creation_context
from app.domains.editor_service import (
    diff_domain_config_draft,
    get_domain_config_raw,
    get_eastmoney_seed_stocks,
)
from app.domains.initialization import get_domain_initialization_status
from app.domains.wizard import run_domain_wizard_chat
from app.evidence.repository import latest_theme_bottleneck_evidence, persist_theme_bottleneck_evidence
from app.scheduler.runs import create_daily_run, execute_daily_run
from app.themes.qdc_snapshot_refresh import refresh_all_domain_snapshots, refresh_domain_snapshots
from app.themes.service import build_domain_overview, get_theme_detail, list_domain_themes
from app.themes.snapshots import list_theme_score_snapshots, persist_theme_score_snapshot
from app.themes.stages import list_theme_stage_snapshots
from app.themes.opportunities import get_chain_opportunity_fact_coverage, list_chain_opportunities, list_chain_opportunity_snapshots


class DomainResponse(BaseModel):
    ok: bool
    data: dict | list | None = None
    error: str | None = None


router = APIRouter(prefix="/domains", tags=["domains"])


class DomainConfigDraftRequest(BaseModel):
    domain_id: str = Field(min_length=1, max_length=64)
    domain_yaml: str = Field(min_length=1)
    chain_json: str = Field(min_length=1)
    overwrite: bool = False
    preferences: dict[str, Any] = Field(default_factory=dict)
    origin_type: Literal["direct_creation", "reverse_discovery"] = "direct_creation"
    source_candidate_id: str = Field(default="", max_length=120)


class DomainWizardMessage(BaseModel):
    role: str = Field(min_length=1, max_length=20)
    content: str = Field(min_length=1, max_length=1000000)


class DomainWizardChatRequest(BaseModel):
    user_message: str = Field(min_length=1, max_length=100000)
    conversation_history: list[DomainWizardMessage] = Field(default_factory=list, max_length=200)
    domain_id: str = Field(default="", max_length=64)
    preferences: dict[str, Any] = Field(default_factory=dict)
    origin_type: Literal["direct_creation", "reverse_discovery"] = "direct_creation"
    source_candidate_id: str = Field(default="", max_length=120)
    domain_yaml: str = Field(default="", max_length=1000000)
    chain_json: str = Field(default="", max_length=1000000)
    confirm_paid_llm: bool = False


class DomainInitializationRequest(BaseModel):
    universe_snapshot_id: str | None = Field(default=None, max_length=120)
    theme_limit: int = Field(default=100, ge=1, le=500)
    theme_workers: int = Field(default=2, ge=1, le=10)
    chain_node_limit: int = Field(default=200, ge=1, le=2000)
    analysis_stock_limit: int = Field(default=20, ge=1, le=500)
    confirm_paid_llm: bool = False


class DomainSnapshotRefreshRequest(BaseModel):
    trade_date: str | None = Field(default=None, min_length=10, max_length=10)
    lookback_days: int = Field(default=1, ge=1, le=90)


class DomainConfigDiffRequest(BaseModel):
    domain_id: str = Field(min_length=1, max_length=64)
    domain_yaml: str = Field(min_length=1)
    chain_json: str = Field(min_length=1)


@router.post("/config/chat", response_model=DomainResponse)
def domain_config_chat(payload: DomainWizardChatRequest) -> DomainResponse:
    if not payload.confirm_paid_llm:
        raise HTTPException(
            status_code=403,
            detail="付费 LLM 确认闸门未开启：请显式传入 confirm_paid_llm=true 以确认调用领域配置向导。",
        )
    try:
        creation_context = build_creation_context(
            origin_type=payload.origin_type,
            source_candidate_id=payload.source_candidate_id,
            preferences=payload.preferences,
        )
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    result = run_domain_wizard_chat(
        user_message=payload.user_message,
        conversation_history=[message.model_dump() for message in payload.conversation_history],
        requested_domain_id=payload.domain_id,
        creation_context=creation_context,
        draft_domain_yaml=payload.domain_yaml,
        draft_chain_json=payload.chain_json,
    )
    return DomainResponse(**result)


@router.post("/config/preview", response_model=DomainResponse)
def preview_domain_config(payload: DomainConfigDraftRequest) -> DomainResponse:
    try:
        creation_context = build_creation_context(
            origin_type=payload.origin_type,
            source_candidate_id=payload.source_candidate_id,
            preferences=payload.preferences,
        )
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    result = validate_domain_draft(
        payload.domain_id,
        payload.domain_yaml,
        payload.chain_json,
        creation_context=creation_context,
    )
    return DomainResponse(ok=True, data=result, error=None)


@router.post("/config/save", response_model=DomainResponse)
def save_domain_config(payload: DomainConfigDraftRequest, background_tasks: BackgroundTasks) -> DomainResponse:
    try:
        creation_context = build_creation_context(
            origin_type=payload.origin_type,
            source_candidate_id=payload.source_candidate_id,
            preferences=payload.preferences,
        )
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    result = save_domain_draft(
        payload.domain_id,
        payload.domain_yaml,
        payload.chain_json,
        overwrite=payload.overwrite,
        creation_context=creation_context,
    )
    if result.get("saved"):
        # File save and graph work are separate: a model failure must never
        # erase a successfully created domain or claim matching readiness.
        try:
            from app.object_graph.service import domain_context

            _, config_hash = domain_context(payload.domain_id)
            run = create_daily_run(
                symbols=[], full_market=False, profile="domain_creation", max_retries=0,
                theme_domain_ids=[payload.domain_id], object_identity_config_hash=config_hash,
            )
            background_tasks.add_task(execute_daily_run, run["run_id"])
            result["matching_network_initialization"] = {"status": "queued", "run_id": run["run_id"]}
        except Exception:
            result["matching_network_initialization"] = {
                "status": "failed", "error": "matching_network_task_enqueue_failed",
            }
    return DomainResponse(ok=True, data=result, error=None)


@router.post("/config/diff", response_model=DomainResponse)
def diff_domain_config(payload: DomainConfigDiffRequest) -> DomainResponse:
    try:
        result = diff_domain_config_draft(
            payload.domain_id,
            payload.domain_yaml,
            payload.chain_json,
        )
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(ok=True, data=result, error=None)


@router.get("/eastmoney-seed-stocks", response_model=DomainResponse)
def eastmoney_seed_stocks(
    board_codes: str = Query(..., min_length=1, max_length=120),
    trade_date: str | None = Query(default=None, min_length=10, max_length=10),
) -> DomainResponse:
    codes = [item.strip() for item in board_codes.split(",") if item.strip()]
    try:
        result = get_eastmoney_seed_stocks(codes, trade_date=trade_date)
    except (FileNotFoundError, ValueError, OSError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(ok=True, data=result, error=None)


@router.get("", response_model=DomainResponse)
def domains() -> DomainResponse:
    return DomainResponse(ok=True, data=list_domains(), error=None)


@router.get("/{domain_id}/config/raw", response_model=DomainResponse)
def domain_config_raw(domain_id: str) -> DomainResponse:
    try:
        result = get_domain_config_raw(domain_id)
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(ok=True, data=result, error=None)


@router.get("/{domain_id}/chain-market-heatmap", response_model=DomainResponse)
def domain_chain_market_heatmap(
    domain_id: str,
    trade_date: str | None = Query(default=None, min_length=10, max_length=10),
    min_exposure_weight: float | None = Query(default=None, ge=0.0, le=1.0),
) -> DomainResponse:
    try:
        result = get_domain_chain_market_heatmap(
            domain_id,
            trade_date=trade_date,
            min_exposure_weight=min_exposure_weight,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(ok=True, data=result, error=None)


@router.get("/{domain_id}/qdc-coverage", response_model=DomainResponse)
def domain_qdc_coverage(
    domain_id: str,
    min_exposure_weight: float | None = Query(default=None, ge=0.0, le=1.0),
) -> DomainResponse:
    """Read-only verification of domain constituent coverage in qdc_market.sqlite (0 writes, 0 fetches)."""
    from app.backtests.basket_resolver import get_domain_qdc_coverage

    try:
        result = get_domain_qdc_coverage(domain_id, min_exposure_weight=min_exposure_weight)
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(ok=True, data=result, error=None)


@router.get("/{domain_id}/initialization-status", response_model=DomainResponse)
def domain_initialization_status(domain_id: str) -> DomainResponse:
    try:
        result = get_domain_initialization_status(domain_id)
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(ok=True, data=result, error=None)


@router.post("/snapshots/refresh-all", response_model=DomainResponse)
def refresh_all_domain_snapshots_endpoint(
    payload: DomainSnapshotRefreshRequest | None = None,
) -> DomainResponse:
    req = payload or DomainSnapshotRefreshRequest()
    try:
        result = refresh_all_domain_snapshots(
            trade_date=req.trade_date,
            lookback_days=req.lookback_days,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(ok=True, data=result, error=None)


@router.post("/{domain_id}/snapshots/refresh", response_model=DomainResponse)
def refresh_domain_snapshots_endpoint(
    domain_id: str,
    payload: DomainSnapshotRefreshRequest | None = None,
) -> DomainResponse:
    req = payload or DomainSnapshotRefreshRequest()
    try:
        result = refresh_domain_snapshots(
            domain_id,
            trade_date=req.trade_date,
            lookback_days=req.lookback_days,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(ok=True, data=result, error=None)


@router.post("/{domain_id}/initialization", response_model=DomainResponse)
def start_domain_initialization(
    domain_id: str,
    request: DomainInitializationRequest,
    background_tasks: BackgroundTasks,
) -> DomainResponse:
    if not request.confirm_paid_llm:
        raise HTTPException(
            status_code=403,
            detail="付费 LLM 确认闸门未开启：请显式传入 confirm_paid_llm=true 以确认启动领域初始化。",
        )
    normalized_domain_id = str(domain_id or "").strip()
    try:
        load_domain_config(normalized_domain_id)
        run = create_daily_run(
            symbols=[],
            full_market=False,
            profile="analysis_snapshot",
            theme_domain_ids=[normalized_domain_id],
            theme_limit=request.theme_limit,
            theme_workers=request.theme_workers,
            chain_node_limit=request.chain_node_limit,
            analysis_stock_limit=request.analysis_stock_limit,
            analysis_universe_snapshot_id=request.universe_snapshot_id,
        )
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_daily_run, run["run_id"])
    return DomainResponse(ok=True, data=run, error=None)


@router.get("/{domain_id}/overview", response_model=DomainResponse)
def domain_overview(domain_id: str, theme_limit: int = Query(default=10, ge=1, le=50)) -> DomainResponse:
    result = build_domain_overview(domain_id=domain_id, theme_limit=theme_limit)
    return DomainResponse(**result)


@router.get("/{domain_id}/themes", response_model=DomainResponse)
def domain_themes(domain_id: str, stock_limit: int = Query(default=8, ge=0, le=50)) -> DomainResponse:
    result = list_domain_themes(domain_id=domain_id, stock_limit=stock_limit)
    return DomainResponse(**result)


@router.get("/{domain_id}/chain-opportunities", response_model=DomainResponse)
def chain_opportunities(
    domain_id: str,
    limit: int = Query(default=200, ge=1, le=500),
    as_of: str | None = Query(default=None, min_length=10, max_length=30),
) -> DomainResponse:
    try:
        result = list_chain_opportunities(domain_id, limit=limit, as_of=as_of)
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(ok=True, data=result, error=None)


@router.get("/{domain_id}/chain-opportunities/{node_id}/history", response_model=DomainResponse)
def chain_opportunity_history(
    domain_id: str,
    node_id: str,
    limit: int = Query(default=90, ge=1, le=3650),
    universe_snapshot_id: str | None = Query(default=None, min_length=1, max_length=200),
) -> DomainResponse:
    return DomainResponse(
        ok=True,
        data=list_chain_opportunity_snapshots(
            domain_id,
            node_id,
            limit=limit,
            universe_snapshot_id=universe_snapshot_id,
        ),
        error=None,
    )


@router.get("/{domain_id}/chain-opportunities/{node_id}/fact-coverage", response_model=DomainResponse)
def chain_opportunity_fact_coverage(
    domain_id: str,
    node_id: str,
    trade_date: str | None = Query(default=None, min_length=10, max_length=30),
) -> DomainResponse:
    try:
        result = get_chain_opportunity_fact_coverage(domain_id, node_id, trade_date=trade_date)
    except (FileNotFoundError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(**result)


@router.post("/{domain_id}/themes/{theme_id}/score-snapshots", response_model=DomainResponse)
def persist_theme_score_snapshot_endpoint(
    domain_id: str,
    theme_id: str,
    stock_limit: int = Query(default=5, ge=0, le=20),
    universe_snapshot_id: str | None = Query(default=None, min_length=1, max_length=200),
) -> DomainResponse:
    result = get_theme_detail(
        domain_id=domain_id,
        theme_id=theme_id,
        stock_limit=stock_limit,
        include_dynamic_score=True,
    )
    if not result.get("ok"):
        return DomainResponse(**result)
    data = result.get("data") or {}
    theme = data.get("theme") or {}
    score = theme.get("mainline_score") or {}
    try:
        snapshot = persist_theme_score_snapshot(
            domain_id,
            theme,
            score,
            universe_snapshot_id=universe_snapshot_id,
        )
        history = list_theme_score_snapshots(
            domain_id,
            theme_id,
            limit=90,
            score_version=str(score.get("score_version") or "theme_mainline_dynamic_v3"),
            universe_snapshot_id=universe_snapshot_id,
        )
    except (TypeError, ValueError) as exc:
        return DomainResponse(ok=False, data=None, error=str(exc))
    return DomainResponse(
        ok=True,
        data={"theme": theme, "snapshot": snapshot, "history": history},
        error=None,
    )


@router.get("/{domain_id}/themes/{theme_id}/score-snapshots", response_model=DomainResponse)
def theme_score_history(
    domain_id: str,
    theme_id: str,
    limit: int = Query(default=90, ge=1, le=3650),
    score_version: str = Query(default="theme_mainline_dynamic_v3", min_length=1, max_length=100),
    universe_snapshot_id: str | None = Query(default=None, min_length=1, max_length=200),
) -> DomainResponse:
    history = list_theme_score_snapshots(
        domain_id,
        theme_id,
        limit=limit,
        score_version=score_version,
        universe_snapshot_id=universe_snapshot_id,
    )
    return DomainResponse(ok=True, data=history, error=None)


@router.get("/{domain_id}/themes/{theme_id}/stage-history", response_model=DomainResponse)
def theme_stage_history(
    domain_id: str,
    theme_id: str,
    limit: int = Query(default=90, ge=1, le=3650),
    universe_snapshot_id: str | None = Query(default=None, min_length=1, max_length=200),
) -> DomainResponse:
    history = list_theme_stage_snapshots(
        domain_id,
        theme_id,
        limit=limit,
        universe_snapshot_id=universe_snapshot_id,
    )
    return DomainResponse(ok=True, data=history, error=None)


@router.post("/{domain_id}/themes/{theme_id}/evidence", response_model=DomainResponse)
def persist_theme_bottleneck_evidence_endpoint(
    domain_id: str,
    theme_id: str,
    stock_limit: int = Query(default=20, ge=0, le=100),
) -> DomainResponse:
    result = get_theme_detail(domain_id=domain_id, theme_id=theme_id, stock_limit=stock_limit, include_stock_scores=False)
    if not result.get("ok"):
        return DomainResponse(**result)
    theme = (result.get("data") or {}).get("theme") or {}
    if not theme.get("bottleneck_score"):
        return DomainResponse(ok=False, data=None, error="Theme has no bottleneck_score to persist")
    evidence = persist_theme_bottleneck_evidence(domain_id, theme)
    return DomainResponse(ok=True, data={"theme": theme, "evidence": evidence}, error=None)


@router.get("/{domain_id}/themes/{theme_id}/evidence", response_model=DomainResponse)
def latest_theme_bottleneck_evidence_endpoint(domain_id: str, theme_id: str) -> DomainResponse:
    evidence = latest_theme_bottleneck_evidence(domain_id, theme_id)
    if evidence is None:
        return DomainResponse(ok=True, data=None, error=None)
    return DomainResponse(ok=True, data=evidence, error=None)


@router.get("/{domain_id}/themes/{theme_id}", response_model=DomainResponse)
def theme_detail(
    domain_id: str,
    theme_id: str,
    stock_limit: int = Query(default=5, ge=0, le=20),
    include_stock_scores: bool = False,
    include_dynamic_score: bool = False,
    include_fact_scores: bool = False,
    review_date: str | None = Query(default=None, min_length=10, max_length=30),
) -> DomainResponse:
    detail_kwargs = {
        "domain_id": domain_id,
        "theme_id": theme_id,
        "stock_limit": stock_limit,
        "include_stock_scores": include_stock_scores,
    }
    if include_dynamic_score:
        detail_kwargs["include_dynamic_score"] = True
    if include_fact_scores:
        detail_kwargs["include_fact_scores"] = True
    if review_date:
        detail_kwargs["review_date"] = review_date
    result = get_theme_detail(**detail_kwargs)
    return DomainResponse(**result)
