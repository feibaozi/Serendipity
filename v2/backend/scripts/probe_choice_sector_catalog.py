"""Run a read-only historical audit for the supplied Choice sector catalog.

This script deliberately stops at source validation. It does not write the V2
database or overwrite SW/THS facts. Use ``--all`` explicitly for the complete
catalog; the default is a small sample to avoid accidental large API usage.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import site
import sys
import tempfile
from collections import Counter
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.market_universe.choice_sector_import import load_choice_sector_catalog


def _install_sdk_path(sdk_root: Path) -> None:
    if not sdk_root.is_dir() or not (sdk_root / "EmQuantAPI.py").is_file():
        raise SystemExit(f"Choice Quant API python3 directory is invalid: {sdk_root}")

    temp_root = Path(tempfile.mkdtemp(prefix="choice_quantapi_catalog_"))
    site_dir = temp_root / "site-packages"
    site_dir.mkdir()
    (site_dir / "EmQuantAPI.pth").write_text(str(sdk_root), encoding="ascii")
    site.addsitedir(str(site_dir))
    sys.path.remove(str(site_dir))
    sys.path.insert(0, str(site_dir))


def _login_options() -> str:
    username = os.getenv("CHOICE_QUANTAPI_USERNAME", "").strip()
    password = os.getenv("CHOICE_QUANTAPI_PASSWORD", "")
    if username and password:
        return f"ForceLogin=1,UserName={username},Password={password}"
    return "ForceLogin=1"


def _select_records(
    records: list[dict[str, object]],
    *,
    all_records: bool,
    limit: int,
    kinds: set[str],
    codes: set[str],
) -> list[dict[str, object]]:
    selected = records
    if kinds:
        selected = [record for record in selected if record.get("kind") in kinds]
    if codes:
        selected = [record for record in selected if str(record.get("board_code")) in codes]
    if not all_records:
        selected = selected[:limit]
    return selected


def _assess_board_coverage(
    record: dict[str, object],
    rows: list[dict[str, object]],
    parent_status: str | None = None,
) -> dict[str, object]:
    """Summarize one board without turning no-data into a fake success."""

    request_count = len(rows)
    successful_count = sum(
        row["error_code"] == 0 and bool(row["non_empty"]) for row in rows
    )
    no_data_count = sum(
        int(row["error_code"] or 0) == 10000009 and not row["non_empty"]
        for row in rows
    )
    success_dates = sorted(
        str(row.get("trade_date"))
        for row in rows
        if row.get("trade_date") and row["error_code"] == 0 and bool(row["non_empty"])
    )
    no_data_dates = sorted(
        str(row.get("trade_date"))
        for row in rows
        if row.get("trade_date")
        and int(row["error_code"] or 0) == 10000009
        and not row["non_empty"]
    )
    if request_count and successful_count == request_count:
        status = "supported"
    elif request_count and no_data_count == request_count:
        status = "no_data_all_dates"
    else:
        status = "partial"
    if not success_dates and no_data_dates:
        history_profile = "no_data_all_dates"
    elif success_dates and no_data_dates and max(no_data_dates) < min(success_dates):
        history_profile = "early_history_unavailable"
    elif success_dates and no_data_dates and min(no_data_dates) > max(success_dates):
        history_profile = "late_history_unavailable"
    elif no_data_dates:
        history_profile = "intermittent_history_unavailable"
    else:
        history_profile = "complete_in_sample"
    board_name = str(record.get("board_name") or "")
    dynamic_markers = (
        r"^20\d{2}",
        r"一季报|中报|年报|季报",
        r"近期|历史新高|新高|首亏|预增|预减|扭亏",
        r"风格|趋势股|反转股|题材股|股权集中|股权分散|密集调研",
    )
    history_review_reason = (
        "period_specific_or_dynamic"
        if any(re.search(pattern, board_name) for pattern in dynamic_markers)
        else "historical_source_gap_or_late_inception"
    )
    return {
        "board_code": record.get("board_code", ""),
        "board_name": record.get("board_name", ""),
        "kind": record.get("kind", ""),
        "parent_code": record.get("parent_code"),
        "parent_status": parent_status,
        "choice_coverage_policy": record.get("choice_coverage_policy", "required"),
        "coverage_reason": record.get("coverage_reason"),
        "excluded_from_required_coverage": record.get("choice_coverage_policy")
        == "excluded_from_required_coverage",
        "status": status,
        "history_profile": history_profile,
        "history_review_reason": history_review_reason,
        "earliest_success_date": success_dates[0] if success_dates else None,
        "latest_success_date": success_dates[-1] if success_dates else None,
        "no_data_dates": no_data_dates,
        "request_count": request_count,
        "successful_count": successful_count,
        "no_data_count": no_data_count,
        "parent_supported_child_no_data": status == "no_data_all_dates" and parent_status == "supported",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Choice sector catalog audit")
    parser.add_argument(
        "--catalog",
        default="v2/backend/data/choice_sector_catalog_20260910.json",
        help="Choice sector catalog JSON path",
    )
    parser.add_argument(
        "--sdk-root",
        default=os.getenv("CHOICE_QUANTAPI_PYTHON3", ""),
        help="Path to the extracted SDK python3 directory",
    )
    parser.add_argument(
        "--dates",
        nargs="+",
        default=["2024-09-02", "2025-05-13", "2026-08-28", "2026-09-07"],
    )
    parser.add_argument("--limit", type=int, default=20, help="Sample size unless --all is set")
    parser.add_argument("--all", action="store_true", help="Audit every selected catalog record")
    parser.add_argument("--kind", action="append", default=[], help="Filter by catalog kind")
    parser.add_argument("--code", action="append", default=[], help="Audit one board code")
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="Omit per-request rows and print only board-level coverage summaries",
    )
    parser.add_argument(
        "--history-profile",
        action="append",
        default=[],
        help="Print only board assessments with one of the requested history profiles",
    )
    args = parser.parse_args()

    if not args.sdk_root:
        raise SystemExit("Set --sdk-root or CHOICE_QUANTAPI_PYTHON3 first.")
    if args.limit < 1:
        raise SystemExit("--limit must be positive")

    catalog_path = Path(args.catalog).expanduser().resolve()
    try:
        records = load_choice_sector_catalog(catalog_path)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    selected = _select_records(
        records,
        all_records=args.all,
        limit=args.limit,
        kinds=set(args.kind),
        codes=set(args.code),
    )
    if not selected:
        raise SystemExit("No Choice sector records match the requested filters.")

    _install_sdk_path(Path(args.sdk_root).expanduser().resolve())
    from EmQuantAPI import c

    result: dict[str, object] = {
        "catalog": str(catalog_path),
        "catalog_record_count": len(records),
        "selected_record_count": len(selected),
        "dates": args.dates,
        "read_only": True,
        "database_write": False,
    }
    login = c.start(_login_options())
    result["login"] = {"error_code": login.ErrorCode, "error_message": login.ErrorMsg}
    if login.ErrorCode != 0:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2

    rows: list[dict[str, object]] = []
    try:
        for record in selected:
            board_code = str(record.get("board_code") or "")
            for trade_date in args.dates:
                data = c.sector(board_code, trade_date, "Ispandas=0")
                raw_members = list(getattr(data, "Data", []) or [])
                member_count = len(raw_members) // 2
                rows.append(
                    {
                        "board_code": board_code,
                        "board_name": record.get("board_name", ""),
                        "kind": record.get("kind", ""),
                        "trade_date": trade_date,
                        "error_code": data.ErrorCode,
                        "error_message": data.ErrorMsg,
                        "raw_value_count": len(raw_members),
                        "member_count": member_count,
                        "non_empty": bool(member_count),
                    }
                )
    finally:
        c.stop()

    result["rows"] = rows
    rows_by_board: dict[str, list[dict[str, object]]] = {}
    record_by_board = {
        str(record.get("board_code") or ""): record for record in selected
    }
    for row in rows:
        rows_by_board.setdefault(str(row["board_code"]), []).append(row)
    board_assessments: list[dict[str, object]] = []
    for board_code, board_rows in rows_by_board.items():
        record = record_by_board[board_code]
        parent_code = str(record.get("parent_code") or "").strip()
        parent_rows = rows_by_board.get(parent_code, [])
        parent_status = None
        if parent_rows:
            parent_record = record_by_board.get(parent_code, {"board_code": parent_code})
            parent_status = str(
                _assess_board_coverage(parent_record, parent_rows).get("status")
            )
        board_assessments.append(
            _assess_board_coverage(record, board_rows, parent_status=parent_status)
        )
    board_status_counts = Counter(str(item["status"]) for item in board_assessments)
    excluded_board_candidates = [
        {
            "board_code": item["board_code"],
            "board_name": item["board_name"],
            "parent_code": item["parent_code"],
            "reason": item["coverage_reason"] or "declared_source_boundary",
        }
        for item in board_assessments
        if item["excluded_from_required_coverage"]
    ]
    required_board_assessments = [
        item for item in board_assessments if not item["excluded_from_required_coverage"]
    ]
    required_board_codes = {
        str(item["board_code"]) for item in required_board_assessments
    }
    required_rows = [
        row for row in rows if str(row["board_code"]) in required_board_codes
    ]
    required_error_count = sum(row["error_code"] != 0 for row in required_rows)
    required_status_counts = Counter(
        str(item["status"]) for item in required_board_assessments
    )
    result["board_assessments"] = board_assessments
    result["summary"] = {
        "request_count": len(rows),
        "success_count": sum(row["error_code"] == 0 for row in rows),
        "error_count": sum(row["error_code"] != 0 for row in rows),
        "non_empty_count": sum(row["non_empty"] for row in rows),
        "empty_count": sum(not row["non_empty"] for row in rows),
        "error_codes": dict(Counter(str(row["error_code"]) for row in rows if row["error_code"] != 0)),
        "board_status_counts": dict(board_status_counts),
        "no_data_all_dates_boards": [
            item["board_code"] for item in board_assessments if item["status"] == "no_data_all_dates"
        ],
        "excluded_board_candidates": excluded_board_candidates,
        "excluded_board_count": len(excluded_board_candidates),
        "required_board_count": len(required_board_assessments),
        "required_request_count": len(required_rows),
        "required_error_count": required_error_count,
        "required_board_status_counts": dict(required_status_counts),
        "required_coverage_status": "passed" if required_error_count == 0 else "partial",
    }
    result["quality"] = {
        "raw_source_coverage_status": "passed" if result["summary"]["error_count"] == 0 else "partial",
        "effective_required_coverage_status": result["summary"]["required_coverage_status"],
        "excluded_board_count": len(excluded_board_candidates),
        "note": (
            "Declared Choice source-boundary boards are retained in raw rows but excluded from the required denominator."
        ),
    }
    if args.summary_only:
        result.pop("rows", None)
    if args.history_profile:
        result["board_assessments"] = [
            item
            for item in result["board_assessments"]
            if item["history_profile"] in set(args.history_profile)
        ]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["summary"]["required_error_count"] == 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
