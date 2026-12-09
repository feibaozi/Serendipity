from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.sectors import (
    normalize_sector_membership_record,
    upsert_sector_membership_records,
)

DEFAULT_MIN_STOCK_MASTER_MATCH_RATE = 0.98


def _load_audit(audit_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM sector_source_audit_v2 WHERE audit_id=?",
            (audit_id,),
        ).fetchone()
        if not row:
            return None
        result = dict(row)
        try:
            result["capabilities"] = json.loads(result.get("capabilities_json") or "{}")
        except (TypeError, ValueError):
            result["capabilities"] = {}
        return result
    finally:
        conn.close()


def _normalize_threshold(value: float) -> float:
    threshold = float(value)
    if not 0 <= threshold <= 1:
        raise ValueError("min_match_rate must be between 0 and 1")
    return threshold


def _stock_master_codes(codes: set[str]) -> set[str]:
    if not codes:
        return set()
    placeholders = ",".join("?" for _ in codes)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT stock_code FROM stock_master_v2 WHERE stock_code IN ({placeholders})",
            sorted(codes),
        ).fetchall()
        return {str(row["stock_code"]) for row in rows}
    finally:
        conn.close()


def validate_sector_membership_import(
    *,
    audit_id: str,
    records: list[dict[str, Any]],
    as_of_date: str | None = None,
    min_match_rate: float = DEFAULT_MIN_STOCK_MASTER_MATCH_RATE,
) -> dict[str, Any]:
    """Validate a bounded import without writing sector membership facts."""
    if not audit_id:
        raise ValueError("audit_id is required")
    threshold = _normalize_threshold(min_match_rate)
    audit = _load_audit(audit_id)
    if not audit:
        return {
            "ok": False,
            "status": "blocked",
            "reason_codes": ["audit_not_found"],
            "audit_id": audit_id,
            "writes_performed": False,
        }
    if audit["status"] != "passed":
        return {
            "ok": False,
            "status": "blocked",
            "reason_codes": ["audit_not_passed"],
            "audit_id": audit_id,
            "adapter_id": audit.get("adapter_id"),
            "source_id": audit.get("source_id"),
            "audit_status": audit.get("status"),
            "writes_performed": False,
        }
    if bool(audit.get("writes_performed")):
        return {
            "ok": False,
            "status": "blocked",
            "reason_codes": ["audit_already_wrote"],
            "audit_id": audit_id,
            "writes_performed": False,
        }

    raw_records = list(records or [])
    requested_dates = {str(as_of_date).strip()} if as_of_date else set()
    normalized: list[dict[str, Any]] = []
    invalid_records: list[dict[str, Any]] = []
    observed_dates: set[str] = set()

    for index, record in enumerate(raw_records):
        enriched = dict(record or {})
        enriched.setdefault("sector_type", audit.get("sector_type") or "concept")
        enriched.setdefault("sector_name", audit.get("sector_name") or "")
        if as_of_date:
            enriched.setdefault("as_of_date", as_of_date)
        try:
            row = normalize_sector_membership_record(
                enriched,
                source_id=str(audit.get("source_id") or ""),
                source_run_id=audit_id,
                data_version="v1",
                quality_status="verified",
            )
            normalized.append(row)
            observed_dates.add(row["as_of_date"])
        except (TypeError, ValueError) as exc:
            invalid_records.append({"index": index, "reason": str(exc)})

    target_dates = requested_dates or observed_dates
    reason_codes: list[str] = []
    if invalid_records:
        reason_codes.append("invalid_records")
    if not target_dates:
        reason_codes.append("missing_as_of_date")
    if len(target_dates) != 1:
        reason_codes.append("multiple_as_of_dates")
    if target_dates and observed_dates and observed_dates != target_dates:
        reason_codes.append("date_mismatch")

    keys = [
        (row["sector_id"], row["stock_code"], row["as_of_date"], row["source_id"])
        for row in normalized
    ]
    duplicate_count = len(keys) - len(set(keys))
    if duplicate_count:
        reason_codes.append("duplicate_members")

    unique_codes = {row["stock_code"] for row in normalized}
    matched_codes = _stock_master_codes(unique_codes)
    match_rate = len(matched_codes) / len(unique_codes) if unique_codes else 0.0
    if not unique_codes:
        reason_codes.append("no_usable_members")
    elif match_rate < threshold:
        reason_codes.append("stock_master_match_below_threshold")

    ok = not reason_codes
    return {
        "ok": ok,
        "status": "ready" if ok else "blocked",
        "reason_codes": reason_codes,
        "audit_id": audit_id,
        "adapter_id": audit.get("adapter_id"),
        "source_id": audit.get("source_id"),
        "sector_type": audit.get("sector_type"),
        "sector_name": audit.get("sector_name"),
        "as_of_date": next(iter(target_dates)) if len(target_dates) == 1 else None,
        "requested_count": len(raw_records),
        "normalized_count": len(normalized),
        "unique_stock_count": len(unique_codes),
        "matched_stock_count": len(matched_codes),
        "unmatched_stock_codes": sorted(unique_codes - matched_codes),
        "stock_master_match_rate": round(match_rate, 6),
        "min_match_rate": threshold,
        "duplicate_count": duplicate_count,
        "invalid_records": invalid_records[:100],
        "writes_performed": False,
        "_normalized_records": normalized,
    }


def import_sector_membership_records(
    *,
    audit_id: str,
    records: list[dict[str, Any]],
    as_of_date: str | None = None,
    min_match_rate: float = DEFAULT_MIN_STOCK_MASTER_MATCH_RATE,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Run the gate and write only after an explicit non-dry-run request."""
    report = validate_sector_membership_import(
        audit_id=audit_id,
        records=records,
        as_of_date=as_of_date,
        min_match_rate=min_match_rate,
    )
    normalized = report.pop("_normalized_records", [])
    report["dry_run"] = bool(dry_run)
    if not report["ok"] or dry_run:
        report["writes_performed"] = False
        return report

    result = upsert_sector_membership_records(
        normalized,
        source_id=str(report.get("source_id") or ""),
        source_run_id=audit_id,
        fetched_at=datetime.now(timezone.utc).isoformat(),
        data_version="v1",
        quality_status="verified",
    )
    report["write_result"] = result
    report["writes_performed"] = True
    return report
