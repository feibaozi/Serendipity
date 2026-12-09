from __future__ import annotations

import argparse
import json

from app.data_history.corporate_actions import fetch_corporate_actions, persist_corporate_actions


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill V2 adjustment factors and dividend facts.")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    args = parser.parse_args()
    result = fetch_corporate_actions(args.start_date, args.end_date)
    write_result = persist_corporate_actions(result)
    print(json.dumps({"fetch": {k: v for k, v in result.items() if k not in {"adj_rows", "dividend_rows"}}, "write": write_result}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
