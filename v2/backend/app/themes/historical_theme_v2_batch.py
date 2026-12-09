"""Trading-date batched materialization for historical V2 theme scores."""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Callable

from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, get_domain_history_metadata, load_domain_chain
from app.market_universe.scope import resolve_universe_scope_for_trade_date
from app.themes.historical_theme_v2_materialization import (
    HISTORICAL_THEME_V2_MATERIALIZATION_VERSION,
    materialize_historical_theme_v2_scores,
)


HISTORICAL_THEME_V2_BATCH_VERSION = "historical_theme_score_v2_batch_v1"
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


def _existing_materialized_theme_ids(
    *,
    domain_id: str,
    trade_date: str,
    universe_snapshot_id: str,
    theme_ids: list[str],
) -> set[str]:
    if not theme_ids:
        return set()
    init_db()
    placeholders = ",".join("?" for _ in theme_ids)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT theme_id, source_quality_json
            FROM theme_score_snapshot_v2
            WHERE domain_id=?
              AND snapshot_date=?
              AND universe_snapshot_id=?
              AND theme_id IN ({placeholders})
            """,
            [domain_id, trade_date, universe_snapshot_id, *theme_ids],
        ).fetchall()
    finally:
        conn.close()

    existing: set[str] = set()
    for row in rows:
        try:
            quality = json.loads(row["source_quality_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            quality = {}
        materialization = quality.get("historical_materialization") if isinstance(quality, dict) else None
        quality_status = str(quality.get("quality_status") or "").strip().lower() if isinstance(quality, dict) else ""
        if (
            isinstance(materialization, dict)
            and materialization.get("version") == HISTORICAL_THEME_V2_MATERIALIZATION_VERSION
            and quality_status == "passed"
        ):
            existing.add(str(row["theme_id"]))
    return existing


def _date_result(
    *,
    trade_date: str,
    universe_snapshot_id: str | None,
    expected_theme_count: int,
    materialization: dict[str, Any] | None = None,
    existing_count: int = 0,
) -> dict[str, Any]:
    if materialization is None:
        return {
            "trade_date": trade_date,
            "universe_snapshot_id": universe_snapshot_id,
            "status": "succeeded" if expected_theme_count == existing_count else "partial",
            "audit_status": "skipped_existing",
            "strict_ready": None,
            "blocking_reasons": [],
            "expected_theme_count": expected_theme_count,
            "snapshot_count": existing_count,
            "written_count": 0,
            "partial_count": 0,
            "failed_count": 0,
            "writes_performed": False,
            "future_data_used": False,
        }
    audit = materialization.get("audit") or {}
    snapshot_count = int(materialization.get("written_count") or 0)
    return {
        "trade_date": trade_date,
        "universe_snapshot_id": universe_snapshot_id,
        "status": str(materialization.get("status") or "failed"),
        "audit_status": "passed" if audit.get("strict_ready") else "blocked",
        "strict_ready": bool(audit.get("strict_ready")),
        "blocking_reasons": list(materialization.get("blocking_reasons") or audit.get("blocking_reasons") or []),
        "expected_theme_count": expected_theme_count,
        "snapshot_count": snapshot_count,
        "written_count": snapshot_count,
        "partial_count": int(materialization.get("partial_count") or 0),
        "failed_count": int(materialization.get("failed_count") or 0),
        "stock_code_count": int(materialization.get("stock_code_count") or 0),
        "stock_score_count": int(materialization.get("stock_score_count") or 0),
        "writes_performed": bool(materialization.get("writes_performed")),
        "future_data_used": bool(materialization.get("future_data_used")),
    }


def run_historical_theme_v2_batch(
    *,
    start_date: str,
    end_date: str,
    domain_id: str,
    universe_snapshot_id: str | None = None,
    lookback_sessions: int = 20,
    resume: bool = True,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Audit and materialize one domain across open trading dates.

    Each date is an independent strict write unit. Existing complete dates are
    recorded as covered and skipped, while blocked dates remain visible in the
    coverage matrix for later repair and retry. ``universe_snapshot_id`` is an
    optional trace field; the date-specific snapshot is authoritative.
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

    all_trade_dates = [str(item)[:10] for item in get_open_trade_dates(start, end, market="CN_A_SHARE")]
    if not all_trade_dates:
        raise ValueError("trade calendar has no open dates in the requested range")
    excluded_before_effective_from: list[str] = []
    try:
        effective_from = str(get_domain_history_metadata(domain).get("effective_from") or "").strip()[:10]
    except (FileNotFoundError, ValueError):
        effective_from = ""
    trade_dates = all_trade_dates
    if effective_from:
        excluded_before_effective_from = [item for item in all_trade_dates if item < effective_from]
        trade_dates = [item for item in all_trade_dates if item >= effective_from]
    expected_theme_count = len(_theme_ids(domain))
    results: list[dict[str, Any]] = []

    def emit() -> None:
        if progress_callback is None:
            return
        coverage = _coverage(results, trade_dates, expected_theme_count)
        progress_callback(
            {
                "batch_version": HISTORICAL_THEME_V2_BATCH_VERSION,
                "domain_id": domain,
                "universe_snapshot_id": requested_scope,
                "universe_snapshot_mode": "exact_trade_date",
                "start_date": start,
                "end_date": end,
                "lookback_sessions": lookback_sessions,
                "total_dates": len(trade_dates),
                "excluded_before_effective_from": excluded_before_effective_from,
                "processed_dates": len(results),
                "current_trade_date": results[-1]["trade_date"] if results else None,
                "coverage": coverage,
                "date_results": results,
                "future_data_used": False,
            }
        )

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
                "snapshot_count": 0,
                "written_count": 0,
                "partial_count": 0,
                "failed_count": 0,
                "writes_performed": False,
                "future_data_used": False,
            }
            results.append(result)
            emit()
            continue
        existing_ids = _existing_materialized_theme_ids(
            domain_id=domain,
            trade_date=trade_date,
            universe_snapshot_id=scope,
            theme_ids=_theme_ids(domain),
        ) if resume else set()
        if expected_theme_count > 0 and len(existing_ids) >= expected_theme_count:
            result = _date_result(
                trade_date=trade_date,
                universe_snapshot_id=scope,
                expected_theme_count=expected_theme_count,
                existing_count=len(existing_ids),
            )
        else:
            try:
                materialization = materialize_historical_theme_v2_scores(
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
                    "snapshot_count": 0,
                    "written_count": 0,
                    "partial_count": 0,
                    "failed_count": 1,
                    "writes_performed": False,
                    "future_data_used": False,
                }
        results.append(result)
        emit()

    coverage = _coverage(results, trade_dates, expected_theme_count)
    status = "succeeded" if coverage["uncovered_date_count"] == 0 else "partial"
    return {
        "status": status,
        "batch_version": HISTORICAL_THEME_V2_BATCH_VERSION,
        "domain_id": domain,
        "universe_snapshot_id": requested_scope,
        "universe_snapshot_mode": "exact_trade_date",
        "start_date": start,
        "end_date": end,
        "excluded_before_effective_from": excluded_before_effective_from,
        "lookback_sessions": lookback_sessions,
        "total_dates": len(trade_dates),
        "processed_dates": len(results),
        "written_dates": coverage["written_date_count"],
        "strict_ready_dates": coverage["strict_ready_date_count"],
        "partial_dates": coverage["partial_date_count"],
        "blocked_dates": coverage["blocked_date_count"],
        "failed_dates": coverage["failed_date_count"],
        "rows_written": sum(int(item.get("written_count") or 0) for item in results),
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
    by_date = {str(item.get("trade_date")): item for item in results}
    covered = [
        item for item in results
        if int(item.get("snapshot_count") or 0) >= expected_theme_count and expected_theme_count > 0
    ]
    strict_ready = [item for item in results if item.get("strict_ready") is True]
    partial = [item for item in results if item.get("status") == "partial"]
    blocked = [item for item in results if item.get("audit_status") == "blocked"]
    failed = [item for item in results if item.get("status") == "failed"]
    return {
        "expected_date_count": len(trade_dates),
        "processed_date_count": len(results),
        "expected_theme_count": expected_theme_count,
        "written_date_count": len(covered),
        "strict_ready_date_count": len(strict_ready),
        "partial_date_count": len(partial),
        "blocked_date_count": len(blocked),
        "failed_date_count": len(failed),
        "uncovered_date_count": len(trade_dates) - len(covered),
        "coverage_pct": round(len(covered) / len(trade_dates) * 100, 2) if trade_dates else 0,
        "missing_dates": [trade_date for trade_date in trade_dates if trade_date not in by_date or by_date[trade_date].get("snapshot_count", 0) < expected_theme_count],
        "partial_dates": [str(item.get("trade_date")) for item in partial],
        "blocked_dates": [str(item.get("trade_date")) for item in blocked],
        "failed_dates": [str(item.get("trade_date")) for item in failed],
        "future_data_used": False,
    }


__all__ = [
    "HISTORICAL_THEME_V2_BATCH_VERSION",
    "run_historical_theme_v2_batch",
]
