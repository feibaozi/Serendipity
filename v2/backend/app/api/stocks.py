from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.data_history.stock_basic import search_stock_basic_records
from app.db.connection import get_market_db_path
from app.stock_research.chart_overlays import get_stock_chart_overlays
from app.stock_research.chip_and_inst import get_stock_chip_and_inst_intel
from app.stock_research.compare_presets import (
    create_compare_preset,
    delete_compare_preset,
    list_compare_presets,
    update_compare_preset,
)
from app.stock_research.fundamentals_deep import get_stock_fundamentals_deep
from app.stock_research.peer_comps import get_stock_peer_comps
from app.stock_research.stock_compare import compare_stocks
from app.stock_research.universal_compare import get_compare_catalog, resolve_compare_group
from app.quant_studio.etf_passive_flow import get_stock_etf_passive_flow
from app.stock_research.graph_exposure import get_stock_graph_exposure
from app.stock_research.heat_and_cb import get_stock_heat_and_cb
from app.stock_research.profile import build_stock_profile
from app.stock_research.evaluation import evaluate_stock
from app.stock_research.qdc_intel import get_stock_qdc_intel
from app.data_sources.router import get_stock_daily


class StockProfileResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


class StockSearchResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


class PeerCompsRequest(BaseModel):
    symbols: list[str] | None = Field(default=None, max_length=60)
    domain_id: str | None = Field(default=None, max_length=100)
    node_id: str | None = Field(default=None, max_length=120)
    board_code: str | None = Field(default=None, max_length=40)
    as_of_date: str | None = Field(default=None, max_length=10)
    qdc_root: str | None = Field(default=None, max_length=300)


class StockCompareRequest(BaseModel):
    symbols: list[str | dict[str, Any]] = Field(min_length=1)
    window_days: int = Field(default=60)
    preset_window: str | None = Field(default=None, max_length=16)
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    freq: str = Field(default="1d", max_length=8)
    intraday_date: str | None = Field(default=None, max_length=10)
    intraday_days: int = Field(default=1, ge=1, le=20)
    benchmark: str = Field(default="000300.XSHG")
    adjust: str = Field(default="qfq")
    as_of_date: str | None = Field(default=None, max_length=10)
    metrics: list[str] | None = Field(default=None)
    include_radar: bool = Field(default=True)
    qdc_root: str | None = Field(default=None, max_length=300)


class CompareResolveGroupRequest(BaseModel):
    source_type: str = Field(..., min_length=1, max_length=32)
    pack_id: str | None = Field(default=None, max_length=64)
    group_name: str | None = Field(default=None, max_length=64)
    domain_id: str | None = Field(default=None, max_length=100)
    node_id: str | None = Field(default=None, max_length=120)
    board_code: str | None = Field(default=None, max_length=40)
    as_of_date: str | None = Field(default=None, max_length=10)
    limit: int = Field(default=60, ge=1, le=200)


class ComparePresetCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=400)
    symbols: list[str | dict[str, Any]] = Field(min_length=1, max_length=200)
    metrics: list[str] = Field(default_factory=list, max_length=100)
    config: dict[str, Any] = Field(default_factory=dict)


class ComparePresetUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=400)
    symbols: list[str | dict[str, Any]] | None = Field(default=None, min_length=1, max_length=200)
    metrics: list[str] | None = Field(default=None, max_length=100)
    config: dict[str, Any] | None = Field(default=None)


router = APIRouter(prefix="/stocks", tags=["stocks"])


def evaluation_daily_reader():
    return None


@router.get("/{symbol}/evaluation", response_model=StockProfileResponse)
def stock_evaluation(
    symbol: str,
    as_of: str | None = Query(default=None),
    universe_snapshot_id: str | None = Query(default=None),
    domain_id: str | None = Query(default=None),
    chain_node_id: str | None = Query(default=None),
    lookback_days: int = Query(default=180, ge=30, le=1000),
    published_daily_reader=Depends(evaluation_daily_reader),
) -> StockProfileResponse:
    try:
        result = evaluate_stock(
            symbol,
            as_of=as_of or datetime.now(timezone.utc).isoformat(),
            universe_snapshot_id=universe_snapshot_id,
            domain_id=domain_id,
            chain_node_id=chain_node_id,
            lookback_days=lookback_days,
            published_daily_reader=published_daily_reader,
        )
    except (ValueError, FileNotFoundError) as exc:
        return StockProfileResponse(ok=False, error=str(exc))
    return StockProfileResponse(**result)


@router.get("/search", response_model=StockSearchResponse)
def search_stocks(
    query: str = Query(..., min_length=1, max_length=50),
    limit: int = Query(default=12, ge=1, le=50),
) -> StockSearchResponse:
    if get_market_db_path(configured_only=True) is not None:
        from app.platform_data.query_facade import search_instruments

        items = search_instruments(query, limit=limit)
        return StockSearchResponse(ok=True, data={"items": items, "count": len(items)}, error=None)
    items = search_stock_basic_records(query, limit=limit)
    return StockSearchResponse(ok=True, data={"items": items, "count": len(items)}, error=None)


def profile_daily_reader():
    return get_stock_daily


@router.get("/{symbol}/profile", response_model=StockProfileResponse)
def stock_profile(
    symbol: str,
    lookback_days: int = Query(default=180, ge=30, le=1000),
    daily_reader=Depends(profile_daily_reader),
) -> StockProfileResponse:
    if get_market_db_path(configured_only=True) is not None and daily_reader is get_stock_daily:
        try:
            evaluated = evaluate_stock(
                symbol,
                as_of=datetime.now(timezone.utc).isoformat(),
                universe_snapshot_id=None,
                lookback_days=lookback_days,
            )
            if not evaluated.get("ok"):
                return StockProfileResponse(**evaluated)
            return StockProfileResponse(ok=True, data=(evaluated.get("data") or {}).get("profile"), error=None)
        except (ValueError, FileNotFoundError) as exc:
            return StockProfileResponse(ok=False, error=str(exc))
    result = build_stock_profile(symbol=symbol, lookback_days=lookback_days, daily_reader=daily_reader)
    return StockProfileResponse(**result)


@router.get("/{symbol}/qdc-intel", response_model=StockProfileResponse)
def stock_qdc_intel(
    symbol: str,
    qdc_root: str | None = Query(default=None, max_length=300),
) -> StockProfileResponse:
    """Read-only 4-dimensional QDC stock deep intelligence (0 LLM, ADR-05 compliant)."""
    try:
        data = get_stock_qdc_intel(symbol, qdc_root=qdc_root)
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.get("/{symbol}/graph-exposure", response_model=StockProfileResponse)
def stock_graph_exposure(symbol: str) -> StockProfileResponse:
    """Read-only M2 chain purity exposures and rev=4 1-hop relation neighbors (0 LLM)."""
    try:
        data = get_stock_graph_exposure(symbol)
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.get("/{symbol}/chip-inst-intel", response_model=StockProfileResponse)
def stock_chip_inst_intel(
    symbol: str,
    as_of_date: str | None = Query(default=None, max_length=10),
    qdc_root: str | None = Query(default=None, max_length=300),
) -> StockProfileResponse:
    """Read-only PIT chip supply risk clearance & institutional dark-line intelligence (0 LLM)."""
    try:
        data = get_stock_chip_and_inst_intel(symbol, as_of_date=as_of_date, qdc_root=qdc_root)
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.get("/{symbol}/etf-passive-flow", response_model=StockProfileResponse)
def stock_etf_passive_flow(
    symbol: str,
    trade_date: str | None = Query(default=None, max_length=10),
    top_n: int = Query(default=15, ge=1, le=50),
    qdc_root: str | None = Query(default=None, max_length=300),
) -> StockProfileResponse:
    """Read-only live DuckDB ETF PCF passive capital flow breakdown (0 LLM)."""
    try:
        data = get_stock_etf_passive_flow(symbol, trade_date=trade_date, top_n=top_n, qdc_root=qdc_root)
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.get("/{symbol}/heat-and-cb", response_model=StockProfileResponse)
def stock_heat_and_cb(
    symbol: str,
    trade_date: str | None = Query(default=None, max_length=10),
    cb_symbol: str | None = Query(default=None, max_length=20),
    qdc_root: str | None = Query(default=None, max_length=300),
) -> StockProfileResponse:
    """Read-only stock Eastmoney logic keywords and CB 1m T+0 lead-lag analysis (0 LLM)."""
    try:
        data = get_stock_heat_and_cb(symbol, trade_date=trade_date, cb_symbol=cb_symbol, qdc_root=qdc_root)
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.get("/{symbol}/chart-overlays", response_model=StockProfileResponse)
def stock_chart_overlays(
    symbol: str,
    start_date: str | None = Query(default=None, max_length=10),
    end_date: str | None = Query(default=None, max_length=10),
    as_of_date: str | None = Query(default=None, max_length=10),
    include_etf_flow: bool = Query(default=False),
    qdc_root: str | None = Query(default=None, max_length=300),
) -> StockProfileResponse:
    """Read-only Pro Charting price anchors (3Y PE median & thesis) + PIT multi-source events (0 LLM)."""
    try:
        data = get_stock_chart_overlays(
            symbol,
            start_date=start_date,
            end_date=end_date,
            as_of_date=as_of_date,
            include_etf_flow=include_etf_flow,
            qdc_root=qdc_root,
        )
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.get("/{symbol}/fundamentals-deep", response_model=StockProfileResponse)
def stock_fundamentals_deep(
    symbol: str,
    years: int = Query(default=5, ge=1, le=10),
    quarters: int = Query(default=12, ge=4, le=20),
    as_of_date: str | None = Query(default=None, max_length=10),
    qdc_root: str | None = Query(default=None, max_length=300),
) -> StockProfileResponse:
    """Read-only 3-5Y PE/PB/PS valuation percentile bands, 8-12Q financial trends & revenue structure (0 LLM)."""
    try:
        data = get_stock_fundamentals_deep(
            symbol,
            years=years,
            quarters=quarters,
            as_of_date=as_of_date,
            qdc_root=qdc_root,
        )
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.post("/peer-comps", response_model=StockProfileResponse)
def stock_peer_comps(payload: PeerCompsRequest) -> StockProfileResponse:
    """Read-only batch Peer Comps Matrix by symbols, domain node (M2 purity), or Eastmoney board (0 LLM)."""
    try:
        data = get_stock_peer_comps(
            symbols=payload.symbols,
            domain_id=payload.domain_id,
            node_id=payload.node_id,
            board_code=payload.board_code,
            as_of_date=payload.as_of_date,
            qdc_root=payload.qdc_root,
        )
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.get("/compare/catalog", response_model=StockProfileResponse)
def stock_compare_catalog() -> StockProfileResponse:
    """Return authoritative 7-module compare metric catalog, 4 builtin presets & index packs (0 LLM)."""
    return StockProfileResponse(ok=True, data=get_compare_catalog(), error=None)


@router.post("/compare/resolve-group", response_model=StockProfileResponse)
def stock_compare_resolve_group(payload: CompareResolveGroupRequest) -> StockProfileResponse:
    """Read-only batch symbol resolver for watchlist groups, domain nodes, boards & index packs (0 LLM)."""
    try:
        data = resolve_compare_group(
            payload.source_type,
            pack_id=payload.pack_id,
            group_name=payload.group_name,
            domain_id=payload.domain_id,
            node_id=payload.node_id,
            board_code=payload.board_code,
            as_of_date=payload.as_of_date,
            limit=payload.limit,
        )
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.get("/compare/presets", response_model=StockProfileResponse)
def stock_compare_presets_list() -> StockProfileResponse:
    """List saved personal multi-asset compare presets (read-only, 0 LLM)."""
    try:
        data = list_compare_presets()
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.post("/compare/presets", response_model=StockProfileResponse)
def stock_compare_presets_create(payload: ComparePresetCreateRequest) -> StockProfileResponse:
    """Save a personal multi-asset compare preset into user_compare_preset_v1."""
    try:
        data = create_compare_preset(
            payload.name,
            description=payload.description,
            symbols=payload.symbols,
            metrics=payload.metrics,
            config=payload.config,
        )
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.put("/compare/presets/{preset_id}", response_model=StockProfileResponse)
def stock_compare_presets_update(preset_id: int, payload: ComparePresetUpdateRequest) -> StockProfileResponse:
    """Update a saved personal compare preset by preset_id."""
    try:
        data = update_compare_preset(
            preset_id,
            name=payload.name,
            description=payload.description,
            symbols=payload.symbols,
            metrics=payload.metrics,
            config=payload.config,
        )
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.delete("/compare/presets/{preset_id}", response_model=StockProfileResponse)
def stock_compare_presets_delete(preset_id: int) -> StockProfileResponse:
    """Delete a saved personal compare preset by preset_id."""
    try:
        data = delete_compare_preset(preset_id)
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)


@router.post("/compare", response_model=StockProfileResponse)
def stock_compare(payload: StockCompareRequest) -> StockProfileResponse:
    """Read-only universal multi-asset compare (unlimited stocks/indices/ETFs, 1m-1M K-lines & multi-day intraday, 7-module metrics, 0 LLM)."""
    try:
        data = compare_stocks(
            payload.symbols,
            window_days=payload.window_days,
            preset_window=payload.preset_window,
            start_date=payload.start_date,
            end_date=payload.end_date,
            freq=payload.freq,
            intraday_date=payload.intraday_date,
            intraday_days=payload.intraday_days,
            benchmark=payload.benchmark,
            adjust=payload.adjust,
            as_of_date=payload.as_of_date,
            metrics=payload.metrics,
            include_radar=payload.include_radar,
            qdc_root=payload.qdc_root,
        )
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)
