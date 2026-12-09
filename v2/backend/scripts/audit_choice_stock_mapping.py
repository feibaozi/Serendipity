"""Audit Choice sector member codes against the local stock master.

The audit is read-only on both sides: Choice is queried through ``sector`` and
the local SQLite database is opened in read-only mode. No sector facts are
written or overwritten.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import site
import sqlite3
import sys
import tempfile
from collections import Counter
from pathlib import Path


def _install_sdk_path(sdk_root: Path) -> None:
    if not sdk_root.is_dir() or not (sdk_root / "EmQuantAPI.py").is_file():
        raise SystemExit(f"Choice Quant API python3 directory is invalid: {sdk_root}")
    temp_root = Path(tempfile.mkdtemp(prefix="choice_quantapi_mapping_"))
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


def _load_catalog(path: Path) -> list[dict[str, object]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = payload.get("records")
    if not isinstance(records, list) or not records:
        raise SystemExit(f"Choice sector catalog has no records: {path}")
    return [record for record in records if isinstance(record, dict)]


def _load_stock_master(path: Path) -> dict[str, dict[str, object]]:
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT stock_code, ts_code, canonical_name, exchange FROM stock_master_v2"
        ).fetchall()
    finally:
        conn.close()
    return {str(row["stock_code"]): dict(row) for row in rows}


def _normalize_choice_code(value: object) -> str | None:
    raw = str(value or "").strip().upper()
    match = re.search(r"(?<!\d)(\d{6})(?!\d)", raw)
    return match.group(1) if match else None


def _is_project_a_share_code(stock_code: str) -> bool:
    """Keep the project's A-share scope; exclude Shenzhen/Shanghai B shares."""

    return not stock_code.startswith(("200", "201", "900"))


def _choice_security_code(stock_code: str) -> str:
    """Convert a six-digit project code to the Choice security identifier."""

    if stock_code.startswith(("000", "001", "002", "003", "300", "301")):
        return f"{stock_code}.SZ"
    if stock_code.startswith(("600", "601", "603", "605", "688")):
        return f"{stock_code}.SH"
    if stock_code.startswith(("4", "8", "9")):
        return f"{stock_code}.BJ"
    return stock_code


def _has_non_null_value(value: object) -> bool:
    """Return whether a Choice response contains an actual field value."""

    if value is None:
        return False
    if isinstance(value, dict):
        return any(_has_non_null_value(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_has_non_null_value(item) for item in value)
    return str(value).strip().lower() not in {"", "none", "nan", "null", "-"}


def _classify_unmatched_code(
    stock_code: str,
    stock_master: dict[str, dict[str, object]],
    quote_status: str,
) -> str:
    """Classify an unmatched Choice member without mutating the master data.

    A missing local master row is only a real supplementation candidate when a
    current Choice daily quote is observed. A member with no current quote is
    kept as a source-side anomaly for manual review because it may be stale,
    pre-listing, suspended, or outside the project's current universe.
    """

    if not _is_project_a_share_code(stock_code):
        return "excluded_non_a_share"
    if stock_code in stock_master:
        return "matched_local_master"
    if quote_status == "observed":
        return "local_master_gap"
    if quote_status == "no_observation":
        return "source_outside_current_universe"
    return "unverified_unmatched"


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Choice stock code mapping audit")
    parser.add_argument(
        "--catalog",
        default="v2/backend/data/choice_sector_catalog_20260910.json",
        help="Choice sector catalog JSON path",
    )
    parser.add_argument(
        "--database",
        default="data/serendipity_v2.db",
        help="Local V2 SQLite database path",
    )
    parser.add_argument(
        "--sdk-root",
        default=os.getenv("CHOICE_QUANTAPI_PYTHON3", ""),
        help="Path to the extracted SDK python3 directory",
    )
    parser.add_argument("--date", default="2026-09-07", help="Choice sector as-of date")
    parser.add_argument("--limit", type=int, default=0, help="Audit only the first N catalog rows")
    parser.add_argument("--code", action="append", default=[], help="Audit one Choice board code")
    parser.add_argument(
        "--probe-candidates",
        action="store_true",
        help="Read-only probe current Choice daily close for unmatched A-share codes",
    )
    args = parser.parse_args()

    if not args.sdk_root:
        raise SystemExit("Set --sdk-root or CHOICE_QUANTAPI_PYTHON3 first.")
    if args.limit < 0:
        raise SystemExit("--limit cannot be negative")

    catalog_path = Path(args.catalog).expanduser().resolve()
    database_path = Path(args.database).expanduser().resolve()
    records = _load_catalog(catalog_path)
    if args.code:
        requested = set(args.code)
        records = [record for record in records if str(record.get("board_code")) in requested]
    if args.limit:
        records = records[: args.limit]
    if not records:
        raise SystemExit("No Choice sector records match the requested filters.")

    stock_master = _load_stock_master(database_path)
    _install_sdk_path(Path(args.sdk_root).expanduser().resolve())
    from EmQuantAPI import c

    result: dict[str, object] = {
        "catalog": str(catalog_path),
        "database": str(database_path),
        "catalog_record_count": len(records),
        "as_of_date": args.date,
        "stock_master_count": len(stock_master),
        "read_only": True,
        "database_write": False,
    }
    login = c.start(_login_options())
    result["login"] = {"error_code": login.ErrorCode, "error_message": login.ErrorMsg}
    if login.ErrorCode != 0:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2

    rows: list[dict[str, object]] = []
    all_observations: list[str] = []
    for record in records:
        board_code = str(record.get("board_code") or "")
        data = c.sector(board_code, args.date, "Ispandas=0")
        raw_members = list(getattr(data, "Data", []) or [])
        raw_codes = raw_members[::2]
        normalized_codes = [_normalize_choice_code(value) for value in raw_codes]
        valid_codes = [code for code in normalized_codes if code]
        unique_codes = sorted(set(valid_codes))
        duplicate_count = len(valid_codes) - len(unique_codes)
        unmatched_codes = sorted(code for code in unique_codes if code not in stock_master)
        matched_codes = sorted(code for code in unique_codes if code in stock_master)
        all_observations.extend(unique_codes)
        rows.append(
            {
                "board_code": board_code,
                "board_name": record.get("board_name", ""),
                "kind": record.get("kind", ""),
                "error_code": data.ErrorCode,
                "error_message": data.ErrorMsg,
                "raw_member_count": len(raw_members) // 2,
                "valid_code_count": len(valid_codes),
                "unique_code_count": len(unique_codes),
                "duplicate_code_count": duplicate_count,
                "matched_code_count": len(matched_codes),
                "unmatched_code_count": len(unmatched_codes),
                "unmatched_codes": unmatched_codes,
            }
        )
    unique_observed = sorted(set(all_observations))
    excluded_non_a_share = [code for code in unique_observed if not _is_project_a_share_code(code)]
    scoped_observed = [code for code in unique_observed if _is_project_a_share_code(code)]
    matched_observed = [code for code in scoped_observed if code in stock_master]
    unmatched_observed = [code for code in scoped_observed if code not in stock_master]
    quote_status: dict[str, str] = {}
    quote_probe: dict[str, dict[str, object]] = {}
    if args.probe_candidates and unmatched_observed:
        for stock_code in unmatched_observed:
            choice_code = _choice_security_code(stock_code)
            data = c.csd(choice_code, "CLOSE", args.date, args.date, "Ispandas=0")
            observed = _has_non_null_value(getattr(data, "Data", None))
            quote_status[stock_code] = "observed" if observed else "no_observation"
            quote_probe[stock_code] = {
                "choice_code": choice_code,
                "error_code": data.ErrorCode,
                "error_message": data.ErrorMsg,
                "observed": observed,
            }
    else:
        quote_status = {code: "not_probed" for code in unmatched_observed}
    unmatched_details = [
        {
            "stock_code": code,
            "classification": _classify_unmatched_code(code, stock_master, quote_status[code]),
            "quote_status": quote_status[code],
            "quote_probe": quote_probe.get(code),
        }
        for code in unmatched_observed
    ]
    classification_counts = Counter(item["classification"] for item in unmatched_details)
    effective_unmatched_count = sum(
        count
        for classification, count in classification_counts.items()
        if classification in {"local_master_gap", "unverified_unmatched"}
    )
    effective_matched_count = len(scoped_observed) - effective_unmatched_count
    mapping_quality_status = "passed" if effective_unmatched_count == 0 else "partial"
    result["rows"] = rows
    result["summary"] = {
        "request_count": len(rows),
        "success_count": sum(row["error_code"] == 0 for row in rows),
        "non_empty_count": sum(row["unique_code_count"] > 0 for row in rows),
        "unique_choice_stock_code_count": len(unique_observed),
        "excluded_non_a_share_code_count": len(excluded_non_a_share),
        "excluded_non_a_share_codes": excluded_non_a_share,
        "scoped_a_share_code_count": len(scoped_observed),
        "matched_stock_code_count": len(matched_observed),
        "unmatched_stock_code_count": len(unmatched_observed),
        "mapping_rate": round(len(matched_observed) / len(scoped_observed), 6) if scoped_observed else 0.0,
        "effective_matched_stock_code_count": effective_matched_count,
        "effective_unmatched_stock_code_count": effective_unmatched_count,
        "effective_mapping_rate": round(
            effective_matched_count / len(scoped_observed), 6
        ) if scoped_observed else 0.0,
        "mapping_quality_status": mapping_quality_status,
        "mapping_quality_note": (
            "All unmatched codes are explicitly excluded from the current project universe."
            if mapping_quality_status == "passed"
            else "At least one unmatched code has a current quote or has not been verified."
        ),
        "unmatched_stock_codes": unmatched_observed,
        "unmatched_code_classifications": dict(classification_counts),
        "automatic_master_supplement_candidates": [
            item["stock_code"]
            for item in unmatched_details
            if item["classification"] == "local_master_gap"
        ],
        "manual_review_codes": [
            item["stock_code"]
            for item in unmatched_details
            if item["classification"] != "local_master_gap"
        ],
        "error_codes": dict(Counter(str(row["error_code"]) for row in rows if row["error_code"] != 0)),
    }
    result["unmatched_code_details"] = unmatched_details
    result["quality"] = {
        "mapping_status": mapping_quality_status,
        "source_coverage_status": "passed" if not result["summary"]["error_codes"] else "partial",
        "overall_status": (
            "passed"
            if mapping_quality_status == "passed" and not result["summary"]["error_codes"]
            else "partial"
        ),
        "source_coverage_note": (
            "No Choice sector requests returned an error."
            if not result["summary"]["error_codes"]
            else "Some Choice sector requests returned no data or errors; mapping exclusions do not repair source coverage."
        ),
    }
    c.stop()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["summary"]["error_codes"] == {} else 3


if __name__ == "__main__":
    raise SystemExit(main())
