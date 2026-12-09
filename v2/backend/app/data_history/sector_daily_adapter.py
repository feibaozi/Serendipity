"""Governed Tushare sector-daily adapter for the V2 fact table."""

from __future__ import annotations

from typing import Any

from app.data_history.sector_daily import upsert_sector_daily_records
from app.db.connection import get_conn, init_db
from app.data_history.source_governance import require_approved_baseline
from app.data_sources.router import read_source


PRIMARY_SECTOR_DAILY_SOURCE = "tushare/ths_daily"


def _filter_to_target_catalog(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Keep only sector daily rows present in the current A-share catalog."""

    codes = {
        str(row.get("sector_code") or row.get("board_code") or row.get("ts_code") or "").strip()
        for row in records
    }
    codes.discard("")
    if not codes:
        return [], 0
    init_db()
    conn = get_conn()
    try:
        placeholders = ",".join("?" for _ in codes)
        rows = conn.execute(
            f"SELECT sector_code FROM sector_registry_v2 "
            f"WHERE market='CN_A_SHARE' AND sector_code IN ({placeholders})",
            sorted(codes),
        ).fetchall()
    finally:
        conn.close()
    allowed = {str(row["sector_code"]) for row in rows}
    filtered = [
        row for row in records
        if str(row.get("sector_code") or row.get("board_code") or row.get("ts_code") or "").strip() in allowed
    ]
    return filtered, len(records) - len(filtered)


def _target_catalog_codes() -> set[str]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT sector_code FROM sector_registry_v2 WHERE market='CN_A_SHARE'"
        ).fetchall()
    finally:
        conn.close()
    return {str(row["sector_code"]).strip() for row in rows if str(row["sector_code"] or "").strip()}


def fetch_and_write_sector_daily(
    trade_date: str,
    *,
    source_id: str = PRIMARY_SECTOR_DAILY_SOURCE,
    limit: int = 5000,
    enforce_baseline: bool = True,
) -> dict[str, Any]:
    """Fetch one trading day and write it only with an approved source gate."""

    governance = (
        require_approved_baseline("sector_daily", source_id)
        if enforce_baseline
        else None
    )
    routed = read_source(
        source_id,
        "sector_daily",
        trade_date=trade_date,
        limit=max(1, min(int(limit), 5000)),
    )
    if not routed.get("ok"):
        raise ValueError(routed.get("error") or "sector daily source read failed")
    data = routed.get("data") or {}
    raw_records = list(data.get("records") or [])
    records, excluded_non_target_count = _filter_to_target_catalog(raw_records)
    expected_codes = _target_catalog_codes()
    observed_codes = {
        str(row.get("sector_code") or row.get("board_code") or row.get("ts_code") or "").strip()
        for row in records
    }
    observed_codes.discard("")
    source_no_observation_codes = sorted(expected_codes - observed_codes)
    quality_flags = list(data.get("quality_flags") or [])
    if source_no_observation_codes:
        quality_flags.append("source_no_observation:sector_code")
    quality_status = "partial" if quality_flags else "passed"
    write = upsert_sector_daily_records(
        records,
        source_id=source_id,
        fetched_at=data.get("snapshot_at"),
        data_version="tushare_ths_daily_v1",
        quality_status=quality_status,
        baseline_id=governance.get("baseline_id") if governance else None,
        source_probe_job_id=governance.get("source_probe_job_id") if governance else None,
    )
    # This governed adapter is the formal raw-ingestion boundary. Materialize
    # recoverable gaps immediately so callers do not need a second manual
    # action. Canonical failures remain visible in the result and never
    # invalidate the raw source evidence that was just written.
    canonical_result: dict[str, Any]
    if not source_no_observation_codes:
        canonical_result = {
            "status": "not_needed",
            "trade_date": trade_date,
            "written_count": 0,
            "skipped_existing_count": 0,
            "unresolved_raw_missing_sector_count": 0,
            "only_missing_raw": True,
        }
    else:
        try:
            from app.data_history.sector_daily_canonical import materialize_sector_daily_canonical

            canonical_result = materialize_sector_daily_canonical(
                start_date=trade_date,
                end_date=trade_date,
                sector_codes=source_no_observation_codes,
                only_missing_raw=True,
            )
        except Exception as exc:
            canonical_result = {
                "status": "failed",
                "error": f"{exc.__class__.__name__}: {exc}"[:500],
                "written_count": 0,
                "unresolved_raw_missing_sector_count": len(source_no_observation_codes),
            }
    return {
        "status": (
            "partial"
            if write.get("written_count") and source_no_observation_codes
            else ("succeeded" if write.get("written_count") else "degraded")
        ),
        "trade_date": trade_date,
        "source_id": source_id,
        "governance": governance,
        "read": {
            "row_count": data.get("row_count", len(records)),
            "returned_count": data.get("returned_count", len(records)),
            "target_market_row_count": len(records),
            "excluded_non_target_market_count": excluded_non_target_count,
            "expected_target_market_sector_count": len(expected_codes),
            "source_observation_sector_count": len(observed_codes),
            "source_no_observation_sector_count": len(source_no_observation_codes),
            "source_no_observation_sector_codes": source_no_observation_codes[:200],
            "quality_flags": quality_flags,
            "quality_status": quality_status,
            "source_field_gaps": [flag for flag in quality_flags if flag.startswith("source_field_gap:")],
            "identity_gaps": [flag for flag in quality_flags if flag.startswith("identity_gap:")],
        },
        "write": write,
        "canonical_materialization": canonical_result,
    }
