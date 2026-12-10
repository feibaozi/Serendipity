import json
from pathlib import Path

from app.catalysts.effects import FORMAL_CATALYST_ORIGIN
from app.catalysts.repository import persist_catalyst_events
from app.db import connection
from app.db.connection import get_conn, init_db
from app.themes import historical_chain_recompute as historical_chain_module
from app.themes.historical_chain_recompute import recompute_historical_chain_opportunity
from app.themes.opportunities import compute_chain_opportunity_score


def _seed_database(path: Path, monkeypatch) -> None:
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
            ("scope-1", "BACKTEST_A", "v1", "A_SHARE", "2026-08-01", "2026-08-01T16:00:00Z", "completed", 2, "passed", "verified"),
        )
        node = {
            "node_id": "node-a",
            "name": "Node A",
            "layer": 2,
            "layer_name": "midstream",
            "a_share_tickers": ["000001.SZ"],
            "a_share_names": ["Example Co"],
            "key_suppliers": [],
            "supply_data": {
                "price_change_6m": 18,
                "domestic_substitution_rate": 20,
            },
        }
        score = compute_chain_opportunity_score(node, as_of="2026-08-04")
        conn.execute(
            """
            INSERT INTO chain_opportunity_snapshot_v2
            (snapshot_id, domain_id, node_id, node_name, parent_node_id, layer, layer_name,
             score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
             total_score, rating, quality_status, score_json, source_quality_json,
             evidence_refs_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "chain-demo-2026-08-04",
                "demo",
                "node-a",
                "Node A",
                "root",
                2,
                "midstream",
                score["score_version"],
                "scope-1",
                "resolved",
                "2026-08-04",
                "2026-08-04T00:00:00+08:00",
                score["total_score"],
                score["rating"],
                score["quality_status"],
                json.dumps(score, ensure_ascii=False),
                json.dumps(score["source_quality"], ensure_ascii=False),
                json.dumps(score["evidence_refs"], ensure_ascii=False),
                "2026-08-04T16:00:00Z",
                "2026-08-04T16:00:00Z",
            ),
        )
        before_count = conn.execute("SELECT COUNT(*) FROM chain_opportunity_snapshot_v2").fetchone()[0]
        for suffix, effective_at in (
            ("visible", "2026-08-04T08:00:00+08:00"),
            ("future", "2026-08-05T08:00:00+08:00"),
        ):
            evidence_id = f"ev-chain-{suffix}"
            relation_id = f"rel-chain-{suffix}"
            conn.execute(
                """
                INSERT INTO raw_evidence_v2
                (evidence_id, evidence_type, source_provider, fetched_at, created_at)
                VALUES (?, 'news', 'test', ?, ?)
                """,
                (evidence_id, effective_at, effective_at),
            )
            conn.execute(
                """
                INSERT INTO evidence_relation_v2
                (relation_id, evidence_id, target_type, target_id, relation_type, match_method,
                 matched_terms_json, confidence, review_status, created_at)
                VALUES (?, ?, 'fact', ?, 'mentions', 'human', '[]', 1, 'confirmed', ?)
                """,
                (relation_id, evidence_id, evidence_id, effective_at),
            )
            conn.execute(
                """
                INSERT INTO evidence_relation_review_event_v2
                (review_event_id, relation_id, review_status, effective_at, reviewer_kind,
                 review_reason, created_at)
                VALUES (?, ?, 'confirmed', ?, 'human', 'fixture', ?)
                """,
                (f"rrev-chain-{suffix}", relation_id, effective_at, effective_at),
            )
        conn.commit()
    finally:
        conn.close()

    persist_catalyst_events([
        {
            "event_id": "chain-visible",
            "news_id": "news-chain-visible",
            "event_date": "2026-08-04",
            "event_time": "2026-08-04 09:00:00",
            "as_of": "2026-08-04T23:59:59+08:00",
            "published_at": "2026-08-04 09:00:00",
            "event_type": "policy",
            "direction": "positive",
            "impact_scope": "theme",
            "impact_score": 80,
            "freshness_score": 90,
            "confidence": 90,
            "domain_id": "demo",
            "chain_node_id": "node-a",
            "title": "visible chain catalyst",
            "summary": "visible at target date",
            "source": "test",
            "source_id": "test/news",
            "features": {
                "formal_origin": FORMAL_CATALYST_ORIGIN,
                "evidence_relation_id": "rel-chain-visible",
                "base_impact_score": 80,
            },
            "quality_status": "passed",
        },
        {
            "event_id": "chain-future",
            "news_id": "news-chain-future",
            "event_date": "2026-08-04",
            "event_time": "2026-08-05 09:00:00",
            "as_of": "2026-08-05T23:59:59+08:00",
            "published_at": "2026-08-05 09:00:00",
            "event_type": "policy",
            "direction": "positive",
            "impact_scope": "theme",
            "impact_score": 99,
            "freshness_score": 90,
            "confidence": 90,
            "domain_id": "demo",
            "chain_node_id": "node-a",
            "title": "future chain catalyst",
            "summary": "must be excluded",
            "source": "test",
            "source_id": "test/news",
            "features": {
                "formal_origin": FORMAL_CATALYST_ORIGIN,
                "evidence_relation_id": "rel-chain-future",
                "base_impact_score": 99,
            },
            "quality_status": "passed",
        },
    ])
    return before_count


def test_historical_chain_recompute_is_read_only_and_ignores_old_catalysts(monkeypatch, tmp_path: Path):
    before_count = _seed_database(tmp_path / "chain-recompute.db", monkeypatch)
    monkeypatch.setattr(
        historical_chain_module,
        "load_domain_config",
        lambda domain_id: {
            "scoring_overrides_v2": {
                "chain_opportunity_v2": {
                    "bottleneck_strength": 0.50,
                    "profit_transmission": 0.10,
                    "price_elasticity": 0.10,
                    "substitution_space": 0.10,
                    "a_share_mapping": 0.20,
                },
            },
        },
    )

    result = recompute_historical_chain_opportunity(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "succeeded"
    assert result["gate"]["strict_ready"] is True
    assert result["writes_performed"] is False
    assert result["future_data_used"] is False
    assert result["result_count"] == 1
    item = result["results"][0]
    assert "historical_catalyst_count" not in item["source_summary"]
    assert set(item["source_summary"]["recomputed_factor_ids"]) == {"bottleneck_strength", "profit_transmission", "price_elasticity", "substitution_space", "a_share_mapping"}
    assert not any(f["factor_id"] == "catalyst_distance" for f in item["recomputed"]["factors"])
    assert item["recomputed"]["factors"][0]["weight"] == 0.5
    assert item["recomputed"]["source_quality"]["weight_section"] == "chain_opportunity_v2"

    conn = get_conn()
    try:
        after_count = conn.execute("SELECT COUNT(*) FROM chain_opportunity_snapshot_v2").fetchone()[0]
    finally:
        conn.close()
    assert after_count == before_count


def test_historical_chain_recompute_blocks_without_target_snapshot(monkeypatch, tmp_path: Path):
    _seed_database(tmp_path / "chain-recompute-blocked.db", monkeypatch)

    result = recompute_historical_chain_opportunity(
        trade_date="2026-08-05",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "blocked"
    assert result["gate"]["strict_ready"] is False
    assert "chain_opportunity_target_coverage_missing" in result["gate"]["blocking_reasons"]
    assert result["writes_performed"] is False
