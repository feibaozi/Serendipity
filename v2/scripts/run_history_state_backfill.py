"""Run the V2 historical state backfill in bounded, resumable batches."""

from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.data_history.trade_calendar import get_open_trade_dates
from app.market_universe.state_backfill_jobs import (
    create_state_backfill_job,
    execute_state_backfill_job,
    get_state_backfill_job,
)


SOURCE_ID = "tushare/history-state-materialized"


def _db_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "serendipity_v2.db"


def _strict_dates(start_date: str, end_date: str) -> set[str]:
    conn = sqlite3.connect(_db_path())
    try:
        # The snapshot is the acceptance artifact for a point-in-time state.
        # Do not compare old dates with today's stock-master row count: the
        # listed universe changes over time and that would requeue valid dates.
        rows = conn.execute(
            """
            SELECT as_of_date
            FROM market_universe_snapshot_v2
            WHERE rule_id='BACKTEST_A'
              AND market='A_SHARE'
              AND quality_status='verified'
              AND state_quality_status='verified'
              AND as_of_date BETWEEN ? AND ?
            GROUP BY as_of_date
            """,
            (start_date, end_date),
        ).fetchall()
        return {str(row[0]) for row in rows}
    finally:
        conn.close()


def _run_job(
    dates: list[str],
    *,
    max_dates: int,
    dry_run: bool,
    source_run_id: str,
    resume_job_id: str | None = None,
) -> dict:
    if resume_job_id:
        job = get_state_backfill_job(resume_job_id)
        if job is None:
            raise ValueError(f"history state backfill job not found: {resume_job_id}")
        dates = list(job.get("as_of_dates") or dates)
    else:
        job = create_state_backfill_job(
            as_of_dates=dates,
            rule_ids=["BACKTEST_A"],
            market="A_SHARE",
            dry_run=dry_run,
            rebuild_snapshots=not dry_run,
            max_dates=max_dates,
            history_window_start="20160101",
            history_window_end=dates[-1],
            source_run_id=source_run_id,
        )
    print(f"job={job['job_id']} dates={len(dates)} max_dates={job['max_dates']}", flush=True)

    attempts_without_progress = 0
    last_processed = -1
    while True:
        result = execute_state_backfill_job(job["job_id"])
        summary = result.get("summary") or {}
        processed = int(result.get("processed_date_count") or 0)
        print(
            "status={status} processed={processed}/{total} strict={strict} "
            "partial={partial} failed={failed} cache={cache}".format(
                status=result.get("status"),
                processed=processed,
                total=len(dates),
                strict=result.get("strict_date_count", 0),
                partial=result.get("partial_date_count", 0),
                failed=result.get("failed_date_count", 0),
                cache=summary.get("source_cache", {}),
            ),
            flush=True,
        )
        if result.get("status") == "succeeded":
            return result
        if processed == last_processed:
            attempts_without_progress += 1
        else:
            attempts_without_progress = 0
        last_processed = processed
        if attempts_without_progress >= 3:
            raise RuntimeError(
                f"backfill stopped without progress after three attempts: {summary.get('failed_dates')}"
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--max-dates", type=int, default=20)
    parser.add_argument("--limit-dates", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume-job-id", default=None)
    args = parser.parse_args()

    if not 1 <= args.max_dates <= 20:
        raise SystemExit("--max-dates must be between 1 and 20")

    all_dates = get_open_trade_dates(args.start_date, args.end_date, market="CN_A_SHARE")
    strict = _strict_dates(args.start_date, args.end_date)
    dates = [date for date in all_dates if date not in strict]
    if args.resume_job_id:
        existing = get_state_backfill_job(args.resume_job_id)
        if existing is None:
            raise SystemExit(f"history state backfill job not found: {args.resume_job_id}")
        dates = list(existing.get("as_of_dates") or dates)
    elif args.limit_dates > 0:
        dates = dates[: args.limit_dates]
    print(
        f"target={len(all_dates)} strict_skipped={len(strict)} pending={len(dates)} "
        f"dry_run={args.dry_run}",
        flush=True,
    )
    if not dates:
        print("nothing to backfill", flush=True)
        return

    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    result = _run_job(
        dates,
        max_dates=args.max_dates,
        dry_run=args.dry_run,
        source_run_id=f"history-state-backfill-cli:{run_stamp}",
        resume_job_id=args.resume_job_id,
    )
    print(
        "completed status={status} processed={processed} strict={strict} partial={partial} "
        "failed={failed}".format(
            status=result.get("status"),
            processed=result.get("processed_date_count", 0),
            strict=result.get("strict_date_count", 0),
            partial=result.get("partial_date_count", 0),
            failed=result.get("failed_date_count", 0),
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
