from dataclasses import replace

import pytest

from app.db import connection
from app.evidence import repository
from app.scoring import snapshots
from app.scoring.context import StockEvaluationContext


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scores.db")
    connection.init_db()
    scope = lambda value: {"status": "resolved", "universe_snapshot_id": value, "trade_date": "2026-09-10"}
    monkeypatch.setattr(repository, "resolve_universe_scope", scope)
    monkeypatch.setattr(snapshots, "resolve_universe_scope", scope)
    return StockEvaluationContext("000001", "research_fit", "stock_alpha_rule_v1",
                                  "2026-09-10T16:00:00+08:00", "2026-09-10", "uv-test",
                                  "solar", "inverter", "config-a")


def score(context, value=70):
    return {"stock_code": context.stock_code, "score_version": context.score_version, "total_score": value,
            "factors": [{"factor_id": "growth", "contribution": value, "evidence": [
                {"source_id": "fixture/financial", "latest_date": "2026-09-09"}]}]}


def save(context, value=70):
    evidence = repository.persist_stock_score_evidence("000001", {"symbol": "000001"}, score(context, value), context=context)
    snapshot = snapshots.persist_stock_score_snapshot("000001", score(context, value), context=context,
                                                      evidence_record_key=evidence["score_record_key"])
    assert snapshot["snapshot_id"] == evidence["score_record_key"] == context.record_key


@pytest.mark.parametrize("reverse", [False, True])
def test_full_identity_isolates_writes_in_both_orders(store, reverse):
    contexts = [store, replace(store, domain_id="other"), replace(store, chain_node_id="other"),
                replace(store, config_hash="config-b"), replace(store, analysis_cutoff="2026-09-10T08:00:01+00:00")]
    for i in reversed(range(5)) if reverse else range(5):
        save(contexts[i], 60 + i)
    for i, context in enumerate(contexts):
        assert repository.get_stock_score_evidence(context)["evidence"][0]["contribution_score"] == 60 + i
        assert snapshots.list_stock_score_snapshots(context)["snapshots"][-1]["total_score"] == 60 + i


def test_retry_replaces_only_exact_context(store):
    save(store)
    other = replace(store, config_hash="other")
    save(other, 80)
    save(store, 90)
    assert repository.get_stock_score_evidence(store)["evidence"][0]["contribution_score"] == 90
    assert repository.get_stock_score_evidence(other)["evidence"][0]["contribution_score"] == 80


def test_no_generic_latest_or_future_history(store):
    save(store)
    assert repository.get_stock_score_evidence(replace(store, domain_id="other")) is None
    assert snapshots.list_stock_score_snapshots(replace(store, analysis_cutoff="2026-09-10T07:59:59+00:00"))["snapshots"] == []


@pytest.mark.parametrize("mismatch", ["stock", "version", "evidence"])
def test_mismatch_rejected_before_write(store, mismatch):
    value = score(store)
    if mismatch == "version":
        value["score_version"] = "wrong"
    with pytest.raises(ValueError):
        snapshots.persist_stock_score_snapshot("000002" if mismatch == "stock" else "000001", value,
            context=store, evidence_record_key="wrong" if mismatch == "evidence" else None)


def test_historical_consumer_does_not_borrow_other_kind_domain_node_config_or_future(store, monkeypatch):
    from app.object_graph import service
    monkeypatch.setattr(service, "domain_context", lambda domain: ([{"node_id": "inverter", "a_share_tickers": ["000001"]}], "config-a"))
    row = {**store.to_dict(), "total_score": 70}
    candidates = [row, {**row, "score_kind": "fact"}, {**row, "domain_id": "other"},
                  {**row, "chain_node_id": "other"}, {**row, "config_hash": "other"},
                  {**row, "analysis_cutoff": "2026-09-11T08:00:00+00:00"}]
    assert snapshots.current_research_rows(candidates, "solar", store.analysis_cutoff) == [row]


def test_nested_score_context_mismatch_is_rejected(store):
    value = {**score(store), "evaluation_context": replace(store, domain_id="other").to_dict()}
    with pytest.raises(ValueError, match="payload"):
        snapshots.persist_stock_score_snapshot("000001", value, context=store)


def test_signal_replay_never_reads_later_same_day_research_score(store):
    from app.signals.historical_recompute import _recompute_one
    signal = {"stock_code": "000001", "chain_node_id": "inverter", "theme_id": "inverter",
              "as_of": store.analysis_cutoff}
    result = _recompute_one(signal, market_environment={},
        stock_by_code={("000001", "inverter"): {"analysis_cutoff": "2026-09-10T09:00:00+00:00"}},
        stage_by_theme={"inverter": {}}, chain_by_node={"inverter": {}})
    assert result["status"] == "blocked" and "stock_score" in result["missing_components"]
