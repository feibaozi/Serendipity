"""Trading-date batch materialization for the complete historical analysis stack."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any, Callable

from app.data_history.financial_coverage import get_financial_coverage
from app.data_history.gap_jobs import (
    create_financial_coverage_gap_job,
    execute_coverage_gap_job,
    get_coverage_gap_job,
    list_coverage_gap_jobs,
)
from app.data_history.jobs import (
    create_stock_daily_job,
    execute_stock_daily_job,
    get_stock_daily_job,
    list_stock_daily_jobs,
)
from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, load_domain_chain
from app.market_universe.scope import resolve_universe_scope_for_trade_date
from app.signals.historical_analysis_materialization import (
    HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION,
    materialize_historical_analysis_day,
)
from app.themes.historical_stock_alpha import run_historical_stock_alpha_backfill


HISTORICAL_ANALYSIS_BATCH_VERSION = "historical_analysis_materialization_batch_v1"
ProgressCallback = Callable[[dict[str, Any]], None]


def _parse_date(value: str, field_name: str) -> str:
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _theme_ids(domain_id: str) -> list[str]:
    nodes = flatten_chain_nodes(load_domain_chain(domain_id))
    return sorted(
        {
            str(node.get("node_id") or "").strip()
            for node in nodes
            if int(node.get("layer") or 0) >= 2
            and node.get("a_share_tickers")
            and str(node.get("node_id") or "").strip()
        }
    )


def _domain_stock_codes(domain_id: str) -> list[str]:
    nodes = flatten_chain_nodes(load_domain_chain(domain_id))
    return sorted(
        {
            str(code).strip()
            for node in nodes
            if int(node.get("layer") or 0) >= 2
            for code in (node.get("a_share_tickers") or [])
            if str(code).strip()
        }
    )


def _job_context_idempotency_key(
    *,
    job_type: str,
    domain_id: str,
    start_date: str,
    end_date: str,
    stock_codes: list[str],
) -> str:
    payload = {
        "job_type": job_type,
        "domain_id": domain_id,
        "start_date": start_date,
        "end_date": end_date,
        "stock_codes": sorted(set(stock_codes)),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _existing_job_by_idempotency(
    jobs: list[dict[str, Any]],
    idempotency_key: str,
) -> dict[str, Any] | None:
    for job in jobs:
        context = job.get("job_context") or {}
        summary = job.get("summary") or {}
        if context.get("idempotency_key") == idempotency_key or summary.get("idempotency_key") == idempotency_key:
            return job
    return None


def _historical_source_refill(
    *,
    start_date: str,
    end_date: str,
    domain_id: str,
    lookback_sessions: int,
) -> dict[str, Any]:
    """Refill the source facts needed by the following historical materialization.

    This deliberately reuses the existing source jobs. It only requests the
    domain's mapped A-share codes and never creates rows from a neighboring or
    current date.
    """
    stock_codes = sorted({str(code).strip() for code in _domain_stock_codes(domain_id) if str(code).strip()})
    if not stock_codes:
        return {
            "status": "blocked",
            "blocking_reasons": ["domain_stock_mapping_empty"],
            "stock_daily": {"status": "skipped", "rows_written": 0},
            "financial": {"status": "skipped", "rows_written": 0},
            "stock_code_count": 0,
            "rows_written": 0,
        }

    history_start = date.fromisoformat(start_date) - timedelta(
        days=max(90, int(lookback_sessions) * 4)
    )
    history_dates = [
        str(value)[:10]
        for value in get_open_trade_dates(
            history_start.isoformat(), start_date, market="CN_A_SHARE"
        )
    ]
    source_start = history_dates[-min(lookback_sessions, len(history_dates))] if history_dates else start_date
    daily_key = _job_context_idempotency_key(
        job_type="historical_analysis_stock_daily_refill",
        domain_id=domain_id,
        start_date=source_start,
        end_date=end_date,
        stock_codes=stock_codes,
    )
    daily_job = _existing_job_by_idempotency(list_stock_daily_jobs(limit=100), daily_key)
    daily_created = False
    if daily_job is None:
        daily_job = create_stock_daily_job(
            symbols=stock_codes,
            start_date=source_start,
            end_date=end_date,
            per_stock_limit=500,
            batch_size=20,
            max_retries=2,
            job_context={
                "purpose": "historical_analysis_stock_daily_refill",
                "idempotency_key": daily_key,
                "domain_id": domain_id,
                "start_date": source_start,
                "end_date": end_date,
            },
        )
        daily_created = True
    if daily_job.get("status") in {"queued", "failed", "partial"}:
        execute_stock_daily_job(str(daily_job["job_id"]))
    daily_job = get_stock_daily_job(str(daily_job["job_id"])) or daily_job
    daily_summary = daily_job.get("summary") or {}

    coverage = get_financial_coverage(as_of=end_date, detail_limit=0)
    overdue_codes = {
        str(code).strip()
        for code in (coverage.get("missing_overdue_stock_codes") or [])
        if str(code).strip()
    }
    financial_codes = sorted(set(stock_codes) & overdue_codes)
    financial_job = None
    financial_created = False
    financial_summary: dict[str, Any] = {}
    if financial_codes:
        financial_key = _job_context_idempotency_key(
            job_type="historical_analysis_financial_refill",
            domain_id=domain_id,
            start_date=str(coverage.get("start_date") or ""),
            end_date=str(coverage.get("end_date") or end_date),
            stock_codes=financial_codes,
        )
        financial_job = _existing_job_by_idempotency(
            list_coverage_gap_jobs(limit=100), financial_key
        )
        if financial_job is None:
            financial_job = create_financial_coverage_gap_job(
                as_of=end_date,
                stock_codes=financial_codes,
                max_symbols=len(financial_codes),
                max_retries=2,
                job_context={
                    "purpose": "historical_analysis_financial_refill",
                    "idempotency_key": financial_key,
                    "domain_id": domain_id,
                    "target_end_date": end_date,
                },
            )
            financial_created = True
        if financial_job.get("status") in {"queued", "failed", "partial"}:
            execute_coverage_gap_job(str(financial_job["job_id"]))
        financial_job = get_coverage_gap_job(str(financial_job["job_id"])) or financial_job
        financial_summary = financial_job.get("summary") or {}

    daily_status = str(daily_job.get("status") or "failed")
    financial_status = str(financial_job.get("status") or "skipped") if financial_job else "skipped"
    statuses = {daily_status, financial_status}
    status = "failed" if statuses == {"failed"} else "partial" if statuses & {"failed", "partial", "needs_review"} else "succeeded"
    return {
        "status": status,
        "domain_id": domain_id,
        "source_start_date": source_start,
        "source_end_date": end_date,
        "stock_code_count": len(stock_codes),
        "financial_target_code_count": len(financial_codes),
        "rows_written": (
            int(daily_job.get("rows_written") or 0)
            + (int(financial_job.get("rows_written") or 0) if financial_job else 0)
        ),
        "stock_daily": {
            "job_id": daily_job.get("job_id"),
            "status": daily_status,
            "created": daily_created,
            "rows_written": int(daily_job.get("rows_written") or 0),
            "processed_count": int(daily_job.get("processed_count") or 0),
            "failed_count": int(daily_job.get("failed_count") or daily_summary.get("failed_count") or 0),
        },
        "financial": {
            "job_id": financial_job.get("job_id") if financial_job else None,
            "status": financial_status,
            "created": financial_created,
            "rows_written": int(financial_job.get("rows_written") or 0) if financial_job else 0,
            "processed_count": int(financial_job.get("processed_count") or 0) if financial_job else 0,
            "failed_count": int(financial_job.get("failed_count") or financial_summary.get("failed_count") or 0) if financial_job else 0,
            "remaining_missing_overdue_count": int((financial_summary.get("coverage_after") or {}).get("missing_overdue_count") or 0) if financial_job else int(coverage.get("missing_overdue_count") or 0),
        },
    }


def _historical_stock_score_refill(
    *,
    trade_dates: list[str],
    domain_id: str,
    lookback_sessions: int,
) -> dict[str, Any]:
    """Materialize the target-date stock Alpha input used by linkage recompute."""
    results: list[dict[str, Any]] = []
    for trade_date in trade_dates:
        resolved_scope = resolve_universe_scope_for_trade_date(trade_date)
        scope_id = str(resolved_scope.get("universe_snapshot_id") or "").strip()
        if not scope_id:
            results.append({
                "trade_date": trade_date,
                "status": "blocked",
                "blocking_reasons": ["universe_snapshot_missing_for_trade_date"],
                "written_count": 0,
            })
            continue
        try:
            materialization = run_historical_stock_alpha_backfill(
                trade_date=trade_date,
                domain_id=domain_id,
                universe_snapshot_id=scope_id,
                lookback_sessions=lookback_sessions,
                persist=True,
            )
            results.append({
                "trade_date": trade_date,
                "universe_snapshot_id": scope_id,
                "status": "succeeded" if str(materialization.get("status") or "") in {"strict_ready", "succeeded"} else str(materialization.get("status") or "partial"),
                "written_count": int(materialization.get("written_count") or 0),
                "stock_count": int(materialization.get("stock_count") or 0),
                "blocking_reasons": list(materialization.get("blocking_reasons") or []),
            })
        except Exception as exc:
            results.append({
                "trade_date": trade_date,
                "universe_snapshot_id": scope_id,
                "status": "failed",
                "blocking_reasons": [f"{exc.__class__.__name__}: {exc}"[:300]],
                "written_count": 0,
            })
    statuses = {str(item.get("status") or "failed") for item in results}
    status = "failed" if results and statuses == {"failed"} else "partial" if statuses & {"failed", "partial", "blocked"} else "succeeded"
    return {
        "status": status,
        "domain_id": domain_id,
        "trade_date_count": len(trade_dates),
        "written_count": sum(int(item.get("written_count") or 0) for item in results),
        "partial_count": sum(item.get("status") == "partial" for item in results),
        "failed_count": sum(item.get("status") == "failed" for item in results),
        "blocked_count": sum(item.get("status") == "blocked" for item in results),
        "date_results": results,
    }


def _marked_count(
    *,
    table: str,
    domain_id: str,
    trade_date: str,
    universe_snapshot_id: str,
) -> int:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT source_quality_json
            FROM {table}
            WHERE domain_id=? AND snapshot_date=? AND universe_snapshot_id=?
            """,
            (domain_id, trade_date, universe_snapshot_id),
        ).fetchall()
    finally:
        conn.close()
    count = 0
    for row in rows:
        try:
            quality = json.loads(row["source_quality_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            quality = {}
        marker = quality.get("historical_materialization") if isinstance(quality, dict) else None
        if isinstance(marker, dict) and marker.get("version") == HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION:
            count += 1
    return count


def _existing_materialization_counts(
    *,
    domain_id: str,
    trade_date: str,
    universe_snapshot_id: str,
) -> dict[str, int]:
    return {
        "theme_score": _marked_count(
            table="theme_score_snapshot_v2",
            domain_id=domain_id,
            trade_date=trade_date,
            universe_snapshot_id=universe_snapshot_id,
        ),
        "theme_stage": _marked_count(
            table="theme_stage_snapshot_v2",
            domain_id=domain_id,
            trade_date=trade_date,
            universe_snapshot_id=universe_snapshot_id,
        ),
        "chain_opportunity": _marked_count(
            table="chain_opportunity_snapshot_v2",
            domain_id=domain_id,
            trade_date=trade_date,
            universe_snapshot_id=universe_snapshot_id,
        ),
        "trade_signal": _marked_count(
            table="trade_signal_snapshot_v2",
            domain_id=domain_id,
            trade_date=trade_date,
            universe_snapshot_id=universe_snapshot_id,
        ),
    }


def _is_complete(counts: dict[str, int], expected_theme_count: int) -> bool:
    if expected_theme_count <= 0:
        return False
    return all(
        int(counts.get(layer) or 0) >= expected_theme_count
        for layer in ("theme_score", "theme_stage", "chain_opportunity")
    ) and int(counts.get("trade_signal") or 0) > 0


def _date_result(
    *,
    trade_date: str,
    universe_snapshot_id: str | None,
    expected_theme_count: int,
    materialization: dict[str, Any] | None = None,
    existing_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    if materialization is None:
        counts = dict(existing_counts or {})
        rows = sum(int(value or 0) for value in counts.values())
        return {
            "trade_date": trade_date,
            "universe_snapshot_id": universe_snapshot_id,
            "status": "succeeded",
            "audit_status": "skipped_existing",
            "strict_ready": True,
            "blocking_reasons": [],
            "expected_theme_count": expected_theme_count,
            "layer_counts": counts,
            "snapshot_count": counts.get("theme_score", 0),
            "signal_count": counts.get("trade_signal", 0),
            "rows_written": 0,
            "written_count": 0,
            "partial_count": 0,
            "failed_count": 0,
            "writes_performed": False,
            "future_data_used": False,
            "complete": True,
        }
    gate = materialization.get("gate") or {}
    counts = {
        str(key): int(value or 0)
        for key, value in (materialization.get("layer_counts") or {}).items()
    }
    rows = sum(counts.values())
    complete = (
        materialization.get("status") == "succeeded"
        and _is_complete(counts, expected_theme_count)
    )
    return {
        "trade_date": trade_date,
        "universe_snapshot_id": universe_snapshot_id,
        "status": str(materialization.get("status") or "failed"),
        "audit_status": "passed" if gate.get("strict_ready") else "blocked",
        "strict_ready": bool(gate.get("strict_ready")),
        "blocking_reasons": list(materialization.get("blocking_reasons") or gate.get("blocking_reasons") or []),
        "expected_theme_count": expected_theme_count,
        "layer_counts": counts,
        "snapshot_count": counts.get("theme_score", 0),
        "signal_count": counts.get("trade_signal", 0),
        "rows_written": rows,
        "written_count": rows,
        "partial_count": len(materialization.get("skipped_signals") or []),
        "failed_count": len(materialization.get("errors") or []),
        "writes_performed": bool(materialization.get("writes_performed")),
        "future_data_used": bool(materialization.get("future_data_used")),
        "complete": complete,
    }


def run_historical_analysis_batch(
    *,
    start_date: str,
    end_date: str,
    domain_id: str,
    universe_snapshot_id: str | None = None,
    lookback_sessions: int = 20,
    resume: bool = True,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Materialize all four layers per open date using that date's snapshot.

    ``universe_snapshot_id`` is an optional trace field; the date-specific
    snapshot is authoritative.
    """
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be on or before end_date")
    domain = str(domain_id or "").strip()
    requested_scope = str(universe_snapshot_id or "").strip() or None
    if not domain:
        raise ValueError("domain_id is required")
    if lookback_sessions < 1 or lookback_sessions > 120:
        raise ValueError("lookback_sessions must be between 1 and 120")

    trade_dates = [str(item)[:10] for item in get_open_trade_dates(start, end, market="CN_A_SHARE")]
    if not trade_dates:
        raise ValueError("trade calendar has no open dates in the requested range")
    expected_theme_count = len(_theme_ids(domain))
    results: list[dict[str, Any]] = []
    source_refill: dict[str, Any] = {"status": "pending"}
    stock_score_refill: dict[str, Any] = {"status": "pending"}

    def emit(*, stage: str = "materialization") -> None:
        if progress_callback is None:
            return
        progress_callback({
            "batch_version": HISTORICAL_ANALYSIS_BATCH_VERSION,
            "materialization_version": HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION,
            "domain_id": domain,
            "universe_snapshot_id": requested_scope,
            "universe_snapshot_mode": "exact_trade_date",
            "start_date": start,
            "end_date": end,
            "lookback_sessions": lookback_sessions,
            "total_dates": len(trade_dates),
            "processed_dates": len(results),
            "current_trade_date": results[-1]["trade_date"] if results else None,
            "stage": stage,
            "source_refill": source_refill,
            "stock_score_refill": stock_score_refill,
            "coverage": _coverage(results, trade_dates, expected_theme_count),
            "date_results": results,
            "future_data_used": False,
        })

    source_refill = {"status": "running"}
    emit(stage="source_refill")
    try:
        source_refill = _historical_source_refill(
            start_date=start,
            end_date=end,
            domain_id=domain,
            lookback_sessions=lookback_sessions,
        )
    except Exception as exc:
        source_refill = {
            "status": "failed",
            "blocking_reasons": [f"{exc.__class__.__name__}: {exc}"[:300]],
            "rows_written": 0,
        }
    stock_score_refill = {"status": "running"}
    emit(stage="stock_score_refill")
    try:
        stock_score_refill = _historical_stock_score_refill(
            trade_dates=trade_dates,
            domain_id=domain,
            lookback_sessions=lookback_sessions,
        )
    except Exception as exc:
        stock_score_refill = {
            "status": "failed",
            "blocking_reasons": [f"{exc.__class__.__name__}: {exc}"[:300]],
            "written_count": 0,
        }
    emit(stage="materialization")

    for trade_date in trade_dates:
        resolved_scope = resolve_universe_scope_for_trade_date(trade_date)
        scope = str(resolved_scope.get("universe_snapshot_id") or "").strip() or None
        if not scope:
            result = {
                "trade_date": trade_date,
                "universe_snapshot_id": None,
                "status": "blocked",
                "audit_status": "blocked",
                "strict_ready": False,
                "blocking_reasons": ["universe_snapshot_missing_for_trade_date"],
                "expected_theme_count": expected_theme_count,
                "layer_counts": {},
                "snapshot_count": 0,
                "signal_count": 0,
                "rows_written": 0,
                "written_count": 0,
                "partial_count": 0,
                "failed_count": 0,
                "writes_performed": False,
                "future_data_used": False,
                "complete": False,
            }
            results.append(result)
            emit()
            continue
        existing_counts = (
            _existing_materialization_counts(
                domain_id=domain,
                trade_date=trade_date,
                universe_snapshot_id=scope,
            )
            if resume
            else {}
        )
        if _is_complete(existing_counts, expected_theme_count):
            result = _date_result(
                trade_date=trade_date,
                universe_snapshot_id=scope,
                expected_theme_count=expected_theme_count,
                existing_counts=existing_counts,
            )
        else:
            try:
                materialization = materialize_historical_analysis_day(
                    trade_date=trade_date,
                    domain_id=domain,
                    universe_snapshot_id=scope,
                    lookback_sessions=lookback_sessions,
                )
                result = _date_result(
                    trade_date=trade_date,
                    universe_snapshot_id=scope,
                    expected_theme_count=expected_theme_count,
                    materialization=materialization,
                )
            except Exception as exc:
                result = {
                    "trade_date": trade_date,
                    "universe_snapshot_id": scope,
                    "status": "failed",
                    "audit_status": "error",
                    "strict_ready": False,
                    "blocking_reasons": [f"{exc.__class__.__name__}: {exc}"[:300]],
                    "expected_theme_count": expected_theme_count,
                    "layer_counts": {},
                    "snapshot_count": 0,
                    "signal_count": 0,
                    "rows_written": 0,
                    "written_count": 0,
                    "partial_count": 0,
                    "failed_count": 1,
                    "writes_performed": False,
                    "future_data_used": False,
                    "complete": False,
                }
        results.append(result)
        emit()

    coverage = _coverage(results, trade_dates, expected_theme_count)
    return {
        "status": "succeeded" if coverage["uncovered_date_count"] == 0 else "partial",
        "batch_version": HISTORICAL_ANALYSIS_BATCH_VERSION,
        "materialization_version": HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION,
        "domain_id": domain,
        "universe_snapshot_id": requested_scope,
        "universe_snapshot_mode": "exact_trade_date",
        "start_date": start,
        "end_date": end,
        "lookback_sessions": lookback_sessions,
        "total_dates": len(trade_dates),
        "processed_dates": len(results),
        "written_dates": coverage["written_date_count"],
        "strict_ready_dates": coverage["strict_ready_date_count"],
        "partial_dates": coverage["partial_date_count"],
        "blocked_dates": coverage["blocked_date_count"],
        "failed_dates": coverage["failed_date_count"],
        "rows_written": sum(int(item.get("rows_written") or 0) for item in results),
        "source_refill": source_refill,
        "stock_score_refill": stock_score_refill,
        "layer_rows_written": {
            layer: sum(
                int((item.get("layer_counts") or {}).get(layer) or 0)
                for item in results
                if item.get("writes_performed") is True
            )
            for layer in ("theme_score", "theme_stage", "chain_opportunity", "trade_signal")
        },
        "writes_performed": any(bool(item.get("writes_performed")) for item in results),
        "future_data_used": False,
        "coverage": coverage,
        "date_results": results,
    }


def _coverage(
    results: list[dict[str, Any]],
    trade_dates: list[str],
    expected_theme_count: int,
) -> dict[str, Any]:
    complete = [item for item in results if item.get("complete") is True]
    strict_ready = [item for item in results if item.get("strict_ready") is True]
    partial = [item for item in results if item.get("status") == "partial" or item.get("complete") is False and item.get("strict_ready") is True]
    blocked = [item for item in results if item.get("audit_status") == "blocked"]
    failed = [item for item in results if item.get("status") == "failed" or item.get("audit_status") == "error"]
    complete_dates = {str(item.get("trade_date")) for item in complete}
    return {
        "expected_date_count": len(trade_dates),
        "processed_date_count": len(results),
        "expected_theme_count": expected_theme_count,
        "written_date_count": len(complete),
        "strict_ready_date_count": len(strict_ready),
        "partial_date_count": len(partial),
        "blocked_date_count": len(blocked),
        "failed_date_count": len(failed),
        "uncovered_date_count": len(trade_dates) - len(complete),
        "coverage_pct": round(len(complete) / len(trade_dates) * 100, 2) if trade_dates else 0,
        "missing_dates": [trade_date for trade_date in trade_dates if trade_date not in complete_dates],
        "partial_dates": [str(item.get("trade_date")) for item in partial],
        "blocked_dates": [str(item.get("trade_date")) for item in blocked],
        "failed_dates": [str(item.get("trade_date")) for item in failed],
        "future_data_used": False,
    }


__all__ = [
    "HISTORICAL_ANALYSIS_BATCH_VERSION",
    "run_historical_analysis_batch",
]
