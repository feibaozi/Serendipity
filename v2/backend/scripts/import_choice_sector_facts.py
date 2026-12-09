"""Import current Choice sector facts into the independent V2 source layer.

This script preserves source gaps and never overwrites SW/THS rows. It is
preview-only unless ``--write`` is supplied.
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

from app.db.connection import get_conn, init_db
from app.market_universe.choice_sector_import import (
    load_choice_sector_catalog,
    load_stock_master,
    persist_choice_sector_catalog,
    persist_choice_sector_facts,
)
from app.market_universe.choice_sector_traversal import run_choice_sector_traversal


def _install_sdk_path(sdk_root: Path) -> None:
    if not sdk_root.is_dir() or not (sdk_root / "EmQuantAPI.py").is_file():
        raise SystemExit(f"Choice Quant API python3 directory is invalid: {sdk_root}")
    project_root = Path(__file__).resolve().parents[3]
    site_dir = project_root / ".codex_tmp" / "choice_quantapi_import" / "site-packages"
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "EmQuantAPI.pth").write_text(str(sdk_root), encoding="ascii")
    site.addsitedir(str(site_dir))
    if str(site_dir) in sys.path:
        sys.path.remove(str(site_dir))
    sys.path.insert(0, str(site_dir))


def _login_options() -> str:
    username = os.getenv("CHOICE_QUANTAPI_USERNAME", "").strip()
    password = os.getenv("CHOICE_QUANTAPI_PASSWORD", "")
    if username and password:
        return f"ForceLogin=1,UserName={username},Password={password}"
    return "ForceLogin=1"


def _select_records(records: list[dict[str, object]], args: argparse.Namespace) -> list[dict[str, object]]:
    """Select from the complete fixed catalog; no board is pre-excluded.

    A board that returns no members is an observation to verify for the target
    date, not a reason to remove the board from the project's 893-board scope.
    """
    selected = records
    if args.kind:
        selected = [record for record in selected if record.get("kind") in set(args.kind)]
    if args.code:
        selected = [record for record in selected if str(record.get("board_code")) in set(args.code)]
    if not args.all:
        selected = selected[: args.limit]
    return selected


def main() -> int:
    parser = argparse.ArgumentParser(description="Import Choice sector facts into V2")
    parser.add_argument("--catalog", default="v2/backend/data/choice_sector_catalog_20260910.json")
    parser.add_argument("--sdk-root", default=os.getenv("CHOICE_QUANTAPI_PYTHON3", ""))
    parser.add_argument("--date", action="append", dest="dates", default=[])
    parser.add_argument("--kind", action="append", default=[])
    parser.add_argument("--code", action="append", default=[])
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--all", action="store_true")
    parser.add_argument(
        "--catalog-only",
        action="store_true",
        help="Register all 893 catalog boards without calling Choice or writing memberships",
    )
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    catalog_path = Path(args.catalog).expanduser().resolve()
    if args.catalog_only:
        catalog_result = persist_choice_sector_catalog(
            load_choice_sector_catalog(catalog_path),
            write=args.write,
            captured_at="2026-09-14",
        )
        print(json.dumps(catalog_result, ensure_ascii=False, indent=2, default=str))
        return 0
    if not args.sdk_root:
        raise SystemExit("Set --sdk-root or CHOICE_QUANTAPI_PYTHON3 first.")
    if args.limit < 1:
        raise SystemExit("--limit must be positive")

    records = _select_records(load_choice_sector_catalog(catalog_path), args)
    if not records:
        raise SystemExit("No Choice sector records match the requested filters.")
    args.dates = args.dates or ["2026-09-07"]
    _install_sdk_path(Path(args.sdk_root).expanduser().resolve())
    from EmQuantAPI import c

    init_db()
    stock_master = load_stock_master()
    login = c.start(_login_options())
    result: dict[str, object] = {
        "source_id": "choice/sector",
        "selected_record_count": len(records),
        "dates": args.dates,
        "write_requested": bool(args.write),
        "login": {"error_code": login.ErrorCode, "error_message": login.ErrorMsg},
    }
    if login.ErrorCode != 0:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2

    facts: list[dict[str, object]] = []
    try:
        def fetch(record: dict[str, object], trade_date: str):
            data = c.sector(str(record.get("board_code")), trade_date, "Ispandas=0")
            return (
                list(getattr(data, "Data", []) or []),
                int(getattr(data, "ErrorCode", 0) or 0),
                getattr(data, "ErrorMsg", None),
            )

        facts, verification_overrides, traversal_summary = run_choice_sector_traversal(
            records,
            args.dates,
            fetch=fetch,
            stock_master=stock_master,
        )
    finally:
        c.stop()

    source_run_id = f"choice-sector-import-{uuid.uuid4().hex}"
    write_result = persist_choice_sector_facts(
        facts,
        write=args.write,
        source_run_id=source_run_id,
        verification_overrides=verification_overrides,
    )
    result["facts"] = [
        {
            key: value
            for key, value in fact.items()
            if key not in {"registry_record", "membership_records"}
        }
        for fact in facts
    ]
    result["write_result"] = write_result
    result["traversal"] = traversal_summary
    result["source_run_id"] = source_run_id
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if write_result["status"] in {"ready", "written"} else 3


if __name__ == "__main__":
    raise SystemExit(main())
