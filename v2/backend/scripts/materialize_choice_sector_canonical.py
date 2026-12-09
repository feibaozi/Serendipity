"""Materialize the Choice sector source facts into the canonical daily view.

The script is deliberately date-bounded and resumable by rerun: each day is
written through the existing idempotent canonical updater. It refuses to run
when the Choice source-fact ledger is incomplete, so a partial source cannot
be mistaken for a complete canonical market view.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import init_db
from app.market_universe.choice_sector_canonical_daily_update import (
    run_choice_sector_canonical_daily_update,
)
from app.market_universe.choice_sector_history_backfill import get_choice_history_coverage


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Materialize Choice fixed-catalog sector daily canonical facts"
    )
    parser.add_argument("--start-date", default="2024-09-02")
    parser.add_argument("--end-date", default="2026-09-07")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="audit each day without writing canonical rows",
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    init_db()

    source_coverage = get_choice_history_coverage(
        start_date=args.start_date,
        end_date=args.end_date,
    )
    if source_coverage["status"] != "passed":
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "reason": "choice_source_fact_coverage_incomplete",
                    "source_coverage": source_coverage,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2

    dates = get_open_trade_dates(
        args.start_date,
        args.end_date,
        market="CN_A_SHARE",
    )
    summary: dict[str, object] = {
        "source_id": "choice/sector",
        "canonical_data_version": "sector_daily_canonical_v3_state_aware",
        "range": {"start_date": args.start_date, "end_date": args.end_date},
        "trade_date_count": len(dates),
        "dry_run": bool(args.dry_run),
        "passed_days": 0,
        "partial_days": 0,
        "blocked_days": 0,
        "error_days": 0,
        "written_count": 0,
        "replaced_existing_count": 0,
        "skipped_existing_count": 0,
        "days": [],
    }

    for index, trade_date in enumerate(dates, start=1):
        try:
            result = run_choice_sector_canonical_daily_update(
                as_of_date=trade_date,
                write=not args.dry_run,
            )
            status = str(result.get("status") or "unknown")
            if status == "succeeded":
                summary["passed_days"] = int(summary["passed_days"]) + 1
            elif status == "partial":
                summary["partial_days"] = int(summary["partial_days"]) + 1
            elif status == "blocked":
                summary["blocked_days"] = int(summary["blocked_days"]) + 1
            day_materialization = result.get("materialization") or {}
            summary["written_count"] = int(summary["written_count"]) + int(
                day_materialization.get("written_count") or 0
            )
            summary["replaced_existing_count"] = int(
                summary["replaced_existing_count"]
            ) + int(day_materialization.get("replaced_existing_count") or 0)
            summary["skipped_existing_count"] = int(
                summary["skipped_existing_count"]
            ) + int(day_materialization.get("skipped_existing_count") or 0)
            day_summary = {
                "trade_date": trade_date,
                "status": status,
                "summary": result.get("summary") or {},
                "materialization": {
                    "written_count": int(day_materialization.get("written_count") or 0),
                    "replaced_existing_count": int(
                        day_materialization.get("replaced_existing_count") or 0
                    ),
                    "skipped_existing_count": int(
                        day_materialization.get("skipped_existing_count") or 0
                    ),
                },
            }
        except Exception as exc:  # keep later dates resumable after one bad day
            summary["error_days"] = int(summary["error_days"]) + 1
            day_summary = {
                "trade_date": trade_date,
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            }
        summary["days"].append(day_summary)
        print(
            json.dumps(
                {
                    "progress": f"{index}/{len(dates)}",
                    **day_summary,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )

    failed = int(summary["blocked_days"]) + int(summary["error_days"])
    if failed:
        summary["status"] = "partial"
    elif int(summary["partial_days"]):
        summary["status"] = "partial"
    else:
        summary["status"] = "passed"
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    return 0 if summary["status"] == "passed" else 3


if __name__ == "__main__":
    raise SystemExit(main())
