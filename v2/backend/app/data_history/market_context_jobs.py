from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.data_history.market_context_quality import get_market_context_quality
from app.db.connection import get_conn, init_db


JOB_TYPE = "market_context_audit"
ACTIVE_STATUSES = {"queued", "running"}
MAX_AUDIT_DATES = 500
STALE_QUEUED_SECONDS = 10 * 60


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _parse_timestamp(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    payload["summary"] = _json_load(payload.pop("summary_json", "{}"), {})
    return payload


def _update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    assignments: list[str] = []
    values: list[Any] = []
    for key, value in fields.items():
        if key == "summary_json" and not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False)
        assignments.append(f"{key}=?")
        values.append(value)
    values.append(job_id)
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE market_context_quality_job_v2 SET {', '.join(assignments)} WHERE job_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()


def recover_stale_market_context_audit_jobs(
    *,
    max_age_seconds: int = STALE_QUEUED_SECONDS,
) -> list[str]:
    """Recover jobs that were created but never handed to the executor."""

    init_db()
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=max(1, int(max_age_seconds)))
    recovered_at = _utc_now()
    recovered: list[str] = []
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT job_id, requested_at, summary_json
            FROM market_context_quality_job_v2
            WHERE status='queued' AND started_at IS NULL
            """
        ).fetchall()
        for row in rows:
            requested_at = _parse_timestamp(row[1])
            if requested_at is None or requested_at >= cutoff:
                continue
            summary = _json_load(row[2], {})
            summary["recovery"] = {
                "reason": "stale_queued_job",
                "recovered_at": recovered_at,
                "max_age_seconds": int(max_age_seconds),
            }
            conn.execute(
                """
                UPDATE market_context_quality_job_v2
                SET status='failed', finished_at=?, summary_json=?, error_message=?
                WHERE job_id=? AND status='queued' AND started_at IS NULL
                """,
                (
                    recovered_at,
                    json.dumps(summary, ensure_ascii=False),
                    "市场上下文审计任务在进入执行器前中断，已自动回收，可重新创建审计",
                    str(row[0]),
                ),
            )
            if conn.execute("SELECT changes()").fetchone()[0]:
                recovered.append(str(row[0]))
        conn.commit()
    finally:
        conn.close()
    return recovered


def _resolve_scope(
    *,
    start_date: str | None,
    end_date: str | None,
    market: str,
) -> tuple[dict[str, Any], list[str]]:
    context = get_market_context_quality(
        start_date=start_date,
        end_date=end_date,
        market=market,
    )
    target_dates = [str(item) for item in context.get("expected_dates") or []]
    if not context.get("calendar_available"):
        raise ValueError("trade calendar is not available for market context audit")
    if not target_dates:
        raise ValueError("requested range contains no open trade date")
    if len(target_dates) > MAX_AUDIT_DATES:
        raise ValueError(f"requested range contains more than {MAX_AUDIT_DATES} open trade dates")
    return context, target_dates


def create_market_context_audit_job(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
) -> dict[str, Any]:
    effective_market = str(market or "CN_A_SHARE").strip() or "CN_A_SHARE"
    context, target_dates = _resolve_scope(
        start_date=start_date,
        end_date=end_date,
        market=effective_market,
    )
    init_db()
    recover_stale_market_context_audit_jobs()
    job_id = str(uuid.uuid4())
    now = _utc_now()
    summary = {
        "audit_type": JOB_TYPE,
        "read_only": True,
        "target_dates": target_dates,
        "overall_quality_status": "queued",
        "created_scope": {
            "start_date": context.get("start_date"),
            "end_date": context.get("end_date"),
            "market": effective_market,
        },
    }
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            """
            SELECT job_id
            FROM market_context_quality_job_v2
            WHERE market=? AND status IN ('queued', 'running')
            LIMIT 1
            """,
            (effective_market,),
        ).fetchone()
        if active is not None:
            raise ValueError(f"Another market context audit is active: {active[0]}")
        conn.execute(
            """
            INSERT INTO market_context_quality_job_v2
            (job_id, job_type, status, requested_at, market, start_date, end_date,
             total_date_count, summary_json)
            VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                JOB_TYPE,
                now,
                effective_market,
                context.get("start_date"),
                context.get("end_date"),
                len(target_dates),
                json.dumps(summary, ensure_ascii=False),
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    job = get_market_context_audit_job(job_id)
    if job is None:
        raise RuntimeError("Created market context audit job cannot be loaded")
    return job


def get_market_context_audit_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM market_context_quality_job_v2 WHERE job_id=?",
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def list_market_context_audit_jobs(limit: int = 20) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit or 20), 100))
    init_db()
    recover_stale_market_context_audit_jobs()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM market_context_quality_job_v2
            ORDER BY requested_at DESC LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    finally:
        conn.close()
    return [item for row in rows if (item := _row_to_job(row)) is not None]


def _date_results(context: dict[str, Any]) -> list[dict[str, Any]]:
    breadth = context.get("breadth") or {}
    snapshot = context.get("snapshot") or {}
    missing_breadth = set(breadth.get("missing_dates") or [])
    incomplete_breadth = set(breadth.get("incomplete_dates") or [])
    missing_snapshot = set(snapshot.get("missing_dates") or [])
    non_passed_snapshot = set(snapshot.get("non_passed_dates") or [])
    missing_dependency = set(snapshot.get("dependency_missing_dates") or [])
    results: list[dict[str, Any]] = []
    for trade_date in context.get("expected_dates") or []:
        reasons: list[str] = []
        if trade_date in missing_breadth:
            reasons.append("market_breadth_date_missing")
        if trade_date in incomplete_breadth:
            reasons.append("market_breadth_fields_incomplete")
        if trade_date in missing_snapshot:
            reasons.append("market_snapshot_date_missing")
        if trade_date in non_passed_snapshot:
            reasons.append("market_snapshot_quality_degraded")
        if trade_date in missing_dependency:
            reasons.append("market_snapshot_breadth_dependency_incomplete")
        if not reasons:
            status = "passed"
        elif any(reason.endswith("_date_missing") for reason in reasons):
            status = "failed"
        else:
            status = "warning"
        results.append({
            "trade_date": trade_date,
            "status": status,
            "blocking_reasons": reasons,
        })
    return results


def execute_market_context_audit_job(job_id: str) -> dict[str, Any] | None:
    job = get_market_context_audit_job(job_id)
    if job is None:
        raise ValueError("Market context audit job not found")
    if job.get("status") == "running":
        return job
    if job.get("status") == "succeeded":
        return job

    _update_job(job_id, status="running", started_at=_utc_now(), error_message=None)
    try:
        context = get_market_context_quality(
            start_date=str(job.get("start_date") or ""),
            end_date=str(job.get("end_date") or ""),
            market=str(job.get("market") or "CN_A_SHARE"),
        )
        date_results = _date_results(context)
        passed_count = sum(item["status"] == "passed" for item in date_results)
        warning_count = sum(item["status"] == "warning" for item in date_results)
        failed_count = sum(item["status"] == "failed" for item in date_results)
        overall_status = str(context.get("overall_status") or "failed")
        job_status = "succeeded" if overall_status == "passed" else (
            "partial" if overall_status in {"warning", "pending"} else "failed"
        )
        summary = {
            "audit_type": JOB_TYPE,
            "read_only": True,
            "overall_quality_status": overall_status,
            "blocking_reasons": list(context.get("blocking_reasons") or []),
            "date_results": date_results,
            "result": context,
            "audited_at": _utc_now(),
        }
        _update_job(
            job_id,
            status=job_status,
            finished_at=_utc_now(),
            processed_date_count=len(date_results),
            passed_date_count=passed_count,
            warning_date_count=warning_count,
            failed_date_count=failed_count,
            summary_json=summary,
            error_message=None,
        )
    except Exception as exc:
        _update_job(
            job_id,
            status="failed",
            finished_at=_utc_now(),
            error_message=str(exc),
        )
    return get_market_context_audit_job(job_id)
