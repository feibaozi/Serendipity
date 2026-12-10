from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Literal

from app.data_sources.audit import persist_audit_run, recommended_config_with_recent_success, run_audit, write_audit_artifacts
from app.db.connection import get_conn, init_db

AuditJobMode = Literal["fast", "full"]
TERMINAL_STATUSES = {"succeeded", "failed"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_job(row) -> dict | None:
    if row is None:
        return None
    payload = dict(row)
    try:
        payload["summary"] = json.loads(payload.pop("summary_json") or "{}")
    except json.JSONDecodeError:
        payload["summary"] = {}
    return payload


def create_audit_job(mode: AuditJobMode) -> dict:
    init_db()
    job_id = str(uuid.uuid4())
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO data_source_audit_job
            (job_id, mode, status, requested_at, summary_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (job_id, mode, "queued", _utc_now(), "{}"),
        )
        conn.commit()
    finally:
        conn.close()
    job = get_audit_job(job_id)
    if job is None:
        raise RuntimeError("Created audit job cannot be loaded.")
    return job


def get_audit_job(job_id: str) -> dict | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT job_id, mode, status, requested_at, started_at, finished_at,
                   run_id, output_dir, summary_json, error_message
            FROM data_source_audit_job
            WHERE job_id=?
            """,
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def get_latest_audit_job() -> dict | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT job_id, mode, status, requested_at, started_at, finished_at,
                   run_id, output_dir, summary_json, error_message
            FROM data_source_audit_job
            ORDER BY requested_at DESC
            LIMIT 1
            """
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def _mark_job_running(job_id: str) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE data_source_audit_job
            SET status='running', started_at=?, error_message=NULL
            WHERE job_id=?
            """,
            (_utc_now(), job_id),
        )
        conn.commit()
    finally:
        conn.close()


def _mark_job_succeeded(job_id: str, run_id: str, output_dir: str, summary: dict) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE data_source_audit_job
            SET status='succeeded', finished_at=?, run_id=?, output_dir=?, summary_json=?, error_message=NULL
            WHERE job_id=?
            """,
            (_utc_now(), run_id, output_dir, json.dumps(summary, ensure_ascii=False), job_id),
        )
        conn.commit()
    finally:
        conn.close()


def _mark_job_failed(job_id: str, error_message: str) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE data_source_audit_job
            SET status='failed', finished_at=?, error_message=?
            WHERE job_id=?
            """,
            (_utc_now(), error_message[:1000], job_id),
        )
        conn.commit()
    finally:
        conn.close()


def execute_audit_job(job_id: str, mode: AuditJobMode) -> None:
    init_db()
    _mark_job_running(job_id)
    try:
        result = run_audit(mode=mode)
        persist_audit_run(result)
        output_dir = write_audit_artifacts(result)
        config_path = output_dir / "recommended_data_sources.json"
        config_path.write_text(
            json.dumps(recommended_config_with_recent_success(result), ensure_ascii=True, indent=2),
            encoding="utf-8",
        )
        _mark_job_succeeded(job_id, result.run_id, str(output_dir), result.summary)
    except Exception as exc:
        _mark_job_failed(job_id, f"{exc.__class__.__name__}: {exc}")
        raise
