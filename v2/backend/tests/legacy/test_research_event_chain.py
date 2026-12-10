from __future__ import annotations

import json
import pytest

from fastapi.testclient import TestClient

from app.db import connection
from app.domains.catalog import flatten_chain_nodes, load_domain_chain
from app.main import app
from app.research.event_chain import build_research_event_chain
from app.themes.opportunities import CHAIN_OPPORTUNITY_SCORE_VERSION


@pytest.fixture(autouse=True)
def isolated_chain(monkeypatch, tmp_path):
    from app.domains import catalog
    domains = tmp_path / 'domains'
    chains = tmp_path / 'chains'
    domains.mkdir()
    chains.mkdir()
    (domains / 'consumer_fixture.yaml').write_text('domain:\n  id: consumer_fixture\nchains:\n  - consumer_fixture.json\n', encoding='utf-8')
    (chains / 'consumer_fixture.json').write_text(json.dumps({'layers': [
        {'layer': 0, 'name': 'Root', 'nodes': [{'id': 'root', 'name': 'Root', 'children': ['branch']}]},
        {'layer': 1, 'name': 'Branch', 'nodes': [{'id': 'branch', 'name': 'Branch', 'parent': 'root', 'children': ['leaf']}]},
        {'layer': 2, 'name': 'Detail', 'nodes': [{'id': 'leaf', 'name': 'Detail', 'parent': 'branch'}]},
    ]}), encoding='utf-8')
    monkeypatch.setattr(catalog, '_domains_dir', lambda: domains)
    monkeypatch.setattr(catalog, '_chains_dir', lambda: chains)


def _insert_event(db_path, *, event_id: str, chain_node_id: str | None):
    connection.init_db()
    conn = connection.get_conn()
    try:
        conn.execute(
            """
            INSERT INTO research_event_v2
            (research_event_id, event_time, event_type, domain_id, theme_id, chain_node_id,
             universe_snapshot_id, scope_status, source_score_record_key, user_note, status,
             metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                "2026-08-14T09:30:00+08:00",
                "theme_push",
                "consumer_fixture",
                chain_node_id,
                chain_node_id,
                None,
                "scope_missing",
                None,
                None,
                "active",
                json.dumps({"theme_name": "测试题材"}),
                "2026-08-14T09:30:00+08:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()


def test_research_event_chain_returns_event_node_path_and_descendants(monkeypatch, tmp_path):
    db_path = tmp_path / "research-event-chain.db"
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: db_path)
    nodes = flatten_chain_nodes(load_domain_chain("consumer_fixture"))
    target = next(node for node in nodes if int(node.get("layer") or 0) == 1 and node.get("children"))
    _insert_event(db_path, event_id="re-chain-1", chain_node_id=target["node_id"])

    result = build_research_event_chain("re-chain-1")

    assert result["ok"] is True
    data = result["data"]
    assert data["version"] == "research_project_chain_v1"
    assert data["event_date"] == "2026-08-14"
    assert data["source_node_id"] == target["node_id"]
    assert data["source_node_path"][-1]["node_id"] == target["node_id"]
    assert data["node_count"] > 1
    assert any(node["node_id"] == target["node_id"] for node in data["nodes"])
    assert data["quality"]["future_data_used"] is False
    assert "chain_opportunity_snapshot_missing" in data["quality"]["blocking_reasons"]
    assert all(node["score_status"] == "missing" for node in data["nodes"])


def test_research_event_chain_does_not_fabricate_missing_chain_node(monkeypatch, tmp_path):
    db_path = tmp_path / "research-event-chain-missing.db"
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: db_path)
    _insert_event(db_path, event_id="re-chain-missing", chain_node_id="not-a-domain-node")

    result = build_research_event_chain("re-chain-missing")

    assert result["ok"] is True
    data = result["data"]
    assert data["nodes"] == []
    assert data["quality"]["status"] == "blocked"
    assert "research_event_chain_node_not_found" in data["quality"]["blocking_reasons"]


def test_research_event_chain_api_returns_read_only_contract(monkeypatch, tmp_path):
    db_path = tmp_path / "research-event-chain-api.db"
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: db_path)
    nodes = flatten_chain_nodes(load_domain_chain("consumer_fixture"))
    target = next(node for node in nodes if int(node.get("layer") or 0) >= 2)
    _insert_event(db_path, event_id="re-chain-api", chain_node_id=target["node_id"])

    response = TestClient(app).get("/api/v2/research/events/re-chain-api/chain")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["policy"]["read_only"] is True
    assert payload["data"]["policy"]["uses_llm"] is False


def test_research_event_chain_reads_only_exact_event_date_and_scope(monkeypatch, tmp_path):
    db_path = tmp_path / "research-event-chain-exact.db"
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: db_path)
    nodes = flatten_chain_nodes(load_domain_chain("consumer_fixture"))
    target = next(node for node in nodes if int(node.get("layer") or 0) >= 2)
    scope_id = "uv2-event-chain"
    _insert_event(db_path, event_id="re-chain-exact", chain_node_id=target["node_id"])

    conn = connection.get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             status, member_count, excluded_count, insufficient_data_count,
             quality_status, state_quality_status, state_observed_count, state_missing_count,
             state_degraded_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (scope_id, "BACKTEST_A", "v2", "A_SHARE", "2026-08-14", "2026-08-14T16:00:00+08:00",
             "completed", 1, 0, 0, "verified", "verified", 1, 0, 0),
        )
        for snapshot_id, snapshot_date, score in (
            ("chain-exact", "2026-08-14", 81.5),
            ("chain-future", "2026-08-15", 99.0),
        ):
            conn.execute(
                """
                INSERT INTO chain_opportunity_snapshot_v2
                (snapshot_id, domain_id, node_id, node_name, parent_node_id, layer, layer_name,
                 score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
                 total_score, rating, quality_status, score_json, source_quality_json,
                 evidence_refs_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (snapshot_id, "consumer_fixture", target["node_id"], target["name"], target.get("parent"),
                 target.get("layer"), target.get("layer_name"), CHAIN_OPPORTUNITY_SCORE_VERSION, scope_id,
                 "resolved", snapshot_date, f"{snapshot_date}T16:00:00+08:00", score, "strong", "passed",
                 json.dumps({"total_score": score, "quality_status": "passed"}),
                 "{}", "[]", f"{snapshot_date}T16:00:00+08:00", f"{snapshot_date}T16:00:00+08:00"),
            )
        conn.execute(
            "UPDATE research_event_v2 SET universe_snapshot_id=?, scope_status=? WHERE research_event_id=?",
            (scope_id, "resolved", "re-chain-exact"),
        )
        conn.commit()
    finally:
        conn.close()

    data = build_research_event_chain("re-chain-exact")["data"]

    assert data["universe_snapshot_id"] == scope_id
    assert data["quality"]["future_data_used"] is False
    assert data["scored_node_count"] == 1
    scored = [node for node in data["nodes"] if node["score_status"] == "available"]
    assert [node["node_id"] for node in scored] == [target["node_id"]]
    assert scored[0]["total_score"] == 81.5
    assert scored[0]["snapshot_date"] == "2026-08-14"
