from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.data_history.stock_basic import search_stock_basic_records
from app.db.connection import get_market_db_path
from app.stock_research.chip_and_inst import get_stock_chip_and_inst_intel
from app.stock_research.fundamentals_deep import get_stock_fundamentals_deep
from app.stock_research.peer_comps import get_stock_peer_comps
from app.stock_research.stock_compare import compare_stocks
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
    symbols: list[str] = Field(min_length=2, max_length=4)
    window_days: int = Field(default=60)
    benchmark: str = Field(default="000300.XSHG")
    adjust: str = Field(default="hfq")
    as_of_date: str | None = Field(default=None, max_length=10)
    qdc_root: str | None = Field(default=None, max_length=300)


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


@router.post("/compare", response_model=StockProfileResponse)
def stock_compare(payload: StockCompareRequest) -> StockProfileResponse:
    """Read-only 2-4 stock aligned NAV, excess return, CYQ chip summary & 6D radar compare (0 LLM)."""
    try:
        data = compare_stocks(
            payload.symbols,
            window_days=payload.window_days,
            benchmark=payload.benchmark,
            adjust=payload.adjust,
            as_of_date=payload.as_of_date,
            qdc_root=payload.qdc_root,
        )
    except ValueError as exc:
        return StockProfileResponse(ok=False, data=None, error=str(exc))
    return StockProfileResponse(ok=True, data=data, error=None)
