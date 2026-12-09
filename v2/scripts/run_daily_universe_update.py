"""Run one auditable V2 market-universe daily update."""

from __future__ import annotations

import argparse
import json

from app.market_universe.daily_update import (
    create_daily_update_job,
    execute_daily_update_job,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of-date", default=None, help="YYYY-MM-DD; defaults to today")
    parser.add_argument("--write", action="store_true", help="persist source facts and snapshots")
    parser.add_argument("--skip-calendar-refresh", action="store_true")
    parser.add_argument("--skip-stock-basic-refresh", action="store_true")
    parser.add_argument("--skip-prices", action="store_true")
    parser.add_argument("--skip-snapshots", action="store_true")
    args = parser.parse_args()

    job = create_daily_update_job(
        as_of_date=args.as_of_date,
        dry_run=not args.write,
        refresh_calendar=not args.skip_calendar_refresh,
        refresh_basic=not args.skip_stock_basic_refresh,
        materialize_prices=not args.skip_prices,
        rebuild_snapshots=not args.skip_snapshots,
    )
    result = execute_daily_update_job(job["job_id"])
    print(
        json.dumps(
            {
                "job_id": result.get("job_id"),
                "status": result.get("status"),
                "as_of_date": result.get("as_of_date"),
                "snapshot_id": result.get("snapshot_id"),
                "summary": result.get("summary") or {},
                "error_message": result.get("error_message"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
