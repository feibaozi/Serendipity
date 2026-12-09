from app.signals import historical_analysis_batch as batch


def _materialized(trade_date: str, *, strict_ready: bool = True):
    if not strict_ready:
        return {
            "status": "blocked",
            "trade_date": trade_date,
            "gate": {"strict_ready": False, "blocking_reasons": ["input_incomplete"]},
            "blocking_reasons": ["input_incomplete"],
            "layer_counts": {"theme_score": 0, "theme_stage": 0, "chain_opportunity": 0, "trade_signal": 0},
            "writes_performed": False,
            "future_data_used": False,
        }
    return {
        "status": "succeeded",
        "trade_date": trade_date,
        "gate": {"strict_ready": True, "blocking_reasons": []},
        "layer_counts": {"theme_score": 1, "theme_stage": 1, "chain_opportunity": 1, "trade_signal": 2},
        "writes_performed": True,
        "future_data_used": False,
        "skipped_signals": [],
        "errors": [],
    }


def test_batch_materializes_each_date_and_reports_blocking(monkeypatch):
    monkeypatch.setattr(batch, "get_open_trade_dates", lambda *args, **kwargs: ["2026-08-11", "2026-08-12"])
    monkeypatch.setattr(batch, "_theme_ids", lambda domain_id: ["theme-1"])
    monkeypatch.setattr(batch, "_historical_source_refill", lambda **kwargs: {"status": "succeeded", "rows_written": 0})
    monkeypatch.setattr(batch, "_historical_stock_score_refill", lambda **kwargs: {"status": "succeeded", "written_count": 0})
    monkeypatch.setattr(
        batch,
        "resolve_universe_scope_for_trade_date",
        lambda trade_date: {"universe_snapshot_id": f"scope-{trade_date}", "status": "resolved", "is_strict": True},
    )
    monkeypatch.setattr(batch, "_existing_materialization_counts", lambda **kwargs: {})
    monkeypatch.setattr(
        batch,
        "materialize_historical_analysis_day",
        lambda **kwargs: _materialized(kwargs["trade_date"], strict_ready=kwargs["trade_date"] == "2026-08-11"),
    )
    progress = []

    result = batch.run_historical_analysis_batch(
        start_date="2026-08-11",
        end_date="2026-08-12",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        progress_callback=progress.append,
    )

    assert result["status"] == "partial"
    assert result["written_dates"] == 1
    assert result["blocked_dates"] == 1
    assert result["coverage"]["missing_dates"] == ["2026-08-12"]
    assert result["layer_rows_written"] == {
        "theme_score": 1,
        "theme_stage": 1,
        "chain_opportunity": 1,
        "trade_signal": 2,
    }
    assert len(progress) == 5
    assert [item["stage"] for item in progress] == [
        "source_refill",
        "stock_score_refill",
        "materialization",
        "materialization",
        "materialization",
    ]
    assert progress[-1]["processed_dates"] == 2


def test_batch_resume_skips_complete_date(monkeypatch):
    monkeypatch.setattr(batch, "get_open_trade_dates", lambda *args, **kwargs: ["2026-08-11"])
    monkeypatch.setattr(batch, "_theme_ids", lambda domain_id: ["theme-1"])
    monkeypatch.setattr(batch, "_historical_source_refill", lambda **kwargs: {"status": "succeeded", "rows_written": 0})
    monkeypatch.setattr(batch, "_historical_stock_score_refill", lambda **kwargs: {"status": "succeeded", "written_count": 0})
    monkeypatch.setattr(
        batch,
        "resolve_universe_scope_for_trade_date",
        lambda trade_date: {"universe_snapshot_id": f"scope-{trade_date}", "status": "resolved", "is_strict": True},
    )
    monkeypatch.setattr(
        batch,
        "_existing_materialization_counts",
        lambda **kwargs: {"theme_score": 1, "theme_stage": 1, "chain_opportunity": 1, "trade_signal": 2},
    )
    monkeypatch.setattr(batch, "materialize_historical_analysis_day", lambda **kwargs: (_ for _ in ()).throw(AssertionError("complete date must be skipped")))

    result = batch.run_historical_analysis_batch(
        start_date="2026-08-11",
        end_date="2026-08-11",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "succeeded"
    assert result["writes_performed"] is False
    assert result["date_results"][0]["audit_status"] == "skipped_existing"


def test_source_refill_reuses_existing_jobs_and_targets_domain_codes(monkeypatch):
    created = []
    executed = []
    monkeypatch.setattr(batch, "_domain_stock_codes", lambda domain_id: ["000002", "000001"])
    monkeypatch.setattr(batch, "get_open_trade_dates", lambda *args, **kwargs: ["2026-08-11"])
    monkeypatch.setattr(batch, "list_stock_daily_jobs", lambda limit=100: [])
    monkeypatch.setattr(batch, "list_coverage_gap_jobs", lambda limit=100: [])
    monkeypatch.setattr(
        batch,
        "create_stock_daily_job",
        lambda **kwargs: (
            created.append(("daily", kwargs))
            or {"job_id": "daily-1", "status": "queued", "job_context": kwargs["job_context"]}
        ),
    )
    monkeypatch.setattr(
        batch,
        "get_stock_daily_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "succeeded",
            "rows_written": 42,
            "processed_count": 2,
            "failed_count": 0,
            "summary": {},
        },
    )
    monkeypatch.setattr(batch, "execute_stock_daily_job", lambda job_id: executed.append(job_id))
    monkeypatch.setattr(
        batch,
        "get_financial_coverage",
        lambda **kwargs: {
            "missing_overdue_stock_codes": ["000002"],
            "start_date": "2025-12-31",
            "end_date": "2026-06-30",
        },
    )
    monkeypatch.setattr(
        batch,
        "create_financial_coverage_gap_job",
        lambda **kwargs: (
            created.append(("financial", kwargs))
            or {"job_id": "financial-1", "status": "queued", "summary": {}}
        ),
    )
    monkeypatch.setattr(
        batch,
        "get_coverage_gap_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "succeeded",
            "rows_written": 7,
            "processed_count": 1,
            "failed_count": 0,
            "summary": {"coverage_after": {"missing_overdue_count": 0}},
        },
    )
    monkeypatch.setattr(batch, "execute_coverage_gap_job", lambda job_id: executed.append(job_id))

    result = batch._historical_source_refill(
        start_date="2026-08-12",
        end_date="2026-08-14",
        domain_id="demo",
        lookback_sessions=20,
    )

    assert result["status"] == "succeeded"
    assert result["stock_code_count"] == 2
    assert result["financial_target_code_count"] == 1
    assert result["rows_written"] == 49
    assert executed == ["daily-1", "financial-1"]
    assert created[0][1]["symbols"] == ["000001", "000002"]
    assert created[0][1]["end_date"] == "2026-08-14"
    assert created[1][1]["stock_codes"] == ["000002"]


def test_source_refill_does_not_repeat_successful_jobs(monkeypatch):
    daily = {
        "job_id": "daily-1",
        "status": "succeeded",
        "rows_written": 11,
        "processed_count": 2,
        "failed_count": 0,
        "job_context": {
            "idempotency_key": batch._job_context_idempotency_key(
                job_type="historical_analysis_stock_daily_refill",
                domain_id="demo",
                start_date="2026-08-11",
                end_date="2026-08-14",
                stock_codes=["000001", "000002"],
            )
        },
        "summary": {},
    }
    monkeypatch.setattr(batch, "_domain_stock_codes", lambda domain_id: ["000001", "000002"])
    monkeypatch.setattr(batch, "get_open_trade_dates", lambda *args, **kwargs: ["2026-08-11"])
    monkeypatch.setattr(batch, "list_stock_daily_jobs", lambda limit=100: [daily])
    monkeypatch.setattr(batch, "list_coverage_gap_jobs", lambda limit=100: [])
    monkeypatch.setattr(batch, "get_stock_daily_job", lambda job_id: daily)
    monkeypatch.setattr(batch, "execute_stock_daily_job", lambda job_id: (_ for _ in ()).throw(AssertionError("daily refill repeated")))
    monkeypatch.setattr(batch, "get_financial_coverage", lambda **kwargs: {"missing_overdue_stock_codes": []})

    result = batch._historical_source_refill(
        start_date="2026-08-12",
        end_date="2026-08-14",
        domain_id="demo",
        lookback_sessions=20,
    )

    assert result["status"] == "succeeded"
    assert result["stock_daily"]["created"] is False
    assert result["financial"]["status"] == "skipped"


def test_stock_score_refill_materializes_each_date_scope(monkeypatch):
    calls = []
    monkeypatch.setattr(
        batch,
        "resolve_universe_scope_for_trade_date",
        lambda trade_date: {"universe_snapshot_id": f"scope-{trade_date}"},
    )
    monkeypatch.setattr(
        batch,
        "run_historical_stock_alpha_backfill",
        lambda **kwargs: (
            calls.append(kwargs)
            or {"status": "strict_ready", "writes_performed": True, "written_count": 3, "stock_count": 3, "blocking_reasons": []}
        ),
    )

    result = batch._historical_stock_score_refill(
        trade_dates=["2026-08-13", "2026-08-14"],
        domain_id="demo",
        lookback_sessions=20,
    )

    assert result["status"] == "succeeded"
    assert result["written_count"] == 6
    assert [item["universe_snapshot_id"] for item in calls] == ["scope-2026-08-13", "scope-2026-08-14"]
