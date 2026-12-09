from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates, get_trade_calendar_quality
from app.db.connection import get_conn, init_db


_BREADTH_CORE_FIELDS = (
    "amount",
    "up_count",
    "down_count",
    "limit_up_count",
    "limit_down_count",
    "broken_board_count",
)
_BREADTH_CONTEXT_FIELDS = ("total_stock_count",)
_BREADTH_ALL_FIELDS = _BREADTH_CORE_FIELDS + _BREADTH_CONTEXT_FIELDS

_FIELD_LABELS = {
    "amount": "market_amount",
    "up_count": "up_count",
    "down_count": "down_count",
    "limit_up_count": "limit_up_count",
    "limit_down_count": "limit_down_count",
    "broken_board_count": "broken_board_count",
    "total_stock_count": "total_stock_count",
}


def _has_value(value: Any) -> bool:
    return value is not None and str(value).strip() != ""


def _fetch_rows(table: str, start_date: str | None, end_date: str | None) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if start_date:
        clauses.append("trade_date>=?")
        params.append(start_date)
    if end_date:
        clauses.append("trade_date<=?")
        params.append(end_date)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM {table}{where} ORDER BY trade_date ASC",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _breadth_field_profile(
    rows: list[dict[str, Any]],
    expected_dates: list[str],
) -> dict[str, Any]:
    rows_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        trade_date = str(row.get("trade_date") or "")
        if trade_date:
            rows_by_date[trade_date].append(row)

    field_present_dates: dict[str, list[str]] = {}
    field_missing_dates: dict[str, list[str]] = {}
    for field in _BREADTH_ALL_FIELDS:
        present = [
            trade_date
            for trade_date in expected_dates
            if any(_has_value(row.get(field)) for row in rows_by_date.get(trade_date, []))
        ]
        field_present_dates[field] = present
        field_missing_dates[field] = [
            trade_date for trade_date in expected_dates
            if trade_date in rows_by_date and trade_date not in present
        ]

    core_complete_dates = [
        trade_date
        for trade_date in expected_dates
        if trade_date in rows_by_date
        and all(trade_date in field_present_dates[field] for field in _BREADTH_CORE_FIELDS)
    ]
    observed_dates = sorted(rows_by_date)
    field_coverage = {
        field: round(len(field_present_dates[field]) / len(expected_dates) * 100, 2)
        if expected_dates else None
        for field in _BREADTH_ALL_FIELDS
    }
    return {
        "observed_dates": observed_dates,
        "field_present_dates": field_present_dates,
        "field_missing_dates": field_missing_dates,
        "field_coverage_pct": field_coverage,
        "core_complete_dates": core_complete_dates,
        "core_complete_date_count": len(core_complete_dates),
    }


def _snapshot_date_profile(rows: list[dict[str, Any]], expected_dates: list[str]) -> dict[str, Any]:
    rows_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        trade_date = str(row.get("trade_date") or "")
        if trade_date:
            rows_by_date[trade_date].append(row)

    non_passed_dates: list[str] = []
    for trade_date in expected_dates:
        date_rows = rows_by_date.get(trade_date, [])
        if date_rows and not any(str(row.get("market_status") or "") == "passed" for row in date_rows):
            non_passed_dates.append(trade_date)
    return {
        "observed_dates": sorted(rows_by_date),
        "non_passed_dates": non_passed_dates,
        "passed_dates": [
            trade_date for trade_date in expected_dates
            if any(str(row.get("market_status") or "") == "passed" for row in rows_by_date.get(trade_date, []))
        ],
    }


def _source_details(rows: list[dict[str, Any]], ingest_field: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        source_id = str(row.get("source_id") or "unknown")
        grouped[source_id].append(row)
    return [
        {
            "source_id": source_id,
            "row_count": len(source_rows),
            "min_business_date": min(str(row.get("trade_date")) for row in source_rows),
            "max_business_date": max(str(row.get("trade_date")) for row in source_rows),
            "latest_ingested_at": max(str(row.get(ingest_field) or "") for row in source_rows),
        }
        for source_id, source_rows in sorted(grouped.items())
    ]


def _status_from_coverage(
    *,
    expected_dates: list[str],
    observed_dates: list[str],
    complete_dates: list[str],
    no_data_reason: str,
) -> tuple[str, str]:
    if not expected_dates:
        return "pending", "trade_calendar_or_range_unavailable"
    if not observed_dates:
        return "failed", no_data_reason
    missing_dates = set(expected_dates) - set(observed_dates)
    incomplete_dates = set(expected_dates) - set(complete_dates)
    if not missing_dates and not incomplete_dates:
        return "passed", "all_expected_dates_and_fields_available"
    if len(complete_dates) == 0:
        return "failed", "no_complete_expected_dates"
    return "warning", "expected_dates_or_required_fields_incomplete"


def get_market_context_quality(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
) -> dict[str, Any]:
    """Return read-only quality evidence for the breadth/snapshot dependency chain."""

    calendar = get_trade_calendar_quality(market=market)
    effective_start, effective_end = start_date, end_date
    if not effective_start and not effective_end and calendar.get("max_trade_date"):
        effective_end = str(calendar["max_trade_date"])
        effective_start = (date.fromisoformat(effective_end) - timedelta(days=30)).isoformat()
    expected_dates = get_open_trade_dates(effective_start, effective_end, market=market) if effective_start and effective_end else []

    breadth_rows = _fetch_rows("market_breadth_daily_v2", effective_start, effective_end)
    snapshot_rows = _fetch_rows("market_snapshot_daily_v2", effective_start, effective_end)
    breadth_profile = _breadth_field_profile(breadth_rows, expected_dates)
    snapshot_profile = _snapshot_date_profile(snapshot_rows, expected_dates)
    breadth_dates = set(breadth_profile["observed_dates"])
    snapshot_dates = set(snapshot_profile["observed_dates"])
    breadth_complete_dates = set(breadth_profile["core_complete_dates"])
    expected_set = set(expected_dates)

    breadth_status, breadth_reason = _status_from_coverage(
        expected_dates=expected_dates,
        observed_dates=breadth_profile["observed_dates"],
        complete_dates=breadth_profile["core_complete_dates"],
        no_data_reason="market_breadth_no_data",
    )
    snapshot_status, snapshot_reason = _status_from_coverage(
        expected_dates=expected_dates,
        observed_dates=snapshot_profile["observed_dates"],
        complete_dates=[
            trade_date for trade_date in snapshot_profile["passed_dates"]
            if trade_date not in snapshot_profile["non_passed_dates"]
        ],
        no_data_reason="market_snapshot_no_data",
    )
    if snapshot_profile["non_passed_dates"] and snapshot_status == "passed":
        snapshot_status = "warning"
        snapshot_reason = "market_snapshot_quality_degraded"

    dependency_missing_dates = sorted(expected_set - breadth_complete_dates)
    if not expected_dates:
        dependency_status = "pending"
    elif not breadth_complete_dates:
        dependency_status = "failed"
    elif dependency_missing_dates:
        dependency_status = "warning"
    else:
        dependency_status = "passed"

    blocking_reasons: list[str] = []
    if breadth_status in {"failed", "warning"}:
        if expected_set - breadth_dates:
            blocking_reasons.append("market_breadth_date_coverage_incomplete")
        if expected_set - breadth_complete_dates:
            blocking_reasons.append("market_breadth_core_fields_incomplete")
    if snapshot_status in {"failed", "warning"}:
        if expected_set - snapshot_dates:
            blocking_reasons.append("market_snapshot_date_coverage_incomplete")
        if snapshot_profile["non_passed_dates"]:
            blocking_reasons.append("market_snapshot_quality_degraded")
    if dependency_status in {"failed", "warning"}:
        blocking_reasons.append("market_snapshot_breadth_dependency_incomplete")

    if not expected_dates:
        overall_status = "pending"
    elif breadth_status == "failed" or snapshot_status == "failed":
        overall_status = "failed"
    elif breadth_status != "passed" or snapshot_status != "passed" or dependency_status != "passed":
        overall_status = "warning"
    else:
        overall_status = "passed"

    breadth_quality = {
        "status": breadth_status,
        "status_reason": breadth_reason,
        "row_count": len(breadth_rows),
        "observed_date_count": len(breadth_dates),
        "covered_date_count": len(breadth_complete_dates),
        "expected_date_count": len(expected_dates),
        "missing_dates": sorted(expected_set - breadth_dates)[:500],
        "incomplete_dates": sorted((expected_set & breadth_dates) - breadth_complete_dates)[:500],
        "latest_business_date": max(breadth_dates) if breadth_dates else None,
        "latest_complete_date": max(breadth_complete_dates) if breadth_complete_dates else None,
        "latest_fetched_at": max((str(row.get("fetched_at") or "") for row in breadth_rows), default=None),
        "source_count": len({str(row.get("source_id") or "") for row in breadth_rows}),
        "source_details": _source_details(breadth_rows, "fetched_at"),
        "required_core_fields": list(_BREADTH_CORE_FIELDS),
        "optional_context_fields": list(_BREADTH_CONTEXT_FIELDS),
        "field_labels": _FIELD_LABELS,
        "field_coverage_pct": breadth_profile["field_coverage_pct"],
        "field_missing_dates": {
            field: dates[:200]
            for field, dates in breadth_profile["field_missing_dates"].items()
            if dates
        },
        "rule_note": "每个预期交易日至少有一个来源同时具备市场成交额、涨跌家数、涨跌停家数和炸板家数；total_stock_count仅作上下文字段。",
    }
    snapshot_quality = {
        "status": snapshot_status,
        "status_reason": snapshot_reason,
        "row_count": len(snapshot_rows),
        "observed_date_count": len(snapshot_dates),
        "covered_date_count": len(set(snapshot_profile["passed_dates"])),
        "expected_date_count": len(expected_dates),
        "missing_dates": sorted(expected_set - snapshot_dates)[:500],
        "non_passed_dates": snapshot_profile["non_passed_dates"][:500],
        "latest_business_date": max(snapshot_dates) if snapshot_dates else None,
        "latest_created_at": max((str(row.get("created_at") or "") for row in snapshot_rows), default=None),
        "snapshot_type_count": len({str(row.get("snapshot_type") or "") for row in snapshot_rows}),
        "dependency_status": dependency_status,
        "dependency_missing_dates": dependency_missing_dates[:500],
        "dependency_reasons": [
            "同一交易日需要先有完整市场宽度核心字段，市场快照才可作为完整上下文证据。"
        ] if dependency_status != "passed" else [],
        "rule_note": "市场快照按交易日和快照状态检查，并要求同日市场宽度核心字段完整；降级快照不会被当作正常。",
    }
    return {
        "market": market,
        "start_date": effective_start,
        "end_date": effective_end,
        "expected_dates": expected_dates[:500],
        "expected_date_count": len(expected_dates),
        "calendar_status": calendar.get("calendar_status"),
        "calendar_available": bool(calendar.get("open_date_count")),
        "read_only": True,
        "overall_status": overall_status,
        "blocking_reasons": blocking_reasons,
        "breadth": breadth_quality,
        "snapshot": snapshot_quality,
    }
