"""Reviewed, display-only crosswalk between sector taxonomies."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.sector_source_contract import (
    SHENWAN_SOURCE_ID,
    SHENWAN_TAXONOMY,
    THS_INDEX_SOURCE_ID,
    THS_TAXONOMY,
    taxonomy_for_source,
)

CROSSWALK_SOURCE_ID = "reviewed/sector_taxonomy_crosswalk"
RELATION_TYPES = {"exact", "parent", "partial", "no_equivalent"}
CONFIDENCE_LEVELS = {"high", "medium", "low"}
QUALITY_STATUSES = {"reviewed", "verified"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _date(value: Any, field_name: str) -> str | None:
    if value in (None, ""):
        return None
    raw = str(value).strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _evidence(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("evidence must be a JSON object") from exc
    if not isinstance(value, dict):
        raise ValueError("evidence must be a JSON object")
    evidence = {str(key): item for key, item in value.items()}
    if not str(evidence.get("evidence_ref") or "").strip():
        raise ValueError("evidence.evidence_ref is required")
    if not str(evidence.get("review_note") or "").strip():
        raise ValueError("evidence.review_note is required")
    return evidence


def _crosswalk_id(row: dict[str, Any]) -> str:
    key = "|".join(
        str(row.get(field) or "")
        for field in (
            "from_source_id",
            "from_sector_type",
            "from_sector_code",
            "to_source_id",
            "to_sector_code",
            "valid_from",
        )
    )
    return "crosswalk-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def _normalize_record(record: dict[str, Any], *, quality_status: str = "reviewed") -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("crosswalk record must be an object")
    from_source_id = str(record.get("from_source_id") or THS_INDEX_SOURCE_ID).strip()
    to_source_id = str(record.get("to_source_id") or SHENWAN_SOURCE_ID).strip()
    from_sector_type = str(record.get("from_sector_type") or "").strip().lower()
    to_sector_type = str(record.get("to_sector_type") or "industry").strip().lower()
    relation_type = str(record.get("relation_type") or "").strip().lower()
    confidence = str(record.get("confidence") or "").strip().lower()
    if from_source_id != THS_INDEX_SOURCE_ID:
        raise ValueError("from_source_id must be tushare/ths_index")
    if to_source_id != SHENWAN_SOURCE_ID:
        raise ValueError("to_source_id must be tushare/index_member_all")
    if from_sector_type != "industry":
        raise ValueError("crosswalk only supports THS industry; concepts are not mapped")
    if to_sector_type != "industry":
        raise ValueError("to_sector_type must be industry")
    if relation_type not in RELATION_TYPES:
        raise ValueError(f"relation_type must be one of {sorted(RELATION_TYPES)}")
    if confidence not in CONFIDENCE_LEVELS:
        raise ValueError(f"confidence must be one of {sorted(CONFIDENCE_LEVELS)}")
    from_code = str(record.get("from_sector_code") or "").strip()
    from_name = str(record.get("from_sector_name") or "").strip()
    to_code = str(record.get("to_sector_code") or "").strip() or None
    to_name = str(record.get("to_sector_name") or "").strip() or None
    if not from_code or not from_name:
        raise ValueError("from sector code and name are required")
    if relation_type == "no_equivalent":
        to_code = None
        to_name = None
    elif not to_code or not to_name:
        raise ValueError("mapped relation requires to sector code and name")
    valid_from = _date(record.get("valid_from"), "valid_from")
    valid_to = _date(record.get("valid_to"), "valid_to")
    if valid_from and valid_to and valid_to <= valid_from:
        raise ValueError("valid_to must be after valid_from")
    normalized_quality = str(record.get("quality_status") or quality_status).strip().lower()
    if normalized_quality not in QUALITY_STATUSES:
        raise ValueError(f"quality_status must be one of {sorted(QUALITY_STATUSES)}")
    evidence = _evidence(record.get("evidence") or record.get("evidence_json"))
    normalized = {
        "from_source_id": from_source_id,
        "from_sector_type": from_sector_type,
        "from_sector_code": from_code,
        "from_sector_name": from_name,
        "to_source_id": to_source_id,
        "to_sector_type": to_sector_type,
        "to_sector_code": to_code,
        "to_sector_name": to_name,
        "relation_type": relation_type,
        "confidence": confidence,
        "evidence": evidence,
        "valid_from": valid_from,
        "valid_to": valid_to,
        "quality_status": normalized_quality,
    }
    normalized["crosswalk_id"] = _crosswalk_id(normalized)
    return normalized


def validate_sector_taxonomy_crosswalk(
    records: list[dict[str, Any]],
    *,
    quality_status: str = "reviewed",
) -> dict[str, Any]:
    normalized: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, record in enumerate(records or []):
        try:
            row = _normalize_record(record, quality_status=quality_status)
            if row["crosswalk_id"] in seen:
                raise ValueError("duplicate crosswalk record")
            seen.add(row["crosswalk_id"])
            normalized.append(row)
        except (TypeError, ValueError) as exc:
            invalid.append({"index": index, "reason": str(exc)})
    return {
        "status": "passed" if not invalid else "blocked",
        "strict_eligible": False,
        "display_only": True,
        "source_id": CROSSWALK_SOURCE_ID,
        "received_count": len(records or []),
        "valid_count": len(normalized),
        "invalid_count": len(invalid),
        "invalid_records": invalid[:200],
        "normalized_records": normalized,
        "writes_performed": False,
    }


def import_sector_taxonomy_crosswalk(
    records: list[dict[str, Any]],
    *,
    quality_status: str = "reviewed",
    dry_run: bool = True,
) -> dict[str, Any]:
    report = validate_sector_taxonomy_crosswalk(records, quality_status=quality_status)
    if report["status"] != "passed" or dry_run:
        return report
    now = _now()
    rows = report["normalized_records"]
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO sector_taxonomy_crosswalk_v2
            (crosswalk_id, from_source_id, from_sector_type, from_sector_code,
             from_sector_name, to_source_id, to_sector_type, to_sector_code,
             to_sector_name, relation_type, confidence, evidence_json,
             valid_from, valid_to, quality_status, created_at, updated_at)
            VALUES
            (:crosswalk_id, :from_source_id, :from_sector_type, :from_sector_code,
             :from_sector_name, :to_source_id, :to_sector_type, :to_sector_code,
             :to_sector_name, :relation_type, :confidence, :evidence_json,
             :valid_from, :valid_to, :quality_status, :created_at, :updated_at)
            ON CONFLICT(crosswalk_id) DO UPDATE SET
                from_sector_name=excluded.from_sector_name,
                to_sector_name=excluded.to_sector_name,
                relation_type=excluded.relation_type,
                confidence=excluded.confidence,
                evidence_json=excluded.evidence_json,
                valid_from=excluded.valid_from,
                valid_to=excluded.valid_to,
                quality_status=excluded.quality_status,
                updated_at=excluded.updated_at
            """,
            [
                {
                    **row,
                    "evidence_json": json.dumps(row["evidence"], ensure_ascii=False, sort_keys=True),
                    "created_at": now,
                    "updated_at": now,
                }
                for row in rows
            ],
        )
        conn.commit()
    finally:
        conn.close()
    report["writes_performed"] = True
    report["written_count"] = len(rows)
    report.pop("normalized_records", None)
    return report


def _display_row(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    try:
        item["evidence"] = json.loads(item.pop("evidence_json") or "{}")
    except (TypeError, ValueError, json.JSONDecodeError):
        item["evidence"] = {}
        item.pop("evidence_json", None)
    item["from_taxonomy"] = taxonomy_for_source(item.get("from_source_id"))
    item["to_taxonomy"] = taxonomy_for_source(item.get("to_source_id"))
    item["display_only"] = True
    item["strict_eligible"] = False
    return item


def list_sector_taxonomy_crosswalk(
    *,
    from_sector_code: str | None = None,
    relation_type: str | None = None,
    quality_status: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    init_db()
    clauses = ["1=1"]
    params: list[Any] = []
    if from_sector_code:
        clauses.append("from_sector_code=?")
        params.append(str(from_sector_code).strip())
    if relation_type:
        if relation_type not in RELATION_TYPES:
            raise ValueError("unsupported relation_type")
        clauses.append("relation_type=?")
        params.append(relation_type)
    if quality_status:
        if quality_status not in QUALITY_STATUSES:
            raise ValueError("unsupported quality_status")
        clauses.append("quality_status=?")
        params.append(quality_status)
    params.append(max(1, min(int(limit), 5000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM sector_taxonomy_crosswalk_v2 WHERE "
            + " AND ".join(clauses)
            + " ORDER BY from_sector_name, from_sector_code, to_sector_code LIMIT ?",
            params,
        ).fetchall()
        return [_display_row(dict(row)) for row in rows]
    finally:
        conn.close()


def get_sector_taxonomy_crosswalk_overview(*, limit: int = 500) -> dict[str, Any]:
    rows = list_sector_taxonomy_crosswalk(limit=limit)
    init_db()
    conn = get_conn()
    try:
        summary_rows = conn.execute(
            "SELECT relation_type, quality_status, COUNT(*) AS row_count "
            "FROM sector_taxonomy_crosswalk_v2 GROUP BY relation_type, quality_status "
            "ORDER BY relation_type, quality_status"
        ).fetchall()
        evidence_rows = conn.execute(
            "SELECT evidence_json FROM sector_taxonomy_crosswalk_v2"
        ).fetchall()
    finally:
        conn.close()
    summary = [dict(row) for row in summary_rows]
    evidence_complete_count = 0
    for row in evidence_rows:
        try:
            evidence = json.loads(str(row["evidence_json"] or "{}"))
        except (TypeError, ValueError):
            evidence = {}
        if str(evidence.get("evidence_ref") or "").strip() and str(evidence.get("review_note") or "").strip():
            evidence_complete_count += 1
    stored_count = sum(int(row["row_count"] or 0) for row in summary)
    return {
        "status": "passed" if rows else "empty",
        "display_only": True,
        "strict_eligible_count": 0,
        "stored_count": stored_count,
        "evidence_complete_count": evidence_complete_count,
        "display_only_count": stored_count,
        "summary": summary,
        "source_contract": [
            {
                "taxonomy": THS_TAXONOMY,
                "source_id": THS_INDEX_SOURCE_ID,
                "role": "当前行业目录与异动导航",
                "strict_historical_source": False,
                "allowed_for": ["current_monitoring", "display_navigation"],
            },
            {
                "taxonomy": SHENWAN_TAXONOMY,
                "source_id": SHENWAN_SOURCE_ID,
                "role": "历史行业区间与历史回测",
                "strict_historical_source": True,
                "allowed_for": ["historical_membership", "backtest", "display_navigation"],
            },
        ],
        "crosswalks": rows,
        "notice": "交叉参考只用于解释和页面导航，不参与评分、收益、回测或严格准入。",
    }


__all__ = [
    "CROSSWALK_SOURCE_ID",
    "CONFIDENCE_LEVELS",
    "RELATION_TYPES",
    "get_sector_taxonomy_crosswalk_overview",
    "import_sector_taxonomy_crosswalk",
    "list_sector_taxonomy_crosswalk",
    "validate_sector_taxonomy_crosswalk",
]
