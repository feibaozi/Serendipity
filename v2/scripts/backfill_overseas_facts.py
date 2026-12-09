from __future__ import annotations

import argparse
import json

from app.data_history.overseas_facts import fetch_overseas_facts, persist_overseas_facts


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill auditable V2 overseas facts.")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    args = parser.parse_args()
    result = fetch_overseas_facts(args.start_date, args.end_date)
    write_result = persist_overseas_facts(result)
    print(json.dumps({"fetch": {k: v for k, v in result.items() if k not in {"commodity_rows", "macro_rows"}}, "write": write_result}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
