from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db


OFFICIAL_HISTORY_START_DATE = "2024-09-01"
_CORE_OFFICIAL_FACT_TABLES = (
    ("stock_daily_v2", "trade_date"),
    ("sector_daily_v2", "trade_date"),
    ("market_breadth_daily_v2", "trade_date"),
    ("market_moneyflow_daily_v2", "trade_date"),
    ("market_snapshot_daily_v2", "trade_date"),
    ("market_environment_snapshot_v2", "trade_date"),
)


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    elif len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    elif "/" in raw:
        parts = raw.split("/")
        if len(parts) == 3:
            raw = "-".join(part.zfill(2) for part in parts)
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade_date: {value!r}") from exc


def _to_bool(value: Any) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return 1 if value else 0
    return 1 if str(value or "").strip().lower() in {"1", "true", "open", "yes", "y"} else 0


def _fetched_at(value: str | None) -> str:
    return value or datetime.now(timezone.utc).isoformat()


def _raw_json(record: dict[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))


def normalize_trade_calendar_record(
    record: dict[str, Any],
    *,
    source_id: str,
    market: str = "CN_A_SHARE",
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("trade calendar record must be an object")
    if not source_id:
        raise ValueError("source_id is required")
    raw_date = record.get("trade_date") or record.get("cal_date") or record.get("date") or record.get("日期")
    return {
        "trade_date": _normalize_date(raw_date),
        "market": str(market or "CN_A_SHARE").strip() or "CN_A_SHARE",
        "is_open": _to_bool(record.get("is_open", record.get("open", 1))),
        "source_id": source_id,
        "fetched_at": _fetched_at(fetched_at),
        "data_version": data_version,
        "quality_status": quality_status,
        "raw_json": _raw_json(record),
    }


def upsert_trade_calendar_records(
    records: list[dict[str, Any]],
    *,
    source_id: str,
    market: str = "CN_A_SHARE",
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not source_id:
        raise ValueError("source_id is required")
    normalized: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for index, record in enumerate(records or []):
        try:
            normalized.append(
                normalize_trade_calendar_record(
                    record,
                    source_id=source_id,
                    market=market,
                    fetched_at=fetched_at,
                    data_version=data_version,
                    quality_status=quality_status,
                )
            )
        except ValueError as exc:
            skipped.append({"index": str(index), "reason": str(exc)})

    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO trade_calendar_v2
            (trade_date, market, is_open, source_id, fetched_at, data_version,
             quality_status, raw_json)
            VALUES
            (:trade_date, :market, :is_open, :source_id, :fetched_at, :data_version,
             :quality_status, :raw_json)
            ON CONFLICT(trade_date, market, source_id) DO UPDATE SET
                is_open=excluded.is_open,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            normalized,
        )
        conn.commit()
    finally:
        conn.close()

    dates = [row["trade_date"] for row in normalized]
    return {
        "source_id": source_id,
        "market": market,
        "received_count": len(records or []),
        "written_count": len(normalized),
        "skipped_count": len(skipped),
        "skipped": skipped,
        "row_count": len(normalized),
        "open_count": sum(row["is_open"] for row in normalized),
        "min_trade_date": min(dates) if dates else None,
        "max_trade_date": max(dates) if dates else None,
    }


def list_trade_calendar_records(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
    source_id: str | None = None,
    open_only: bool = True,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    init_db()
    clauses = ["market=?"]
    params: list[Any] = [market]
    if start_date:
        clauses.append("trade_date>=?")
        params.append(_normalize_date(start_date))
    if end_date:
        clauses.append("trade_date<=?")
        params.append(_normalize_date(end_date))
    if source_id:
        clauses.append("source_id=?")
        params.append(source_id)
    if open_only:
        clauses.append("is_open=1")
    safe_limit = max(1, min(int(limit), 10000))
    params.append(safe_limit)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM trade_calendar_v2 WHERE {' AND '.join(clauses)} "
            "ORDER BY trade_date ASC, source_id LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_trade_calendar_quality(*, market: str = "CN_A_SHARE") -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        summary = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   COUNT(DISTINCT source_id) AS source_count,
                   SUM(CASE WHEN is_open=1 THEN 1 ELSE 0 END) AS open_row_count,
                   COUNT(DISTINCT CASE WHEN is_open=1 THEN trade_date END) AS open_date_count,
                   MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date,
                   MAX(fetched_at) AS latest_fetched_at
            FROM trade_calendar_v2
            WHERE market=?
            """,
            (market,),
        ).fetchone()
        quality_rows = conn.execute(
            """
            SELECT quality_status, COUNT(*) AS row_count
            FROM trade_calendar_v2
            WHERE market=?
            GROUP BY quality_status
            ORDER BY quality_status
            """,
            (market,),
        ).fetchall()
        source_rows = conn.execute(
            """
            SELECT source_id, COUNT(*) AS row_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   COUNT(DISTINCT CASE WHEN is_open=1 THEN trade_date END) AS open_date_count,
                   MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date,
                   MAX(fetched_at) AS latest_fetched_at
            FROM trade_calendar_v2
            WHERE market=?
            GROUP BY source_id
            ORDER BY source_id
            """,
            (market,),
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    for key in ("row_count", "date_count", "source_count", "open_row_count", "open_date_count"):
        result[key] = result.get(key) or 0
    result["market"] = market
    result["quality_counts"] = [dict(row) for row in quality_rows]
    result["sources"] = [dict(row) for row in source_rows]
    result["calendar_status"] = "ready" if result.get("open_date_count") else "pending"
    return result


def get_official_history_scope(*, market: str = "CN_A_SHARE") -> dict[str, Any]:
    """Return the single official date scope used by full-history quality checks.

    The configured start is inclusive. The effective start is the first open
    date present in the calendar, so a weekend or holiday before that date is
    never reported as a source-data gap.
    """

    calendar = get_trade_calendar_quality(market=market)
    configured_start = OFFICIAL_HISTORY_START_DATE
    calendar_end = str(calendar.get("max_trade_date") or "").strip()
    if not calendar_end:
        return {
            "market": market,
            "configured_start_date": configured_start,
            "start_date": None,
            "end_date": None,
            "calendar_status": calendar.get("calendar_status") or "pending",
            "calendar_available": False,
            "expected_date_count": 0,
        }

    calendar_open_dates = get_open_trade_dates(configured_start, calendar_end, market=market)
    if not calendar_open_dates:
        return {
            "market": market,
            "configured_start_date": configured_start,
            "start_date": None,
            "end_date": None,
            "calendar_latest_date": calendar_end,
            "core_fact_latest_dates": {},
            "settlement_rule": "calendar_only",
            "calendar_status": calendar.get("calendar_status") or "pending",
            "calendar_available": False,
            "expected_date_count": 0,
        }

    init_db()
    conn = get_conn()
    try:
        latest_dates: dict[str, str] = {}
        for table, date_column in _CORE_OFFICIAL_FACT_TABLES:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            if not exists:
                continue
            row = conn.execute(
                f"SELECT MAX({date_column}) AS latest_date FROM {table}"
            ).fetchone()
            latest = str(row["latest_date"] or "").strip() if row else ""
            if latest:
                latest_dates[table] = latest[:10]
    finally:
        conn.close()

    settled_end = min(
        [calendar_open_dates[-1], *latest_dates.values()]
    ) if latest_dates else calendar_open_dates[-1]
    open_dates = get_open_trade_dates(configured_start, settled_end, market=market)
    return {
        "market": market,
        "configured_start_date": configured_start,
        "start_date": open_dates[0] if open_dates else None,
        "end_date": open_dates[-1] if open_dates else None,
        "calendar_latest_date": calendar_open_dates[-1],
        "core_fact_latest_dates": latest_dates,
        "settlement_rule": "min_core_fact_latest_date",
        "calendar_status": calendar.get("calendar_status") or "pending",
        "calendar_available": bool(open_dates),
        "expected_date_count": len(open_dates),
    }


def get_open_trade_dates(
    start_date: str,
    end_date: str,
    *,
    market: str = "CN_A_SHARE",
) -> list[str]:
    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT trade_date
            FROM trade_calendar_v2
            WHERE market=? AND is_open=1 AND trade_date>=? AND trade_date<=?
            ORDER BY trade_date
            """,
            (market, start, end),
        ).fetchall()
        return [str(row["trade_date"]) for row in rows]
    finally:
        conn.close()


def refresh_trade_calendar(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
) -> dict[str, Any]:
    from app.data_sources.router import read_category

    result = read_category(
        "trade_calendar",
        start_date=start_date,
        end_date=end_date,
        limit=5000,
    )
    if not result.get("ok"):
        return {
            "ok": False,
            "error": result.get("error") or "trade calendar source failed",
            "attempted_sources": (result.get("data") or {}).get("attempted_sources", []),
        }
    payload = result.get("data") or {}
    source = payload.get("source") or {}
    source_id = str(source.get("source_id") or "unknown/trade_calendar")
    write_result = upsert_trade_calendar_records(
        payload.get("records") or [],
        source_id=source_id,
        market=market,
        quality_status="passed",
    )
    return {
        "ok": True,
        "source_id": source_id,
        "source": source,
        "write": write_result,
        "quality_flags": payload.get("quality_flags") or [],
        "attempted_sources": payload.get("attempted_sources") or [],
    }
