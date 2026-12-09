"""Read-only Choice historical industry audit and guarded interval materializer."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.market_universe.choice_industry_membership import (  # noqa: E402
    audit_choice_historical_industry,
    materialize_choice_historical_industry,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit Choice historical industry membership")
    parser.add_argument("--start-date", default="2024-09-02")
    parser.add_argument("--end-date", default="2026-09-07")
    parser.add_argument("--stock-codes", default="", help="comma-separated codes; omitted means point-in-time full population")
    parser.add_argument(
        "--exclude-stock-codes",
        default="",
        help="comma-separated codes with an explicit Choice history gap; exclude them from this materialization scope",
    )
    parser.add_argument("--sample-limit", type=int, default=100)
    parser.add_argument("--write", action="store_true", help="write only after the strict audit passes")
    parser.add_argument(
        "--chunk-days",
        type=int,
        default=0,
        help="split a long range into calendar-day chunks; 0 means one range",
    )
    return parser


def _normalise_date(value: str) -> date:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    return date.fromisoformat(raw[:10])


def _date_chunks(start_date: str, end_date: str, chunk_days: int) -> list[tuple[str, str]]:
    start = _normalise_date(start_date)
    end = _normalise_date(end_date)
    if end < start:
        raise ValueError("end_date must not be before start_date")
    if chunk_days <= 0:
        return [(start.isoformat(), end.isoformat())]
    chunks: list[tuple[str, str]] = []
    cursor = start
    step = max(1, int(chunk_days))
    while cursor <= end:
        chunk_end = min(cursor + timedelta(days=step - 1), end)
        chunks.append((cursor.isoformat(), chunk_end.isoformat()))
        cursor = chunk_end + timedelta(days=1)
    return chunks


def _run_chunked(
    *,
    start_date: str,
    end_date: str,
    stock_codes: list[str] | None,
    excluded_stock_codes: list[str] | None,
    sample_limit: int,
    write: bool,
    chunk_days: int,
) -> dict:
    chunks = _date_chunks(start_date, end_date, chunk_days)
    excluded = sorted({str(code).strip() for code in excluded_stock_codes or [] if str(code).strip()})
    results: list[dict] = []

    # A write run is always audited end-to-end first.  This keeps a late bad
    # chunk from leaving a partially replaced source after the first writes.
    for chunk_start, chunk_end in chunks:
        result = audit_choice_historical_industry(
            start_date=chunk_start,
            end_date=chunk_end,
            stock_codes=stock_codes,
            excluded_stock_codes=excluded_stock_codes,
            sample_limit=sample_limit,
        )
        result.pop("intervals", None)
        results.append({"start_date": chunk_start, "end_date": chunk_end, "audit": result})
    failed_chunks = [item for item in results if not item["audit"].get("strict_ready")]
    if failed_chunks:
        return {
            "status": "blocked",
            "strict_ready": False,
            "write_requested": bool(write),
            "writes_performed": False,
            "chunk_count": len(chunks),
            "completed_chunk_count": len(results),
            "failed_chunk_count": len(failed_chunks),
            "excluded_stock_codes": excluded,
            "chunks": results,
        }

    if not write:
        return {
            "status": "passed",
            "strict_ready": True,
            "write_requested": False,
            "writes_performed": False,
            "chunk_count": len(chunks),
            "completed_chunk_count": len(results),
            "failed_chunk_count": 0,
            "excluded_stock_codes": excluded,
            "chunks": results,
        }

    write_results: list[dict] = []
    replace_scope = True
    for chunk_start, chunk_end in chunks:
        result = materialize_choice_historical_industry(
            start_date=chunk_start,
            end_date=chunk_end,
            stock_codes=stock_codes,
            excluded_stock_codes=excluded_stock_codes,
            write=True,
            replace_scope=replace_scope,
        )
        write_results.append({"start_date": chunk_start, "end_date": chunk_end, "write": result})
        if result.get("status") != "succeeded":
            return {
                "status": "failed",
                "strict_ready": False,
                "write_requested": True,
                "writes_performed": any(item["write"].get("writes_performed") for item in write_results),
                "chunk_count": len(chunks),
                "completed_chunk_count": len(write_results),
                "failed_chunk_count": 1,
                "chunks": results,
                "write_chunks": write_results,
            }
        replace_scope = False

    return {
        "status": "succeeded",
        "strict_ready": True,
        "write_requested": True,
        "writes_performed": True,
        "chunk_count": len(chunks),
        "completed_chunk_count": len(write_results),
        "failed_chunk_count": 0,
        "excluded_stock_codes": excluded,
        "interval_count": sum(int(item["write"].get("written_interval_count") or 0) for item in write_results),
        "chunks": results,
        "write_chunks": write_results,
    }


def main() -> int:
    args = _parser().parse_args()
    stock_codes = [item.strip() for item in args.stock_codes.split(",") if item.strip()] or None
    excluded_stock_codes = [item.strip() for item in args.exclude_stock_codes.split(",") if item.strip()] or None
    if args.chunk_days:
        result = _run_chunked(
            start_date=args.start_date,
            end_date=args.end_date,
            stock_codes=stock_codes,
            excluded_stock_codes=excluded_stock_codes,
            sample_limit=max(1, min(args.sample_limit, 1000)),
            write=args.write,
            chunk_days=args.chunk_days,
        )
    elif args.write:
        result = materialize_choice_historical_industry(
            start_date=args.start_date,
            end_date=args.end_date,
            stock_codes=stock_codes,
            excluded_stock_codes=excluded_stock_codes,
            write=True,
        )
    else:
        result = audit_choice_historical_industry(
            start_date=args.start_date,
            end_date=args.end_date,
            stock_codes=stock_codes,
            excluded_stock_codes=excluded_stock_codes,
            sample_limit=max(1, min(args.sample_limit, 1000)),
        )
        result.pop("intervals", None)
        result["write_requested"] = False
        result["writes_performed"] = False
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("strict_ready") or result.get("status") == "succeeded" else 3


if __name__ == "__main__":
    raise SystemExit(main())
