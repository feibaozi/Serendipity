from app.themes import historical_theme_v2_batch as batch


def test_history_market_candidates_exclude_reference_only_nodes(monkeypatch):
    monkeypatch.setattr(batch,'load_domain_chain',lambda _:object())
    monkeypatch.setattr(batch,'flatten_chain_nodes',lambda _:[
        {'node_id':'root','layer':0},
        {'node_id':'local','layer':2,'a_share_tickers':['000001']},
        {'node_id':'reference','layer':2,'a_share_tickers':[]},
    ])
    assert batch._theme_ids('demo')==['local']


def test_existing_materialization_only_skips_passed_rows(monkeypatch):
    class FakeCursor:
        def fetchall(self):
            return [
                {
                    "theme_id": "theme-partial",
                    "source_quality_json": '{"quality_status":"partial","historical_materialization":{"version":"historical_theme_score_v2_materialization_v1"}}',
                },
                {
                    "theme_id": "theme-passed",
                    "source_quality_json": '{"quality_status":"passed","historical_materialization":{"version":"historical_theme_score_v2_materialization_v1"}}',
                },
            ]

    class FakeConnection:
        def execute(self, *_args):
            return FakeCursor()

        def close(self):
            return None

    monkeypatch.setattr(batch, "init_db", lambda: None)
    monkeypatch.setattr(batch, "get_conn", lambda: FakeConnection())

    existing = batch._existing_materialized_theme_ids(
        domain_id="demo",
        trade_date="2026-08-04",
        universe_snapshot_id="scope-1",
        theme_ids=["theme-partial", "theme-passed"],
    )

    assert existing == {"theme-passed"}


def test_batch_materializes_each_open_date_and_reports_coverage(monkeypatch):
    monkeypatch.setattr(
        batch,
        "get_open_trade_dates",
        lambda start, end, market: ["2026-08-03", "2026-08-04", "2026-08-05"],
    )
    monkeypatch.setattr(batch, "_theme_ids", lambda _: ["theme-a", "theme-b"])
    monkeypatch.setattr(
        batch,
        "resolve_universe_scope_for_trade_date",
        lambda trade_date: {"universe_snapshot_id": f"scope-{trade_date}", "status": "resolved", "is_strict": True},
    )
    monkeypatch.setattr(batch, "_existing_materialized_theme_ids", lambda **_: set())
    calls = []

    def fake_materialize(**kwargs):
        calls.append((kwargs["trade_date"], kwargs["universe_snapshot_id"]))
        return {
            "status": "succeeded",
            "audit": {"strict_ready": True, "blocking_reasons": []},
            "written_count": 2,
            "partial_count": 0,
            "failed_count": 0,
            "stock_code_count": 4,
            "stock_score_count": 4,
            "writes_performed": True,
            "future_data_used": False,
        }

    monkeypatch.setattr(batch, "materialize_historical_theme_v2_scores", fake_materialize)
    progress = []

    result = batch.run_historical_theme_v2_batch(
        start_date="2026-08-03",
        end_date="2026-08-05",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        progress_callback=progress.append,
    )

    assert calls == [
        ("2026-08-03", "scope-2026-08-03"),
        ("2026-08-04", "scope-2026-08-04"),
        ("2026-08-05", "scope-2026-08-05"),
    ]
    assert result["status"] == "succeeded"
    assert result["written_dates"] == 3
    assert result["coverage"]["coverage_pct"] == 100.0
    assert result["coverage"]["missing_dates"] == []
    assert progress[-1]["processed_dates"] == 3


def test_batch_skips_complete_existing_date_and_keeps_blocked_date(monkeypatch):
    monkeypatch.setattr(
        batch,
        "get_open_trade_dates",
        lambda start, end, market: ["2026-08-03", "2026-08-04"],
    )
    monkeypatch.setattr(batch, "_theme_ids", lambda _: ["theme-a", "theme-b"])
    monkeypatch.setattr(
        batch,
        "resolve_universe_scope_for_trade_date",
        lambda trade_date: {"universe_snapshot_id": f"scope-{trade_date}", "status": "resolved", "is_strict": True},
    )

    def existing(**kwargs):
        return {"theme-a", "theme-b"} if kwargs["trade_date"] == "2026-08-03" else set()

    monkeypatch.setattr(batch, "_existing_materialized_theme_ids", existing)
    monkeypatch.setattr(
        batch,
        "materialize_historical_theme_v2_scores",
        lambda **_: {
            "status": "blocked",
            "audit": {"strict_ready": False, "blocking_reasons": ["stock_daily_missing"]},
            "blocking_reasons": ["stock_daily_missing"],
            "written_count": 0,
            "partial_count": 0,
            "failed_count": 0,
            "writes_performed": False,
            "future_data_used": False,
        },
    )

    result = batch.run_historical_theme_v2_batch(
        start_date="2026-08-03",
        end_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "partial"
    assert result["written_dates"] == 1
    assert result["coverage"]["missing_dates"] == ["2026-08-04"]
    assert result["coverage"]["blocked_dates"] == ["2026-08-04"]
    assert result["date_results"][0]["audit_status"] == "skipped_existing"


def test_batch_records_one_date_error_and_continues(monkeypatch):
    monkeypatch.setattr(
        batch,
        "get_open_trade_dates",
        lambda start, end, market: ["2026-08-03", "2026-08-04"],
    )
    monkeypatch.setattr(batch, "_theme_ids", lambda _: ["theme-a"])
    monkeypatch.setattr(
        batch,
        "resolve_universe_scope_for_trade_date",
        lambda trade_date: {"universe_snapshot_id": f"scope-{trade_date}", "status": "resolved", "is_strict": True},
    )
    monkeypatch.setattr(batch, "_existing_materialized_theme_ids", lambda **_: set())
    calls = []

    def fake_materialize(**kwargs):
        calls.append(kwargs["trade_date"])
        if kwargs["trade_date"] == "2026-08-03":
            raise RuntimeError("temporary date failure")
        return {
            "status": "succeeded",
            "audit": {"strict_ready": True, "blocking_reasons": []},
            "written_count": 1,
            "partial_count": 0,
            "failed_count": 0,
            "writes_performed": True,
            "future_data_used": False,
        }

    monkeypatch.setattr(batch, "materialize_historical_theme_v2_scores", fake_materialize)
    result = batch.run_historical_theme_v2_batch(
        start_date="2026-08-03",
        end_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert calls == ["2026-08-03", "2026-08-04"]
    assert result["status"] == "partial"
    assert result["coverage"]["failed_dates"] == ["2026-08-03"]
    assert result["coverage"]["written_date_count"] == 1


def test_batch_excludes_dates_before_domain_effective_from(monkeypatch):
    monkeypatch.setattr(
        batch,
        "get_open_trade_dates",
        lambda start, end, market: ["2026-08-03", "2026-08-04", "2026-08-05"],
    )
    monkeypatch.setattr(
        batch,
        "get_domain_history_metadata",
        lambda _: {"effective_from": "2026-08-04"},
    )
    monkeypatch.setattr(batch, "_theme_ids", lambda _: ["theme-a"])
    monkeypatch.setattr(
        batch,
        "resolve_universe_scope_for_trade_date",
        lambda trade_date: {"universe_snapshot_id": f"scope-{trade_date}", "status": "resolved", "is_strict": True},
    )
    monkeypatch.setattr(batch, "_existing_materialized_theme_ids", lambda **_: set())
    monkeypatch.setattr(
        batch,
        "materialize_historical_theme_v2_scores",
        lambda **_: {
            "status": "succeeded",
            "audit": {"strict_ready": True, "blocking_reasons": []},
            "written_count": 1,
            "partial_count": 0,
            "failed_count": 0,
            "writes_performed": True,
            "future_data_used": False,
        },
    )

    result = batch.run_historical_theme_v2_batch(
        start_date="2026-08-03",
        end_date="2026-08-05",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "succeeded"
    assert result["excluded_before_effective_from"] == ["2026-08-03"]
    assert result["coverage"]["expected_date_count"] == 2
    assert result["coverage"]["coverage_pct"] == 100.0
