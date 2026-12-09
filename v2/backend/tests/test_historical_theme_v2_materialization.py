from app.themes import historical_theme_v2_materialization as materialization
from copy import deepcopy
import pytest


CHAIN = {
    "layers": [
        {"layer": 0, "nodes": [{"id": "root", "name": "Root"}]},
        {
            "layer": 2,
            "nodes": [
                {
                    "id": "theme",
                    "name": "测试题材",
                    "a_share_tickers": ["000001"],
                    "supply_data": {},
                }
            ],
        },
    ],
}


def _strict_audit():
    return {
        "trade_date": "2026-08-04",
        "domain_id": "demo",
        "universe_snapshot_id": "scope-1",
        "strict_ready": True,
        "blocking_reasons": [],
        "score_versions": {
            "industrial_logic": "theme_industrial_logic_v1",
            "market_confirmation": "theme_market_confirmation_v2",
            "mainline": "theme_mainline_dynamic_v3",
            "stock_fact": "stock_fact_rule_v2",
        },
    }


@pytest.mark.parametrize('has_a_shares',[True,False])
def test_materialization_is_idempotent_after_strict_gate(monkeypatch,has_a_shares):
    from app.object_graph import service as graph_service
    monkeypatch.setattr(graph_service, "domain_context", lambda _: ([{"node_id": "theme"}], "fixture-config"))
    monkeypatch.setattr(materialization, "inspect_historical_theme_v2_readiness", lambda **_: _strict_audit())
    chain=deepcopy(CHAIN)
    if not has_a_shares:
        chain['layers'][1]['nodes'][0]['a_share_tickers']=[]
    monkeypatch.setattr(materialization, "load_domain_chain", lambda _: chain)
    monkeypatch.setattr(materialization, "_query_executable_codes", lambda codes,*_: set(codes))
    monkeypatch.setattr(materialization, "_query_non_tradable_codes", lambda *_: set())
    monkeypatch.setattr(materialization, "load_domain_config", lambda _: {})
    monkeypatch.setattr(
        materialization,
        "_score_stock_set",
        lambda codes,*_: {
            "000001": {
                "stock_code": "000001",
                "stock_name": "测试公司",
                "ok": True,
                "score": {
                    "total_score": 70,
                    "factors": [],
                    "source_quality": {"quality_status": "passed"},
                },
                "profile": {"source_summary": []},
            }
        } if codes else {},
    )
    monkeypatch.setattr(materialization, "compute_bottleneck_score", lambda _: {"total_score": 60})
    monkeypatch.setattr(materialization, "build_theme_dynamic_context", lambda *args, **kwargs: {"fact_date": "2026-08-04"})
    monkeypatch.setattr(
        materialization,
        "compute_theme_mainline_score",
        lambda *args, **kwargs: {
            "score_version": "theme_mainline_dynamic_v3",
            "score_type": "theme_mainline",
            "as_of": "2026-08-04T16:00:00+08:00",
            "total_score": 72,
            "quality_status": "passed",
            "components": {
                "industrial_logic": {"total_score": 70},
                "market_confirmation": {"total_score": 74},
            },
            "source_quality": {},
        },
    )
    saved_ids = []

    def fake_persist(*, theme, score, **kwargs):
        assert score["source_quality"]["config_hash"] == "fixture-config"
        snapshot_id = f"snapshot:{theme['theme_id']}:{score['as_of'][:10]}:{kwargs['universe_snapshot_id']}"
        saved_ids.append(snapshot_id)
        return {"snapshot_id": snapshot_id, "total_score": score["total_score"]}

    monkeypatch.setattr(materialization, "persist_theme_score_snapshot", fake_persist)

    first = materialization.materialize_historical_theme_v2_scores(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )
    second = materialization.materialize_historical_theme_v2_scores(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert first["status"] == "succeeded"
    if not has_a_shares:
        assert first['writes_performed'] is False and first['written_count']==0
        assert first['stock_score_count']==0 and first['results']==[] and saved_ids==[]
        return
    assert first["writes_performed"] is True
    assert first["written_count"] == 1
    assert second["results"][0]["snapshot_id"] == first["results"][0]["snapshot_id"]
    assert saved_ids == [saved_ids[0], saved_ids[0]]
    assert first['results'][0]['related_stock_count']==(1 if has_a_shares else 0)
    assert first['stock_score_count']==(1 if has_a_shares else 0)


def test_materialization_blocks_without_writing(monkeypatch):
    monkeypatch.setattr(
        materialization,
        "inspect_historical_theme_v2_readiness",
        lambda **_: {
            **_strict_audit(),
            "strict_ready": False,
            "blocking_reasons": ["stock_fact_rule_v2_inputs_incomplete"],
        },
    )
    monkeypatch.setattr(materialization, "persist_theme_score_snapshot", lambda **_: (_ for _ in ()).throw(AssertionError("must not write")))

    result = materialization.materialize_historical_theme_v2_scores(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "blocked"
    assert result["writes_performed"] is False
    assert result["result_count"] == 0
    assert result["blocking_reasons"] == ["stock_fact_rule_v2_inputs_incomplete"]
