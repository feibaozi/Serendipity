from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from app.data_sources.audit import (
    apply_recent_success_fallback,
    persist_audit_run,
    recommended_config_from_items,
    recommended_config_with_recent_success,
    run_audit,
    write_audit_artifacts,
)
from app.data_sources.capabilities import get_source_capability_matrix
from app.data_sources.jobs import create_audit_job, execute_audit_job, get_audit_job, get_latest_audit_job
from app.data_sources.models import AuditItemResult
from app.db.connection import get_conn, init_db




class AuditJobResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None

class AuditRunResponse(BaseModel):
    ok: bool
    run_id: str | None = None
    status: str
    output_dir: str | None = None
    summary: dict
    mode: str = "full"


router = APIRouter(prefix="/data-sources", tags=["data-sources"])


@router.get("/capabilities")
def source_capabilities() -> dict:
    """Return the read-only source contract and latest audit evidence."""

    return {"ok": True, "data": get_source_capability_matrix(), "error": None}


@router.get("/audit/latest")
def latest_audit() -> dict:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT run_id, started_at, finished_at, overall_status, summary_json
            FROM data_source_audit_run
            ORDER BY started_at DESC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return {"ok": True, "data": None, "meta": {"message": "No audit run yet."}, "error": None}
        item_rows = conn.execute(
            """
            SELECT category, provider, endpoint, status, latest_date, row_count,
                   latency_ms, source_score, recommendation, error_type, error_message
            FROM data_source_audit_item
            WHERE run_id=?
            ORDER BY category, source_score DESC, provider
            """,
            (row["run_id"],),
        ).fetchall()
    finally:
        conn.close()
    item_dicts = [dict(item) for item in item_rows]
    audit_items = [AuditItemResult(**item) for item in item_dicts]
    recommended = apply_recent_success_fallback(recommended_config_from_items(audit_items))
    return {
        "ok": True,
        "data": {
            "run_id": row["run_id"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "status": row["overall_status"],
            "summary": json.loads(row["summary_json"] or "{}"),
            "recommended_config": recommended,
            "items": item_dicts,
        },
        "meta": {},
        "error": None,
    }


@router.post("/audit/run", response_model=AuditRunResponse)
def run_data_source_audit(mode: Literal["fast", "full"] = "fast") -> AuditRunResponse:
    result = run_audit(mode=mode)
    persist_audit_run(result)
    output_dir = write_audit_artifacts(result)
    config_path = output_dir / "recommended_data_sources.json"
    config_path.write_text(
        json.dumps(recommended_config_with_recent_success(result), ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    return AuditRunResponse(
        ok=True,
        run_id=result.run_id,
        status=result.overall_status,
        output_dir=str(output_dir),
        summary=result.summary,
        mode=str(result.summary.get("mode", mode)),
    )


@router.post("/audit/jobs", response_model=AuditJobResponse)
def create_data_source_audit_job(
    background_tasks: BackgroundTasks,
    mode: Literal["fast", "full"] = "fast",
) -> AuditJobResponse:
    job = create_audit_job(mode)
    background_tasks.add_task(execute_audit_job, job["job_id"], mode)
    return AuditJobResponse(ok=True, data=job)


@router.get("/audit/jobs/latest", response_model=AuditJobResponse)
def latest_data_source_audit_job() -> AuditJobResponse:
    return AuditJobResponse(ok=True, data=get_latest_audit_job())


@router.get("/audit/jobs/{job_id}", response_model=AuditJobResponse)
def get_data_source_audit_job(job_id: str) -> AuditJobResponse:
    job = get_audit_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Audit job not found")
    return AuditJobResponse(ok=True, data=job)
