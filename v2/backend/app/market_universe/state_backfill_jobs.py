"""Auditable orchestration for point-in-time stock-state materialization.

The materializer deliberately writes rows as ``partial`` first. This module
then verifies those rows and rebuilds only the requested universe snapshots.
It never promotes a snapshot by changing a quality flag without source
evidence, and it can resume a multi-date job from the last completed date.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db

from .service import (
    build_universe_snapshot,
    list_stock_master_records,
    list_universe_rules,
)
from .state import verify_stock_master_history_records
from .state_backfill import SOURCE_ID, SourceCache, materialize_history_state


JOB_STATUSES = {"queued", "running", "partial", "succeeded", "failed"}
DEFAULT_BACKFILL_BATCH_SIZE = 10


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_date(value: Any, field_name: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD") from exc


def _json_load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _bounded_int(value: Any, minimum: int, maximum: int, default: int) -> int:
    try:
        return max(minimum, min(int(value), maximum))
    except (TypeError, ValueError):
        return default


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    payload["as_of_dates"] = _json_load(payload.pop("as_of_dates_json", "[]"), [])
    payload["rule_ids"] = _json_load(payload.pop("rule_ids_json", "[]"), [])
    payload["summary"] = _json_load(payload.pop("summary_json", "{}"), {})
    payload["dry_run"] = bool(payload.get("dry_run"))
    payload["rebuild_snapshots"] = bool(payload.get("rebuild_snapshots"))
    return payload


def _normalize_dates(as_of_dates: list[str] | None, *, market: str) -> list[str]:
    values = sorted({_parse_date(value, "as_of_date") for value in (as_of_dates or [])})
    if not values:
        raise ValueError("as_of_dates must contain at least one date")
    normalized: list[str] = []
    for value in values:
        iso = value.isoformat()
        if not get_open_trade_dates(iso, iso, market="CN_A_SHARE"):
            raise ValueError(f"as_of_date is not an open trade date: {iso}")
        normalized.append(iso)
    return normalized


def _normalize_rules(rule_ids: list[str] | None, rule_version: str | None, market: str) -> list[str]:
    rules = list_universe_rules()
    requested = list(dict.fromkeys(
        str(rule_id).strip() for rule_id in (rule_ids or ["BACKTEST_A"])
        if str(rule_id).strip()
    ))
    if not requested:
        raise ValueError("rule_ids must contain at least one active rule")
    normalized: list[str] = []
    for rule_id in requested:
        matches = [
            rule for rule in rules
            if rule["rule_id"] == rule_id
            and (rule_version is None or rule["rule_version"] == rule_version)
            and rule["market"] == market
        ]
        if not matches:
            raise ValueError(f"Unknown active universe rule: {rule_id}/{rule_version or 'latest'}")
        normalized.append(rule_id)
    return normalized


def create_state_backfill_job(
    *,
    as_of_dates: list[str],
    rule_ids: list[str] | None = None,
    rule_version: str | None = None,
    market: str = "A_SHARE",
    max_dates: int = DEFAULT_BACKFILL_BATCH_SIZE,
    dry_run: bool = True,
    rebuild_snapshots: bool = True,
    history_window_start: str | None = None,
    history_window_end: str | None = None,
    source_run_id: str | None = None,
) -> dict[str, Any]:
    effective_market = str(market or "A_SHARE").strip() or "A_SHARE"
    dates = _normalize_dates(as_of_dates, market=effective_market)
    normalized_rules = _normalize_rules(rule_ids, rule_version, effective_market)
    safe_max_dates = _bounded_int(
        max_dates,
        1,
        20,
        DEFAULT_BACKFILL_BATCH_SIZE,
    )
    job_id = str(uuid.uuid4())
    source_id = str(source_run_id or f"history-state-backfill:{job_id}")
    summary = {
        "planned_date_count": len(dates),
        "remaining_date_count": len(dates),
        "rule_ids": normalized_rules,
        "strict_date_count": 0,
        "partial_date_count": 0,
        "failed_dates": [],
        "date_results": [],
    }

    init_db()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            """
            SELECT job_id FROM market_universe_state_backfill_job_v2
            WHERE status IN ('queued', 'running')
            LIMIT 1
            """
        ).fetchone()
        if active is not None:
            raise ValueError(f"Another history state backfill job is active: {active[0]}")
        conn.execute(
            """
            INSERT INTO market_universe_state_backfill_job_v2
            (job_id, status, requested_at, market, as_of_dates_json, rule_ids_json,
             rule_version, max_dates, dry_run, rebuild_snapshots,
             history_window_start, history_window_end, source_run_id, summary_json)
            VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                _utc_now(),
                effective_market,
                json.dumps(dates, ensure_ascii=False),
                json.dumps(normalized_rules, ensure_ascii=False),
                rule_version,
                safe_max_dates,
                int(bool(dry_run)),
                int(bool(rebuild_snapshots)),
                history_window_start,
                history_window_end,
                source_id,
                json.dumps(summary, ensure_ascii=False),
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    job = get_state_backfill_job(job_id)
    if job is None:
        raise RuntimeError("Created history state backfill job cannot be loaded")
    return job


def get_state_backfill_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM market_universe_state_backfill_job_v2 WHERE job_id=?",
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def list_state_backfill_jobs(limit: int = 20) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM market_universe_state_backfill_job_v2
            ORDER BY requested_at DESC LIMIT ?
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
        if key == "summary_json" and not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False)
        assignments.append(f"{key}=?")
        values.append(value)
    values.append(job_id)
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE market_universe_state_backfill_job_v2 SET {', '.join(assignments)} WHERE job_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()


def execute_state_backfill_job(job_id: str, *, reader=None) -> dict[str, Any]:
    init_db()
    job = get_state_backfill_job(job_id)
    if job is None:
        raise ValueError(f"Unknown history state backfill job: {job_id}")
    if job["status"] == "running":
        raise ValueError(f"History state backfill job is already running: {job_id}")
    if job["status"] == "succeeded":
        return job

    dates = list(job.get("as_of_dates") or [])
    processed = int(job.get("processed_date_count") or 0)
    if processed >= len(dates):
        summary = dict(job.get("summary") or {})
        failed_dates = list(summary.get("failed_dates") or [])
        if failed_dates:
            summary.setdefault("retry_failures", []).extend(
                item for item in failed_dates
                if item not in summary["retry_failures"]
            )
            summary.setdefault("recovered_dates", []).extend(
                {
                    "as_of_date": item.get("as_of_date"),
                    "recovered_at": _utc_now(),
                    "previous_failures": [item],
                }
                for item in failed_dates
            )
            summary["failed_dates"] = []
            summary["overall_quality_status"] = (
                "verified"
                if int(job.get("strict_date_count") or 0) == int(job.get("success_date_count") or 0)
                else "partial"
            )
            _update_job(
                job_id,
                status="succeeded",
                failed_date_count=0,
                finished_at=_utc_now(),
                summary_json=summary,
            )
        else:
            _update_job(job_id, status="succeeded", finished_at=_utc_now())
        return get_state_backfill_job(job_id) or {}

    max_dates = _bounded_int(
        job.get("max_dates"),
        1,
        20,
        DEFAULT_BACKFILL_BATCH_SIZE,
    )
    selected_dates = dates[processed:processed + max_dates]
    summary = dict(job.get("summary") or {})
    summary.setdefault("date_results", [])
    summary.setdefault("failed_dates", [])
    summary.setdefault("retry_failures", [])
    source_run_id = str(job.get("source_run_id") or f"history-state-backfill:{job_id}")
    rule_ids = list(job.get("rule_ids") or ["BACKTEST_A"])

    _update_job(
        job_id,
        status="running",
        started_at=job.get("started_at") or _utc_now(),
        finished_at=None,
        error_message=None,
    )

    master_rows = list_stock_master_records(
        market=str(job.get("market") or "A_SHARE"),
        limit=10000,
    )
    if not master_rows:
        _update_job(
            job_id,
            status="failed",
            finished_at=_utc_now(),
            error_message="stock master is empty; refresh stock_master_v2 first",
        )
        return get_state_backfill_job(job_id) or {}

    counters = {
        "success_date_count": int(job.get("success_date_count") or 0),
        "strict_date_count": int(job.get("strict_date_count") or 0),
        "partial_date_count": int(job.get("partial_date_count") or 0),
        "failed_date_count": int(job.get("failed_date_count") or 0),
        "history_rows_written": int(job.get("history_rows_written") or 0),
        "verified_rows": int(job.get("verified_rows") or 0),
        "snapshot_count": int(job.get("snapshot_count") or 0),
    }
    source_cache: SourceCache = {}
    source_cache_totals = {"hits": 0, "misses": 0}

    for as_of_date in selected_dates:
        date_run_id = f"{source_run_id}:{as_of_date}"
        try:
            materialized = materialize_history_state(
                as_of_date=as_of_date,
                master_rows=master_rows,
                write=not bool(job.get("dry_run")),
                source_run_id=date_run_id,
                history_window_start=job.get("history_window_start"),
                history_window_end=job.get("history_window_end"),
                source_cache=source_cache,
                reader=reader,
            )
            cache_stats = materialized.get("source_cache") or {}
            source_cache_totals["hits"] += int(cache_stats.get("hits") or 0)
            source_cache_totals["misses"] += int(cache_stats.get("misses") or 0)
            summary["source_cache"] = {
                **source_cache_totals,
                "entry_count": len(source_cache),
            }
            verification: dict[str, Any] | None = None
            snapshot_results: list[dict[str, Any]] = []
            strict = False
            if not bool(job.get("dry_run")):
                verification = verify_stock_master_history_records(
                    source_id=SOURCE_ID,
                    source_run_id=date_run_id,
                    as_of_dates=[as_of_date],
                    write=True,
                )
                date_summary = (verification.get("by_date") or {}).get(as_of_date, {})
                strict = (
                    int(date_summary.get("total") or 0) > 0
                    and int(date_summary.get("verified") or 0) == int(date_summary.get("total") or 0)
                )
                if bool(job.get("rebuild_snapshots")):
                    for rule_id in rule_ids:
                        snapshot_results.append(
                            build_universe_snapshot(
                                rule_id=rule_id,
                                rule_version=job.get("rule_version"),
                                market=str(job.get("market") or "A_SHARE"),
                                as_of_date=as_of_date,
                                source_run_id=date_run_id,
                            )
                        )
            else:
                strict = False

            recovered_failures = [
                item for item in summary["failed_dates"]
                if item.get("as_of_date") == as_of_date
            ]
            if recovered_failures:
                summary["failed_dates"] = [
                    item for item in summary["failed_dates"]
                    if item.get("as_of_date") != as_of_date
                ]
                counters["failed_date_count"] = max(
                    0,
                    counters["failed_date_count"] - len(recovered_failures),
                )
                summary.setdefault("recovered_dates", []).append({
                    "as_of_date": as_of_date,
                    "recovered_at": _utc_now(),
                    "previous_failures": recovered_failures,
                })

            counters["success_date_count"] += 1
            counters["strict_date_count"] += int(strict)
            counters["partial_date_count"] += int(not strict)
            counters["history_rows_written"] += int(
                (materialized.get("write") or {}).get("written_count") or 0
            )
            counters["verified_rows"] += int(
                (verification or {}).get("verified_count") or 0
            )
            counters["snapshot_count"] += len(snapshot_results)
            summary["date_results"].append(
                {
                    "as_of_date": as_of_date,
                    "status": "strict" if strict else "partial",
                    "materialization": {
                        "source_errors": materialized.get("source_errors") or [],
                        "source_row_counts": materialized.get("source_row_counts") or {},
                        "counts": materialized.get("counts") or {},
                        "record_count": materialized.get("record_count") or 0,
                        "write": materialized.get("write"),
                        "source_cache": materialized.get("source_cache") or {},
                    },
                    "verification": verification,
                    "snapshots": snapshot_results,
                }
            )
            processed += 1
            summary["remaining_date_count"] = len(dates) - processed
            _update_job(
                job_id,
                status="running",
                processed_date_count=processed,
                last_completed_date=as_of_date,
                **counters,
                summary_json=summary,
                error_message=None,
            )
        except Exception as exc:
            failure = {
                "as_of_date": as_of_date,
                "error": f"{exc.__class__.__name__}: {exc}",
            }
            existing_failure = next(
                (
                    item for item in summary["failed_dates"]
                    if item.get("as_of_date") == as_of_date
                ),
                None,
            )
            if existing_failure is None:
                summary["failed_dates"].append(failure)
                counters["failed_date_count"] += 1
            else:
                summary["failed_dates"] = [
                    failure if item.get("as_of_date") == as_of_date else item
                    for item in summary["failed_dates"]
                ]
            summary["retry_failures"].append({
                **failure,
                "recorded_at": _utc_now(),
            })
            _update_job(
                job_id,
                status="partial" if counters["success_date_count"] else "failed",
                finished_at=_utc_now(),
                processed_date_count=processed,
                **counters,
                summary_json=summary,
                error_message=failure["error"],
            )
            return get_state_backfill_job(job_id) or {}

    summary["remaining_date_count"] = len(dates) - processed
    summary["overall_quality_status"] = (
        "verified" if counters["strict_date_count"] == counters["success_date_count"]
        and counters["failed_date_count"] == 0
        else "partial"
    )
    final_status = "succeeded" if processed >= len(dates) and not counters["failed_date_count"] else "partial"
    _update_job(
        job_id,
        status=final_status,
        finished_at=_utc_now(),
        processed_date_count=processed,
        last_completed_date=selected_dates[-1] if selected_dates else job.get("last_completed_date"),
        **counters,
        summary_json=summary,
        error_message=None,
    )
    return get_state_backfill_job(job_id) or {}


def resume_state_backfill_job(job_id: str) -> dict[str, Any]:
    return execute_state_backfill_job(job_id)
