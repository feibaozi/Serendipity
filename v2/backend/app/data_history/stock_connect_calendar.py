"""Stock Connect applicability calendar for A-share history audits.

The A-share trade calendar and the Stock Connect calendar are different
business calendars.  The current two-year baseline is explicitly bounded and
uses the HKEX official holiday/suspension dates already verified during the
source audit.  No market-moneyflow value is fabricated for a non-applicable
date.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db


SOURCE_ID = "hkex/stock_connect_calendar"
DATA_VERSION = "stock_connect_calendar_v1"

# Dates are A-share open dates on which Stock Connect was unavailable.  The
# reason keys are stable audit labels; detailed evidence stays in raw_json.
STOCK_CONNECT_CLOSED_DATES: dict[str, str] = {
    "2024-09-06": "hkex_typhoon_signal_8",
    "2024-09-18": "hk_public_holiday_day_after_mid_autumn",
    "2024-10-11": "hk_public_holiday_chung_yeung",
    "2024-12-25": "hk_public_holiday_christmas_day",
    "2024-12-26": "hk_public_holiday_boxing_day",
    "2025-04-18": "hk_public_holiday_good_friday",
    "2025-04-21": "hk_public_holiday_easter_monday",
    "2025-07-01": "hk_public_holiday_hksar_establishment_day",
    "2025-10-29": "hk_public_holiday_chung_yeung",
    "2025-12-25": "hk_public_holiday_christmas_day",
    "2025-12-26": "hk_public_holiday_first_weekday_after_christmas_day",
    "2026-04-03": "hk_public_holiday_good_friday",
    "2026-04-07": "hk_public_holiday_day_following_easter_monday",
    "2026-05-25": "hk_public_holiday_day_following_buddhas_birthday",
    "2026-07-01": "hk_public_holiday_hksar_establishment_day",
}


def _fetched_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def _calendar_row(trade_date: str, *, fetched_at: str | None = None) -> dict[str, Any]:
    reason = STOCK_CONNECT_CLOSED_DATES.get(trade_date)
    status = "not_applicable" if reason else "active"
    payload = {
        "trade_date": trade_date,
        "cn_a_share_open": 1,
        "hk_market_open": 0 if reason else 1,
        "northbound_open": 0 if reason else 1,
        "southbound_open": 0 if reason else 1,
        "status": status,
        "closure_reason": reason,
        "source_id": SOURCE_ID,
        "data_version": DATA_VERSION,
        "evidence": "HKEX official Stock Connect holiday/session calendar and suspension notice",
    }
    return {
        **payload,
        "fetched_at": fetched_at or _fetched_at(),
        "quality_status": "verified",
        "raw_json": json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    }


def classify_stock_connect_date(trade_date: str) -> dict[str, Any]:
    """Classify one normalized A-share date without touching the database."""

    return _calendar_row(str(trade_date)[:10], fetched_at="")


def ensure_stock_connect_calendar(start_date: str, end_date: str) -> dict[str, Any]:
    """Materialize the audited Stock Connect calendar for A-share open dates."""

    dates = get_open_trade_dates(start_date, end_date, market="CN_A_SHARE")
    rows = [_calendar_row(trade_date) for trade_date in dates]
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO stock_connect_calendar_v2
            (trade_date, cn_a_share_open, hk_market_open, northbound_open,
             southbound_open, status, closure_reason, source_id, fetched_at,
             data_version, quality_status, raw_json)
            VALUES
            (:trade_date, :cn_a_share_open, :hk_market_open, :northbound_open,
             :southbound_open, :status, :closure_reason, :source_id, :fetched_at,
             :data_version, :quality_status, :raw_json)
            ON CONFLICT(trade_date) DO UPDATE SET
                cn_a_share_open=excluded.cn_a_share_open,
                hk_market_open=excluded.hk_market_open,
                northbound_open=excluded.northbound_open,
                southbound_open=excluded.southbound_open,
                status=excluded.status,
                closure_reason=excluded.closure_reason,
                source_id=excluded.source_id,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "start_date": dates[0] if dates else str(start_date)[:10],
        "end_date": dates[-1] if dates else str(end_date)[:10],
        "expected_date_count": len(dates),
        "written_count": len(rows),
        "not_applicable_date_count": sum(row["status"] == "not_applicable" for row in rows),
        "not_applicable_dates": [row["trade_date"] for row in rows if row["status"] == "not_applicable"],
        "source_id": SOURCE_ID,
        "data_version": DATA_VERSION,
    }


def list_stock_connect_calendar(start_date: str, end_date: str) -> list[dict[str, Any]]:
    """Read the materialized calendar; callers needing a no-write classification
    can use :func:`classify_stock_connect_date` instead.
    """

    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM stock_connect_calendar_v2
            WHERE trade_date>=? AND trade_date<=?
            ORDER BY trade_date
            """,
            (str(start_date)[:10], str(end_date)[:10]),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_stock_connect_applicable_dates(start_date: str, end_date: str) -> tuple[list[str], list[str]]:
    """Return (applicable_dates, not_applicable_dates) on the A-share calendar."""

    open_dates = get_open_trade_dates(start_date, end_date, market="CN_A_SHARE")
    not_applicable = [date for date in open_dates if date in STOCK_CONNECT_CLOSED_DATES]
    applicable = [date for date in open_dates if date not in STOCK_CONNECT_CLOSED_DATES]
    return applicable, not_applicable


__all__ = [
    "DATA_VERSION",
    "SOURCE_ID",
    "STOCK_CONNECT_CLOSED_DATES",
    "classify_stock_connect_date",
    "ensure_stock_connect_calendar",
    "get_stock_connect_applicable_dates",
    "list_stock_connect_calendar",
]
