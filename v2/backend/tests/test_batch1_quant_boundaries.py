from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest


@pytest.fixture(autouse=True)
def isolated_backend(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "batch1.db")
    from app.domains import catalog
    from app.evidence import formal_text_input
    from app.scoring import explainable
    from app.themes import opportunities, service

    monkeypatch.setattr(catalog, "get_project_root", lambda: tmp_path)
    monkeypatch.setattr(service, "load_domain_config", lambda _: {})
    monkeypatch.setattr(opportunities, "load_domain_config", lambda _: {})

    def forbidden(*args, **kwargs):
        pytest.fail("Quantitative computations must not read or apply legacy text inputs")

    for module in (formal_text_input, explainable, service, opportunities):
        for name in ("build_text_formal_input", "apply_text_formal_adjustment"):
            monkeypatch.setattr(module, name, forbidden, raising=False)


def assert_base_total(score):
    expected = round(sum(round(f["score"] * f["weight"], 4) for f in score["factors"]), 4)
    assert score["total_score"] == pytest.approx(expected)
    assert "text_adjustment" not in score
    assert "text_formal_input" not in score


def node(node_id="leaf", tickers=None):
    return {
        "node_id": node_id,
        "name": node_id,
        "layer": 3,
        "a_share_tickers": tickers or ["000001"],
        "key_suppliers": ["Supplier"],
        "supply_data": {
            "supply_gap_pct": 25,
            "expansion_cycle_months": 24,
            "price_change_6m": 18,
            "domestic_substitution_rate": 20,
            "supplier_concentration": "high",
            "sanctions_risk": True,
        },
    }


@pytest.mark.parametrize("dated", [False, True])
def test_stock_alpha_keeps_base_rules_without_text_reads(dated):
    from app.scoring.explainable import compute_stock_alpha_score, compute_stock_fact_score

    profile = {
        "symbol": "000001",
        "daily_summary": {"return_20d": 25, "return_60d": 40},
        "quote": {"amount": 3_000_000, "pct_change": 6},
        "financial_summary": {"roe": 20, "netprofit_yoy": 40, "debt_to_assets": 20},
        "source_summary": [{"ok": True, "source_id": "test"}],
    }
    if dated:
        profile["as_of_date"] = "2026-10-23"
    score = compute_stock_alpha_score(
        profile, context={"mapped_to_chain": True, "role": "leader", "valuation_score": 80},
    )
    assert score["total_score"] == 90.75
    assert score["score_version"] == "stock_alpha_rule_v1"
    assert len(score["factors"]) == 7
    assert_base_total(score)
    simple = compute_stock_fact_score(profile, {})
    assert simple["total_score"] == 64.8333
    assert_base_total(simple)


def test_theme_context_and_mainline_ignore_legacy_input():
    from app.themes import service

    context = service.build_theme_dynamic_context(
        "test", node(), fact_date="2026-10-23",
        news_feed_reader=lambda **_: {"ok": True, "data": {"articles": []}},
    )
    assert "text_formal_input" not in context
    score = service.compute_theme_mainline_score(node(), dynamic_context=context)
    assert_base_total(score)
    assert_base_total(score["components"]["industrial_logic"])
    market = score["components"]["market_confirmation"]
    assert market["total_score"] == pytest.approx(50, abs=0.001)
    assert_base_total(market)
    contaminated = deepcopy(context)
    contaminated["text_formal_input"] = {"status": "ready", "total_score": 100, "adjustment": 5}
    repeated = service.compute_theme_mainline_score(node(), dynamic_context=contaminated)
    assert repeated["total_score"] == score["total_score"]
    assert repeated["factors"] == score["factors"]
    for component in score["components"]:
        assert repeated["components"][component]["factors"] == score["components"][component]["factors"]


def test_chain_listing_preserves_leaf_rules_and_weighted_aggregation(monkeypatch):
    from app.themes import opportunities
    from app.object_graph import service as graph_service

    leaves = [node("leaf-a"), node("leaf-b", ["000002", "000003"])]
    leaves[1]["supply_data"]["price_change_6m"] = -10
    parent = {"node_id": "parent", "name": "Parent", "children": ["leaf-a", "leaf-b"]}
    monkeypatch.setattr(graph_service, "domain_context", lambda _: ([parent, *leaves], "test-config"))
    monkeypatch.setattr(opportunities, "load_domain_chain", lambda _: {})
    monkeypatch.setattr(opportunities, "flatten_chain_nodes", lambda _: [parent, *leaves])
    scores = opportunities.list_chain_opportunities("test", as_of="2026-10-23")
    actual = {s["node_id"]: s for s in scores["opportunities"]}
    assert len(actual) == 3
    for leaf in leaves:
        expected = opportunities.compute_chain_opportunity_score(leaf, as_of="2026-10-23")
        expected["source_quality"]["config_hash"] = "test-config"
        expected["as_of"] = "2026-10-23T15:59:59+00:00"
        assert actual[leaf["node_id"]] == expected
        assert_base_total(expected)
        assert not any(f["factor_id"] == "catalyst_distance" for f in expected["factors"])
    aggregate = actual["parent"]
    for factor in aggregate["factors"]:
        values = [next(f["score"] for f in actual[leaf["node_id"]]["factors"] if f["factor_id"] == factor["factor_id"]) for leaf in leaves]
        assert factor["score"] == pytest.approx(round((values[0] + values[1] * 2) / 3, 4))
    assert_base_total(aggregate)


def test_retired_routes_and_numeric_history_are_absent():
    from fastapi import FastAPI
    from app.api.evidence import router
    app = FastAPI()
    app.include_router(router)
    paths = app.openapi()["paths"]
    prefix = router.prefix
    retired = ["/text-scores", "/text-scores/history", "/text-scores/materialize", "/text-formal-input", "/text-formal-input/daily"]
    for path in retired:
        assert prefix + path not in paths
        assert all(route.path != prefix + path for route in router.routes)
    assert "get" in paths[prefix + "/facts"]


def test_automatic_tick_explicitly_pins_daily_closeout(monkeypatch):
    from app.scheduler import runtime

    now = datetime(2026, 10, 23, 18, tzinfo=ZoneInfo("Asia/Shanghai"))
    monkeypatch.setattr(runtime, "_local_now", lambda: now)
    runtime._update_runtime(enabled=1, next_run_at="2026-10-23T17:30:00+08:00")
    created = []
    executed = []

    def create(**kwargs):
        created.append(kwargs)
        return {"run_id": "isolated-run"}

    monkeypatch.setattr(runtime, "create_daily_run", create)
    monkeypatch.setattr(runtime, "execute_daily_run", executed.append)
    state = runtime.SchedulerRuntime().tick_once()
    assert created == [{"symbols": [], "full_market": True, "task_names": None, "profile": "daily_closeout"}]
    assert executed == ["isolated-run"]
    assert state["last_error"] is None
    assert state["last_run_id"] == "isolated-run"
