"""Generate a read-only Choice cutover and legacy-table cleanup report."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.market_universe.cutover_audit import build_cutover_audit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=None, help="SQLite database path")
    parser.add_argument("--app-root", type=Path, default=None, help="Backend app source root")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON report path")
    args = parser.parse_args()

    backend_root = BACKEND_ROOT
    app_root = args.app_root or backend_root / "app"
    if args.db is None:
        from app.db.connection import get_v2_db_path

        db_path = get_v2_db_path()
    else:
        db_path = args.db.resolve()
    report = build_cutover_audit(app_root.resolve(), db_path)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["status"] != "blocked" else 2


if __name__ == "__main__":
    raise SystemExit(main())
