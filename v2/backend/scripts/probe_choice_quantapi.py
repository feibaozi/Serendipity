"""Run a read-only Choice Quant API sector probe.

The official SDK is distributed separately by Choice and is intentionally not
vendored into the application. Point ``--sdk-root`` at its ``python3`` folder
or set ``CHOICE_QUANTAPI_PYTHON3``. This script never writes the V2 database.
"""

from __future__ import annotations

import argparse
import json
import os
import site
import sys
import tempfile
from pathlib import Path


def _install_sdk_path(sdk_root: Path) -> None:
    if not sdk_root.is_dir() or not (sdk_root / "EmQuantAPI.py").is_file():
        raise SystemExit(f"Choice Quant API python3 directory is invalid: {sdk_root}")

    # The official SDK resolves its DLL through an EmQuantAPI.pth file under a
    # directory whose path ends exactly in ``site-packages``.
    temp_root = Path(tempfile.mkdtemp(prefix="choice_quantapi_"))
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Choice Quant API sector probe")
    parser.add_argument(
        "--sdk-root",
        default=os.getenv("CHOICE_QUANTAPI_PYTHON3", ""),
        help="Path to the extracted SDK python3 directory",
    )
    parser.add_argument("--pukey", default="001004", help="Choice system sector code")
    parser.add_argument(
        "--dates",
        nargs="+",
        default=["2024-09-02", "2025-05-13", "2026-08-28", "2026-09-07"],
    )
    args = parser.parse_args()

    if not args.sdk_root:
        raise SystemExit("Set --sdk-root or CHOICE_QUANTAPI_PYTHON3 first.")
    _install_sdk_path(Path(args.sdk_root).expanduser().resolve())

    from EmQuantAPI import c

    result: dict[str, object] = {
        "sdk_root": str(Path(args.sdk_root).expanduser().resolve()),
        "pukey": args.pukey,
        "dates": args.dates,
        "read_only": True,
    }
    login = c.start(_login_options())
    result["login"] = {"error_code": login.ErrorCode, "error_message": login.ErrorMsg}
    if login.ErrorCode != 0:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2

    rows: list[dict[str, object]] = []
    try:
        for trade_date in args.dates:
            data = c.sector(args.pukey, trade_date, "Ispandas=0")
            raw_members = list(getattr(data, "Data", []) or [])
            # Choice returns [code, name, code, name, ...] for sector().
            members = [
                {"code": raw_members[index], "name": raw_members[index + 1]}
                for index in range(0, len(raw_members) - 1, 2)
            ]
            rows.append(
                {
                    "trade_date": trade_date,
                    "error_code": data.ErrorCode,
                    "error_message": data.ErrorMsg,
                    "raw_value_count": len(raw_members),
                    "member_count": len(members),
                    "member_head": members[:5],
                }
            )
    finally:
        c.stop()

    result["sector_results"] = rows
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if all(row["error_code"] == 0 for row in rows) else 3


if __name__ == "__main__":
    raise SystemExit(main())
