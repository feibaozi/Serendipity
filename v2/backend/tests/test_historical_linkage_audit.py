import json
from pathlib import Path

from app.db import connection
from app.db.connection import get_conn, init_db
from app.themes.historical_linkage_audit import audit_historical_scoring_linkage


def _seed_database(path: Path, monkeypatch, *, include_chain: bool = True, stage_score_version: str = "theme-v1") -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: path)
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             status, member_count, quality_status, state_quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("scope-1", "BACKTEST_A", "v1", "A_SHARE", "2026-08-04", "2026-08-04T16:00:00Z", "completed", 2, "verified", "verified"),
        )
        conn.execute(
            """
            INSERT INTO theme_score_snapshot_v2
            (snapshot_id, domain_id, theme_id, theme_name, score_version,
             universe_snapshot_id, scope_status, snapshot_date, as_of, total_score,
             score_json, source_quality_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "theme-score-1", "demo", "theme-a", "Theme A", "theme-v1", "scope-1", "resolved",
                "2026-08-04", "2026-08-04T16:00:00Z", 72,
                json.dumps({"score_version": "theme-v1"}),
                json.dumps({"quality_status": "passed", "evidence_refs": [{"source": "theme_input"}]}),
                "2026-08-04T16:00:00Z", "2026-08-04T16:00:00Z",
            ),
        )
        conn.execute(
            """
            INSERT INTO theme_stage_snapshot_v2
            (stage_snapshot_id, domain_id, theme_id, theme_name, stage_version, score_version,
             universe_snapshot_id, scope_status, snapshot_date, as_of, stage_label, stage_score,
             confidence, source_quality_json, evidence_refs_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "stage-1", "demo", "theme-a", "Theme A", "stage-v1", stage_score_version, "scope-1", "resolved",
                "2026-08-04", "2026-08-04T16:00:00Z", "acceleration", 68, 0.9,
                json.dumps({"quality_status": "passed"}),
                json.dumps([{"source": "theme_score_snapshot_v2", "snapshot_id": "theme-score-1"}]),
                "2026-08-04T16:00:00Z", "2026-08-04T16:00:00Z",
            ),
        )
        if include_chain:
            conn.execute(
                """
                INSERT INTO chain_opportunity_snapshot_v2
                (snapshot_id, domain_id, node_id, node_name, score_version, universe_snapshot_id,
                 scope_status, snapshot_date, as_of, total_score, rating, quality_status,
                 score_json, source_quality_json, evidence_refs_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "chain-1", "demo", "node-a", "Node A", "chain-v1", "scope-1", "resolved",
                    "2026-08-04", "2026-08-04T16:00:00Z", 64, "watch", "passed",
                    json.dumps({"score_version": "chain-v1"}),
                    json.dumps({"quality_status": "passed"}),
                    json.dumps([{"source": "chain_config", "node_id": "node-a"}]),
                    "2026-08-04T16:00:00Z", "2026-08-04T16:00:00Z",
                ),
            )
        conn.commit()
    finally:
        conn.close()


def test_historical_linkage_audit_passes_for_aligned_layers(monkeypatch, tmp_path: Path):
    _seed_database(tmp_path / "linkage.db", monkeypatch)

    result = audit_historical_scoring_linkage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "succeeded"
    assert result["gate"]["strict_ready"] is True
    assert result["layers"]["theme_score"]["row_count"] == 1
    assert result["layers"]["theme_stage"]["row_count"] == 1
    assert result["layers"]["chain_opportunity"]["row_count"] == 1
    assert result["alignment"]["checks"]["theme_score_stage_reference_aligned"] is True
    assert result["alignment"]["theme_node_relation_status"] == "not_available_in_snapshot"
    assert result["writes_performed"] is False
    assert result["future_data_used"] is False


def test_historical_linkage_audit_blocks_when_chain_layer_is_missing(monkeypatch, tmp_path: Path):
    _seed_database(tmp_path / "linkage-blocked.db", monkeypatch, include_chain=False)

    result = audit_historical_scoring_linkage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "blocked"
    assert result["gate"]["strict_ready"] is False
    assert "chain_opportunity_target_coverage_missing" in result["gate"]["blocking_reasons"]
    assert result["writes_performed"] is False


def test_historical_linkage_audit_marks_stage_reference_mismatch(monkeypatch, tmp_path: Path):
    _seed_database(tmp_path / "linkage-mismatch.db", monkeypatch, stage_score_version="theme-old")

    result = audit_historical_scoring_linkage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "partial"
    assert result["alignment"]["stage_reference_mismatch_count"] == 1
    assert "theme_stage_score_reference_mismatch" in result["alignment"]["issues"]
