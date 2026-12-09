from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from app.data_history.exceptions import list_confirmed_financial_exemption_cells
from app.data_sources.router import get_financial, get_realtime_quote, get_stock_basic, get_stock_daily, normalize_stock_code, normalize_ts_code

RouteFn = Callable[..., dict[str, Any]]


_FIELD_CANDIDATES = {
    "stock_code": ["stock_code", "ts_code", "symbol", "代码"],
    "stock_symbol": ["stock_symbol", "symbol", "代码"],
    "stock_name": ["stock_name", "name", "名称", "股票简称"],
    "industry": ["industry", "行业"],
    "area": ["area", "地域"],
    "market": ["market", "市场类型"],
    "list_date": ["list_date", "上市日期"],
    "date": ["date", "trade_date", "日期"],
    "close": ["close", "收盘", "最新价"],
    "pct_change": ["pct_change", "pct_chg", "涨跌幅"],
    "amount": ["amount", "成交额"],
    "volume": ["volume", "vol", "成交量"],
    "price": ["price", "最新价", "当前价"],
    "report_period": ["report_period", "end_date", "报告期"],
    "publish_date": ["publish_date", "ann_date", "announce_date", "公告日期"],
    "roe": ["roe", "roe_dt", "净资产收益率"],
    "grossprofit_margin": ["grossprofit_margin", "销售毛利率"],
    "netprofit_margin": ["netprofit_margin", "销售净利率"],
    "debt_to_assets": ["debt_to_assets", "资产负债率"],
    "or_yoy": ["or_yoy", "营业收入同比增长率"],
    "netprofit_yoy": ["netprofit_yoy", "净利润同比增长率"],
}


def _normalise_as_of_date(value: str | None) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError("as_of_date must use YYYY-MM-DD or YYYYMMDD") from exc


def _pick(row: dict[str, Any], key: str, default: Any = None) -> Any:
    for candidate in _FIELD_CANDIDATES.get(key, [key]):
        if candidate in row and row.get(candidate) not in (None, ""):
            return row.get(candidate)
    return default


def _to_float(value: Any) -> float | None:
    try:
        if value in (None, "", "-"):
            return None
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _source_meta(result: dict[str, Any], label: str) -> dict[str, Any]:
    data = result.get("data") or {}
    source = data.get("source") or {}
    return {
        "label": label,
        "ok": bool(result.get("ok")),
        "source_id": source.get("source_id"),
        "latest_date": source.get("latest_date"),
        "source_score": source.get("source_score"),
        "is_fallback": bool(source.get("is_fallback")),
        "quality_flags": data.get("quality_flags") or [],
        "error": result.get("error"),
    }


def _find_identity(symbol: str, basic_result: dict[str, Any]) -> dict[str, Any] | None:
    code = normalize_stock_code(symbol)
    ts_code = normalize_ts_code(symbol)
    records = ((basic_result.get("data") or {}).get("records") or [])
    for row in records:
        row_code = str(_pick(row, "stock_code") or "").upper()
        row_symbol = str(_pick(row, "stock_symbol") or "").upper()
        if row_code == ts_code or row_symbol == code or normalize_stock_code(row_code) == code:
            return {
                "stock_code": ts_code,
                "stock_symbol": code,
                "stock_name": _pick(row, "stock_name"),
                "industry": _pick(row, "industry"),
                "area": _pick(row, "area"),
                "market": _pick(row, "market"),
                "list_date": _pick(row, "list_date"),
                "raw_row": row,
            }
    return None


def _normalize_daily(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized = []
    for row in rows:
        normalized.append(
            {
                "date": str(_pick(row, "date") or ""),
                "close": _to_float(_pick(row, "close")),
                "pct_change": _to_float(_pick(row, "pct_change")),
                "amount": _to_float(_pick(row, "amount")),
                "volume": _to_float(_pick(row, "volume")),
                "raw_row": row,
            }
        )
    normalized = [row for row in normalized if row["date"]]
    normalized.sort(key=lambda row: row["date"], reverse=True)
    return normalized


def _return_between(latest: float | None, older: float | None) -> float | None:
    if latest is None or older in (None, 0):
        return None
    return round((latest - older) / older * 100, 4)


def _daily_summary(daily_result: dict[str, Any]) -> dict[str, Any]:
    rows = _normalize_daily(((daily_result.get("data") or {}).get("records") or []))
    latest = rows[0] if rows else {}
    closes = [row.get("close") for row in rows if row.get("close") is not None]
    latest_close = latest.get("close")
    close_20 = rows[19].get("close") if len(rows) >= 20 else None
    close_60 = rows[59].get("close") if len(rows) >= 60 else None
    return {
        "latest_date": latest.get("date"),
        "latest_close": latest_close,
        "latest_volume": latest.get("volume"),
        "latest_volume_unit": ((daily_result.get("data") or {}).get("value_units") or {}).get("volume"),
        "observation_coverage": (daily_result.get("data") or {}).get("observation_coverage"),
        "product": (daily_result.get("data") or {}).get("product"),
        "latest_pct_change": latest.get("pct_change"),
        "return_20d": _return_between(latest_close, close_20),
        "return_60d": _return_between(latest_close, close_60),
        "high_in_window": max(closes) if closes else None,
        "low_in_window": min(closes) if closes else None,
        "recent_rows": rows[:10],
    }


def _financial_summary(financial_result: dict[str, Any]) -> dict[str, Any] | None:
    rows = ((financial_result.get("data") or {}).get("records") or [])
    if not rows:
        return None
    normalized = []
    for row in rows:
        normalized.append(
            {
                "report_period": str(_pick(row, "report_period") or ""),
                "publish_date": str(_pick(row, "publish_date") or ""),
                "roe": _to_float(_pick(row, "roe")),
                "grossprofit_margin": _to_float(_pick(row, "grossprofit_margin")),
                "netprofit_margin": _to_float(_pick(row, "netprofit_margin")),
                "debt_to_assets": _to_float(_pick(row, "debt_to_assets")),
                "or_yoy": _to_float(_pick(row, "or_yoy")),
                "netprofit_yoy": _to_float(_pick(row, "netprofit_yoy")),
                "raw_row": row,
            }
        )
    normalized.sort(key=lambda row: (row["publish_date"], row["report_period"]), reverse=True)
    return normalized[0]


def _filter_financial_result_as_of(
    financial_result: dict[str, Any],
    as_of_date: str,
) -> dict[str, Any]:
    """Keep only financial facts disclosed by the historical cut-off date."""
    data = financial_result.get("data") or {}
    rows = data.get("records") or []
    filtered: list[dict[str, Any]] = []
    for row in rows:
        try:
            report_period = _normalise_as_of_date(_pick(row, "report_period"))
            publish_date = _normalise_as_of_date(_pick(row, "publish_date"))
        except ValueError:
            continue
        if report_period is None or publish_date is None:
            continue
        if report_period <= as_of_date and publish_date <= as_of_date:
            filtered.append(row)
    filtered_data = {**data, "records": filtered, "row_count": len(filtered), "returned_count": len(filtered)}
    return {**financial_result, "data": filtered_data}


def _quote_summary(quote_result: dict[str, Any]) -> dict[str, Any] | None:
    rows = ((quote_result.get("data") or {}).get("records") or [])
    if not rows:
        return None
    row = rows[0]
    return {
        "stock_code": _pick(row, "stock_code"),
        "stock_name": _pick(row, "stock_name"),
        "price": _to_float(_pick(row, "price")),
        "pct_change": _to_float(_pick(row, "pct_change")),
        "amount": _to_float(_pick(row, "amount")),
        "raw_row": row,
    }


def _historical_quote_summary(symbol: str, daily_result: dict[str, Any]) -> dict[str, Any] | None:
    rows = _normalize_daily(((daily_result.get("data") or {}).get("records") or []))
    if not rows:
        return None
    latest = rows[0]
    return {
        "stock_code": normalize_stock_code(symbol),
        "stock_name": _pick(latest.get("raw_row") or {}, "stock_name"),
        "price": latest.get("close"),
        "pct_change": latest.get("pct_change"),
        "amount": latest.get("amount"),
        "raw_row": latest.get("raw_row"),
    }


def _financial_boundary_summary(symbol: str) -> dict[str, Any]:
    code = normalize_stock_code(symbol)
    cells = [
        {
            "case_id": item.get("case_id"),
            "report_period": item.get("report_period"),
            "field": item.get("field"),
            "last_checked_at": item.get("last_checked_at"),
            "evidence": item.get("evidence") or {},
        }
        for item in list_confirmed_financial_exemption_cells()
        if normalize_stock_code(str(item.get("stock_code") or "")) == code
    ]
    return {
        "is_boundary": bool(cells),
        "status": "individual_boundary" if cells else "none",
        "stock_code": code,
        "cell_count": len(cells),
        "case_count": len({str(item.get("case_id") or "") for item in cells}),
        "cells": cells,
        "message": "已确认的个股财务边界；不生成伪造分数，后续接入新数据源后按精确单元重新核验。" if cells else None,
    }


def build_stock_profile(
    symbol: str,
    lookback_days: int = 180,
    as_of_date: str | None = None,
    basic_reader: RouteFn = get_stock_basic,
    daily_reader: RouteFn = get_stock_daily,
    financial_reader: RouteFn = get_financial,
    quote_reader: RouteFn = get_realtime_quote,
) -> dict[str, Any]:
    effective_as_of = _normalise_as_of_date(as_of_date)
    today = date.fromisoformat(effective_as_of) if effective_as_of else date.today()
    start_date = (today - timedelta(days=max(30, min(lookback_days, 1000)))).strftime("%Y%m%d")
    end_date = today.strftime("%Y%m%d")
    code = normalize_stock_code(symbol)
    financial_boundary = _financial_boundary_summary(symbol)

    basic_result = basic_reader(limit=10000)
    identity = _find_identity(symbol, basic_result)
    if basic_reader is get_stock_basic and identity is None:
        return {
            "ok": False,
            "data": {
                "symbol": normalize_ts_code(symbol),
                "profile_at": f"{effective_as_of}T23:59:59+08:00" if effective_as_of else datetime.now(timezone.utc).isoformat(),
                "as_of_date": effective_as_of,
                "status": "not_found",
                "identity": None,
                "quote": None,
                "daily_summary": None,
                "financial_summary": None,
                "financial_boundary": financial_boundary,
                "source_summary": [_source_meta(basic_result, "stock_basic")],
                "quality_flags": ["stock_not_found"],
            },
            "error": "stock_not_found",
        }
    daily_result = daily_reader(symbol=symbol, start_date=start_date, end_date=end_date, limit=500)
    if effective_as_of:
        financial_result = financial_reader(
            symbol=symbol,
            start_date=None,
            end_date=end_date,
            limit=20,
        )
        financial_result = _filter_financial_result_as_of(financial_result, effective_as_of)
        quote_result = None
        quote_summary = _historical_quote_summary(symbol, daily_result)
        quote_source = {
            **_source_meta(daily_result, "historical_quote"),
            "ok": bool(quote_summary),
            "quality_flags": [*((daily_result.get("data") or {}).get("quality_flags") or []), "derived_from_stock_daily"],
            "error": None if quote_summary else "historical_daily_missing",
        }
    else:
        financial_result = financial_reader(symbol=symbol, limit=20)
        quote_result = quote_reader(symbols=[code], limit=5)
        quote_summary = _quote_summary(quote_result) if quote_result.get("ok") else None
        quote_source = _source_meta(quote_result, "realtime_quote")

    source_summary = [
        _source_meta(basic_result, "stock_basic"),
        _source_meta(daily_result, "stock_daily"),
        _source_meta(financial_result, "financial"),
        quote_source,
    ]
    failed = [item for item in source_summary if not item["ok"]]
    quality_flags: list[str] = []
    for item in source_summary:
        for flag in item.get("quality_flags") or []:
            if flag not in quality_flags:
                quality_flags.append(flag)
    if failed:
        quality_flags.append("partial_profile")
    if financial_boundary["is_boundary"]:
        quality_flags.append("individual_financial_boundary")

    return {
        "ok": len(failed) < len(source_summary),
        "data": {
            "symbol": normalize_ts_code(symbol),
            "profile_at": f"{effective_as_of}T23:59:59+08:00" if effective_as_of else datetime.now(timezone.utc).isoformat(),
            "as_of_date": effective_as_of,
            "status": "degraded" if failed else "individual_boundary" if financial_boundary["is_boundary"] else "passed",
            "identity": identity,
            "quote": quote_summary,
            "daily_summary": _daily_summary(daily_result) if daily_result.get("ok") else None,
            "financial_summary": _financial_summary(financial_result) if financial_result.get("ok") else None,
            "financial_boundary": financial_boundary,
            "source_summary": source_summary,
            "quality_flags": quality_flags,
        },
        "error": None if len(failed) < len(source_summary) else "All stock profile sources failed",
    }
