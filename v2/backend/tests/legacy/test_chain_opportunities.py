from __future__ import annotations

import sqlite3
import pytest

from fastapi.testclient import TestClient

from app.db import connection
from app.main import app
from app.themes.opportunities import (
    CHAIN_OPPORTUNITY_WEIGHTS,
    _aggregate_chain_opportunity_score,
    compute_chain_opportunity_score,
    list_chain_opportunities,
    persist_chain_opportunity_snapshot,
)
from app.themes import opportunities as opportunities_module


@pytest.fixture(autouse=True)
def isolated_chain_configuration(monkeypatch):
    from app.object_graph import service
    root = {"node_id": "root", "name": "Root", "layer": 0, "children": ["mid", "node-b"]}
    middle = {"node_id": "mid", "name": "Middle", "layer": 1, "parent": "root", "children": ["node-a"]}
    first = {**_node(), "parent": "mid"}
    second = {**_node(), "node_id": "node-b", "parent": "root", "supply_data": {**_node()["supply_data"], "price_change_6m": -10}}
    monkeypatch.setattr(service, "domain_context", lambda _: ([root, middle, first, second], "test-config"))
    monkeypatch.setattr(opportunities_module, "load_domain_config", lambda _: {})
    monkeypatch.setattr(opportunities_module, "load_domain_chain", lambda _: {})
    monkeypatch.setattr(opportunities_module, "flatten_chain_nodes", lambda _: [root, middle, first, second])


def _node() -> dict:
    return {
        "node_id": "node-a",
        "name": "节点 A",
        "layer": 2,
        "layer_name": "中游",
        "parent": "root",
        "a_share_tickers": ["000001.SZ"],
        "a_share_names": ["示例公司"],
        "key_suppliers": ["示例供应商"],
        "supply_data": {
            "supply_gap_pct": 25,
            "expansion_cycle_months": 24,
            "price_change_6m": 18,
            "domestic_substitution_rate": 20,
            "supplier_concentration": "high",
            "sanctions_risk": True,
        },
    }


def test_chain_opportunity_score_is_weighted_and_explainable():
    result = compute_chain_opportunity_score(
        _node(),
        as_of="2026-08-15",
    )

    assert result["score_version"] == "chain_opportunity_rule_v2"
    assert sum(CHAIN_OPPORTUNITY_WEIGHTS.values()) == pytest.approx(1)
    assert len(result["factors"]) == 5
    assert result["quality_status"] == "passed"
    assert result["source_quality"]["proxy_factor_ids"] == ["profit_transmission", "price_elasticity"]
    assert all(ref["type"] != "catalyst_event" for ref in result["evidence_refs"])
    assert "catalyst_distance" not in result["weights"]


def test_chain_opportunity_score_marks_missing_inputs():
    result = compute_chain_opportunity_score(
        {"node_id": "empty", "name": "空节点", "supply_data": {}},
        as_of="2026-08-15",
    )

    assert result["quality_status"] == "partial"
    assert set(result["missing_items"]) == {
        "bottleneck_strength",
        "profit_transmission",
        "price_elasticity",
        "substitution_space",
        "a_share_mapping",
    }


def test_chain_opportunity_has_no_catalyst_factor_or_neutral_placeholder():
    result = compute_chain_opportunity_score(_node(), as_of="2026-08-15")
    assert "catalyst_distance" not in result["weights"]
    assert "catalyst_distance" not in result["missing_items"]


def test_reference_only_node_does_not_block_a_share_chain():
    result = compute_chain_opportunity_score(
        {
            "node_id": "overseas-node",
            "name": "海外参考",
            "layer": 2,
            "mapping_scope": "overseas_reference",
            "a_share_tickers": [],
            "key_suppliers": [],
            "international_mapping": {"Supplier A": "reference evidence"},
            "supply_data": {
                "supply_gap_pct": 20,
                "expansion_cycle_months": 12,
                "price_change_6m": 5,
                "domestic_substitution_rate": 60,
                "supplier_concentration": "medium",
                "sanctions_risk": False,
            },
        },
        as_of="2026-08-15",
    )

    assert result["quality_status"] == "passed"
    assert result["source_quality"]["reference_only"] is True
    assert result["source_quality"]["mapping_scope"] == "overseas_reference"
    assert "a_share_mapping" not in result["missing_items"]


@pytest.mark.parametrize('materials', [
    {'international_mapping': ['HBM supplier reference']},
    {'stocks': {'overseas': ['Supplier A', 'Supplier B']}},
])
def test_reference_materials_from_saved_chain_are_consumed(materials):
    node = {**_node(), 'mapping_scope': 'overseas_reference',
            'a_share_tickers': [], 'key_suppliers': [], 'raw_node': materials}
    result = compute_chain_opportunity_score(node, as_of='2026-10-23')
    assert result['quality_status'] == 'passed'
    assert result['source_quality']['reference_evidence_count'] > 0
    assert 'profit_transmission' not in result['missing_items']


def test_empty_reference_labels_do_not_count_as_materials():
    result = compute_chain_opportunity_score({
        **_node(), 'mapping_scope': 'overseas_reference', 'a_share_tickers': [],
        'key_suppliers': [], 'raw_node': {'international_mapping': ['', ' '],
                                       'stocks': {'overseas': ['']}},
    }, as_of='2026-10-23')
    assert 'profit_transmission' in result['missing_items']


def test_reference_only_node_with_reference_evidence_can_omit_local_supply_facts():
    result = compute_chain_opportunity_score(
        {
            "node_id": "reference-node",
            "name": "海外参考节点",
            "layer": 2,
            "mapping_scope": "non_a_share_reference",
            "international_mapping": ["公开监管登记"],
            "key_suppliers": ["参考供应商"],
            "a_share_tickers": [],
            "supply_data": {},
        },
        as_of="2026-08-15",
    )

    assert result["quality_status"] == "passed"
    assert result["missing_items"] == []
    assert set(result["source_quality"]["reference_neutral_factors"]) == {
        "bottleneck_strength",
        "price_elasticity",
        "substitution_space",
    }


def test_chain_opportunity_score_uses_domain_weights_and_exposes_provenance():
    overrides = {
        "chain_opportunity_v2": {
            "bottleneck_strength": 0.50,
            "profit_transmission": 0.10,
            "price_elasticity": 0.10,
            "substitution_space": 0.10,
            "a_share_mapping": 0.20,
        },
    }

    result = compute_chain_opportunity_score(
        _node(),
        as_of="2026-08-15",
        scoring_overrides=overrides,
    )

    assert result["weights"]["bottleneck_strength"] == 0.5
    assert result["factors"][0]["weight"] == 0.5
    assert result["source_quality"]["weight_source"] == "domain_config"
    assert result["source_quality"]["weight_section"] == "chain_opportunity_v2"
    assert result["source_quality"]["ignored_weight_keys"] == []
    assert "瓶颈强度×50%" in result["formula"]


def test_aggregate_chain_opportunity_uses_domain_weights():
    overrides = {
        "chain_opportunity_v2": {
            "bottleneck_strength": 0.50,
            "profit_transmission": 0.10,
            "price_elasticity": 0.10,
            "substitution_space": 0.10,
            "a_share_mapping": 0.20,
        },
    }
    factor_rows = [
        {"factor_id": factor_id, "label": factor_id, "score": 60, "missing": False}
        for factor_id in CHAIN_OPPORTUNITY_WEIGHTS
    ]
    descendants = [
        {"node_id": "leaf-a", "factors": factor_rows, "a_share_tickers": ["000001"], "quality_status": "passed", "source_quality": {}},
        {"node_id": "leaf-b", "factors": factor_rows, "a_share_tickers": ["000002"], "quality_status": "passed", "source_quality": {}},
    ]

    result = _aggregate_chain_opportunity_score(
        {"node_id": "root", "name": "根节点", "layer": 0},
        descendants,
        as_of="2026-08-15",
        scoring_overrides=overrides,
    )

    assert result["weights"]["bottleneck_strength"] == 0.5
    assert result["factors"][0]["weight"] == 0.5
    assert result["source_quality"]["weight_source"] == "domain_config"
    assert result["source_quality"]["weight_section"] == "chain_opportunity_v2"


def test_chain_opportunity_snapshot_is_idempotent(monkeypatch, tmp_path):
    db_path = tmp_path / "chain-opportunity.db"
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: db_path)
    result = list_chain_opportunities("demo", as_of="2026-08-15")["opportunities"][0]
    first = persist_chain_opportunity_snapshot("demo", result)
    second = persist_chain_opportunity_snapshot("demo", result)

    assert first["snapshot_id"] == second["snapshot_id"]
    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM chain_opportunity_snapshot_v2").fetchone()[0]
    finally:
        conn.close()
    assert count == 1


def test_chain_opportunity_api_returns_explainable_rows(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "chain-opportunity-api.db")
    response = TestClient(app).get("/api/v2/domains/minor_metals_all/chain-opportunities?limit=2&as_of=2026-08-14")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert len(payload["data"]["opportunities"]) == 2
    assert payload["data"]["opportunities"][0]["factors"]


def test_chain_opportunity_fact_coverage_api_contract(monkeypatch):
    from app.api import domains as api_domains

    monkeypatch.setattr(
        api_domains,
        "get_chain_opportunity_fact_coverage",
        lambda domain_id, node_id, trade_date=None: {
            "ok": True,
            "data": {
                "domain_id": domain_id,
                "node_id": node_id,
                "node_name": "节点 A",
                "fact_coverage": {"trade_date": trade_date or "2026-08-14", "status": "partial", "layers": []},
            },
            "error": None,
        },
    )

    response = TestClient(app).get(
        "/api/v2/domains/demo/chain-opportunities/node-a/fact-coverage?trade_date=2026-08-14"
    )

    assert response.status_code == 200
    assert response.json()["data"]["fact_coverage"]["status"] == "partial"


def test_container_nodes_aggregate_leaf_opportunities():
    result = list_chain_opportunities("minor_metals_all", limit=200, as_of="2026-08-14")
    containers = [
        item for item in result["opportunities"]
        if int(item.get("layer") or 0) <= 1
    ]

    assert containers
    assert all(item["source_quality"]["aggregated"] is True for item in containers)
    assert all(item["source_quality"]["descendant_count"] > 0 for item in containers)
    assert len({item["total_score"] for item in containers}) > 1
    assert all(item["total_score"] > 41.25 for item in containers)


def test_chain_opportunity_list_never_reads_retired_text_adjustment(monkeypatch):
    monkeypatch.setattr(
        opportunities_module,
        "build_text_formal_input",
        lambda **_: (_ for _ in ()).throw(AssertionError("retired text input must not be read")),
        raising=False,
    )

    result = list_chain_opportunities("minor_metals_all", limit=1, as_of="2026-08-14")

    assert result["opportunities"]
    score = result["opportunities"][0]
    assert "text_adjustment" not in score
    assert "base_total_score" not in score
    assert score["total_score"] == round(sum(round(f["score"] * f["weight"], 4) for f in score["factors"]), 4)
