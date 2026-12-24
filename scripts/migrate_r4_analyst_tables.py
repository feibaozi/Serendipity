"""Idempotent migration script for Wave 2 Package R4 analyst tables.

Performs 100% backward-compatible schema evolution on ``serendipity_app.sqlite``:
1. Adds optional ``thesis_json TEXT`` column to ``user_research_note_v1`` if missing.
2. Creates ``user_catalyst_event_v1`` and ``idx_user_catalyst_event_date`` if missing.
3. Verifies ``PRAGMA quick_check == ok`` and prints a structured JSON receipt.

Safety guardrails:
- Never executes DROP TABLE or destructive DDL.
- Refuses to modify the formal D-drive ``serendipity_app.sqlite`` unless
  ``--confirm-formal-write`` is explicitly passed.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any

FORMAL_APP_DB_RESOLVED = Path(r"D:\数据\SerendipityDATAbase\serendipity_app.sqlite").resolve()


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(str(r[1]) == column for r in rows)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


def migrate_r4_app_db(db_path: str | Path) -> dict[str, Any]:
    target = Path(db_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=30.0)
    actions: list[str] = []
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        if not _table_exists(conn, "user_research_note_v1"):
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_research_note_v1 (
                    subject_type TEXT NOT NULL CHECK(subject_type IN ('domain','chain_node','standard_object','stock','research_event')),
                    subject_key TEXT NOT NULL,
                    note_markdown TEXT NOT NULL DEFAULT '',
                    thesis_json TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (subject_type, subject_key)
                )
                """
            )
            actions.append("created:user_research_note_v1")
        elif not _column_exists(conn, "user_research_note_v1", "thesis_json"):
            conn.execute("ALTER TABLE user_research_note_v1 ADD COLUMN thesis_json TEXT")
            actions.append("added_column:user_research_note_v1.thesis_json")
        else:
            actions.append("noop:user_research_note_v1.thesis_json_exists")

        had_catalyst = _table_exists(conn, "user_catalyst_event_v1")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_catalyst_event_v1 (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_date TEXT NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL CHECK(category IN ('custom','conference','survey','product','policy','other')),
                symbol TEXT,
                domain_id TEXT,
                importance TEXT NOT NULL DEFAULT 'normal' CHECK(importance IN ('high','normal','low')),
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_user_catalyst_event_date
                ON user_catalyst_event_v1(event_date ASC, event_id ASC)
            """
        )
        actions.append("noop:user_catalyst_event_v1_exists" if had_catalyst else "created:user_catalyst_event_v1")
        conn.commit()

        qc_rows = [str(r[0]) for r in conn.execute("PRAGMA quick_check").fetchall()]
        quick_check = "ok" if qc_rows == ["ok"] else "; ".join(qc_rows)
        note_count = int(conn.execute("SELECT COUNT(*) FROM user_research_note_v1").fetchone()[0])
        catalyst_count = int(conn.execute("SELECT COUNT(*) FROM user_catalyst_event_v1").fetchone()[0])
    finally:
        conn.close()

    return {
        "ok": quick_check == "ok",
        "app_db": str(target),
        "actions": actions,
        "quick_check": quick_check,
        "user_research_note_v1_rows": note_count,
        "user_catalyst_event_v1_rows": catalyst_count,
        "llm_calls": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Idempotent R4 analyst tables migration")
    parser.add_argument(
        "--app-db",
        default=os.environ.get("SERENDIPITY_APP_DB", ""),
        help="Path to serendipity_app.sqlite (defaults to SERENDIPITY_APP_DB)",
    )
    parser.add_argument(
        "--confirm-formal-write",
        action="store_true",
        help="Required explicit authorization flag before modifying formal D-drive serendipity_app.sqlite",
    )
    args = parser.parse_args(argv)
    if not args.app_db:
        print(json.dumps({"ok": False, "error": "Missing --app-db or SERENDIPITY_APP_DB"}, ensure_ascii=False))
        return 2

    target = Path(args.app_db).resolve()
    if target == FORMAL_APP_DB_RESOLVED and not args.confirm_formal_write:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "Refusing to write formal D-drive serendipity_app.sqlite without --confirm-formal-write",
                    "app_db": str(target),
                },
                ensure_ascii=False,
            )
        )
        return 3

    receipt = migrate_r4_app_db(target)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if receipt["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
