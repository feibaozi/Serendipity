from fastapi.testclient import TestClient

from app.db import connection
from app.main import app
from app.signals.trade_execution import (
    TRADE_SIGNAL_SCORE_VERSION,
    compute_trade_signal_score,
    list_trade_signal_snapshots,
    persist_trade_signal_snapshot,
)


def _alpha() -> dict:
    return {
        "score_version": "stock_alpha_rule_v1",
        "score_type": "stock_alpha",
        "as_of": "2026-08-15T15:00:00+08:00",
        "total_score": 82,
        "quality_status": "passed",
        "source_quality": {"quality_status": "passed", "coverage_pct": 100},
        "factors": [
            {"factor_id": "capital_behavior", "score": 80},
        ],
    }


def test_trade_signal_is_weighted_explainable_and_candidate():
    result = compute_trade_signal_score(
        alpha_score=_alpha(),
        market_environment={"total_score": 78, "quality_status": "passed"},
        theme_stage={
            "stage_label": "主线",
            "stage_score": 76,
            "quality_status": "passed",
            "score_version": "theme_mainline_dynamic_v3",
            "stage_version": "theme_stage_rule_v2",
        },
        context={"crowding_control_score": 72, "domain_id": "demo", "theme_id": "theme-a"},
    )

    assert result["score_version"] == TRADE_SIGNAL_SCORE_VERSION
    assert result["total_score"] >= 75
    assert result["action_label"] == "candidate"
    assert len(result["factors"]) == 6
    assert result["formula"]
    assert result["source_quality"]["quality_status"] == "passed"
    assert "risk_reward" in result["proxy_factor_ids"]
    assert all("status" in rule for rule in result["action_rules"])


def test_trade_signal_marks_missing_inputs_and_does_not_promote_to_candidate():
    result = compute_trade_signal_score(alpha_score=_alpha())

    assert result["quality_status"] == "partial"
    assert {"market_adjustment", "timing", "crowding_control"}.issubset(set(result["missing_items"]))
    assert result["action_label"] in {"observe", "track", "research"}


def test_trade_signal_excludes_individual_financial_boundary():
    alpha = {
        **_alpha(),
        "total_score": None,
        "input_status": "individual_boundary",
        "quality_status": "individual_boundary",
        "source_quality": {
            "quality_status": "individual_boundary",
            "input_status": "individual_boundary",
            "boundary_cells": [{"report_period": "2026-06-30", "field": "netprofit_yoy"}],
        },
    }

    result = compute_trade_signal_score(
        alpha_score=alpha,
        market_environment={"total_score": 90, "quality_status": "passed"},
        context={"domain_id": "demo", "theme_id": "theme-a"},
    )

    assert result["input_status"] == "individual_boundary"
    assert result["quality_status"] == "individual_boundary"
    assert result["total_score"] is None
    assert result["action_label"] == "excluded"
    assert result["factors"] == []


def test_trade_signal_records_v2_theme_linkage():
    result = compute_trade_signal_score(
        alpha_score=_alpha(),
        market_environment={"total_score": 78, "quality_status": "passed"},
        theme_stage={
            "stage_label": "主线",
            "stage_score": 76,
            "quality_status": "passed",
            "score_version": "theme_mainline_dynamic_v3",
            "stage_version": "theme_stage_rule_v2",
        },
        context={"crowding_control_score": 72, "domain_id": "demo", "theme_id": "theme-a"},
    )

    assert result["linkage"]["status"] == "aligned"
    assert result["source_quality"]["theme_score_version"] == "theme_mainline_dynamic_v3"
    assert "theme_score_version" not in result["missing_items"]


def test_trade_signal_preserves_formal_text_adjustments():
    alpha = {
        **_alpha(),
        "text_adjustment": {
            "status": "applied",
            "effective_adjustment": 2.5,
            "relation_count": 1,
            "snapshot_count": 3,
            "evidence_ids": ["evidence-1"],
        },
    }
    result = compute_trade_signal_score(
        alpha_score=alpha,
        market_environment={"total_score": 78, "quality_status": "passed"},
        theme_stage={
            "stage_label": "主线",
            "stage_score": 76,
            "quality_status": "passed",
            "score_version": "theme_mainline_dynamic_v3",
            "stage_version": "theme_stage_rule_v2",
        },
        context={"crowding_control_score": 72, "domain_id": "demo", "theme_id": "theme-a"},
    )

    assert result["text_adjustments"]["alpha"]["effective_adjustment"] == 2.5
    assert result["source_quality"]["text_adjustments"]["alpha"]["evidence_ids"] == ["evidence-1"]


def test_trade_signal_snapshot_is_idempotent_and_scope_isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "trade-signal.db")
    score = compute_trade_signal_score(
        alpha_score=_alpha(),
        market_environment={"total_score": 70, "quality_status": "passed"},
        theme_stage={"stage_score": 70, "quality_status": "passed"},
        context={"domain_id": "demo", "theme_id": "theme-a", "crowding_control_score": 70},
    )
    first = persist_trade_signal_snapshot("000001", score, stock_name="平安银行", domain_id="demo", theme_id="theme-a")
    second = persist_trade_signal_snapshot("000001", score, stock_name="平安银行", domain_id="demo", theme_id="theme-a")
    scoped = persist_trade_signal_snapshot(
        "000001",
        score,
        stock_name="平安银行",
        domain_id="demo",
        theme_id="theme-a",
        universe_snapshot_id="scope-a",
    )

    assert first["snapshot_id"] == second["snapshot_id"]
    assert scoped["snapshot_id"] != first["snapshot_id"]
    assert list_trade_signal_snapshots("000001", domain_id="demo", theme_id="theme-a")["snapshot_count"] == 1
    assert list_trade_signal_snapshots("000001", domain_id="demo", theme_id="theme-a", universe_snapshot_id="scope-a")["snapshot_count"] == 1


def test_trade_signal_api_reuses_dated_evaluation(monkeypatch, tmp_path):
    from app.api import signals as api_signals
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "signal-api.db")
    calls = []
    monkeypatch.setattr(api_signals, "evaluate_stock", lambda symbol, **kw: calls.append(kw) or {
        "ok": True, "data": {"research_fit": {"total_score": 70},
        "signal": {"action_label": "track", "score_version": TRADE_SIGNAL_SCORE_VERSION}}})
    response = TestClient(app).get("/api/v2/signals/stocks/000001/trade-score", params={
        "as_of": "2026-09-10T16:00:00+08:00", "domain_id": "demo", "chain_node_id": "node"})
    assert response.json()["data"]["signal"]["action_label"] == "track"
    assert len(calls) == 1 and calls[0]["chain_node_id"] == "node"
    assert calls[0]["as_of"] == "2026-09-10T16:00:00+08:00"


def test_trade_signal_snapshot_api_does_not_persist_financial_boundary(monkeypatch, tmp_path):
    from app.api import signals as api_signals
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "signal-boundary.db")
    monkeypatch.setattr(api_signals, "evaluate_stock", lambda *args, **kw: {"ok": True, "data": {
        "research_fit": {"total_score": None, "input_status": "individual_boundary"},
        "signal": None, "quality": {"status": "individual_boundary"}}})
    monkeypatch.setattr(api_signals, "persist_trade_signal_snapshot", lambda *args, **kw: (_ for _ in ()).throw(AssertionError("must not persist")))
    response = TestClient(app).post("/api/v2/signals/stocks/002731/trade-score/snapshot?domain_id=demo")
    assert response.json()["ok"] is True
    assert response.json()["data"]["signal"] is None
    assert response.json()["data"]["snapshot"] is None

