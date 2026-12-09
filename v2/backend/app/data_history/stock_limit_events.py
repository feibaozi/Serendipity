"""Auditable daily limit-event facts used by execution checks.

The source returns observed events, not a complete rule table.  A separate
coverage row is therefore written for every requested trading day, including
days with zero events.  This keeps "no event" distinct from "not fetched".
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.data_sources.router import normalize_stock_code
from app.data_sources.tushare_client import redact_tushare_error
from app.data_sources.tushare_quant import query_quant_df, quant_records
from app.db.connection import get_conn, init_db


SOURCE_ID = "tushare_relay/limit_list_d"
DATA_VERSION = "limit_event_v1"
MAX_TRADE_DATES = 31
LIMIT_EVENT_FIELDS = (
    "ts_code,trade_date,close,pct_chg,first_time,last_time,open_times,"
    "up_stat,limit"
)


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    elif len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade_date: {value!r}") from exc


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _integer(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def normalize_limit_type(value: Any) -> str:
    raw = str(value or "").strip().upper()
    if raw in {"U", "涨停", "LIMIT_UP", "UP"}:
        return "limit_up"
    if raw in {"D", "跌停", "LIMIT_DOWN", "DOWN"}:
        return "limit_down"
    if raw in {"Z", "炸板", "BROKEN_BOARD", "BROKEN"}:
        return "broken_board"
    return "unknown"


def normalize_limit_event(
    record: dict[str, Any],
    *,
    source_id: str = SOURCE_ID,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("limit event record must be an object")
    trade_date = _normalize_date(record.get("trade_date") or record.get("date"))
    stock_code = normalize_stock_code(
        record.get("ts_code") or record.get("stock_code") or record.get("代码")
    )
    if len(stock_code) != 6 or not stock_code.isdigit():
        raise ValueError(f"Invalid stock_code: {stock_code!r}")
    raw_json = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return {
        "trade_date": trade_date,
        "stock_code": stock_code,
        "limit_type": normalize_limit_type(record.get("limit")),
        "close": _number(record.get("close")),
        "pct_change": _number(record.get("pct_chg") or record.get("pct_change")),
        "first_time": str(record.get("first_time") or "") or None,
        "last_time": str(record.get("last_time") or "") or None,
        "open_times": _integer(record.get("open_times")),
        "up_stat": str(record.get("up_stat") or "") or None,
        "source_id": source_id,
        "fetched_at": fetched_at or datetime.now(timezone.utc).isoformat(),
        "data_version": DATA_VERSION,
        "quality_status": "observed",
        "raw_json": raw_json,
    }


def get_broken_board_event_count(
    trade_date: str,
    *,
    source_id: str = SOURCE_ID,
) -> int | None:
    """Return a verified daily broken-board count, preserving a true zero.

    Event rows alone cannot distinguish "no events" from "not fetched". The
    coverage row is the write gate for this fact and must be passed before an
    empty event set is interpreted as zero.
    """

    normalized_date = _normalize_date(trade_date)
    normalized_source = str(source_id or "").strip()
    if not normalized_source:
        raise ValueError("source_id is required")
    init_db()
    conn = get_conn()
    try:
        coverage = conn.execute(
            """
            SELECT fetch_status
            FROM stock_limit_fact_coverage_v2
            WHERE trade_date=? AND source_id=?
            """,
            (normalized_date, normalized_source),
        ).fetchone()
        if coverage is None or str(coverage["fetch_status"] or "") != "passed":
            return None
        row = conn.execute(
            """
            SELECT COUNT(*) AS event_count
            FROM stock_limit_event_v2
            WHERE trade_date=? AND limit_type='broken_board' AND source_id=?
            """,
            (normalized_date, normalized_source),
        ).fetchone()
    finally:
        conn.close()
    return int(row["event_count"] or 0) if row is not None else 0


def fetch_limit_events(
    start_date: str,
    end_date: str,
    *,
    max_trade_dates: int = MAX_TRADE_DATES,
) -> dict[str, Any]:
    """Fetch complete paginated source observations per local open day."""

    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    if start > end:
        raise ValueError("start_date must be <= end_date")
    expected_dates = get_open_trade_dates(start, end)
    if not expected_dates:
        raise ValueError("trade calendar has no open dates in the requested range")
    if len(expected_dates) > max_trade_dates:
        raise ValueError(f"limit fact backfill supports at most {max_trade_dates} trading dates")

    fetched_at = datetime.now(timezone.utc).isoformat()
    events: list[dict[str, Any]] = []
    date_results: list[dict[str, Any]] = []
    for trade_date in expected_dates:
        try:
            frame = query_quant_df(
                "limit_list_d",
                params={"trade_date": trade_date.replace("-", "")},
                fields=LIMIT_EVENT_FIELDS,
                identity_fields=("ts_code", "trade_date", "limit"),
            )
            raw_records = quant_records(frame) if frame is not None and not frame.empty else []
            normalized: list[dict[str, Any]] = []
            skipped = 0
            for raw_record in raw_records:
                try:
                    event = normalize_limit_event(raw_record, fetched_at=fetched_at)
                    if event['trade_date'] != trade_date or event['limit_type'] == 'unknown':
                        raise ValueError('Limit event has wrong date or unsupported type')
                    normalized.append(event)
                except ValueError:
                    skipped += 1
            events.extend(normalized)
            date_results.append(
                {
                    "trade_date": trade_date,
                    "status": "passed" if skipped == 0 else "partial",
                    "row_count": len(normalized),
                    "skipped_count": skipped,
                }
            )
        except Exception as exc:
            date_results.append(
                {
                    "trade_date": trade_date,
                    "status": "failed",
                    "row_count": 0,
                    "skipped_count": 0,
                    "error_message": redact_tushare_error(exc),
                }
            )

    successful_dates = [item["trade_date"] for item in date_results if item["status"] in {"passed", "partial"}]
    failed_dates = [item["trade_date"] for item in date_results if item["status"] == "failed"]
    return {
        "source_id": SOURCE_ID,
        "start_date": start,
        "end_date": end,
        "expected_dates": expected_dates,
        "successful_dates": successful_dates,
        "failed_dates": failed_dates,
        "date_results": date_results,
        "events": events,
        "row_count": len(events),
        "status": "passed" if all(item['status']=='passed' for item in date_results) else ("partial" if successful_dates else "failed"),
        "writes_performed": False,
    }


def persist_limit_events(result: dict[str, Any]) -> dict[str, Any]:
    """Persist fetched facts and per-date fetch coverage idempotently."""

    if not result.get("source_id") or not result.get("expected_dates"):
        raise ValueError("a fetched limit-event result is required")
    source_id = str(result["source_id"])
    fetched_at = datetime.now(timezone.utc).isoformat()
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO stock_limit_event_v2
            (trade_date, stock_code, limit_type, close, pct_change, first_time,
             last_time, open_times, up_stat, source_id, fetched_at, data_version,
             quality_status, raw_json)
            VALUES
            (:trade_date, :stock_code, :limit_type, :close, :pct_change, :first_time,
             :last_time, :open_times, :up_stat, :source_id, :fetched_at, :data_version,
             :quality_status, :raw_json)
            ON CONFLICT(trade_date, stock_code, limit_type, source_id) DO UPDATE SET
                close=excluded.close,
                pct_change=excluded.pct_change,
                first_time=excluded.first_time,
                last_time=excluded.last_time,
                open_times=excluded.open_times,
                up_stat=excluded.up_stat,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            [{**event, "fetched_at": fetched_at} for event in result.get("events") or []],
        )
        coverage_rows = []
        for item in result.get("date_results") or []:
            coverage_rows.append(
                {
                    "trade_date": item["trade_date"],
                    "source_id": source_id,
                    "fetch_status": item["status"],
                    "row_count": int(item.get("row_count") or 0),
                    "fetched_at": fetched_at,
                    "quality_status": "passed" if item["status"] == "passed" else item["status"],
                    "error_message": item.get("error_message"),
                }
            )
        conn.executemany(
            """
            INSERT INTO stock_limit_fact_coverage_v2
            (trade_date, source_id, fetch_status, row_count, fetched_at,
             quality_status, error_message)
            VALUES
            (:trade_date, :source_id, :fetch_status, :row_count, :fetched_at,
             :quality_status, :error_message)
            ON CONFLICT(trade_date, source_id) DO UPDATE SET
                fetch_status=excluded.fetch_status,
                row_count=excluded.row_count,
                fetched_at=excluded.fetched_at,
                quality_status=excluded.quality_status,
                error_message=excluded.error_message
            """,
            coverage_rows,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "source_id": source_id,
        "expected_date_count": len(result.get("expected_dates") or []),
        "written_event_count": len(result.get("events") or []),
        "coverage_row_count": len(result.get("date_results") or []),
        "status": result.get("status"),
        "writes_performed": True,
    }


def get_limit_fact_coverage(
    start_date: str,
    end_date: str,
    *,
    source_id: str = SOURCE_ID,
) -> dict[str, Any]:
    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    expected_dates = get_open_trade_dates(start, end)
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT trade_date, source_id, fetch_status, row_count, fetched_at,
                   quality_status, error_message
            FROM stock_limit_fact_coverage_v2
            WHERE source_id=? AND trade_date>=? AND trade_date<=?
            ORDER BY trade_date
            """,
            (source_id, start, end),
        ).fetchall()
        event_row = conn.execute(
            """
            SELECT COUNT(*) AS event_count
            FROM stock_limit_event_v2
            WHERE source_id=? AND trade_date>=? AND trade_date<=?
            """,
            (source_id, start, end),
        ).fetchone()
    finally:
        conn.close()
    coverage = {str(row["trade_date"]): dict(row) for row in rows}
    covered_dates = [
        trade_date
        for trade_date in expected_dates
        if coverage.get(trade_date, {}).get("fetch_status") == "passed"
    ]
    failed_dates = [
        trade_date
        for trade_date in expected_dates
        if coverage.get(trade_date, {}).get("fetch_status") == "failed"
    ]
    missing_dates = [trade_date for trade_date in expected_dates if trade_date not in coverage]
    status = "passed" if expected_dates and len(covered_dates) == len(expected_dates) else (
        "partial" if covered_dates else "blocked"
    )
    return {
        "source_id": source_id,
        "start_date": start,
        "end_date": end,
        "expected_date_count": len(expected_dates),
        "covered_date_count": len(covered_dates),
        "coverage_pct": round((len(covered_dates) / len(expected_dates)) * 100, 2) if expected_dates else 0.0,
        "missing_dates": missing_dates,
        "failed_dates": failed_dates,
        "event_count": int(event_row["event_count"] or 0),
        "status": status,
        "rows": [coverage[trade_date] for trade_date in expected_dates if trade_date in coverage],
    }


def refresh_limit_events(start_date: str, end_date: str) -> dict[str, Any]:
    result = fetch_limit_events(start_date, end_date)
    write_result = persist_limit_events(result)
    return {**result, "events": None, "write": write_result, "writes_performed": True}
