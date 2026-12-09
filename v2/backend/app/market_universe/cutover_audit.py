"""Read-only audit for the Choice sector-source cutover.

The audit separates legacy references that are still needed for historical
review from explicit legacy compatibility branches. It never changes the
database and never decides to delete a table. Audit/browser references block
schema removal, while explicit legacy business references block current-fact
cleanup.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any


LEGACY_TABLE_POLICIES: dict[str, dict[str, Any]] = {
    "sector_daily_v2": {
        "role": "legacy_fact",
        "cleanup_scope": "all_rows",
        "protected_sources": (),
    },
    "sector_registry_v2": {
        "role": "legacy_catalog",
        "cleanup_scope": "all_rows",
        "protected_sources": (),
    },
    "sector_membership_v2": {
        "role": "legacy_membership_container",
        "cleanup_scope": "source_scoped",
        "protected_sources": ("derived/historical_membership_exact_name_v1",),
    },
    "sector_alias_v2": {
        "role": "legacy_alias",
        "cleanup_scope": "source_scoped",
        "protected_sources": (),
    },
    "sector_membership_bulk_job_v2": {
        "role": "legacy_import_job",
        "cleanup_scope": "source_scoped",
        "protected_sources": (),
    },
    "sector_membership_bulk_item_v2": {
        "role": "legacy_import_job_item",
        "cleanup_scope": "derived_from_parent_job",
        "protected_sources": (),
    },
    "sector_daily_system_v2": {
        "role": "legacy_derived_view",
        "cleanup_scope": "all_rows",
        "protected_sources": (),
    },
}

LEGACY_TABLES = tuple(LEGACY_TABLE_POLICIES)

LEGACY_SOURCE_IDS = (
    "tushare/index_member_all",
    "tushare/ths_index",
    "tushare/ths_member",
    "tushare/ths_daily",
    "reviewed/historical_industry_snapshot",
)

AUDIT_ONLY_PATHS = (
    "api/data_browser.py",
    "api/data_history.py",
    "api/market_universe.py",
    "data_history/",
    "data_sources/",
    "db/connection.py",
    "market_universe/",
)

EXPLICIT_LEGACY_PATHS = (
    "market_discovery/",
    "scheduler/runs.py",
)

_TOKENS = (*LEGACY_TABLES, *LEGACY_SOURCE_IDS)
_TOKEN_PATTERNS = {
    token: re.compile(rf"(?<![A-Za-z0-9_]){re.escape(token)}(?![A-Za-z0-9_])")
    for token in _TOKENS
}


def _relative_path(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _path_class(relative_path: str) -> str:
    if any(relative_path == item or relative_path.startswith(item) for item in AUDIT_ONLY_PATHS):
        return "audit_only"
    if any(relative_path == item or relative_path.startswith(item) for item in EXPLICIT_LEGACY_PATHS):
        return "explicit_legacy"
    return "critical"


def scan_legacy_references(app_root: Path) -> dict[str, Any]:
    """Scan Python source references without importing or executing modules."""

    hits: list[dict[str, Any]] = []
    for path in sorted(app_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        relative_path = _relative_path(path, app_root)
        path_class = _path_class(relative_path)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        for line_number, line in enumerate(lines, start=1):
            for token in _TOKENS:
                if _TOKEN_PATTERNS[token].search(line):
                    hits.append(
                        {
                            "path": relative_path,
                            "line": line_number,
                            "token": token,
                            "class": path_class,
                            "text": line.strip()[:240],
                        }
                    )
    return {
        "tokens": list(_TOKENS),
        "hits": hits,
        "audit_only_hits": [item for item in hits if item["class"] == "audit_only"],
        "explicit_legacy_hits": [item for item in hits if item["class"] == "explicit_legacy"],
        "critical_hits": [item for item in hits if item["class"] == "critical"],
    }


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _source_counts(conn: sqlite3.Connection, table: str, columns: set[str]) -> list[dict[str, Any]]:
    if "source_id" not in columns:
        return []
    return [
        {"source_id": row[0], "row_count": int(row[1])}
        for row in conn.execute(
            f"SELECT source_id, COUNT(*) FROM {table} GROUP BY source_id ORDER BY source_id"
        ).fetchall()
    ]


def _count_by_sources(conn: sqlite3.Connection, table: str, sources: tuple[str, ...]) -> int:
    if not sources:
        return 0
    placeholders = ",".join("?" for _ in sources)
    return int(
        conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE source_id IN ({placeholders})",
            sources,
        ).fetchone()[0]
    )


def inspect_legacy_tables(conn: sqlite3.Connection, db_path: Path) -> dict[str, Any]:
    """Return row/date/source metadata for tables under cleanup review.

    This is deliberately read-only. ``deletable_row_count`` only identifies
    current legacy facts covered by the cleanup script; it never authorizes a
    write by itself. Historical evidence is counted separately so it cannot be
    mistaken for an obsolete current-source row.
    """

    tables: list[dict[str, Any]] = []
    for table in LEGACY_TABLES:
        exists = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
        )
        policy = LEGACY_TABLE_POLICIES[table]
        item: dict[str, Any] = {"table": table, "exists": exists, **policy}
        if exists:
            columns = _table_columns(conn, table)
            date_column = next(
                (
                    column
                    for column in ("trade_date", "as_of_date", "snapshot_date", "fetched_at")
                    if column in columns
                ),
                None,
            )
            item["row_count"] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            item["source_counts"] = _source_counts(conn, table, columns)
            protected_sources = tuple(policy["protected_sources"])
            item["protected_row_count"] = _count_by_sources(conn, table, protected_sources)
            item["deletable_row_count"] = max(
                0, int(item["row_count"]) - int(item["protected_row_count"])
            )
            item["foreign_keys"] = [
                {
                    "id": row[0],
                    "seq": row[1],
                    "table": row[2],
                    "from": row[3],
                    "to": row[4],
                    "on_update": row[5],
                    "on_delete": row[6],
                    "match": row[7],
                }
                for row in conn.execute(f"PRAGMA foreign_key_list({table})").fetchall()
            ]
            item["date_column"] = date_column
            if date_column:
                bounds = conn.execute(
                    f"SELECT MIN(CAST({date_column} AS TEXT)), MAX(CAST({date_column} AS TEXT)) FROM {table}"
                ).fetchone()
                item["min_date"] = bounds[0]
                item["max_date"] = bounds[1]
            else:
                item["min_date"] = None
                item["max_date"] = None
            item["columns"] = sorted(columns)
        else:
            item.update(
                {
                    "row_count": 0,
                    "source_counts": [],
                    "protected_row_count": 0,
                    "deletable_row_count": 0,
                    "foreign_keys": [],
                    "date_column": None,
                    "min_date": None,
                    "max_date": None,
                    "columns": [],
                }
            )
        tables.append(item)
    return {
        "database": str(db_path),
        "database_bytes": db_path.stat().st_size if db_path.exists() else 0,
        "tables": tables,
        "deletable_row_count": sum(int(item.get("deletable_row_count") or 0) for item in tables),
        "protected_row_count": sum(int(item.get("protected_row_count") or 0) for item in tables),
    }


def build_cutover_audit(app_root: Path, db_path: Path) -> dict[str, Any]:
    references = scan_legacy_references(app_root)
    db_inventory: dict[str, Any]
    if db_path.exists():
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        try:
            conn.execute("PRAGMA query_only=ON")
            db_inventory = inspect_legacy_tables(conn, db_path)
        finally:
            conn.close()
    else:
        db_inventory = {"database": str(db_path), "database_bytes": 0, "tables": [], "missing": True}

    if db_inventory.get("missing"):
        status = "blocked"
        blocked_reasons = ["database_missing"]
    elif references["critical_hits"]:
        status = "blocked"
        blocked_reasons = ["critical_legacy_code_reference"]
    elif references["explicit_legacy_hits"]:
        status = "review_required"
        blocked_reasons = ["explicit_legacy_code_reference"]
    else:
        status = "passed"
        blocked_reasons = []
    schema_drop_blockers = []
    if references["audit_only_hits"]:
        schema_drop_blockers.append("audit_or_browser_paths_still_reference_legacy_objects")
    if int(db_inventory.get("protected_row_count") or 0):
        schema_drop_blockers.append("historical_evidence_rows_are_protected")
    return {
        "audit_version": "choice_sector_cutover_audit_v2",
        "read_only": True,
        "status": status,
        "physical_cleanup_allowed": status == "passed",
        "physical_cleanup_scope": "legacy_current_facts_only",
        "blocked_reasons": blocked_reasons,
        "schema_drop_allowed": status == "passed" and not schema_drop_blockers,
        "schema_drop_blockers": schema_drop_blockers,
        "default_sector_source_id": "choice/sector",
        "policy": {
            "audit_only_paths": list(AUDIT_ONLY_PATHS),
            "explicit_legacy_paths": list(EXPLICIT_LEGACY_PATHS),
            "critical_rule": "a legacy reference outside the two allowlists blocks cleanup",
            "review_rule": "explicit legacy references block current-fact cleanup; audit/browser references do not block deleting obsolete rows",
            "cleanup_rule": "physical deletion requires status=passed and a separate explicit operation",
            "schema_rule": "dropping legacy tables requires schema_drop_allowed; current cleanup keeps empty table schemas",
        },
        "references": references,
        "database": db_inventory,
    }
