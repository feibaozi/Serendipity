"""数据库连接管理"""

import os
import sqlite3
from pathlib import Path


def get_db_path() -> str:
    """获取数据库文件路径"""
    base = Path(__file__).parent.parent / "data_cache" / "sqlite"
    base.mkdir(parents=True, exist_ok=True)
    return str(base / "serendipity.db")


def get_conn() -> sqlite3.Connection:
    """获取数据库连接（WAL模式，Row工厂）"""
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """初始化数据库——执行完整的 schema.sql"""
    conn = get_conn()
    schema_path = Path(__file__).parent / "schema.sql"
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")
    schema_sql = schema_path.read_text(encoding="utf-8")
    conn.executescript(schema_sql)
    conn.commit()
    conn.close()
    run_migrations()


def run_migrations():
    """执行未跑的迁移脚本"""
    conn = get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS migration_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            migration_name VARCHAR(100) UNIQUE NOT NULL,
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()

    migrations_dir = Path(__file__).parent / "migrations"
    if migrations_dir.exists():
        applied = {row['migration_name'] for row in conn.execute("SELECT migration_name FROM migration_history")}
        for sql_file in sorted(migrations_dir.glob("*.sql")):
            if sql_file.name not in applied:
                sql = sql_file.read_text(encoding="utf-8")
                try:
                    conn.executescript(sql)
                except sqlite3.OperationalError as exc:
                    if "duplicate column name" not in str(exc).lower():
                        raise
                conn.execute("INSERT INTO migration_history (migration_name) VALUES (?)", (sql_file.name,))
                conn.commit()
    conn.close()
