from app.signals import historical_analysis_materialization as materialization


def _recompute(*, strict_ready: bool):
    return {
        "status": "partial",
        "gate": {
            "strict_ready": strict_ready,
            "blocking_reasons": [] if strict_ready else ["input_incomplete"],
        },
        "themes": [
            {
                "theme_id": "theme-1",
                "theme_name": "题材一",
                "theme_score": {"recomputed": {"total_score": 60, "score_version": "theme-v1"}},
                "theme_stage": {"stage_score": 55},
                "chain_opportunity": {"node_id": "theme-1", "total_score": 58},
                "signals": [{"stock_code": "000001.SZ", "stock_name": "示例", "status": "partial", "total_score": 62}],
            }
        ],
    }


def test_materialization_blocks_before_any_write(monkeypatch):
    monkeypatch.setattr(
        materialization,
        "recompute_historical_scoring_linkage",
        lambda **_: _recompute(strict_ready=False),
    )
    writes = []
    monkeypatch.setattr(materialization, "persist_theme_score_snapshot", lambda *args, **kwargs: writes.append("theme"))
    result = materialization.materialize_historical_analysis_day(
        trade_date="2026-07-03",
        domain_id="minor_metals_all",
        universe_snapshot_id="scope-1",
    )
    assert result["status"] == "blocked"
    assert result["writes_performed"] is False
    assert writes == []


def test_materialization_writes_all_layers_idempotently(monkeypatch):
    monkeypatch.setattr(
        materialization,
        "recompute_historical_scoring_linkage",
        lambda **_: _recompute(strict_ready=True),
    )
    writes = []
    monkeypatch.setattr(materialization, "persist_theme_score_snapshot", lambda *args, **kwargs: writes.append("theme"))
    monkeypatch.setattr(materialization, "persist_theme_stage_snapshot", lambda *args, **kwargs: writes.append("stage"))
    monkeypatch.setattr(materialization, "persist_chain_opportunity_snapshot", lambda *args, **kwargs: writes.append("chain"))
    monkeypatch.setattr(materialization, "persist_trade_signal_snapshot", lambda *args, **kwargs: writes.append("signal"))
    result = materialization.materialize_historical_analysis_day(
        trade_date="2026-07-03",
        domain_id="minor_metals_all",
        universe_snapshot_id="scope-1",
    )
    assert result["status"] == "succeeded"
    assert result["writes_performed"] is True
    assert result["idempotent"] is True
    assert result["layer_counts"] == {
        "theme_score": 1,
        "theme_stage": 1,
        "chain_opportunity": 1,
        "trade_signal": 1,
    }
    assert writes == ["theme", "stage", "chain", "signal"]


def test_materialization_marks_all_layers_with_historical_provenance(monkeypatch):
    monkeypatch.setattr(
        materialization,
        "recompute_historical_scoring_linkage",
        lambda **_: _recompute(strict_ready=True),
    )
    captured = {}
    monkeypatch.setattr(materialization, "persist_theme_score_snapshot", lambda domain, theme, score, **kwargs: captured.setdefault("theme", score))
    monkeypatch.setattr(materialization, "persist_theme_stage_snapshot", lambda domain, theme_id, theme_name, stage, **kwargs: captured.setdefault("stage", stage))
    monkeypatch.setattr(materialization, "persist_chain_opportunity_snapshot", lambda domain, chain, **kwargs: captured.setdefault("chain", chain))
    monkeypatch.setattr(materialization, "persist_trade_signal_snapshot", lambda stock_code, score, **kwargs: captured.setdefault("signal", score))

    materialization.materialize_historical_analysis_day(
        trade_date="2026-07-03",
        domain_id="minor_metals_all",
        universe_snapshot_id="scope-1",
    )

    for layer in ("theme", "stage", "chain", "signal"):
        marker = captured[layer]["source_quality"]["historical_materialization"]
        assert marker["version"] == materialization.HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION
        assert marker["trade_date"] == "2026-07-03"
        assert marker["universe_snapshot_id"] == "scope-1"


def test_materialization_records_boundary_exclusion_without_partial_status(monkeypatch):
    recompute = _recompute(strict_ready=True)
    recompute["themes"][0]["signals"] = [{
        "stock_code": "000001",
        "stock_name": "边界个股",
        "status": "excluded",
        "quality_status": "individual_boundary",
        "exclusion_reason": "individual_financial_boundary",
        "boundary_cells": [{"report_period": "2026-06-30", "field": "netprofit_yoy"}],
        "total_score": None,
    }]
    monkeypatch.setattr(
        materialization,
        "recompute_historical_scoring_linkage",
        lambda **_: recompute,
    )
    writes = []
    monkeypatch.setattr(materialization, "persist_theme_score_snapshot", lambda *args, **kwargs: writes.append("theme"))
    monkeypatch.setattr(materialization, "persist_theme_stage_snapshot", lambda *args, **kwargs: writes.append("stage"))
    monkeypatch.setattr(materialization, "persist_chain_opportunity_snapshot", lambda *args, **kwargs: writes.append("chain"))
    monkeypatch.setattr(materialization, "persist_trade_signal_snapshot", lambda *args, **kwargs: writes.append("signal"))

    result = materialization.materialize_historical_analysis_day(
        trade_date="2026-07-03",
        domain_id="minor_metals_all",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "succeeded"
    assert result["skipped_signals"] == []
    assert result["excluded_signals"][0]["stock_code"] == "000001"
    assert writes == ["theme", "stage", "chain"]
