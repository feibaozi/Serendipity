from __future__ import annotations

import argparse
import json
import sys
from typing import Any
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.market_universe.backfill import (  # noqa: E402
    create_universe_backfill_job,
    execute_universe_backfill_job,
    get_universe_backfill_job,
)


DEFAULT_RULES = [
    "ALL_A_LISTED",
    "TRADABLE_A",
    "RESEARCHABLE_A",
    "BACKTEST_A",
]


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run market universe historical snapshot backfill.")
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--rules", default=",".join(DEFAULT_RULES))
    parser.add_argument("--rule-version", default=None)
    parser.add_argument("--market", default="A_SHARE")
    parser.add_argument("--max-dates", type=int, default=20)
    parser.add_argument("--source-run-id", default=None)
    parser.add_argument("--resume-job-id", default=None)
    parser.add_argument("--once", action="store_true", help="Execute only one configured batch.")
    parser.add_argument("--yes", action="store_true", help="Confirm a multi-batch write.")
    return parser.parse_args()


def _summary(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "job_id": job.get("job_id"),
        "status": job.get("status"),
        "processed_date_count": job.get("processed_date_count"),
        "total_date_count": job.get("total_date_count"),
        "snapshot_count": job.get("snapshot_count"),
        "last_completed_date": job.get("last_completed_date"),
        "remaining_date_count": (job.get("summary") or {}).get("remaining_date_count"),
        "error_message": job.get("error_message"),
    }


def main() -> int:
    args = _args()
    if args.resume_job_id:
        job = get_universe_backfill_job(args.resume_job_id)
        if job is None:
            print(json.dumps({"ok": False, "error": "job_not_found"}, ensure_ascii=False))
            return 2
    else:
        rule_ids = list(dict.fromkeys(
            item.strip() for item in str(args.rules).split(",") if item.strip()
        ))
        if not rule_ids:
            print(json.dumps({"ok": False, "error": "rules_required"}, ensure_ascii=False))
            return 2
        if not args.once and not args.yes:
            print(json.dumps(
                {
                    "ok": False,
                    "error": "confirmation_required",
                    "message": "Use --yes for multi-batch production writes or --once for one batch.",
                },
                ensure_ascii=False,
            ))
            return 2
        job = create_universe_backfill_job(
            start_date=args.start_date,
            end_date=args.end_date,
            rule_ids=rule_ids,
            rule_version=args.rule_version,
            market=args.market,
            max_dates=args.max_dates,
            source_run_id=args.source_run_id,
        )
        print(json.dumps({"ok": True, "created": _summary(job)}, ensure_ascii=False), flush=True)

    while True:
        job = execute_universe_backfill_job(str(job["job_id"]))
        print(json.dumps({"ok": True, "progress": _summary(job)}, ensure_ascii=False), flush=True)
        if job.get("status") == "succeeded":
            return 0
        if job.get("status") == "failed" or job.get("error_message"):
            return 1
        if args.once:
            return 0
        job = get_universe_backfill_job(str(job["job_id"])) or job


if __name__ == "__main__":
    raise SystemExit(main())
