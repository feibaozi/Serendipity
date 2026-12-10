from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.routing import Match


RETIRED_ROUTES = (
    ("GET", "/evidence/catalyst-preview"),
    ("GET", "/evidence/text-factors"),
    ("GET", "/evidence/text-factor-comparison"),
    ("GET", "/evidence/shadow-score"),
    ("POST", "/evidence/shadow-score/comparison"),
    ("GET", "/evidence/formal-score-readiness"),
    ("GET", "/evidence/formal-score-gray-design"),
    ("GET", "/evidence/formal-score-gray-preview"),
    ("POST", "/evidence/formal-score-gray-preview/batch"),
    ("POST", "/evidence/formal-score-impact"),
    ("POST", "/evidence/formal-action-impact"),
    ("GET", "/evidence/formal-action-candidates"),
    ("POST", "/evidence/formal-action-candidates"),
    ("POST", "/evidence/formal-action-candidates/old/enable"),
    ("POST", "/evidence/formal-action-candidates/old/rollback"),
    ("GET", "/evidence/formal-action-candidates/old/comparison"),
    ("POST", "/evidence/formal-action-candidates/observe"),
    ("GET", "/evidence/formal-action-candidates/historical-materialize"),
    ("POST", "/evidence/formal-action-candidates/formal-release"),
    ("GET", "/evidence/formal-action-candidates/formal-release"),
    ("GET", "/evidence/formal-action-candidates/formal-release/old"),
    ("POST", "/evidence/formal-action-candidates/formal-release/old/rollback"),
    ("GET", "/evidence/formal-consumer-switch-audit"),
    ("GET", "/evidence/formal-action-reader-readiness"),
    ("GET", "/evidence/formal-score-contract"),
    ("GET", "/evidence/text-scores/history"),
    ("GET", "/evidence/interpretations"),
    ("POST", "/evidence/interpretations"),
    ("GET", "/evidence/interpretations/old"),
    ("POST", "/evidence/relations"),
    ("POST", "/evidence/relations/old/review"),
    ("GET", "/signals/stocks/000001/trade-score/controlled-history"),
    ("GET", "/signals/stocks/000001/trade-score/controlled-backtest"),
    ("GET", "/research/daily-brief/controlled-preview"),
    ("GET", "/news-policy/object-readings"),
    ("POST", "/news-policy/object-readings"),
)


@pytest.fixture(scope="module")
def retirement_app():
    app = FastAPI()
    for name in ("evidence", "signals", "research", "news_policy", "object_graph"):
        module = importlib.import_module("app.api." + name)
        app.include_router(module.router, prefix="/api/v2")
    return app


@pytest.mark.parametrize("method,path", RETIRED_ROUTES)
def test_retired_routes_have_no_handler_or_openapi_contract(retirement_app, method, path):
    scope = {"type": "http", "method": method, "path": "/api/v2" + path, "root_path": ""}
    assert not any(route.matches(scope)[0] == Match.FULL for route in retirement_app.routes)
    assert method.lower() not in retirement_app.openapi()["paths"].get(scope["path"], {})


def test_retired_routes_return_not_found_or_method_not_allowed_without_writes(retirement_app, tmp_path):
    with TestClient(retirement_app) as client:
        for method, path in RETIRED_ROUTES:
            result = client.request(method, "/api/v2" + path, json={})
            assert result.status_code == (405 if path == "/evidence/relations" else 404), (method, path, result.text)
    assert not list(tmp_path.glob("*.db"))


def test_source_standard_results_and_protected_knowledge_routes_remain(retirement_app):
    paths = retirement_app.openapi()["paths"]
    for path, method in (
        ("/evidence/facts", "get"),
        ("/evidence/relations/{relation_id}/context", "get"),
        ("/evidence/knowledge-change-sets", "get"),
        ("/evidence/knowledge-patch-rollback", "post"),
        ("/evidence/vault-lint", "get"),
        ("/news-policy/archive/{news_id}", "get"),
        ("/object-graph/target-impacts", "get"),
        ("/object-graph/shared-impacts", "get"),
    ):
        assert method in paths["/api/v2" + path]


def test_protected_knowledge_imports_without_legacy_formal_stack():
    for name in ("daily_update", "obsidian_impact_summary", "knowledge_summary", "research_synthesis"):
        assert importlib.import_module("app.knowledge." + name)


def test_exclusive_formal_shadow_and_controlled_implementations_are_retired():
    app = Path(__file__).resolve().parents[1] / "app"
    for folder, pattern in (("evidence", "formal_score_*.py"), ("evidence", "formal_action_*.py"),
                            ("evidence", "shadow_*.py"), ("signals", "controlled_trade_signal_*.py")):
        assert not list((app / folder).glob(pattern))
    assert not (app / "research/controlled_daily_brief.py").exists()
    for name in ("catalysts/evidence_preview.py", "catalysts/evidence_materialization.py", "news_policy/readings.py"):
        assert not (app / name).exists()


def test_scheduler_has_no_legacy_catalyst_writer():
    from app.scheduler import runs

    assert "catalyst_event_update" not in runs.ALLOWED_TASKS
    assert not hasattr(runs, "_run_catalyst_event_update")
    assert not hasattr(runs, "materialize_catalyst_events_from_evidence_relations")


def test_market_and_chain_scores_do_not_read_or_weight_legacy_catalysts(monkeypatch):
    from app.themes import service, opportunities

    def forbidden(*args, **kwargs):
        pytest.fail("Current quantitative scores must not query the old catalyst store")

    monkeypatch.setattr(service, "list_catalyst_events", forbidden, raising=False)
    monkeypatch.setattr(opportunities, "list_catalyst_events", forbidden, raising=False)
    node = {"node_id": "leaf", "name": "Leaf", "a_share_tickers": ["000001"],
            "key_suppliers": ["Supplier"], "supply_data": {"supply_gap_pct": 20,
            "expansion_cycle_months": 12, "price_change_6m": 10, "domestic_substitution_rate": 30}}
    context = service.build_theme_dynamic_context("sample", node, fact_date="2026-09-10",
        news_feed_reader=lambda **_: {"ok": True, "data": {"articles": []}})
    assert "catalyst_signal" not in context
    result = service.compute_theme_mainline_score(node, dynamic_context=context)
    assert result["score_version"] == "theme_mainline_dynamic_v3"
    market = result["components"]["market_confirmation"]
    assert market["score_version"] == "theme_market_confirmation_v2"
    weights = {row["factor_id"]: row["weight"] for row in market["factors"]}
    assert set(weights) == {"stock_score_quality", "stock_momentum_breadth", "capital_flow_confirmation", "fact_quality"}
    assert weights["stock_score_quality"] == pytest.approx(0.30 / 0.85, abs=0.0001)
    chain = opportunities.compute_chain_opportunity_score(node, as_of="2026-09-10")
    assert chain["score_version"] == "chain_opportunity_rule_v2"
    weights = {row["factor_id"]: row["weight"] for row in chain["factors"]}
    assert len(weights) == 5 and "catalyst_distance" not in weights
    assert weights["bottleneck_strength"] == pytest.approx(0.25 / 0.90, abs=0.0001)


def test_missing_market_context_uses_current_partial_formula_not_static_v0():
    from app.themes.service import compute_theme_mainline_score

    result = compute_theme_mainline_score({"node_id": "leaf", "name": "Leaf"})
    assert result["score_version"] == "theme_mainline_dynamic_v3"
    assert result["components"]["market_confirmation"]["quality_status"] == "partial"
    with pytest.raises(ValueError, match="theme_dynamic_context"):
        compute_theme_mainline_score({"node_id": "leaf"}, dynamic_context={"context_version": "obsolete"})


def test_theme_stage_is_quantitative_only_and_renormalizes_remaining_weights():
    from app.themes.stages import compute_theme_stage

    history = [{"snapshot_date": day, "total_score": value, "source_quality": {}}
               for day, value in (("2026-09-01", 60), ("2026-09-10", 70))]
    result = compute_theme_stage(history, as_of="2026-09-10")
    assert result["stage_version"] == "theme_stage_rule_v2"
    assert set(result["weights"]) == {"current_score", "momentum_5d"}
    assert result["stage_score"] == pytest.approx((70 * 0.60 + 100 * 0.25) / 0.85, abs=0.0001)
    assert "catalyst_score" not in result["features"]


def test_knowledge_legacy_reader_has_no_numeric_writer_or_adjustment():
    from app.evidence import formal_text_input, text_scores

    assert callable(formal_text_input.build_text_formal_input)
    assert callable(text_scores.calculate_text_evidence_scores)
    assert not hasattr(formal_text_input, "materialize_daily_text_formal_inputs")
    assert not hasattr(formal_text_input, "apply_text_formal_adjustment")
    assert not hasattr(text_scores, "materialize_text_evidence_scores")
    assert not hasattr(text_scores, "list_text_evidence_score_history")
    import inspect
    assert "persist" not in inspect.signature(formal_text_input.build_text_formal_input).parameters


def test_obsolete_numeric_tables_are_not_recreated_in_a_new_database(monkeypatch, tmp_path):
    from app.db import connection

    db = tmp_path / "retired-schema.db"
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: db)
    connection.init_db()
    conn = connection.get_conn()
    try:
        assert conn.execute("PRAGMA database_list").fetchone()[2] == str(db)
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not names.intersection({"text_evidence_score_snapshot_v1", "formal_action_candidate_snapshot_v1",
            "formal_action_reader_release_v1", "historical_formal_action_materialization_v1"})
        assert {"raw_evidence_v2", "knowledge_change_set_v2", "standard_text_relation_v2"} <= names
    finally:
        conn.close()
