from app.signals.historical_research_event_linkage import build_historical_research_event_linkage


def _replay_fixture():
    return {
        "status": "partial",
        "mode": "partial",
        "start_date": "2026-08-03",
        "end_date": "2026-08-06",
        "domain_id": "demo",
        "universe_snapshot_id": "scope-1",
        "strict_ready": False,
        "blocking_reasons": ["market_environment_coverage_incomplete"],
        "theme_series": [
            {
                "theme_id": "theme-a",
                "theme_name": "Theme A",
                "score_min": 60,
                "score_max": 72,
                "signal_lifecycle": [
                    {
                        "stock_code": "000001",
                        "stock_name": "Example Co",
                        "first_signal_date": "2026-08-03",
                        "last_signal_date": "2026-08-04",
                        "active_days": 2,
                        "current_streak": 2,
                        "reentry_count": 0,
                        "current_action_label": "candidate",
                        "peak_action_label": "candidate",
                        "status": "active",
                    }
                ],
                "points": [
                    {
                        "trade_date": "2026-08-03",
                        "status": "succeeded",
                        "theme_score": 60,
                        "stage_label": "观察",
                        "stage_score": 55,
                        "chain_score": 64,
                        "signals": [
                            {
                                "stock_code": "000001",
                                "stock_name": "Example Co",
                                "action_label": "track",
                                "total_score": 61,
                                "quality_status": "partial",
                            }
                        ],
                    },
                    {
                        "trade_date": "2026-08-04",
                        "status": "succeeded",
                        "theme_score": 72,
                        "stage_label": "主线",
                        "stage_score": 68,
                        "chain_score": 71,
                        "signals": [
                            {
                                "stock_code": "000001",
                                "stock_name": "Example Co",
                                "action_label": "candidate",
                                "total_score": 74,
                                "quality_status": "partial",
                            }
                        ],
                    },
                    {
                        "trade_date": "2026-08-05",
                        "status": "blocked",
                        "signals": [],
                    },
                ],
            }
        ],
    }


def test_builds_deterministic_read_only_research_preview():
    replay = _replay_fixture()
    first = build_historical_research_event_linkage(replay)
    second = build_historical_research_event_linkage(replay)

    assert first["linkage_version"] == "historical_research_event_linkage_v1"
    assert first["event_count"] == 1
    assert first["writes_performed"] is False
    assert first["future_data_used"] is False
    assert first["events"][0]["preview_id"] == second["events"][0]["preview_id"]
    assert first["events"][0]["status"] == "active"
    assert [item["trade_date"] for item in first["events"][0]["timeline"]] == [
        "2026-08-03",
        "2026-08-04",
    ]
    assert first["events"][0]["timeline"][1]["stage_label"] == "主线"


def test_filters_preview_by_theme_and_stock():
    replay = _replay_fixture()
    result = build_historical_research_event_linkage(
        replay,
        theme_id="theme-a",
        stock_code="missing",
    )
    assert result["event_count"] == 0


def test_formal_materialized_preview_exposes_source_and_blocks_incomplete_input():
    replay = _replay_fixture()
    replay.update({
        "source_mode": "formal_materialized_snapshots",
        "formal_materialization_confirmed": False,
        "materialization_readiness": {
            "materialization_version": "historical_analysis_materialization_v1",
        },
    })

    result = build_historical_research_event_linkage(replay)

    assert result["source_mode"] == "formal_materialized_snapshots"
    assert result["formal_materialization_confirmed"] is False
    assert result["event_count"] == 0
