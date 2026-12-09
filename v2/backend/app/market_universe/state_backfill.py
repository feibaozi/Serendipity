"""Controlled point-in-time state materialization for the V2 universe.

This module deliberately separates a dry-run report from business-history writes.
The materialized rows remain ``partial`` until every historical-state facet has
an independently verified contract; the backtest gate must not infer readiness
from row presence alone.
"""

from __future__ import annotations

import re
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from app.data_sources.tushare_quant import query_quant_df, quant_records
from app.market_universe.state import upsert_stock_master_history_records


Reader = Callable[[str, dict[str, Any], str], list[dict[str, Any]]]
SourceCache = dict[str, list[dict[str, Any]]]
SOURCE_ID = "tushare_relay/history-state-materialized"
DATA_VERSION = "history_state_v1"
DEFAULT_HISTORY_WINDOW_START = "20160101"
BSE_LEGACY_CODE_END = date(2025, 10, 9)


def _parse_date(value: str | date | datetime, *, field_name: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}: {value!r}") from exc


def _compact(value: date) -> str:
    return value.strftime("%Y%m%d")


def _stock_code(value: Any) -> str:
    raw = str(value or "").strip().upper()
    match = re.search(r"(\d{6})", raw)
    return match.group(1) if match else raw


def _ts_code(master: dict[str, Any]) -> str:
    explicit = str(master.get("ts_code") or "").strip().upper()
    if explicit:
        return explicit
    code = _stock_code(master.get("stock_code"))
    exchange = str(master.get("exchange") or "").strip().upper()
    suffix = {
        "SSE": "SH",
        "SH": "SH",
        "SZSE": "SZ",
        "SZ": "SZ",
        "BSE": "BJ",
        "BJ": "BJ",
    }.get(exchange)
    if suffix:
        return f"{code}.{suffix}"
    if code.startswith(("6", "5", "9")):
        return f"{code}.SH"
    if code.startswith(("4", "8")):
        return f"{code}.BJ"
    return f"{code}.SZ"


def _event_code(event: dict[str, Any]) -> str:
    return _stock_code(event.get("ts_code") or event.get("stock_code"))


def _event_ts_code(event: dict[str, Any]) -> str:
    return str(event.get("ts_code") or "").strip().upper()


def _historical_code_aliases(
    master: dict[str, Any],
    current_code: str,
    observed_date: date,
    event_groups: list[list[dict[str, Any]]],
) -> list[str]:
    """Find a unique legacy BSE code from the requested day's source rows.

    BSE legacy symbols changed to the 920 segment on 2025-10-09. The source
    feeds may still expose pre-switch rows for an earlier date. We only use an
    alias when the source itself supplies exactly one BJ code with the same
    trailing three digits; ambiguous or absent candidates remain unknown.
    """
    exchange = str(master.get("exchange") or "").strip().upper()
    if exchange not in {"BSE", "BJ"} or not current_code.startswith("920"):
        return []
    if observed_date >= BSE_LEGACY_CODE_END:
        return []
    suffix = current_code[-3:]
    candidates: set[str] = set()
    for events in event_groups:
        for event in events:
            ts_code = _event_ts_code(event)
            candidate = _event_code(event)
            if (
                ts_code.endswith(".BJ")
                and candidate
                and candidate != current_code
                and candidate.endswith(suffix)
            ):
                candidates.add(candidate)
    return sorted(candidates)


def _date_or_none(value: Any) -> date | None:
    if value in (None, ""):
        return None
    try:
        return _parse_date(value, field_name="source_date")
    except ValueError:
        return None


def _is_explicit_intraday_suspension(value: Any) -> bool:
    """Return whether suspend_d timing describes less than a full session."""
    raw = str(value or "").strip()
    if not raw:
        return False
    matches = re.findall(
        r"(\d{1,2})\s*:?\s*(\d{2})(?::\d{2})?\s*[-~至]\s*"
        r"(\d{1,2})\s*:?\s*(\d{2})(?::\d{2})?",
        raw,
    )
    spans: list[int] = []
    for start_hour, start_minute, end_hour, end_minute in matches:
        start = int(start_hour) * 60 + int(start_minute)
        end = int(end_hour) * 60 + int(end_minute)
        if 0 <= start <= 24 * 60 and 0 <= end <= 24 * 60 and end >= start:
            spans.append(end - start)
    if not spans:
        return False
    # 09:30-15:00 is the full A-share session envelope. Keep unknown formats
    # conservative and classify only a materially shorter explicit interval.
    return 0 < max(spans) < 300


def _default_reader(
    endpoint: str,
    params: dict[str, Any],
    fields: str,
) -> list[dict[str, Any]]:
    windows = [dict(params)]
    if endpoint == "namechange":
        start = _parse_date(params["start_date"], field_name="start_date")
        end = _parse_date(params["end_date"], field_name="end_date")
        if start > end:
            raise ValueError("start_date must not exceed end_date")
        windows = []
        while start <= end:
            stop = min(start + timedelta(days=365), end)
            windows.append({**params, "start_date": _compact(start), "end_date": _compact(stop)})
            start = stop + timedelta(days=1)
    rows: list[dict[str, Any]] = []
    for window in windows:
        frame = query_quant_df(endpoint, params=window, fields=fields, page_size=500)
        rows.extend(quant_records(frame))
    # Name date filters may use announcement dates, not effective dates.
    # Keep the returned intervals intact; remove only exact duplicate events.
    return list({json.dumps(row, sort_keys=True, default=str): row for row in rows}.values())


def _fetch(
    endpoint: str,
    params: dict[str, Any],
    fields: str,
    *,
    reader: Reader,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    try:
        rows = reader(endpoint, params, fields)
        return [row for row in rows if isinstance(row, dict)], None
    except Exception as exc:
        return [], {
            "endpoint": endpoint,
            "error_type": exc.__class__.__name__,
            "error_message": str(exc)[:500],
            "attempts": 1,
        }


def _source_cache_key(endpoint: str, params: dict[str, Any], fields: str) -> str:
    """Build a stable key for a successful source response within one job batch."""

    return json.dumps(
        [endpoint, params, fields],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _fetch_cached(
    endpoint: str,
    params: dict[str, Any],
    fields: str,
    *,
    reader: Reader,
    source_cache: SourceCache | None,
    cache_stats: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Fetch a source response, reusing only successful responses from this batch."""

    if source_cache is None:
        cache_stats["misses"] += 1
        return _fetch(endpoint, params, fields, reader=reader)

    key = _source_cache_key(endpoint, params, fields)
    if key in source_cache:
        cache_stats["hits"] += 1
        return source_cache[key], None

    cache_stats["misses"] += 1
    rows, error = _fetch(endpoint, params, fields, reader=reader)
    if error is None:
        source_cache[key] = rows
    return rows, error


def _active_name(
    events: list[dict[str, Any]],
    *,
    observed_date: date,
    fallback_name: str | None,
    listed_as_of: bool,
) -> tuple[str | None, str, list[dict[str, Any]]]:
    candidates: list[dict[str, Any]] = []
    for event in events:
        name = str(event.get("name") or event.get("canonical_name") or "").strip()
        start = _date_or_none(event.get("start_date") or event.get("date"))
        end = _date_or_none(event.get("end_date"))
        if not name or start is None or start > observed_date:
            continue
        if end is not None and end < observed_date:
            continue
        candidates.append(
            {
                "name": name,
                "start_date": start.isoformat(),
                "end_date": end.isoformat() if end else None,
            }
        )
    candidates.sort(key=lambda item: item["start_date"], reverse=True)
    if candidates:
        return candidates[0]["name"], "namechange_interval", candidates[:3]
    if listed_as_of and fallback_name:
        return fallback_name, "current_master_fallback", []
    return None, "not_listed_or_name_unknown", []


def _listed_as_of(master: dict[str, Any], observed_date: date) -> bool:
    list_date = _date_or_none(master.get("list_date"))
    delist_date = _date_or_none(master.get("delist_date"))
    return not (
        (list_date is not None and list_date > observed_date)
        or (delist_date is not None and delist_date <= observed_date)
    )


def materialize_history_state(
    *,
    as_of_date: str | date | datetime,
    stock_codes: list[str] | None = None,
    master_rows: list[dict[str, Any]] | None = None,
    reader: Reader | None = None,
    write: bool = False,
    source_run_id: str | None = None,
    history_window_start: str | date | None = DEFAULT_HISTORY_WINDOW_START,
    history_window_end: str | date | datetime | None = None,
    source_cache: SourceCache | None = None,
) -> dict[str, Any]:
    """Build one historical state layer and optionally persist it.

    The default path is a dry run. A write is rejected when any source request
    fails, and written rows are intentionally marked ``partial`` so they cannot
    satisfy the strict backtest gate by accident.
    """

    observed = _parse_date(as_of_date, field_name="as_of_date")
    window_start = _parse_date(
        history_window_start or DEFAULT_HISTORY_WINDOW_START,
        field_name="history_window_start",
    )
    if window_start > observed:
        raise ValueError("history_window_start must not be later than as_of_date")
    name_window_end = _parse_date(
        history_window_end or date.today(),
        field_name="history_window_end",
    )
    if name_window_end < observed:
        name_window_end = observed
    if master_rows is None:
        from app.market_universe.service import list_stock_master_records

        master_rows = list_stock_master_records(market="A_SHARE", limit=10000)
    requested_codes = {_stock_code(code) for code in stock_codes or [] if _stock_code(code)}
    masters = [
        dict(row)
        for row in master_rows
        if not requested_codes or _stock_code(row.get("stock_code")) in requested_codes
    ]
    if not masters:
        raise ValueError("no stock master rows are available for history materialization")

    request = reader or _default_reader
    cache_stats = {"hits": 0, "misses": 0}
    name_events, name_error = _fetch_cached(
        "namechange",
        {"start_date": _compact(window_start), "end_date": _compact(name_window_end)},
        "ts_code,name,start_date,end_date,ann_date,change_reason",
        reader=request,
        source_cache=source_cache,
        cache_stats=cache_stats,
    )
    suspension_events, suspension_error = _fetch_cached(
        "suspend_d",
        {
            "start_date": _compact(observed),
            "end_date": _compact(observed),
        },
        "ts_code,trade_date,suspend_timing,suspend_type",
        reader=request,
        source_cache=source_cache,
        cache_stats=cache_stats,
    )
    st_events, st_error = _fetch_cached(
        "stock_st",
        {"trade_date": _compact(observed)},
        "ts_code,name,trade_date,type,type_name",
        reader=request,
        source_cache=source_cache,
        cache_stats=cache_stats,
    )
    daily_events, daily_error = _fetch_cached(
        "daily",
        {"trade_date": _compact(observed)},
        "ts_code,trade_date,close,vol,amount",
        reader=request,
        source_cache=source_cache,
        cache_stats=cache_stats,
    )
    source_errors = [
        item for item in (suspension_error, st_error, daily_error) if item
    ]
    if source_errors and write:
        summary = "; ".join(
            f"{item['endpoint']}:{item['error_type']}:{item['error_message']}"
            for item in source_errors
        )
        raise RuntimeError(f"history state materialization source failure: {summary}")

    names_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in name_events:
        names_by_code[_event_code(event)].append(event)
    suspension_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in suspension_events:
        if (_date_or_none(event.get("trade_date") or event.get("date")) == observed):
            suspension_by_code[_event_code(event)].append(event)
    st_codes = {
        _event_code(event)
        for event in st_events
        if (_date_or_none(event.get("trade_date") or event.get("date")) == observed)
    }
    daily_codes = {
        _event_code(event)
        for event in daily_events
        if (_date_or_none(event.get("trade_date") or event.get("date")) == observed)
    }

    records: list[dict[str, Any]] = []
    counts = {
        "master_count": len(masters),
        "listed_as_of_count": 0,
        "future_or_delisted_count": 0,
        "namechange_interval_count": 0,
        "current_master_name_fallback_count": 0,
        "unknown_name_count": 0,
        "st_count": 0,
        "historical_code_alias_count": 0,
        "suspended_count": 0,
        "intraday_suspended_count": 0,
        "suspended_unknown_count": 0,
        "suspension_conflict_count": 0,
        "daily_quote_count": len(daily_codes),
    }
    for master in masters:
        code = _stock_code(master.get("stock_code"))
        listed = _listed_as_of(master, observed)
        if listed:
            counts["listed_as_of_count"] += 1
        else:
            counts["future_or_delisted_count"] += 1
        name, name_source, name_evidence = _active_name(
            names_by_code.get(code, []),
            observed_date=observed,
            fallback_name=str(master.get("canonical_name") or "").strip() or None,
            listed_as_of=listed,
        )
        if name_source == "namechange_interval":
            counts["namechange_interval_count"] += 1
        elif name_source == "current_master_fallback":
            counts["current_master_name_fallback_count"] += 1
        else:
            counts["unknown_name_count"] += 1

        historical_code_aliases = _historical_code_aliases(
            master,
            code,
            observed,
            [daily_events, suspension_events, st_events],
        )
        effective_codes = {code, *historical_code_aliases}
        if historical_code_aliases:
            counts["historical_code_alias_count"] += 1
        target_suspensions = [
            event
            for effective_code in effective_codes
            for event in suspension_by_code.get(effective_code, [])
        ]
        has_daily_quote = bool(effective_codes.intersection(daily_codes))
        suspension_types = {
            str(item.get("suspend_type") or item.get("type") or "").strip().upper()
            for item in target_suspensions
        }
        has_intraday_suspension = any(
            str(item.get("suspend_type") or item.get("type") or "").strip().upper() == "S"
            and _is_explicit_intraday_suspension(
                item.get("suspend_timing") or item.get("timing")
            )
            for item in target_suspensions
        )
        suspension_conflict = {"S", "R"}.issubset(suspension_types)
        if suspension_conflict:
            if has_daily_quote:
                is_suspended = False
                suspension_source = "suspend_d_conflict_plus_daily_reference"
                counts["intraday_suspended_count"] += 1
            else:
                # A same-day S/R pair can be emitted for a full-day halt by
                # the provider. With no daily quote, the explicit S event is
                # stronger evidence than the transition conflict.
                is_suspended = True
                suspension_source = "suspend_d_conflict_no_daily_reference"
                counts["suspended_count"] += 1
        elif "S" in suspension_types:
            if has_daily_quote and has_intraday_suspension:
                is_suspended = False
                suspension_source = "suspend_d_intraday_plus_daily_reference"
                counts["intraday_suspended_count"] += 1
            elif has_daily_quote:
                is_suspended = None
                suspension_source = "suspend_d_daily_conflict"
                counts["suspension_conflict_count"] += 1
            elif has_intraday_suspension:
                is_suspended = None
                suspension_source = "suspend_d_intraday_without_daily_reference"
                counts["suspended_unknown_count"] += 1
            else:
                is_suspended = True
                suspension_source = "suspend_d_plus_daily_absence"
                counts["suspended_count"] += 1
        elif has_daily_quote:
            is_suspended = False
            suspension_source = (
                "historical_code_alias_plus_daily_reference"
                if historical_code_aliases
                else "daily_quote_reference"
            )
        elif listed:
            is_suspended = None
            suspension_source = "no_daily_quote_or_suspend_event"
            counts["suspended_unknown_count"] += 1
        else:
            is_suspended = None
            suspension_source = "not_listed_or_delisted"

        is_st = int(code in st_codes) if listed else 0
        counts["st_count"] += is_st
        quality_status = "partial"
        records.append(
            {
                "stock_code": code,
                "ts_code": _ts_code(master),
                "canonical_name": name,
                "list_status": master.get("list_status"),
                "is_st": is_st,
                "is_suspended": is_suspended,
                "list_date": master.get("list_date"),
                "delist_date": master.get("delist_date"),
                "as_of_date": observed.isoformat(),
                "materialization_quality": quality_status,
                "raw_evidence": {
                    "source_channels": {
                        endpoint: sorted({row['_source']['source_id'] for row in events if row.get('_source')})
                        for endpoint, events in (
                            ('namechange', name_events), ('suspend_d', suspension_events),
                            ('stock_st', st_events), ('daily', daily_events))
                    },
                    "name_source": name_source,
                    "name_candidates": name_evidence,
                    "suspension_source": suspension_source,
                    "suspension_timing_classification": (
                        "intraday" if has_intraday_suspension else "full_day_or_unknown"
                    ),
                    "historical_code_aliases": historical_code_aliases,
                    "suspension_events_on_date": target_suspensions,
                    "st_membership_on_date": code in st_codes,
                    "daily_quote_on_date": has_daily_quote,
                },
            }
        )

    result: dict[str, Any] = {
        "as_of_date": observed.isoformat(),
        "history_window_start": window_start.isoformat(),
        "name_history_window_end": name_window_end.isoformat(),
        "suspension_query_mode": "target_date_range",
        "source_id": SOURCE_ID,
        "data_version": DATA_VERSION,
        "write_requested": bool(write),
        "source_errors": source_errors,
        "display_name_source_error": name_error,
        "source_row_counts": {
            "namechange": len(name_events),
            "suspend_d": len(suspension_events),
            "stock_st": len(st_events),
            "daily": len(daily_events),
        },
        "source_cache": {
            "enabled": source_cache is not None,
            "hits": cache_stats["hits"],
            "misses": cache_stats["misses"],
            "entry_count": len(source_cache or {}),
        },
        "counts": counts,
        "record_count": len(records),
        "quality_status": "partial",
        "strict_ready": False,
        "strict_blocking_reasons": [
            "materialized_rows_are_partial",
            "historical_suspension_full_coverage_pending",
        ],
        "write": None,
    }
    if write:
        run_id = source_run_id or f"history-state-{observed.isoformat()}"
        result["write"] = upsert_stock_master_history_records(
            records,
            source_id=SOURCE_ID,
            source_run_id=run_id,
            data_version=DATA_VERSION,
            quality_status="partial",
        )
    else:
        result["dry_run_records"] = records
    return result
