from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.data_sources.tushare_client import query_tushare_df, redact_tushare_error
from app.db.connection import get_conn, init_db
from app.market_universe.sector_import import _load_audit, import_sector_membership_records
from app.market_universe.sector_sources import (
    _pick,
    _resolve_tushare_sector_code,
)
from app.market_universe.sectors import _normalize_date

TUSHARE_MEMBERSHIP_SOURCE = "tushare/ths_member"
MEMBERSHIP_FIELDS = "ts_code,con_code,con_name,weight,in_date,out_date,is_new"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _bounded(value: int, minimum: int, maximum: int, default: int) -> int:
    try:
        return max(minimum, min(int(value), maximum))
    except (TypeError, ValueError):
        return default


def _decode_summary(value: str | None) -> dict[str, Any]:
    try:
        parsed = json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _load_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM sector_membership_import_job_v2 WHERE job_id=?",
            (job_id,),
        ).fetchone()
        if not row:
            return None
        result = dict(row)
        result["summary"] = _decode_summary(result.pop("summary_json", "{}"))
        result["dry_run"] = bool(result.get("dry_run"))
        return result
    finally:
        conn.close()


def get_sector_membership_import_job(job_id: str) -> dict[str, Any] | None:
    return _load_job(job_id)


def list_sector_membership_import_jobs(limit: int = 20) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT job_id FROM sector_membership_import_job_v2 "
            "ORDER BY requested_at DESC LIMIT ?",
            (_bounded(limit, 1, 100, 20),),
        ).fetchall()
    finally:
        conn.close()
    return [job for row in rows if (job := _load_job(str(row["job_id"]))) is not None]


def _update_job(job_id: str, **changes: Any) -> None:
    allowed = {
        "status",
        "sector_code",
        "started_at",
        "finished_at",
        "next_offset",
        "page_count",
        "raw_count",
        "normalized_count",
        "written_count",
        "summary_json",
        "error_message",
    }
    unknown = set(changes) - allowed
    if unknown:
        raise ValueError(f"Unsupported job fields: {sorted(unknown)}")
    if not changes:
        return
    assignments = ", ".join(f"{key}=?" for key in changes)
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE sector_membership_import_job_v2 SET {assignments} WHERE job_id=?",
            [*changes.values(), job_id],
        )
        conn.commit()
    finally:
        conn.close()


def _load_pages(job_id: str) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT page_offset, records_json FROM sector_membership_import_page_v2 "
            "WHERE job_id=? ORDER BY page_offset",
            (job_id,),
        ).fetchall()
    finally:
        conn.close()
    result: list[dict[str, Any]] = []
    for row in rows:
        try:
            records = json.loads(row["records_json"] or "[]")
        except (TypeError, ValueError):
            records = []
        result.append(
            {
                "page_offset": int(row["page_offset"]),
                "records": records if isinstance(records, list) else [],
            }
        )
    return result


def _store_page_and_progress(
    *,
    job_id: str,
    page_offset: int,
    records: list[dict[str, Any]],
    next_offset: int,
    page_count: int,
    raw_count: int,
) -> None:
    fetched_at = _now()
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO sector_membership_import_page_v2
            (job_id, page_offset, row_count, records_json, fetched_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(job_id, page_offset) DO UPDATE SET
                row_count=excluded.row_count,
                records_json=excluded.records_json,
                fetched_at=excluded.fetched_at
            """,
            (
                job_id,
                page_offset,
                len(records),
                json.dumps(records, ensure_ascii=False, default=str),
                fetched_at,
            ),
        )
        conn.execute(
            """
            UPDATE sector_membership_import_job_v2
            SET next_offset=?, page_count=?, raw_count=?
            WHERE job_id=?
            """,
            (next_offset, page_count, raw_count, job_id),
        )
        conn.commit()
    finally:
        conn.close()


def _source_records(job: dict[str, Any], pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    requested_date = _normalize_date(job["as_of_date"])
    source_snapshot_date = _normalize_date(job.get("source_snapshot_date")) if job.get("source_snapshot_date") else None
    allows_snapshot = source_snapshot_date == requested_date
    unique: dict[str, dict[str, Any]] = {}
    for page in pages:
        for raw in page.get("records") or []:
            if not isinstance(raw, dict):
                continue
            in_date_raw = _pick(raw, "in_date", "inDate")
            out_date_raw = _pick(raw, "out_date", "outDate")
            if in_date_raw or out_date_raw:
                in_date = _normalize_date(in_date_raw) if in_date_raw else None
                out_date = _normalize_date(out_date_raw) if out_date_raw else None
                if in_date and in_date > requested_date:
                    continue
                if out_date and out_date <= requested_date:
                    continue
            elif not allows_snapshot:
                raise RuntimeError(
                    "historical membership import requires source in_date/out_date fields; "
                    "the selected source only returned a snapshot"
                )
            code = _pick(raw, "con_code", "stock_code", "ts_code")
            key = str(code or f"missing:{len(unique)}").strip().upper()
            unique.setdefault(
                key,
                {
                    **raw,
                    "sector_type": job["sector_type"],
                    "sector_code": job["sector_code"],
                    "sector_name": job["sector_name"],
                    "stock_code": code,
                    "stock_name": _pick(raw, "con_name", "stock_name", "name") or "",
                    "as_of_date": job["as_of_date"],
                },
            )
    return list(unique.values())


def create_sector_membership_import_job(
    *,
    audit_id: str,
    sector_type: str,
    sector_name: str,
    as_of_date: str,
    source_id: str = TUSHARE_MEMBERSHIP_SOURCE,
    page_size: int = 7000,
    max_pages: int = 100,
    min_match_rate: float = 0.98,
    dry_run: bool = True,
) -> dict[str, Any]:
    if source_id != TUSHARE_MEMBERSHIP_SOURCE:
        raise ValueError("Controlled membership job currently supports Tushare ths_member only")
    if sector_type not in {"concept", "industry"}:
        raise ValueError("sector_type must be concept or industry")
    if not audit_id or not sector_name.strip():
        raise ValueError("audit_id and sector_name are required")
    if not 0 <= float(min_match_rate) <= 1:
        raise ValueError("min_match_rate must be between 0 and 1")
    audit = _load_audit(audit_id)
    if not audit:
        raise ValueError("audit_id not found")
    if audit.get("status") != "passed":
        raise ValueError("source audit must be passed before creating an import job")
    if str(audit.get("source_id") or "") != source_id:
        raise ValueError("audit source does not match the requested import source")
    if str(audit.get("sector_type") or "") != sector_type:
        raise ValueError("audit sector_type does not match the requested import")
    audited_name = str(audit.get("sector_name") or "").strip()
    if audited_name and audited_name.casefold() != sector_name.strip().casefold():
        raise ValueError("audit sector_name does not match the requested import")
    normalized_date = _normalize_date(as_of_date)
    job_id = str(uuid.uuid4())
    requested_at = _now()
    summary = {
        "min_match_rate": float(min_match_rate),
        "sector_source": source_id,
        "audit_status": audit.get("status"),
    }
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO sector_membership_import_job_v2
            (job_id, adapter_id, source_id, audit_id, sector_type, sector_name,
             as_of_date, status, requested_at, page_size, max_pages, dry_run,
             summary_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                source_id,
                source_id,
                audit_id,
                sector_type,
                sector_name.strip(),
                normalized_date,
                requested_at,
                _bounded(page_size, 1, 10000, 7000),
                _bounded(max_pages, 1, 1000, 100),
                1 if dry_run else 0,
                json.dumps(summary, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return _load_job(job_id) or {"job_id": job_id, "status": "pending"}


def execute_sector_membership_import_job(job_id: str) -> dict[str, Any]:
    job = _load_job(job_id)
    if not job:
        raise ValueError("membership import job not found")
    if job["status"] == "succeeded":
        return job
    if job["status"] == "running":
        raise ValueError("membership import job is already running")
    _update_job(job_id, status="running", started_at=_now(), error_message=None)
    try:
        audit = _load_audit(job["audit_id"])
        if audit:
            latest_date = str(audit.get("latest_date") or "")[:10]
            if latest_date:
                job["source_snapshot_date"] = latest_date
        if not job.get("sector_code"):
            sector_code = _resolve_tushare_sector_code(job["sector_name"], job["sector_type"])
            _update_job(job_id, sector_code=sector_code)
            job["sector_code"] = sector_code

        pages = _load_pages(job_id)
        page_size = int(job["page_size"])
        max_pages = int(job["max_pages"])
        page_count = len(pages)
        raw_count = sum(len(page.get("records") or []) for page in pages)
        next_offset = int(job.get("next_offset") or 0)
        seen_signatures = {
            (
                len(page.get("records") or []),
                str((page.get("records") or [{}])[0]),
                str((page.get("records") or [{}])[-1]),
            )
            for page in pages
            if page.get("records")
        }
        complete = False
        while page_count < max_pages:
            frame = query_tushare_df(
                "ths_member",
                params={
                    "ts_code": job["sector_code"],
                    "limit": page_size,
                    "offset": next_offset,
                },
                fields=MEMBERSHIP_FIELDS,
            )
            records = [dict(row) for row in frame.to_dict("records")] if not frame.empty else []
            if not records:
                complete = True
                break
            signature = (len(records), str(records[0]), str(records[-1]))
            if signature in seen_signatures:
                raise RuntimeError("Tushare membership provider returned a repeated page")
            seen_signatures.add(signature)
            page_count += 1
            raw_count += len(records)
            next_offset += page_size
            _store_page_and_progress(
                job_id=job_id,
                page_offset=next_offset - page_size,
                records=records,
                next_offset=next_offset,
                page_count=page_count,
                raw_count=raw_count,
            )
            pages = _load_pages(job_id)
            if len(records) < page_size:
                complete = True
                break
        if not complete:
            raise RuntimeError(
                f"membership pagination incomplete: page_cap; pages={page_count}, page_size={page_size}"
            )

        records = _source_records({**job, "sector_code": job["sector_code"]}, pages)
        report = import_sector_membership_records(
            audit_id=job["audit_id"],
            records=records,
            as_of_date=job["as_of_date"],
            min_match_rate=float(job["summary"].get("min_match_rate", 0.98)),
            dry_run=bool(job["dry_run"]),
        )
        written_count = int((report.get("write_result") or {}).get("written_count") or 0)
        report_for_storage = {key: value for key, value in report.items() if key != "_normalized_records"}
        final_status = "succeeded" if report.get("status") == "ready" else "blocked"
        _update_job(
            job_id,
            status=final_status,
            finished_at=_now(),
            next_offset=next_offset,
            page_count=page_count,
            raw_count=raw_count,
            normalized_count=int(report.get("normalized_count") or 0),
            written_count=written_count,
            summary_json=json.dumps(
                {**job["summary"], "complete": True, "report": report_for_storage},
                ensure_ascii=False,
                default=str,
            ),
        )
    except Exception as exc:
        _update_job(
            job_id,
            status="failed",
            finished_at=_now(),
            error_message=redact_tushare_error(exc),
        )
    return _load_job(job_id) or {"job_id": job_id, "status": "failed"}
