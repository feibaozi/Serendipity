"""Small, repeatable maintenance repairs for legacy runtime data."""

from __future__ import annotations

import json
import re
from typing import Any

from db.connection import get_conn
from core.stock.stock_resolver import resolve_a_share_name
from core.stock.stock_basic import (
    backfill_stock_names_from_stock_basic,
    bootstrap_stock_basic_from_local,
    ensure_stock_basic_schema,
    stock_basic_name_map,
)

_STOCK_NAME_TABLES = [
    "stock_daily",
    "stock_five_dim_score",
    "financial_data",
    "stock_candidate_pool",
    "user_watchlist",
]


def _table_exists(conn: Any, table: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


def _column_names(conn: Any, table: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _is_a_share_code(value: Any) -> bool:
    return bool(re.fullmatch(r"\d{6}", str(value or "").strip()))


def _clean_stock_name(stock_code: str, stock_name: Any) -> str:
    name = str(stock_name or "").strip()
    if not name or name == stock_code or _is_a_share_code(name):
        return ""
    return name


def ensure_legacy_source_quality(conn: Any | None = None) -> dict[str, Any]:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        result = {
            "theme_hot_score_rows": 0,
            "market_snapshot_source_rows": 0,
            "market_snapshot_tier_rows": 0,
            "market_snapshot_quality_rows": 0,
            "market_snapshot_flags_rows": 0,
        }
        if _table_exists(conn, "theme_hot_score"):
            columns = _column_names(conn, "theme_hot_score")
            if "source_quality" not in columns:
                conn.execute("ALTER TABLE theme_hot_score ADD COLUMN source_quality VARCHAR(80)")
            before = conn.total_changes
            conn.execute("UPDATE theme_hot_score SET source_quality='legacy_unknown' WHERE COALESCE(source_quality, '')=''")
            result["theme_hot_score_rows"] = conn.total_changes - before

        if _table_exists(conn, "market_snapshot"):
            columns = _column_names(conn, "market_snapshot")
            column_ddls = {
                "source": "ALTER TABLE market_snapshot ADD COLUMN source VARCHAR(50)",
                "source_tier": "ALTER TABLE market_snapshot ADD COLUMN source_tier VARCHAR(40)",
                "quality_status": "ALTER TABLE market_snapshot ADD COLUMN quality_status VARCHAR(20)",
                "quality_flags": "ALTER TABLE market_snapshot ADD COLUMN quality_flags TEXT",
            }
            for column, ddl in column_ddls.items():
                if column not in columns:
                    conn.execute(ddl)
            before = conn.total_changes
            conn.execute("UPDATE market_snapshot SET source='legacy_unknown' WHERE COALESCE(source, '')=''")
            result["market_snapshot_source_rows"] = conn.total_changes - before
            before = conn.total_changes
            conn.execute("UPDATE market_snapshot SET source_tier='legacy_unknown' WHERE COALESCE(source_tier, '')=''")
            result["market_snapshot_tier_rows"] = conn.total_changes - before
            before = conn.total_changes
            conn.execute("UPDATE market_snapshot SET quality_status='warning' WHERE COALESCE(quality_status, '')=''")
            result["market_snapshot_quality_rows"] = conn.total_changes - before
            before = conn.total_changes
            conn.execute(
                "UPDATE market_snapshot SET quality_flags=? WHERE COALESCE(quality_flags, '')=''",
                (json.dumps(["legacy_unattributed_market_snapshot"]),),
            )
            result["market_snapshot_flags_rows"] = conn.total_changes - before
        conn.commit()
        result["status"] = "success"
        return result
    finally:
        if own_conn:
            conn.close()


def build_stock_name_map(conn: Any | None = None) -> dict[str, str]:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        ensure_stock_basic_schema(conn)
        mapping: dict[str, str] = stock_basic_name_map(conn)
        for table in _STOCK_NAME_TABLES:
            if not _table_exists(conn, table):
                continue
            columns = _column_names(conn, table)
            if not {"stock_code", "stock_name"}.issubset(columns):
                continue
            for row in conn.execute(
                f"SELECT stock_code, stock_name FROM {table} WHERE COALESCE(stock_code, '')<>'' AND COALESCE(stock_name, '')<>''"
            ).fetchall():
                code = str(row[0] or "").strip()
                name = _clean_stock_name(code, row[1])
                if _is_a_share_code(code) and name:
                    mapping.setdefault(code, name)
        codes: set[str] = set(mapping)
        for table in _STOCK_NAME_TABLES:
            if not _table_exists(conn, table):
                continue
            columns = _column_names(conn, table)
            if "stock_code" not in columns:
                continue
            for row in conn.execute(f"SELECT DISTINCT stock_code FROM {table} WHERE COALESCE(stock_code, '')<>''").fetchall():
                code = str(row[0] or "").strip()
                if _is_a_share_code(code):
                    codes.add(code)
        for code in sorted(codes):
            if code in mapping:
                continue
            resolved = _clean_stock_name(code, resolve_a_share_name(code))
            if resolved:
                mapping[code] = resolved
        return mapping
    finally:
        if own_conn:
            conn.close()


def backfill_missing_stock_names(conn: Any | None = None) -> dict[str, Any]:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        name_map = build_stock_name_map(conn)
        result: dict[str, Any] = {"status": "success", "resolved_codes": len(name_map), "tables": {}}
        for table in _STOCK_NAME_TABLES:
            if not _table_exists(conn, table):
                continue
            columns = _column_names(conn, table)
            if not {"stock_code", "stock_name"}.issubset(columns):
                continue
            updated = 0
            for code, name in name_map.items():
                before = conn.total_changes
                conn.execute(
                    f"UPDATE {table} SET stock_name=? WHERE stock_code=? AND COALESCE(stock_name, '')=''",
                    (name, code),
                )
                updated += conn.total_changes - before
            result["tables"][table] = updated
        conn.commit()
        result["rows_updated"] = sum(int(value or 0) for value in result["tables"].values())
        return result
    finally:
        if own_conn:
            conn.close()


def run_data_maintenance_repairs(conn: Any | None = None) -> dict[str, Any]:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        source_result = ensure_legacy_source_quality(conn)
        stock_basic_result = bootstrap_stock_basic_from_local(conn)
        stock_basic_backfill_result = backfill_stock_names_from_stock_basic(conn)
        stock_name_result = backfill_missing_stock_names(conn)
        return {
            "status": "success",
            "source_quality": source_result,
            "stock_basic": stock_basic_result,
            "stock_basic_backfill": stock_basic_backfill_result,
            "stock_names": stock_name_result,
        }
    finally:
        if own_conn:
            conn.close()
