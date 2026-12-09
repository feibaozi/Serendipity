"""Materialize historical market-discovery snapshots for selected past dates.

This is a one-off operator script for building ordinary historical samples.
It reuses the production snapshot calculation and idempotent persistence path;
it does not create a test table, test flag, or a second storage model.

Examples:
  python scripts/backfill_market_discovery_history.py --trade-date 2026-08-14 --trade-date 2026-08-21 --sector-type all --profile-id market_confirmation

  python scripts/backfill_market_discovery_history.py --start-date 2026-08-01 --end-date 2026-08-28 --max-dates 20 --evaluate
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime
from typing import Any

project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(project_root, "v2", "backend"))

from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db
from app.market_discovery.evaluation import evaluate_historical_reverse_discovery
from app.market_discovery.snapshots import run_sector_anomaly_snapshot_batch


PROFILE_IDS = (
    "market_confirmation",
    "capital_driven",
    "industrial_spread",
    "conservative",
)
SECTOR_TYPES = ("all", "industry", "concept")
DEFAULT_MAX_DATES = 20
MAX_DATES = 120


def _normalize_date(value: str, *, name: str) -> str:
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise ValueError(f"{name} must use YYYY-MM-DD") from exc


def _resolve_requested_dates(args: argparse.Namespace) -> list[str]:
    explicit_dates = list(args.trade_dates or [])
    has_range = bool(args.start_date or args.end_date)
    if explicit_dates and has_range:
        raise ValueError("use --trade-date or --start-date/--end-date, not both")
    if not explicit_dates and not has_range:
        raise ValueError("provide at least one --trade-date or a complete date range")

    if explicit_dates:
        dates = sorted({_normalize_date(item, name="trade_date") for item in explicit_dates})
        calendar_dates = set(get_open_trade_dates(dates[0], dates[-1]))
        missing_calendar_dates = [item for item in dates if item not in calendar_dates]
        if missing_calendar_dates:
            raise ValueError(
                "these dates are not open trade dates in trade_calendar_v2: "
                + ", ".join(missing_calendar_dates)
            )
    else:
        if not args.start_date or not args.end_date:
            raise ValueError("--start-date and --end-date must be provided together")
        start = _normalize_date(args.start_date, name="start_date")
        end = _normalize_date(args.end_date, name="end_date")
        if start > end:
            raise ValueError("end_date must be on or after start_date")
        dates = get_open_trade_dates(start, end)
        if not dates:
            raise ValueError("the selected range has no open trade dates in trade_calendar_v2")

    today = date.today().isoformat()
    future_dates = [item for item in dates if item >= today]
    if future_dates:
        raise ValueError(f"historical sample dates must be before today: {', '.join(future_dates)}")
    return dates[: args.max_dates]


def _membership_preflight(trade_date: str, sector_type: str) -> dict[str, int]:
    sector_clause = "" if sector_type == "all" else "AND r.sector_type=?"
    params: list[Any] = [trade_date]
    if sector_type != "all":
        params.append(sector_type)
    init_db()
    conn = get_conn()
    try:
        registry_count = int(conn.execute(
            f"""
            SELECT COUNT(*)
            FROM sector_registry_v2 r
            WHERE r.market='CN_A_SHARE' AND r.sector_type IN ('industry', 'concept') {sector_clause}
            """,
            params[1:],
        ).fetchone()[0] or 0)
        membership_count = int(conn.execute(
            f"""
            SELECT COUNT(DISTINCT m.sector_type || ':' || m.sector_code)
            FROM sector_membership_v2 m
            JOIN sector_registry_v2 r
              ON r.sector_type=m.sector_type AND r.sector_code=m.sector_code
            WHERE r.market='CN_A_SHARE' AND r.sector_type IN ('industry', 'concept')
              {sector_clause}
              AND m.as_of_date=? AND m.is_member=1
              AND LOWER(COALESCE(m.quality_status, 'unknown')) IN ('passed', 'verified')
            """,
            [*params[1:], params[0]],
        ).fetchone()[0] or 0)
    finally:
        conn.close()
    return {
        "registry_sector_count": registry_count,
        "strict_membership_sector_count": membership_count,
    }


def _run_one_date(
    *,
    trade_date: str,
    sector_type: str,
    profile_id: str,
    sector_limit: int,
    index: int,
    total: int,
) -> dict[str, Any]:
    preflight = _membership_preflight(trade_date, sector_type)
    if preflight["strict_membership_sector_count"] == 0:
        print(f"    skipped: no exact point-in-time sector membership for {trade_date}")
        return {
            "status": "blocked",
            "trade_date": trade_date,
            "sector_type": sector_type,
            "profile_id": profile_id,
            "preflight": preflight,
            "error": "no exact point-in-time sector membership in sector_membership_v2",
            "writes_performed": False,
            "future_data_used": False,
        }
    print(f"[{index}/{total}] materialize historical anomaly sample: {trade_date}")
    last_reported = {"processed_count": -1}

    def report(progress: dict[str, Any]) -> None:
        processed = int(progress.get("processed_count") or 0)
        total_count = int(progress.get("total_count") or 0)
        if processed == total_count or processed - last_reported["processed_count"] >= 25:
            print(
                f"    sectors {processed}/{total_count} | passed {progress.get('passed_count', 0)}"
                f" | partial {progress.get('partial_count', 0)}"
                f" | blocked {progress.get('blocked_count', 0)}"
            )
            last_reported["processed_count"] = processed

    result = run_sector_anomaly_snapshot_batch(
        trade_date=trade_date,
        sector_type=sector_type,
        profile_id=profile_id,
        sector_limit=sector_limit,
        progress_callback=report,
    )
    print(
        f"    completed: {result.get('status')} | inserted {result.get('inserted_count', 0)}"
        f" | updated {result.get('updated_count', 0)} | scored {result.get('scored_count', 0)}"
    )
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Materialize ordinary historical market-discovery samples for past trade dates."
    )
    parser.add_argument("--trade-date", dest="trade_dates", action="append", help="Past trade date; repeatable.")
    parser.add_argument("--start-date", help="Historical range start, YYYY-MM-DD.")
    parser.add_argument("--end-date", help="Historical range end, YYYY-MM-DD.")
    parser.add_argument("--max-dates", type=int, default=DEFAULT_MAX_DATES, help="Maximum trade dates; default 20, max 120.")
    parser.add_argument("--sector-type", choices=SECTOR_TYPES, default="all")
    parser.add_argument("--profile-id", choices=PROFILE_IDS, default="market_confirmation")
    parser.add_argument("--sector-limit", type=int, default=5000, help="Maximum sectors per date; default 5000.")
    parser.add_argument("--evaluate", action="store_true", help="Print the existing T+5/T+10/T+20 evaluation after writing.")
    parser.add_argument("--min-signal-score", type=float, default=55.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.max_dates < 1 or args.max_dates > MAX_DATES:
        print(f"Invalid argument: max-dates must be between 1 and {MAX_DATES}.", file=sys.stderr)
        return 2
    if args.sector_limit < 1 or args.sector_limit > 5000:
        print("Invalid argument: sector-limit must be between 1 and 5000.", file=sys.stderr)
        return 2
    if args.min_signal_score < 0 or args.min_signal_score > 100:
        print("Invalid argument: min-signal-score must be between 0 and 100.", file=sys.stderr)
        return 2

    try:
        trade_dates = _resolve_requested_dates(args)
        if not trade_dates:
            raise ValueError("no historical trade dates to process")
        print(
            f"Historical sample plan: {trade_dates[0]} -> {trade_dates[-1]} | "
            f"{len(trade_dates)} trade dates | {args.sector_type} | {args.profile_id}"
        )
        results = []
        for index, trade_date in enumerate(trade_dates, start=1):
            try:
                results.append(
                    _run_one_date(
                        trade_date=trade_date,
                        sector_type=args.sector_type,
                        profile_id=args.profile_id,
                        sector_limit=args.sector_limit,
                        index=index,
                        total=len(trade_dates),
                    )
                )
            except Exception as exc:  # keep the remaining selected dates actionable
                print(f"    failed: {exc}", file=sys.stderr)
                results.append({
                    "status": "failed",
                    "trade_date": trade_date,
                    "error": str(exc),
                    "writes_performed": False,
                    "future_data_used": False,
                })
    except (ValueError, RuntimeError) as exc:
        print(f"Execution failed: {exc}", file=sys.stderr)
        return 1

    statuses = [str(item.get("status") or "blocked") for item in results]
    overall_status = (
        "succeeded"
        if statuses and all(item == "succeeded" for item in statuses)
        else "partial"
        if any(item in {"succeeded", "partial"} for item in statuses)
        else "blocked"
    )
    summary: dict[str, Any] = {
        "status": overall_status,
        "sample_policy": "ordinary_historical_snapshot",
        "trade_dates": trade_dates,
        "processed_date_count": len(results),
        "date_results": results,
        "writes_performed": any(bool(item.get("writes_performed")) for item in results),
        "future_data_used": False,
        "next_step": "Run historical reverse-discovery evaluation in the V2 radar to read T+5/T+10/T+20 outcomes.",
    }

    if args.evaluate:
        evaluation = evaluate_historical_reverse_discovery(
            start_date=trade_dates[0],
            end_date=trade_dates[-1],
            sector_type=args.sector_type,
            profile_id=args.profile_id,
            min_signal_score=args.min_signal_score,
            limit=500,
        )
        summary["historical_evaluation"] = evaluation

    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    return 0 if overall_status != "blocked" else 1


if __name__ == "__main__":
    raise SystemExit(main())
