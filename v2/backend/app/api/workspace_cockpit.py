"""Workbench Command Center & Personal Watchlist REST API (/api/v2/workspace/*).

Exposes exactly 9 routes (SOP 17 W0 7 routes + SOP 23 O0 2 routes):
- GET  /api/v2/workspace/command-strip
- GET  /api/v2/workspace/market-pulse
- GET  /api/v2/workspace/cross-domain-pulse
- GET  /api/v2/workspace/quant-pulse
- GET  /api/v2/workspace/watchlist
- POST /api/v2/workspace/watchlist
- DELETE /api/v2/workspace/watchlist/{item_id}
- GET  /api/v2/workspace/global-search
- GET  /api/v2/workspace/daily-ritual-status
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Path as FastAPIPath, Query
from pydantic import BaseModel, ConfigDict, Field

from app.workspace_cockpit.catalyst_calendar import (
    create_custom_catalyst_event,
    delete_custom_catalyst_event,
    get_catalyst_calendar,
)

from app.market_cockpit.capital_queries import (
    get_capital_leaders,
    get_capital_overview,
    get_etf_flows,
)
from app.market_cockpit.macro_erp import get_macro_erp_panel
from app.market_cockpit.queries import (
    get_cockpit_status,
    get_instrument_bars,
    get_instrument_catalog,
    get_instrument_intraday,
    get_macro_panel_series,
)
from app.market_cockpit.sentiment_queries import (
    get_lhb_overview,
    get_sentiment_and_ladder,
)
from app.quant_studio.etf_passive_flow import get_market_etf_passive_leaders
from app.stock_research.chip_and_inst import get_market_chip_inst_radars
from app.stock_research.heat_and_cb import get_market_heat_crowding
from app.platform_data.queries.market_pulse import get_market_pulse
from app.workspace.chart_drawings import (
    create_chart_drawing,
    delete_chart_drawing,
    list_chart_drawings,
    update_chart_drawing,
)
from app.workspace.cockpit_service import (
    get_command_strip,
    get_cross_domain_pulse,
    get_quant_pulse,
)
from app.workspace.global_search import (
    get_daily_ritual_status,
    search_global_entities,
)
from app.workspace.watchlist_service import (
    DEFAULT_WATCHLIST_GROUP,
    delete_watchlist_item,
    list_watchlist,
    upsert_watchlist_item,
)

router = APIRouter(prefix="/workspace", tags=["workspace-cockpit"])


class WorkspaceResponse(BaseModel):
    ok: bool
    data: dict[str, Any] | None = None
    error: str | None = None


class WatchlistUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stock_code: str = Field(min_length=1, max_length=24)
    group_name: str = Field(default=DEFAULT_WATCHLIST_GROUP, min_length=1, max_length=40)
    stock_name: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=200)
    pinned: bool | None = None
    sort_order: int | None = Field(default=None, ge=-10000, le=100000)


@router.get("/command-strip", response_model=WorkspaceResponse)
def workspace_command_strip(
    trade_date: str | None = Query(default=None, max_length=10),
) -> WorkspaceResponse:
    try:
        data = get_command_strip(trade_date=trade_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/market-pulse", response_model=WorkspaceResponse)
def workspace_market_pulse(
    trade_date: str | None = Query(default=None, max_length=10),
) -> WorkspaceResponse:
    try:
        data = get_market_pulse(trade_date=trade_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cross-domain-pulse", response_model=WorkspaceResponse)
def workspace_cross_domain_pulse(
    trade_date: str | None = Query(default=None, max_length=10),
) -> WorkspaceResponse:
    try:
        data = get_cross_domain_pulse(trade_date=trade_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/quant-pulse", response_model=WorkspaceResponse)
def workspace_quant_pulse(
    trade_date: str | None = Query(default=None, max_length=10),
) -> WorkspaceResponse:
    try:
        data = get_quant_pulse(trade_date=trade_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/watchlist", response_model=WorkspaceResponse)
def workspace_watchlist(
    group_name: str | None = Query(default=None, max_length=40),
    trade_date: str | None = Query(default=None, max_length=10),
) -> WorkspaceResponse:
    try:
        data = list_watchlist(group_name=group_name, trade_date=trade_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.post("/watchlist", response_model=WorkspaceResponse)
def workspace_watchlist_upsert(body: WatchlistUpsertRequest) -> WorkspaceResponse:
    try:
        data = upsert_watchlist_item(
            stock_code=body.stock_code,
            group_name=body.group_name,
            stock_name=body.stock_name,
            note=body.note,
            pinned=body.pinned,
            sort_order=body.sort_order,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.delete("/watchlist/{item_id}", response_model=WorkspaceResponse)
def workspace_watchlist_delete(item_id: str) -> WorkspaceResponse:
    try:
        data = delete_watchlist_item(item_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/global-search", response_model=WorkspaceResponse)
def workspace_global_search(
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=20, ge=1, le=100),
) -> WorkspaceResponse:
    try:
        data = search_global_entities(q, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/daily-ritual-status", response_model=WorkspaceResponse)
def workspace_daily_ritual_status(
    trade_date: str | None = Query(default=None, max_length=10),
) -> WorkspaceResponse:
    try:
        data = get_daily_ritual_status(trade_date=trade_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/status", response_model=WorkspaceResponse)
def workspace_cockpit_status() -> WorkspaceResponse:
    return WorkspaceResponse(ok=True, data=get_cockpit_status(), error=None)


@router.get("/cockpit/instruments", response_model=WorkspaceResponse)
def workspace_cockpit_instruments(
    q: str | None = Query(default=None, max_length=60),
) -> WorkspaceResponse:
    return WorkspaceResponse(ok=True, data=get_instrument_catalog(q=q), error=None)


@router.get("/cockpit/bars", response_model=WorkspaceResponse)
def workspace_cockpit_bars(
    symbol: str = Query(default="000001.XSHG", max_length=24),
    period: str = Query(default="1d", max_length=4),
    start_date: str | None = Query(default=None, max_length=10),
    end_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=240, ge=20, le=4000),
    asset_type: str = Query(default="auto", max_length=12),
    overlay: str | None = Query(default=None, max_length=40),
    adjust: str = Query(default="qfq", max_length=8),
    include_flow: bool = Query(default=False),
) -> WorkspaceResponse:
    try:
        data = get_instrument_bars(
            symbol=symbol,
            period=period,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            asset_type=asset_type,
            overlay=overlay,
            adjust=adjust,
            include_flow=include_flow,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/intraday", response_model=WorkspaceResponse)
def workspace_cockpit_intraday(
    symbol: str = Query(default="000001.XSHG", max_length=24),
    trade_date: str | None = Query(default=None, max_length=10),
    start_date: str | None = Query(default=None, max_length=10),
    end_date: str | None = Query(default=None, max_length=10),
    days: int = Query(default=1, ge=1, le=60),
    freq: str = Query(default="1m", max_length=4),
    asset_type: str = Query(default="auto", max_length=12),
    overlay_symbols: str | None = Query(default=None, max_length=600),
    include_flow: bool = Query(default=False),
) -> WorkspaceResponse:
    try:
        data = get_instrument_intraday(
            symbol=symbol,
            trade_date=trade_date,
            start_date=start_date,
            end_date=end_date,
            days=days,
            freq=freq,
            asset_type=asset_type,
            overlay_symbols=overlay_symbols,
            include_flow=include_flow,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/macro-series", response_model=WorkspaceResponse)
def workspace_cockpit_macro_series(
    end_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=120, ge=1, le=1500),
) -> WorkspaceResponse:
    try:
        data = get_macro_panel_series(end_date=end_date, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/macro-erp", response_model=WorkspaceResponse)
def workspace_cockpit_macro_erp(
    trade_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=250, ge=5, le=2500),
) -> WorkspaceResponse:
    try:
        data = get_macro_erp_panel(trade_date=trade_date, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/capital-overview", response_model=WorkspaceResponse)
def workspace_cockpit_capital_overview(
    trade_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=60, ge=5, le=500),
) -> WorkspaceResponse:
    try:
        data = get_capital_overview(trade_date=trade_date, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/etf-flows", response_model=WorkspaceResponse)
def workspace_cockpit_etf_flows(
    trade_date: str | None = Query(default=None, max_length=10),
    category: str = Query(default="all", max_length=20),
    sort: str = Query(default="inflow", max_length=16),
    limit: int = Query(default=25, ge=5, le=100),
) -> WorkspaceResponse:
    try:
        data = get_etf_flows(trade_date=trade_date, category=category, sort=sort, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/leaders", response_model=WorkspaceResponse)
def workspace_cockpit_leaders(
    trade_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=15, ge=5, le=50),
) -> WorkspaceResponse:
    try:
        data = get_capital_leaders(trade_date=trade_date, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/sentiment-ladder", response_model=WorkspaceResponse)
def workspace_cockpit_sentiment_ladder(
    trade_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=45, ge=10, le=250),
) -> WorkspaceResponse:
    try:
        data = get_sentiment_and_ladder(trade_date=trade_date, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/lhb", response_model=WorkspaceResponse)
def workspace_cockpit_lhb(
    trade_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=30, ge=5, le=100),
    branch_q: str | None = Query(default=None, max_length=60),
) -> WorkspaceResponse:
    try:
        data = get_lhb_overview(trade_date=trade_date, limit=limit, branch_q=branch_q)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/chip-inst-radars", response_model=WorkspaceResponse)
def workspace_cockpit_chip_inst_radars(
    trade_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=30, ge=5, le=100),
) -> WorkspaceResponse:
    try:
        data = get_market_chip_inst_radars(trade_date=trade_date, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/etf-passive-leaders", response_model=WorkspaceResponse)
def workspace_cockpit_etf_passive_leaders(
    trade_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=20, ge=5, le=100),
) -> WorkspaceResponse:
    try:
        data = get_market_etf_passive_leaders(trade_date=trade_date, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.get("/cockpit/heat-crowding", response_model=WorkspaceResponse)
def workspace_cockpit_heat_crowding(
    trade_date: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=100, ge=10, le=200),
) -> WorkspaceResponse:
    try:
        data = get_market_heat_crowding(trade_date=trade_date, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


class CustomCatalystCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_date: str = Field(min_length=8, max_length=10)
    title: str = Field(min_length=1, max_length=200)
    category: str = Field(default="custom", max_length=32)
    symbol: str | None = Field(default=None, max_length=20)
    domain_id: str | None = Field(default=None, max_length=100)
    importance: str = Field(default="normal", max_length=16)
    note: str = Field(default="", max_length=500)


@router.get("/catalyst-calendar", response_model=WorkspaceResponse)
def workspace_catalyst_calendar(
    scope: str = Query(default="all", max_length=20),
    domain_id: str | None = Query(default=None, max_length=100),
    symbol: str | None = Query(default=None, max_length=20),
    days_ahead: int = Query(default=30, ge=7, le=90),
    as_of_date: str | None = Query(default=None, max_length=10),
) -> WorkspaceResponse:
    """Read-only 30-day catalyst calendar aggregating QDC Parquet & custom events (0 LLM)."""
    try:
        data = get_catalyst_calendar(
            scope=scope,
            domain_id=domain_id,
            symbol=symbol,
            days_ahead=days_ahead,
            as_of_date=as_of_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.post("/catalyst-calendar/custom", response_model=WorkspaceResponse)
def workspace_catalyst_calendar_create(payload: CustomCatalystCreateRequest) -> WorkspaceResponse:
    """Create a user-defined catalyst event (conference/survey/product launch) in serendipity_app.sqlite."""
    try:
        data = create_custom_catalyst_event(
            event_date=payload.event_date,
            title=payload.title,
            category=payload.category,
            symbol=payload.symbol,
            domain_id=payload.domain_id,
            importance=payload.importance,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.delete("/catalyst-calendar/custom/{event_id}", response_model=WorkspaceResponse)
def workspace_catalyst_calendar_delete(
    event_id: int = FastAPIPath(ge=1),
) -> WorkspaceResponse:
    """Delete a user-defined catalyst event by event_id."""
    try:
        data = delete_custom_catalyst_event(event_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


class ChartDrawingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(min_length=1, max_length=24)
    period: str = Field(default="1d", max_length=8)
    drawing_type: str = Field(min_length=1, max_length=16)
    label: str = Field(default="", max_length=120)
    color: str = Field(default="#f59e0b", max_length=32)
    line_style: str = Field(default="solid", max_length=16)
    points: list[dict[str, Any]] = Field(min_length=1, max_length=16)
    visible: bool = Field(default=True)


class ChartDrawingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: str | None = Field(default=None, max_length=8)
    label: str | None = Field(default=None, max_length=120)
    color: str | None = Field(default=None, max_length=32)
    line_style: str | None = Field(default=None, max_length=16)
    points: list[dict[str, Any]] | None = Field(default=None, min_length=1, max_length=16)
    visible: bool | None = Field(default=None)


@router.get("/chart-drawings", response_model=WorkspaceResponse)
def workspace_chart_drawings_list(
    symbol: str = Query(..., min_length=1, max_length=24),
    period: str | None = Query(default=None, max_length=8),
) -> WorkspaceResponse:
    """Read-only list of saved personal chart drawings for a symbol (0 LLM, 0 writes)."""
    try:
        data = list_chart_drawings(symbol, period=period)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.post("/chart-drawings", response_model=WorkspaceResponse)
def workspace_chart_drawings_create(payload: ChartDrawingCreateRequest) -> WorkspaceResponse:
    """Create a saved personal chart drawing in user_chart_drawing_v1."""
    try:
        data = create_chart_drawing(
            payload.symbol,
            period=payload.period,
            drawing_type=payload.drawing_type,
            label=payload.label,
            color=payload.color,
            line_style=payload.line_style,
            points=payload.points,
            visible=payload.visible,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.put("/chart-drawings/{drawing_id}", response_model=WorkspaceResponse)
def workspace_chart_drawings_update(
    payload: ChartDrawingUpdateRequest,
    drawing_id: int = FastAPIPath(ge=1),
) -> WorkspaceResponse:
    """Update a saved personal chart drawing by drawing_id."""
    try:
        data = update_chart_drawing(
            drawing_id,
            period=payload.period,
            label=payload.label,
            color=payload.color,
            line_style=payload.line_style,
            points=payload.points,
            visible=payload.visible,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)


@router.delete("/chart-drawings/{drawing_id}", response_model=WorkspaceResponse)
def workspace_chart_drawings_delete(
    drawing_id: int = FastAPIPath(ge=1),
) -> WorkspaceResponse:
    """Delete a saved personal chart drawing by drawing_id."""
    try:
        data = delete_chart_drawing(drawing_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return WorkspaceResponse(ok=True, data=data, error=None)
