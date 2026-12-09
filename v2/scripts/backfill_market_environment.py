"""Backfill real market environment snapshots from stored V2 daily facts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.data_history.market_environment_backfill import (  # noqa: E402
    backfill_market_environment_from_stock_daily,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--source-id", default="derived/stock_daily_v2")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true", help="Confirm production writes")
    args = parser.parse_args()
    if not args.dry_run and not args.yes:
        parser.error("production backfill requires --yes; use --dry-run to inspect only")
    result = backfill_market_environment_from_stock_daily(
        start_date=args.start_date,
        end_date=args.end_date,
        source_id=args.source_id,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("status") != "blocked" else 1


if __name__ == "__main__":
    raise SystemExit(main())
