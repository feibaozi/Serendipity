"""Scheduler projections must not initialize schema or repair stored state."""
import sqlite3
from app.db import connection


def read_rows(table: str, sql: str, parameters=()):
    path = connection.get_v2_db_path()
    if not path.exists():
        return []
    conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA query_only=ON')
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            return []
        return conn.execute(sql, parameters).fetchall()
    finally:
        conn.close()
