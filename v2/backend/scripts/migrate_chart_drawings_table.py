"""Idempotent migration script for ``user_chart_drawing_v1`` (SOP Package V1).

Safety & Red Lines:
- Supports ``--db-path`` for isolated testing / verification copies under ``_tmp/``.
- NEVER writes to the formal D-drive ``serendipity_app.sqlite`` unless
  ``--confirm-formal-write`` is explicitly passed after user authorization.
- NEVER runs ``DROP TABLE`` or alters existing tables (``CREATE TABLE IF NOT EXISTS`` only).
- Verifies and prints ``PRAGMA quick_check`` before and after migration.
- Zero LLM calls (``llm_calls=0``).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any

# Allow running directly as `python scripts/migrate_chart_drawings_table.py`
_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.db.connection import get_v2_db_path  # noqa: E402

USER_CHART_DRAWING_DDL = """
CREATE TABLE IF NOT EXISTS user_chart_drawing_v1 (
    drawing_id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    period TEXT NOT NULL DEFAULT '1d',
    drawing_type TEXT NOT NULL CHECK(drawing_type IN ('hline','trendline','price_note')),
    label TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#f59e0b',
    line_style TEXT NOT NULL DEFAULT 'solid' CHECK(line_style IN ('solid','dashed','dotted')),
    points_json TEXT NOT NULL,
    visible INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

USER_CHART_DRAWING_INDEX_DDL = """
CREATE INDEX IF NOT EXISTS idx_user_chart_drawing_symbol_period
    ON user_chart_drawing_v1(symbol, period, drawing_id ASC);
"""


def _quick_check(conn: sqlite3.Connection) -> str:
    row = conn.execute("PRAGMA quick_check").fetchone()
    return str(row[0]) if row else "unknown"


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def migrate_chart_drawings_table(db_path: str | Path) -> dict[str, Any]:
    """Idempotently ensure ``user_chart_drawing_v1`` exists in the target SQLite DB."""
    target = Path(db_path).resolve()
    if not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(target), timeout=30.0)
    try:
        before_qc = _quick_check(conn)
        if before_qc != "ok":
            raise RuntimeError(f"Pre-migration PRAGMA quick_check failed: {before_qc}")
        existed_before = _table_exists(conn, "user_chart_drawing_v1")

        conn.execute(USER_CHART_DRAWING_DDL)
        conn.execute(USER_CHART_DRAWING_INDEX_DDL)
        conn.commit()

        existed_after = _table_exists(conn, "user_chart_drawing_v1")
        row_count = int(conn.execute("SELECT COUNT(*) FROM user_chart_drawing_v1").fetchone()[0])
        after_qc = _quick_check(conn)
        if after_qc != "ok":
            raise RuntimeError(f"Post-migration PRAGMA quick_check failed: {after_qc}")
    finally:
        conn.close()

    return {
        "status": "succeeded",
        "db_path": str(target),
        "table_name": "user_chart_drawing_v1",
        "existed_before": existed_before,
        "existed_after": existed_after,
        "quick_check_before": before_qc,
        "quick_check_after": after_qc,
        "row_count": row_count,
        "llm_calls": 0,
    }


def _default_formal_app_db() -> Path:
    env_app = (os.environ.get("SERENDIPITY_APP_DB") or "").strip()
    if env_app:
        return Path(env_app).resolve()
    d_formal = Path("D:/数据/SerendipityDATAbase/serendipity_app.sqlite").resolve()
    if d_formal.parent.exists():
        return d_formal
    return get_v2_db_path().resolve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently migrate user_chart_drawing_v1 into serendipity_app.sqlite."
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Target SQLite path (use isolated copy under _tmp/ for testing).",
    )
    parser.add_argument(
        "--confirm-formal-write",
        action="store_true",
        help="Explicit safety gate required when targeting the formal D-drive database.",
    )
    args = parser.parse_args(argv)

    formal_app = _default_formal_app_db()
    target = Path(args.db_path).resolve() if args.db_path else formal_app

    if target == formal_app and not args.confirm_formal_write:
        print(
            "BLOCKED: Targeting formal serendipity_app.sqlite without --confirm-formal-write. "
            "Pass --db-path <isolated_copy> for verification, or --confirm-formal-write after user authorization.",
            file=sys.stderr,
        )
        return 2

    receipt = migrate_chart_drawings_table(target)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
