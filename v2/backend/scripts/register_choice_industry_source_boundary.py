"""Register a verified Choice historical industry source boundary."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.data_history.exceptions import upsert_source_boundary_case  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-code", required=True)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--source-id", default="choice/sector")
    parser.add_argument("--observed-available-start", required=True)
    parser.add_argument("--note", required=True)
    args = parser.parse_args()

    case = upsert_source_boundary_case(
        object_type="stock_choice_industry",
        object_key=args.stock_code,
        boundary_start=args.start_date,
        boundary_end=args.end_date,
        source_ids=[args.source_id],
        scope={
            "observed_available_start": args.observed_available_start,
            "verification": "source_observation_and_strict_history_audit",
        },
        resolution_note=args.note,
    )
    print(json.dumps(case, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
