from __future__ import annotations

import argparse
import json

from app.data_history.stock_valuation import fetch_stock_valuation, persist_stock_valuation


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill V2 daily valuation facts.")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    args = parser.parse_args()
    result = fetch_stock_valuation(args.start_date, args.end_date)
    write_result = persist_stock_valuation(result)
    print(json.dumps({"fetch": {k: v for k, v in result.items() if k != "rows"}, "write": write_result}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
