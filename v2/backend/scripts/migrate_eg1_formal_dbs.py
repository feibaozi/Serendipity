"""Idempotent EG1 Migration Script for Formal D-Drive SQLite Databases (Package E0–E7).

Safety & Red Lines:
- NEVER runs against formal D-drive databases unless `--confirm-formal-write` is explicitly passed.
- NEVER writes to `D:\\数据\\QDCData` or `qdc_market.sqlite` (strictly read-only).
- NEVER runs `DROP TABLE` or alters existing user tables (`CREATE TABLE IF NOT EXISTS` only).
- Verifies `PRAGMA quick_check == 'ok'` on every touched SQLite database before exiting.

What this script does when approved (`EG1`):
1. `serendipity_app.sqlite`: idempotently ensures `user_research_note_v1` and
   `user_external_signal_link_v1` (plus indexes) exist, leaving all existing rows untouched.
2. `market_cockpit.sqlite`: idempotently ensures `market_macro_erp_panel` exists and
   synchronizes macro ERP / cross-market rate spreads from read-only `D:\\数据\\QDCData`.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any

import duckdb

# Allow running directly as `python scripts/migrate_eg1_formal_dbs.py`
_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.db.connection import get_v2_db_path  # noqa: E402
from app.market_cockpit.macro_erp import sync_macro_erp_panel  # noqa: E402
from app.market_cockpit.store import (  # noqa: E402
    connect_cockpit_rw,
    default_cockpit_db_path,
    ensure_cockpit_schema,
)
from app.platform_data.sync_engine import default_qdc_root  # noqa: E402
from app.research_notes.service import ensure_research_notes_tables  # noqa: E402


def _quick_check(conn: sqlite3.Connection) -> str:
    row = conn.execute("PRAGMA quick_check").fetchone()
    return str(row[0]) if row else "unknown"


def run_eg1_migration(
    *,
    app_db_path: Path,
    cockpit_db_path: Path,
    qdc_root: Path,
    sync_macro_erp: bool = True,
    since_date: str = "2016-01-01",
) -> dict[str, Any]:
    """Execute idempotent EG1 DDL & optional macro ERP panel sync against specified paths."""
    app_path = Path(app_db_path).resolve()
    cockpit_path = Path(cockpit_db_path).resolve()
    qdc = Path(qdc_root).resolve()

    if not app_path.parent.exists():
        app_path.parent.mkdir(parents=True, exist_ok=True)
    if not cockpit_path.parent.exists():
        cockpit_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. serendipity_app.sqlite: additive CREATE TABLE IF NOT EXISTS for E0/E6 personal tables
    app_conn = sqlite3.connect(str(app_path), timeout=30.0)
    app_conn.row_factory = sqlite3.Row
    try:
        ensure_research_notes_tables(app_conn)
        app_conn.commit()
        note_cnt = int(app_conn.execute("SELECT COUNT(*) FROM user_research_note_v1").fetchone()[0])
        sig_cnt = int(app_conn.execute("SELECT COUNT(*) FROM user_external_signal_link_v1").fetchone()[0])
        app_qc = _quick_check(app_conn)
        if app_qc != "ok":
            raise RuntimeError(f"serendipity_app.sqlite quick_check failed: {app_qc}")
    finally:
        app_conn.close()

    # 2. market_cockpit.sqlite: additive CREATE TABLE IF NOT EXISTS + optional E1 macro ERP sync
    cockpit_conn = connect_cockpit_rw(cockpit_path)
    macro_sync_res: dict[str, Any] = {"status": "skipped"}
    try:
        ensure_cockpit_schema(cockpit_conn)
        if sync_macro_erp:
            dcon = duckdb.connect()
            try:
                macro_sync_res = sync_macro_erp_panel(dcon, cockpit_conn, qdc, since_date=since_date)
            finally:
                dcon.close()
        erp_cnt = int(cockpit_conn.execute("SELECT COUNT(*) FROM market_macro_erp_panel").fetchone()[0])
        cockpit_qc = _quick_check(cockpit_conn)
        if cockpit_qc != "ok":
            raise RuntimeError(f"market_cockpit.sqlite quick_check failed: {cockpit_qc}")
    finally:
        cockpit_conn.close()

    return {
        "status": "succeeded",
        "app_db": {
            "path": str(app_path),
            "quick_check": app_qc,
            "user_research_note_v1_rows": note_cnt,
            "user_external_signal_link_v1_rows": sig_cnt,
        },
        "cockpit_db": {
            "path": str(cockpit_path),
            "quick_check": cockpit_qc,
            "market_macro_erp_panel_rows": erp_cnt,
            "macro_sync": macro_sync_res,
        },
        "llm_calls": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Idempotent EG1 formal DB migration (Package E0–E7).")
    parser.add_argument("--app-db", type=str, default=None, help="Override serendipity_app.sqlite path (for isolated tests).")
    parser.add_argument("--cockpit-db", type=str, default=None, help="Override market_cockpit.sqlite path (for isolated tests).")
    parser.add_argument("--qdc-root", type=str, default=None, help="Override read-only QDCData root.")
    parser.add_argument("--since-date", type=str, default="2016-01-01", help="Start date for macro ERP panel sync.")
    parser.add_argument("--skip-macro-erp-sync", action="store_true", help="Only create tables without syncing macro ERP rows.")
    parser.add_argument(
        "--confirm-formal-write",
        action="store_true",
        help="Required safety gate when targeting the formal D-drive databases.",
    )
    args = parser.parse_args(argv)

    configured_app = Path(os.environ["SERENDIPITY_APP_DB"]).resolve() if os.environ.get("SERENDIPITY_APP_DB", "").strip() else Path("D:/数据/SerendipityDATAbase/serendipity_app.sqlite").resolve()
    default_app = configured_app if configured_app.parent.exists() else get_v2_db_path().resolve()
    default_cockpit = default_cockpit_db_path().resolve()
    target_app = Path(args.app_db).resolve() if args.app_db else default_app
    target_cockpit = Path(args.cockpit_db).resolve() if args.cockpit_db else default_cockpit
    qdc_root = Path(args.qdc_root).resolve() if args.qdc_root else default_qdc_root()

    touches_formal = (target_app == default_app) or (target_cockpit == default_cockpit)
    if touches_formal and not args.confirm_formal_write:
        print(
            "BLOCKED: Targeting formal D-drive database without --confirm-formal-write. "
            "Pass --app-db / --cockpit-db for isolated testing, or --confirm-formal-write after EG1 user approval.",
            file=sys.stderr,
        )
        return 2

    receipt = run_eg1_migration(
        app_db_path=target_app,
        cockpit_db_path=target_cockpit,
        qdc_root=qdc_root,
        sync_macro_erp=not args.skip_macro_erp_sync,
        since_date=args.since_date,
    )
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
