"""Choice fixed-catalog historical coverage and batch selection.

This module only plans historical source-fact work. It does not switch any
downstream reader and it never treats a missing observation as an empty board.
"""

from __future__ import annotations

from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db
from app.market_universe.choice_sector_import import EXPECTED_CHOICE_SECTOR_COUNT


def _normalise_date(value: str) -> str:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if len(raw) != 10:
        raise ValueError(f"invalid date: {value!r}")
    return raw


def get_choice_history_coverage(
    *,
    start_date: str,
    end_date: str,
    expected_sector_count: int = EXPECTED_CHOICE_SECTOR_COUNT,
) -> dict[str, Any]:
    """Return the official-date coverage of the Choice observation ledger."""

    start = _normalise_date(start_date)
    end = _normalise_date(end_date)
    if start > end:
        raise ValueError("start_date must not be after end_date")
    if expected_sector_count < 1:
        raise ValueError("expected_sector_count must be positive")

    open_dates = get_open_trade_dates(start, end, market="CN_A_SHARE")
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT as_of_date,
                   COUNT(DISTINCT sector_code) AS observed_sector_count,
                   COALESCE(SUM(CASE WHEN is_accounted=1 THEN 1 ELSE 0 END), 0)
                       AS accounted_sector_count,
                   COALESCE(SUM(CASE WHEN source_status IN ('retryable_error', 'source_failed', 'response_invalid')
                                     THEN 1 ELSE 0 END), 0) AS failed_sector_count
            FROM choice_sector_observation_v2
            WHERE as_of_date>=? AND as_of_date<=?
            GROUP BY as_of_date
            ORDER BY as_of_date
            """,
            (start, end),
        ).fetchall()
    finally:
        conn.close()

    by_date = {str(row["as_of_date"]): dict(row) for row in rows}
    date_rows: list[dict[str, Any]] = []
    covered_dates: list[str] = []
    missing_dates: list[str] = []
    partial_dates: list[str] = []
    for trade_date in open_dates:
        row = by_date.get(trade_date, {})
        observed = int(row.get("observed_sector_count") or 0)
        accounted = int(row.get("accounted_sector_count") or 0)
        failed = int(row.get("failed_sector_count") or 0)
        complete = observed == expected_sector_count and accounted == expected_sector_count and failed == 0
        state = "covered" if complete else "partial" if observed else "missing"
        item = {
            "trade_date": trade_date,
            "expected_sector_count": expected_sector_count,
            "observed_sector_count": observed,
            "accounted_sector_count": accounted,
            "failed_sector_count": failed,
            "status": state,
        }
        date_rows.append(item)
        if complete:
            covered_dates.append(trade_date)
        else:
            missing_dates.append(trade_date)
            if observed:
                partial_dates.append(trade_date)

    return {
        "source_id": "choice/sector",
        "start_date": start,
        "end_date": end,
        "expected_trade_date_count": len(open_dates),
        "covered_trade_date_count": len(covered_dates),
        "missing_trade_date_count": len(missing_dates),
        "partial_trade_date_count": len(partial_dates),
        "coverage_rate": (len(covered_dates) / len(open_dates)) if open_dates else 0.0,
        "covered_dates": covered_dates,
        "missing_dates": missing_dates,
        "partial_dates": partial_dates,
        "dates": date_rows,
        "status": "passed" if open_dates and not missing_dates else "partial" if open_dates else "blocked",
    }


def select_choice_history_batch(
    coverage: dict[str, Any],
    *,
    batch_size: int = 1,
    offset: int = 0,
) -> list[str]:
    """Select a resumable batch from the currently missing official dates."""

    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    if offset < 0:
        raise ValueError("offset must be non-negative")
    missing = list(coverage.get("missing_dates") or [])
    return missing[offset : offset + batch_size]


__all__ = ["get_choice_history_coverage", "select_choice_history_batch"]
