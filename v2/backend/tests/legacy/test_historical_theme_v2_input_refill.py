from app.themes import historical_theme_v2_input_refill as refill


def _audit_payload():
    return {
        "readiness_version": "historical_theme_score_v2_readiness_v1",
        "blocking_reasons": ["stock_daily_lookback_incomplete"],
        "layers": [
            {
                "key": "stock_daily_lookback",
                "status": "partial",
                "gap_summary": {
                    "missing_stock_codes": ["000002", "000001", "000001"],
                    "missing_dates": ["2026-08-04", "2026-08-03"],
                    "missing_date_count": 2,
                },
            }
        ],
    }


def test_create_targeted_daily_refill_job_is_scoped_and_idempotent(monkeypatch):
    created = {
        "job_id": "daily-job-1",
        "status": "queued",
        "job_context": {},
        "total_count": 2,
    }
    monkeypatch.setattr(refill, "inspect_historical_theme_v2_readiness", lambda **kwargs: _audit_payload())
    monkeypatch.setattr(refill, "list_stock_daily_jobs", lambda limit=100: [])
    monkeypatch.setattr(refill, "create_stock_daily_job", lambda **kwargs: {**created, "job_context": kwargs["job_context"]})

    result = refill.create_historical_theme_v2_daily_refill_job(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["created"] is True
    assert result["selection"] == {
        "stock_count": 2,
        "missing_date_count": 2,
        "start_date": "2026-08-03",
        "end_date": "2026-08-04",
    }
    assert result["job"]["job_context"]["missing_stock_codes"] == ["000001", "000002"]
    assert result["job"]["job_context"]["purpose"] == "historical_theme_v2_input_refill"

    existing = result["job"]
    monkeypatch.setattr(refill, "list_stock_daily_jobs", lambda limit=100: [existing])
    reused = refill.create_historical_theme_v2_daily_refill_job(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )
    assert reused["created"] is False
    assert reused["job"]["job_id"] == "daily-job-1"


def test_create_targeted_daily_refill_rejects_empty_gap(monkeypatch):
    payload = _audit_payload()
    payload["layers"][0]["gap_summary"] = {"missing_stock_codes": [], "missing_dates": []}
    monkeypatch.setattr(refill, "inspect_historical_theme_v2_readiness", lambda **kwargs: payload)

    try:
        refill.create_historical_theme_v2_daily_refill_job(
            trade_date="2026-08-04",
            domain_id="demo",
            universe_snapshot_id="scope-1",
        )
    except ValueError as exc:
        assert "没有可创建" in str(exc)
    else:
        raise AssertionError("empty gap should not create a refill job")


def _financial_audit_payload():
    return {
        "readiness_version": "historical_theme_score_v2_readiness_v1",
        "blocking_reasons": ["stock_financial_history_incomplete"],
        "layers": [
            {
                "key": "stock_financial_history",
                "status": "partial",
                "gap_summary": {
                    "missing_stock_codes": ["000002", "000001", "000001"],
                },
            }
        ],
    }


def test_create_targeted_financial_refill_job_is_scoped_and_idempotent(monkeypatch):
    created = {
        "job_id": "financial-job-1",
        "status": "queued",
        "summary": {},
        "scope": {},
        "total_count": 2,
    }
    monkeypatch.setattr(refill, "inspect_historical_theme_v2_readiness", lambda **kwargs: _financial_audit_payload())
    monkeypatch.setattr(
        refill,
        "get_financial_coverage",
        lambda **kwargs: {
            "report_periods": [
                {"report_period": "2026-06-30", "expected_due_date": "2026-08-31"},
                {"report_period": "2025-12-31", "expected_due_date": "2026-04-30"},
            ]
        },
    )
    monkeypatch.setattr(refill, "list_coverage_gap_jobs", lambda limit=100: [])
    monkeypatch.setattr(
        refill,
        "create_financial_coverage_gap_job",
        lambda **kwargs: {
            **created,
            "scope": {"stock_codes": kwargs["stock_codes"], "job_context": kwargs["job_context"]},
            "summary": {"idempotency_key": kwargs["job_context"]["idempotency_key"]},
        },
    )

    result = refill.create_historical_theme_v2_financial_refill_job(
        trade_date="2026-08-14",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["created"] is True
    assert result["selection"] == {
        "stock_count": 2,
        "report_period_count": 2,
        "start_period": "2025-12-31",
        "end_period": "2026-06-30",
    }
    assert result["job"]["scope"]["stock_codes"] == ["000001", "000002"]
    assert result["job"]["scope"]["job_context"]["purpose"] == "historical_theme_v2_financial_refill"

    existing = result["job"]
    monkeypatch.setattr(refill, "list_coverage_gap_jobs", lambda limit=100: [existing])
    reused = refill.create_historical_theme_v2_financial_refill_job(
        trade_date="2026-08-14",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )
    assert reused["created"] is False
    assert reused["job"]["job_id"] == "financial-job-1"


def test_create_targeted_financial_refill_rejects_empty_gap(monkeypatch):
    payload = _financial_audit_payload()
    payload["layers"][0]["gap_summary"] = {"missing_stock_codes": []}
    monkeypatch.setattr(refill, "inspect_historical_theme_v2_readiness", lambda **kwargs: payload)

    try:
        refill.create_historical_theme_v2_financial_refill_job(
            trade_date="2026-08-14",
            domain_id="demo",
            universe_snapshot_id="scope-1",
        )
    except ValueError as exc:
        assert "没有可创建" in str(exc)
    else:
        raise AssertionError("empty financial gap should not create a refill job")
