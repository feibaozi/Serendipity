"""Audited, date-batched daily-price backfills for point-in-time backtests."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.backtests.readiness import get_backtest_readiness
from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db
from app.market_universe.price_backfill import materialize_daily_price_snapshot, SOURCE_ID, DATA_VERSION
from app.market_universe.scope import resolve_universe_scope


JOB_TYPE = "backtest_stock_daily_bulk"
TERMINAL_STATUSES = {"succeeded", "partial", "failed"}
_CALENDAR_MARKET_BY_UNIVERSE_MARKET = {"A_SHARE": "CN_A_SHARE"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _bounded_int(value: Any, minimum: int, maximum: int, default: int) -> int:
    try:
        return max(minimum, min(int(value), maximum))
    except (TypeError, ValueError):
        return default


def _json_load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    payload["trade_dates"] = _json_load(payload.pop("trade_dates_json", None), [])
    payload["summary"] = _json_load(payload.pop("summary_json", None), {})
    return payload


def _update_job(
    job_id: str,
    *,
    status: str,
    started_at: str | None = None,
    finished_at: str | None = None,
    processed_count: int | None = None,
    success_count: int | None = None,
    partial_count: int | None = None,
    failed_count: int | None = None,
    rows_written: int | None = None,
    summary: dict[str, Any] | None = None,
    error_message: str | None = None,
) -> None:
    assignments = ["status=?"]
    values: list[Any] = [status]
    optional = {
        "started_at": started_at,
        "finished_at": finished_at,
        "processed_count": processed_count,
        "success_count": success_count,
        "partial_count": partial_count,
        "failed_count": failed_count,
        "rows_written": rows_written,
    }
    for column, value in optional.items():
        if value is not None:
            assignments.append(f"{column}=?")
            values.append(value)
    if summary is not None:
        assignments.append("summary_json=?")
        values.append(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    assignments.append("error_message=?")
    values.append((error_message or "")[:2000] or None)
    values.append(job_id)
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE backtest_daily_bulk_job_v2 SET {', '.join(assignments)} WHERE job_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()


def _calendar_market(snapshot: dict[str, Any]) -> str:
    return _CALENDAR_MARKET_BY_UNIVERSE_MARKET.get(
        str(snapshot.get("market") or "A_SHARE"),
        str(snapshot.get("market") or "CN_A_SHARE"),
    )


def _target_member_count(snapshot_id: str) -> int:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS count FROM market_universe_member_v2 "
            "WHERE snapshot_id=? AND is_included=1 AND is_tradable=1",
            (snapshot_id,),
        ).fetchone()
    finally:
        conn.close()
    return int(row["count"] or 0) if row else 0


def _missing_target_dates(
    snapshot_id: str,
    *,
    trade_dates: list[str],
    member_count: int,
) -> list[str]:
    """Return dates that do not have a strict row for every executable member."""

    if not trade_dates or member_count <= 0:
        return list(trade_dates)
    placeholders = ",".join("?" for _ in trade_dates)
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT d.trade_date, COUNT(DISTINCT d.stock_code) AS strict_count
            FROM stock_daily_v2 d
            JOIN market_universe_member_v2 m
              ON m.snapshot_id=? AND m.stock_code=d.stock_code
             AND m.is_included=1 AND m.is_tradable=1
            WHERE d.trade_date IN ({placeholders})
              AND d.close IS NOT NULL
              AND LOWER(COALESCE(d.quality_status, 'unknown')) IN ('verified', 'passed')
            GROUP BY d.trade_date
            """,
            [snapshot_id, *trade_dates],
        ).fetchall()
    finally:
        conn.close()
    complete = {
        str(row["trade_date"])
        for row in rows
        if int(row["strict_count"] or 0) >= member_count
    }
    return [trade_date for trade_date in trade_dates if trade_date not in complete]


def create_bulk_daily_backfill_job(
    *,
    universe_snapshot_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
    max_retries: int = 2,
) -> dict[str, Any]:
    """Create a date-batched backfill without making an external request."""

    scope = resolve_universe_scope(universe_snapshot_id)
    if scope.get("status") != "resolved":
        raise ValueError(f"Universe scope is {scope.get('status')}")
    snapshot = scope.get("snapshot") or {}
    if str(snapshot.get("rule_id") or "") != "BACKTEST_A":
        raise ValueError("Bulk daily backfill requires a BACKTEST_A snapshot")

    effective_start = str(start_date or snapshot.get("as_of_date") or "")[:10]
    effective_end = str(end_date or effective_start)[:10]
    if not effective_start or not effective_end:
        raise ValueError("Backfill requires start_date/end_date or snapshot as_of_date")
    if effective_start > effective_end:
        raise ValueError("start_date must be earlier than or equal to end_date")

    calendar_market = _calendar_market(snapshot)
    expected_dates = get_open_trade_dates(
        effective_start,
        effective_end,
        market=calendar_market,
    )
    if not expected_dates:
        raise ValueError("No open trading dates are available in the requested range")

    snapshot_id = str(scope["universe_snapshot_id"])
    member_count = _target_member_count(snapshot_id)
    if member_count <= 0:
        raise ValueError("BACKTEST_A snapshot has no executable members")
    missing_dates = _missing_target_dates(
        snapshot_id,
        trade_dates=expected_dates,
        member_count=member_count,
    )
    if not missing_dates:
        raise ValueError("Target snapshot already has strict daily-price coverage")

    safe_retries = _bounded_int(max_retries, 0, 5, 2)
    job_id = str(uuid.uuid4())
    summary = {
        "job_type": JOB_TYPE,
        "source_id": SOURCE_ID,
        "data_version": DATA_VERSION,
        "calendar_market": calendar_market,
        "expected_date_count": len(expected_dates),
        "missing_date_count": len(missing_dates),
        "member_count": member_count,
        "max_retries": safe_retries,
        "created_without_external_request": True,
    }
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO backtest_daily_bulk_job_v2
                (job_id, job_type, universe_snapshot_id, start_date, end_date,
                 status, requested_at, trade_dates_json, total_count, summary_json)
            VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)
            """,
            (
                job_id,
                JOB_TYPE,
                snapshot_id,
                effective_start,
                effective_end,
                _utc_now(),
                json.dumps(missing_dates, ensure_ascii=False),
                len(missing_dates),
                json.dumps(summary, ensure_ascii=False, sort_keys=True),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    job = get_bulk_daily_backfill_job(job_id)
    if job is None:
        raise RuntimeError("Created bulk backfill job cannot be loaded")
    job["max_retries"] = safe_retries
    return job


def get_bulk_daily_backfill_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """SELECT job_id, job_type, universe_snapshot_id, start_date, end_date,
                    status, requested_at, started_at, finished_at, trade_dates_json,
                    total_count, processed_count, success_count, partial_count,
                    failed_count, rows_written, summary_json, error_message
             FROM backtest_daily_bulk_job_v2 WHERE job_id=?""",
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def list_bulk_daily_backfill_jobs(limit: int = 20) -> list[dict[str, Any]]:
    safe_limit = _bounded_int(limit, 1, 100, 20)
    init_db()
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='backtest_daily_bulk_job_v2'"
        ).fetchone():
            return []
        rows = conn.execute(
            """SELECT job_id, job_type, universe_snapshot_id, start_date, end_date,
                    status, requested_at, started_at, finished_at, trade_dates_json,
                    total_count, processed_count, success_count, partial_count,
                    failed_count, rows_written, summary_json, error_message
             FROM backtest_daily_bulk_job_v2
             ORDER BY requested_at DESC LIMIT ?""",
            (safe_limit,),
        ).fetchall()
    finally:
        conn.close()
    return [job for row in rows if (job := _row_to_job(row)) is not None]


def create_bulk_daily_backfill_retry_job(
    job_id: str,
    *,
    max_retries: int = 3,
) -> dict[str, Any]:
    """Create a child job for only the failed dates of a completed job."""

    parent = get_bulk_daily_backfill_job(job_id)
    if parent is None:
        raise ValueError(f"Bulk daily backfill job not found: {job_id}")
    if parent["status"] not in TERMINAL_STATUSES:
        raise ValueError("Only a completed bulk backfill job can be retried")
    failed_dates = [
        str(item.get("trade_date") or "")
        for item in (parent.get("summary") or {}).get("failed_dates", [])
        if str(item.get("trade_date") or "")
    ]
    if not failed_dates:
        raise ValueError("Bulk daily backfill job has no failed dates to retry")

    safe_retries = _bounded_int(max_retries, 0, 5, 3)
    summary = {
        "job_type": f"{JOB_TYPE}_retry",
        "retry_of": parent["job_id"],
        "source_id": SOURCE_ID,
        "data_version": DATA_VERSION,
        "calendar_market": (parent.get("summary") or {}).get("calendar_market", "CN_A_SHARE"),
        "expected_date_count": len(failed_dates),
        "missing_date_count": len(failed_dates),
        "member_count": (parent.get("summary") or {}).get("member_count"),
        "max_retries": safe_retries,
        "created_without_external_request": True,
    }
    retry_id = str(uuid.uuid4())
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO backtest_daily_bulk_job_v2
                (job_id, job_type, universe_snapshot_id, start_date, end_date,
                 status, requested_at, trade_dates_json, total_count, summary_json)
            VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)
            """,
            (
                retry_id,
                f"{JOB_TYPE}_retry",
                parent["universe_snapshot_id"],
                parent["start_date"],
                parent["end_date"],
                _utc_now(),
                json.dumps(failed_dates, ensure_ascii=False),
                len(failed_dates),
                json.dumps(summary, ensure_ascii=False, sort_keys=True),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    retry = get_bulk_daily_backfill_job(retry_id)
    if retry is None:
        raise RuntimeError("Created retry job cannot be loaded")
    return retry


def execute_bulk_daily_backfill_job(job_id: str) -> None:
    """Fetch each missing date and retain a per-date audit trail."""

    job = get_bulk_daily_backfill_job(job_id)
    if job is None:
        raise ValueError(f"Bulk daily backfill job not found: {job_id}")
    if job["status"] not in {"queued", "failed", "partial"}:
        return

    dates = list(job.get("trade_dates") or [])
    max_retries = _bounded_int(
        (job.get("summary") or {}).get("max_retries"),
        0,
        5,
        2,
    )
    summary: dict[str, Any] = {
        **(job.get("summary") or {}),
        "failed_dates": [],
        "partial_dates": [],
        "source_rows_by_date": {},
        "scope_missing_by_date": {},
        "attempts_total": 0,
    }
    processed = success = partial = failed = rows_written = 0
    _update_job(
        job_id,
        status="running",
        started_at=_utc_now(),
        processed_count=0,
        success_count=0,
        partial_count=0,
        failed_count=0,
        rows_written=0,
        summary=summary,
        error_message=None,
    )
    try:
        for trade_date in dates:
            result: dict[str, Any] | None = None
            last_error: str | None = None
            for attempt in range(max_retries + 1):
                summary["attempts_total"] += 1
                try:
                    result = materialize_daily_price_snapshot(
                        as_of_date=trade_date,
                        universe_snapshot_id=job["universe_snapshot_id"],
                        write=True,
                        max_retries=0,
                    )
                    if result.get("source_error"):
                        raise RuntimeError(str(result["source_error"]))
                    if int(result.get("source_row_count") or 0) <= 0:
                        raise RuntimeError("daily source returned no rows")
                    last_error = None
                    break
                except Exception as exc:
                    last_error = f"{exc.__class__.__name__}: {exc}"[:500]
            if last_error:
                failed += 1
                summary["failed_dates"].append({"trade_date": trade_date, "error": last_error})
            else:
                source_rows = int((result or {}).get("source_row_count") or 0)
                rows_written += int(((result or {}).get("write") or {}).get("written_count") or 0)
                summary["source_rows_by_date"][trade_date] = source_rows
                scope_missing = int((result or {}).get("scope_missing_count") or 0)
                if scope_missing:
                    partial += 1
                    summary["partial_dates"].append(trade_date)
                    summary["scope_missing_by_date"][trade_date] = scope_missing
                else:
                    success += 1
            processed += 1
            _update_job(
                job_id,
                status="running",
                processed_count=processed,
                success_count=success,
                partial_count=partial,
                failed_count=failed,
                rows_written=rows_written,
                summary=summary,
            )

        readiness = get_backtest_readiness(
            job["universe_snapshot_id"],
            entry_date=job["start_date"],
            end_date=job["end_date"],
            valuation_policy="carry_forward_last_close",
        )
        summary["readiness_after"] = readiness.get("data") or {}
        final_status = "failed" if failed and not (success or partial) else "partial" if failed or partial else "succeeded"
        _update_job(
            job_id,
            status=final_status,
            finished_at=_utc_now(),
            processed_count=processed,
            success_count=success,
            partial_count=partial,
            failed_count=failed,
            rows_written=rows_written,
            summary=summary,
            error_message=(summary["failed_dates"][0]["error"] if summary["failed_dates"] else None),
        )
    except Exception as exc:
        _update_job(
            job_id,
            status="failed",
            finished_at=_utc_now(),
            processed_count=processed,
            success_count=success,
            partial_count=partial,
            failed_count=failed,
            rows_written=rows_written,
            summary={**summary, "exception": f"{exc.__class__.__name__}: {exc}"[:500]},
            error_message=f"{exc.__class__.__name__}: {exc}",
        )
        raise
