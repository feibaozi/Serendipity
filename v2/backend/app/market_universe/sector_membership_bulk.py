"""Resumable current membership backfill for the full sector catalog."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.data_sources.tushare_client import query_tushare_df, redact_tushare_error
from app.db.connection import get_conn, init_db
from app.market_universe.sectors import _normalize_stock_code, list_sector_registry, upsert_sector_membership_records


SOURCE_ID = "tushare/ths_member"
DATA_VERSION = "tushare_ths_member_bulk_v1"
MEMBERSHIP_FIELDS = "ts_code,con_code,con_name,weight,in_date,out_date,is_new"
DEFAULT_MATCH_RATE = 0.98


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: Any) -> str:
    return str(value).strip() if value not in (None, "") else ""


def _decode(value: str | None, default: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, ValueError):
        return default
    return parsed


def _load_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM sector_membership_bulk_job_v2 WHERE job_id=?", (job_id,)
        ).fetchone()
        if not row:
            return None
        result = dict(row)
        result["sector_types"] = _decode(result.pop("sector_types_json", "[]"), [])
        result["summary"] = _decode(result.pop("summary_json", "{}"), {})
        result["confirm_write"] = bool(result.get("confirm_write"))
        return result
    finally:
        conn.close()


def _update_job(job_id: str, **changes: Any) -> None:
    allowed = {
        "status",
        "started_at",
        "finished_at",
        "processed_sector_count",
        "passed_sector_count",
        "failed_sector_count",
        "raw_member_count",
        "written_member_count",
        "summary_json",
        "error_message",
    }
    unknown = set(changes) - allowed
    if unknown:
        raise ValueError(f"Unsupported bulk job fields: {sorted(unknown)}")
    if not changes:
        return
    assignments = ", ".join(f"{key}=?" for key in changes)
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE sector_membership_bulk_job_v2 SET {assignments} WHERE job_id=?",
            [*changes.values(), job_id],
        )
        conn.commit()
    finally:
        conn.close()


def _update_item(job_id: str, sector_type: str, sector_code: str, **changes: Any) -> None:
    allowed = {
        "status",
        "raw_member_count",
        "usable_member_count",
        "matched_stock_count",
        "missing_stock_count",
        "written_member_count",
        "error_type",
        "error_message",
        "sample_json",
        "fetched_at",
        "processed_at",
    }
    unknown = set(changes) - allowed
    if unknown:
        raise ValueError(f"Unsupported bulk item fields: {sorted(unknown)}")
    if not changes:
        return
    assignments = ", ".join(f"{key}=?" for key in changes)
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE sector_membership_bulk_item_v2 SET {assignments} "
            "WHERE job_id=? AND sector_type=? AND sector_code=?",
            [*changes.values(), job_id, sector_type, sector_code],
        )
        conn.commit()
    finally:
        conn.close()


def _pending_items(job_id: str, limit: int) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM sector_membership_bulk_item_v2 "
            "WHERE job_id=? AND status='pending' "
            "ORDER BY sector_type, sector_code LIMIT ?",
            (job_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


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


def _normalize_members(item: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    normalized: list[dict[str, Any]] = []
    invalid: list[str] = []
    for index, raw in enumerate(rows):
        try:
            code = _normalize_stock_code(raw.get("con_code") or raw.get("stock_code") or raw.get("ts_code"))
        except ValueError:
            invalid.append(str(index))
            continue
        normalized.append(
            {
                "sector_type": item["sector_type"],
                "sector_code": item["sector_code"],
                "sector_name": item["sector_name"],
                "stock_code": code,
                "as_of_date": item["as_of_date"],
                "is_member": True,
                "source_record": raw,
            }
        )
    return normalized, invalid


def create_sector_membership_bulk_job(
    *,
    as_of_date: str,
    sector_types: list[str] | None = None,
    sector_limit: int | None = None,
    sector_offset: int = 0,
    batch_size: int = 20,
    confirm_write: bool = False,
) -> dict[str, Any]:
    requested_types = sorted({str(value).strip().lower() for value in (sector_types or ["concept"])})
    if not requested_types or not set(requested_types).issubset({"concept", "industry"}):
        raise ValueError("sector_types must contain only concept or industry")
    normalized_date = _text(as_of_date)
    if len(normalized_date) == 8 and normalized_date.isdigit():
        normalized_date = f"{normalized_date[:4]}-{normalized_date[4:6]}-{normalized_date[6:]}"
    try:
        normalized_date = datetime.strptime(normalized_date, "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid as_of_date: {as_of_date!r}") from exc
    candidates = [
        row for row in list_sector_registry(limit=5000)
        if row.get("sector_type") in requested_types
    ]
    candidates.sort(key=lambda row: (str(row.get("sector_type")), str(row.get("sector_code"))))
    safe_offset = max(0, min(int(sector_offset), 2500))
    if safe_offset >= len(candidates):
        raise ValueError(
            f"sector_offset {safe_offset} is outside the selected catalog ({len(candidates)} sectors)"
        )
    candidates = candidates[safe_offset:]
    if sector_limit is not None:
        candidates = candidates[: max(1, min(int(sector_limit), 2500))]
    if not candidates:
        raise ValueError("No registered sectors match the requested types")
    job_id = str(uuid.uuid4())
    requested_at = _now()
    safe_batch_size = max(1, min(int(batch_size), 100))
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO sector_membership_bulk_job_v2
            (job_id, source_id, as_of_date, sector_types_json, status, requested_at,
             batch_size, confirm_write, total_sector_count, summary_json)
            VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                SOURCE_ID,
                normalized_date,
                json.dumps(requested_types, ensure_ascii=False),
                requested_at,
                safe_batch_size,
                int(bool(confirm_write)),
                len(candidates),
                json.dumps(
                    {
                        "match_rate_threshold": DEFAULT_MATCH_RATE,
                        "data_version": DATA_VERSION,
                        "scope": "registered_sectors",
                        "sector_offset": safe_offset,
                    },
                    ensure_ascii=False,
                ),
            ),
        )
        conn.executemany(
            """
            INSERT INTO sector_membership_bulk_item_v2
            (job_id, sector_type, sector_code, sector_name)
            VALUES (?, ?, ?, ?)
            """,
            [
                (
                    job_id,
                    str(row["sector_type"]),
                    str(row["sector_code"]),
                    str(row["canonical_name"]),
                )
                for row in candidates
            ],
        )
        conn.commit()
    finally:
        conn.close()
    return _load_job(job_id) or {"job_id": job_id, "status": "pending"}


def get_sector_membership_bulk_job(job_id: str) -> dict[str, Any] | None:
    return _load_job(job_id)


def list_sector_membership_bulk_items(
    job_id: str,
    *,
    limit: int = 100,
    status: str | None = None,
) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        clauses = ["job_id=?"]
        params: list[Any] = [job_id]
        if status:
            clauses.append("status=?")
            params.append(status)
        params.append(max(1, min(int(limit), 500)))
        rows = conn.execute(
            "SELECT * FROM sector_membership_bulk_item_v2 "
            f"WHERE {' AND '.join(clauses)} "
            "ORDER BY CASE status WHEN 'failed' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END, "
            "sector_type, sector_code LIMIT ?",
            params,
        ).fetchall()
    finally:
        conn.close()
    items: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["sample"] = _decode(item.pop("sample_json", "[]"), [])
        items.append(item)
    return items


def list_sector_membership_bulk_jobs(limit: int = 20) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT job_id FROM sector_membership_bulk_job_v2 ORDER BY requested_at DESC LIMIT ?",
            (max(1, min(int(limit), 100)),),
        ).fetchall()
    finally:
        conn.close()
    return [job for row in rows if (job := _load_job(str(row["job_id"]))) is not None]


def execute_sector_membership_bulk_job(job_id: str) -> dict[str, Any]:
    job = _load_job(job_id)
    if not job:
        raise ValueError("sector membership bulk job not found")
    if job["status"] == "running":
        raise ValueError("sector membership bulk job is already running")
    if job["status"] == "succeeded":
        return job
    _update_job(job_id, status="running", started_at=job.get("started_at") or _now(), error_message=None)
    items = _pending_items(job_id, int(job["batch_size"]))
    for item in items:
        item_started = _now()
        sector_type = str(item["sector_type"])
        sector_code = str(item["sector_code"])
        try:
            frame = query_tushare_df(
                "ths_member",
                params={"ts_code": sector_code},
                fields=MEMBERSHIP_FIELDS,
            )
            raw_rows = [dict(row) for row in frame.to_dict("records")] if not frame.empty else []
            normalized, invalid = _normalize_members({**item, "as_of_date": job["as_of_date"]}, raw_rows)
            stock_codes = {str(row["stock_code"]) for row in normalized}
            matched = _stock_master_codes(stock_codes)
            match_rate = len(matched) / len(stock_codes) if stock_codes else 0.0
            if not raw_rows:
                status = "source_no_observation"
                error_type = "source_no_observation"
                error_message = "ths_member returned no rows for this sector"
            elif not normalized:
                status = "failed"
                error_type = "no_usable_members"
                error_message = "ths_member returned no usable stock codes"
            elif match_rate < DEFAULT_MATCH_RATE:
                status = "failed"
                error_type = "stock_master_match_below_threshold"
                error_message = f"stock master match rate {match_rate:.4f} is below {DEFAULT_MATCH_RATE:.4f}"
            else:
                status = "passed"
                quality_gaps: list[str] = []
                if invalid:
                    quality_gaps.append("invalid_stock_codes")
                if stock_codes - matched:
                    quality_gaps.append("unmatched_stock_codes")
                error_type = ",".join(quality_gaps) if quality_gaps else None
                error_message = (
                    "Some source rows need review: " + ", ".join(quality_gaps)
                    if quality_gaps
                    else None
                )
            written = 0
            if status == "passed" and job["confirm_write"]:
                matched_records = [
                    row for row in normalized if row["stock_code"] in matched
                ]
                write = upsert_sector_membership_records(
                    matched_records,
                    source_id=SOURCE_ID,
                    source_run_id=job_id,
                    fetched_at=item_started,
                    data_version=DATA_VERSION,
                    quality_status="verified",
                )
                written = int(write.get("written_count") or 0)
            _update_item(
                job_id,
                sector_type,
                sector_code,
                status=status,
                raw_member_count=len(raw_rows),
                usable_member_count=len(normalized),
                matched_stock_count=len(matched),
                missing_stock_count=len(stock_codes - matched),
                written_member_count=written,
                error_type=error_type,
                error_message=error_message,
                sample_json=json.dumps(raw_rows[:10], ensure_ascii=False, default=str),
                fetched_at=item_started,
                processed_at=_now(),
            )
        except Exception as exc:
            _update_item(
                job_id,
                sector_type,
                sector_code,
                status="failed",
                error_type=exc.__class__.__name__,
                error_message=redact_tushare_error(exc),
                fetched_at=item_started,
                processed_at=_now(),
            )

    init_db()
    conn = get_conn()
    try:
        summary = conn.execute(
            """
            SELECT COUNT(*) AS processed,
                   SUM(CASE WHEN status='passed' THEN 1 ELSE 0 END) AS passed,
                   SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
                   SUM(CASE WHEN status='source_no_observation' THEN 1 ELSE 0 END) AS source_no_observation,
                   COALESCE(SUM(raw_member_count), 0) AS raw_members,
                   COALESCE(SUM(written_member_count), 0) AS written_members
            FROM sector_membership_bulk_item_v2 WHERE job_id=? AND status<>'pending'
            """,
            (job_id,),
        ).fetchone()
        pending = conn.execute(
            "SELECT COUNT(*) AS count FROM sector_membership_bulk_item_v2 WHERE job_id=? AND status='pending'",
            (job_id,),
        ).fetchone()["count"]
    finally:
        conn.close()
    processed = int(summary["processed"] or 0)
    passed = int(summary["passed"] or 0)
    failed = int(summary["failed"] or 0)
    source_no_observation = int(summary["source_no_observation"] or 0)
    if pending:
        status = "partial"
    elif failed and (passed or source_no_observation):
        status = "degraded"
    elif failed:
        status = "failed"
    elif source_no_observation:
        status = "partial"
    else:
        status = "succeeded"
    _update_job(
        job_id,
        status=status,
        finished_at=_now() if not pending else None,
        processed_sector_count=processed,
        passed_sector_count=passed,
        failed_sector_count=failed,
        raw_member_count=int(summary["raw_members"] or 0),
        written_member_count=int(summary["written_members"] or 0),
        summary_json=json.dumps(
            {
                **(job.get("summary") or {}),
                "pending_sector_count": int(pending),
                "source_no_observation_sector_count": source_no_observation,
                "last_batch_processed": len(items),
            },
            ensure_ascii=False,
        ),
    )
    return _load_job(job_id) or {"job_id": job_id, "status": status}
