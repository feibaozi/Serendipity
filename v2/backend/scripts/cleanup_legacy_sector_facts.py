"""Safely remove obsolete THS/SW sector facts after the Choice cutover.

The command deletes only the old current-sector fact rows.  It deliberately
keeps the table schemas, audit rows, anomaly snapshots, and the Shenwan
historical interval table because the latter is still used by the backtest
industry attribution path.

Dry-run is the default.  Writing requires both ``--execute`` and the explicit
``--confirm-legacy-sector-cleanup`` flag.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

# Allow the script to be run directly from ``v2/backend`` as well as with
# ``python -m scripts.cleanup_legacy_sector_facts``.
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.connection import get_v2_db_path
from app.market_universe.choice_sector_import import EXPECTED_CHOICE_SECTOR_COUNT
from app.market_universe.cutover_audit import build_cutover_audit
from app.market_universe.sector_source_contract import (
    CHOICE_SECTOR_SOURCE_ID,
    THS_DAILY_SOURCE_ID,
    THS_INDEX_SOURCE_ID,
    THS_MEMBER_SOURCE_ID,
)


OLD_TABLES = (
    "sector_daily_v2",
    "sector_registry_v2",
    "sector_membership_v2",
)
PROTECTED_TABLES = (
    "choice_sector_registry_v2",
    "choice_sector_membership_v2",
    "choice_sector_observation_v2",
    "sector_membership_interval_v2",
    "sector_anomaly_snapshot_v2",
    "stock_daily_v2",
    "stock_financial_v2",
    "stock_moneyflow_daily_v2",
    "stock_master_history_v2",
    "trade_calendar_v2",
)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
    )


def _count(conn: sqlite3.Connection, table: str, where: str = "", params: tuple[Any, ...] = ()) -> int:
    if not _table_exists(conn, table):
        return 0
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}{where}", params).fetchone()[0])


def _source_values(conn: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    if not _table_exists(conn, table):
        return []
    columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if "source_id" not in columns:
        return []
    return [
        dict(row)
        for row in conn.execute(
            f"SELECT source_id, COUNT(*) AS row_count FROM {table} "
            "GROUP BY source_id ORDER BY source_id"
        ).fetchall()
    ]


def _protected_counts(conn: sqlite3.Connection) -> dict[str, int]:
    counts = {table: _count(conn, table) for table in PROTECTED_TABLES}
    counts["sector_daily_canonical_v2_choice"] = _count(
        conn,
        "sector_daily_canonical_v2",
        " WHERE member_source_id=?",
        (CHOICE_SECTOR_SOURCE_ID,),
    )
    return counts


def _validate_source_shape(conn: sqlite3.Connection) -> list[str]:
    errors: list[str] = []
    expected_sources = {
        "sector_daily_v2": {THS_DAILY_SOURCE_ID},
        "sector_registry_v2": {THS_INDEX_SOURCE_ID, THS_MEMBER_SOURCE_ID},
        "sector_membership_v2": {THS_MEMBER_SOURCE_ID, "derived/historical_membership_exact_name_v1"},
        "sector_alias_v2": {THS_INDEX_SOURCE_ID, THS_MEMBER_SOURCE_ID},
        "sector_membership_bulk_job_v2": {THS_MEMBER_SOURCE_ID},
    }
    for table, allowed in expected_sources.items():
        values = _source_values(conn, table)
        unknown = sorted(
            str(row.get("source_id") or "")
            for row in values
            if str(row.get("source_id") or "") not in allowed
        )
        if unknown:
            errors.append(f"{table} contains unexpected source ids: {', '.join(unknown)}")
    return errors


def build_cleanup_report(
    *,
    conn: sqlite3.Connection,
    db_path: Path,
    app_root: Path,
) -> dict[str, Any]:
    audit = build_cutover_audit(app_root, db_path)
    errors: list[str] = []
    if audit.get("status") != "passed":
        errors.append(f"Choice cutover audit status is {audit.get('status')}")
    errors.extend(_validate_source_shape(conn))

    choice_registry_count = _count(
        conn,
        "choice_sector_registry_v2",
        " WHERE source_id=?",
        (CHOICE_SECTOR_SOURCE_ID,),
    )
    choice_membership_count = _count(
        conn,
        "choice_sector_membership_v2",
        " WHERE source_id=?",
        (CHOICE_SECTOR_SOURCE_ID,),
    )
    choice_observation_count = _count(conn, "choice_sector_observation_v2")
    canonical_choice_count = _count(
        conn,
        "sector_daily_canonical_v2",
        " WHERE member_source_id=?",
        (CHOICE_SECTOR_SOURCE_ID,),
    )
    if choice_registry_count != EXPECTED_CHOICE_SECTOR_COUNT:
        errors.append(
            f"Choice registry must contain {EXPECTED_CHOICE_SECTOR_COUNT} rows, "
            f"found {choice_registry_count}"
        )
    if choice_membership_count <= 0:
        errors.append("Choice membership facts are empty")
    if choice_observation_count <= 0:
        errors.append("Choice observation ledger is empty")
    if canonical_choice_count <= 0:
        errors.append("Choice canonical sector facts are empty")

    old_rows = {
        "sector_daily_v2": _count(conn, "sector_daily_v2"),
        "sector_registry_v2": _count(conn, "sector_registry_v2"),
        "sector_membership_v2_ths": _count(
            conn,
            "sector_membership_v2",
            " WHERE source_id=?",
            (THS_MEMBER_SOURCE_ID,),
        ),
    }
    old_rows["sector_alias_v2"] = _count(
        conn,
        "sector_alias_v2",
        " WHERE source_id IN (?, ?)",
        (THS_INDEX_SOURCE_ID, THS_MEMBER_SOURCE_ID),
    )
    old_rows["sector_daily_canonical_v2"] = _count(
        conn,
        "sector_daily_canonical_v2",
        " WHERE member_source_id=?",
        (THS_MEMBER_SOURCE_ID,),
    )
    old_rows["sector_membership_bulk_job_v2"] = _count(
        conn,
        "sector_membership_bulk_job_v2",
        " WHERE source_id=?",
        (THS_MEMBER_SOURCE_ID,),
    )
    old_rows["sector_membership_bulk_item_v2"] = (
        int(
            conn.execute(
                "SELECT COUNT(*) FROM sector_membership_bulk_item_v2 i "
                "WHERE EXISTS (SELECT 1 FROM sector_membership_bulk_job_v2 j "
                "WHERE j.job_id=i.job_id AND j.source_id=?)",
                (THS_MEMBER_SOURCE_ID,),
            ).fetchone()[0]
        )
        if _table_exists(conn, "sector_membership_bulk_item_v2")
        else 0
    )
    return {
        "status": "ready" if not errors else "blocked",
        "errors": errors,
        "audit_status": audit.get("status"),
        "expected_choice_registry_count": EXPECTED_CHOICE_SECTOR_COUNT,
        "choice_counts": {
            "registry": choice_registry_count,
            "membership": choice_membership_count,
            "observation": choice_observation_count,
            "canonical": canonical_choice_count,
        },
        "deletion_candidates": old_rows,
        "protected_counts": _protected_counts(conn),
        "preserved_objects": {
            "sector_membership_interval_v2": "历史行业区间证据，Choice 回测已使用 Choice 区间；旧申万区间仍保留，待全链路来源审计完成后再处理",
            "sector_anomaly_snapshot_v2": "当前异动快照，证据已指向 Choice canonical",
            "sector_source_audit_v2": "来源审计证据",
            "table_schemas": "保留空表结构，避免数据浏览和历史接口因表不存在而崩溃",
        },
    }


def execute_cleanup(
    *,
    db_path: Path,
    app_root: Path,
    confirm: bool,
) -> dict[str, Any]:
    if not confirm:
        raise ValueError("writing requires --confirm-legacy-sector-cleanup")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        report = build_cleanup_report(conn=conn, db_path=db_path, app_root=app_root)
        if report["status"] != "ready":
            return {**report, "write_status": "blocked"}
        before_protected = dict(report["protected_counts"])
        conn.execute("BEGIN IMMEDIATE")
        deleted: dict[str, int] = {}

        statements = {
            "sector_daily_v2": "DELETE FROM sector_daily_v2",
            "sector_registry_v2": "DELETE FROM sector_registry_v2",
            "sector_membership_v2_ths": (
                "DELETE FROM sector_membership_v2 WHERE source_id=?"
            ),
            "sector_alias_v2_ths": (
                "DELETE FROM sector_alias_v2 WHERE source_id IN (?, ?)"
            ),
            "sector_daily_canonical_v2_ths": (
                "DELETE FROM sector_daily_canonical_v2 WHERE member_source_id=?"
            ),
            "sector_membership_bulk_item_v2": (
                "DELETE FROM sector_membership_bulk_item_v2 WHERE job_id IN "
                "(SELECT job_id FROM sector_membership_bulk_job_v2 WHERE source_id=?)"
            ),
            "sector_membership_bulk_job_v2": (
                "DELETE FROM sector_membership_bulk_job_v2 WHERE source_id=?"
            ),
        }
        params = {
            "sector_daily_v2": (),
            "sector_registry_v2": (),
            "sector_membership_v2_ths": (THS_MEMBER_SOURCE_ID,),
            "sector_alias_v2_ths": (THS_INDEX_SOURCE_ID, THS_MEMBER_SOURCE_ID),
            "sector_daily_canonical_v2_ths": (THS_MEMBER_SOURCE_ID,),
            "sector_membership_bulk_item_v2": (THS_MEMBER_SOURCE_ID,),
            "sector_membership_bulk_job_v2": (THS_MEMBER_SOURCE_ID,),
        }
        for key, statement in statements.items():
            cursor = conn.execute(statement, params[key])
            deleted[key] = max(0, int(cursor.rowcount))

        after_protected = _protected_counts(conn)
        if after_protected != before_protected:
            conn.rollback()
            return {
                **report,
                "write_status": "rolled_back",
                "deleted": deleted,
                "error": "protected row counts changed inside cleanup transaction",
            }
        conn.commit()
        return {
            **report,
            "write_status": "succeeded",
            "deleted": deleted,
            "protected_counts_after": after_protected,
            "remaining_old_sources": {
                table: _source_values(conn, table)
                for table in ("sector_daily_v2", "sector_registry_v2", "sector_alias_v2", "sector_membership_bulk_job_v2")
            },
        }
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="write cleanup changes")
    parser.add_argument(
        "--confirm-legacy-sector-cleanup",
        action="store_true",
        help="explicitly confirm deletion of old THS/SW fact rows",
    )
    args = parser.parse_args()
    db_path = get_v2_db_path()
    app_root = Path(__file__).resolve().parents[1] / "app"
    if args.execute:
        result = execute_cleanup(
            db_path=db_path,
            app_root=app_root,
            confirm=args.confirm_legacy_sector_cleanup,
        )
    else:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            result = build_cleanup_report(conn=conn, db_path=db_path, app_root=app_root)
            result["write_status"] = "dry_run"
        finally:
            conn.close()
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("status") == "ready" and result.get("write_status") != "blocked" else 1


if __name__ == "__main__":
    raise SystemExit(main())
