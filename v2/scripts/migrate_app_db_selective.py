"""Selective, read-only whitelist migration from legacy serendipity_v2.db -> serendipity_app.sqlite.

Migrates exactly 28 whitelisted tables in 3-layer foreign-key topological order
(Option A), initializes dynamic news route & QDC news intake tables, verifies
per-table row counts, stable SHA-256 checksums, PRAGMA integrity_check,
PRAGMA foreign_key_check, and guarantees source DB size & mtime remain untouched.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Sequence

BACKEND_ROOT = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.connection import get_project_root, init_db
from app.platform_data.news_import import initialize_news_intake


LAYER_1_TABLES: tuple[str, ...] = (
    "standard_object_v2",
    "object_relation_build_v2",
    "object_facet_embedding_v2",
    "matching_network_snapshot_v2",
    "object_navigation_card_v2",
    "news_policy_raw_v2",
    "news_intake_state_v2",
    "news_source_checkpoint_v2",
    "news_navigation_job_v2",
    "news_navigation_lease_v2",
    "news_navigation_research_v2",
    "llm_task_run_v2",
)

LAYER_2_TABLES: tuple[str, ...] = (
    "domain_node_binding_v2",
    "object_identity_resolution_v2",
    "object_profile_snapshot_v2",
    "object_profile_build_v2",
    "market_driver_reading_v2",
    "news_source_observation_v2",
    "news_archive_index_v2",
    "news_event_profile_v2",
    "news_driver_eligibility_v2",
    "news_routing_scope_v2",
    "news_screening_task_v2",
    "news_screening_call_v2",
    "news_screening_run_v2",
    "news_navigation_pair_v2",
)

LAYER_3_TABLES: tuple[str, ...] = (
    "news_screening_consumption_v2",
    "news_screening_supersession_v2",
)

WHITELIST_TABLES: tuple[str, ...] = (*LAYER_1_TABLES, *LAYER_2_TABLES, *LAYER_3_TABLES)
assert len(WHITELIST_TABLES) == 28

EXCLUDED_SPOTCHECK_TABLES: tuple[str, ...] = (
    "stock_daily_v2",
    "stock_basic_v2",
    "market_universe_snapshot_v2",
    "theme_score_snapshot_v2",
    "research_event_v2",
    "backtest_run_v2",
    "news_standard_reading_v2",
    "standard_text_relation_v2",
    "raw_evidence_v2",
    "evidence_relation_v2",
)

DYNAMIC_ROUTE_DDL = """
CREATE TABLE IF NOT EXISTS news_screening_route_v2 (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    route TEXT NOT NULL CHECK (route IN ('jev', 'deepseek'))
);
CREATE TABLE IF NOT EXISTS news_research_route_v2 (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    route TEXT NOT NULL CHECK (route IN ('qwen', 'deepseek'))
);
"""


def _encode_cell(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"__b64__": base64.b64encode(bytes(value)).decode("ascii")}
    return value


def _table_columns_and_pk(conn: sqlite3.Connection, table: str) -> tuple[list[str], list[str]]:
    info = conn.execute(f"PRAGMA table_info([{table}])").fetchall()
    cols = [str(r[1]) for r in info]
    pks = [str(r[1]) for r in sorted((r for r in info if int(r[5]) > 0), key=lambda r: int(r[5]))]
    return cols, pks


def _fetch_ordered_rows_and_hash(
    conn: sqlite3.Connection,
    table: str,
    columns: Sequence[str],
    order_cols: Sequence[str],
) -> tuple[list[tuple[Any, ...]], str]:
    col_sql = ", ".join(f"[{c}]" for c in columns)
    ord_sql = ", ".join(f"[{c}] ASC" for c in (order_cols or columns))
    cursor = conn.execute(f"SELECT {col_sql} FROM [{table}] ORDER BY {ord_sql}")
    hasher = hashlib.sha256()
    rows: list[tuple[Any, ...]] = []
    for row in cursor:
        tup = tuple(row)
        rows.append(tup)
        encoded = json.dumps(
            [_encode_cell(v) for v in tup],
            separators=(",", ":"),
            ensure_ascii=False,
        )
        hasher.update(encoded.encode("utf-8"))
        hasher.update(b"\n")
    return rows, hasher.hexdigest()


def _hash_table_streaming(
    conn: sqlite3.Connection,
    table: str,
    columns: Sequence[str],
    order_cols: Sequence[str],
) -> tuple[int, str]:
    col_sql = ", ".join(f"[{c}]" for c in columns)
    ord_sql = ", ".join(f"[{c}] ASC" for c in (order_cols or columns))
    cursor = conn.execute(f"SELECT {col_sql} FROM [{table}] ORDER BY {ord_sql}")
    hasher = hashlib.sha256()
    count = 0
    for row in cursor:
        count += 1
        encoded = json.dumps(
            [_encode_cell(v) for v in tuple(row)],
            separators=(",", ":"),
            ensure_ascii=False,
        )
        hasher.update(encoded.encode("utf-8"))
        hasher.update(b"\n")
    return count, hasher.hexdigest()


def _init_target_schema(target_path: Path) -> None:
    schema_path = get_project_root() / "v2" / "db" / "schema_app_core.sql"
    if not schema_path.is_file():
        raise FileNotFoundError(f"V2 core schema not found: {schema_path}")
    conn = sqlite3.connect(target_path, timeout=60.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(schema_path.read_text(encoding="utf-8"))
        conn.executescript(DYNAMIC_ROUTE_DDL)
        initialize_news_intake(conn)
        conn.commit()
    finally:
        conn.close()


def migrate_app_db_selective(
    *,
    source_path: str | Path | None = None,
    target_path: str | Path,
    overwrite: bool = False,
) -> dict[str, Any]:
    started = perf_counter()
    src = (
        Path(source_path).resolve()
        if source_path is not None
        else (get_project_root() / "data" / "serendipity_v2.db").resolve()
    )
    dst = Path(target_path).resolve()
    qdc_root = Path((os.environ.get("SERENDIPITY_QDC_ROOT") or "D:/数据/QDCData")).resolve()

    if not src.is_file():
        raise FileNotFoundError(f"Source database not found: {src}")
    if dst == src:
        raise ValueError("Target database must not be the same path as read-only source database")
    if dst.is_relative_to(qdc_root):
        raise ValueError("Target database must be outside read-only QDC source root")

    src_stat_before = src.stat()
    if overwrite and dst.exists():
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(dst) + suffix)
            if candidate.exists():
                candidate.unlink()

    dst.parent.mkdir(parents=True, exist_ok=True)
    _init_target_schema(dst)

    src_conn = sqlite3.connect(src.as_uri() + "?mode=ro", uri=True, timeout=60.0)
    src_conn.execute("PRAGMA query_only=ON")
    dst_conn = sqlite3.connect(dst, timeout=60.0)
    dst_conn.execute("PRAGMA journal_mode=WAL")
    dst_conn.execute("PRAGMA synchronous=NORMAL")
    dst_conn.execute("PRAGMA foreign_keys=ON")

    try:
        # Check if target already has data
        existing_counts = {
            tbl: int(dst_conn.execute(f"SELECT COUNT(*) FROM [{tbl}]").fetchone()[0])
            for tbl in WHITELIST_TABLES
        }
        already_populated = any(cnt > 0 for cnt in existing_counts.values())

        table_plan: list[tuple[str, list[str], list[str]]] = []
        for tbl in WHITELIST_TABLES:
            src_cols, src_pks = _table_columns_and_pk(src_conn, tbl)
            dst_cols, dst_pks = _table_columns_and_pk(dst_conn, tbl)
            if not src_cols:
                raise RuntimeError(f"Whitelist table missing in source DB: {tbl}")
            if not dst_cols:
                raise RuntimeError(f"Whitelist table missing in target schema: {tbl}")
            common_cols = [c for c in dst_cols if c in src_cols]
            missing_in_dst = [c for c in src_cols if c not in dst_cols]
            if missing_in_dst:
                raise RuntimeError(f"Columns present in source but missing in target for {tbl}: {missing_in_dst}")
            order_cols = dst_pks or src_pks or common_cols
            table_plan.append((tbl, common_cols, order_cols))

        reused = False
        source_hashes: dict[str, tuple[int, str]] = {}

        if already_populated:
            # Verify idempotency: every table must match source row count & SHA-256 exactly
            all_match = True
            for tbl, cols, order_cols in table_plan:
                s_cnt, s_sha = _hash_table_streaming(src_conn, tbl, cols, order_cols)
                d_cnt, d_sha = _hash_table_streaming(dst_conn, tbl, cols, order_cols)
                source_hashes[tbl] = (s_cnt, s_sha)
                if (s_cnt, s_sha) != (d_cnt, d_sha):
                    all_match = False
                    break
            if not all_match:
                raise ValueError(
                    "Target database already contains different rows; pass overwrite=True to rebuild cleanly"
                )
            reused = True
        else:
            # Single atomic transaction copying Layer 1 -> Layer 2 -> Layer 3 with foreign_keys=ON
            dst_conn.execute("BEGIN IMMEDIATE")
            try:
                for tbl, cols, order_cols in table_plan:
                    rows, s_sha = _fetch_ordered_rows_and_hash(src_conn, tbl, cols, order_cols)
                    source_hashes[tbl] = (len(rows), s_sha)
                    if rows:
                        col_sql = ", ".join(f"[{c}]" for c in cols)
                        placeholders = ", ".join("?" for _ in cols)
                        dst_conn.executemany(
                            f"INSERT INTO [{tbl}] ({col_sql}) VALUES ({placeholders})",
                            rows,
                        )
                dst_conn.commit()
            except Exception:
                dst_conn.rollback()
                raise

        # Post-commit full verification on target DB
        integrity = [row[0] for row in dst_conn.execute("PRAGMA integrity_check").fetchall()]
        if integrity != ["ok"]:
            raise RuntimeError(f"Target DB integrity_check failed: {integrity}")

        fk_violations = [tuple(row) for row in dst_conn.execute("PRAGMA foreign_key_check").fetchall()]
        if fk_violations:
            raise RuntimeError(f"Target DB foreign_key_check failed ({len(fk_violations)} violations): {fk_violations[:5]}")

        reconciliation: dict[str, dict[str, Any]] = {}
        total_rows = 0
        for tbl, cols, order_cols in table_plan:
            s_cnt, s_sha = source_hashes[tbl]
            d_cnt, d_sha = _hash_table_streaming(dst_conn, tbl, cols, order_cols)
            if s_cnt != d_cnt or s_sha != d_sha:
                raise RuntimeError(
                    f"Reconciliation mismatch on {tbl}: src=({s_cnt}, {s_sha}) dst=({d_cnt}, {d_sha})"
                )
            total_rows += d_cnt
            layer = (
                "layer1"
                if tbl in LAYER_1_TABLES
                else ("layer2" if tbl in LAYER_2_TABLES else "layer3")
            )
            reconciliation[tbl] = {
                "layer": layer,
                "source_rows": s_cnt,
                "target_rows": d_cnt,
                "sha256": d_sha,
                "match": True,
            }

        # Confirm excluded legacy tables are empty in target
        excluded_counts: dict[str, int] = {}
        for tbl in EXCLUDED_SPOTCHECK_TABLES:
            exists = dst_conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
            ).fetchone()
            if exists:
                cnt = int(dst_conn.execute(f"SELECT COUNT(*) FROM [{tbl}]").fetchone()[0])
                excluded_counts[tbl] = cnt
                if cnt != 0:
                    raise RuntimeError(f"Excluded legacy table {tbl} unexpectedly has {cnt} rows in target")
            else:
                excluded_counts[tbl] = 0

        # Confirm extra dynamic / QDC news tables exist in target
        extra_tables = [
            "news_screening_route_v2",
            "news_research_route_v2",
            "qdc_news_import",
            "qdc_news_version",
            "qdc_news_current",
            "qdc_news_pending",
        ]
        extra_present = {
            tbl: bool(
                dst_conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
                ).fetchone()
            )
            for tbl in extra_tables
        }
        if not all(extra_present.values()):
            raise RuntimeError(f"Missing expected extra tables in target: {extra_present}")

        # Checkpoint WAL so file size reflects full committed database cleanly
        dst_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        dst_conn.close()
        src_conn.close()

    src_stat_after = src.stat()
    if (
        src_stat_before.st_size != src_stat_after.st_size
        or src_stat_before.st_mtime_ns != src_stat_after.st_mtime_ns
    ):
        raise RuntimeError(
            "Source database metadata changed during migration! "
            f"before=({src_stat_before.st_size}, {src_stat_before.st_mtime_ns}) "
            f"after=({src_stat_after.st_size}, {src_stat_after.st_mtime_ns})"
        )

    dst_size = dst.stat().st_size
    return {
        "status": "succeeded",
        "migrated_at": datetime.now(timezone.utc).isoformat(),
        "reused": reused,
        "source_path": str(src),
        "target_path": str(dst),
        "source_unchanged": True,
        "source_size_bytes": src_stat_after.st_size,
        "source_mtime_ns": src_stat_after.st_mtime_ns,
        "target_size_bytes": dst_size,
        "target_size_mb": round(dst_size / (1024 * 1024), 2),
        "whitelist_table_count": len(WHITELIST_TABLES),
        "total_migrated_rows": total_rows,
        "integrity_check": "ok",
        "foreign_key_violations": 0,
        "extra_tables_present": extra_present,
        "excluded_tables_zero_rows": excluded_counts,
        "tables": reconciliation,
        "elapsed_seconds": round(perf_counter() - started, 3),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Selective read-only 28-table migration from serendipity_v2.db into serendipity_app.sqlite."
    )
    parser.add_argument(
        "--source",
        default=None,
        help="Read-only source SQLite path (default: <repo>/data/serendipity_v2.db).",
    )
    parser.add_argument(
        "--target",
        required=True,
        help="Target serendipity_app.sqlite path (e.g. D:/数据/SerendipityDATAbase/serendipity_app.sqlite).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Remove existing target database before recreating and migrating.",
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="Optional path to write full JSON reconciliation receipt.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    receipt = migrate_app_db_selective(
        source_path=args.source,
        target_path=args.target,
        overwrite=args.overwrite,
    )
    text = json.dumps(receipt, ensure_ascii=False, indent=2)
    if args.json_out:
        out_path = Path(args.json_out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
