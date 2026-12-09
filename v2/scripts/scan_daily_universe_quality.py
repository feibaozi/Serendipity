"""Scan a bounded date window and optionally create explicit retry jobs."""

from __future__ import annotations

import argparse
import json

from app.market_universe.daily_quality_scan import (
    create_daily_quality_scan_job,
    create_retry_jobs_from_daily_quality_scan,
    execute_daily_quality_scan_job,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", default=None, help="YYYY-MM-DD")
    parser.add_argument("--end-date", default=None, help="YYYY-MM-DD; defaults to latest calendar date")
    parser.add_argument("--market", default="A_SHARE")
    parser.add_argument("--max-dates", type=int, default=31)
    parser.add_argument("--create-retries", action="store_true", help="create retry jobs for recoverable gaps")
    parser.add_argument("--write", action="store_true", help="retry jobs use formal write mode; otherwise audit mode")
    args = parser.parse_args()

    job = create_daily_quality_scan_job(
        start_date=args.start_date,
        end_date=args.end_date,
        market=args.market,
        max_dates=args.max_dates,
    )
    result = execute_daily_quality_scan_job(job["job_id"]) or job
    if args.create_retries:
        result = create_retry_jobs_from_daily_quality_scan(
            result["job_id"],
            dry_run=not args.write,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
