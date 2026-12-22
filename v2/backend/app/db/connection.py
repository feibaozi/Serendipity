from __future__ import annotations

import sqlite3
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


def get_project_root() -> Path:
    return Path(__file__).resolve().parents[4]


def get_market_db_path(configured_only: bool = False) -> Path | None:
    """Unified QDC market & reference SQLite path (env SERENDIPITY_MARKET_DB)."""
    configured = (os.environ.get("SERENDIPITY_MARKET_DB") or "").strip()
    if configured_only and not configured:
        return None
    return Path(configured or "D:/数据/SerendipityDATAbase/qdc_market.sqlite").resolve()


def get_v2_db_path() -> Path:
    configured = (os.environ.get("SERENDIPITY_APP_DB") or "").strip()
    if configured:
        return Path(configured).resolve()
    data_dir = get_project_root() / "data"
    return data_dir / "serendipity_v2.db"


def get_conn() -> sqlite3.Connection:
    path = get_v2_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
    )


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    if not table_exists(conn, table):
        return
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for column, definition in columns.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


_THEME_SCORE_SCOPE_UNIQUE_COLUMNS = (
    "domain_id",
    "theme_id",
    "score_version",
    "snapshot_date",
    "universe_snapshot_id",
)


def _unique_index_columns(conn: sqlite3.Connection, table: str) -> list[tuple[str, ...]]:
    indexes: list[tuple[str, ...]] = []
    for index in conn.execute(f"PRAGMA index_list({table})").fetchall():
        if not bool(index[2]):
            continue
        index_name = str(index[1])
        columns = tuple(
            str(row[2])
            for row in conn.execute(f"PRAGMA index_info({index_name})").fetchall()
            if row[2] is not None
        )
        indexes.append(columns)
    return indexes


def _migrate_theme_score_scope_unique(conn: sqlite3.Connection) -> None:
    """Rebuild the legacy theme snapshot table with universe-scoped uniqueness.

    SQLite cannot alter a UNIQUE constraint in place. The rebuild is additive: it
    preserves every existing row, whose newly-added scope defaults to missing.
    """
    table = "theme_score_snapshot_v2"
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone():
        return
    if _THEME_SCORE_SCOPE_UNIQUE_COLUMNS in _unique_index_columns(conn, table):
        return

    migration_table = f"{table}__scope_migration"
    conn.execute(f"DROP TABLE IF EXISTS {migration_table}")
    conn.execute(
        f"""
        CREATE TABLE {migration_table} (
            snapshot_id TEXT PRIMARY KEY,
            domain_id TEXT NOT NULL,
            theme_id TEXT NOT NULL,
            theme_name TEXT,
            score_type TEXT NOT NULL DEFAULT 'theme_mainline',
            score_version TEXT NOT NULL,
            score_schema_version TEXT NOT NULL DEFAULT 'score_v2_protocol_v1',
            universe_snapshot_id TEXT,
            scope_status TEXT NOT NULL DEFAULT 'scope_missing',
            snapshot_date TEXT NOT NULL,
            as_of TEXT NOT NULL,
            total_score REAL NOT NULL,
            rating TEXT,
            score_json TEXT NOT NULL DEFAULT '{{}}',
            source_quality_json TEXT NOT NULL DEFAULT '{{}}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(domain_id, theme_id, score_version, snapshot_date, universe_snapshot_id)
        )
        """
    )
    columns = (
        "snapshot_id, domain_id, theme_id, theme_name, score_type, score_version, "
        "score_schema_version, universe_snapshot_id, scope_status, snapshot_date, as_of, "
        "total_score, rating, score_json, source_quality_json, created_at, updated_at"
    )
    conn.execute(
        f"INSERT INTO {migration_table} ({columns}) SELECT {columns} FROM {table}"
    )
    conn.execute(f"DROP TABLE {table}")
    conn.execute(f"ALTER TABLE {migration_table} RENAME TO {table}")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_theme_score_snapshot_theme_date "
        "ON theme_score_snapshot_v2(domain_id, theme_id, snapshot_date DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_theme_score_snapshot_version_date "
        "ON theme_score_snapshot_v2(score_version, snapshot_date DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_theme_score_snapshot_universe_scope "
        "ON theme_score_snapshot_v2(universe_snapshot_id, snapshot_date DESC)"
    )


def _parse_news_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    return parsed.astimezone(timezone.utc)


def _backfill_news_intake_state(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT 1 FROM news_intake_state_v2 LIMIT 1").fetchone():
        return
    news_rows = conn.execute(
        "SELECT news_id, source_id, fetched_at, raw_hash FROM news_policy_raw_v2"
    ).fetchall()
    if not news_rows:
        return

    archive_times: dict[str, datetime] = {}
    for row in conn.execute(
        "SELECT news_id, archived_at FROM news_archive_index_v2 WHERE archive_status='archived'"
    ).fetchall():
        news_id = str(row[0])
        archived_at = _parse_news_timestamp(row[1])
        if news_id not in archive_times or archived_at < archive_times[news_id]:
            archive_times[news_id] = archived_at

    local_zone = ZoneInfo("Asia/Shanghai")
    first_seen_rows = []
    for row in news_rows:
        news_id = str(row[0])
        first_seen = archive_times.get(news_id) or _parse_news_timestamp(row[2])
        first_seen_rows.append(
            (
                news_id,
                str(row[1]),
                first_seen.astimezone(local_zone).isoformat(timespec="seconds"),
                row[3],
            )
        )
    conn.executemany(
        """
        INSERT OR IGNORE INTO news_intake_state_v2
            (news_id, source_id, first_seen_at, lifecycle_status, content_hash)
        VALUES (?, ?, ?, 'active', ?)
        """,
        first_seen_rows,
    )


def _should_load_legacy_schema(include_legacy: bool | None) -> bool:
    if include_legacy is not None:
        return bool(include_legacy)
    for key in ("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "SERENDIPITY_INCLUDE_LEGACY_SCHEMA"):
        if (os.environ.get(key) or "").strip().lower() in {"1", "true"}:
            return True
    return False


def init_db(*, include_legacy: bool | None = None) -> None:
    db_dir = get_project_root() / "v2" / "db"
    core_schema_path = db_dir / "schema_app_core.sql"
    legacy_schema_path = db_dir / "schema_legacy_compat.sql"
    if not core_schema_path.exists():
        raise FileNotFoundError(f"V2 core schema not found: {core_schema_path}")
    load_legacy = _should_load_legacy_schema(include_legacy)
    if load_legacy and not legacy_schema_path.exists():
        raise FileNotFoundError(f"V2 legacy compat schema not found: {legacy_schema_path}")
    conn = get_conn()
    try:
        # Existing local databases may be opened before schema files create indexes
        # that reference newly-added columns. Add compatibility columns first;
        # PRAGMA table_info is a no-op when a table does not exist yet.
        _ensure_columns(
            conn,
            "stock_basic_v2",
            {
                "delist_date": "TEXT",
            },
        )
        _ensure_columns(
            conn,
            "historical_data_job_v2",
            {
                "batch_size": "INTEGER NOT NULL DEFAULT 20",
                "max_retries": "INTEGER NOT NULL DEFAULT 1",
                "total_count": "INTEGER NOT NULL DEFAULT 0",
                "processed_count": "INTEGER NOT NULL DEFAULT 0",
                "success_count": "INTEGER NOT NULL DEFAULT 0",
                "failed_count": "INTEGER NOT NULL DEFAULT 0",
                "rows_written": "INTEGER NOT NULL DEFAULT 0",
                "universe_snapshot_id": "TEXT",
                "job_context_json": "TEXT NOT NULL DEFAULT '{}'",
            },
        )
        _ensure_columns(
            conn,
            "market_universe_snapshot_v2",
            {
                "state_quality_status": "TEXT NOT NULL DEFAULT 'unverified'",
                "state_observed_count": "INTEGER NOT NULL DEFAULT 0",
                "state_missing_count": "INTEGER NOT NULL DEFAULT 0",
                "state_degraded_count": "INTEGER NOT NULL DEFAULT 0",
            },
        )
        _ensure_columns(
            conn,
            "research_event_v2",
            {
                "universe_snapshot_id": "TEXT",
                "scope_status": "TEXT NOT NULL DEFAULT 'scope_missing'",
            },
        )
        _ensure_columns(
            conn,
            "research_basket_v2",
            {
                "universe_snapshot_id": "TEXT",
            },
        )
        _ensure_columns(
            conn,
            "research_basket_return_v2",
            {
                "universe_snapshot_id": "TEXT",
            },
        )
        _ensure_columns(
            conn,
            "theme_score_snapshot_v2",
            {
                "universe_snapshot_id": "TEXT",
                "scope_status": "TEXT NOT NULL DEFAULT 'scope_missing'",
            },
        )
        _ensure_columns(
            conn,
            "score_evidence_link_v2",
            {
                "universe_snapshot_id": "TEXT",
                "scope_status": "TEXT NOT NULL DEFAULT 'scope_missing'",
            },
        )
        _ensure_columns(
            conn,
            "market_universe_member_v2",
            {
                "state_quality_status": "TEXT NOT NULL DEFAULT 'unverified'",
                "canonical_name": "TEXT",
            },
        )
        _ensure_columns(
            conn,
            "backtest_run_v2",
            {
                "entry_policy": "TEXT NOT NULL DEFAULT 'first_valid_open'",
                "weight_policy": "TEXT NOT NULL DEFAULT 'equal_weight_fixed_target'",
                "valuation_policy": "TEXT NOT NULL DEFAULT 'carry_forward_last_close'",
                "resume_execution_policy": "TEXT NOT NULL DEFAULT 'resume_open'",
                "end_date_policy": "TEXT NOT NULL DEFAULT 'mark_unrealized_if_unavailable'",
                "settlement_policy": "TEXT NOT NULL DEFAULT 'none'",
                "max_settlement_days": "INTEGER NOT NULL DEFAULT 20",
                "pricing_mode": "TEXT NOT NULL DEFAULT 'raw'",
                "cost_model": "TEXT NOT NULL DEFAULT 'zero'",
                "execution_constraint_model": "TEXT NOT NULL DEFAULT 'valuation_only'",
            },
        )
        _ensure_columns(
            conn,
            "backtest_position_v2",
            {
                "entry_price": "REAL",
                "exit_price": "REAL",
                "actual_entry_date": "TEXT",
                "actual_exit_date": "TEXT",
                "entry_valuation_method": "TEXT NOT NULL DEFAULT 'actual_open'",
                "exit_valuation_method": "TEXT NOT NULL DEFAULT 'actual_close'",
                "is_stale_mark": "INTEGER NOT NULL DEFAULT 0",
                "is_realizable": "INTEGER NOT NULL DEFAULT 1",
            },
        )
        _ensure_columns(
            conn,
            "sector_source_audit_v2",
            {
                "adapter_id": "TEXT NOT NULL DEFAULT ''",
                "capabilities_json": "TEXT NOT NULL DEFAULT '{}'",
            },
        )
        _ensure_columns(
            conn,
            "market_context_source_probe_job_v2",
            {
                "active_candidate_id": "TEXT",
                "active_candidate_label": "TEXT",
            },
        )
        for table in ("stock_daily_v2", "sector_daily_v2", "market_breadth_daily_v2"):
            _ensure_columns(
                conn,
                table,
                {
                    "baseline_id": "TEXT",
                    "source_probe_job_id": "TEXT",
                },
            )
        _ensure_columns(conn, "sector_daily_v2", {"volume": "REAL"})
        conn.executescript(core_schema_path.read_text(encoding="utf-8"))
        if load_legacy:
            conn.executescript(legacy_schema_path.read_text(encoding="utf-8"))
        _backfill_news_intake_state(conn)
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sector_source_audit_v2'"
        ).fetchone():
            conn.execute(
                """
                UPDATE sector_source_audit_v2
                SET adapter_id = CASE
                    WHEN source_id LIKE 'akshare_eastmoney/%' THEN 'akshare_eastmoney'
                    WHEN source_id LIKE 'tushare/%' THEN source_id
                    ELSE source_id
                END
                WHERE adapter_id IS NULL OR TRIM(adapter_id) = ''
                """
            )
        _migrate_theme_score_scope_unique(conn)
        conn.commit()
    finally:
        conn.close()
