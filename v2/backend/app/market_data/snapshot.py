from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable

from app.data_sources.router import get_market_breadth, get_realtime_quote, get_sector_daily

RouteFn = Callable[..., dict[str, Any]]


_FIELD_CANDIDATES = {
    "sector_name": ["sector_name", "板块", "板块名称", "名称", "name", "f14"],
    "sector_code": ["sector_code", "代码", "板块代码", "f12", "code"],
    "pct_change": ["pct_change", "涨跌幅", "涨幅", "changepercent", "f3"],
    "amount": ["amount", "成交额", "总成交额", "f6"],
    "stock_code": ["stock_code", "代码", "symbol", "ts_code", "f12"],
    "stock_name": ["stock_name", "名称", "股票名称", "股票简称", "name", "f14"],
    "price": ["price", "最新价", "当前价", "close", "f2"],
    "up_count": ["up_count", "上涨家数"],
    "down_count": ["down_count", "下跌家数"],
    "limit_up_count": ["limit_up_count", "涨停家数", "涨停统计"],
    "limit_down_count": ["limit_down_count", "跌停家数"],
    "broken_board_count": ["broken_board_count", "炸板家数", "炸板数", "炸板"],
    "total_stock_count": ["total_stock_count", "股票总数", "股票家数", "总家数"],
}


def _pick(row: dict[str, Any], normalized_key: str, default: Any = None) -> Any:
    for key in _FIELD_CANDIDATES.get(normalized_key, [normalized_key]):
        if key in row and row.get(key) not in (None, ""):
            return row.get(key)
    return default


def _to_float(value: Any) -> float | None:
    try:
        if value in (None, "", "-"):
            return None
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    number = _to_float(value)
    return int(number) if number is not None else None


def _source_meta(result: dict[str, Any], label: str) -> dict[str, Any]:
    data = result.get("data") or {}
    source = data.get("source") or {}
    return {
        "label": label,
        "ok": bool(result.get("ok")),
        "source_id": source.get("source_id"),
        "sector_source_id": data.get("sector_source_id"),
        "latest_date": source.get("latest_date"),
        "source_score": source.get("source_score"),
        "is_fallback": bool(source.get("is_fallback")),
        "quality_flags": data.get("quality_flags") or [],
        "error": result.get("error"),
    }


def _normalize_breadth(result: dict[str, Any]) -> dict[str, Any]:
    data = result.get("data") or {}
    records = data.get("records") or []
    row = records[0] if records else {}
    derivation = row.get("derivation")
    if not isinstance(derivation, dict):
        try:
            derivation = json.loads(str(row.get("derivation_json") or "{}"))
        except json.JSONDecodeError:
            derivation = {}
    return {
        "trade_date": _pick(row, "trade_date"),
        "up_count": _to_int(_pick(row, "up_count")),
        "down_count": _to_int(_pick(row, "down_count")),
        "limit_up_count": _to_int(_pick(row, "limit_up_count")),
        "limit_down_count": _to_int(_pick(row, "limit_down_count")),
        "broken_board_count": _to_int(_pick(row, "broken_board_count")),
        "total_stock_count": _to_int(_pick(row, "total_stock_count")),
        "source_row_count": _to_int(_pick(row, "source_row_count")),
        "provider_total_count": _to_int(_pick(row, "provider_total_count")),
        "amount": _to_float(_pick(row, "amount")),
        "amount_unit": _pick(row, "amount_unit"),
        "derivation": derivation,
        "raw_row": row,
    }


def _normalize_sectors(result: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    data = result.get("data") or {}
    rows = data.get("records") or []
    normalized = []
    for row in rows:
        item = {
            "sector_code": _pick(row, "sector_code"),
            "sector_name": _pick(row, "sector_name"),
            "pct_change": _to_float(_pick(row, "pct_change")),
            "amount": _to_float(_pick(row, "amount")),
            "raw_row": row,
        }
        if item["sector_name"]:
            normalized.append(item)
    normalized.sort(key=lambda item: (item.get("pct_change") is not None, item.get("pct_change") or -999), reverse=True)
    return normalized[:limit]


def _normalize_quotes(result: dict[str, Any]) -> list[dict[str, Any]]:
    data = result.get("data") or {}
    rows = data.get("records") or []
    normalized = []
    for row in rows:
        normalized.append(
            {
                "stock_code": _pick(row, "stock_code"),
                "stock_name": _pick(row, "stock_name"),
                "price": _to_float(_pick(row, "price")),
                "pct_change": _to_float(_pick(row, "pct_change")),
                "amount": _to_float(_pick(row, "amount")),
                "raw_row": row,
            }
        )
    return normalized


def _build_qdc_market_snapshot(
    *,
    watch_symbols: list[str],
    sector_limit: int,
    target_date: str | None,
) -> dict[str, Any]:
    from app.data_history.market_breadth import derive_market_breadth_from_qdc
    from app.platform_data.query_facade import (
        get_board_observations,
        get_latest_market_trade_day,
        get_stock_qdc_five_domains,
    )

    trade_day = target_date or get_latest_market_trade_day()
    if not trade_day:
        return {
            "ok": False,
            "data": None,
            "error": "No market trade date available in qdc_market.sqlite",
        }
    breadth = derive_market_breadth_from_qdc(trade_day)
    boards = get_board_observations(trade_day, system="eastmoney")
    sector_leaders = [
        {
            "sector_code": row.get("board_code"),
            "sector_name": row.get("name") or row.get("board_name"),
            "pct_change": row.get("price_pct") if row.get("price_pct") is not None else row.get("directory_pct"),
            "amount": row.get("amount"),
            "raw_row": row,
        }
        for row in sorted(
            boards,
            key=lambda item: (
                (item.get("price_pct") if item.get("price_pct") is not None else item.get("directory_pct")) is not None,
                (item.get("price_pct") if item.get("price_pct") is not None else item.get("directory_pct")) or -999,
            ),
            reverse=True,
        )[:sector_limit]
    ]
    watch_quotes: list[dict[str, Any]] = []
    for sym in watch_symbols:
        try:
            raw = get_stock_qdc_five_domains(sym, trade_day, lookback_days=10)
            inst = raw["instrument"]
            bars = raw["daily_bars"]
            today_bar = bars[-1] if bars else None
            lim = raw["limit_status"]
            watch_quotes.append(
                {
                    "stock_code": inst["code6"],
                    "stock_name": inst.get("name"),
                    "price": today_bar["close"] if today_bar else None,
                    "pct_change": lim.get("pct_chg") if lim else None,
                    "amount": today_bar["amount_yuan"] if today_bar else None,
                    "raw_row": {
                        "instrument_id": inst["instrument_id"],
                        "trade_day": today_bar["trade_day"] if today_bar else trade_day,
                    },
                }
            )
        except Exception:
            continue

    source_summary = [
        {
            "label": "market_breadth",
            "ok": breadth is not None,
            "source_id": "qdc/qdc_market.sqlite",
            "sector_source_id": "eastmoney",
            "latest_date": trade_day,
            "source_score": 100.0 if breadth else None,
            "is_fallback": False,
            "quality_flags": [],
            "error": None if breadth else "qdc_breadth_unavailable",
        },
        {
            "label": "sector_daily",
            "ok": bool(sector_leaders),
            "source_id": "qdc/qdc_market.sqlite",
            "sector_source_id": "eastmoney",
            "latest_date": trade_day,
            "source_score": 100.0 if sector_leaders else None,
            "is_fallback": False,
            "quality_flags": [],
            "error": None if sector_leaders else "qdc_board_observations_unavailable",
        },
        {
            "label": "realtime_quote",
            "ok": bool(watch_quotes),
            "source_id": "qdc/qdc_market.sqlite",
            "sector_source_id": "eastmoney",
            "latest_date": trade_day,
            "source_score": 100.0 if watch_quotes else None,
            "is_fallback": False,
            "quality_flags": [],
            "error": None if watch_quotes else "qdc_watch_quotes_unavailable",
        },
    ]
    return {
        "ok": True,
        "data": {
            "snapshot_at": f"{trade_day}T23:59:59+08:00",
            "status": "passed",
            "market_breadth": breadth,
            "sector_leaders": sector_leaders,
            "watch_quotes": watch_quotes,
            "sector_source_id": "eastmoney",
            "source_summary": source_summary,
            "quality_flags": [],
        },
        "error": None,
    }


def build_market_snapshot(
    symbols: list[str] | None = None,
    sector_limit: int = 20,
    quote_limit: int = 50,
    trade_date: str | None = None,
    sector_source_id: str | None = None,
    market_breadth_reader: RouteFn = get_market_breadth,
    sector_reader: RouteFn = get_sector_daily,
    quote_reader: RouteFn = get_realtime_quote,
) -> dict[str, Any]:
    watch_symbols = symbols or ["000001", "600519", "300750"]
    target_date = str(trade_date or "").strip()[:10] or None
    from app.db.connection import get_market_db_path

    if (
        get_market_db_path(configured_only=True) is not None
        and market_breadth_reader is get_market_breadth
        and sector_reader is get_sector_daily
        and quote_reader is get_realtime_quote
    ):
        return _build_qdc_market_snapshot(
            watch_symbols=watch_symbols,
            sector_limit=sector_limit,
            target_date=target_date,
        )
    if target_date:
        breadth_result = market_breadth_reader(limit=1, trade_date=target_date)
        sector_kwargs = {"limit": max(1, min(sector_limit, 200)), "trade_date": target_date}
        if sector_source_id is not None:
            sector_kwargs["sector_source_id"] = sector_source_id
        sector_result = sector_reader(**sector_kwargs)
        quote_result = {
            "ok": True,
            "data": {
                "source": {
                    "source_id": "v2/historical_quote_unavailable",
                    "latest_date": target_date,
                    "source_score": None,
                    "is_fallback": False,
                },
                "records": [],
                "quality_flags": ["historical_quote_unavailable"],
            },
            "error": None,
        }
    else:
        breadth_result = market_breadth_reader(limit=1)
        sector_kwargs = {"limit": max(1, min(sector_limit, 200))}
        if sector_source_id is not None:
            sector_kwargs["sector_source_id"] = sector_source_id
        sector_result = sector_reader(**sector_kwargs)
        quote_result = quote_reader(symbols=watch_symbols, limit=max(1, min(quote_limit, 200)))

    source_summary = [
        _source_meta(breadth_result, "market_breadth"),
        _source_meta(sector_result, "sector_daily"),
        _source_meta(quote_result, "realtime_quote"),
    ]
    failed_sources = [item for item in source_summary if not item["ok"]]
    quality_flags: list[str] = []
    for item in source_summary:
        for flag in item.get("quality_flags") or []:
            if flag not in quality_flags:
                quality_flags.append(flag)
    if failed_sources:
        quality_flags.append("partial_snapshot")

    quality_flags = list(dict.fromkeys(quality_flags))
    return {
        "ok": len(failed_sources) < len(source_summary),
        "data": {
            "snapshot_at": f"{target_date}T23:59:59+08:00" if target_date else datetime.now(timezone.utc).isoformat(),
            "status": "degraded" if failed_sources else "passed",
            "market_breadth": _normalize_breadth(breadth_result) if breadth_result.get("ok") else None,
            "sector_leaders": _normalize_sectors(sector_result, sector_limit) if sector_result.get("ok") else [],
            "watch_quotes": _normalize_quotes(quote_result) if quote_result.get("ok") else [],
            "sector_source_id": sector_source_id,
            "source_summary": source_summary,
            "quality_flags": quality_flags,
        },
        "error": None if len(failed_sources) < len(source_summary) else "All market snapshot sources failed",
    }
