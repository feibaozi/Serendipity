"""Bulk single-day price materialization for an explicit universe snapshot."""

from __future__ import annotations

import re
import time
from datetime import date, datetime
from typing import Any, Callable

from app.data_history.stock_daily import upsert_stock_daily_records, STOCK_DAILY_SOURCE_RELAY
from app.data_sources.tushare_quant import query_quant_df, quant_records
from app.data_sources import published_daily
from app.db.connection import get_conn, init_db


Reader = Callable[[str, dict[str, Any], str], list[dict[str, Any]]]
SOURCE_ID = STOCK_DAILY_SOURCE_RELAY
DATA_VERSION = "relay_get_v1"


def _parse_date(value: str | date | datetime, *, field_name: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}: {value!r}") from exc


def _code(value: Any) -> str:
    match = re.search(r"(\d{6})", str(value or "").strip().upper())
    return match.group(1) if match else str(value or "").strip()


def _default_reader(endpoint: str, params: dict[str, Any], fields: str) -> list[dict[str, Any]]:
    frame = query_quant_df(
        endpoint,
        params=params,
        fields=fields,
        page_size=500,
        max_pages=100,
        identity_fields=("ts_code", "trade_date"),
    )
    return [] if frame.empty else [dict(row) for row in quant_records(frame)]


def _included_codes(snapshot_id: str) -> set[str]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT stock_code FROM market_universe_member_v2 "
            "WHERE snapshot_id=? AND is_included=1 AND is_tradable=1",
            (snapshot_id,),
        ).fetchall()
        return {_code(row["stock_code"]) for row in rows}
    finally:
        conn.close()


def materialize_daily_price_snapshot(
    *,
    as_of_date: str | date | datetime,
    universe_snapshot_id: str | None = None,
    reader: Reader | None = None,
    write: bool = False,
    max_retries: int = 0,
) -> dict[str, Any]:
    """Fetch and optionally persist one full-market daily price slice.

    A snapshot scope is used only for coverage accounting. The persisted slice
    keeps every source row so other point-in-time scopes can reuse the same fact.
    """

    observed = _parse_date(as_of_date, field_name="as_of_date")
    scope = published_daily.shared_daily_scope(None, observed.isoformat(), observed.isoformat())
    if scope is not None:
        return {
            "as_of_date": observed.isoformat(), "source_id": SOURCE_ID, "data_version": DATA_VERSION,
            "source_error": None, "source_row_count": 0, "source_stock_count": 0,
            "missing_close_count": 0, "snapshot_id": universe_snapshot_id,
            "scope_member_count": None, "scope_observed_count": 0, "scope_missing_count": None,
            "scope_missing_codes": [], "quality_status": "partial", "source_quality_status": "partial",
            "persisted_quality_status": "partial", "write": None, "status": "partial",
            "skip_reason": scope.get("reason") or "old_daily_scope_requires_split",
            "route": scope, "requires_split": True, "writes_performed": False,
        }
    request = reader or _default_reader
    source_error: dict[str, Any] | None = None
    records: list[dict[str, Any]] = []
    safe_retries = max(0, min(int(max_retries), 5))
    for attempt in range(safe_retries + 1):
        try:
            records = request(
                "daily",
                {"trade_date": observed.strftime("%Y%m%d")},
                "ts_code,trade_date,open,high,low,pre_close,close,pct_chg,vol,amount",
            )
            source_error = None
            break
        except Exception as exc:
            source_error = {
                "error_type": exc.__class__.__name__,
                "error_message": str(exc)[:500],
                "attempts": attempt + 1,
            }
            if attempt < safe_retries:
                time.sleep(1.5 * (attempt + 1))
    if source_error and write:
        raise RuntimeError(
            "daily price materialization source failure: "
            f"{source_error['error_type']}: {source_error['error_message']}"
        )

    if any(_parse_date(row.get('trade_date'), field_name='trade date') != observed for row in records):
        raise ValueError('Daily price returned a different trade date')
    normalized_codes = {_code(row.get("ts_code") or row.get("stock_code")) for row in records}
    if len(normalized_codes) != len(records):
        raise ValueError('Daily price returned duplicate stock identities')
    missing_close_count = sum(1 for row in records if row.get("close") in (None, ""))
    included = _included_codes(universe_snapshot_id) if universe_snapshot_id else set()
    scope_missing = sorted(included - normalized_codes) if included else []
    quality_status = (
        "passed"
        if records and not missing_close_count and not source_error and (not included or not scope_missing)
        else "partial"
    )
    source_quality_status = "passed" if records and not missing_close_count and not source_error else "partial"
    receipt = records[0].get('_source', {}) if records else {}
    source_id = receipt.get('source_id', SOURCE_ID)
    data_version = receipt.get('transport', DATA_VERSION)
    result: dict[str, Any] = {
        "as_of_date": observed.isoformat(),
        "source_id": source_id,
        "data_version": data_version,
        "source_error": source_error,
        "source_row_count": len(records),
        "source_stock_count": len(normalized_codes),
        "missing_close_count": missing_close_count,
        "snapshot_id": universe_snapshot_id,
        "scope_member_count": len(included) if included else None,
        "scope_observed_count": len(included & normalized_codes) if included else None,
        "scope_missing_count": len(scope_missing) if included else None,
        "scope_missing_codes": scope_missing[:100],
        "quality_status": quality_status,
        "source_quality_status": source_quality_status,
        "persisted_quality_status": source_quality_status,
        "write": None,
    }
    if write:
        result["write"] = upsert_stock_daily_records(
            records,
            source_id=source_id,
            data_version=data_version,
            # A missing member is a scope-coverage issue, not evidence that
            # every source row for the date is low quality. Keep the source
            # fact strict and expose the scope gap separately above.
            quality_status=source_quality_status,
        )
    return result
