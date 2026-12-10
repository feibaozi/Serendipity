from app.signals import historical_materialization as materialization


def _recompute(*, strict_ready: bool) -> dict:
    return {
        "status": "partial" if strict_ready else "blocked",
        "trade_date": "2026-08-04",
        "domain_id": "demo",
        "universe_snapshot_id": "scope-1",
        "writes_performed": False,
        "gate": {
            "strict_ready": strict_ready,
            "blocking_reasons": [] if strict_ready else ["stock_score_snapshot_incomplete"],
        },
        "themes": [
            {
                "theme_id": "theme-a",
                "signals": [
                    {
                        "stock_code": "000001",
                        "stock_name": "Example Co",
                        "status": "partial",
                        "total_score": 61.5,
                        "action_label": "track",
                        "quality_status": "partial",
                        "as_of": "2026-08-04T16:00:00+08:00",
                    },
                    {
                        "stock_code": "000002",
                        "status": "blocked",
                        "total_score": None,
                        "missing_components": ["stock_score"],
                    },
                ],
            }
        ],
    }


def test_materialization_does_not_write_when_gate_is_blocked(monkeypatch):
    monkeypatch.setattr(
        materialization,
        "recompute_historical_scoring_linkage",
        lambda **_: _recompute(strict_ready=False),
    )
    persist_calls = []
    monkeypatch.setattr(materialization, "persist_trade_signal_snapshot", lambda *args, **kwargs: persist_calls.append((args, kwargs)))

    result = materialization.materialize_historical_scoring_linkage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "blocked"
    assert result["writes_performed"] is False
    assert result["materialized_count"] == 0
    assert persist_calls == []


def test_materialization_writes_valid_signals_and_reports_skipped_rows(monkeypatch):
    monkeypatch.setattr(
        materialization,
        "recompute_historical_scoring_linkage",
        lambda **_: _recompute(strict_ready=True),
    )
    persist_calls = []

    def persist(*args, **kwargs):
        persist_calls.append((args, kwargs))
        return {
            "snapshot_id": "trade_signal:000001:demo:theme-a:theme-a:trade_signal_rule_v1:2026-08-04:scope-1",
            "snapshot_date": "2026-08-04",
            "action_label": "track",
            "total_score": 61.5,
        }

    monkeypatch.setattr(materialization, "persist_trade_signal_snapshot", persist)

    result = materialization.materialize_historical_scoring_linkage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "partial"
    assert result["writes_performed"] is True
    assert result["materialized_count"] == 1
    assert result["skipped_count"] == 1
    assert result["results"][0]["snapshot_id"].startswith("trade_signal:")
    assert result["skipped"][0]["reason"] == ["stock_score"]
    assert persist_calls[0][1]["domain_id"] == "demo"
    assert persist_calls[0][1]["theme_id"] == "theme-a"
    assert persist_calls[0][1]["universe_snapshot_id"] == "scope-1"
    assert persist_calls[0][0][1]["context"]["historical_linkage_materialized"] is True
