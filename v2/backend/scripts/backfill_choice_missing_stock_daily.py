"""Backfill Tushare daily facts for stocks missing from Choice board dates.

The Choice membership ledger is the only source of the target scope.  This
script fetches only stock codes that are missing a strict ``tushare/daily``
row on at least one official date in that scope.  It never invents prices and
it never changes sector membership or canonical calculation rules.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_sources.router import normalize_ts_code
from app.data_sources.tushare_client import (
    TushareNoDataError,
    query_tushare_df,
    redact_tushare_error,
)
from app.db.connection import get_conn


logger = logging.getLogger(__name__)
STRICT_STATUSES = ("passed", "verified")
SOURCE_ID = "tushare/daily"
DATA_VERSION = "tushare-daily-choice-gap-v1"


def _normalize_date(value: str) -> str:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid date: {value!r}") from exc


def find_missing_choice_stock_codes(*, start_date: str, end_date: str) -> list[str]:
    """Return unique member codes without a strict daily fact in the range."""

    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT m.stock_code
            FROM choice_sector_membership_v2 m
            WHERE m.source_id='choice/sector'
              AND m.as_of_date>=? AND m.as_of_date<=?
              AND m.is_member=1
              AND m.quality_status IN ('passed','verified','partial')
              AND NOT EXISTS (
                  SELECT 1
                  FROM stock_daily_v2 d
                  WHERE d.stock_code=m.stock_code
                    AND d.trade_date=m.as_of_date
                    AND d.source_id=?
                    AND d.quality_status IN ('passed','verified')
              )
            ORDER BY m.stock_code
            """,
            (start_date, end_date, SOURCE_ID),
        ).fetchall()
    finally:
        conn.close()
    return [str(row["stock_code"]).strip() for row in rows if str(row["stock_code"]).strip()]


def _frame_records(frame: Any) -> list[dict[str, Any]]:
    if frame is None or getattr(frame, "empty", True):
        return []
    clean = frame.astype(object).where(frame.notna(), None)
    return [dict(row) for row in clean.to_dict("records")]


def fetch_stock_daily(
    stock_code: str,
    *,
    start_date: str,
    end_date: str,
    max_retries: int,
) -> dict[str, Any]:
    """Fetch one code's exact range; no-data is a valid observed outcome."""

    ts_code = normalize_ts_code(stock_code)
    last_error: str | None = None
    for attempt in range(max_retries + 1):
        try:
            frame = query_tushare_df(
                "daily",
                params={
                    "ts_code": ts_code,
                    "start_date": start_date.replace("-", ""),
                    "end_date": end_date.replace("-", ""),
                },
                fields="ts_code,trade_date,open,high,low,close,pre_close,vol,amount,pct_chg",
            )
            records = _frame_records(frame)
            return {
                "stock_code": stock_code,
                "ts_code": ts_code,
                "status": "fetched" if records else "no_data",
                "attempts": attempt + 1,
                "records": records,
            }
        except TushareNoDataError:
            return {
                "stock_code": stock_code,
                "ts_code": ts_code,
                "status": "no_data",
                "attempts": attempt + 1,
                "records": [],
            }
        except Exception as exc:
            last_error = redact_tushare_error(exc)
            if attempt >= max_retries:
                break
    return {
        "stock_code": stock_code,
        "ts_code": ts_code,
        "status": "error",
        "attempts": max_retries + 1,
        "records": [],
        "error": last_error or "unknown_error",
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Backfill daily facts for Choice member gaps")
    parser.add_argument("--start-date", default="2024-09-02")
    parser.add_argument("--end-date", default="2026-09-07")
    parser.add_argument("--request-workers", type=int, choices=tuple(range(1, 9)), default=4)
    parser.add_argument("--max-retries", type=int, choices=tuple(range(0, 4)), default=2)
    parser.add_argument("--write", action="store_true", help="persist fetched daily facts")
    return parser


def main() -> int:
    args = _parser().parse_args()
    start_date = _normalize_date(args.start_date)
    end_date = _normalize_date(args.end_date)
    if start_date > end_date:
        raise SystemExit("start-date must not be later than end-date")

    # A large number of expected no-data responses should not flood the CLI.
    logging.getLogger("app.data_sources.tushare_client").setLevel(logging.ERROR)
    codes = find_missing_choice_stock_codes(start_date=start_date, end_date=end_date)
    summary: dict[str, Any] = {
        "range": {"start_date": start_date, "end_date": end_date},
        "candidate_code_count": len(codes),
        "request_workers": args.request_workers,
        "max_retries": args.max_retries,
        "write_requested": bool(args.write),
        "fetched_code_count": 0,
        "no_data_code_count": 0,
        "failed_code_count": 0,
        "rows_received": 0,
        "rows_written": 0,
        "failed_codes": [],
    }
    print(json.dumps({**summary, "status": "planned"}, ensure_ascii=False), flush=True)
    if not codes:
        print(json.dumps({**summary, "status": "complete"}, ensure_ascii=False), flush=True)
        return 0

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=args.request_workers) as executor:
        futures = {
            executor.submit(
                fetch_stock_daily,
                code,
                start_date=start_date,
                end_date=end_date,
                max_retries=args.max_retries,
            ): code
            for code in codes
        }
        for completed, future in enumerate(as_completed(futures), start=1):
            result = future.result()
            results.append(result)
            status = str(result.get("status") or "error")
            if status == "fetched":
                summary["fetched_code_count"] += 1
                summary["rows_received"] += len(result.get("records") or [])
            elif status == "no_data":
                summary["no_data_code_count"] += 1
            else:
                summary["failed_code_count"] += 1
                summary["failed_codes"].append(
                    {"stock_code": result.get("stock_code"), "error": result.get("error")}
                )
            if completed % 25 == 0 or completed == len(codes):
                print(
                    json.dumps(
                        {
                            "status": "fetching",
                            "completed": completed,
                            "total": len(codes),
                            "fetched": summary["fetched_code_count"],
                            "no_data": summary["no_data_code_count"],
                            "failed": summary["failed_code_count"],
                            "rows_received": summary["rows_received"],
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )

    if args.write:
        records = [
            record
            for result in results
            if result.get("status") == "fetched"
            for record in (result.get("records") or [])
        ]
        write_result = upsert_stock_daily_records(
            records,
            source_id=SOURCE_ID,
            data_version=DATA_VERSION,
            quality_status="passed",
        )
        summary["rows_written"] = int(write_result.get("written_count") or 0)

    final_status = "failed" if summary["failed_code_count"] and not summary["fetched_code_count"] else (
        "partial" if summary["failed_code_count"] else "complete"
    )
    print(json.dumps({**summary, "status": final_status}, ensure_ascii=False), flush=True)
    return 3 if summary["failed_code_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
