from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.data_history.market_breadth import upsert_market_breadth_records
from app.data_history.market_context_quality import get_market_context_quality
from app.data_history.market_snapshot import list_market_snapshots, upsert_market_snapshot
from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db


JOB_TYPE = "market_context_repair"
TERMINAL_STATUSES = {"succeeded", "partial", "failed"}
MAX_DATES = 500
STALE_AFTER_SECONDS = 15 * 60


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_load(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback
    return parsed


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    raw = payload.pop("summary_json", None)
    payload["summary"] = _json_load(raw, {})
    return payload


def _is_stale(value: str | None) -> bool:
    if not value:
        return False
    try:
        started = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - started).total_seconds() > STALE_AFTER_SECONDS
    except ValueError:
        return False


def recover_stale_market_context_repair_jobs() -> int:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT job_id, started_at
            FROM market_context_repair_job_v2
            WHERE status IN ('queued', 'running')
            """
        ).fetchall()
        stale_ids = [str(row["job_id"]) for row in rows if _is_stale(row["started_at"])]
        if stale_ids:
            conn.executemany(
                """
                UPDATE market_context_repair_job_v2
                SET status='failed', finished_at=?, error_message=?
                WHERE job_id=?
                """,
                [(_utc_now(), "repair job became stale; retry requires explicit user action", job_id) for job_id in stale_ids],
            )
            conn.commit()
        return len(stale_ids)
    finally:
        conn.close()


def _update_job(job_id: str, **changes: Any) -> None:
    if not changes:
        return
    assignments: list[str] = []
    values: list[Any] = []
    for key, value in changes.items():
        column = "summary_json" if key == "summary" else key
        if key == "summary":
            value = json.dumps(value or {}, ensure_ascii=False)
        assignments.append(f"{column}=?")
        values.append(value)
    values.append(job_id)
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE market_context_repair_job_v2 SET {', '.join(assignments)} WHERE job_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()


def get_market_context_repair_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT job_id, job_type, status, requested_at, started_at, finished_at,
                   market, start_date, end_date, write_mode, total_date_count,
                   processed_date_count, breadth_written_count, snapshot_written_count,
                   passed_date_count, partial_date_count, failed_date_count,
                   summary_json, error_message
            FROM market_context_repair_job_v2
            WHERE job_id=?
            """,
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def list_market_context_repair_jobs(limit: int = 20) -> list[dict[str, Any]]:
    recover_stale_market_context_repair_jobs()
    init_db()
    safe_limit = max(1, min(int(limit or 20), 100))
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT job_id, job_type, status, requested_at, started_at, finished_at,
                   market, start_date, end_date, write_mode, total_date_count,
                   processed_date_count, breadth_written_count, snapshot_written_count,
                   passed_date_count, partial_date_count, failed_date_count,
                   summary_json, error_message
            FROM market_context_repair_job_v2
            ORDER BY requested_at DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    finally:
        conn.close()
    return [item for row in rows if (item := _row_to_job(row)) is not None]


def _active_job_exists(market: str) -> bool:
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT job_id
            FROM market_context_repair_job_v2
            WHERE market=? AND status IN ('queued', 'running')
            ORDER BY requested_at DESC
            LIMIT 1
            """,
            (market,),
        ).fetchone()
    finally:
        conn.close()
    return row is not None


def create_market_context_repair_job(
    *,
    start_date: str,
    end_date: str,
    market: str = "CN_A_SHARE",
    confirm_write: bool = False,
) -> dict[str, Any]:
    if not confirm_write:
        raise ValueError("Formal market context repair requires explicit confirm_write=true")
    if not start_date or not end_date:
        raise ValueError("start_date and end_date are required")
    if str(start_date) > str(end_date):
        raise ValueError("start_date must not be after end_date")
    init_db()
    recover_stale_market_context_repair_jobs()
    if _active_job_exists(market):
        raise ValueError(f"Another market context repair is active for {market}")
    target_dates = get_open_trade_dates(start_date, end_date, market=market)
    if not target_dates:
        raise ValueError("No open trade dates in the requested repair range")
    if len(target_dates) > MAX_DATES:
        raise ValueError(f"Repair range exceeds the {MAX_DATES}-date safety limit")
    job_id = str(uuid.uuid4())
    summary = {
        "repair_type": JOB_TYPE,
        "read_only": False,
        "write_mode": "explicit_write",
        "target_dates": target_dates,
        "repair_policy": {
            "historical_breadth_source": "stock_daily_v2_derived",
            "historical_broken_board": "not_invented_when_unavailable",
            "historical_snapshot": "degraded_context_only",
            "preserve_existing_passed": True,
        },
        "date_results": [],
        "created_at": _utc_now(),
    }
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_context_repair_job_v2
                (job_id, job_type, status, requested_at, market, start_date, end_date,
                 write_mode, total_date_count, summary_json)
            VALUES (?, ?, 'queued', ?, ?, ?, ?, 'explicit_write', ?, ?)
            """,
            (
                job_id,
                JOB_TYPE,
                _utc_now(),
                market,
                target_dates[0],
                target_dates[-1],
                len(target_dates),
                json.dumps(summary, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    created = get_market_context_repair_job(job_id)
    if created is None:
        raise RuntimeError("Created market context repair job cannot be loaded")
    return created


def _complete_breadth(row: dict[str, Any] | None) -> bool:
    if not row:
        return False
    return all(row.get(field) is not None for field in (
        "amount", "up_count", "down_count", "limit_up_count", "limit_down_count", "broken_board_count",
    ))


def _existing_breadth(trade_date: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM market_breadth_daily_v2
            WHERE trade_date=?
            ORDER BY CASE WHEN quality_status='passed' THEN 0 ELSE 1 END, fetched_at DESC
            """,
            (trade_date,),
        ).fetchall()
    finally:
        conn.close()
    for row in rows:
        item = dict(row)
        if _complete_breadth(item):
            return item
    return dict(rows[0]) if rows else None


def _derive_breadth_from_stock_daily(trade_date: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = conn.execute(
            """
            WITH ranked AS (
                SELECT stock_code, pct_change, amount,
                       ROW_NUMBER() OVER (
                           PARTITION BY stock_code
                           ORDER BY fetched_at DESC, source_id
                       ) AS rn
                FROM stock_daily_v2
                WHERE trade_date=?
            )
            SELECT COUNT(*) AS total_stock_count,
                   SUM(CASE WHEN pct_change > 0 THEN 1 ELSE 0 END) AS up_count,
                   SUM(CASE WHEN pct_change < 0 THEN 1 ELSE 0 END) AS down_count,
                   SUM(CASE WHEN pct_change >= 9.8 THEN 1 ELSE 0 END) AS limit_up_count,
                   SUM(CASE WHEN pct_change <= -9.8 THEN 1 ELSE 0 END) AS limit_down_count,
                   SUM(CASE WHEN pct_change IS NULL THEN 1 ELSE 0 END) AS missing_pct_change_count,
                   SUM(CASE WHEN amount IS NULL THEN 1 ELSE 0 END) AS missing_amount_count,
                   SUM(amount) AS amount
            FROM ranked
            WHERE rn=1
            """,
            (trade_date,),
        ).fetchone()
    finally:
        conn.close()
    if row is None or int(row["total_stock_count"] or 0) == 0:
        return None
    missing_pct = int(row["missing_pct_change_count"] or 0)
    missing_amount = int(row["missing_amount_count"] or 0)
    return {
        "trade_date": trade_date,
        "amount": row["amount"],
        "amount_unit": "stock_daily_source_native",
        "up_count": row["up_count"] if not missing_pct else None,
        "down_count": row["down_count"] if not missing_pct else None,
        "limit_up_count": row["limit_up_count"] if not missing_pct else None,
        "limit_down_count": row["limit_down_count"] if not missing_pct else None,
        "broken_board_count": None,
        "total_stock_count": row["total_stock_count"],
        "derivation_json": {
            "formula_version": "market_context_repair_v1",
            "source": "stock_daily_v2",
            "dedupe": "latest fetched_at per stock_code",
            "up_count": "pct_change > 0",
            "down_count": "pct_change < 0",
            "limit_up_count": "pct_change >= 9.8",
            "limit_down_count": "pct_change <= -9.8",
            "broken_board_count": "not_derived_without_intraday_or_provider_history",
            "missing_pct_change_count": missing_pct,
            "missing_amount_count": missing_amount,
        },
    }


def _repair_one_date(trade_date: str) -> dict[str, Any]:
    existing = _existing_breadth(trade_date)
    breadth_written = 0
    breadth = existing if _complete_breadth(existing) else _derive_breadth_from_stock_daily(trade_date)
    if breadth is None:
        return {
            "trade_date": trade_date,
            "status": "failed",
            "blocking_reasons": ["historical_stock_daily_missing"],
            "breadth_written": 0,
            "snapshot_written": 0,
        }
    if not _complete_breadth(existing):
        write_result = upsert_market_breadth_records(
            [breadth],
            source_id="derived/stock_daily_v2",
            fetched_at=_utc_now(),
            data_version="market_context_repair_v1",
            quality_status="degraded",
        )
        breadth_written = int(write_result.get("written_count") or 0)
        breadth = _existing_breadth(trade_date) or breadth

    existing_snapshots = list_market_snapshots(start_date=trade_date, end_date=trade_date, snapshot_type="close", limit=5)
    passed_snapshot = next((row for row in existing_snapshots if str(row.get("market_status")) == "passed"), None)
    snapshot_written = 0
    if passed_snapshot is None:
        snapshot = {
            "snapshot_at": f"{trade_date}T15:00:00+08:00",
            "status": "degraded",
            "market_breadth": {
                field: breadth.get(field)
                for field in (
                    "trade_date", "amount", "amount_unit", "up_count", "down_count",
                    "limit_up_count", "limit_down_count", "broken_board_count", "total_stock_count",
                )
            },
            "sector_leaders": [],
            "watch_quotes": [],
            "source_summary": [{
                "source_id": "derived/stock_daily_v2",
                "status": "degraded",
                "reason": "historical sector and watch quote context is unavailable",
            }],
            "quality_flags": [
                "historical_repair_context_incomplete",
                "historical_broken_board_unavailable",
                "historical_sector_quote_context_unavailable",
            ],
        }
        saved_snapshot = upsert_market_snapshot(snapshot, snapshot_type="close")
        snapshot_written = 1 if saved_snapshot else 0

    reasons: list[str] = []
    if breadth.get("broken_board_count") is None:
        reasons.append("historical_broken_board_unavailable")
    if snapshot_written:
        reasons.append("historical_sector_quote_context_unavailable")
    quality = get_market_context_quality(start_date=trade_date, end_date=trade_date)
    status = "passed" if quality.get("overall_status") == "passed" else "partial"
    return {
        "trade_date": trade_date,
        "status": status,
        "blocking_reasons": list(dict.fromkeys(reasons + list(quality.get("blocking_reasons") or []))),
        "breadth_written": breadth_written,
        "snapshot_written": snapshot_written,
    }


def execute_market_context_repair_job(job_id: str) -> dict[str, Any] | None:
    job = get_market_context_repair_job(job_id)
    if job is None:
        raise ValueError("Market context repair job not found")
    if job.get("status") == "running" or job.get("status") == "succeeded":
        return job
    target_dates = list((job.get("summary") or {}).get("target_dates") or [])
    _update_job(job_id, status="running", started_at=_utc_now(), finished_at=None, error_message=None)
    date_results: list[dict[str, Any]] = []
    breadth_written = 0
    snapshot_written = 0
    passed_count = 0
    partial_count = 0
    failed_count = 0
    try:
        for trade_date in target_dates:
            result = _repair_one_date(str(trade_date))
            date_results.append(result)
            breadth_written += int(result.get("breadth_written") or 0)
            snapshot_written += int(result.get("snapshot_written") or 0)
            if result["status"] == "passed":
                passed_count += 1
            elif result["status"] == "partial":
                partial_count += 1
            else:
                failed_count += 1
            summary = dict(job.get("summary") or {})
            summary["date_results"] = date_results
            _update_job(
                job_id,
                processed_date_count=len(date_results),
                breadth_written_count=breadth_written,
                snapshot_written_count=snapshot_written,
                passed_date_count=passed_count,
                partial_date_count=partial_count,
                failed_date_count=failed_count,
                summary=summary,
            )
        status = "succeeded" if failed_count == 0 and partial_count == 0 else ("partial" if passed_count or partial_count else "failed")
        summary = dict(job.get("summary") or {})
        summary["date_results"] = date_results
        summary["finished_quality"] = get_market_context_quality(
            start_date=str(job.get("start_date") or ""),
            end_date=str(job.get("end_date") or ""),
            market=str(job.get("market") or "CN_A_SHARE"),
        )
        _update_job(
            job_id,
            status=status,
            finished_at=_utc_now(),
            processed_date_count=len(date_results),
            breadth_written_count=breadth_written,
            snapshot_written_count=snapshot_written,
            passed_date_count=passed_count,
            partial_date_count=partial_count,
            failed_date_count=failed_count,
            summary=summary,
            error_message=None,
        )
    except Exception as exc:
        _update_job(job_id, status="failed", finished_at=_utc_now(), summary={"date_results": date_results}, error_message=str(exc))
    return get_market_context_repair_job(job_id)


def rerun_market_context_repair_job(job_id: str) -> dict[str, Any] | None:
    job = get_market_context_repair_job(job_id)
    if job is None:
        raise ValueError("Market context repair job not found")
    if job.get("status") not in TERMINAL_STATUSES:
        raise ValueError("Only completed, partial, or failed repair jobs can be rerun")
    _update_job(
        job_id,
        status="queued",
        started_at=None,
        finished_at=None,
        processed_date_count=0,
        breadth_written_count=0,
        snapshot_written_count=0,
        passed_date_count=0,
        partial_date_count=0,
        failed_date_count=0,
        error_message=None,
    )
    return get_market_context_repair_job(job_id)
