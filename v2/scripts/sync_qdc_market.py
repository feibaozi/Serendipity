"""CLI entrypoint for unified QDC -> qdc_market.sqlite incremental sync."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.platform_data.market_store import DOMAINS
from app.platform_data.sync_engine import sync_qdc_market


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Unified incremental sync from read-only QDCData into qdc_market.sqlite."
    )
    parser.add_argument(
        "--source-root",
        default=None,
        help="Read-only QDC source root (defaults to SERENDIPITY_QDC_ROOT or D:/数据/QDCData).",
    )
    parser.add_argument(
        "--store-path",
        default=None,
        help="Target SQLite path (defaults to SERENDIPITY_MARKET_DB or D:/数据/SerendipityDATAbase/qdc_market.sqlite).",
    )
    parser.add_argument(
        "--domains",
        nargs="+",
        choices=list(DOMAINS),
        default=None,
        help="Subset of domains to sync (default: all 9 domains in topological order).",
    )
    parser.add_argument("--start-date", default=None, help="Inclusive ISO start date (YYYY-MM-DD).")
    parser.add_argument("--end-date", default=None, help="Inclusive ISO end date (YYYY-MM-DD).")
    parser.add_argument(
        "--symbols",
        nargs="+",
        default=None,
        help="Optional explicit symbol filter (e.g., 600519.XSHG 000001.XSHE).",
    )
    parser.add_argument("--json-out", default=None, help="Optional path to write JSON summary receipt.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = sync_qdc_market(
        source_root=args.source_root,
        store_path=args.store_path,
        domains=args.domains,
        start_date=args.start_date,
        end_date=args.end_date,
        symbols=args.symbols,
    )
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json_out:
        out_path = Path(args.json_out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    print(text)
    return 0 if result["status"] == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
