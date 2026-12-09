
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates, get_trade_calendar_quality
from app.db.connection import get_conn, init_db

from .service import build_universe_snapshot, list_universe_rules


JOB_STATUSES = {"queued", "running", "partial", "succeeded", "failed"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _bounded_int(value: Any, minimum: int, maximum: int, default: int) -> int:
    try:
        return max(minimum, min(int(value), maximum))
    except (TypeError, ValueError):
        return default


def _parse_date(value: Any, field_name: str) -> date | None:
    if value in (None, ""):
        return None
    raw = str(value).strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD") from exc


def _json_load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    payload["rule_ids"] = _json_load(payload.pop("rule_ids_json", "[]"), [])
    payload["summary"] = _json_load(payload.pop("summary_json", "{}"), {})
    return payload


def _resolve_window(
    *,
    start_date: str | None,
    end_date: str | None,
) -> tuple[str, str, list[str]]:
    calendar = get_trade_calendar_quality(market="CN_A_SHARE")
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start is None and calendar.get("min_trade_date"):
        start = _parse_date(calendar["min_trade_date"], "calendar_min")
    if end is None and calendar.get("max_trade_date"):
        end = _parse_date(calendar["max_trade_date"], "calendar_max")
    if start is None or end is None:
        raise ValueError("trade calendar has no usable date range")
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    dates = get_open_trade_dates(start.isoformat(), end.isoformat(), market="CN_A_SHARE")
    if not dates:
        raise ValueError("selected date range has no open trading dates")
    return start.isoformat(), end.isoformat(), dates


def _resolve_rule_ids(
    rule_ids: list[str] | None,
    rule_version: str | None,
    market: str,
) -> list[str]:
    rules = list_universe_rules()
    requested = list(dict.fromkeys(
        str(rule_id).strip() for rule_id in (rule_ids or []) if str(rule_id).strip()
    ))
    if not requested:
        requested = [str(rule["rule_id"]) for rule in rules if rule["market"] == market]
    normalized: list[str] = []
    for rule_id in requested:
        matches = [
            rule for rule in rules
            if rule["rule_id"] == rule_id
            and (rule_version is None or rule["rule_version"] == rule_version)
        ]
        if not matches:
            raise ValueError(f"Unknown active universe rule: {rule_id}/{rule_version or 'latest'}")
        if any(rule["market"] != market for rule in matches):
            raise ValueError(f"Rule market mismatch for {rule_id}: expected {market}")
        normalized.append(rule_id)
    return normalized


def create_universe_backfill_job(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    rule_ids: list[str] | None = None,
    rule_version: str | None = None,
    market: str = "A_SHARE",
    max_dates: int = 20,
    source_run_id: str | None = None,
) -> dict[str, Any]:
    effective_market = str(market or "A_SHARE").strip() or "A_SHARE"
    start, end, dates = _resolve_window(start_date=start_date, end_date=end_date)
    normalized_rules = _resolve_rule_ids(rule_ids, rule_version, effective_market)
    safe_max_dates = _bounded_int(max_dates, 1, 100, 20)
    job_id = str(uuid.uuid4())
    source_id = str(source_run_id or f"universe-backfill:{job_id}")
    summary = {
        "rule_ids": normalized_rules,
        "rule_version": rule_version,
        "market": effective_market,
        "planned_date_count": len(dates),
        "max_dates_per_run": safe_max_dates,
        "failed_steps": [],
        "remaining_date_count": len(dates),
    }

    init_db()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            """
            SELECT job_id FROM market_universe_backfill_job_v2
            WHERE status IN ('queued', 'running')
            LIMIT 1
            """
        ).fetchone()
        if active is not None:
            raise ValueError(f"Another universe backfill job is active: {active[0]}")
        conn.execute(
            """
            INSERT INTO market_universe_backfill_job_v2
            (job_id, status, requested_at, market, rule_ids_json, rule_version,
             start_date, end_date, max_dates, total_date_count, summary_json,
             source_run_id)
            VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                _utc_now(),
                effective_market,
                json.dumps(normalized_rules, ensure_ascii=False),
                rule_version,
                start,
                end,
                safe_max_dates,
                len(dates),
                json.dumps(summary, ensure_ascii=False),
                source_id,
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    job = get_universe_backfill_job(job_id)
    if job is None:
        raise RuntimeError("Created universe backfill job cannot be loaded")
    return job


def get_universe_backfill_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM market_universe_backfill_job_v2 WHERE job_id=?",
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def list_universe_backfill_jobs(limit: int = 20) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM market_universe_backfill_job_v2
            ORDER BY requested_at DESC
            LIMIT ?
            """,
            (max(1, min(int(limit), 100)),),
        ).fetchall()
    finally:
        conn.close()
    return [_row_to_job(row) for row in rows if row is not None]


def _update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    assignments: list[str] = []
    values: list[Any] = []
    for key, value in fields.items():
        if key == "rule_ids_json" and not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False)
        if key == "summary_json" and not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False)
        assignments.append(f"{key}=?")
        values.append(value)
    values.append(job_id)
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE market_universe_backfill_job_v2 SET {', '.join(assignments)} WHERE job_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()

def execute_universe_backfill_job(job_id: str) -> dict[str, Any]:
    init_db()
    job = get_universe_backfill_job(job_id)
    if job is None:
        raise ValueError(f"Unknown universe backfill job: {job_id}")
    if job["status"] == "running":
        raise ValueError(f"Universe backfill job is already running: {job_id}")
    if job["status"] == "succeeded":
        return job

    dates = get_open_trade_dates(
        str(job["start_date"]),
        str(job["end_date"]),
        market="CN_A_SHARE",
    )
    rule_ids = list(job.get("rule_ids") or [])
    if not dates:
        _update_job(
            job_id,
            status="failed",
            finished_at=_utc_now(),
            error_message="selected date range has no open trading dates",
        )
        return get_universe_backfill_job(job_id) or {}
    if not rule_ids:
        _update_job(
            job_id,
            status="failed",
            finished_at=_utc_now(),
            error_message="universe backfill has no rules",
        )
        return get_universe_backfill_job(job_id) or {}

    cursor = str(job.get("last_completed_date") or "")
    remaining = [trade_date for trade_date in dates if not cursor or trade_date > cursor]
    if not remaining:
        _update_job(
            job_id,
            status="succeeded",
            finished_at=_utc_now(),
            error_message=None,
        )
        return get_universe_backfill_job(job_id) or {}

    summary = dict(job.get("summary") or {})
    summary.setdefault("failed_steps", [])
    summary["planned_date_count"] = len(dates)
    summary["remaining_date_count"] = len(remaining)
    summary["last_started_date"] = remaining[0]
    _update_job(
        job_id,
        status="running",
        started_at=job.get("started_at") or _utc_now(),
        finished_at=None,
        error_message=None,
        summary_json=summary,
    )

    processed_count = int(job.get("processed_date_count") or 0)
    success_date_count = int(job.get("success_date_count") or 0)
    failed_date_count = int(job.get("failed_date_count") or 0)
    snapshot_count = int(job.get("snapshot_count") or 0)
    max_dates = _bounded_int(job.get("max_dates"), 1, 100, 20)
    selected_dates = remaining[:max_dates]
    source_run_id = str(job.get("source_run_id") or f"universe-backfill:{job_id}")

    try:
        for trade_date in selected_dates:
            for rule_id in rule_ids:
                try:
                    build_universe_snapshot(
                        rule_id=rule_id,
                        rule_version=job.get("rule_version"),
                        market=str(job.get("market") or "A_SHARE"),
                        as_of_date=trade_date,
                        source_run_id=source_run_id,
                    )
                    snapshot_count += 1
                except Exception as exc:
                    failed_date_count += 1
                    failure = {
                        "date": trade_date,
                        "rule_id": rule_id,
                        "error": f"{exc.__class__.__name__}: {exc}",
                    }
                    failures = list(summary.get("failed_steps") or [])
                    failures.append(failure)
                    summary["failed_steps"] = failures[-100:]
                    summary["last_error"] = failure["error"]
                    summary["remaining_date_count"] = len(remaining)
                    _update_job(
                        job_id,
                        status="partial",
                        finished_at=_utc_now(),
                        processed_date_count=processed_count,
                        success_date_count=success_date_count,
                        failed_date_count=failed_date_count,
                        snapshot_count=snapshot_count,
                        summary_json=summary,
                        error_message=failure["error"],
                    )
                    return get_universe_backfill_job(job_id) or {}

            processed_count += 1
            success_date_count += 1
            cursor = trade_date
            summary["last_completed_date"] = cursor
            summary["remaining_date_count"] = len(remaining) - processed_count + int(job.get("processed_date_count") or 0)
            _update_job(
                job_id,
                status="running",
                processed_date_count=processed_count,
                success_date_count=success_date_count,
                failed_date_count=failed_date_count,
                snapshot_count=snapshot_count,
                last_completed_date=cursor,
                summary_json=summary,
                error_message=None,
            )

        remaining_count = len(dates) - processed_count
        summary["remaining_date_count"] = max(0, remaining_count)
        final_status = "succeeded" if remaining_count == 0 else "partial"
        _update_job(
            job_id,
            status=final_status,
            finished_at=_utc_now(),
            processed_date_count=processed_count,
            success_date_count=success_date_count,
            failed_date_count=failed_date_count,
            snapshot_count=snapshot_count,
            last_completed_date=cursor or None,
            summary_json=summary,
            error_message=None,
        )
    except Exception as exc:
        error_message = f"{exc.__class__.__name__}: {exc}"
        summary["last_error"] = error_message
        _update_job(
            job_id,
            status="failed",
            finished_at=_utc_now(),
            processed_date_count=processed_count,
            success_date_count=success_date_count,
            failed_date_count=failed_date_count,
            snapshot_count=snapshot_count,
            summary_json=summary,
            error_message=error_message,
        )
        raise

    return get_universe_backfill_job(job_id) or {}


def resume_universe_backfill_job(job_id: str) -> dict[str, Any]:
    return execute_universe_backfill_job(job_id)
