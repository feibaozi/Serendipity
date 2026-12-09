"""Audit or backfill one date-bounded historical stock Alpha slice.

Examples:
  python scripts/backfill_historical_stock_alpha.py \
    --trade-date 2026-08-14 \
    --domain minor_metals_all \
    --universe-snapshot-id uv2-287d570571bbbe481c0f6576

  python scripts/backfill_historical_stock_alpha.py \
    --trade-date 2026-08-14 \
    --domain minor_metals_all \
    --universe-snapshot-id uv2-287d570571bbbe481c0f6576 \
    --persist
"""

from __future__ import annotations

import argparse
import json
import os
import sys

project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(project_root, "v2", "backend"))

from app.themes.historical_stock_alpha import run_historical_stock_alpha_backfill


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Backfill historical stock Alpha snapshots")
    parser.add_argument("--trade-date", required=True)
    parser.add_argument("--domain", required=True, dest="domain_id")
    parser.add_argument("--universe-snapshot-id", required=True)
    parser.add_argument("--lookback-sessions", type=int, default=20)
    parser.add_argument("--persist", action="store_true", help="Write only after strict historical input checks pass")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    result = run_historical_stock_alpha_backfill(
        trade_date=args.trade_date,
        domain_id=args.domain_id,
        universe_snapshot_id=args.universe_snapshot_id,
        lookback_sessions=args.lookback_sessions,
        persist=args.persist,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
