from app.signals import historical_materialized_replay as materialized


def _readiness() -> dict:
    return {
        "readiness_version": "historical_analysis_materialization_readiness_v1",
        "batch_version": "historical_analysis_materialization_batch_v1",
        "materialization_version": "historical_analysis_materialization_v1",
        "status": "passed",
        "strict_ready": True,
        "domain_id": "demo",
        "universe_snapshot_id": "scope-1",
        "start_date": "2026-08-11",
        "end_date": "2026-08-11",
        "expected_trade_dates": ["2026-08-11"],
        "expected_date_count": 1,
        "covered_date_count": 1,
        "coverage_pct": 100.0,
        "expected_theme_count": 1,
        "missing_dates": [],
        "blocking_reasons": [],
        "date_results": [
            {
                "trade_date": "2026-08-11",
                "strict_ready": True,
                "layer_counts": {
                    "theme_score": 1,
                    "theme_stage": 1,
                    "chain_opportunity": 1,
                    "trade_signal": 1,
                },
                "missing_layers": [],
            }
        ],
        "writes_performed": False,
        "future_data_used": False,
    }


def test_replay_reads_formal_materialized_rows(monkeypatch):
    monkeypatch.setattr(materialized, "inspect_historical_analysis_readiness", lambda **kwargs: _readiness())
    monkeypatch.setattr(
        materialized,
        "_rows_for_date",
        lambda **kwargs: {
            "theme_score": [
                {
                    "theme_id": "theme-a",
                    "theme_name": "Theme A",
                    "score_json": '{"total_score": 72, "rating": "strong", "score_version": "theme_mainline_dynamic_v2"}',
                    "source_quality_json": "{}",
                }
            ],
            "theme_stage": [
                {
                    "theme_id": "theme-a",
                    "stage_label": "主线",
                    "stage_score": 68,
                    "stage_version": "theme_stage_rule_v1",
                    "features_json": "{}",
                    "weights_json": "{}",
                    "source_quality_json": "{}",
                    "evidence_refs_json": "[]",
                }
            ],
            "chain_opportunity": [
                {
                    "node_id": "theme-a",
                    "node_name": "Theme A",
                    "total_score": 64,
                    "rating": "watch",
                    "quality_status": "partial",
                    "score_json": "{}",
                    "source_quality_json": "{}",
                    "as_of": "2026-08-11T16:00:00+08:00",
                }
            ],
            "trade_signal": [
                {
                    "theme_id": "theme-a",
                    "stock_code": "000001.SZ",
                    "stock_name": "Example Co",
                    "action_label": "track",
                    "total_score": 61,
                    "score_version": "trade_signal_rule_v1",
                    "score_json": "{}",
                    "source_quality_json": "{}",
                }
            ],
        },
    )

    result = materialized.replay_historical_materialized_analysis(
        start_date="2026-08-11",
        end_date="2026-08-11",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        mode="strict",
    )

    assert result["status"] == "succeeded"
    assert result["source_mode"] == "formal_materialized_snapshots"
    assert result["formal_materialization_confirmed"] is True
    assert result["theme_count"] == 1
    assert result["signal_count"] == 1
    assert result["theme_series"][0]["points"][0]["theme_score"] == 72


def test_replay_marks_incomplete_formal_materialization_as_blocked(monkeypatch):
    blocked = _readiness()
    blocked["strict_ready"] = False
    blocked["status"] = "partial"
    blocked["blocking_reasons"] = ["historical_analysis_materialization_coverage_incomplete"]
    blocked["date_results"][0]["strict_ready"] = False
    blocked["date_results"][0]["missing_layers"] = ["trade_signal"]
    monkeypatch.setattr(materialized, "inspect_historical_analysis_readiness", lambda **kwargs: blocked)
    monkeypatch.setattr(materialized, "_rows_for_date", lambda **kwargs: {})

    result = materialized.replay_historical_materialized_analysis(
        start_date="2026-08-11",
        end_date="2026-08-11",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["formal_materialization_confirmed"] is False
    assert result["status"] == "blocked"
    assert result["acceptance"]["can_materialize_formal"] is False
