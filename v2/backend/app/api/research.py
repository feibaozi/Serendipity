from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.research.daily_brief import build_daily_research_brief
from app.platform_data.board_runtime import configured_published_board_reader
from app.research.daily_brief_comment import load_stored_daily_brief_comment, run_daily_brief_comment
from app.research.quick_create import quick_create_research_event
from app.research.comparison import (
    build_research_comparison,
    build_research_comparison_matrix,
    build_research_domain_comparison,
    build_research_event_comparison,
    build_research_recognition_comparison,
    build_research_stability_summary,
)
from app.research.event_report import load_latest_research_event_report, run_research_event_report, save_research_event_report_feedback
from app.research.event_chain import build_research_event_chain
from app.research.service import (
    build_research_event_explanation,
    build_research_observation_points,
    build_research_similar_cases,
    build_research_review_summary,
    build_research_sample_readiness,
    create_research_event_from_historical_seed,
    create_research_event_from_historical_preview,
    create_research_event_from_theme,
    preview_research_event_from_theme,
    get_research_event,
    list_research_events,
    settle_deferred_research_event,
    STANDARD_RESEARCH_SETTLEMENT_HORIZONS,
)
from app.signals.historical_materialized_replay import replay_historical_materialized_analysis
from app.signals.historical_research_event_linkage import build_historical_research_event_linkage
from app.research.historical_seed import list_historical_seed_candidates


class ResearchResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


class DailyBriefCommentRequest(BaseModel):
    trade_date: str | None = Field(default=None, max_length=10)
    domain_id: str | None = Field(default=None, max_length=120)
    limit: int = Field(default=8, ge=1, le=12)
    confirm_paid_llm: bool = False


class ResearchEventAiReportRequest(BaseModel):
    confirm_paid_llm: bool = False


class QuickCreateResearchEventRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    symbols: list[str] = Field(min_length=1, max_length=50)
    hypothesis_note: str = Field(default="", max_length=2000)
    source_surface: Literal["stock", "backtest", "domain", "manual"] = "manual"
    domain_id: str | None = Field(default=None, max_length=120)
    theme_id: str | None = Field(default=None, max_length=120)
    entry_date: str | None = Field(default=None, max_length=10)
    benchmark_symbol: str | None = Field(default="000300.SH", max_length=40)
    benchmark_name: str | None = Field(default="\u6caa\u6df1300", max_length=60)


class CreateThemeResearchRequest(BaseModel):
    stock_limit: int = Field(default=5, ge=1, le=50)
    weight_mode: str = 'equal'
    event_time: str | None = None
    user_note: str | None = None
    benchmark_symbol: str | None = '000300.SH'
    benchmark_name: str | None = '\u6caa\u6df1300'
    universe_snapshot_id: str | None = Field(default=None, max_length=200)
    horizons: list[int] = Field(default_factory=lambda: [1, 5, 10, 20, 60])
    source_context: dict | None = None


class ConfirmHistoricalResearchPreviewRequest(BaseModel):
    start_date: str = Field(min_length=8, max_length=20)
    end_date: str = Field(min_length=8, max_length=20)
    domain_id: str = Field(min_length=1, max_length=120)
    universe_snapshot_id: str = Field(min_length=1, max_length=120)
    preview_id: str = Field(min_length=4, max_length=80)
    mode: str = Field(default='partial', pattern='^(strict|partial)$')
    user_note: str | None = Field(default=None, max_length=1000)
    recognition_mode: str = Field(default='first_signal', pattern='^(first_signal|lagged)$')
    recognition_date: str | None = Field(default=None, max_length=10)


class HistoricalSeedCreateRequest(BaseModel):
    domain_id: str = Field(min_length=1, max_length=120)
    theme_id: str = Field(min_length=1, max_length=120)
    trigger_date: str = Field(min_length=8, max_length=10)
    universe_snapshot_id: str = Field(min_length=1, max_length=200)
    seed_type: str = Field(default='first_valid', pattern='^(first_valid|confirmation|lagged)$')
    stock_limit: int = Field(default=5, ge=1, le=50)
    user_note: str | None = Field(default=None, max_length=1000)


class SettleResearchEventRequest(BaseModel):
    horizons: list[int] = Field(default_factory=lambda: list(STANDARD_RESEARCH_SETTLEMENT_HORIZONS), min_length=3, max_length=3)


class ResearchEventAiReportFeedbackRequest(BaseModel):
    report_id: str = Field(min_length=1, max_length=160)
    rating: str = Field(pattern='^(helpful|needs_revision)$')
    comment: str = Field(default='', max_length=500)


router = APIRouter(prefix='/research', tags=['research'])


@router.get('/sample-readiness', response_model=ResearchResponse)
def research_sample_readiness() -> ResearchResponse:
    return ResearchResponse(**build_research_sample_readiness())


def brief_board_reader():
    reader = configured_published_board_reader()
    return (lambda *, trade_date: reader.observations(trade_date)) if reader else None


@router.get('/daily-brief', response_model=ResearchResponse)
def daily_research_brief(
    trade_date: str | None = Query(default=None),
    domain_id: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=8, ge=1, le=30),
    as_of: str | None = Query(default=None),
    text_as_of: str | None = Query(default=None),
    universe_snapshot_id: str | None = Query(default=None),
    published_board_reader=Depends(brief_board_reader),
) -> ResearchResponse:
    try:
        result = build_daily_research_brief(
            trade_date=trade_date,
            domain_id=domain_id,
            limit=limit,
            as_of=as_of,
            text_as_of=text_as_of,
            universe_snapshot_id=universe_snapshot_id,
            published_board_reader=published_board_reader,
        )
    except ValueError as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(**result)


@router.post('/daily-brief-comment', response_model=ResearchResponse)
def daily_research_brief_comment(request: DailyBriefCommentRequest) -> ResearchResponse:
    if request.confirm_paid_llm is not True:
        raise HTTPException(
            status_code=403,
            detail="Explicit confirm_paid_llm=true is required before triggering paid LLM daily brief comment",
        )
    try:
        result = run_daily_brief_comment(
            trade_date=request.trade_date,
            domain_id=request.domain_id,
            limit=request.limit,
        )
    except ValueError as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(**result)


@router.get('/daily-brief-comment', response_model=ResearchResponse)
def stored_daily_research_brief_comment(
    trade_date: str = Query(..., min_length=8, max_length=10),
    domain_id: str | None = Query(default=None, max_length=120),
) -> ResearchResponse:
    try:
        data = load_stored_daily_brief_comment(trade_date=trade_date, domain_id=domain_id)
    except ValueError as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(ok=True, data=data, error=None)


@router.get('/comparison', response_model=ResearchResponse)
def research_comparison(
    domain_id: str | None = Query(default=None, max_length=120),
    theme_id: str | None = Query(default=None, max_length=120),
    action_label: str | None = Query(default=None, max_length=40),
    snapshot_date: str | None = Query(default=None, max_length=10),
    horizon_days: int = Query(default=5, ge=1, le=20),
    limit: int = Query(default=5000, ge=1, le=20000),
) -> ResearchResponse:
    try:
        result = build_research_comparison(
            domain_id=domain_id,
            theme_id=theme_id,
            action_label=action_label,
            snapshot_date=snapshot_date,
            horizon_days=horizon_days,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(ok=True, data=result, error=None)


@router.get('/domain-comparison', response_model=ResearchResponse)
def research_domain_comparison(
    domain_id: str | None = Query(default=None, max_length=120),
    theme_id: str | None = Query(default=None, max_length=120),
    snapshot_date: str | None = Query(default=None, max_length=10),
    horizon_days: int = Query(default=5, ge=1, le=20),
    limit: int = Query(default=5000, ge=1, le=20000),
) -> ResearchResponse:
    try:
        result = build_research_domain_comparison(
            domain_id=domain_id,
            theme_id=theme_id,
            snapshot_date=snapshot_date,
            horizon_days=horizon_days,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(ok=True, data=result, error=None)


@router.get('/comparison-matrix', response_model=ResearchResponse)
def research_comparison_matrix(
    domain_id: str | None = Query(default=None, max_length=120),
    theme_id: str | None = Query(default=None, max_length=120),
    action_label: str | None = Query(default=None, max_length=40),
    snapshot_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=5000, ge=1, le=20000),
) -> ResearchResponse:
    try:
        result = build_research_comparison_matrix(
            domain_id=domain_id,
            theme_id=theme_id,
            action_label=action_label,
            snapshot_date=snapshot_date,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(ok=True, data=result, error=None)


@router.get('/event-comparison', response_model=ResearchResponse)
def research_event_comparison(
    domain_id: str | None = Query(default=None, max_length=120),
    theme_id: str | None = Query(default=None, max_length=120),
    chain_node_id: str | None = Query(default=None, max_length=160),
    action_label: str | None = Query(default=None, max_length=80),
    recognition_mode: str | None = Query(default=None, max_length=30),
    decision_chain_status: str | None = Query(default=None, max_length=20),
    start_date: str | None = Query(default=None, max_length=10),
    end_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=5000, ge=1, le=20000),
) -> ResearchResponse:
    try:
        result = build_research_event_comparison(
            domain_id=domain_id,
            theme_id=theme_id,
            chain_node_id=chain_node_id,
            action_label=action_label,
            recognition_mode=recognition_mode,
            decision_chain_status=decision_chain_status,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(ok=True, data=result, error=None)


@router.get('/stability-summary', response_model=ResearchResponse)
def research_stability_summary(
    domain_id: str | None = Query(default=None, max_length=120),
    theme_id: str | None = Query(default=None, max_length=120),
    chain_node_id: str | None = Query(default=None, max_length=160),
    action_label: str | None = Query(default=None, max_length=80),
    recognition_mode: str | None = Query(default=None, max_length=30),
    decision_chain_status: str | None = Query(default=None, max_length=20),
    start_date: str | None = Query(default=None, max_length=10),
    end_date: str | None = Query(default=None, max_length=10),
    as_of_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=5000, ge=1, le=20000),
) -> ResearchResponse:
    try:
        result = build_research_stability_summary(
            domain_id=domain_id,
            theme_id=theme_id,
            chain_node_id=chain_node_id,
            action_label=action_label,
            recognition_mode=recognition_mode,
            decision_chain_status=decision_chain_status,
            start_date=start_date,
            end_date=end_date,
            as_of_date=as_of_date,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(ok=True, data=result, error=None)


@router.get('/recognition-comparison', response_model=ResearchResponse)
def research_recognition_comparison(
    domain_id: str | None = Query(default=None, max_length=120),
    theme_id: str | None = Query(default=None, max_length=120),
    snapshot_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=5000, ge=1, le=20000),
) -> ResearchResponse:
    try:
        result = build_research_recognition_comparison(
            domain_id=domain_id,
            theme_id=theme_id,
            snapshot_date=snapshot_date,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(ok=True, data=result, error=None)


@router.get('/events', response_model=ResearchResponse)
def research_events(limit: int = Query(default=20, ge=1, le=100)) -> ResearchResponse:
    return ResearchResponse(**list_research_events(limit=limit))


@router.post('/events/quick-create', response_model=ResearchResponse)
def research_event_quick_create(request: QuickCreateResearchEventRequest) -> ResearchResponse:
    """Zero-LLM quick research hypothesis event creation backed by qdc_market.sqlite."""
    try:
        result = quick_create_research_event(
            title=request.title,
            symbols=request.symbols,
            hypothesis_note=request.hypothesis_note,
            source_surface=request.source_surface,
            domain_id=request.domain_id,
            theme_id=request.theme_id,
            entry_date=request.entry_date,
            benchmark_symbol=request.benchmark_symbol,
            benchmark_name=request.benchmark_name,
        )
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(**result)


@router.post('/events/{research_event_id}/ai-report', response_model=ResearchResponse)
def research_event_ai_report(
    research_event_id: str,
    request: ResearchEventAiReportRequest | None = None,
) -> ResearchResponse:
    if not (request and request.confirm_paid_llm is True):
        raise HTTPException(
            status_code=403,
            detail="Explicit confirm_paid_llm=true is required before triggering paid LLM research event report",
        )
    return ResearchResponse(**run_research_event_report(research_event_id))


@router.get('/events/{research_event_id}/ai-report', response_model=ResearchResponse)
def stored_research_event_ai_report(research_event_id: str) -> ResearchResponse:
    return ResearchResponse(ok=True, data=load_latest_research_event_report(research_event_id), error=None)


@router.post('/events/{research_event_id}/ai-report/feedback', response_model=ResearchResponse)
def research_event_ai_report_feedback(
    research_event_id: str,
    request: ResearchEventAiReportFeedbackRequest,
) -> ResearchResponse:
    return ResearchResponse(**save_research_event_report_feedback(
        research_event_id=research_event_id,
        report_id=request.report_id,
        rating=request.rating,
        comment=request.comment,
    ))


@router.get('/events/{research_event_id}', response_model=ResearchResponse)
def research_event_detail(research_event_id: str) -> ResearchResponse:
    return ResearchResponse(**get_research_event(research_event_id))


@router.get('/events/{research_event_id}/explanation', response_model=ResearchResponse)
def research_event_explanation(research_event_id: str) -> ResearchResponse:
    return ResearchResponse(**build_research_event_explanation(research_event_id))


@router.get('/events/{research_event_id}/chain', response_model=ResearchResponse)
def research_event_chain(research_event_id: str) -> ResearchResponse:
    return ResearchResponse(**build_research_event_chain(research_event_id))


@router.get('/events/{research_event_id}/review-summary', response_model=ResearchResponse)
def research_event_review_summary(research_event_id: str) -> ResearchResponse:
    return ResearchResponse(**build_research_review_summary(research_event_id))


@router.get('/events/{research_event_id}/similar-cases', response_model=ResearchResponse)
def research_event_similar_cases(
    research_event_id: str,
    limit: int = Query(default=5, ge=1, le=20),
    as_of_date: str | None = Query(default=None, max_length=10),
) -> ResearchResponse:
    return ResearchResponse(**build_research_similar_cases(research_event_id, limit=limit, as_of_date=as_of_date))


@router.get('/events/{research_event_id}/observation-points', response_model=ResearchResponse)
def research_event_observation_points(
    research_event_id: str,
    limit: int = Query(default=5, ge=1, le=20),
    as_of_date: str | None = Query(default=None, max_length=10),
) -> ResearchResponse:
    return ResearchResponse(**build_research_observation_points(research_event_id, limit=limit, as_of_date=as_of_date))


@router.post('/theme-push/{domain_id}/{theme_id}', response_model=ResearchResponse)
def create_theme_push_research_event(domain_id: str, theme_id: str, payload: CreateThemeResearchRequest | None = None) -> ResearchResponse:
    request = payload or CreateThemeResearchRequest()
    kwargs = {
        'domain_id': domain_id,
        'theme_id': theme_id,
        'stock_limit': request.stock_limit,
        'weight_mode': request.weight_mode,
        'event_time': request.event_time,
        'user_note': request.user_note,
        'horizons': request.horizons,
        'benchmark_symbol': request.benchmark_symbol,
        'benchmark_name': request.benchmark_name,
        'source_context': request.source_context,
    }
    if request.universe_snapshot_id:
        kwargs['universe_snapshot_id'] = request.universe_snapshot_id
    result = create_research_event_from_theme(**kwargs)
    return ResearchResponse(**result)


@router.post('/theme-push-preview/{domain_id}/{theme_id}', response_model=ResearchResponse)
def preview_theme_push_research_event(domain_id: str, theme_id: str, payload: CreateThemeResearchRequest | None = None) -> ResearchResponse:
    """Return the event date, basket and scope that confirmation will persist."""
    request = payload or CreateThemeResearchRequest()
    result = preview_research_event_from_theme(
        domain_id=domain_id,
        theme_id=theme_id,
        stock_limit=request.stock_limit,
        weight_mode=request.weight_mode,
        event_time=request.event_time,
        benchmark_symbol=request.benchmark_symbol,
        benchmark_name=request.benchmark_name,
        universe_snapshot_id=request.universe_snapshot_id,
        source_context=request.source_context,
    )
    return ResearchResponse(**result)


@router.get('/historical-seeds/candidates', response_model=ResearchResponse)
def historical_seed_candidates(
    domain_id: str = Query(..., min_length=1, max_length=120),
    start_date: str | None = Query(default=None, max_length=10),
    end_date: str | None = Query(default=None, max_length=10),
    universe_snapshot_id: str | None = Query(default=None, max_length=200),
    stock_limit: int = Query(default=5, ge=1, le=50),
    limit: int = Query(default=200, ge=1, le=200),
) -> ResearchResponse:
    try:
        result = list_historical_seed_candidates(
            domain_id=domain_id,
            start_date=start_date,
            end_date=end_date,
            universe_snapshot_id=universe_snapshot_id,
            stock_limit=stock_limit,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(**result)


@router.post('/historical-seeds/create', response_model=ResearchResponse)
def create_historical_seed(request: HistoricalSeedCreateRequest) -> ResearchResponse:
    try:
        result = create_research_event_from_historical_seed(
            domain_id=request.domain_id,
            theme_id=request.theme_id,
            trigger_date=request.trigger_date,
            universe_snapshot_id=request.universe_snapshot_id,
            seed_type=request.seed_type,
            stock_limit=request.stock_limit,
            user_note=request.user_note,
        )
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(**result)


@router.post('/historical-preview/confirm', response_model=ResearchResponse)
def confirm_historical_research_preview(request: ConfirmHistoricalResearchPreviewRequest) -> ResearchResponse:
    try:
        replay = replay_historical_materialized_analysis(
            start_date=request.start_date,
            end_date=request.end_date,
            domain_id=request.domain_id,
            universe_snapshot_id=request.universe_snapshot_id,
            mode=request.mode,
        )
        if not replay.get('formal_materialization_confirmed'):
            return ResearchResponse(
                ok=False,
                data=replay.get('materialization_readiness'),
                error='正式物化覆盖不完整，暂不能确认历史研究事件',
            )
        linkage = build_historical_research_event_linkage(replay, limit=200)
        preview = next(
            (item for item in linkage.get('events') or [] if item.get('preview_id') == request.preview_id),
            None,
        )
        if preview is None:
            return ResearchResponse(ok=False, data=None, error='Historical preview not found in the formally materialized replay')
        kwargs = {'user_note': request.user_note}
        if request.recognition_mode != 'first_signal' or request.recognition_date:
            kwargs.update({
                'recognition_mode': request.recognition_mode,
                'recognition_date': request.recognition_date,
            })
        result = create_research_event_from_historical_preview(preview, **kwargs)
    except (FileNotFoundError, ValueError) as exc:
        return ResearchResponse(ok=False, data=None, error=str(exc))
    return ResearchResponse(**result)


@router.post('/events/{research_event_id}/settle', response_model=ResearchResponse)
def settle_research_event(research_event_id: str, request: SettleResearchEventRequest | None = None) -> ResearchResponse:
    payload = request or SettleResearchEventRequest()
    requested_horizons = sorted({int(item) for item in payload.horizons})
    if requested_horizons != STANDARD_RESEARCH_SETTLEMENT_HORIZONS:
        return ResearchResponse(ok=False, data=None, error='研究事件结算固定使用 T+5、T+10、T+20')
    result = settle_deferred_research_event(research_event_id, horizons=STANDARD_RESEARCH_SETTLEMENT_HORIZONS)
    return ResearchResponse(**result)
