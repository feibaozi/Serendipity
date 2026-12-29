"""Controlled cleanup utility for corrupt or non-curated test-phase Quant Studio backtest runs (Package QH3).

Safety Guardrails:
- Defaults to ``--dry-run`` (strictly read-only, zero DB or filesystem writes).
- Requires explicit ``--confirm-formal-write`` to execute any deletion.
- Hard-locked whitelist (NEVER deleted):
  1. Strategies with ``status IN ('validated', 'production_paper')`` and all their runs.
  2. Any ``run_id`` referenced by ``quant_multipod_v1`` (``run_ids_json`` or ``dd_control_json.backtest_run_id``).
  3. Any ``run_id`` whose ``strategy_id`` is referenced by any ``quant_paper_portfolio_v1``.
  4. Immutable ``quant_trial_ledger_v1`` is NEVER modified or deleted.
- Verifies ``PRAGMA quick_check = ok`` before and after execution.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from typing import Any

DEFAULT_FORMAL_APP_DB = Path(r"D:\数据\SerendipityDATAbase\serendipity_app.sqlite")
DEFAULT_FORMAL_LAKE_ROOT = Path(r"D:\数据\SerendipityDATAbase\quant_lake")

CURATED_STRATEGY_STATUSES = frozenset({"validated", "production_paper"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _resolve_default_paths() -> tuple[Path, Path]:
    app_db = Path(os.environ.get("SERENDIPITY_APP_DB") or DEFAULT_FORMAL_APP_DB)
    lake_root = Path(os.environ.get("SERENDIPITY_QUANT_LAKE_ROOT") or DEFAULT_FORMAL_LAKE_ROOT)
    return app_db, lake_root


def _quick_check(conn: sqlite3.Connection) -> str:
    row = conn.execute("PRAGMA quick_check").fetchone()
    return str(row[0]) if row else "unknown"


def _collect_protected_sets(conn: sqlite3.Connection) -> tuple[set[str], set[str], dict[str, str]]:
    """Return (protected_strategy_ids, protected_run_ids, strategy_status_map)."""
    protected_sids: set[str] = set()
    protected_rids: set[str] = set()
    status_map: dict[str, str] = {}

    # 1. Curated strategies (validated / production_paper)
    for row in conn.execute("SELECT strategy_id, status FROM quant_strategy_v1").fetchall():
        sid = str(row["strategy_id"])
        st = str(row["status"] or "")
        status_map[sid] = st
        if st in CURATED_STRATEGY_STATUSES:
            protected_sids.add(sid)

    # 2. All runs referenced by quant_multipod_v1 (child pods & materialized mirror backtest_run_id)
    for row in conn.execute("SELECT multipod_id, run_ids_json, dd_control_json FROM quant_multipod_v1").fetchall():
        mp_sid = f"mp_{row['multipod_id']}"
        try:
            rids = json.loads(row["run_ids_json"] or "[]")
            if isinstance(rids, list):
                for rid in rids:
                    if rid:
                        protected_rids.add(str(rid))
        except Exception:
            pass
        try:
            dd_c = json.loads(row["dd_control_json"] or "{}")
            if isinstance(dd_c, dict) and dd_c.get("backtest_run_id"):
                protected_rids.add(str(dd_c["backtest_run_id"]))
        except Exception:
            pass
        # If the multipod strategy itself is curated, protect its own runs too
        if status_map.get(mp_sid) in CURATED_STRATEGY_STATUSES:
            protected_sids.add(mp_sid)

    # 3. All strategies referenced by quant_paper_portfolio_v1 (active/paused/archived all protected for audit)
    for row in conn.execute("SELECT strategy_id FROM quant_paper_portfolio_v1").fetchall():
        if row["strategy_id"]:
            protected_sids.add(str(row["strategy_id"]))

    return protected_sids, protected_rids, status_map


def run_cleanup_quant_test_runs(
    *,
    db_path: Path | None = None,
    lake_root: Path | None = None,
    prune_non_curated: bool = False,
    confirm_formal_write: bool = False,
) -> dict[str, Any]:
    """Inspect and optionally clean corrupt or non-curated test-phase backtest runs."""
    def_db, def_lake = _resolve_default_paths()
    eff_db = Path(db_path) if db_path is not None else def_db
    eff_lake = Path(lake_root) if lake_root is not None else def_lake
    dry_run = not bool(confirm_formal_write)

    if not eff_db.is_file():
        raise FileNotFoundError(f"App SQLite DB not found: {eff_db}")

    if dry_run:
        uri = eff_db.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=15.0)
        conn.execute("PRAGMA query_only=ON")
    else:
        conn = sqlite3.connect(str(eff_db), timeout=30.0)
    conn.row_factory = sqlite3.Row

    try:
        qc_before = _quick_check(conn)
        if qc_before.lower() != "ok":
            raise RuntimeError(f"Pre-check PRAGMA quick_check failed: {qc_before}")

        protected_sids, protected_rids, status_map = _collect_protected_sets(conn)
        trial_count_before = int(conn.execute("SELECT COUNT(*) FROM quant_trial_ledger_v1").fetchone()[0])

        rows = conn.execute(
            """
            SELECT run_id, strategy_id, engine_type, universe_id, start_date, end_date,
                   trading_days, status, lake_run_rel_dir, created_at
            FROM quant_backtest_run_v1
            ORDER BY created_at DESC
            """
        ).fetchall()

        corrupt_candidates: list[dict[str, Any]] = []
        non_curated_candidates: list[dict[str, Any]] = []
        protected_skipped: list[dict[str, Any]] = []

        for r in rows:
            rid = str(r["run_id"])
            sid = str(r["strategy_id"])
            st = status_map.get(sid, "unknown")
            rel = str(r["lake_run_rel_dir"] or f"runs/{rid}")
            eq_path = eff_lake / rel / "equity.parquet"
            eq_alt = eff_lake / rel / "equity_curve.parquet"
            has_equity = eq_path.is_file() or eq_alt.is_file()

            is_protected = (sid in protected_sids) or (rid in protected_rids)
            entry = {
                "run_id": rid,
                "strategy_id": sid,
                "strategy_status": st,
                "engine_type": str(r["engine_type"] or ""),
                "universe_id": str(r["universe_id"] or ""),
                "trading_days": int(r["trading_days"] or 0),
                "has_equity_parquet": has_equity,
                "lake_run_rel_dir": rel,
                "created_at": str(r["created_at"] or ""),
            }

            if is_protected:
                if not has_equity:
                    entry["skip_reason"] = "protected_whitelist_missing_equity"
                    protected_skipped.append(entry)
                continue

            if not has_equity:
                entry["reason"] = "missing_equity_parquet"
                corrupt_candidates.append(entry)
            elif prune_non_curated and st not in CURATED_STRATEGY_STATUSES:
                entry["reason"] = "non_curated_test_run"
                non_curated_candidates.append(entry)

        to_delete = corrupt_candidates + non_curated_candidates
        deleted_db_rows = 0
        deleted_lineage_rows = 0
        removed_cache_dirs = 0

        if not dry_run and to_delete:
            runs_root = (eff_lake / "runs").resolve()
            lake_resolved = eff_lake.resolve()
            for item in to_delete:
                rid = item["run_id"]
                cur_lin = conn.execute(
                    """
                    DELETE FROM quant_lineage_edge_v1
                    WHERE (upstream_kind = 'backtest_run' AND upstream_id = ?)
                       OR (downstream_kind = 'backtest_run' AND downstream_id = ?)
                    """,
                    (rid, rid),
                )
                deleted_lineage_rows += int(cur_lin.rowcount or 0)
                cur_run = conn.execute(
                    "DELETE FROM quant_backtest_run_v1 WHERE run_id = ?",
                    (rid,),
                )
                deleted_db_rows += int(cur_run.rowcount or 0)

                rel = item["lake_run_rel_dir"]
                cand = (lake_resolved / rel).resolve()
                if cand.parent == runs_root and cand.is_dir():
                    shutil.rmtree(cand, ignore_errors=True)
                    if not cand.exists():
                        removed_cache_dirs += 1
            conn.commit()

        qc_after = _quick_check(conn)
        trial_count_after = int(conn.execute("SELECT COUNT(*) FROM quant_trial_ledger_v1").fetchone()[0])
        if trial_count_after != trial_count_before:
            raise RuntimeError(
                f"Invariant violation: quant_trial_ledger_v1 row count changed ({trial_count_before} -> {trial_count_after})"
            )
        if qc_after.lower() != "ok":
            raise RuntimeError(f"Post-check PRAGMA quick_check failed: {qc_after}")

        return {
            "executed_at": _utc_now_iso(),
            "mode": "dry_run" if dry_run else "confirmed_write",
            "writes_performed": not dry_run and deleted_db_rows > 0,
            "db_path": str(eff_db),
            "lake_root": str(eff_lake),
            "prune_non_curated": bool(prune_non_curated),
            "total_backtest_runs_scanned": len(rows),
            "protected_strategy_count": len(protected_sids),
            "protected_run_count": len(protected_rids),
            "corrupt_candidate_count": len(corrupt_candidates),
            "non_curated_candidate_count": len(non_curated_candidates),
            "total_candidates": len(to_delete),
            "protected_skipped_count": len(protected_skipped),
            "corrupt_candidates": corrupt_candidates,
            "non_curated_candidates": non_curated_candidates,
            "protected_skipped": protected_skipped,
            "deleted_db_rows": deleted_db_rows,
            "deleted_lineage_rows": deleted_lineage_rows,
            "removed_cache_dirs": removed_cache_dirs,
            "trial_ledger_rows_before": trial_count_before,
            "trial_ledger_rows_after": trial_count_after,
            "quick_check_before": qc_before,
            "quick_check_after": qc_after,
        }
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Controlled cleanup of corrupt or non-curated Quant Studio test backtest runs (default: --dry-run)."
    )
    parser.add_argument("--db-path", type=str, default=None, help="Override serendipity_app.sqlite path")
    parser.add_argument("--lake-root", type=str, default=None, help="Override quant_lake root path")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Read-only preview mode (default; overridden only by --confirm-formal-write).",
    )
    parser.add_argument(
        "--prune-non-curated",
        action="store_true",
        default=False,
        help="Also include unreferenced non-curated (testing/draft/deprecated) runs as candidates.",
    )
    parser.add_argument(
        "--confirm-formal-write",
        action="store_true",
        default=False,
        help="Explicitly authorize DB and cache deletion (required to perform writes).",
    )
    args = parser.parse_args(argv)

    summary = run_cleanup_quant_test_runs(
        db_path=Path(args.db_path) if args.db_path else None,
        lake_root=Path(args.lake_root) if args.lake_root else None,
        prune_non_curated=bool(args.prune_non_curated),
        confirm_formal_write=bool(args.confirm_formal_write),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
