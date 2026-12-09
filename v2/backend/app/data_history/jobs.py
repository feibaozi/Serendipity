from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.data_history.stock_basic import upsert_stock_basic_records
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.source_governance import require_approved_baseline
from app.data_sources.router import get_stock_basic, get_stock_daily
from app.data_sources import published_daily
from app.db.connection import get_conn, init_db
from app.market_universe.scope import resolve_universe_scope


JOB_TYPE = "stock_daily_update"
TERMINAL_STATUSES = {"succeeded", "partial", "failed"}
STALE_JOB_HEARTBEAT = timedelta(minutes=15)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _bounded_int(value: Any, minimum: int, maximum: int, default: int) -> int:
    try:
        return max(minimum, min(int(value), maximum))
    except (TypeError, ValueError):
        return default


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    for field, default in (("symbols_json", []), ("summary_json", {}), ("job_context_json", {})):
        raw = payload.pop(field, None)
        try:
            decoded = json.loads(raw or ("{}" if field == "summary_json" else "[]"))
            payload[field.removesuffix("_json")] = decoded
        except json.JSONDecodeError:
            payload[field.removesuffix("_json")] = default
    return payload


def _parse_utc(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def recover_stale_stock_daily_jobs(*, now: datetime | None = None) -> int:
    """Close orphaned stock-daily jobs without touching their written facts."""
    init_db()
    current = now.astimezone(timezone.utc) if now is not None else datetime.now(timezone.utc)
    recovered = 0
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT job_id, status, requested_at, started_at, summary_json
            FROM historical_data_job_v2
            WHERE job_type=? AND status IN ('queued', 'running')
            """,
            (JOB_TYPE,),
        ).fetchall()
        for row in rows:
            try:
                summary = json.loads(row["summary_json"] or "{}")
            except json.JSONDecodeError:
                summary = {}
            heartbeat = _parse_utc(summary.get("progress_updated_at"))
            heartbeat = heartbeat or _parse_utc(row["started_at"]) or _parse_utc(row["requested_at"])
            if heartbeat is None or current - heartbeat <= STALE_JOB_HEARTBEAT:
                continue
            recovered_at = current.isoformat()
            summary["stale_recovery"] = {
                "reason": "no_progress_heartbeat",
                "last_heartbeat_at": heartbeat.isoformat(),
                "recovered_at": recovered_at,
            }
            conn.execute(
                """
                UPDATE historical_data_job_v2
                SET status='failed', finished_at=?, summary_json=?,
                    error_message=?
                WHERE job_id=? AND status IN ('queued', 'running')
                """,
                (
                    recovered_at,
                    json.dumps(summary, ensure_ascii=False),
                    "stale_job_recovered: no progress heartbeat for more than 15 minutes",
                    row["job_id"],
                ),
            )
            recovered += 1
        if recovered:
            conn.commit()
    finally:
        conn.close()
    return recovered


def create_stock_daily_job(
    *,
    symbols: list[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    per_stock_limit: int = 500,
    batch_size: int = 20,
    max_retries: int = 1,
    universe_snapshot_id: str | None = None,
    job_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    init_db()
    recover_stale_stock_daily_jobs()
    job_id = str(uuid.uuid4())
    requested_symbols = list(dict.fromkeys(str(symbol).strip() for symbol in (symbols or []) if str(symbol).strip()))
    safe_batch_size = _bounded_int(batch_size, 1, 500, 20)
    safe_retries = _bounded_int(max_retries, 0, 3, 1)
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO historical_data_job_v2
            (job_id, job_type, status, requested_at, symbols_json, start_date, end_date,
             per_stock_limit, batch_size, max_retries, total_count, universe_snapshot_id,
             job_context_json)
            VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                JOB_TYPE,
                _utc_now(),
                json.dumps(requested_symbols, ensure_ascii=False),
                start_date,
                end_date,
                _bounded_int(per_stock_limit, 1, 5000, 500),
                safe_batch_size,
                safe_retries,
                len(requested_symbols),
                str(universe_snapshot_id).strip() if universe_snapshot_id else None,
                json.dumps(job_context or {}, ensure_ascii=False, sort_keys=True),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    job = get_stock_daily_job(job_id)
    if job is None:
        raise RuntimeError("Created historical data job cannot be loaded")
    return job


def get_stock_daily_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    recover_stale_stock_daily_jobs()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT job_id, job_type, status, requested_at, started_at, finished_at,
                   symbols_json, start_date, end_date, per_stock_limit, batch_size,
                   max_retries, total_count, processed_count, success_count,
                   failed_count, rows_written, summary_json, universe_snapshot_id,
                   job_context_json, error_message
            FROM historical_data_job_v2 WHERE job_id=?
            """,
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def _update_job(
    job_id: str,
    *,
    status: str,
    started_at: str | None = None,
    finished_at: str | None = None,
    summary: dict[str, Any] | None = None,
    error_message: str | None = None,
    total_count: int | None = None,
    processed_count: int | None = None,
    success_count: int | None = None,
    failed_count: int | None = None,
    rows_written: int | None = None,
) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE historical_data_job_v2
            SET status=?, started_at=COALESCE(?, started_at), finished_at=COALESCE(?, finished_at),
                total_count=COALESCE(?, total_count), processed_count=COALESCE(?, processed_count),
                success_count=COALESCE(?, success_count), failed_count=COALESCE(?, failed_count),
                rows_written=COALESCE(?, rows_written), summary_json=COALESCE(?, summary_json),
                error_message=?
            WHERE job_id=?
            """,
            (
                status,
                started_at,
                finished_at,
                total_count,
                processed_count,
                success_count,
                failed_count,
                rows_written,
                json.dumps(summary, ensure_ascii=False) if summary is not None else None,
                error_message[:2000] if error_message else None,
                job_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _extract_symbols_from_basic(basic: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    data = basic.get("data") or {}
    rows = (data.get("records") or []) if basic.get("ok") else []
    symbols = list(
        dict.fromkeys(
            str(row.get("stock_code") or row.get("ts_code") or row.get("symbol") or "").strip()
            for row in rows
            if str(row.get("stock_code") or row.get("ts_code") or row.get("symbol") or "").strip()
        )
    )
    return symbols, data


def _final_status(success_count: int, failed_count: int) -> str:
    if success_count and failed_count:
        return "partial"
    if success_count:
        return "succeeded"
    return "failed"


def execute_stock_daily_job(job_id: str) -> None:
    init_db()
    job = get_stock_daily_job(job_id)
    if job is None:
        raise ValueError(f"Unknown historical data job: {job_id}")
    _update_job(job_id, status="running", started_at=_utc_now(), error_message=None)
    try:
        symbols = list(job.get("symbols") or [])
        if not symbols:
            basic = get_stock_basic(limit=10000, prefer_history=True)
            symbols, basic_data = _extract_symbols_from_basic(basic)
            basic_source = (basic_data.get("source") or {}).get("source_id") or "unknown"
            basic_rows = basic_data.get("records") or []
            if basic_rows:
                upsert_stock_basic_records(
                    basic_rows,
                    source_id=str(basic_source),
                    quality_status="passed" if not basic_data.get("quality_flags") else "degraded",
                )
        symbols = list(dict.fromkeys(symbols))
        total_count = len(symbols)
        batch_size = _bounded_int(job.get("batch_size"), 1, 500, 20)
        max_retries = _bounded_int(job.get("max_retries"), 0, 3, 1)
        summary: dict[str, Any] = {
            "job_type": JOB_TYPE,
            "requested_count": total_count,
            "batch_size": batch_size,
            "batch_count": (total_count + batch_size - 1) // batch_size if total_count else 0,
            "max_retries": max_retries,
            "attempts_total": 0,
            "success_count": 0,
            "failed_count": 0,
            "rows_written": 0,
            "failed_symbols": [],
            "skipped_symbols": [],
            "skipped_count": 0,
            "source_counts": {},
            "max_trade_date": None,
            "progress_updated_at": _utc_now(),
        }
        _update_job(job_id, status="running", total_count=total_count, summary=summary)
        if not symbols:
            _update_job(
                job_id,
                status="failed",
                finished_at=_utc_now(),
                summary=summary,
                error_message="stock universe is empty",
                total_count=0,
                processed_count=0,
                success_count=0,
                failed_count=0,
                rows_written=0,
            )
            return

        processed_count = 0
        for batch_start in range(0, total_count, batch_size):
            batch = symbols[batch_start : batch_start + batch_size]
            for symbol in batch:
                result: dict[str, Any] | None = None
                attempt_errors: list[str] = []
                retired_scope = published_daily.shared_daily_scope(
                    symbol, job.get("start_date"), job.get("end_date"))
                for attempt in range(0 if retired_scope is not None else max_retries + 1):
                    summary["attempts_total"] += 1
                    try:
                        result = get_stock_daily(
                            symbol=symbol,
                            start_date=job.get("start_date"),
                            end_date=job.get("end_date"),
                            limit=int(job.get("per_stock_limit") or 500),
                            prefer_history=False,
                        )
                    except Exception as exc:
                        result = None
                        attempt_errors.append(f"{exc.__class__.__name__}: {exc}")
                    if result and result.get("ok"):
                        break
                    if result:
                        attempt_errors.append(str(result.get("error") or "read_failed"))
                try:
                    if retired_scope is not None:
                        summary["skipped_count"] += 1
                        summary["skipped_symbols"].append({
                            "symbol": symbol,
                            "reason": retired_scope.get("reason") or "old_daily_scope_requires_split",
                            "route": retired_scope,
                            "requires_split": True,
                        })
                    elif not result or not result.get("ok"):
                        summary["failed_count"] += 1
                        summary["failed_symbols"].append(
                            {"symbol": symbol, "attempts": len(attempt_errors), "errors": attempt_errors[-3:]}
                        )
                    else:
                        data = result.get("data") or {}
                        records = data.get("records") or []
                        if not records:
                            raise ValueError("empty_records")
                        source = data.get("source") or {}
                        source_id = str(source.get("source_id") or "unknown")
                        governance = None
                        if bool((job.get("job_context") or {}).get("enforce_source_baseline", False)):
                            governance = require_approved_baseline("watch_quotes", source_id)
                        write_result = upsert_stock_daily_records(
                            records,
                            source_id=source_id,
                            quality_status="passed" if not data.get("quality_flags") else "degraded",
                            baseline_id=governance.get("baseline_id") if governance else None,
                            source_probe_job_id=governance.get("source_probe_job_id") if governance else None,
                        )
                        summary["success_count"] += 1
                        summary["rows_written"] += int(write_result.get("written_count") or 0)
                        summary["source_counts"][source_id] = summary["source_counts"].get(source_id, 0) + 1
                        latest = write_result.get("max_trade_date")
                        if latest and (summary["max_trade_date"] is None or latest > summary["max_trade_date"]):
                            summary["max_trade_date"] = latest
                except Exception as exc:
                    summary["failed_count"] += 1
                    summary["failed_symbols"].append(
                        {"symbol": symbol, "attempts": len(attempt_errors) or 1, "errors": attempt_errors[-2:] + [f"{exc.__class__.__name__}: {exc}"]}
                    )
                processed_count += 1
                summary["progress_updated_at"] = _utc_now()
                _update_job(
                    job_id,
                    status="running",
                    summary=summary,
                    total_count=total_count,
                    processed_count=processed_count,
                    success_count=summary["success_count"],
                    failed_count=summary["failed_count"],
                    rows_written=summary["rows_written"],
                )
        _update_job(
            job_id,
            status="partial" if summary["skipped_count"] else _final_status(summary["success_count"], summary["failed_count"]),
            finished_at=_utc_now(),
            summary=summary,
            total_count=total_count,
            processed_count=processed_count,
            success_count=summary["success_count"],
            failed_count=summary["failed_count"],
            rows_written=summary["rows_written"],
        )
    except Exception as exc:
        _update_job(job_id, status="failed", finished_at=_utc_now(), error_message=f"{exc.__class__.__name__}: {exc}")
        raise


def create_backtest_daily_backfill_job(
    *,
    universe_snapshot_id: str | None,
    start_date: str | None = None,
    end_date: str | None = None,
    member_limit: int = 50,
    member_offset: int = 0,
    per_stock_limit: int = 500,
    batch_size: int = 20,
    max_retries: int = 1,
) -> dict[str, Any]:
    """Create one bounded V2 price-backfill job for explicit BACKTEST_A members.

    This prepares facts for a later strict gate. It is intentionally allowed for
    a non-strict snapshot because collecting missing prices must happen before
    the gate can become green; it never creates a backtest result.
    """
    scope = resolve_universe_scope(universe_snapshot_id)
    if scope.get("status") != "resolved":
        raise ValueError(f"Universe scope is {scope.get('status')}")
    snapshot = scope.get("snapshot") or {}
    if str(snapshot.get("rule_id") or "") != "BACKTEST_A":
        raise ValueError("Daily backfill preparation requires a BACKTEST_A snapshot")

    safe_limit = _bounded_int(member_limit, 1, 500, 50)
    safe_offset = max(0, int(member_offset or 0))
    effective_start = start_date or str(snapshot.get("as_of_date") or "")
    effective_end = end_date or effective_start
    if not effective_start or not effective_end:
        raise ValueError("Universe snapshot must provide an as_of_date or explicit dates")

    init_db()
    conn = get_conn()
    try:
        total_row = conn.execute(
            "SELECT COUNT(*) AS count FROM market_universe_member_v2 "
            "WHERE snapshot_id=? AND is_included=1 AND is_tradable=1",
            (scope["universe_snapshot_id"],),
        ).fetchone()
        rows = conn.execute(
            """
            SELECT stock_code
            FROM market_universe_member_v2
            WHERE snapshot_id=? AND is_included=1
              AND is_tradable=1
            ORDER BY stock_code
            LIMIT ? OFFSET ?
            """,
            (scope["universe_snapshot_id"], safe_limit, safe_offset),
        ).fetchall()
    finally:
        conn.close()

    symbols = [str(row["stock_code"]) for row in rows]
    total_count = int(total_row["count"] or 0) if total_row else 0
    if not symbols:
        raise ValueError("No executable members found at the requested page")
    context = {
        "purpose": "backtest_precondition_price_backfill",
        "rule_id": snapshot.get("rule_id"),
        "rule_version": snapshot.get("rule_version"),
        "universe_as_of_date": snapshot.get("as_of_date"),
        "member_offset": safe_offset,
        "member_limit": safe_limit,
        "member_total_count": total_count,
        "member_selection": "is_included=1 AND is_tradable=1",
        "strict_scope_at_request": bool(scope.get("is_strict")),
    }
    job = create_stock_daily_job(
        symbols=symbols,
        start_date=effective_start,
        end_date=effective_end,
        per_stock_limit=per_stock_limit,
        batch_size=batch_size,
        max_retries=max_retries,
        universe_snapshot_id=str(scope["universe_snapshot_id"]),
        job_context=context,
    )
    return {
        "job": job,
        "selection": {
            "universe_snapshot_id": scope["universe_snapshot_id"],
            "total_member_count": total_count,
            "member_offset": safe_offset,
            "selected_count": len(symbols),
            "next_member_offset": safe_offset + len(symbols) if safe_offset + len(symbols) < total_count else None,
            "start_date": effective_start,
            "end_date": effective_end,
        },
        "universe_scope": scope,
    }


def retry_failed_stock_daily_job(job_id: str, *, max_retries: int | None = None) -> dict[str, Any]:
    job = get_stock_daily_job(job_id)
    if job is None:
        raise ValueError(f"Unknown historical data job: {job_id}")
    failed_symbols = [str(item.get("symbol") or "") for item in (job.get("summary") or {}).get("failed_symbols", []) if item.get("symbol")]
    if not failed_symbols:
        raise ValueError("Job has no failed symbols to retry")
    return create_stock_daily_job(
        symbols=failed_symbols,
        start_date=job.get("start_date"),
        end_date=job.get("end_date"),
        per_stock_limit=int(job.get("per_stock_limit") or 500),
        batch_size=int(job.get("batch_size") or 20),
        max_retries=int(job.get("max_retries") if max_retries is None else max_retries),
        universe_snapshot_id=job.get("universe_snapshot_id"),
        job_context=job.get("job_context") or {},
    )



def list_stock_daily_jobs(limit: int = 20) -> list[dict[str, Any]]:
    init_db()
    recover_stale_stock_daily_jobs()
    safe_limit = _bounded_int(limit, 1, 100, 20)
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT job_id, job_type, status, requested_at, started_at, finished_at,
                   symbols_json, start_date, end_date, per_stock_limit, batch_size,
                   max_retries, total_count, processed_count, success_count,
                   failed_count, rows_written, summary_json, universe_snapshot_id,
                   job_context_json, error_message
            FROM historical_data_job_v2
            ORDER BY requested_at DESC LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    finally:
        conn.close()
    return [item for row in rows if (item := _row_to_job(row)) is not None]
