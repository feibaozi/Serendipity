"""Batch backfill Choice fixed-catalog historical source facts.

The script is preview-only by default. Add ``--write`` to persist the selected
batch into the dedicated Choice tables. It never writes SW/THS tables and never
uses neighbouring dates or current membership as a historical substitute.
"""

from __future__ import annotations

import argparse
import json
import os
import site
import sys
import uuid
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.market_universe.choice_sector_history_backfill import (
    get_choice_history_coverage,
    select_choice_history_batch,
)
from app.market_universe.choice_sector_import import (
    load_choice_sector_catalog,
    load_stock_master,
    persist_choice_sector_facts,
)
from app.market_universe.choice_sector_traversal import run_choice_sector_traversal
from app.market_universe.sector_sources import _choice_login_options


def _install_sdk_path(sdk_root: Path) -> None:
    if not sdk_root.is_dir() or not (sdk_root / "EmQuantAPI.py").is_file():
        raise SystemExit(f"Choice Quant API python3 directory is invalid: {sdk_root}")
    project_root = Path(__file__).resolve().parents[3]
    site_dir = project_root / ".codex_tmp" / "choice_history_backfill" / "site-packages"
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "EmQuantAPI.pth").write_text(str(sdk_root), encoding="ascii")
    site.addsitedir(str(site_dir))
    site_dir_text = str(site_dir)
    if site_dir_text in sys.path:
        sys.path.remove(site_dir_text)
    sys.path.insert(0, site_dir_text)


def _sdk_root(value: str) -> Path:
    raw = value.strip() or os.getenv("CHOICE_QUANTAPI_PYTHON3", "").strip()
    if not raw:
        project_root = Path(__file__).resolve().parents[3]
        raw = str(project_root / ".codex_tmp" / "choice_quantapi" / "sdk" / "EMQuantAPI_Python" / "python3")
    return Path(raw).expanduser().resolve()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Batch backfill Choice historical sector facts")
    parser.add_argument("--start-date", default="2024-09-02")
    parser.add_argument("--end-date", default="2026-09-07")
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--request-workers", type=int, choices=(1, 2), default=1)
    parser.add_argument("--sdk-root", default="")
    parser.add_argument("--write", action="store_true", help="persist the selected batch; omitted means preview-only")
    return parser


def main() -> int:
    args = _parser().parse_args()
    coverage = get_choice_history_coverage(
        start_date=args.start_date,
        end_date=args.end_date,
    )
    selected_dates = select_choice_history_batch(
        coverage,
        batch_size=args.batch_size,
        offset=args.offset,
    )
    result: dict[str, object] = {
        "source_id": "choice/sector",
        "range": {"start_date": args.start_date, "end_date": args.end_date},
        "coverage_before": coverage,
        "selected_dates": selected_dates,
        "batch_size": args.batch_size,
        "offset": args.offset,
        "write_requested": bool(args.write),
    }
    if not selected_dates:
        result["status"] = "complete" if coverage["status"] == "passed" else "no_missing_batch"
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0
    if args.max_retries < 0 or args.max_retries > 3:
        raise SystemExit("--max-retries must be between 0 and 3")

    _install_sdk_path(_sdk_root(args.sdk_root))
    from EmQuantAPI import c

    records = load_choice_sector_catalog()
    stock_master = load_stock_master()
    login = c.start(_choice_login_options())
    result["login"] = {
        "error_code": int(getattr(login, "ErrorCode", 1) or 0),
        "error_message": getattr(login, "ErrorMsg", None),
    }
    if result["login"]["error_code"] != 0:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 2

    try:
        def fetch(record: dict[str, object], trade_date: str):
            response = c.sector(str(record.get("board_code")), trade_date, "Ispandas=0")
            return (
                list(getattr(response, "Data", []) or []),
                int(getattr(response, "ErrorCode", 0) or 0),
                getattr(response, "ErrorMsg", None),
            )

        facts, verification_overrides, traversal = run_choice_sector_traversal(
            records,
            selected_dates,
            fetch=fetch,
            stock_master=stock_master,
            max_retries=args.max_retries,
            request_workers=args.request_workers,
        )
    finally:
        try:
            c.stop()
        except Exception:
            pass

    source_run_id = f"choice-sector-history-{uuid.uuid4().hex}"
    write_result = persist_choice_sector_facts(
        facts,
        write=args.write,
        source_run_id=source_run_id,
        verification_overrides=verification_overrides,
    )
    result.update(
        {
            "source_run_id": source_run_id,
            "traversal": traversal,
            "write": write_result,
            "status": "written" if args.write and traversal["overall_status"] in {"passed", "degraded"} else "preview",
        }
    )
    if args.write:
        result["coverage_after"] = get_choice_history_coverage(
            start_date=args.start_date,
            end_date=args.end_date,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if traversal["overall_status"] in {"passed", "degraded"} else 3


if __name__ == "__main__":
    raise SystemExit(main())
