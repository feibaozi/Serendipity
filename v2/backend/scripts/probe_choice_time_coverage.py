"""Read-only Choice time-coverage probe for sectors and a small stock sample."""

from __future__ import annotations

import argparse
import json
import os
import site
import sys
import tempfile
from pathlib import Path


DEFAULT_SECTOR_CODES = [
    "001017",     # ST
    "004001",     # 农林牧渔
    "004014001",  # 半导体
    "007068",     # 光伏概念
    "007164",     # 小金属概念
    "007205",     # 国产芯片
    "007291",     # MLCC
    "007500",     # 液冷服务器
]
DEFAULT_SECTOR_DATES = [
    "2024-09-02", "2024-10-08", "2024-11-01", "2024-12-02",
    "2025-01-02", "2025-02-05", "2025-03-03", "2025-04-01",
    "2025-05-06", "2025-06-03", "2025-07-01", "2025-08-01",
    "2025-09-01", "2025-10-09", "2025-11-03", "2025-12-01",
    "2026-01-05", "2026-02-02", "2026-03-02", "2026-04-01",
    "2026-05-06", "2026-06-01", "2026-07-01", "2026-08-03",
    "2026-09-01",
]
DEFAULT_STOCK_CODES = [
    "000001.SZ",
    "600519.SH",
    "300750.SZ",
    "688981.SH",
    "002594.SZ",
]
DAILY_INDICATORS = ["open", "close", "volume", "amount"]
DAILY_OPTIONS = "RowIndex=1,period=1,adjustflag=1,curtype=1,pricetype=1,year=2016,Ispandas=0"


def _install_sdk_path(sdk_root: Path) -> None:
    if not sdk_root.is_dir() or not (sdk_root / "EmQuantAPI.py").is_file():
        raise SystemExit(f"Choice Quant API python3 directory is invalid: {sdk_root}")
    temp_root = Path(tempfile.mkdtemp(prefix="choice_quantapi_coverage_"))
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


def _usable(value: object) -> bool:
    if value is None or value == "":
        return False
    try:
        return float(value) != 0
    except (TypeError, ValueError):
        return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Choice time coverage probe")
    parser.add_argument(
        "--sdk-root",
        default=os.getenv("CHOICE_QUANTAPI_PYTHON3", ""),
        help="Path to the extracted SDK python3 directory",
    )
    parser.add_argument("--start", default="2024-09-01")
    parser.add_argument("--end", default="2026-09-07")
    parser.add_argument("--sector-code", action="append", dest="sector_codes", default=[])
    parser.add_argument("--sector-date", action="append", dest="sector_dates", default=[])
    parser.add_argument("--stock-code", action="append", dest="stock_codes", default=[])
    parser.add_argument("--skip-sectors", action="store_true")
    parser.add_argument("--skip-stocks", action="store_true")
    args = parser.parse_args()

    if not args.sdk_root:
        raise SystemExit("Set --sdk-root or CHOICE_QUANTAPI_PYTHON3 first.")
    sector_codes = args.sector_codes or DEFAULT_SECTOR_CODES
    sector_dates = args.sector_dates or DEFAULT_SECTOR_DATES
    stock_codes = args.stock_codes or DEFAULT_STOCK_CODES
    _install_sdk_path(Path(args.sdk_root).expanduser().resolve())

    from EmQuantAPI import c

    result: dict[str, object] = {
        "start": args.start,
        "end": args.end,
        "sector_codes": sector_codes,
        "sector_dates": sector_dates,
        "stock_codes": stock_codes,
        "read_only": True,
        "database_write": False,
    }
    login = c.start(_login_options())
    result["login"] = {"error_code": login.ErrorCode, "error_message": login.ErrorMsg}
    if login.ErrorCode != 0:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2

    sector_rows: list[dict[str, object]] = []
    stock_rows: list[dict[str, object]] = []
    try:
        if not args.skip_sectors:
            for board_code in sector_codes:
                for trade_date in sector_dates:
                    data = c.sector(board_code, trade_date, "Ispandas=0")
                    raw_members = list(getattr(data, "Data", []) or [])
                    sector_rows.append(
                        {
                            "board_code": board_code,
                            "trade_date": trade_date,
                            "error_code": data.ErrorCode,
                            "error_message": data.ErrorMsg,
                            "member_count": len(raw_members) // 2,
                        }
                    )

        if not args.skip_stocks:
            for stock_code in stock_codes:
                data = c.csd(
                    stock_code,
                    ",".join(DAILY_INDICATORS),
                    args.start,
                    args.end,
                    DAILY_OPTIONS,
                )
                dates = list(getattr(data, "Dates", []) or [])
                values_by_code = getattr(data, "Data", {}) or {}
                values = values_by_code.get(stock_code, []) if isinstance(values_by_code, dict) else []
                indicator_rows: dict[str, dict[str, int]] = {}
                for index, indicator in enumerate(DAILY_INDICATORS):
                    values_for_indicator = values[index] if index < len(values) else []
                    usable_count = sum(_usable(value) for value in values_for_indicator)
                    indicator_rows[indicator] = {
                        "returned_count": len(values_for_indicator),
                        "usable_count": usable_count,
                        "missing_or_zero_count": max(0, len(dates) - usable_count),
                        "missing_or_zero_dates": [
                            dates[position]
                            for position, value in enumerate(values_for_indicator)
                            if not _usable(value)
                        ],
                    }
                stock_rows.append(
                    {
                        "stock_code": stock_code,
                        "error_code": data.ErrorCode,
                        "error_message": data.ErrorMsg,
                        "returned_date_count": len(dates),
                        "first_date": dates[0] if dates else None,
                        "last_date": dates[-1] if dates else None,
                        "indicators": indicator_rows,
                    }
                )
    finally:
        c.stop()

    result["sector_results"] = sector_rows
    result["stock_results"] = stock_rows
    result["summary"] = {
        "sector_request_count": len(sector_rows),
        "sector_success_count": sum(row["error_code"] == 0 for row in sector_rows),
        "sector_non_empty_count": sum(row["member_count"] > 0 for row in sector_rows),
        "stock_request_count": len(stock_rows),
        "stock_success_count": sum(row["error_code"] == 0 for row in stock_rows),
        "stock_full_return_count": sum(
            row["returned_date_count"] > 0 and all(
                item["missing_or_zero_count"] == 0
                for item in row["indicators"].values()
            )
            for row in stock_rows
        ),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
