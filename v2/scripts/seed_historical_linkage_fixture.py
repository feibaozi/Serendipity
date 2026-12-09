"""Create an isolated fixture database for historical scoring linkage audits.

This fixture is for code and UI acceptance only. It is intentionally kept out of
the production V2 database and uses the same persistence functions as production.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "v2" / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db import connection as db_connection
from app.db.connection import get_conn, init_db
from app.themes.historical_linkage_audit import audit_historical_scoring_linkage
from app.themes.opportunities import (
    compute_chain_opportunity_score,
    persist_chain_opportunity_snapshot,
)
from app.themes.service import compute_bottleneck_score, compute_theme_mainline_score
from app.themes.snapshots import persist_theme_score_snapshot
from app.themes.stages import compute_theme_stage, persist_theme_stage_snapshot


DOMAIN_ID = "minor_metals_all"
UNIVERSE_SNAPSHOT_ID = "dev-fixture-scope-20260816"
SCORE_VERSION = "theme_mainline_rule_score_v0"
TARGET_DATES = ("2026-07-01", "2026-07-02", "2026-07-03")
PREHISTORY_DATE = "2026-06-24"


def _node(theme_index: int) -> dict[str, Any]:
    theme_id = f"dev_theme_{theme_index}"
    return {
        "theme_id": theme_id,
        "theme_name": f"开发验收题材 {theme_index}",
        "node_id": f"dev_node_{theme_index}",
        "name": f"开发验收节点 {theme_index}",
        "layer": 2,
        "layer_name": "midstream",
        "parent": "dev_node_global",
        "a_share_tickers": ["000001.SZ", "000002.SZ", "000003.SZ"],
        "a_share_names": ["平安银行", "万科A", "国农科技"],
        "key_suppliers": ["开发供应商甲", "开发供应商乙"],
        "supply_data": {
            "supply_gap_pct": 42,
            "expansion_cycle_months": 24,
            "price_change_6m": 18,
            "domestic_substitution_rate": 28,
            "supplier_concentration": "high",
            "sanctions_risk": True,
            "profit_transmission_score": 76,
            "price_elasticity_score": 72,
        },
    }


def _theme_score(node: dict[str, Any], snapshot_date: str) -> dict[str, Any]:
    bottleneck = compute_bottleneck_score(node["supply_data"])
    score = compute_theme_mainline_score(node, bottleneck_score=bottleneck)
    score["score_version"] = SCORE_VERSION
    score["as_of"] = f"{snapshot_date}T00:00:00+08:00"
    score["source_quality"] = {
        **(score.get("source_quality") or {}),
        "quality_status": "passed",
        "provenance": "manual_dev_fixture",
        "source_ids": ["manual_dev_fixture"],
        "evidence_refs": [
            {
                "type": "manual_fixture_score_input",
                "source_id": "manual_dev_fixture",
                "snapshot_date": snapshot_date,
            }
        ],
    }
    return score


def _catalyst(node: dict[str, Any], event_date: str) -> dict[str, Any]:
    return {
        "event_id": f"dev_event_{node['node_id']}_{event_date}",
        "event_date": event_date,
        "chain_node_id": node["node_id"],
        "theme_id": node["theme_id"],
        "impact_score": 80,
        "direction": "positive",
        "source_id": "manual_dev_fixture",
    }


def _insert_universe_scope() -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             source_run_id, status, member_count, excluded_count,
             insufficient_data_count, quality_status, state_quality_status,
             state_observed_count, state_missing_count, state_degraded_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                UNIVERSE_SNAPSHOT_ID,
                "BACKTEST_A",
                "dev-fixture-v1",
                "A_SHARE",
                TARGET_DATES[0],
                now,
                "manual_dev_fixture",
                "completed",
                6,
                0,
                0,
                "verified",
                "verified",
                6,
                0,
                0,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _persist_target_layers(nodes: list[dict[str, Any]]) -> None:
    score_history: dict[str, list[dict[str, Any]]] = {node["theme_id"]: [] for node in nodes}
    catalysts_by_theme: dict[str, list[dict[str, Any]]] = {node["theme_id"]: [] for node in nodes}

    for node in nodes:
        theme = {"theme_id": node["theme_id"], "theme_name": node["theme_name"]}
        score = _theme_score(node, PREHISTORY_DATE)
        score_history[node["theme_id"]].append(
            persist_theme_score_snapshot(
                DOMAIN_ID,
                theme,
                score,
                universe_snapshot_id=UNIVERSE_SNAPSHOT_ID,
            )
        )

    for target_date in TARGET_DATES:
        for node in nodes:
            theme = {"theme_id": node["theme_id"], "theme_name": node["theme_name"]}
            score = _theme_score(node, target_date)
            score_row = persist_theme_score_snapshot(
                DOMAIN_ID,
                theme,
                score,
                universe_snapshot_id=UNIVERSE_SNAPSHOT_ID,
            )
            score_history[node["theme_id"]].append(score_row)
            event = _catalyst(node, target_date)
            catalysts_by_theme[node["theme_id"]].append(event)
            stage = compute_theme_stage(
                score_history[node["theme_id"]],
                catalysts_by_theme[node["theme_id"]],
                as_of=target_date,
            )
            stage["source_quality"] = {
                **(stage.get("source_quality") or {}),
                "quality_status": "passed",
                "provenance": "manual_dev_fixture",
                "source_ids": ["manual_dev_fixture"],
            }
            stage_score_version = SCORE_VERSION
            if target_date == TARGET_DATES[1] and node["theme_id"] == "dev_theme_2":
                stage_score_version = "dev_fixture_wrong_score_version"
            persist_theme_stage_snapshot(
                DOMAIN_ID,
                node["theme_id"],
                node["theme_name"],
                stage,
                score_version=stage_score_version,
                universe_snapshot_id=UNIVERSE_SNAPSHOT_ID,
            )

            # The third day intentionally omits the whole chain layer to prove
            # that the strict audit reports a blocking input gap.
            if target_date == TARGET_DATES[2]:
                continue
            opportunity = compute_chain_opportunity_score(
                node,
                [event],
                as_of=target_date,
            )
            opportunity["source_quality"] = {
                **(opportunity.get("source_quality") or {}),
                "quality_status": "passed",
                "provenance": "manual_dev_fixture",
                "source_ids": ["manual_dev_fixture"],
            }
            persist_chain_opportunity_snapshot(
                DOMAIN_ID,
                opportunity,
                universe_snapshot_id=UNIVERSE_SNAPSHOT_ID,
            )


def build_fixture(output_path: Path, domain_id: str = DOMAIN_ID) -> dict[str, Any]:
    """Build the fixture and return audit summaries for its three scenarios."""
    global DOMAIN_ID
    if domain_id:
        DOMAIN_ID = str(domain_id).strip()
    output_path = output_path.expanduser().resolve()
    production_path = (PROJECT_ROOT / "data" / "serendipity_v2.db").resolve()
    if output_path == production_path:
        raise ValueError("Refusing to write the production V2 database")
    if output_path.exists():
        raise FileExistsError(f"Fixture database already exists: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    original_get_v2_db_path = db_connection.get_v2_db_path
    db_connection.get_v2_db_path = lambda: output_path
    try:
        init_db()
        _insert_universe_scope()
        _persist_target_layers([_node(1), _node(2), _node(3)])
        audits = [
            audit_historical_scoring_linkage(
                trade_date=target_date,
                domain_id=DOMAIN_ID,
                universe_snapshot_id=UNIVERSE_SNAPSHOT_ID,
            )
            for target_date in TARGET_DATES
        ]
    finally:
        db_connection.get_v2_db_path = original_get_v2_db_path
    return {
        "db_path": str(output_path),
        "domain_id": DOMAIN_ID,
        "universe_snapshot_id": UNIVERSE_SNAPSHOT_ID,
        "production_db_touched": False,
        "audits": audits,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data" / "dev_fixtures" / "historical_linkage_fixture.db",
        help="Isolated SQLite path; the file must not already exist.",
    )
    parser.add_argument("--domain-id", default=DOMAIN_ID)
    args = parser.parse_args()
    try:
        result = build_fixture(args.output, args.domain_id)
    except (FileExistsError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
