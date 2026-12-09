"""Auditable historical overseas commodity and macro facts.

Overseas series use the provider's observation calendar. They must not be
validated against the CN A-share trading calendar because holidays and
weekends differ between providers and markets.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from app.db.connection import get_conn, init_db


COMMODITY_SOURCE_ID = "akshare/futures_foreign_hist"
MACRO_SOURCE_ID = "fred/DGS10"
DATA_VERSION = "overseas_facts_v2"
OBSERVATION_CALENDAR_RULE = "source_observed"
COMMODITY_SERIES = {
    "GC": "COMEX黄金",
    "SI": "COMEX白银",
    "HG": "COMEX铜",
    "CL": "NYMEX原油",
}
MACRO_SERIES = {"DGS10": "美国10年期国债收益率"}
SERIES_CATALOG = (
    {
        "series_id": "GC",
        "series_name": COMMODITY_SERIES["GC"],
        "category": "commodity",
        "frequency": "daily",
        "value_unit": "source_native",
        "source_id": COMMODITY_SOURCE_ID,
        "fields": ["open", "high", "low", "close", "volume", "position", "settlement"],
        "coverage_rule": OBSERVATION_CALENDAR_RULE,
    },
    {
        "series_id": "SI",
        "series_name": COMMODITY_SERIES["SI"],
        "category": "commodity",
        "frequency": "daily",
        "value_unit": "source_native",
        "source_id": COMMODITY_SOURCE_ID,
        "fields": ["open", "high", "low", "close", "volume", "position", "settlement"],
        "coverage_rule": OBSERVATION_CALENDAR_RULE,
    },
    {
        "series_id": "HG",
        "series_name": COMMODITY_SERIES["HG"],
        "category": "commodity",
        "frequency": "daily",
        "value_unit": "source_native",
        "source_id": COMMODITY_SOURCE_ID,
        "fields": ["open", "high", "low", "close", "volume", "position", "settlement"],
        "coverage_rule": OBSERVATION_CALENDAR_RULE,
    },
    {
        "series_id": "CL",
        "series_name": COMMODITY_SERIES["CL"],
        "category": "commodity",
        "frequency": "daily",
        "value_unit": "source_native",
        "source_id": COMMODITY_SOURCE_ID,
        "fields": ["open", "high", "low", "close", "volume", "position", "settlement"],
        "coverage_rule": OBSERVATION_CALENDAR_RULE,
    },
    {
        "series_id": "DGS10",
        "series_name": MACRO_SERIES["DGS10"],
        "category": "macro",
        "frequency": "daily",
        "value_unit": "percent",
        "source_id": MACRO_SOURCE_ID,
        "fields": ["value"],
        "coverage_rule": OBSERVATION_CALENDAR_RULE,
    },
)


def _date_text(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    elif len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid date: {value!r}") from exc


def _window(start_date: Any, end_date: Any) -> tuple[str, str]:
    start = _date_text(start_date)
    end = _date_text(end_date)
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    return start, end


def _calendar_dates(start_date: str, end_date: str) -> list[str]:
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    return [(start + timedelta(days=offset)).isoformat() for offset in range((end - start).days + 1)]


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        number = float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _is_missing_observation(value: Any) -> bool:
    if value is None or value in ("", "-", "NaT"):
        return True
    try:
        return not math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _raw_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fetched_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_commodity_record(
    record: dict[str, Any],
    *,
    series_id: str,
    series_name: str,
    source_id: str = COMMODITY_SOURCE_ID,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("commodity record must be an object")
    trade_date = _date_text(record.get("date") or record.get("trade_date"))
    if not series_id:
        raise ValueError("series_id is required")
    close = _number(record.get("close"))
    if close is None:
        raise ValueError("commodity close is required and must be numeric")
    return {
        "trade_date": trade_date,
        "series_id": series_id,
        "series_name": series_name,
        "open": _number(record.get("open")),
        "high": _number(record.get("high")),
        "low": _number(record.get("low")),
        "close": close,
        "volume": _number(record.get("volume")),
        "position": _number(record.get("position")),
        "settlement": _number(record.get("settlement")),
        "value_unit": "source_native",
        "source_id": source_id,
        "fetched_at": fetched_at or _fetched_at(),
        "data_version": DATA_VERSION,
        "quality_status": "passed",
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }


def normalize_macro_record(
    record: dict[str, Any],
    *,
    series_id: str,
    series_name: str,
    source_id: str = MACRO_SOURCE_ID,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("macro record must be an object")
    value = _number(record.get("value"))
    if value is None:
        raise ValueError("macro value is required and must be numeric")
    return {
        "trade_date": _date_text(record.get("date") or record.get("trade_date")),
        "series_id": series_id,
        "series_name": series_name,
        "value": value,
        "value_unit": "percent",
        "source_id": source_id,
        "fetched_at": fetched_at or _fetched_at(),
        "data_version": DATA_VERSION,
        "quality_status": "passed",
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }


def _in_window(trade_date: str, start_date: str, end_date: str) -> bool:
    return start_date <= trade_date <= end_date


def _frame_records(frame: Any) -> list[dict[str, Any]]:
    if frame is None or bool(getattr(frame, "empty", False)):
        return []
    return frame.to_dict("records")


def _normalize_source_rows(
    raw_rows: list[dict[str, Any]],
    normalizer: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    start_date: str,
    end_date: str,
) -> tuple[list[dict[str, Any]], int, int]:
    by_date: dict[str, dict[str, Any]] = {}
    invalid_count = 0
    duplicate_count = 0
    for raw_row in raw_rows:
        try:
            row = normalizer(raw_row)
        except (TypeError, ValueError, KeyError):
            invalid_count += 1
            continue
        if not _in_window(row["trade_date"], start_date, end_date):
            continue
        if row["trade_date"] in by_date:
            duplicate_count += 1
        by_date[row["trade_date"]] = row
    return [by_date[key] for key in sorted(by_date)], invalid_count, duplicate_count


def _classify_source_result(row_count: int, invalid_count: int, duplicate_count: int) -> str:
    if row_count == 0:
        return "partial" if invalid_count else "normal_empty"
    return "partial" if invalid_count or duplicate_count else "passed"


def _quality_flags(status: str, invalid_count: int, duplicate_count: int) -> list[str]:
    flags: list[str] = []
    if status == "normal_empty":
        flags.append("normal_empty")
    if invalid_count:
        flags.append("invalid_rows_dropped")
    if duplicate_count:
        flags.append("duplicate_dates_collapsed")
    return flags


def get_overseas_fact_catalog() -> list[dict[str, Any]]:
    return [dict(item, fields=list(item["fields"])) for item in SERIES_CATALOG]


def fetch_overseas_facts(start_date: str, end_date: str) -> dict[str, Any]:
    start, end = _window(start_date, end_date)
    commodity_rows: list[dict[str, Any]] = []
    macro_rows: list[dict[str, Any]] = []
    source_results: list[dict[str, Any]] = []
    try:
        import akshare as ak
    except Exception as exc:
        ak = None
        import_error = str(exc)
    else:
        import_error = None

    for series_id, series_name in COMMODITY_SERIES.items():
        if ak is None:
            source_results.append({
                "source_id": COMMODITY_SOURCE_ID,
                "series_id": series_id,
                "coverage_rule": OBSERVATION_CALENDAR_RULE,
                "status": "failed",
                "row_count": 0,
                "observed_dates": [],
                "invalid_row_count": 0,
                "duplicate_row_count": 0,
                "quality_flags": ["provider_import_failed"],
                "error_message": import_error,
            })
            continue
        try:
            frame = ak.futures_foreign_hist(symbol=series_id)
            rows, invalid_count, duplicate_count = _normalize_source_rows(
                _frame_records(frame),
                lambda row: normalize_commodity_record(row, series_id=series_id, series_name=series_name),
                start_date=start,
                end_date=end,
            )
            commodity_rows.extend(rows)
            observed_dates = [row["trade_date"] for row in rows]
            status = _classify_source_result(len(rows), invalid_count, duplicate_count)
            source_results.append({
                "source_id": COMMODITY_SOURCE_ID,
                "series_id": series_id,
                "coverage_rule": OBSERVATION_CALENDAR_RULE,
                "status": status,
                "row_count": len(rows),
                "observed_dates": observed_dates,
                "invalid_row_count": invalid_count,
                "duplicate_row_count": duplicate_count,
                "quality_flags": _quality_flags(status, invalid_count, duplicate_count),
                "error_message": None,
            })
        except Exception as exc:
            source_results.append({
                "source_id": COMMODITY_SOURCE_ID,
                "series_id": series_id,
                "coverage_rule": OBSERVATION_CALENDAR_RULE,
                "status": "failed",
                "row_count": 0,
                "observed_dates": [],
                "invalid_row_count": 0,
                "duplicate_row_count": 0,
                "quality_flags": ["provider_request_failed"],
                "error_message": str(exc)[:300],
            })

    try:
        from pandas_datareader import data as pdr

        frame = pdr.DataReader("DGS10", "fred", date.fromisoformat(start), date.fromisoformat(end))
        raw_rows = [
            {"date": index, "value": value}
            for index, value in frame["DGS10"].items()
            if not _is_missing_observation(value)
        ] if frame is not None and not frame.empty else []
        rows, invalid_count, duplicate_count = _normalize_source_rows(
            raw_rows,
            lambda row: normalize_macro_record(row, series_id="DGS10", series_name=MACRO_SERIES["DGS10"]),
            start_date=start,
            end_date=end,
        )
        macro_rows.extend(rows)
        observed_dates = [row["trade_date"] for row in rows]
        status = _classify_source_result(len(rows), invalid_count, duplicate_count)
        source_results.append({
            "source_id": MACRO_SOURCE_ID,
            "series_id": "DGS10",
            "coverage_rule": OBSERVATION_CALENDAR_RULE,
            "status": status,
            "row_count": len(rows),
            "observed_dates": observed_dates,
            "invalid_row_count": invalid_count,
            "duplicate_row_count": duplicate_count,
            "quality_flags": _quality_flags(status, invalid_count, duplicate_count),
            "error_message": None,
        })
    except Exception as exc:
        source_results.append({
            "source_id": MACRO_SOURCE_ID,
            "series_id": "DGS10",
            "coverage_rule": OBSERVATION_CALENDAR_RULE,
            "status": "failed",
            "row_count": 0,
            "observed_dates": [],
            "invalid_row_count": 0,
            "duplicate_row_count": 0,
            "quality_flags": ["provider_request_failed"],
            "error_message": str(exc)[:300],
        })

    statuses = [item["status"] for item in source_results]
    status = (
        "failed"
        if statuses and all(item == "failed" for item in statuses)
        else "partial"
        if any(item in {"failed", "partial"} for item in statuses)
        else "passed"
    )
    quality_state = "normal_empty" if statuses and all(item in {"normal_empty", "passed"} for item in statuses) and any(item == "normal_empty" for item in statuses) else status
    return {
        "start_date": start,
        "end_date": end,
        "coverage_dates": _calendar_dates(start, end),
        "source_results": source_results,
        "commodity_rows": commodity_rows,
        "macro_rows": macro_rows,
        "status": status,
        "quality_state": quality_state,
        "writes_performed": False,
    }


def persist_overseas_facts(result: dict[str, Any]) -> dict[str, Any]:
    start, end = _window(result.get("start_date"), result.get("end_date"))
    init_db()
    conn = get_conn()
    fetched_at = _fetched_at()
    coverage_dates = result.get("coverage_dates") or _calendar_dates(start, end)
    try:
        conn.executemany(
            """
            INSERT INTO overseas_commodity_daily_v2
            (trade_date,series_id,series_name,open,high,low,close,volume,position,settlement,
             value_unit,source_id,fetched_at,data_version,quality_status,raw_hash,raw_json)
            VALUES (:trade_date,:series_id,:series_name,:open,:high,:low,:close,:volume,:position,:settlement,
                    :value_unit,:source_id,:fetched_at,:data_version,:quality_status,:raw_hash,:raw_json)
            ON CONFLICT(trade_date,series_id,source_id) DO UPDATE SET
              series_name=excluded.series_name,open=excluded.open,high=excluded.high,low=excluded.low,
              close=excluded.close,volume=excluded.volume,position=excluded.position,settlement=excluded.settlement,
              value_unit=excluded.value_unit,fetched_at=excluded.fetched_at,data_version=excluded.data_version,
              quality_status=excluded.quality_status,raw_hash=excluded.raw_hash,raw_json=excluded.raw_json
            """,
            [{**row, "fetched_at": fetched_at} for row in result.get("commodity_rows") or []],
        )
        conn.executemany(
            """
            INSERT INTO macro_series_daily_v2
            (trade_date,series_id,series_name,value,value_unit,source_id,fetched_at,data_version,quality_status,raw_hash,raw_json)
            VALUES (:trade_date,:series_id,:series_name,:value,:value_unit,:source_id,:fetched_at,:data_version,:quality_status,:raw_hash,:raw_json)
            ON CONFLICT(trade_date,series_id,source_id) DO UPDATE SET
              series_name=excluded.series_name,value=excluded.value,value_unit=excluded.value_unit,
              fetched_at=excluded.fetched_at,data_version=excluded.data_version,quality_status=excluded.quality_status,
              raw_hash=excluded.raw_hash,raw_json=excluded.raw_json
            """,
            [{**row, "fetched_at": fetched_at} for row in result.get("macro_rows") or []],
        )
        coverage_rows = []
        for item in result.get("source_results") or []:
            observed = set(item.get("observed_dates") or [])
            item_status = item.get("status")
            for trade_date in coverage_dates:
                if trade_date in observed:
                    fetch_status = "partial" if item_status == "partial" else "passed"
                elif item_status == "failed":
                    fetch_status = "failed"
                else:
                    fetch_status = "normal_empty"
                coverage_rows.append({
                    "trade_date": trade_date,
                    "series_id": item["series_id"],
                    "source_id": item["source_id"],
                    "fetch_status": fetch_status,
                    "row_count": 1 if trade_date in observed else 0,
                    "fetched_at": fetched_at,
                    "quality_status": fetch_status,
                    "error_message": item.get("error_message") if fetch_status in {"failed", "partial"} else None,
                })
        conn.executemany(
            """
            INSERT INTO overseas_fact_coverage_v2
            (trade_date,series_id,source_id,fetch_status,row_count,fetched_at,quality_status,error_message)
            VALUES (:trade_date,:series_id,:source_id,:fetch_status,:row_count,:fetched_at,:quality_status,:error_message)
            ON CONFLICT(trade_date,series_id,source_id) DO UPDATE SET
              fetch_status=excluded.fetch_status,row_count=excluded.row_count,fetched_at=excluded.fetched_at,
              quality_status=excluded.quality_status,error_message=excluded.error_message
            """,
            coverage_rows,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "commodity_rows": len(result.get("commodity_rows") or []),
        "macro_rows": len(result.get("macro_rows") or []),
        "coverage_rows": len(coverage_dates) * len(result.get("source_results") or []),
        "status": result.get("status"),
        "quality_state": result.get("quality_state") or result.get("status"),
        "writes_performed": True,
    }


def get_overseas_fact_coverage(start_date: str, end_date: str, *, series_id: str | None = None) -> dict[str, Any]:
    start, end = _window(start_date, end_date)
    if series_id and series_id not in {item["series_id"] for item in SERIES_CATALOG}:
        raise ValueError(f"Unknown overseas fact series: {series_id}")
    expected_dates = _calendar_dates(start, end)
    init_db()
    conn = get_conn()
    try:
        if series_id:
            rows = conn.execute(
                "SELECT * FROM overseas_fact_coverage_v2 WHERE series_id=? AND trade_date>=? AND trade_date<=? ORDER BY trade_date",
                (series_id, start, end),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM overseas_fact_coverage_v2 WHERE trade_date>=? AND trade_date<=? ORDER BY series_id,trade_date",
                (start, end),
            ).fetchall()
    finally:
        conn.close()
    by_series: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_series.setdefault(str(row["series_id"]), []).append(dict(row))
    catalog_by_id = {item["series_id"]: item for item in SERIES_CATALOG}
    result: dict[str, dict[str, Any]] = {}
    series_ids = [series_id] if series_id else [item["series_id"] for item in SERIES_CATALOG]
    for item_series in series_ids:
        item_rows = by_series.get(item_series, [])
        indexed = {str(row["trade_date"]): row for row in item_rows}
        observed = [d for d in expected_dates if indexed.get(d, {}).get("row_count", 0) > 0]
        normal_empty = [d for d in expected_dates if indexed.get(d, {}).get("fetch_status") == "normal_empty"]
        partial = [d for d in expected_dates if indexed.get(d, {}).get("fetch_status") == "partial"]
        failed = [d for d in expected_dates if indexed.get(d, {}).get("fetch_status") == "failed"]
        missing = [d for d in expected_dates if d not in indexed]
        if not item_rows or (failed and not observed):
            item_status = "blocked"
        elif missing or partial or failed:
            item_status = "partial"
        else:
            item_status = "passed"
        resolved_count = len(observed) + len(normal_empty)
        result[item_series] = {
            "series_id": item_series,
            "series_name": catalog_by_id[item_series]["series_name"],
            "source_id": catalog_by_id[item_series]["source_id"],
            "coverage_rule": catalog_by_id[item_series]["coverage_rule"],
            "expected_date_count": len(expected_dates),
            "checked_date_count": len(item_rows),
            "covered_date_count": len(observed),
            "observed_date_count": len(observed),
            "normal_empty_date_count": len(normal_empty),
            "resolved_date_count": resolved_count,
            "coverage_pct": round(len(observed) / len(expected_dates) * 100, 2) if expected_dates else 0.0,
            "resolution_pct": round(resolved_count / len(expected_dates) * 100, 2) if expected_dates else 0.0,
            "missing_dates": missing,
            "normal_empty_dates": normal_empty,
            "partial_dates": partial,
            "failed_dates": failed,
            "status": item_status,
        }
    statuses = [item["status"] for item in result.values()]
    aggregate_status = (
        "passed"
        if statuses and all(status == "passed" for status in statuses)
        else "partial"
        if any(status in {"passed", "partial"} for status in statuses)
        else "blocked"
    )
    return {
        "start_date": start,
        "end_date": end,
        "expected_date_count": len(expected_dates),
        "coverage_rule": OBSERVATION_CALENDAR_RULE,
        "status": aggregate_status,
        "by_series": result,
    }


__all__ = [
    "fetch_overseas_facts",
    "get_overseas_fact_catalog",
    "get_overseas_fact_coverage",
    "normalize_commodity_record",
    "normalize_macro_record",
    "persist_overseas_facts",
]
