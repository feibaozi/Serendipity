import pytest

from app.signals import historical_linkage_replay as replay


def _daily_result(trade_date: str, *, strict_ready: bool = True, status: str = "partial", stage_label: str = "观察"):
    return {
        "status": status,
        "writes_performed": False,
        "future_data_used": False,
        "gate": {
            "strict_ready": strict_ready,
            "blocking_reasons": [] if strict_ready else ["market_environment_coverage_incomplete"],
        },
        "layers": {
            "theme_score": {"status": status, "result_count": 1, "partial_count": 1, "blocked_count": 0},
            "theme_stage": {"status": status, "result_count": 1, "partial_count": 1, "blocked_count": 0},
            "chain_opportunity": {"status": status, "result_count": 1, "partial_count": 1, "blocked_count": 0},
            "trade_signal": {"status": status, "result_count": 1, "partial_count": 1, "blocked_count": 0},
        },
        "theme_count": 1,
        "signal_count": 1,
        "partial_count": 1,
        "blocked_count": 0,
        "quality_summary": {"missing_components": [], "proxy_factor_ids": [], "evidence_count": 4},
        "themes": [
            {
                "theme_id": "theme-a",
                "theme_name": "Theme A",
                "status": status,
                "theme_score": {"recomputed": {"total_score": 60 if stage_label == "观察" else 72, "rating": "neutral", "quality_status": status}},
                "theme_stage": {"stage_version": "theme_stage_rule_v1", "stage_label": stage_label, "stage_score": 58, "quality_status": status},
                "chain_opportunity": {"total_score": 65, "rating": "watch", "quality_status": status},
                "signals": [
                    {
                        "stock_code": "000001",
                        "stock_name": "Example Co",
                        "action_label": "track",
                        "total_score": 61,
                        "quality_status": status,
                        "status": status,
                        "missing_components": [],
                        "proxy_factor_ids": [],
                        "score_version": "trade_signal_rule_v1",
                        "source_quality": {
                            "theme_score_version": "theme_mainline_dynamic_v2",
                            "theme_stage_version": "theme_stage_rule_v1",
                            "linkage_status": "aligned",
                        },
                        "linkage": {
                            "theme_score_version": "theme_mainline_dynamic_v2",
                            "theme_stage_version": "theme_stage_rule_v1",
                            "status": "aligned",
                        },
                    }
                ],
                "explanation": {"missing_components": [], "proxy_factor_ids": [], "evidence_count": 4},
            }
        ],
    }


def test_replay_builds_daily_and_theme_series(monkeypatch):
    dates = ["2026-08-03", "2026-08-04", "2026-08-05"]
    monkeypatch.setattr(replay, "get_open_trade_dates", lambda start, end, market: dates)
    results = {
        dates[0]: _daily_result(dates[0], stage_label="观察"),
        dates[1]: _daily_result(dates[1], stage_label="主线"),
        dates[2]: _daily_result(dates[2], stage_label="主线"),
    }
    monkeypatch.setattr(replay, "recompute_historical_scoring_linkage", lambda **kwargs: results[kwargs["trade_date"]])

    result = replay.replay_historical_scoring_linkage(
        start_date=dates[0],
        end_date=dates[-1],
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "partial"
    assert result["strict_ready"] is True
    assert result["expected_date_count"] == 3
    assert result["observed_date_count"] == 3
    assert result["signal_count"] == 3
    assert result["theme_count"] == 1
    assert result["transition_count"] == 1
    assert result["theme_series"][0]["first_signal_date"] == dates[0]
    assert result["theme_series"][0]["stage_transitions"][0]["to"] == "主线"
    assert result["writes_performed"] is False
    assert result["future_data_used"] is False
    assert result["version_contract"]["linkage_status"] == "v2_aligned"
    assert result["acceptance"]["can_materialize_formal"] is False
    assert "version_chain_aligned" in result["acceptance"]["blocking_reasons"]
    assert result["theme_series"][0]["points"][0]["version_contract"]["theme_stage_version"] == "theme_stage_rule_v1"
    assert result["theme_series"][0]["points"][0]["signals"][0]["theme_linkage_status"] == "aligned"


def test_strict_replay_blocks_when_one_day_input_gate_fails(monkeypatch):
    dates = ["2026-08-03", "2026-08-04"]
    monkeypatch.setattr(replay, "get_open_trade_dates", lambda start, end, market: dates)
    monkeypatch.setattr(
        replay,
        "recompute_historical_scoring_linkage",
        lambda **kwargs: _daily_result(
            kwargs["trade_date"],
            strict_ready=kwargs["trade_date"] != dates[-1],
            status="partial" if kwargs["trade_date"] != dates[-1] else "blocked",
        ),
    )

    result = replay.replay_historical_scoring_linkage(
        start_date=dates[0],
        end_date=dates[-1],
        domain_id="demo",
        universe_snapshot_id="scope-1",
        mode="strict",
    )

    assert result["status"] == "blocked"
    assert result["strict_ready"] is False
    assert result["blocked_dates"] == [dates[-1]]
    assert "market_environment_coverage_incomplete" in result["blocking_reasons"]


def test_acceptance_allows_formal_materialization_when_contract_is_complete():
    result = replay._acceptance_summary(
        expected_date_count=1,
        observed_date_count=1,
        strict_ready=True,
        daily=[{"trade_date": "2026-08-05", "strict_ready": True}],
        theme_series=[{
            "points": [{
                "status": "partial",
                "version_contract": {
                    "theme_score_version": "theme_mainline_dynamic_v2",
                    "theme_stage_version": "theme_stage_rule_v1",
                    "trade_signal_version": "trade_signal_rule_v1",
                    "linkage_status": "aligned",
                },
            }],
        }],
        writes_performed=False,
        future_data_used=False,
    )

    assert result["status"] == "ready_for_formal_materialization"
    assert result["can_materialize_formal"] is True
    assert result["blocking_reasons"] == []


def test_replay_rejects_oversized_window(monkeypatch):
    monkeypatch.setattr(replay, "get_open_trade_dates", lambda start, end, market: [f"2026-01-{index:02d}" for index in range(1, 122)])
    with pytest.raises(ValueError, match="at most"):
        replay.replay_historical_scoring_linkage(
            start_date="2026-01-01",
            end_date="2026-04-30",
            domain_id="demo",
            universe_snapshot_id="scope-1",
        )


def test_signal_lifecycle_tracks_entry_exit_reentry_and_action_changes():
    points = [
        {
            "trade_date": "2026-08-03",
            "status": "succeeded",
            "signals": [{"stock_code": "000001", "stock_name": "A", "action_label": "track"}],
        },
        {
            "trade_date": "2026-08-04",
            "status": "succeeded",
            "signals": [
                {"stock_code": "000001", "stock_name": "A", "action_label": "research"},
                {"stock_code": "000002", "stock_name": "B", "action_label": "observe"},
            ],
        },
        {
            "trade_date": "2026-08-05",
            "status": "succeeded",
            "signals": [{"stock_code": "000002", "stock_name": "B", "action_label": "observe"}],
        },
        {
            "trade_date": "2026-08-06",
            "status": "blocked",
            "signals": [{"stock_code": "000001", "stock_name": "A", "action_label": "candidate"}],
        },
        {
            "trade_date": "2026-08-07",
            "status": "succeeded",
            "signals": [{"stock_code": "000001", "stock_name": "A", "action_label": "candidate"}],
        },
    ]

    summary, activity = replay._signal_lifecycle("theme-a", points)

    assert summary["new_signal_count"] == 3
    assert summary["retained_signal_count"] == 2
    assert summary["exited_signal_count"] == 2
    assert summary["reactivated_signal_count"] == 1
    assert summary["action_upgrade_count"] == 1
    assert summary["action_downgrade_count"] == 0
    assert [item["trade_date"] for item in activity] == [
        "2026-08-03",
        "2026-08-04",
        "2026-08-05",
        "2026-08-07",
    ]
    rows = {item["stock_code"]: item for item in summary["signal_lifecycle"]}
    assert rows["000001"]["active_days"] == 3
    assert rows["000001"]["reentry_count"] == 1
    assert rows["000001"]["current_action_label"] == "candidate"
    assert rows["000002"]["status"] == "inactive"
