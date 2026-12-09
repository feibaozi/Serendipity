"""Backfill only financial stocks with an observable coverage gap.

The provider accepts a bounded comma-separated ``ts_code`` list. Fetching by
small batches avoids one request per stock while keeping the persisted facts
idempotent and the source fields auditable.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.data_history.financial_coverage import get_financial_coverage  # noqa: E402
from app.data_history.stock_financial import upsert_stock_financial_records  # noqa: E402
from app.data_sources.tushare_client import query_tushare_df_paginated  # noqa: E402


FIELDS = "ts_code,end_date,ann_date,roe,grossprofit_margin,netprofit_margin,debt_to_assets,or_yoy,netprofit_yoy"
SOURCE_ID = "tushare/fina_indicator"


def _ts_code(stock_code: str) -> str:
    code = str(stock_code or "").strip()
    if code.startswith("920"):
        return f"{code}.BJ"
    return f"{code}.SH" if code.startswith(("6", "5", "9")) else f"{code}.SZ"


def _batches(values: list[str], size: int) -> list[list[str]]:
    return [values[index : index + size] for index in range(0, len(values), size)]


def _fetch_batch(batch: list[str], *, start_date: str, end_date: str) -> dict[str, Any]:
    codes = ",".join(_ts_code(code) for code in batch)
    try:
        frame = query_tushare_df_paginated(
            "fina_indicator",
            params={"ts_code": codes, "start_date": start_date, "end_date": end_date},
            fields=FIELDS,
            page_size=7000,
            max_pages=2,
            dedupe_keys=("ts_code", "end_date"),
            strict_complete=True,
        )
        return {"codes": batch, "records": frame.to_dict("records"), "error": None}
    except Exception as exc:
        return {
            "codes": batch,
            "records": [],
            "error": f"{exc.__class__.__name__}: {exc}"[:500],
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill missing stock financial facts in bounded batches.")
    parser.add_argument("--as-of", default="2026-08-23")
    parser.add_argument("--start-date", default="20190101")
    parser.add_argument("--end-date", default="20260823")
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-batches", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    batch_size = max(1, min(args.batch_size, 100))
    workers = max(1, min(args.workers, 4))
    coverage = get_financial_coverage(as_of=args.as_of, detail_limit=0)
    codes = [str(code) for code in coverage.get("gap_stock_codes") or [] if str(code).strip()]
    batches = _batches(codes, batch_size)
    if args.max_batches > 0:
        batches = batches[: args.max_batches]
    print(
        json.dumps(
            {
                "as_of": args.as_of,
                "gap_stock_count": len(codes),
                "batch_count": len(batches),
                "batch_size": batch_size,
                "workers": workers,
                "dry_run": args.dry_run,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    if not batches:
        print("no financial gap", flush=True)
        return 0

    processed = 0
    success_batches = 0
    failed_batches = 0
    rows_written = 0
    failed: list[dict[str, Any]] = []
    started_at = datetime.now(timezone.utc).isoformat()
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="financial-bulk") as executor:
        futures = {
            executor.submit(_fetch_batch, batch, start_date=args.start_date, end_date=args.end_date): index
            for index, batch in enumerate(batches, start=1)
        }
        for future in as_completed(futures):
            batch_index = futures[future]
            result = future.result()
            if result.get("error"):
                failed_batches += 1
                failed.append(
                    {
                        "batch": batch_index,
                        "codes": result.get("codes") or [],
                        "error": result["error"],
                    }
                )
            elif not args.dry_run:
                write = upsert_stock_financial_records(
                    result.get("records") or [],
                    source_id=SOURCE_ID,
                    fetched_at=datetime.now(timezone.utc).isoformat(),
                    quality_status="passed",
                )
                rows_written += int(write.get("written_count") or 0)
                success_batches += 1
            else:
                success_batches += 1
            processed += 1
            print(
                json.dumps(
                    {
                        "progress": f"{processed}/{len(batches)}",
                        "batch": batch_index,
                        "success_batches": success_batches,
                        "failed_batches": failed_batches,
                        "rows_written": rows_written,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    print(
        json.dumps(
            {
                "started_at": started_at,
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "status": "succeeded" if not failed else "partial",
                "processed_batches": processed,
                "success_batches": success_batches,
                "failed_batches": failed_batches,
                "rows_written": rows_written,
                "failed": failed[:20],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
