"""Read-only scans and explicit retries for daily market-universe quality gaps."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.data_history.trade_calendar import (
    get_open_trade_dates,
    get_trade_calendar_quality,
)
from app.db.connection import get_conn, init_db
from app.market_universe.daily_update import (
    create_daily_update_job,
    execute_daily_update_job,
    get_daily_update_job,
    get_daily_update_quality,
)


SCAN_STATUSES = {"queued", "running", "succeeded", "failed"}
RETRYABLE_REASONS = {
    "history_state_missing",
    "history_state_not_strict",
    "universe_snapshot_missing",
    "daily_price_missing",
    "daily_price_scope_incomplete",
    "daily_price_close_missing",
}
DEFAULT_MAX_DATES = 31
MAX_MAX_DATES = 500
STALE_QUEUED_SCAN_SECONDS = 10 * 60


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _parse_date(value: Any, *, field_name: str) -> str:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD") from exc


def _parse_utc_timestamp(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _calendar_market(market: str) -> str:
    return "CN_A_SHARE" if market == "A_SHARE" else market


def build_quality_scan_action_summary(summary: dict[str, Any] | None) -> dict[str, Any]:
    """Build a read-only repair queue from the per-date scan evidence.

    This is deliberately derived from the existing ``date_results`` payload.
    It does not create jobs or change the core target-day gate; it only makes
    rolling-window attention dates actionable and explainable in the UI.
    """

    raw_results = (summary or {}).get("date_results") or []
    attention_dates: list[dict[str, Any]] = []
    reason_counts: Counter[str] = Counter()
    retryable_count = 0
    manual_review_count = 0
    for raw_item in raw_results:
        if not isinstance(raw_item, dict):
            continue
        quality_status = str(raw_item.get("quality_status") or "unknown")
        if quality_status == "passed":
            continue
        blocking_reasons = sorted(
            {
                str(reason)
                for reason in (raw_item.get("blocking_reasons") or [])
                if str(reason).strip()
            }
        )
        retryable_reasons = sorted(
            {
                str(reason)
                for reason in (raw_item.get("retryable_reasons") or [])
                if str(reason).strip()
            }
        )
        is_retryable = bool(raw_item.get("retryable"))
        if is_retryable:
            retryable_count += 1
            next_action = "create_audit_retry"
        else:
            manual_review_count += 1
            next_action = "manual_review_source_gap"
        reason_counts.update(blocking_reasons)
        attention_dates.append(
            {
                "as_of_date": raw_item.get("as_of_date"),
                "quality_status": quality_status,
                "retryable": is_retryable,
                "retryable_reasons": retryable_reasons,
                "blocking_reasons": blocking_reasons,
                "next_action": next_action,
            }
        )

    next_actions: list[str] = []
    if retryable_count:
        next_actions.append("create_audit_retry")
    if manual_review_count:
        next_actions.append("manual_review_source_gap")
    if attention_dates:
        next_actions.append("inspect_date_evidence")
    return {
        "version": 1,
        "attention_date_count": len(attention_dates),
        "retryable_date_count": retryable_count,
        "manual_review_date_count": manual_review_count,
        "attention_dates": attention_dates,
        "reason_counts": dict(sorted(reason_counts.items())),
        "next_actions": next_actions,
    }


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    summary = _json_load(payload.pop("summary_json", "{}"), {})
    if not isinstance(summary, dict):
        summary = {}
    if summary.get("date_results"):
        summary["action_summary"] = build_quality_scan_action_summary(summary)
    payload["summary"] = summary
    return payload


def _update_job(job_id: str, **fields: Any) -> None:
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
            f"UPDATE market_universe_daily_quality_scan_job_v2 SET {', '.join(assignments)} WHERE job_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()


def recover_stale_queued_quality_scan_jobs(
    *,
    max_age_seconds: int = STALE_QUEUED_SCAN_SECONDS,
) -> list[str]:
    """Mark quality scans orphaned before execution as failed and retryable."""

    init_db()
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=max(1, int(max_age_seconds)))
    recovered_at = _utc_now()
    recovered: list[str] = []
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT job_id, requested_at, summary_json
            FROM market_universe_daily_quality_scan_job_v2
            WHERE status='queued' AND started_at IS NULL
            """
        ).fetchall()
        for row in rows:
            requested_at = _parse_utc_timestamp(row[1])
            if requested_at is None or requested_at >= cutoff:
                continue
            summary = _json_load(row[2], {})
            summary["overall_quality_status"] = "failed"
            summary["recovery"] = {
                "reason": "stale_queued_job",
                "recovered_at": recovered_at,
                "max_age_seconds": int(max_age_seconds),
            }
            conn.execute(
                """
                UPDATE market_universe_daily_quality_scan_job_v2
                SET status='failed', finished_at=?, summary_json=?, error_message=?
                WHERE job_id=? AND status='queued' AND started_at IS NULL
                """,
                (
                    recovered_at,
                    json.dumps(summary, ensure_ascii=False),
                    "扫描在进入执行器前中断，已自动回收，可重新发起扫描",
                    str(row[0]),
                ),
            )
            if conn.execute("SELECT changes()").fetchone()[0]:
                recovered.append(str(row[0]))
        conn.commit()
    finally:
        conn.close()
    return recovered


def _resolve_window(
    start_date: str | None,
    end_date: str | None,
    *,
    market: str,
) -> tuple[str, str, list[str]]:
    calendar_market = _calendar_market(market)
    calendar_quality = get_trade_calendar_quality(market=calendar_market)
    latest = calendar_quality.get("max_trade_date")
    if not latest and not end_date:
        raise ValueError("trade calendar has no usable open date")
    effective_end = _parse_date(end_date or latest, field_name="end_date")
    effective_start = _parse_date(start_date, field_name="start_date") if start_date else (
        date.fromisoformat(effective_end) - timedelta(days=30)
    ).isoformat()
    if effective_start > effective_end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    dates = get_open_trade_dates(
        effective_start,
        effective_end,
        market=calendar_market,
    )
    if not dates:
        raise ValueError("requested range contains no open trade date")
    return effective_start, effective_end, dates


def create_daily_quality_scan_job(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "A_SHARE",
    max_dates: int = DEFAULT_MAX_DATES,
) -> dict[str, Any]:
    effective_market = str(market or "A_SHARE").strip() or "A_SHARE"
    safe_max_dates = max(1, min(int(max_dates or DEFAULT_MAX_DATES), MAX_MAX_DATES))
    effective_start, effective_end, target_dates = _resolve_window(
        start_date,
        end_date,
        market=effective_market,
    )
    if len(target_dates) > safe_max_dates:
        raise ValueError(
            f"requested range contains {len(target_dates)} open dates; max_dates is {safe_max_dates}"
        )

    init_db()
    recover_stale_queued_quality_scan_jobs()
    job_id = str(uuid.uuid4())
    summary = {
        "scan_type": "market_universe_daily_quality",
        "target_dates": target_dates,
        "date_results": [],
        "overall_quality_status": "queued",
        "retry_jobs": [],
    }
    summary["action_summary"] = build_quality_scan_action_summary(summary)
    now = _utc_now()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            """
            SELECT job_id
            FROM market_universe_daily_quality_scan_job_v2
            WHERE market=? AND status IN ('queued', 'running')
            LIMIT 1
            """,
            (effective_market,),
        ).fetchone()
        if active is not None:
            raise ValueError(f"Another daily quality scan is active: {active[0]}")
        conn.execute(
            """
            INSERT INTO market_universe_daily_quality_scan_job_v2
            (job_id, status, requested_at, market, start_date, end_date, max_dates, summary_json)
            VALUES (?, 'queued', ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                now,
                effective_market,
                effective_start,
                effective_end,
                safe_max_dates,
                json.dumps(summary, ensure_ascii=False),
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    job = get_daily_quality_scan_job(job_id)
    if job is None:
        raise RuntimeError("Created daily quality scan job cannot be loaded")
    return job


def get_daily_quality_scan_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM market_universe_daily_quality_scan_job_v2 WHERE job_id=?",
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def list_daily_quality_scan_jobs(limit: int = 20) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit or 20), 100))
    init_db()
    recover_stale_queued_quality_scan_jobs()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM market_universe_daily_quality_scan_job_v2
            ORDER BY requested_at DESC LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    finally:
        conn.close()
    return [_row_to_job(row) for row in rows if row is not None]


def _classify_report(report: dict[str, Any]) -> dict[str, Any]:
    reasons = [str(item) for item in report.get("blocking_reasons") or []]
    strict_ready = bool(report.get("strict_ready"))
    missing = any(reason.endswith("_missing") for reason in reasons)
    retryable_reasons = sorted(set(reasons) & RETRYABLE_REASONS)
    if strict_ready:
        quality_status = "passed"
    elif missing:
        quality_status = "missing"
    else:
        quality_status = "partial"
    return {
        "as_of_date": report.get("as_of_date"),
        "quality_status": quality_status,
        "strict_ready": strict_ready,
        "blocking_reasons": reasons,
        "retryable": bool(retryable_reasons),
        "retryable_reasons": retryable_reasons,
        "history_state": report.get("history_state") or {},
        "daily_price": report.get("daily_price") or {},
        "snapshot_id": (report.get("universe_snapshot") or {}).get("snapshot_id"),
    }


def classify_daily_quality_report(report: dict[str, Any]) -> dict[str, Any]:
    """Return the stable public classification used by schedulers and audits.

    The scan job uses the same classifier for every date in a window.  Keeping
    this small wrapper public lets a single target-day gate reuse exactly the
    same semantics without duplicating the missing/partial rules elsewhere.
    """

    return _classify_report(report)


def execute_daily_quality_scan_job(
    job_id: str,
    *,
    force: bool = False,
) -> dict[str, Any] | None:
    job = get_daily_quality_scan_job(job_id)
    if job is None:
        raise ValueError("Daily quality scan job not found")
    if job["status"] == "running":
        return job
    if job["status"] == "succeeded" and not force:
        return job

    _update_job(job_id, status="running", started_at=_utc_now(), error_message=None)
    try:
        summary = dict(job.get("summary") or {})
        target_dates = list(summary.get("target_dates") or [])
        date_results = [
            classify_daily_quality_report(
                get_daily_update_quality(
                    as_of_date=str(target),
                    market=str(job.get("market") or "A_SHARE"),
                )
            )
            for target in target_dates
        ]
        passed_count = sum(item["quality_status"] == "passed" for item in date_results)
        partial_count = sum(item["quality_status"] == "partial" for item in date_results)
        missing_count = sum(item["quality_status"] == "missing" for item in date_results)
        retryable_count = sum(bool(item["retryable"]) for item in date_results)
        summary.update(
            {
                "date_results": date_results,
                "overall_quality_status": "passed"
                if passed_count == len(date_results)
                else "attention",
                "retryable_dates": [
                    item["as_of_date"] for item in date_results if item["retryable"]
                ],
                "scanned_at": _utc_now(),
            }
        )
        summary["action_summary"] = build_quality_scan_action_summary(summary)
        _update_job(
            job_id,
            status="succeeded",
            finished_at=_utc_now(),
            passed_date_count=passed_count,
            partial_date_count=partial_count,
            missing_date_count=missing_count,
            retryable_date_count=retryable_count,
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
    return get_daily_quality_scan_job(job_id)


def _get_active_daily_update(*, market: str, as_of_date: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT job_id FROM market_universe_daily_update_job_v2
            WHERE market=? AND as_of_date=? AND status IN ('queued', 'running')
            LIMIT 1
            """,
            (market, as_of_date),
        ).fetchone()
    finally:
        conn.close()
    return get_daily_update_job(str(row[0])) if row is not None else None


def create_retry_jobs_from_daily_quality_scan(
    job_id: str,
    *,
    dry_run: bool = True,
    max_dates: int | None = None,
) -> dict[str, Any]:
    scan = get_daily_quality_scan_job(job_id)
    if scan is None:
        raise ValueError("Daily quality scan job not found")
    if scan["status"] != "succeeded":
        raise ValueError("Daily quality scan must finish before retry jobs are created")
    safe_limit = max(1, min(int(max_dates or 50), 100))
    candidates = [
        item
        for item in (scan.get("summary") or {}).get("date_results", [])
        if item.get("retryable")
    ][:safe_limit]
    created_jobs: list[dict[str, Any]] = []
    reused_active: list[str] = []
    for item in candidates:
        target = str(item.get("as_of_date") or "").strip()
        if not target:
            continue
        market = str(scan.get("market") or "A_SHARE")
        active_job = _get_active_daily_update(market=market, as_of_date=target)
        if active_job is not None:
            # A previous request may have created the first batch member and
            # failed before scheduling its background work. Reuse it so a retry
            # request can complete the batch instead of creating a duplicate.
            created_jobs.append(active_job)
            reused_active.append(target)
            continue
        created_jobs.append(
            create_daily_update_job(
                as_of_date=target,
                market=market,
                dry_run=dry_run,
                allow_queue=True,
            )
        )

    summary = dict(scan.get("summary") or {})
    summary["retry_jobs"] = [job["job_id"] for job in created_jobs]
    summary["retry_reused_active_dates"] = reused_active
    summary["retry_skipped_active_dates"] = reused_active
    summary["retry_requested_at"] = _utc_now()
    summary["retry_execution"] = {
        "status": "queued",
        "dry_run": bool(dry_run),
        "job_ids": [job["job_id"] for job in created_jobs],
        "job_count": len(created_jobs),
        "requested_at": summary["retry_requested_at"],
    }
    _update_job(job_id, summary_json=summary)
    updated = get_daily_quality_scan_job(job_id)
    if updated is None:
        raise RuntimeError("Daily quality scan job disappeared after retry creation")
    updated["retry_jobs_created"] = created_jobs
    updated["retry_reused_active_dates"] = reused_active
    updated["retry_skipped_active_dates"] = reused_active
    return updated


def execute_retry_jobs(jobs: list[dict[str, Any]]) -> None:
    """Execute explicitly created retry jobs; kept separate for API background tasks."""

    for job in jobs:
        execute_daily_update_job(str(job["job_id"]))


def execute_retry_jobs_and_refresh_scan(
    scan_job_id: str,
    jobs: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Run retry jobs and recompute the originating scan in place."""

    scan = get_daily_quality_scan_job(scan_job_id)
    if scan is None:
        return None
    summary = dict(scan.get("summary") or {})
    retry_execution = dict(summary.get("retry_execution") or {})
    retry_execution.update(
        {
            "status": "running",
            "started_at": _utc_now(),
        }
    )
    summary["retry_execution"] = retry_execution
    _update_job(scan_job_id, summary_json=summary)

    try:
        execute_retry_jobs(jobs)
        refreshed = execute_daily_quality_scan_job(scan_job_id, force=True)
        if refreshed is None or refreshed.get("status") != "succeeded":
            raise RuntimeError(
                str((refreshed or {}).get("error_message") or "quality scan refresh failed")
            )
        refreshed_summary = dict(refreshed.get("summary") or {})
        refreshed_retry_execution = dict(
            refreshed_summary.get("retry_execution") or retry_execution
        )
        refreshed_retry_execution.update(
            {
                "status": "succeeded",
                "finished_at": _utc_now(),
                "refresh_applied": True,
            }
        )
        refreshed_summary["retry_execution"] = refreshed_retry_execution
        _update_job(scan_job_id, summary_json=refreshed_summary)
    except Exception as exc:
        latest = get_daily_quality_scan_job(scan_job_id)
        latest_summary = dict((latest or {}).get("summary") or summary)
        failed_retry_execution = dict(
            latest_summary.get("retry_execution") or retry_execution
        )
        failed_retry_execution.update(
            {
                "status": "failed",
                "finished_at": _utc_now(),
                "refresh_applied": False,
                "error_message": str(exc),
            }
        )
        latest_summary["retry_execution"] = failed_retry_execution
        _update_job(scan_job_id, summary_json=latest_summary)
    return get_daily_quality_scan_job(scan_job_id)
