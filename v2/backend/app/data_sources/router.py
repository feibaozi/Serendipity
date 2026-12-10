from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

import requests

from app.data_sources.audit import apply_recent_success_fallback, recommended_config_from_items
from app.data_sources.datahubco_news_client import DatahubcoNewsError, fetch_datahubco_page
from app.data_sources.tushare_relay_client import fetch_tushare_relay_page
from app.data_sources.models import AuditItemResult
from app.data_sources.probes import _HTTP_HEADERS, _post_tushare
from app.data_sources.tushare_client import (
    query_tushare_df,
    query_tushare_df_paginated,
    redact_tushare_error,
)
from app.data_history.stock_basic import list_stock_basic_records
from app.data_history.stock_daily import list_stock_daily_records
from app.data_history.stock_financial import (
    list_stock_financial_records,
    normalize_stock_financial_record,
)
from app.data_sources.financial_derivation import derive_financial_records
from app.data_history.sector_daily_canonical import list_system_sector_daily_records
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID
from app.data_history.market_breadth import list_market_breadth_records
from app.data_history.news import list_news_records
from app.data_history.trade_calendar import list_trade_calendar_records
from app.db.connection import get_conn, init_db


ROUTED_CATEGORIES = {
    "stock_basic",
    "stock_daily",
    "financial",
    "realtime_quote",
    "sector_daily",
    "market_breadth",
    "news_policy",
    "trade_calendar",
}


@dataclass(frozen=True)
class DataRouteRequest:
    category: str
    symbol: str | None = None
    symbols: list[str] = field(default_factory=list)
    trade_date: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    limit: int = 200
    cursor: str | None = None


@dataclass(frozen=True)
class ProviderRead:
    records: list[dict[str, Any]]
    fields: list[str]
    latest_date: str | None = None
    quality_flags: list[str] = field(default_factory=list)
    next_cursor: str | None = None
    truncated: bool = False


ProviderCall = Callable[[DataRouteRequest], ProviderRead]

_FINANCIAL_VALUE_FIELDS = (
    "roe",
    "grossprofit_margin",
    "netprofit_margin",
    "debt_to_assets",
    "revenue_yoy",
    "netprofit_yoy",
)


_DEFAULT_SOURCE_ORDER: dict[str, list[str]] = {
    "stock_basic": ["tushare/stock_basic", "akshare_eastmoney/stock_zh_a_spot_em_stock_basic_proxy"],
    "stock_daily": ["tushare/daily", "akshare_eastmoney/stock_zh_a_hist", "baostock/query_history_k_data_plus"],
    "financial": [
        "tushare/fina_indicator",
        "tushare/income_balancesheet_derived",
        "akshare/stock_financial_analysis_indicator",
    ],
    "realtime_quote": ["tencent_quote/qt_gtimg_hq", "sina_quote/hq_sinajs", "akshare_eastmoney/stock_zh_a_spot_em"],
    "sector_daily": ["akshare_sina/stock_sector_spot", "akshare_eastmoney/stock_board_concept_name_em"],
    # A limit-up pool is an event list, not a market-wide breadth snapshot.
    # Keep it out of the breadth fallback chain so one stock's turnover cannot
    # be displayed as the whole-market turnover.
    "market_breadth": [
        "akshare_sina/stock_zh_a_spot",
        "akshare_eastmoney/stock_zh_a_spot_em_breadth",
    ],
    "news_policy": ["akshare_news/news_cctv", "akshare_news/stock_news_em", "akshare_notice/stock_notice_report"],
    "trade_calendar": ["tushare/trade_cal", "akshare/tool_trade_date_hist_sina"],
}


def normalize_stock_code(symbol: str | None) -> str:
    value = str(symbol or "").strip().upper()
    if not value:
        return ""
    match = re.search(r"(\d{6})", value)
    return match.group(1) if match else value


def normalize_ts_code(symbol: str | None) -> str:
    raw = str(symbol or "").strip().upper()
    if re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", raw):
        return raw
    code = normalize_stock_code(raw)
    if not code:
        return ""
    if code.startswith("920"):
        return f"{code}.BJ"
    if code.startswith(("6", "5", "9")):
        return f"{code}.SH"
    if code.startswith(("4", "8")):
        return f"{code}.BJ"
    return f"{code}.SZ"


def normalize_quote_symbol(symbol: str | None) -> str:
    code = normalize_stock_code(symbol)
    if not code:
        return ""
    if code.startswith(("6", "5", "9")):
        return f"sh{code}"
    return f"sz{code}"


def normalize_yyyymmdd(value: str | None, fallback: date) -> str:
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        return raw
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw.replace("-", "")
    return fallback.strftime("%Y%m%d")


def _provider_date(value: str | None, fallback: date) -> date:
    compact = normalize_yyyymmdd(value, fallback)
    return date(int(compact[:4]), int(compact[4:6]), int(compact[6:8]))


def _source_parts(source_id: str) -> tuple[str, str | None]:
    if "/" in source_id:
        provider, endpoint = source_id.split("/", 1)
        return provider, endpoint
    return source_id, None


def _records_from_tushare(payload: dict[str, Any]) -> list[dict[str, Any]]:
    fields = [str(field) for field in payload.get("fields") or []]
    rows = payload.get("items") or []
    records: list[dict[str, Any]] = []
    for row in rows:
        record = {fields[index]: row[index] if index < len(row) else None for index in range(len(fields))}
        if "ts_code" in record:
            record["stock_code"] = record["ts_code"]
            record["stock_symbol"] = normalize_stock_code(str(record["ts_code"]))
        if "name" in record:
            record["stock_name"] = record["name"]
        if "trade_date" in record:
            record["date"] = record["trade_date"]
        if "vol" in record:
            record["volume"] = record["vol"]
        if "pct_chg" in record:
            record["pct_change"] = record["pct_chg"]
        if "end_date" in record:
            record["report_period"] = record["end_date"]
        if "ann_date" in record:
            record["publish_date"] = record["ann_date"]
        records.append(record)
    return records


def _records_from_df(df: Any) -> list[dict[str, Any]]:
    if df is None or getattr(df, "empty", True):
        return []
    return [dict(row) for row in df.to_dict("records")]


def _limit_records(
    records: list[dict[str, Any]],
    limit: int,
    *,
    max_limit: int = 5000,
) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit or 200), max_limit))
    return records[:safe_limit]


def _fields(records: list[dict[str, Any]], fallback: list[str] | None = None) -> list[str]:
    if records:
        keys: list[str] = []
        for record in records[:20]:
            for key in record.keys():
                if key not in keys:
                    keys.append(str(key))
        return keys
    return list(fallback or [])


def _latest_from_records(records: list[dict[str, Any]], fields: list[str]) -> str | None:
    values: list[str] = []
    for row in records:
        for field in fields:
            value = row.get(field)
            if value not in (None, ""):
                values.append(str(value)[:10])
                break
    return max(values) if values else None


def _load_latest_audit_items() -> tuple[str | None, list[dict[str, Any]]]:
    init_db()
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='data_source_audit_run'"
        ).fetchone():
            return None, []
        run = conn.execute(
            """
            SELECT run_id
            FROM data_source_audit_run
            ORDER BY started_at DESC
            LIMIT 1
            """
        ).fetchone()
        if run is None:
            return None, []
        rows = conn.execute(
            """
            SELECT category, provider, endpoint, status, latest_date, row_count,
                   latency_ms, connectivity_score, freshness_score, schema_score,
                   sample_quality_score, latency_score, quota_stability_score,
                   source_score, error_type, error_message, sample_json,
                   recommendation, created_at
            FROM data_source_audit_item
            WHERE run_id=?
            ORDER BY category, source_score DESC, provider
            """,
            (run["run_id"],),
        ).fetchall()
        return str(run["run_id"]), [dict(row) for row in rows]
    finally:
        conn.close()


def load_recommended_config() -> dict[str, Any]:
    _run_id, rows = _load_latest_audit_items()
    if not rows:
        return {
            category: {"primary": sources[0], "fallback": sources[1:], "manual_review": []}
            for category, sources in _DEFAULT_SOURCE_ORDER.items()
        }
    items = [AuditItemResult(**{key: value for key, value in row.items() if key != "sample_json"}) for row in rows]
    config = apply_recent_success_fallback(recommended_config_from_items(items))
    for category, sources in _DEFAULT_SOURCE_ORDER.items():
        entry = config.setdefault(category, {"primary": sources[0], "fallback": sources[1:], "manual_review": []})
        if isinstance(entry, dict) and not entry.get("primary"):
            entry["primary"] = sources[0]
            entry["fallback"] = [source for source in sources[1:] if source != entry["primary"]]
    return config


def _audit_meta(category: str, source_id: str) -> dict[str, Any]:
    provider, endpoint = _source_parts(source_id)
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT i.*, r.run_id
            FROM data_source_audit_item i
            JOIN data_source_audit_run r ON r.run_id = i.run_id
            WHERE i.category=? AND i.provider=? AND IFNULL(i.endpoint, '')=IFNULL(?, '')
            ORDER BY i.created_at DESC
            LIMIT 1
            """,
            (category, provider, endpoint or ""),
        ).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def _candidate_sources(category: str, config: dict[str, Any]) -> list[str]:
    entry = config.get(category)
    if not isinstance(entry, dict):
        return list(_DEFAULT_SOURCE_ORDER.get(category, []))
    candidates: list[str] = []
    primary = entry.get("primary")
    if isinstance(primary, str) and primary:
        candidates.append(primary)
    for source in entry.get("fallback") or []:
        if isinstance(source, str) and source and source not in candidates:
            candidates.append(source)
    for source in _DEFAULT_SOURCE_ORDER.get(category, []):
        if source not in candidates:
            candidates.append(source)
    return candidates


def _route_cursor_parts(cursor: str | None) -> tuple[str | None, int, str | None]:
    """Return source, route offset and provider token from a route cursor."""

    raw = str(cursor or "").strip()
    if not raw:
        return None, 0, None
    offset_match = re.fullmatch(r"offset:(\d+)", raw)
    if offset_match:
        offset = int(offset_match.group(1))
        return None, offset, raw
    source_offset_match = re.fullmatch(r"source:(.+)\|offset:(\d+)", raw)
    if source_offset_match:
        offset = int(source_offset_match.group(2))
        return source_offset_match.group(1), offset, None
    source_token_match = re.fullmatch(r"source:(.+)\|token:(.+)", raw)
    if source_token_match:
        return source_token_match.group(1), 0, source_token_match.group(2)
    raise ValueError("cursor must use offset:<integer> or source:<id>|offset:<integer>")


def _with_route_result(
    request: DataRouteRequest,
    source_id: str,
    read: ProviderRead,
    attempted: list[dict[str, Any]],
    is_fallback: bool,
    meta: dict[str, Any],
) -> dict[str, Any]:
    _cursor_source, offset, _provider_cursor = _route_cursor_parts(request.cursor)
    safe_limit = max(1, min(int(request.limit or 200), 10000 if request.category == "stock_basic" else 5000))
    records = read.records[offset : offset + safe_limit]
    next_cursor = None
    if read.next_cursor:
        next_cursor = f"source:{source_id}|token:{read.next_cursor}"
    elif offset + len(records) < len(read.records):
        next_cursor = f"source:{source_id}|offset:{offset + len(records)}"
    truncated = bool(read.truncated or next_cursor)
    quality_flags = list(read.quality_flags)
    if is_fallback:
        quality_flags.append("fallback_source")
    if not meta:
        quality_flags.append("source_not_in_audit_history")
    latest_date = read.latest_date or str(meta.get("latest_date") or "") or None
    provider, endpoint = _source_parts(source_id)
    return {
        "ok": True,
        "data": {
            "category": request.category,
            "source": {
                "source_id": source_id,
                "provider": provider,
                "endpoint": endpoint,
                "source_score": meta.get("source_score"),
                "audit_status": meta.get("status"),
                "audit_run_id": meta.get("run_id"),
                "latest_date": latest_date,
                "is_fallback": is_fallback,
            },
            "records": records,
            "fields": read.fields or _fields(records),
            "row_count": len(read.records),
            "returned_count": len(records),
            "next_cursor": next_cursor,
            "truncated": truncated,
            "quality_flags": quality_flags,
            "attempted_sources": attempted,
        },
        "error": None,
    }


def _category_quality_error(category: str, read: ProviderRead) -> str | None:
    """Reject non-empty but semantically unusable provider payloads.

    Some providers expose a valid-looking row for a related concept. The
    Eastmoney limit-up pool is the important example: it has stock-level
    turnover, but no market-wide up/down counts. Treating it as a successful
    breadth response produces a plausible but wrong dashboard.
    """
    if category != "market_breadth":
        return None
    row = read.records[0] if read.records else {}
    required = ("up_count", "down_count", "limit_up_count", "limit_down_count", "amount")
    missing = [field for field in required if row.get(field) in (None, "")]
    if missing:
        return f"market breadth response missing required fields: {', '.join(missing)}"
    expected = row.get("provider_total_count")
    observed = row.get("source_row_count")
    try:
        if expected is not None and observed is not None and int(observed) < int(expected):
            return f"market breadth response is partial: {observed}/{expected} source rows"
    except (TypeError, ValueError):
        return "market breadth response has invalid source coverage metadata"
    return None


def _financial_date(value: Any) -> date | None:
    raw = str(value or "").strip()
    digits = re.sub(r"[^0-9]", "", raw)
    if len(digits) >= 8:
        raw = f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _financial_expected_periods(start_date: str | None, end_date: str | None) -> set[str]:
    start = _financial_date(start_date)
    end = _financial_date(end_date)
    if not start or not end or start > end:
        return set()
    periods: set[str] = set()
    for year in range(start.year, end.year + 1):
        for month, day in ((3, 31), (6, 30), (9, 30), (12, 31)):
            period = date(year, month, day)
            if start <= period <= end:
                periods.add(period.isoformat())
    return periods


def _financial_row_score(row: dict[str, Any]) -> int:
    return sum(row.get(field) is not None for field in _FINANCIAL_VALUE_FIELDS)


def _financial_needs_fallback(records: list[dict[str, Any]], expected_periods: set[str]) -> bool:
    by_period: dict[str, dict[str, Any]] = {}
    for record in records:
        period = str(record.get("report_period") or "").strip()
        if not period:
            continue
        current = by_period.get(period)
        if current is None or _financial_row_score(record) > _financial_row_score(current):
            by_period[period] = record
    return (
        not by_period
        or any(_financial_row_score(record) < len(_FINANCIAL_VALUE_FIELDS) for record in by_period.values())
        or bool(expected_periods - set(by_period))
    )


def _read_financial_category(
    request: DataRouteRequest,
    candidates: list[str],
) -> dict[str, Any]:
    """Read financial facts with report-period and field-level source merging."""

    attempted: list[dict[str, Any]] = []
    normalized_by_source: list[tuple[str, int, list[dict[str, Any]], list[str]]] = []
    expected_periods = _financial_expected_periods(request.start_date, request.end_date)

    for source_index, source_id in enumerate(candidates):
        provider_call = DATA_PROVIDER_CALLS.get(source_id)
        if provider_call is None:
            attempted.append({"source_id": source_id, "status": "skipped", "error": "provider_not_implemented"})
            continue
        try:
            read = provider_call(request)
            if not read.records:
                attempted.append({"source_id": source_id, "status": "degraded", "error": "empty_result"})
                continue
            normalized: list[dict[str, Any]] = []
            for raw in read.records:
                try:
                    normalized.append(
                        normalize_stock_financial_record(
                            raw,
                            source_id=source_id,
                            quality_status="passed",
                        )
                    )
                except ValueError:
                    continue
            if not normalized:
                attempted.append({"source_id": source_id, "status": "degraded", "error": "records_not_normalizable"})
                continue
            normalized_by_source.append((source_id, source_index, normalized, list(read.quality_flags)))
            attempted.append({
                "source_id": source_id,
                "status": "passed",
                "error": None,
                "quality_flags": list(read.quality_flags),
            })
            if source_index == 0 and not _financial_needs_fallback(normalized, expected_periods):
                break
        except Exception as exc:
            attempted.append({"source_id": source_id, "status": "failed", "error": exc.__class__.__name__})

    if not normalized_by_source:
        return {
            "ok": False,
            "data": {"category": request.category, "attempted_sources": attempted},
            "error": f"No usable source for category: {request.category}",
        }

    merged: dict[str, dict[str, Any]] = {}
    merged_any = False
    used_source_ids: set[str] = set()
    for source_id, _source_index, records, _quality_flags in normalized_by_source:
        for record in records:
            period = str(record.get("report_period") or "").strip()
            if not period:
                continue
            current = merged.get(period)
            if current is None:
                merged[period] = dict(record)
                used_source_ids.add(source_id)
                continue
            current_score = _financial_row_score(current)
            candidate_score = _financial_row_score(record)
            preferred, donor = (record, current) if candidate_score > current_score else (current, record)
            for field in _FINANCIAL_VALUE_FIELDS:
                if preferred.get(field) is None and donor.get(field) is not None:
                    preferred[field] = donor[field]
                    merged_any = True
            if preferred is record:
                merged[period] = preferred
                used_source_ids.add(source_id)
            elif any(current.get(field) is None and record.get(field) is not None for field in _FINANCIAL_VALUE_FIELDS):
                used_source_ids.add(source_id)
                merged_any = True

    records = sorted(merged.values(), key=lambda row: str(row.get("report_period") or ""), reverse=True)
    source_id = (
        "router/financial_merged"
        if merged_any or len(used_source_ids) > 1
        else next(iter(used_source_ids), normalized_by_source[0][0])
    )
    for record in records:
        record["source_id"] = source_id
    source_provider, source_endpoint = _source_parts(source_id)
    quality_flags = sorted({
        flag
        for _source_id, _source_index, _records, source_flags in normalized_by_source
        for flag in source_flags
    })
    if len(normalized_by_source) > 1:
        quality_flags.append("field_level_source_merge")
    if normalized_by_source[0][1] > 0:
        quality_flags.append("fallback_source")
    return _with_route_result(
        request,
        source_id,
        ProviderRead(
            records=records,
            fields=_fields(records),
            latest_date=_latest_from_records(records, ["announce_date", "report_period"]),
            quality_flags=quality_flags,
        ),
        attempted,
        normalized_by_source[0][1] > 0,
        _audit_meta("financial", source_id),
    )


def read_category(category: str, **kwargs: Any) -> dict[str, Any]:
    if category == 'stock_daily':
        from .published_daily import read_routed_daily
        shared = read_routed_daily(**{key: kwargs[key] for key in ('symbol', 'start_date', 'end_date', 'limit', 'cursor') if key in kwargs})
        if shared is not None:
            return shared
    if category not in ROUTED_CATEGORIES:
        return {"ok": False, "data": None, "error": f"Unsupported data category: {category}"}
    try:
        cursor_source, _offset, _provider_cursor = _route_cursor_parts(kwargs.get("cursor"))
    except ValueError as exc:
        return {"ok": False, "data": {"category": category}, "error": str(exc)}
    request = DataRouteRequest(category=category, **kwargs)
    if cursor_source:
        return read_source(cursor_source, category, **kwargs)
    config = load_recommended_config()
    candidates = _candidate_sources(category, config)
    if category == "financial":
        return _read_financial_category(request, candidates)
    attempted: list[dict[str, Any]] = []
    for index, source_id in enumerate(candidates):
        provider_call = DATA_PROVIDER_CALLS.get(source_id)
        if provider_call is None:
            attempted.append({"source_id": source_id, "status": "skipped", "error": "provider_not_implemented"})
            continue
        try:
            read = provider_call(request)
            if not read.records:
                attempted.append({"source_id": source_id, "status": "degraded", "error": "empty_result"})
                continue
            quality_error = _category_quality_error(category, read)
            if quality_error:
                attempted.append({"source_id": source_id, "status": "degraded", "error": quality_error})
                continue
            meta = _audit_meta(category, source_id)
            attempted.append({"source_id": source_id, "status": "passed", "error": None})
            return _with_route_result(request, source_id, read, attempted, index > 0, meta)
        except Exception as exc:
            attempted.append({"source_id": source_id, "status": "failed", "error": exc.__class__.__name__})
    return {
        "ok": False,
        "data": {"category": category, "attempted_sources": attempted},
        "error": f"No usable source for category: {category}",
    }


def read_source(source_id: str, category: str, **kwargs: Any) -> dict[str, Any]:
    """Read one explicitly selected provider without applying fallback routing.

    Formal adapters use this entry point after source governance has approved
    the source. Normal UI reads should continue using ``read_category`` so they
    retain the existing fallback behavior.
    """

    if category == 'stock_daily':
        from .published_daily import read_routed_daily
        shared = read_routed_daily(explicit_source=source_id,
            **{key: kwargs[key] for key in ('symbol', 'start_date', 'end_date', 'limit', 'cursor') if key in kwargs})
        if shared is not None:
            return shared
    normalized_source = str(source_id or "").strip()
    if category not in ROUTED_CATEGORIES:
        return {"ok": False, "data": None, "error": f"Unsupported data category: {category}"}
    provider_call = DATA_PROVIDER_CALLS.get(normalized_source)
    if provider_call is None:
        return {
            "ok": False,
            "data": {"category": category, "attempted_sources": [{"source_id": normalized_source, "status": "skipped", "error": "provider_not_implemented"}]},
            "error": f"Provider is not implemented: {normalized_source}",
        }
    try:
        _cursor_source, _offset, provider_cursor = _route_cursor_parts(kwargs.get("cursor"))
    except ValueError as exc:
        return {"ok": False, "data": {"category": category}, "error": str(exc)}
    route_request = DataRouteRequest(category=category, **kwargs)
    provider_kwargs = dict(kwargs)
    if provider_cursor is not None:
        provider_kwargs["cursor"] = provider_cursor
    else:
        provider_kwargs.pop("cursor", None)
    request = DataRouteRequest(category=category, **provider_kwargs)
    try:
        read = provider_call(request)
        if not read.records:
            if route_request.cursor:
                return _with_route_result(
                    route_request,
                    normalized_source,
                    read,
                    [{"source_id": normalized_source, "status": "passed", "error": None}],
                    False,
                    _audit_meta(category, normalized_source),
                )
            return {
                "ok": False,
                "data": {"category": category, "attempted_sources": [{"source_id": normalized_source, "status": "degraded", "error": "empty_result"}]},
                "error": f"Provider returned no records: {normalized_source}",
            }
        quality_error = _category_quality_error(category, read)
        if quality_error:
            return {
                "ok": False,
                "data": {"category": category, "attempted_sources": [{"source_id": normalized_source, "status": "degraded", "error": quality_error}]},
                "error": quality_error,
            }
        return _with_route_result(
            route_request,
            normalized_source,
            read,
            [{"source_id": normalized_source, "status": "passed", "error": None}],
            False,
            _audit_meta(category, normalized_source),
        )
    except Exception as exc:
        return {
            "ok": False,
            "data": {"category": category, "attempted_sources": [{"source_id": normalized_source, "status": "failed", "error": exc.__class__.__name__}]},
            "error": redact_tushare_error(exc),
        }


def _read_local_stock_basic(limit: int) -> dict[str, Any] | None:
    rows = list_stock_basic_records(limit=max(limit * 2, limit))
    if not rows:
        return None
    preferred_sources = _candidate_sources("stock_basic", load_recommended_config())
    source_rank = {source_id: index for index, source_id in enumerate(preferred_sources)}
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        code = str(row.get("stock_code") or "")
        if not code:
            continue
        current = selected.get(code)
        key = (source_rank.get(str(row.get("source_id") or ""), len(source_rank) + 1), str(row.get("fetched_at") or ""))
        current_key = (source_rank.get(str(current.get("source_id") or ""), len(source_rank) + 1), str(current.get("fetched_at") or "")) if current else None
        if current is None or key < current_key:
            selected[code] = row
    records = list(selected.values())[: max(1, min(int(limit), 10000))]
    if not records:
        return None
    source_ids = sorted({str(row.get("source_id") or "") for row in records if row.get("source_id")})
    source_id = source_ids[0] if len(source_ids) == 1 else "v2/stock_basic_v2"
    provider, endpoint = _source_parts(source_id)
    latest_fetched_at = max(str(row.get("fetched_at") or "") for row in records)
    return {
        "ok": True,
        "data": {
            "category": "stock_basic",
            "source": {
                "source_id": source_id,
                "provider": provider,
                "endpoint": endpoint,
                "source_score": None,
                "audit_status": "historical_local",
                "audit_run_id": None,
                "latest_date": latest_fetched_at[:10] if latest_fetched_at else None,
                "is_fallback": False,
            },
            "records": records,
            "fields": _fields(records),
            "row_count": len(records),
            "returned_count": len(records),
            "quality_flags": ["historical_local"],
            "attempted_sources": [{"source_id": "v2/stock_basic_v2", "status": "passed", "error": None}],
        },
        "error": None,
    }


def get_stock_basic(limit: int = 200, prefer_history: bool = True) -> dict[str, Any]:
    local_result = _read_local_stock_basic(limit) if prefer_history else None
    return local_result or read_category("stock_basic", limit=limit)


def _read_local_stock_daily(
    request: DataRouteRequest,
) -> dict[str, Any] | None:
    if not request.symbol:
        return None
    rows = list_stock_daily_records(
        request.symbol,
        start_date=request.start_date,
        end_date=request.end_date,
        limit=max(request.limit * 5, request.limit),
    )
    if not rows:
        return None

    # One row per trade date is exposed to callers. When multiple sources exist,
    # use the current audit order and keep the best available source for each day.
    preferred_sources = _candidate_sources("stock_daily", load_recommended_config())
    source_rank = {source_id: index for index, source_id in enumerate(preferred_sources)}
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        trade_date = str(row.get("trade_date") or "")
        if not trade_date:
            continue
        current = selected.get(trade_date)
        candidate_key = (
            source_rank.get(str(row.get("source_id") or ""), len(source_rank) + 1),
            str(row.get("fetched_at") or ""),
        )
        current_key = (
            source_rank.get(str(current.get("source_id") or ""), len(source_rank) + 1),
            str(current.get("fetched_at") or ""),
        ) if current else None
        if current is None or candidate_key < current_key:
            selected[trade_date] = row

    records = sorted(selected.values(), key=lambda row: str(row.get("trade_date") or ""), reverse=True)[:request.limit]
    if not records:
        return None
    source_ids = sorted({str(row.get("source_id") or "") for row in records if row.get("source_id")})
    latest_date = max(str(row.get("trade_date")) for row in records)
    quality_flags = ["historical_local"]
    if len(source_ids) > 1:
        quality_flags.append("multiple_sources_selected")
    source_id = source_ids[0] if len(source_ids) == 1 else "v2/stock_daily_v2"
    provider, endpoint = _source_parts(source_id)
    output_records = []
    for row in records:
        output = dict(row)
        output.setdefault("date", output.get("trade_date"))
        output_records.append(output)
    return {
        "ok": True,
        "data": {
            "category": "stock_daily",
            "source": {
                "source_id": source_id,
                "provider": provider,
                "endpoint": endpoint,
                "source_score": None,
                "audit_status": "historical_local",
                "audit_run_id": None,
                "latest_date": latest_date,
                "is_fallback": False,
            },
            "records": output_records,
            "fields": _fields(output_records),
            "row_count": len(output_records),
            "returned_count": len(output_records),
            "quality_flags": quality_flags,
            "attempted_sources": [{"source_id": "v2/stock_daily_v2", "status": "passed", "error": None}],
        },
        "error": None,
    }


def get_stock_daily(symbol: str, start_date: str | None = None, end_date: str | None = None, limit: int = 500, prefer_history: bool = True) -> dict[str, Any]:
    from .published_daily import read_routed_daily
    shared = read_routed_daily(symbol, start_date, end_date, limit)
    if shared is not None:
        return shared
    request = DataRouteRequest(category="stock_daily", symbol=symbol, start_date=start_date, end_date=end_date, limit=limit)
    local_result = _read_local_stock_daily(request) if prefer_history else None
    return local_result or read_category("stock_daily", symbol=symbol, start_date=start_date, end_date=end_date, limit=limit)


def normalize_index_ts_code(symbol: str | None) -> str:
    raw = str(symbol or "").strip().upper()
    if re.fullmatch(r"\d{6}\.(SH|SZ|CSI)", raw):
        return raw
    code = normalize_stock_code(raw)
    if not code:
        return ""
    if code.startswith(("0", "3")):
        return f"{code}.SH"
    return f"{code}.SZ"


def get_index_daily(symbol: str, start_date: str | None = None, end_date: str | None = None, limit: int = 500) -> dict[str, Any]:
    today = date.today()
    request = DataRouteRequest(category="index_daily", symbol=symbol, start_date=start_date, end_date=end_date, limit=limit)
    try:
        payload = _post_tushare(
            "index_daily",
            {
                "ts_code": normalize_index_ts_code(symbol),
                "start_date": normalize_yyyymmdd(start_date, today - timedelta(days=180)),
                "end_date": normalize_yyyymmdd(end_date, today),
            },
            "ts_code,trade_date,open,high,low,close,vol,amount,pct_chg",
        )
        records = _records_from_tushare(payload)[: max(1, min(limit, 5000))]
        if not records:
            return {
                "ok": False,
                "data": {"category": request.category, "attempted_sources": [{"source_id": "tushare/index_daily", "status": "degraded", "error": "empty_result"}]},
                "error": "No usable source for category: index_daily",
            }
        return {
            "ok": True,
            "data": {
                "category": request.category,
                "source_id": "tushare/index_daily",
                "source": {"source_id": "tushare/index_daily", "provider": "tushare", "endpoint": "index_daily"},
                "records": records,
                "fields": _fields(records, payload.get("fields") or []),
                "latest_date": _latest_from_records(records, ["trade_date", "date"]),
                "quality_flags": [],
                "attempted_sources": [{"source_id": "tushare/index_daily", "status": "passed", "error": None}],
            },
            "error": None,
        }
    except Exception as exc:
        return {
            "ok": False,
            "data": {"category": request.category, "attempted_sources": [{"source_id": "tushare/index_daily", "status": "failed", "error": exc.__class__.__name__}]},
            "error": "No usable source for category: index_daily",
        }



def _read_local_stock_financial(
    symbol: str,
    start_date: str | None,
    end_date: str | None,
    limit: int,
) -> dict[str, Any] | None:
    rows = list_stock_financial_records(
        symbol,
        start_date=start_date,
        end_date=end_date,
        limit=max(limit * 3, limit),
    )
    if not rows:
        return None
    preferred_sources = _candidate_sources("financial", load_recommended_config())
    source_rank = {source_id: index for index, source_id in enumerate(preferred_sources)}
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        period = str(row.get("report_period") or "")
        if not period:
            continue
        current = selected.get(period)
        candidate_key = (
            source_rank.get(str(row.get("source_id") or ""), len(source_rank) + 1),
            str(row.get("fetched_at") or ""),
        )
        current_key = (
            source_rank.get(str(current.get("source_id") or ""), len(source_rank) + 1),
            str(current.get("fetched_at") or ""),
        ) if current else None
        if current is None or candidate_key < current_key:
            selected[period] = row
    records = sorted(selected.values(), key=lambda row: str(row.get("report_period") or ""), reverse=True)[:limit]
    if not records:
        return None
    source_ids = sorted({str(row.get("source_id") or "") for row in records if row.get("source_id")})
    source_id = source_ids[0] if len(source_ids) == 1 else "v2/stock_financial_v2"
    provider, endpoint = _source_parts(source_id)
    output_records = []
    for row in records:
        output = dict(row)
        output.setdefault("end_date", output.get("report_period"))
        output.setdefault("ann_date", output.get("announce_date"))
        output_records.append(output)
    return {
        "ok": True,
        "data": {
            "category": "financial",
            "source": {
                "source_id": source_id,
                "provider": provider,
                "endpoint": endpoint,
                "source_score": None,
                "audit_status": "historical_local",
                "audit_run_id": None,
                "latest_date": max(str(row.get("report_period") or "") for row in records),
                "is_fallback": False,
            },
            "records": output_records,
            "fields": _fields(output_records),
            "row_count": len(output_records),
            "returned_count": len(output_records),
            "quality_flags": ["historical_local"],
            "attempted_sources": [{"source_id": "v2/stock_financial_v2", "status": "passed", "error": None}],
        },
        "error": None,
    }


def get_financial(
    symbol: str,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 100,
    prefer_history: bool = True,
) -> dict[str, Any]:
    local_result = _read_local_stock_financial(symbol, start_date, end_date, limit) if prefer_history else None
    return local_result or read_category("financial", symbol=symbol, start_date=start_date, end_date=end_date, limit=limit)


def get_realtime_quote(symbols: list[str], limit: int = 200) -> dict[str, Any]:
    return read_category("realtime_quote", symbols=symbols, limit=limit)



def _read_local_sector_daily(
    limit: int,
    trade_date: str | None = None,
    sector_source_id: str | None = None,
) -> dict[str, Any] | None:
    rows = list_system_sector_daily_records(
        trade_date=trade_date,
        limit=max(limit * 5, limit),
        sector_source_id=sector_source_id,
    )
    if not rows:
        return None
    preferred_sources = _candidate_sources("sector_daily", load_recommended_config())
    source_rank = {source_id: index for index, source_id in enumerate(preferred_sources)}
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        sector_code = str(row.get("sector_code") or "")
        if not sector_code:
            continue
        current = selected.get(sector_code)
        candidate_key = (
            str(row.get("trade_date") or ""),
            -source_rank.get(str(row.get("source_id") or ""), len(source_rank) + 1),
            str(row.get("fetched_at") or ""),
        )
        current_key = (
            str(current.get("trade_date") or ""),
            -source_rank.get(str(current.get("source_id") or ""), len(source_rank) + 1),
            str(current.get("fetched_at") or ""),
        ) if current else None
        if current is None or candidate_key > current_key:
            selected[sector_code] = row
    records = sorted(
        selected.values(),
        key=lambda row: (str(row.get("trade_date") or ""), float(row.get("pct_change") or -999)),
        reverse=True,
    )[:limit]
    if not records:
        return None
    source_ids = sorted({str(row.get("source_id") or "") for row in records if row.get("source_id")})
    source_id = source_ids[0] if len(source_ids) == 1 else "v2/sector_daily_system_v2"
    provider, endpoint = _source_parts(source_id)
    latest_date = max(str(row.get("trade_date") or "") for row in records)
    output_records = []
    for row in records:
        output = dict(row)
        output.setdefault("date", output.get("trade_date"))
        output_records.append(output)
    local_source_id = (
        "derived/sector_daily_canonical_v1"
        if sector_source_id == CHOICE_SECTOR_SOURCE_ID
        else "v2/sector_daily_system_v2"
    )
    return {
        "ok": True,
        "data": {
            "category": "sector_daily",
            "sector_source_id": sector_source_id,
            "source": {
                "source_id": source_id,
                "provider": provider,
                "endpoint": endpoint,
                "source_score": None,
                "audit_status": "historical_local",
                "audit_run_id": None,
                "latest_date": latest_date,
                "is_fallback": False,
            },
            "records": output_records,
            "fields": _fields(output_records),
            "row_count": len(output_records),
            "returned_count": len(output_records),
            "quality_flags": ["historical_local"],
            "attempted_sources": [{"source_id": local_source_id, "status": "passed", "error": None}],
        },
        "error": None,
    }


def get_sector_daily(
    limit: int = 200,
    trade_date: str | None = None,
    prefer_history: bool = True,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    if sector_source_id not in {None, CHOICE_SECTOR_SOURCE_ID}:
        return {
            "ok": False,
            "data": None,
            "error": f"Unsupported sector_source_id: {sector_source_id}",
        }
    local_result = (
        _read_local_sector_daily(
            limit,
            trade_date=trade_date,
            sector_source_id=sector_source_id,
        )
        if prefer_history
        else None
    )
    if sector_source_id == CHOICE_SECTOR_SOURCE_ID:
        return local_result or {
            "ok": False,
            "data": {
                "category": "sector_daily",
                "attempted_sources": [{
                    "source_id": CHOICE_SECTOR_SOURCE_ID,
                    "status": "degraded",
                    "error": "choice_canonical_not_available",
                }],
            },
            "error": "No Choice canonical sector daily for requested date",
        }
    return local_result or read_category("sector_daily", limit=limit, trade_date=trade_date)


def _read_local_market_breadth(
    limit: int,
    trade_date: str | None = None,
) -> dict[str, Any] | None:
    rows = list_market_breadth_records(
        trade_date=trade_date,
        limit=max(limit * 5, limit),
    )
    if not rows:
        return None
    preferred_sources = _candidate_sources("market_breadth", load_recommended_config())
    source_rank = {source_id: index for index, source_id in enumerate(preferred_sources)}
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        current_date = str(row.get("trade_date") or "")
        if not current_date:
            continue
        current = selected.get(current_date)
        current_rank = source_rank.get(str(current.get("source_id") or ""), len(source_rank) + 1) if current else None
        candidate_rank = source_rank.get(str(row.get("source_id") or ""), len(source_rank) + 1)
        candidate_fetched = str(row.get("fetched_at") or "")
        current_fetched = str(current.get("fetched_at") or "") if current else ""
        if current is None or candidate_rank < current_rank or (
            candidate_rank == current_rank and candidate_fetched > current_fetched
        ):
            selected[current_date] = row

    records = sorted(selected.values(), key=lambda row: str(row.get("trade_date") or ""), reverse=True)[:limit]
    if not records:
        return None
    source_ids = sorted({str(row.get("source_id") or "") for row in records if row.get("source_id")})
    source_id = source_ids[0] if len(source_ids) == 1 else "v2/market_breadth_daily_v2"
    provider, endpoint = _source_parts(source_id)
    output_records = []
    for row in records:
        output = dict(row)
        output.setdefault("date", output.get("trade_date"))
        try:
            output["derivation"] = json.loads(output.get("derivation_json") or "{}")
        except json.JSONDecodeError:
            output["derivation"] = {}
        output_records.append(output)
    quality_flags = ["historical_local"]
    if len(source_ids) > 1:
        quality_flags.append("multiple_sources_selected")
    return {
        "ok": True,
        "data": {
            "category": "market_breadth",
            "source": {
                "source_id": source_id,
                "provider": provider,
                "endpoint": endpoint,
                "source_score": None,
                "audit_status": "historical_local",
                "audit_run_id": None,
                "latest_date": max(str(row.get("trade_date") or "") for row in records),
                "is_fallback": False,
            },
            "records": output_records,
            "fields": _fields(output_records),
            "row_count": len(output_records),
            "returned_count": len(output_records),
            "quality_flags": quality_flags,
            "attempted_sources": [{"source_id": "v2/market_breadth_daily_v2", "status": "passed", "error": None}],
        },
        "error": None,
    }


def get_market_breadth(
    limit: int = 200,
    trade_date: str | None = None,
    prefer_history: bool = True,
) -> dict[str, Any]:
    local_result = _read_local_market_breadth(limit, trade_date=trade_date) if prefer_history else None
    return local_result or read_category("market_breadth", limit=limit)


def _read_local_news_policy(
    symbol: str | None,
    limit: int,
) -> dict[str, Any] | None:
    rows = list_news_records(
        stock_code=symbol,
        limit=max(limit * 2, limit),
    )
    if not rows:
        return None
    records = []
    for row in rows[:limit]:
        output = dict(row)
        output.setdefault("date", output.get("published_at") or output.get("first_seen_at"))
        records.append(output)
    source_ids = sorted({str(row.get("source_id") or "") for row in records if row.get("source_id")})
    source_id = source_ids[0] if len(source_ids) == 1 else "v2/news_policy_raw_v2"
    provider, endpoint = _source_parts(source_id)
    latest_date = max(
        (str(row.get("published_at") or row.get("first_seen_at") or "")[:10] for row in records),
        default=None,
    )
    quality_flags = ["historical_local"]
    if len(source_ids) > 1:
        quality_flags.append("multiple_sources_selected")
    return {
        "ok": True,
        "data": {
            "category": "news_policy",
            "source": {
                "source_id": source_id,
                "provider": provider,
                "endpoint": endpoint,
                "source_score": None,
                "audit_status": "historical_local",
                "audit_run_id": None,
                "latest_date": latest_date,
                "is_fallback": False,
            },
            "records": records,
            "fields": _fields(records),
            "row_count": len(records),
            "returned_count": len(records),
            "quality_flags": quality_flags,
            "attempted_sources": [{"source_id": "v2/news_policy_raw_v2", "status": "passed", "error": None}],
        },
        "error": None,
    }


def get_news_policy(
    symbol: str | None = None,
    limit: int = 50,
    prefer_history: bool = True,
) -> dict[str, Any]:
    local_result = _read_local_news_policy(symbol, limit) if prefer_history else None
    return local_result or read_category("news_policy", symbol=symbol, limit=limit)



def _read_tushare_trade_calendar(request: DataRouteRequest) -> ProviderRead:
    today = date.today()
    payload = _post_tushare(
        "trade_cal",
        {
            "exchange": "SSE",
            "start_date": normalize_yyyymmdd(request.start_date, today - timedelta(days=365)),
            "end_date": normalize_yyyymmdd(request.end_date, today),
        },
        "exchange,cal_date,is_open,pretrade_date",
    )
    raw_records = _records_from_tushare(payload)
    records = [
        {
            **record,
            "trade_date": record.get("cal_date") or record.get("trade_date"),
        }
        for record in raw_records
        if record.get("cal_date") or record.get("trade_date")
    ]
    return ProviderRead(
        records=records,
        fields=_fields(records, ["trade_date", "is_open"]),
        latest_date=_latest_from_records(records, ["trade_date"]),
    )


def _read_akshare_trade_calendar(request: DataRouteRequest) -> ProviderRead:
    import akshare as ak

    df = ak.tool_trade_date_hist_sina()
    rows = _records_from_df(df)
    start = normalize_yyyymmdd(request.start_date, date.today() - timedelta(days=365))
    end = normalize_yyyymmdd(request.end_date, date.today())
    records: list[dict[str, Any]] = []
    for row in rows:
        value = row.get("trade_date") or row.get("date") or row.get("日期")
        if hasattr(value, "strftime"):
            compact = value.strftime("%Y%m%d")
        else:
            compact = str(value or "").strip().replace("-", "").replace("/", "")
        if len(compact) != 8 or not compact.isdigit() or not start <= compact <= end:
            continue
        records.append({"trade_date": compact, "is_open": 1})
    records.sort(key=lambda item: str(item["trade_date"]))
    return ProviderRead(
        records=records,
        fields=_fields(records, ["trade_date", "is_open"]),
        latest_date=_latest_from_records(records, ["trade_date"]),
    )

def _read_tushare_stock_basic(request: DataRouteRequest) -> ProviderRead:
    fields = "ts_code,symbol,name,area,industry,market,exchange,list_status,list_date"
    frame = query_tushare_df_paginated(
        "stock_basic",
        params={"exchange": "", "list_status": "L"},
        fields=fields,
        page_size=5000,
        max_pages=100,
        dedupe_keys=("ts_code",),
        strict_complete=True,
    )
    records = _records_from_df(frame)
    records = [
        {
            **record,
            "stock_code": record.get("ts_code"),
            "stock_symbol": normalize_stock_code(str(record.get("ts_code") or "")),
            "stock_name": record.get("name"),
        }
        for record in records
    ]
    return ProviderRead(
        records=records,
        fields=_fields(records, [column for column in frame.columns]),
        latest_date=date.today().isoformat(),
    )


def _read_tushare_daily(request: DataRouteRequest) -> ProviderRead:
    today = date.today()
    payload = _post_tushare(
        "daily",
        {
            "ts_code": normalize_ts_code(request.symbol),
            "start_date": normalize_yyyymmdd(request.start_date, today - timedelta(days=90)),
            "end_date": normalize_yyyymmdd(request.end_date, today),
        },
        "ts_code,trade_date,open,high,low,close,vol,amount,pct_chg",
    )
    records = _records_from_tushare(payload)
    return ProviderRead(records=records, fields=_fields(records, payload.get("fields") or []), latest_date=_latest_from_records(records, ["trade_date", "date"]))


def _read_tushare_sector_daily(request: DataRouteRequest) -> ProviderRead:
    """Read one complete sector-day window from the approved Tushare source.

    ``ths_daily`` returns sector-index rows, while names live in ``ths_index``.
    Keep the identity enrichment in the adapter so the fact table never has to
    infer a display name from a code later.
    """

    target_date = normalize_yyyymmdd(request.trade_date, date.today())
    index_frame = query_tushare_df_paginated(
        "ths_index",
        params={},
        fields="ts_code,name,type",
        page_size=1000,
        max_pages=10,
        dedupe_keys=("ts_code",),
        strict_complete=True,
    )
    name_by_code = {
        str(row.get("ts_code") or "").strip(): str(row.get("name") or "").strip()
        for row in _records_from_df(index_frame)
        if str(row.get("ts_code") or "").strip()
    }
    frame = query_tushare_df(
        "ths_daily",
        params={"trade_date": target_date},
        fields="ts_code,trade_date,open,high,low,close,pre_close,pct_change,vol,turnover_rate,turnover,total_mv,float_mv",
    )
    raw_rows = _records_from_df(frame)
    records: list[dict[str, Any]] = []
    for row in raw_rows:
        code = str(row.get("ts_code") or "").strip()
        if not code:
            continue
        row_date = row.get("trade_date") or target_date
        records.append(
            {
                "trade_date": row_date,
                "sector_code": code,
                "sector_name": name_by_code.get(code) or code,
                "pct_change": row.get("pct_change"),
                "amount": None,
                "volume": row.get("vol"),
                "turnover": row.get("turnover_rate"),
                "total_market_value": row.get("total_mv"),
                "raw_source_record": dict(row),
            }
        )
    unresolved_count = sum(1 for row in records if row["sector_name"] == row["sector_code"])
    quality_flags = ["source_field_gap:amount_not_provided_by_ths_daily"]
    if unresolved_count:
        quality_flags.append("identity_gap:sector_name_unresolved")
    return ProviderRead(
        records=records,
        fields=_fields(records),
        latest_date=_latest_from_records(records, ["trade_date"]),
        quality_flags=quality_flags,
    )


def _read_tushare_financial(request: DataRouteRequest) -> ProviderRead:
    today = date.today()
    payload = _post_tushare(
        "fina_indicator",
        {
            "ts_code": normalize_ts_code(request.symbol),
            "start_date": normalize_yyyymmdd(request.start_date, today - timedelta(days=900)),
            "end_date": normalize_yyyymmdd(request.end_date, today),
        },
        "ts_code,end_date,ann_date,roe,grossprofit_margin,netprofit_margin,debt_to_assets,or_yoy,netprofit_yoy",
    )
    records = _records_from_tushare(payload)
    return ProviderRead(records=records, fields=_fields(records, payload.get("fields") or []), latest_date=_latest_from_records(records, ["ann_date", "publish_date", "end_date"]))


def _read_tushare_financial_derived(request: DataRouteRequest) -> ProviderRead:
    """Fill missing indicators from Tushare income and balance-sheet facts."""

    today = date.today()
    end_date = _financial_date(request.end_date) or today
    start_date = _financial_date(request.start_date) or end_date.replace(year=end_date.year - 3)
    statement_start = start_date.replace(year=start_date.year - 1)
    # Statement endpoints may use announcement date for the date range. A
    # report announced after its quarter-end would otherwise look absent.
    statement_end = max(end_date, today)
    params = {
        "ts_code": normalize_ts_code(request.symbol),
        "start_date": statement_start.strftime("%Y%m%d"),
        "end_date": statement_end.strftime("%Y%m%d"),
    }
    income = _records_from_df(
        query_tushare_df(
            "income",
            params=params,
            fields="ts_code,ann_date,end_date,total_revenue,revenue,operate_income,total_cogs,oper_cost,n_income_attr_p",
        )
    )
    balance = _records_from_df(
        query_tushare_df(
            "balancesheet",
            params=params,
            fields="ts_code,ann_date,end_date,total_assets,total_liab,total_hldr_eqy_exc_min_int",
        )
    )
    records = derive_financial_records(
        income,
        balance,
        start_period=request.start_date,
        end_period=request.end_date,
    )
    return ProviderRead(
        records=records,
        fields=_fields(records),
        latest_date=_latest_from_records(records, ["announce_date", "report_period"]),
        quality_flags=["derived_from_tushare_statements"],
    )


def _eastmoney_get(params: dict[str, str]) -> dict[str, Any]:
    response = requests.get("https://push2.eastmoney.com/api/qt/clist/get", params=params, headers=_HTTP_HEADERS, timeout=10)
    response.encoding = "utf-8"
    response.raise_for_status()
    return response.json()


def _read_eastmoney_stock_basic(request: DataRouteRequest) -> ProviderRead:
    payload = _eastmoney_get(
        {
            "pn": "1",
            "pz": str(max(1, min(request.limit, 5000))),
            "po": "1",
            "np": "1",
            "ut": "bd1d9ddb04089700cf9c27f6f7426281",
            "fltt": "2",
            "invt": "2",
            "fid": "f3",
            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
            "fields": "f12,f14",
        }
    )
    rows = ((payload.get("data") or {}).get("diff") or [])
    records = [{"stock_code": row.get("f12"), "stock_name": row.get("f14")} for row in rows]
    return ProviderRead(records=records, fields=_fields(records), latest_date=date.today().isoformat(), quality_flags=["eastmoney_network_sensitive"])


def _read_eastmoney_daily(request: DataRouteRequest) -> ProviderRead:
    code = normalize_stock_code(request.symbol)
    secid = f"1.{code}" if code.startswith(("6", "5", "9")) else f"0.{code}"
    today = date.today()
    response = requests.get(
        "https://push2his.eastmoney.com/api/qt/stock/kline/get",
        params={
            "secid": secid,
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
            "klt": "101",
            "fqt": "1",
            "beg": normalize_yyyymmdd(request.start_date, today - timedelta(days=90)),
            "end": normalize_yyyymmdd(request.end_date, today),
        },
        headers=_HTTP_HEADERS,
        timeout=10,
    )
    response.encoding = "utf-8"
    response.raise_for_status()
    rows = ((response.json().get("data") or {}).get("klines") or [])
    keys = ["date", "open", "close", "high", "low", "volume", "amount", "amplitude", "pct_change", "change", "turnover"]
    records = [dict(zip(keys, str(row).split(","))) for row in rows]
    for record in records:
        record["stock_code"] = code
    return ProviderRead(records=records, fields=_fields(records, keys), latest_date=_latest_from_records(records, ["date"]), quality_flags=["eastmoney_network_sensitive"])


def _read_akshare_financial(request: DataRouteRequest) -> ProviderRead:
    import akshare as ak

    df = ak.stock_financial_analysis_indicator(symbol=normalize_stock_code(request.symbol))
    records = _records_from_df(df)
    return ProviderRead(records=records, fields=_fields(records, list(map(str, getattr(df, "columns", [])))), latest_date=_latest_from_records(records, ["\u65e5\u671f", "\u62a5\u544a\u671f", "report_period"]))


def _read_eastmoney_realtime(request: DataRouteRequest) -> ProviderRead:
    payload = _eastmoney_get(
        {
            "pn": "1",
            "pz": str(max(1, min(request.limit, 5000))),
            "po": "1",
            "np": "1",
            "ut": "bd1d9ddb04089700cf9c27f6f7426281",
            "fltt": "2",
            "invt": "2",
            "fid": "f3",
            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
            "fields": "f12,f14,f2,f3,f5,f6",
        }
    )
    wanted = {normalize_stock_code(symbol) for symbol in request.symbols if normalize_stock_code(symbol)}
    rows = ((payload.get("data") or {}).get("diff") or [])
    records = []
    for row in rows:
        code = str(row.get("f12") or "")
        if wanted and code not in wanted:
            continue
        records.append(
            {
                "stock_code": code,
                "stock_name": row.get("f14"),
                "price": row.get("f2"),
                "pct_change": row.get("f3"),
                "volume": row.get("f5"),
                "amount": row.get("f6"),
            }
        )
    return ProviderRead(records=records, fields=_fields(records), latest_date=date.today().isoformat(), quality_flags=["eastmoney_network_sensitive"])


def _read_tencent_quote(request: DataRouteRequest) -> ProviderRead:
    symbols = [normalize_quote_symbol(symbol) for symbol in request.symbols if normalize_quote_symbol(symbol)]
    if not symbols:
        symbols = ["sh000001"]
    response = requests.get(
        "https://qt.gtimg.cn/q=" + ",".join(symbols),
        headers={**_HTTP_HEADERS, "Referer": "https://gu.qq.com/"},
        timeout=10,
    )
    response.encoding = "gbk"
    response.raise_for_status()
    records = []
    for match in re.finditer(r'v_\w+="([^"]*)";', response.text):
        parts = match.group(1).split("~")
        if len(parts) < 38:
            continue
        records.append(
            {
                "stock_code": parts[2],
                "stock_name": parts[1],
                "price": parts[3],
                "pct_change": parts[32] if len(parts) > 32 else "",
                "volume": parts[6] if len(parts) > 6 else "",
                "amount": parts[37] if len(parts) > 37 else "",
                "timestamp": parts[30] if len(parts) > 30 else "",
            }
        )
    return ProviderRead(records=records, fields=_fields(records), latest_date=date.today().isoformat())


def _read_sina_quote(request: DataRouteRequest) -> ProviderRead:
    symbols = [normalize_quote_symbol(symbol) for symbol in request.symbols if normalize_quote_symbol(symbol)]
    if not symbols:
        symbols = ["sh000001"]
    response = requests.get(
        "https://hq.sinajs.cn/list=" + ",".join(symbols),
        headers={**_HTTP_HEADERS, "Referer": "https://finance.sina.com.cn/"},
        timeout=10,
    )
    response.encoding = "gb18030"
    response.raise_for_status()
    records = []
    for match in re.finditer(r'var hq_str_(\w+)="([^"]*)";', response.text):
        symbol = match.group(1)
        parts = match.group(2).split(",")
        if len(parts) < 32 or not parts[0]:
            continue
        previous_close = float(parts[2]) if parts[2] else None
        price = float(parts[3]) if parts[3] else None
        pct_change = round((price - previous_close) / previous_close * 100, 4) if previous_close and price is not None else None
        records.append(
            {
                "stock_code": symbol[-6:],
                "stock_name": parts[0],
                "price": price,
                "pct_change": pct_change,
                "volume": parts[8] if len(parts) > 8 else "",
                "amount": parts[9] if len(parts) > 9 else "",
                "timestamp": f"{parts[30]} {parts[31]}" if len(parts) > 31 else "",
            }
        )
    return ProviderRead(records=records, fields=_fields(records), latest_date=date.today().isoformat())


def _read_akshare_sina_sector(request: DataRouteRequest) -> ProviderRead:
    import akshare as ak

    df = ak.stock_sector_spot()
    records = _records_from_df(df)
    return ProviderRead(records=records, fields=_fields(records, list(map(str, getattr(df, "columns", [])))), latest_date=date.today().isoformat())


def _read_eastmoney_sector(request: DataRouteRequest) -> ProviderRead:
    payload = _eastmoney_get(
        {
            "pn": "1",
            "pz": str(max(1, min(request.limit, 5000))),
            "po": "1",
            "np": "1",
            "ut": "bd1d9ddb04089700cf9c27f6f7426281",
            "fltt": "2",
            "invt": "2",
            "fid": "f3",
            "fs": "m:90+t:3+f:!50",
            "fields": "f12,f14,f3,f6",
        }
    )
    rows = ((payload.get("data") or {}).get("diff") or [])
    records = [
        {"sector_code": row.get("f12"), "sector_name": row.get("f14"), "pct_change": row.get("f3"), "amount": row.get("f6")}
        for row in rows
    ]
    return ProviderRead(records=records, fields=_fields(records), latest_date=date.today().isoformat(), quality_flags=["eastmoney_network_sensitive"])


def _read_akshare_limit_pool(request: DataRouteRequest) -> ProviderRead:
    import akshare as ak

    df = None
    latest_date = None
    for offset in range(10):
        candidate_date = date.today() - timedelta(days=offset)
        try:
            candidate = ak.stock_zt_pool_em(date=candidate_date.strftime("%Y%m%d"))
        except Exception:
            continue
        if candidate is not None and not candidate.empty:
            df = candidate
            latest_date = candidate_date.isoformat()
            break
    records = _records_from_df(df)
    fallback_fields = list(map(str, getattr(df, "columns", []))) if df is not None else []
    return ProviderRead(records=records, fields=_fields(records, fallback_fields), latest_date=latest_date)


def _latest_known_breadth_date() -> str:
    """Use the last open market date when a spot endpoint returns no timestamp."""
    today = date.today()
    try:
        rows = list_trade_calendar_records(
            start_date=(today - timedelta(days=14)).isoformat(),
            end_date=today.isoformat(),
            open_only=True,
            limit=20,
        )
        if rows:
            return max(str(row.get("trade_date") or "") for row in rows)
    except Exception:
        pass
    fallback = today
    while fallback.weekday() >= 5:
        fallback -= timedelta(days=1)
    return fallback.isoformat()


def _read_akshare_sina_breadth(request: DataRouteRequest) -> ProviderRead:
    import akshare as ak
    import pandas as pd

    df = ak.stock_zh_a_spot()
    records = _records_from_df(df)
    if not records:
        return ProviderRead(records=[], fields=[])
    fields = list(map(str, getattr(df, "columns", [])))
    pct_col = next((col for col in ["\u6da8\u8dcc\u5e45", "changepercent", "pct_change", "\u6da8\u5e45"] if col in fields), None)
    amount_col = next((col for col in ["\u6210\u4ea4\u989d", "amount"] if col in fields), None)
    row: dict[str, Any] = {
        "date": _latest_known_breadth_date(),
        "total_stock_count": int(len(df)),
        "amount_unit": "CNY",
        "derivation_json": {
            "formula_version": "akshare_sina_stock_zh_a_spot_v1",
            "up_count": "pct_change > 0",
            "down_count": "pct_change < 0",
            "limit_up_count": "pct_change >= 9.8",
            "limit_down_count": "pct_change <= -9.8",
            "broken_board_count": "not_available_from_spot",
            "amount": "sum(provider_amount)",
        },
    }
    if pct_col:
        pct = pd.to_numeric(df[pct_col], errors="coerce")
        row.update(
            {
                "up_count": int((pct > 0).sum()),
                "down_count": int((pct < 0).sum()),
                "limit_up_count": int((pct >= 9.8).sum()),
                "limit_down_count": int((pct <= -9.8).sum()),
            }
        )
    if amount_col:
        amount = pd.to_numeric(df[amount_col], errors="coerce")
        row["amount"] = float(amount.sum())
    return ProviderRead(records=[row], fields=list(row.keys()), latest_date=str(row["date"]))


def _read_eastmoney_breadth(request: DataRouteRequest) -> ProviderRead:
    """Derive the same breadth contract from Eastmoney's full A-share spot list."""
    payload = _eastmoney_get(
        {
            "pn": "1",
            "pz": "5000",
            "po": "1",
            "np": "1",
            "ut": "bd1d9ddb04089700cf9c27f6f7426281",
            "fltt": "2",
            "invt": "2",
            "fid": "f3",
            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
            "fields": "f3,f6",
        }
    )
    rows = ((payload.get("data") or {}).get("diff") or [])
    if not rows:
        return ProviderRead(records=[], fields=[])

    def number(value: Any) -> float | None:
        try:
            if value in (None, "", "-"):
                return None
            return float(str(value).replace(",", ""))
        except (TypeError, ValueError):
            return None

    changes = [number(row.get("f3")) for row in rows]
    changes = [value for value in changes if value is not None]
    amounts = [number(row.get("f6")) for row in rows]
    amounts = [value for value in amounts if value is not None]
    breadth = {
        "date": _latest_known_breadth_date(),
        "total_stock_count": len(rows),
        "source_row_count": len(rows),
        "provider_total_count": ((payload.get("data") or {}).get("total")),
        "up_count": sum(value > 0 for value in changes),
        "down_count": sum(value < 0 for value in changes),
        "limit_up_count": sum(value >= 9.8 for value in changes),
        "limit_down_count": sum(value <= -9.8 for value in changes),
        "amount": float(sum(amounts)),
        "amount_unit": "CNY",
        "derivation_json": {
            "formula_version": "eastmoney_stock_zh_a_spot_em_v1",
            "up_count": "f3 > 0",
            "down_count": "f3 < 0",
            "limit_up_count": "f3 >= 9.8",
            "limit_down_count": "f3 <= -9.8",
            "amount": "sum(f6)",
            "source_row_count": len(rows),
        },
    }
    return ProviderRead(
        records=[breadth],
        fields=list(breadth.keys()),
        latest_date=str(breadth["date"]),
        quality_flags=["eastmoney_network_sensitive"],
    )


def _normalize_news_record(
    row: dict[str, Any],
    *,
    default_source: str,
    default_stock_code: str | None = None,
    content_field_is_summary: bool = False,
) -> dict[str, Any]:
    def pick(*keys: str) -> Any:
        for key in keys:
            if key in row and row.get(key) not in (None, ""):
                return row.get(key)
        return None

    def normalize_datetime(value: Any, *, date_only: bool = False) -> str | None:
        raw = str(value or "").strip()
        if not raw:
            return None
        match = re.match(r"^(\d{4})(\d{2})(\d{2})(?:[ T](\d{2}:\d{2}:\d{2}))?", raw)
        if match:
            day = f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
            if date_only or not match.group(4):
                return day
            return f"{day} {match.group(4)}"
        return raw[:10] if date_only else raw[:19]

    title = pick("title", "标题", "新闻标题", "公告标题", "ann_title")
    summary = pick("summary", "摘要", "公告类型", "description")
    content = pick("content", "body", "text", "正文", "内容", "新闻内容")
    if content_field_is_summary:
        summary = summary or content
        content = None
    published_at = pick("published_at", "pub_time", "rec_time", "datetime", "发布时间", "日期", "公告日期", "date", "ann_date")
    event_date = pick("event_date", "事件日期", "日期", "公告日期", "date", "ann_date") or (
        str(published_at)[:10] if published_at not in (None, "") else None
    )
    source = pick("source", "src", "source_name", "文章来源", "来源") or default_source
    url = pick("url", "新闻链接", "公告链接", "链接", "网址", "网页链接", "原文链接")
    stock_code = pick("stock_code", "ts_code", "code", "代码", "股票代码") or default_stock_code
    stock_name = pick("stock_name", "名称", "股票简称", "股票名称")
    return {
        "published_at": normalize_datetime(published_at),
        "event_date": normalize_datetime(event_date, date_only=True),
        "title": str(title or "").strip(),
        "summary": str(summary or "").strip(),
        "content": str(content or "").strip(),
        "url": url,
        "source": source,
        "stock_code": normalize_stock_code(str(stock_code)) if stock_code else None,
        "stock_name": stock_name,
        "raw_row": row,
    }


def _read_akshare_news_cctv(request: DataRouteRequest) -> ProviderRead:
    import akshare as ak

    frames: list[Any] = []
    latest_date = None
    requested_start = request.start_date or request.trade_date
    requested_end = request.end_date or requested_start
    if requested_start and requested_end:
        start = _provider_date(requested_start, date.today())
        end = _provider_date(requested_end, start)
        candidates = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    else:
        candidates = [date.today() - timedelta(days=offset) for offset in range(7)]
    for candidate_date in candidates:
        candidate = ak.news_cctv(date=candidate_date.strftime("%Y%m%d"))
        if candidate is not None and not getattr(candidate, "empty", True):
            frames.append(candidate)
            latest_date = max(latest_date or candidate_date.isoformat(), candidate_date.isoformat())
    rows = [row for frame in frames for row in _records_from_df(frame)]
    records = [_normalize_news_record(row, default_source="央视新闻") for row in rows]
    records = [row for row in records if row.get("title") or row.get("summary")]
    return ProviderRead(records=records, fields=_fields(records), latest_date=latest_date)


def _read_akshare_stock_news_em(request: DataRouteRequest) -> ProviderRead:
    import akshare as ak

    symbol = normalize_stock_code(request.symbol) or "300750"
    df = ak.stock_news_em(symbol=symbol)
    rows = _records_from_df(df)
    records = [
        _normalize_news_record(
            row,
            default_source="东方财富个股新闻",
            default_stock_code=symbol,
            content_field_is_summary=True,
        )
        for row in rows
    ]
    records = [row for row in records if row.get("title") or row.get("summary")]
    latest = _latest_from_records(records, ["published_at"])
    return ProviderRead(records=records, fields=_fields(records), latest_date=latest)


def _read_akshare_stock_notice(request: DataRouteRequest) -> ProviderRead:
    import akshare as ak

    frames: list[Any] = []
    latest_date = None
    requested_start = request.start_date or request.trade_date
    requested_end = request.end_date or requested_start
    if requested_start and requested_end:
        start = _provider_date(requested_start, date.today())
        end = _provider_date(requested_end, start)
        candidates = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    else:
        candidates = [date.today() - timedelta(days=offset) for offset in range(7)]
    for candidate_date in candidates:
        try:
            candidate = ak.stock_notice_report(date=candidate_date.strftime("%Y%m%d"))
        except Exception:
            continue
        if candidate is not None and not getattr(candidate, "empty", True):
            frames.append(candidate)
            latest_date = max(latest_date or candidate_date.isoformat(), candidate_date.isoformat())
    rows = [row for frame in frames for row in _records_from_df(frame)]
    records = [_normalize_news_record(row, default_source="公告快讯", content_field_is_summary=True) for row in rows]
    records = [row for row in records if row.get("title") or row.get("summary")]
    return ProviderRead(records=records, fields=_fields(records), latest_date=latest_date)


def _datahubco_offset(request: DataRouteRequest) -> int:
    raw = str(request.cursor or "").strip()
    if not raw:
        return 0
    try:
        return max(0, int(raw))
    except ValueError as exc:
        raise DatahubcoNewsError("invalid Datahubco cursor", kind="invalid_request") from exc


def _read_datahubco_text(request: DataRouteRequest, *, api_name: str, default_source: str) -> ProviderRead:
    start_date = normalize_yyyymmdd(request.start_date or request.trade_date, date.today())
    end_date = normalize_yyyymmdd(request.end_date or request.start_date or request.trade_date, date.today())
    offset = _datahubco_offset(request)
    limit = max(1, min(int(request.limit or 100), 5000))
    params: dict[str, Any] = {
        "limit": limit,
        "offset": offset,
    }
    if api_name in {"news", "major_news"}:
        params.update(
            {
                "src": "cls",
                "start_date": f"{start_date} 00:00:00",
                "end_date": f"{end_date} 23:59:59",
            }
        )
    elif api_name == "anns_d":
        params["ann_date"] = start_date
    elif api_name == "research_report":
        params["report_date"] = normalize_yyyymmdd(
            request.trade_date or request.start_date or request.end_date,
            date.today(),
        )
    else:
        params.update({"start_date": start_date, "end_date": end_date})
    if request.symbol and api_name in {"anns_d", "research_report"}:
        params["ts_code"] = normalize_ts_code(request.symbol)
    page = fetch_datahubco_page(api_name, params=params)
    raw_records = page.records()
    records = [
        _normalize_news_record(
            row,
            default_source=default_source,
            default_stock_code=normalize_stock_code(request.symbol),
            content_field_is_summary=True,
        )
        for row in raw_records
    ]
    records = [row for row in records if row.get("title") or row.get("summary")]
    next_cursor = str(offset + len(raw_records)) if len(raw_records) >= limit else None
    flags = ["datahubco_gateway"]
    if page.cache:
        flags.append(f"datahubco_cache_{page.cache.lower()}")
    return ProviderRead(
        records=records,
        fields=_fields(records),
        latest_date=_latest_from_records(records, ["published_at", "event_date"]),
        quality_flags=flags,
        next_cursor=next_cursor,
        truncated=bool(next_cursor),
    )


def _read_datahubco_news(request: DataRouteRequest) -> ProviderRead:
    return _read_datahubco_text(request, api_name="news", default_source="Datahubco新闻")


def _read_datahubco_major_news(request: DataRouteRequest) -> ProviderRead:
    return _read_datahubco_text(request, api_name="major_news", default_source="Datahubco要闻")


def _read_datahubco_announcements(request: DataRouteRequest) -> ProviderRead:
    return _read_datahubco_text(request, api_name="anns_d", default_source="Datahubco公告")


def _read_datahubco_research_report(request: DataRouteRequest) -> ProviderRead:
    return _read_datahubco_text(request, api_name="research_report", default_source="Datahubco研报")


def _read_tushare_relay_text(
    request: DataRouteRequest,
    *,
    api_name: str,
    default_source: str,
) -> ProviderRead:
    start_date = normalize_yyyymmdd(request.start_date or request.trade_date, date.today())
    end_date = normalize_yyyymmdd(request.end_date or request.start_date or request.trade_date, date.today())
    params: dict[str, Any] = {"limit": max(1, min(int(request.limit or 100), 500))}
    if api_name in {"news", "major_news"}:
        offset = int(request.cursor or 0)
        if offset < 0:
            raise ValueError("Relay news offset must be nonnegative")
        params.update({"src": "cls", "start_date": f"{start_date} 00:00:00",
                       "end_date": f"{end_date} 23:59:59", "offset": offset})
    elif api_name == "cctv_news":
        start = _provider_date(start_date, date.today())
        end = _provider_date(end_date, start)
        raw_records: list[dict[str, Any]] = []
        cache_values: set[str] = set()
        for offset in range((end - start).days + 1):
            page = fetch_tushare_relay_page(
                api_name,
                params={"date": (start + timedelta(days=offset)).strftime("%Y%m%d"), "limit": params["limit"]},
            )
            raw_records.extend(page.records())
            if page.cache:
                cache_values.add(page.cache.lower())
        records = [
            _normalize_news_record(row, default_source=default_source, content_field_is_summary=True)
            for row in raw_records
        ]
        records = [row for row in records if row.get("title") or row.get("summary")]
        flags = ["tushare_relay", "summary_only_candidate"]
        flags.extend(f"tushare_relay_cache_{value}" for value in sorted(cache_values))
        return ProviderRead(
            records=records,
            fields=_fields(records),
            latest_date=_latest_from_records(records, ["published_at", "event_date"]),
            quality_flags=flags,
        )
    else:
        raise ValueError(f"unsupported Relay news endpoint: {api_name}")
    page = fetch_tushare_relay_page(api_name, params=params)
    raw_records = page.records()
    records = [
        _normalize_news_record(
            row,
            default_source=default_source,
            content_field_is_summary=True,
        )
        for row in raw_records
    ]
    records = [row for row in records if row.get("title") or row.get("summary")]
    flags = ["tushare_relay", "summary_only_candidate"]
    if page.cache:
        flags.append(f"tushare_relay_cache_{page.cache.lower()}")
    next_cursor = str(offset + len(raw_records)) if len(raw_records) >= params["limit"] else None
    return ProviderRead(
        records=records,
        fields=_fields(records),
        latest_date=_latest_from_records(records, ["published_at", "event_date"]),
        quality_flags=flags,
        next_cursor=next_cursor,
        truncated=bool(next_cursor),
    )


def _read_tushare_relay_news(request: DataRouteRequest) -> ProviderRead:
    return _read_tushare_relay_text(request, api_name="news", default_source="Tushare Relay 财联社")


def _read_tushare_relay_cctv_news(request: DataRouteRequest) -> ProviderRead:
    return _read_tushare_relay_text(request, api_name="cctv_news", default_source="Tushare Relay 央视新闻")


DATA_PROVIDER_CALLS: dict[str, ProviderCall] = {
    "tushare/stock_basic": _read_tushare_stock_basic,
    "tushare/daily": _read_tushare_daily,
    "tushare/ths_daily": _read_tushare_sector_daily,
    "tushare/fina_indicator": _read_tushare_financial,
    "tushare/income_balancesheet_derived": _read_tushare_financial_derived,
    "tushare/trade_cal": _read_tushare_trade_calendar,
    "akshare_eastmoney/stock_zh_a_spot_em_stock_basic_proxy": _read_eastmoney_stock_basic,
    "akshare_eastmoney/stock_zh_a_hist": _read_eastmoney_daily,
    "akshare/stock_financial_analysis_indicator": _read_akshare_financial,
    "akshare_eastmoney/stock_zh_a_spot_em": _read_eastmoney_realtime,
    "akshare_eastmoney/stock_zh_a_spot_em_breadth": _read_eastmoney_breadth,
    "tencent_quote/qt_gtimg_hq": _read_tencent_quote,
    "sina_quote/hq_sinajs": _read_sina_quote,
    "akshare_sina/stock_sector_spot": _read_akshare_sina_sector,
    "akshare_eastmoney/stock_board_concept_name_em": _read_eastmoney_sector,
    "akshare_eastmoney/stock_zt_pool_em": _read_akshare_limit_pool,
    "akshare_sina/stock_zh_a_spot": _read_akshare_sina_breadth,
    "akshare_news/news_cctv": _read_akshare_news_cctv,
    "akshare_news/stock_news_em": _read_akshare_stock_news_em,
    "akshare_notice/stock_notice_report": _read_akshare_stock_notice,
    "datahubco/news": _read_datahubco_news,
    "datahubco/major_news": _read_datahubco_major_news,
    "datahubco/anns_d": _read_datahubco_announcements,
    "datahubco/research_report": _read_datahubco_research_report,
    "tushare_relay/news": _read_tushare_relay_news,
    "tushare_relay/cctv_news": _read_tushare_relay_cctv_news,
    "akshare/tool_trade_date_hist_sina": _read_akshare_trade_calendar,
}
