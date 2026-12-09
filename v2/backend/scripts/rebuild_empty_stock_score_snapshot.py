"""One-time A2 empty-table replacement. No data migration or application startup."""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


TABLE = "stock_score_snapshot_v2"


def rebuild(db: Path, schema: Path) -> dict:
    conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=rw", uri=True, timeout=5)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        objects = conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
        tables = [row[1] for row in objects if row[0] == "table" and not row[1].startswith("sqlite_")]
        counts = {name: conn.execute('SELECT count(*) FROM "' + name.replace('"', '""') + '"').fetchone()[0] for name in tables}
        if counts.get(TABLE) != 0:
            raise ValueError("stock score table must exist and be empty")
        if conn.execute("SELECT count(*) FROM score_evidence_link_v2 WHERE score_table='stock_score_v2'").fetchone()[0]:
            raise ValueError("stock score evidence links must be empty")
        for name in tables:
            if any(row[2] == TABLE for row in conn.execute(f'PRAGMA foreign_key_list("{name}")')):
                raise ValueError(f"incoming foreign key: {name}")
        if any(row[0] in {"view", "trigger"} and TABLE in (row[3] or "") for row in objects):
            raise ValueError("dependent view or trigger exists")
        if "scheduler_runtime_v2" in tables and conn.execute("SELECT count(*) FROM scheduler_runtime_v2 WHERE enabled=1").fetchone()[0]:
            raise ValueError("scheduler must be disabled")
        if "pipeline_run_v2" in tables and conn.execute("SELECT count(*) FROM pipeline_run_v2 WHERE status IN ('queued','running')").fetchone()[0]:
            raise ValueError("pipeline tasks must be stopped")
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("pre-existing foreign key violations")
        start = schema.read_text(encoding="utf-8").index(f"CREATE TABLE IF NOT EXISTS {TABLE} (")
        text = schema.read_text(encoding="utf-8")[start:]
        text = text[:text.index("CREATE TABLE IF NOT EXISTS trade_signal_snapshot_v2")]
        protected_schema = [row for row in objects if row[2] != TABLE]
        def authorize(action, arg1, arg2, database, trigger):
            if action in {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE}:
                return sqlite3.SQLITE_OK if arg1 in {TABLE, "sqlite_master"} else sqlite3.SQLITE_DENY
            if action in {sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_CREATE_TABLE} and arg1 != TABLE:
                return sqlite3.SQLITE_DENY
            if action in {sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_DROP_INDEX} and arg2 != TABLE:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        conn.set_authorizer(authorize)
        conn.execute(f"DROP TABLE {TABLE}")
        statement = ""
        for line in text.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                conn.execute(statement)
                statement = ""
        after = conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
        if [row for row in after if row[2] != TABLE] != protected_schema:
            raise ValueError("protected schema changed")
        after_counts = {name: conn.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for name in tables}
        if counts != after_counts or conn.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("row counts or foreign keys changed")
        if conn.total_changes:
            raise ValueError("unexpected DML occurred")
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({TABLE})")]
        if not {"score_kind", "analysis_cutoff", "domain_id", "chain_node_id", "config_hash"} <= set(columns):
            raise ValueError("new context schema missing")
        conn.commit()
        return {"completed_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(), "table": TABLE,
                "status": "passed", "columns": columns, "before_counts": counts, "after_counts": after_counts,
                "table_count": len(tables), "dml_changes": conn.total_changes,
                "protected_schema_unchanged": True, "foreign_key_violations": 0,
                "vault_accessed": False, "source_or_model_calls": 0, "backup_created": False}
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", required=True)
    args = parser.parse_args()
    result = rebuild(args.db, args.schema)
    args.receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if not key.endswith("counts")}, ensure_ascii=False))
