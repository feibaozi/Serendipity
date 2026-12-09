"""Run the optional V2 market-universe scheduler tasks from a launcher."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.scheduler.runs import create_daily_run, execute_daily_run, get_pipeline_run  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of-date", default=None, help="YYYY-MM-DD; defaults to the latest local open date")
    parser.add_argument("--scan", action="store_true", help="scan the recent quality window after the update")
    parser.add_argument("--scan-start-date", default=None, help="YYYY-MM-DD; optional scan start")
    parser.add_argument("--scan-end-date", default=None, help="YYYY-MM-DD; optional scan end")
    parser.add_argument("--scan-max-dates", type=int, default=31)
    parser.add_argument("--auto-retry", action="store_true", help="create retries for recoverable scan gaps")
    parser.add_argument("--write", action="store_true", help="persist universe source facts")
    parser.add_argument("--retry-write", action="store_true", help="persist facts during automatic retries")
    args = parser.parse_args()

    tasks = ["market_universe_daily_update"]
    if args.scan or args.auto_retry:
        tasks.append("market_universe_quality_scan")
    run = create_daily_run(
        symbols=[],
        task_names=tasks,
        universe_as_of_date=args.as_of_date,
        universe_daily_dry_run=not args.write,
        universe_scan_start_date=args.scan_start_date,
        universe_scan_end_date=args.scan_end_date,
        universe_scan_max_dates=args.scan_max_dates,
        universe_auto_retry=args.auto_retry,
        universe_retry_dry_run=not args.retry_write,
    )
    execute_daily_run(run["run_id"])
    result = get_pipeline_run(run["run_id"]) or run
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
