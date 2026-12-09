"""Reviewed historical industry interval supplements.

This module is intentionally separate from the Tushare refresh path.  It is a
small, auditable bridge for a second provider or a manually reviewed historical
snapshot while the primary source has a time gap.  Validation is dry-run by
default and written facts use a distinct source id and ``reviewed`` quality
status, so they cannot be mistaken for the primary provider's raw facts.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.industry_membership import (
    normalize_index_member_interval,
    upsert_industry_membership_intervals,
)
from app.market_universe.sector_import import _stock_master_codes
from app.market_universe.sector_sources import persist_sector_source_audit
from app.market_universe.sectors import _normalize_stock_code

SOURCE_ID = "reviewed/historical_industry_snapshot"
DATA_VERSION = "reviewed_industry_interval_v1"
QUALITY_STATUS = "reviewed"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _intervals_overlap(
    left_start: str,
    left_end: str | None,
    right_start: str,
    right_end: str | None,
) -> bool:
    if left_end is not None and left_end <= right_start:
        return False
    if right_end is not None and right_end <= left_start:
        return False
    return True


def _membership_level(row: dict[str, Any]) -> str:
    try:
        raw = json.loads(row.get("raw_json") or "{}")
    except (TypeError, ValueError):
        raw = {}
    return str(raw.get("membership_level") or "").lower()


def _existing_intervals(stock_codes: set[str]) -> list[dict[str, Any]]:
    if not stock_codes:
        return []
    placeholders = ",".join("?" for _ in stock_codes)
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT stock_code, sector_code, in_date, out_date, raw_json
            FROM sector_membership_interval_v2
            WHERE sector_type='industry' AND stock_code IN ({placeholders})
            """,
            sorted(stock_codes),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _audit_reviewed_source(
    *,
    evidence_ref: str,
    records: list[dict[str, Any]],
    normalized_count: int,
) -> str:
    result = {
        "adapter_id": SOURCE_ID,
        "source_id": SOURCE_ID,
        "names_source_id": None,
        "sector_type": "industry",
        "sector_name": "reviewed historical industry intervals",
        "status": "passed",
        "row_count": len(records),
        "usable_row_count": normalized_count,
        "missing_code_count": 0,
        "latency_ms": 0,
        "latest_date": None,
        "error_type": None,
        "error_message": None,
        "sample": records[:20],
        "capabilities": {
            "historical_interval_ready": True,
            "reviewed_snapshot": True,
            "manual_review_required": True,
            "evidence_ref": evidence_ref,
        },
        "writes_performed": False,
        "requested_at": _now(),
        "completed_at": _now(),
    }
    return persist_sector_source_audit(result)


def validate_reviewed_industry_intervals(
    *,
    evidence_ref: str,
    records: list[dict[str, Any]],
    min_match_rate: float = 0.98,
) -> dict[str, Any]:
    """Validate reviewed interval records without writing any facts."""

    normalized_ref = str(evidence_ref or "").strip()
    if not normalized_ref:
        raise ValueError("evidence_ref is required")
    threshold = float(min_match_rate)
    if not 0 <= threshold <= 1:
        raise ValueError("min_match_rate must be between 0 and 1")
    raw_records = [dict(record or {}) for record in records or []]
    normalized: list[dict[str, Any]] = []
    invalid_records: list[dict[str, Any]] = []
    candidate_intervals: list[dict[str, Any]] = []

    for index, record in enumerate(raw_records):
        enriched = dict(record)
        enriched["evidence_ref"] = normalized_ref
        try:
            if not _pick_required(enriched, "out_date"):
                raise ValueError("reviewed historical interval requires out_date")
            rows = normalize_index_member_interval(
                enriched,
                is_current=False,
                source_id=SOURCE_ID,
                fetched_at=_now(),
                source_run_id=f"reviewed-industry-{uuid.uuid4().hex}",
                data_version=DATA_VERSION,
                quality_status=QUALITY_STATUS,
                out_date_is_exclusive=True,
            )
            levels = {
                str(json.loads(row["raw_json"]).get("membership_level") or "").lower()
                for row in rows
            }
            if levels != {"l1", "l2", "l3"}:
                raise ValueError("reviewed interval requires complete l1/l2/l3 hierarchy")
            normalized.extend(rows)
            candidate_intervals.extend(rows)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            invalid_records.append({"index": index, "reason": str(exc)})

    unique_codes: set[str] = set()
    for record in raw_records:
        try:
            unique_codes.add(_normalize_stock_code(record.get("ts_code") or record.get("stock_code")))
        except ValueError:
            continue
    matched_codes = _stock_master_codes(unique_codes)
    match_rate = len(matched_codes) / len(unique_codes) if unique_codes else 0.0
    reason_codes: list[str] = []
    if not raw_records:
        reason_codes.append("records_required")
    if invalid_records:
        reason_codes.append("invalid_records")
    if unique_codes and match_rate < threshold:
        reason_codes.append("stock_master_match_below_threshold")
    if not unique_codes:
        reason_codes.append("no_usable_stock_codes")

    identity_keys = [
        (
            row["stock_code"],
            row["sector_code"],
            row["in_date"],
            row["out_date"],
            row["source_id"],
        )
        for row in normalized
    ]
    duplicate_count = len(identity_keys) - len(set(identity_keys))
    if duplicate_count:
        reason_codes.append("duplicate_intervals")

    existing = _existing_intervals(unique_codes)
    all_intervals = existing + candidate_intervals
    overlap_conflicts: list[dict[str, Any]] = []
    for index, left in enumerate(all_intervals):
        left_level = _membership_level(left)
        if not left_level:
            continue
        for right in all_intervals[index + 1 :]:
            if left["stock_code"] != right["stock_code"]:
                continue
            if left_level != _membership_level(right):
                continue
            if left.get("source_id") == right.get("source_id") and left.get("interval_id") == right.get("interval_id"):
                continue
            if _intervals_overlap(
                str(left["in_date"]), left.get("out_date"),
                str(right["in_date"]), right.get("out_date"),
            ):
                overlap_conflicts.append(
                    {
                        "stock_code": left["stock_code"],
                        "level": left_level,
                        "left_interval": [left["in_date"], left.get("out_date")],
                        "right_interval": [right["in_date"], right.get("out_date")],
                        "left_source_id": left.get("source_id"),
                        "right_source_id": right.get("source_id"),
                    }
                )
                if len(overlap_conflicts) >= 100:
                    break
        if len(overlap_conflicts) >= 100:
            break
    if overlap_conflicts:
        reason_codes.append("interval_overlap")

    ok = not reason_codes
    return {
        "ok": ok,
        "status": "ready" if ok else "blocked",
        "source_id": SOURCE_ID,
        "data_version": DATA_VERSION,
        "quality_status": QUALITY_STATUS,
        "evidence_ref": normalized_ref,
        "audit_id": None,
        "reason_codes": reason_codes,
        "requested_count": len(raw_records),
        "normalized_count": len(normalized),
        "unique_stock_count": len(unique_codes),
        "matched_stock_count": len(matched_codes),
        "unmatched_stock_codes": sorted(unique_codes - matched_codes),
        "stock_master_match_rate": round(match_rate, 6),
        "min_match_rate": threshold,
        "duplicate_count": duplicate_count,
        "overlap_conflict_count": len(overlap_conflicts),
        "overlap_conflicts": overlap_conflicts,
        "invalid_records": invalid_records[:100],
        "writes_performed": False,
        "_normalized_records": normalized,
    }


def import_reviewed_industry_intervals(
    *,
    evidence_ref: str,
    records: list[dict[str, Any]],
    min_match_rate: float = 0.98,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Validate and optionally write reviewed historical intervals."""

    report = validate_reviewed_industry_intervals(
        evidence_ref=evidence_ref,
        records=records,
        min_match_rate=min_match_rate,
    )
    normalized = report.pop("_normalized_records", [])
    report["dry_run"] = bool(dry_run)
    if not report["ok"] or dry_run:
        report["writes_performed"] = False
        return report

    source_run_id = f"reviewed-industry-{uuid.uuid4().hex}"
    for row in normalized:
        row["source_run_id"] = source_run_id
    report["source_run_id"] = source_run_id
    report["write_result"] = upsert_industry_membership_intervals(
        normalized,
        source_id=SOURCE_ID,
        replace_source=False,
    )
    report["audit_id"] = _audit_reviewed_source(
        evidence_ref=str(report["evidence_ref"]),
        records=[dict(record) for record in records or []],
        normalized_count=len(normalized),
    )
    report["writes_performed"] = True
    return report


def _pick_required(record: dict[str, Any], key: str) -> Any:
    value = record.get(key)
    if value in (None, "") and key == "out_date":
        value = record.get("outDate")
    return value
