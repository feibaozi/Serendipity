from dataclasses import FrozenInstanceError, replace

import pytest

from app.scoring.context import StockEvaluationContext


def context(**changes):
    values = dict(stock_code="000001.SZ", score_kind="research_fit",
                  score_version="stock_alpha_rule_v1", analysis_cutoff="2026-09-10T16:00:00+08:00",
                  trade_date="2026-09-10", universe_snapshot_id="uv-a",
                  domain_id="solar", chain_node_id="inverter", config_hash="hash-a")
    return StockEvaluationContext(**{**values, **changes})


def test_context_normalizes_stock_and_utc_seconds_and_is_immutable():
    value = context()
    assert value.stock_code == "000001"
    assert value.analysis_cutoff == "2026-09-10T08:00:00+00:00"
    assert value == context(stock_code="000001", analysis_cutoff="2026-09-10T08:00:00Z")
    assert value.record_key == context(analysis_cutoff="2026-09-10T08:00:00.999+00:00").record_key
    with pytest.raises(FrozenInstanceError):
        value.domain_id = "another"


@pytest.mark.parametrize("changes", [
    {"domain_id": "battery"}, {"chain_node_id": "cells"}, {"config_hash": "hash-b"},
    {"analysis_cutoff": "2026-09-10T08:00:01Z"}, {"universe_snapshot_id": "uv-b"},
    {"stock_code": "000002"}, {"score_version": "stock_alpha_rule_v2"},
])
def test_every_identity_dimension_separates_records(changes):
    assert context().record_key != context(**changes).record_key


def test_fact_context_is_shared_only_between_research_views_not_dates_or_scopes():
    fact = context(score_kind="fact", score_version="stock_fact_rule_v2",
                   domain_id="", chain_node_id="", config_hash="")
    assert fact.to_dict()["domain_id"] == fact.to_dict()["chain_node_id"] == fact.to_dict()["config_hash"] == ""
    with pytest.raises(ValueError, match="fact.*research"):
        replace(fact, domain_id="solar")


@pytest.mark.parametrize("changes,match", [
    ({"universe_snapshot_id": ""}, "universe"),
    ({"domain_id": ""}, "research"), ({"chain_node_id": ""}, "research"),
    ({"config_hash": ""}, "research"), ({"analysis_cutoff": "2026-09-10"}, "timezone"),
    ({"analysis_cutoff": "2026-09-10T16:00:00"}, "timezone"),
    ({"trade_date": "2026-09-11"}, "trade_date"),
    ({"score_kind": "unknown"}, "score_kind"), ({"stock_code": "garbage"}, "stock_code"),
])
def test_incomplete_or_inconsistent_context_is_rejected(changes, match):
    with pytest.raises(ValueError, match=match):
        context(**changes)
