from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.data_sources.router import (
    get_financial,
    get_market_breadth,
    get_realtime_quote,
    get_sector_daily,
    get_stock_basic,
    get_stock_daily,
)
from app.market_universe.sector_source_contract import DEFAULT_SECTOR_SOURCE_ID


class RoutedDataResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


router = APIRouter(prefix="/data-router", tags=["data-router"])


@router.get("/stock-basic", response_model=RoutedDataResponse)
def stock_basic(limit: int = Query(default=200, ge=1, le=5000)) -> RoutedDataResponse:
    result = get_stock_basic(limit=limit)
    return RoutedDataResponse(**result)


@router.get("/stock-daily", response_model=RoutedDataResponse)
def stock_daily(
    symbol: str,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
) -> RoutedDataResponse:
    result = get_stock_daily(symbol=symbol, start_date=start_date, end_date=end_date, limit=limit)
    return RoutedDataResponse(**result)


@router.get("/financial", response_model=RoutedDataResponse)
def financial(
    symbol: str,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = Query(default=100, ge=1, le=5000),
) -> RoutedDataResponse:
    result = get_financial(symbol=symbol, start_date=start_date, end_date=end_date, limit=limit)
    return RoutedDataResponse(**result)


@router.get("/realtime-quote", response_model=RoutedDataResponse)
def realtime_quote(
    symbols: list[str] = Query(default=["000001", "600519"]),
    limit: int = Query(default=200, ge=1, le=5000),
) -> RoutedDataResponse:
    result = get_realtime_quote(symbols=symbols, limit=limit)
    return RoutedDataResponse(**result)


@router.get("/sector-daily", response_model=RoutedDataResponse)
def sector_daily(
    trade_date: str | None = None,
    sector_source_id: str = Query(default=DEFAULT_SECTOR_SOURCE_ID, pattern="^choice/sector$"),
    limit: int = Query(default=200, ge=1, le=5000),
) -> RoutedDataResponse:
    result = get_sector_daily(
        limit=limit,
        trade_date=trade_date,
        sector_source_id=sector_source_id,
    )
    return RoutedDataResponse(**result)


@router.get("/market-breadth", response_model=RoutedDataResponse)
def market_breadth(
    trade_date: str | None = None,
    limit: int = Query(default=200, ge=1, le=5000),
) -> RoutedDataResponse:
    result = get_market_breadth(limit=limit, trade_date=trade_date)
    return RoutedDataResponse(**result)
