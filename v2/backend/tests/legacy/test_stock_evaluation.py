from datetime import datetime, timezone

import pytest

from app.stock_research import evaluation


@pytest.fixture
def local_inputs(monkeypatch):
    calls = {"profile": [], "facts": []}
    monkeypatch.setattr(evaluation, "_trade_date_at", lambda cutoff: "2026-09-10")
    monkeypatch.setattr(evaluation, "resolve_universe_scope", lambda identity: {
        "status": "resolved", "universe_snapshot_id": identity, "trade_date": "2026-09-10"})
    monkeypatch.setattr(evaluation, "domain_context", lambda domain: ([
        {"node_id": "n1", "name": "First", "a_share_tickers": ["000001.SZ"]},
        {"node_id": "n2", "name": "Second", "a_share_tickers": ["000001.SZ"]}], "hash-a"))

    def profile(code, cutoff, trade_date, lookback_days, published_daily_reader=None):
        calls["profile"].append((code, cutoff, trade_date))
        return {"ok": True, "data": {"symbol": code, "profile_at": cutoff,
            "identity": {"stock_code": code, "stock_name": "Historical name"},
            "daily_summary": {"latest_date": trade_date}, "source_summary": [],
            "quote": {}, "financial_summary": {}, "quality_flags": []}}

    def facts(**kwargs):
        calls["facts"].append(kwargs)
        return {"trade_date": kwargs["trade_date"], "layers": {}, "quality_status": "partial"}

    monkeypatch.setattr(evaluation, "_local_profile", profile)
    monkeypatch.setattr(evaluation, "get_fact_evidence", facts)
    monkeypatch.setattr(evaluation, "_signal_inputs", lambda *args: {})
    return calls


def test_one_profile_and_fact_read_for_fact_fit_and_signal(local_inputs):
    result = evaluation.evaluate_stock("000001.SZ", as_of="2026-09-12T18:00:00+08:00",
        universe_snapshot_id="uv-a", domain_id="solar", chain_node_id="n2")
    data = result["data"]
    assert result["ok"] is True
    assert len(local_inputs["profile"]) == len(local_inputs["facts"]) == 1
    assert data["context"]["trade_date"] == "2026-09-10"
    assert data["context"]["analysis_cutoff"] == "2026-09-12T10:00:00+00:00"
    assert data["fact_score"]["score_version"] == "stock_fact_rule_v2"
    assert data["research_fit"]["score_version"] == "stock_alpha_rule_v1"
    assert data["research_fit"]["context"]["chain_node_id"] == "n2"
    assert data["signal"] is None
    assert "signal_inputs_missing" in data["quality"]["missing_inputs"]


def test_ambiguous_node_never_selects_first_and_preserves_fact_score(local_inputs):
    data = evaluation.evaluate_stock("000001", as_of="2026-09-10T16:00:00+08:00",
        universe_snapshot_id="uv-a", domain_id="solar")["data"]
    assert data["fact_score"] is not None and data["research_fit"] is None
    assert data["context"]["research_status"] == "selection_required"
    assert [n["node_id"] for n in data["context"]["node_options"]] == ["n1", "n2"]


def test_no_domain_means_fact_only_not_neutral_research_or_signal(local_inputs):
    data = evaluation.evaluate_stock("000001", as_of="2026-09-10T16:00:00+08:00",
        universe_snapshot_id="uv-a")["data"]
    assert data["fact_score"] is not None
    assert data["research_fit"] is data["signal"] is None
    assert data["context"]["research_status"] == "not_applicable"


def test_scope_date_mismatch_is_rejected_before_loading_profile(local_inputs, monkeypatch):
    monkeypatch.setattr(evaluation, "resolve_universe_scope", lambda identity: {
        "status": "resolved", "trade_date": "2026-09-09", "universe_snapshot_id": identity})
    with pytest.raises(ValueError, match="universe.*trade_date"):
        evaluation.evaluate_stock("000001", as_of="2026-09-10T16:00:00+08:00", universe_snapshot_id="uv-old")
    assert not local_inputs["profile"]


def test_expected_day_missing_does_not_treat_previous_close_as_current(local_inputs, monkeypatch):
    original = evaluation._local_profile
    def missing(*args):
        result = original(*args)
        result["data"]["daily_summary"]["latest_date"] = "2026-09-09"
        return result
    monkeypatch.setattr(evaluation, "_local_profile", missing)
    data = evaluation.evaluate_stock("000001", as_of="2026-09-10T16:00:00+08:00",
        universe_snapshot_id="uv-a")["data"]
    assert data["fact_score"] is data["research_fit"] is data["signal"] is None
    assert data["quality"]["status"] == "blocked"
    assert "stock_daily_expected_date_missing" in data["quality"]["missing_inputs"]
