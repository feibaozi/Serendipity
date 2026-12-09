"""Sector universe persistence and matching helpers."""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd


JUNK_SECTOR_KEYWORDS = (
    "\u6628\u65e5", "\u4eca\u65e5", "\u8fd1\u671f", "\u6700\u8fd1", "\u767e\u65e5", "\u5386\u53f2\u65b0\u9ad8",
    "\u70ed\u80a1", "\u70b8\u677f", "\u9996\u677f", "\u8fde\u677f", "\u591a\u677f", "ST\u80a1",
    "\u6743\u91cd\u80a1", "\u57fa\u91d1\u91cd\u4ed3", "\u4ef7\u503c\u80a1", "\u7ea2\u5229\u80a1", "B\u80a1",
)


def normalize_sector_name(value: Any) -> str:
    return str(value or "").strip()


def is_actionable_sector_name(value: Any) -> bool:
    name = normalize_sector_name(value)
    if not name:
        return False
    return not any(keyword in name for keyword in JUNK_SECTOR_KEYWORDS)


def ensure_sector_universe_schema(conn: Any) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sector_universe (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sector_code VARCHAR(40) NOT NULL,
            sector_name VARCHAR(100) NOT NULL,
            canonical_name VARCHAR(100),
            sector_type VARCHAR(30) DEFAULT 'concept',
            source VARCHAR(50) DEFAULT '',
            is_active INTEGER DEFAULT 1,
            first_seen_date DATE,
            last_seen_date DATE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(sector_code, sector_type, source)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sector_universe_name ON sector_universe(sector_name)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sector_universe_active ON sector_universe(is_active, sector_type)")


def upsert_sector_universe_rows(conn: Any, rows: list[dict[str, Any]], *, seen_date: str | None = None) -> int:
    ensure_sector_universe_schema(conn)
    ds = str(seen_date or date.today().isoformat())[:10]
    written = 0
    for row in rows:
        sector_name = normalize_sector_name(row.get("sector_name"))
        if not is_actionable_sector_name(sector_name):
            continue
        sector_code = normalize_sector_name(row.get("sector_code")) or sector_name
        sector_type = normalize_sector_name(row.get("sector_type")) or "concept"
        source = normalize_sector_name(row.get("source")) or "unknown"
        canonical_name = normalize_sector_name(row.get("canonical_name")) or sector_name
        before = conn.total_changes
        conn.execute(
            """INSERT INTO sector_universe
               (sector_code, sector_name, canonical_name, sector_type, source, is_active, first_seen_date, last_seen_date, updated_at)
               VALUES (?,?,?,?,?,?,?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(sector_code, sector_type, source) DO UPDATE SET
                   sector_name=excluded.sector_name,
                   canonical_name=excluded.canonical_name,
                   is_active=1,
                   last_seen_date=excluded.last_seen_date,
                   updated_at=CURRENT_TIMESTAMP""",
            (sector_code, sector_name, canonical_name, sector_type, source, 1, ds, ds),
        )
        written += max(0, conn.total_changes - before)
    return written


def upsert_sector_universe_from_dataframe(conn: Any, df: pd.DataFrame, *, seen_date: str | None = None, source: str | None = None) -> int:
    if df is None or df.empty:
        return 0
    records: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        item = row.to_dict()
        if source and not item.get("source"):
            item["source"] = source
        records.append(item)
    return upsert_sector_universe_rows(conn, records, seen_date=seen_date)


def upsert_sector_universe_from_alias_config(conn: Any, *, seen_date: str | None = None) -> int:
    from core.theme.sector_aliases import load_theme_sector_alias_records

    rows: list[dict[str, Any]] = []
    for record in load_theme_sector_alias_records():
        domain_id = normalize_sector_name(record.get("domain_id"))
        for alias in record.get("sector_aliases") or []:
            sector_name = normalize_sector_name(alias)
            if not sector_name:
                continue
            rows.append({
                "sector_code": f"alias:{domain_id}:{sector_name}",
                "sector_name": sector_name,
                "canonical_name": sector_name,
                "sector_type": "theme_alias",
                "source": "theme_sector_aliases",
            })
    return upsert_sector_universe_rows(conn, rows, seen_date=seen_date)


def list_sector_universe_names(conn: Any) -> set[str]:
    if not _table_exists(conn, "sector_universe"):
        return set()
    rows = conn.execute("SELECT DISTINCT sector_name FROM sector_universe WHERE is_active=1").fetchall()
    return {normalize_sector_name(row[0]) for row in rows if normalize_sector_name(row[0])}


def sector_universe_summary(conn: Any) -> dict[str, Any]:
    if not _table_exists(conn, "sector_universe"):
        return {"sector_universe_count": 0, "sector_universe_latest_date": "", "sector_universe_sources": ""}
    row = conn.execute(
        "SELECT COUNT(*) AS count, MAX(last_seen_date) AS latest_date FROM sector_universe WHERE is_active=1"
    ).fetchone()
    sources = conn.execute(
        "SELECT source, COUNT(*) AS count FROM sector_universe WHERE is_active=1 GROUP BY source ORDER BY count DESC, source ASC LIMIT 5"
    ).fetchall()
    return {
        "sector_universe_count": int(row[0] or 0) if row else 0,
        "sector_universe_latest_date": str(row[1] or "")[:10] if row else "",
        "sector_universe_sources": ", ".join(f"{source}:{count}" for source, count in sources),
    }


def _table_exists(conn: Any, table: str) -> bool:
    try:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        return row is not None
    except Exception:
        return False
