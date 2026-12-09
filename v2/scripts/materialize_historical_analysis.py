from __future__ import annotations

import argparse
import json

from app.data_history.trade_calendar import get_open_trade_dates
from app.signals.historical_analysis_materialization import materialize_historical_analysis_day


def main() -> None:
    parser = argparse.ArgumentParser(description="Materialize date-bounded V2 historical scoring layers.")
    parser.add_argument("--domain-id", required=True)
    parser.add_argument("--universe-snapshot-id", required=True)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    args = parser.parse_args()

    dates = get_open_trade_dates(args.start_date, args.end_date, market="CN_A_SHARE")
    for index, trade_date in enumerate(dates, 1):
        result = materialize_historical_analysis_day(
            trade_date=str(trade_date),
            domain_id=args.domain_id,
            universe_snapshot_id=args.universe_snapshot_id,
        )
        print(json.dumps({"index": index, "total": len(dates), **result}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
