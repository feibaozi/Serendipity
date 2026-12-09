"""Reviewed security-code continuity for point-in-time source facts."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any, Iterable

from app.db.connection import get_conn, init_db


CODE_CHANGE_SOURCE_ID = "reviewed/security_code_change"
CODE_CHANGE_VERSION = "security-code-change-v1"


def _normalise_code(value: Any) -> str:
    raw = str(value or "").strip().upper()
    match = re.search(r"(\d{6})", raw)
    return match.group(1) if match else raw


def _normalise_date(value: Any) -> str:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    return date.fromisoformat(raw[:10]).isoformat()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def upsert_stock_code_change(
    *,
    old_stock_code: str,
    new_stock_code: str,
    entity_id: str,
    effective_date: str,
    source_url: str,
    raw_evidence: dict[str, Any] | None = None,
    source_id: str = CODE_CHANGE_SOURCE_ID,
    quality_status: str = "verified",
) -> dict[str, Any]:
    """Persist one externally reviewed code-change fact."""

    old_code = _normalise_code(old_stock_code)
    new_code = _normalise_code(new_stock_code)
    if not re.fullmatch(r"\d{6}", old_code) or not re.fullmatch(r"\d{6}", new_code):
        raise ValueError("stock code change requires two six-digit codes")
    if old_code == new_code:
        raise ValueError("old_stock_code and new_stock_code must differ")
    if not str(entity_id or "").strip():
        raise ValueError("entity_id is required")
    if not str(source_url or "").strip():
        raise ValueError("source_url is required")
    effective = _normalise_date(effective_date)
    payload = dict(raw_evidence or {})
    payload.update(
        {
            "old_stock_code": old_code,
            "new_stock_code": new_code,
            "effective_date": effective,
            "source_id": source_id,
        }
    )
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO stock_code_change_v2
            (old_stock_code, new_stock_code, entity_id, effective_date, source_id,
             source_url, data_version, quality_status, raw_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(old_stock_code, new_stock_code, effective_date, source_id)
            DO UPDATE SET
                entity_id=excluded.entity_id,
                source_url=excluded.source_url,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            (
                old_code,
                new_code,
                str(entity_id).strip(),
                effective,
                str(source_id).strip(),
                str(source_url).strip(),
                CODE_CHANGE_VERSION,
                str(quality_status or "unknown").strip().lower(),
                json.dumps(payload, ensure_ascii=False, sort_keys=True),
                _now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "old_stock_code": old_code,
        "new_stock_code": new_code,
        "entity_id": str(entity_id).strip(),
        "effective_date": effective,
        "source_id": str(source_id).strip(),
        "quality_status": str(quality_status or "unknown").strip().lower(),
    }


def list_stock_code_changes(
    *,
    new_stock_codes: Iterable[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    """Read verified continuity facts for a Choice materialization scope."""

    codes = sorted({_normalise_code(code) for code in new_stock_codes or [] if _normalise_code(code)})
    clauses = ["LOWER(quality_status) IN ('verified', 'passed')"]
    params: list[Any] = []
    if codes:
        placeholders = ",".join("?" for _ in codes)
        clauses.append(f"new_stock_code IN ({placeholders})")
        params.extend(codes)
    if start_date:
        clauses.append("effective_date>=?")
        params.append(_normalise_date(start_date))
    if end_date:
        clauses.append("effective_date<=?")
        params.append(_normalise_date(end_date))
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM stock_code_change_v2 WHERE "
            + " AND ".join(clauses)
            + " ORDER BY new_stock_code, effective_date, old_stock_code",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def build_choice_continuity_memberships(
    *,
    observation_rows: Iterable[dict[str, Any]],
    code_changes: Iterable[dict[str, Any]],
    requested_start: str,
    requested_end: str,
) -> list[dict[str, Any]]:
    """Turn exact Choice unmatched-code evidence into canonical member facts.

    A row is created only when the old code is explicitly present in the
    source observation and the observation date is before the reviewed change
    date. No date-neighbour or current-classification inference is allowed.
    """

    start = _normalise_date(requested_start)
    end = _normalise_date(requested_end)
    changes = [dict(item) for item in code_changes]
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for raw in observation_rows:
        if str(raw.get("sector_type") or "").strip() != "industry":
            continue
        if int(raw.get("is_accounted") or 0) != 1:
            continue
        if str(raw.get("source_status") or "").strip() != "ok":
            continue
        observed_date = _normalise_date(raw.get("as_of_date"))
        if not start <= observed_date <= end:
            continue
        try:
            unmatched = set(json.loads(raw.get("unmatched_codes_json") or "[]"))
        except (TypeError, json.JSONDecodeError):
            continue
        for change in changes:
            old_code = _normalise_code(change.get("old_stock_code"))
            new_code = _normalise_code(change.get("new_stock_code"))
            effective = _normalise_date(change.get("effective_date"))
            if observed_date >= effective or old_code not in unmatched:
                continue
            key = (str(raw.get("sector_code") or ""), new_code, observed_date)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "sector_type": "industry",
                    "sector_code": str(raw.get("sector_code") or "").strip(),
                    "stock_code": new_code,
                    "as_of_date": observed_date,
                    "is_member": 1,
                    "source_id": "choice/sector",
                    "quality_status": "verified",
                    "raw_json": json.dumps(
                        {
                            "provider": "choice",
                            "choice_code": old_code,
                            "identity_resolution": {
                                "source_id": change.get("source_id"),
                                "source_url": change.get("source_url"),
                                "effective_date": effective,
                                "entity_id": change.get("entity_id"),
                            },
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                }
            )
    return rows


def persist_choice_continuity_memberships(
    rows: Iterable[dict[str, Any]],
    *,
    source_run_id: str,
    fetched_at: str | None = None,
) -> int:
    """Persist canonicalized Choice member facts idempotently."""

    items = [dict(row) for row in rows]
    if not items:
        return 0
    captured_at = fetched_at or _now()
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member,
             source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sector_id, stock_code, as_of_date) DO UPDATE SET
                source_run_id=excluded.source_run_id,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            [
                (
                    f"choice:industry:{row['sector_code']}",
                    "industry",
                    row["sector_code"],
                    row["stock_code"],
                    row["as_of_date"],
                    1,
                    "choice/sector",
                    source_run_id,
                    captured_at,
                    "choice-sector-code-continuity-v1",
                    "verified",
                    row["raw_json"],
                )
                for row in items
            ],
        )
        conn.commit()
    finally:
        conn.close()
    return len(items)


__all__ = [
    "CODE_CHANGE_SOURCE_ID",
    "CODE_CHANGE_VERSION",
    "build_choice_continuity_memberships",
    "list_stock_code_changes",
    "persist_choice_continuity_memberships",
    "upsert_stock_code_change",
]
