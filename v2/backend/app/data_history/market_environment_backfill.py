"""Backfill market breadth and environment snapshots from stored daily facts.

The first production backfill slice deliberately uses only already persisted
``stock_daily_v2`` rows. It is date-bounded, idempotent, and keeps unsupported
factors such as broken-board count and index trend visibly partial.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.data_history.market_breadth import (
    derive_market_breadth_from_stock_daily,
    list_market_breadth_records,
    normalize_market_breadth_record,
    upsert_market_breadth_records,
)
from app.data_history.market_environment import persist_market_environment_score
from app.data_history.stock_limit_events import SOURCE_ID as BROKEN_BOARD_SOURCE_ID, get_broken_board_event_count
from app.data_history.trade_calendar import get_open_trade_dates
from app.scoring.market_environment import compute_market_environment_score
from app.db.connection import get_conn


DERIVED_SOURCE_ID = "derived/stock_daily_v2+limit_list_d"
DERIVED_DATA_VERSION = "market_breadth_from_stock_daily_plus_limit_coverage_v2"
BENCHMARK_CODE = "000300.SH"


def _normalize_date(value: str, field_name: str) -> str:
    text = str(value or "").strip()[:10]
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD") from exc
    return text


def _limit_event_broken_board_count(trade_date: str) -> int | None:
    """Return a broken-board count only when the source day was fully fetched.

    The event table contains only observed events, so an empty event result is
    ambiguous by itself. The per-day coverage table distinguishes a valid
    zero-event day from a missing or failed fetch.
    """

    return get_broken_board_event_count(trade_date, source_id=BROKEN_BOARD_SOURCE_ID)


def _benchmark_context(trade_date: str) -> tuple[float | None, list[float]]:
    """Read the same-day benchmark return and recent persisted trend facts."""

    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT trade_date, pct_change FROM (
                SELECT trade_date, pct_change,
                       ROW_NUMBER() OVER (
                           PARTITION BY trade_date ORDER BY fetched_at DESC, source_id DESC
                       ) AS row_rank
                FROM benchmark_daily_v2
                WHERE benchmark_code=? AND trade_date<=?
                  AND quality_status IN ('verified', 'passed')
            ) WHERE row_rank=1
            ORDER BY trade_date DESC
            LIMIT 20
            """,
            (BENCHMARK_CODE, trade_date),
        ).fetchall()
    finally:
        conn.close()
    values = [float(row["pct_change"]) for row in rows if row["pct_change"] is not None]
    current = next(
        (
            float(row["pct_change"])
            for row in rows
            if str(row["trade_date"] or "")[:10] == trade_date
            and row["pct_change"] is not None
        ),
        None,
    )
    return current, values if current is not None else []


def backfill_market_environment_from_stock_daily(
    *,
    start_date: str,
    end_date: str,
    source_id: str = DERIVED_SOURCE_ID,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Build one real, date-aligned market environment snapshot per open day.

    The source facts are already in V2. No external request is made here. A
    repeated run updates the same ``trade_date + score_version`` rows instead
    of creating duplicates.
    """
    start = _normalize_date(start_date, "start_date")
    end = _normalize_date(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must not be after end_date")
    normalized_source = str(source_id or "").strip()
    if not normalized_source:
        raise ValueError("source_id is required")

    target_dates = get_open_trade_dates(start, end, market="CN_A_SHARE")
    results: list[dict[str, Any]] = []
    for trade_date in target_dates:
        derived = derive_market_breadth_from_stock_daily(
            trade_date,
            input_source_id=None,
        )
        if not derived:
            results.append(
                {
                    "trade_date": trade_date,
                    "status": "blocked",
                    "reason": "stock_daily_source_missing",
                }
            )
            continue

        derived_quality = derived.get("_derived_quality") or {}
        broken_board_count = _limit_event_broken_board_count(trade_date)
        if broken_board_count is not None:
            derived["broken_board_count"] = broken_board_count
            derivation = dict(derived.get("derivation") or {})
            derivation["formula_version"] = DERIVED_DATA_VERSION
            derivation["broken_board_count"] = {
                "source_id": BROKEN_BOARD_SOURCE_ID,
                "rule": "COUNT(limit_type = 'broken_board')",
                "observed_event_count": broken_board_count,
            }
            derived["derivation"] = derivation
            derived_quality = {
                **derived_quality,
                "capability_gaps": [
                    gap for gap in (derived_quality.get("capability_gaps") or [])
                    if gap != "broken_board_count"
                ],
            }
            derived["_derived_quality"] = derived_quality
        breadth_quality = "passed"
        if (
            derived_quality.get("capability_gaps")
            or int(derived_quality.get("missing_pct_change_count") or 0)
            or int(derived_quality.get("missing_amount_count") or 0)
        ):
            breadth_quality = "partial"
        normalized_derived = normalize_market_breadth_record(
            derived,
            source_id=normalized_source,
            data_version=DERIVED_DATA_VERSION,
            quality_status=breadth_quality,
            baseline_id="historical-real-backfill-v1",
        )
        if not dry_run:
            upsert_market_breadth_records(
                [derived],
                source_id=normalized_source,
                data_version=DERIVED_DATA_VERSION,
                quality_status=breadth_quality,
                baseline_id="historical-real-backfill-v1",
            )

        history = list_market_breadth_records(
            end_date=trade_date,
            source_id=normalized_source,
            limit=5000,
        )
        if dry_run:
            history = [
                row
                for row in history
                if str(row.get("trade_date") or "")[:10] != trade_date
            ] + [normalized_derived]
        index_return, index_history = _benchmark_context(trade_date)
        if index_return is None and not index_history:
            score = compute_market_environment_score(history)
        else:
            score = compute_market_environment_score(
                history,
                index_return=index_return,
                index_history=index_history,
            )
        score["source_quality"] = {
            **(score.get("source_quality") or {}),
            "provenance": "stored_stock_daily",
            "source_ids": [
                normalized_source,
                *([BROKEN_BOARD_SOURCE_ID] if broken_board_count is not None else []),
                *([f"tushare/index_daily:{BENCHMARK_CODE}"] if index_return is not None or index_history else []),
            ],
            "backfill_version": "market_environment_backfill_v1",
        }
        saved = persist_market_environment_score(score) if not dry_run else {}
        results.append(
            {
                "trade_date": trade_date,
                "status": "partial" if score.get("quality_status") != "passed" else "succeeded",
                "quality_status": score.get("quality_status"),
                "breadth_quality_status": breadth_quality,
                "total_score": score.get("total_score"),
                "data_warnings": score.get("data_warnings") or [],
                "snapshot_id": saved.get("snapshot_id") if saved else None,
                "writes_performed": not dry_run,
            }
        )

    status = "succeeded"
    if any(item.get("status") == "blocked" for item in results):
        status = "partial" if any(item.get("status") == "partial" for item in results) else "blocked"
    elif any(item.get("status") == "partial" for item in results):
        status = "partial"
    return {
        "backfill_version": "market_environment_backfill_v1",
        "start_date": start,
        "end_date": end,
        "target_date_count": len(target_dates),
        "status": status,
        "source_id": normalized_source,
        "dry_run": dry_run,
        "writes_performed": bool(not dry_run and any(item.get("snapshot_id") for item in results)),
        "succeeded_count": sum(item.get("status") == "succeeded" for item in results),
        "partial_count": sum(item.get("status") == "partial" for item in results),
        "blocked_count": sum(item.get("status") == "blocked" for item in results),
        "results": results,
    }


__all__ = [
    "DERIVED_DATA_VERSION",
    "DERIVED_SOURCE_ID",
    "backfill_market_environment_from_stock_daily",
]
