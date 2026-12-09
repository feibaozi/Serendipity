from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.data_history import market_context_source_probe as probe
from app.data_history.source_baselines import approve_source_baselines, list_source_baselines
from app.data_history.source_governance import require_approved_baseline
from app.data_history.stock_daily import list_stock_daily_records
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "source_baseline.db")


def _calendar() -> list[str]:
    dates = [f"2026-07-{day:02d}" for day in range(1, 22)]
    upsert_trade_calendar_records(
        [{"trade_date": item, "is_open": 1} for item in dates],
        source_id="calendar/test",
    )
    return dates


def _fake_result(candidate, dates, symbols, sectors):
    return {
        "candidate_id": candidate["candidate_id"],
        "category": candidate["category"],
        "provider": candidate["provider"],
        "endpoint": candidate["endpoint"],
        "label": candidate["label"],
        "status": "passed",
        "read_only": True,
        "writes_performed": False,
        "requested_date_count": len(dates),
        "requested_dates": dates,
        "requested_symbol_count": len(symbols),
        "requested_sector_count": len(sectors),
        "successful_call_count": 1,
        "failed_call_count": 0,
        "row_count": 2,
        "observed_date_count": len(dates),
        "request_coverage_pct": 100.0,
        "event_date_coverage_pct": 100.0,
        "pair_coverage_pct": 100.0,
        "observed_fields": candidate["required_fields"],
        "required_fields": candidate["required_fields"],
        "missing_required_fields": [],
        "latest_date": dates[-1],
        "errors": [],
        "samples": [],
        "comparison": {"date_counts": {date: 1 for date in dates}, "observations": []},
        "capabilities": {"historical": True, "fact_write": False},
        "checked_at": "2026-08-12T00:00:00+00:00",
    }


def _create_full_probe(monkeypatch, tmp_path: Path) -> tuple[str, list[str]]:
    _use_temp_db(monkeypatch, tmp_path)
    dates = _calendar()
    for candidate in probe.available_probe_candidates():
        monkeypatch.setitem(probe._PROBE_HANDLERS, candidate["candidate_id"], _fake_result)
    job = probe.create_market_context_source_probe_job(
        start_date=dates[0],
        end_date=dates[-1],
        candidate_ids=[item["candidate_id"] for item in probe.available_probe_candidates()],
        symbols=["000001"],
        max_dates=31,
    )
    probe.execute_market_context_source_probe_job(job["job_id"])
    return job["job_id"], dates


def test_approve_source_baselines_requires_full_evidence_window(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [{"trade_date": f"2026-08-{day:02d}", "is_open": 1} for day in range(1, 4)],
        source_id="calendar/test",
    )
    for candidate in probe.available_probe_candidates():
        monkeypatch.setitem(probe._PROBE_HANDLERS, candidate["candidate_id"], _fake_result)
    job = probe.create_market_context_source_probe_job(
        start_date="2026-08-01",
        end_date="2026-08-03",
        candidate_ids=[item["candidate_id"] for item in probe.available_probe_candidates()],
        symbols=["000001"],
    )
    probe.execute_market_context_source_probe_job(job["job_id"])

    with pytest.raises(ValueError, match="at least 21"):
        approve_source_baselines(
            job_id=job["job_id"],
            selections=[
                {"category": "broken_board", "primary_source_id": "tushare/limit_list_d"},
                {"category": "sector_daily", "primary_source_id": "tushare/ths_daily"},
                {"category": "watch_quotes", "primary_source_id": "tushare/daily"},
            ],
        )


def test_approve_source_baselines_persists_governance_only(monkeypatch, tmp_path):
    job_id, dates = _create_full_probe(monkeypatch, tmp_path)

    result = approve_source_baselines(
        job_id=job_id,
        selections=[
            {"category": "broken_board", "primary_source_id": "tushare/limit_list_d"},
            {"category": "sector_daily", "primary_source_id": "tushare/ths_daily"},
            {"category": "watch_quotes", "primary_source_id": "tushare/daily"},
        ],
    )

    assert result["status"] == "ready"
    assert result["expected_date_count"] == len(dates)
    assert result["read_only_evidence"] is True
    assert result["writes_to_fact_tables"] is False
    baselines = list_source_baselines()
    assert {item["category"] for item in baselines} == {"broken_board", "sector_daily", "watch_quotes"}
    assert {item["primary_source_id"] for item in baselines} == {
        "tushare/limit_list_d",
        "tushare/ths_daily",
        "tushare/daily",
    }


def test_approve_source_baselines_rejects_unusable_selection(monkeypatch, tmp_path):
    job_id, _dates = _create_full_probe(monkeypatch, tmp_path)

    with pytest.raises(ValueError, match="not usable"):
        approve_source_baselines(
            job_id=job_id,
            selections=[
                {"category": "broken_board", "primary_source_id": "missing/source"},
                {"category": "sector_daily", "primary_source_id": "tushare/ths_daily"},
                {"category": "watch_quotes", "primary_source_id": "tushare/daily"},
            ],
        )


def test_source_baseline_api_exposes_current_governance_state(monkeypatch, tmp_path):
    job_id, _dates = _create_full_probe(monkeypatch, tmp_path)
    client = TestClient(app)
    response = client.post(
        "/api/v2/history/quality/market-context/source-baselines",
        json={
            "job_id": job_id,
            "selections": [
                {"category": "broken_board", "primary_source_id": "tushare/limit_list_d"},
                {"category": "sector_daily", "primary_source_id": "tushare/ths_daily"},
                {"category": "watch_quotes", "primary_source_id": "tushare/daily"},
            ],
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["writes_to_fact_tables"] is False
    listed = client.get("/api/v2/history/quality/market-context/source-baselines").json()
    assert listed["data"]["baselines"]


def test_governed_stock_write_requires_and_records_approved_baseline(monkeypatch, tmp_path):
    job_id, _dates = _create_full_probe(monkeypatch, tmp_path)
    client = TestClient(app)
    blocked = client.post(
        "/api/v2/history/stock-daily",
        json={
            "source_id": "tushare/daily",
            "enforce_baseline": True,
            "records": [{"stock_code": "000001", "trade_date": "2026-07-21", "close": 10}],
        },
    )
    assert blocked.status_code == 200
    assert blocked.json()["ok"] is False
    assert blocked.json()["data"]["code"] == "baseline_missing"

    approve_source_baselines(
        job_id=job_id,
        selections=[
            {"category": "broken_board", "primary_source_id": "tushare/limit_list_d"},
            {"category": "sector_daily", "primary_source_id": "tushare/ths_daily"},
            {"category": "watch_quotes", "primary_source_id": "tushare/daily"},
        ],
    )
    governance = require_approved_baseline("watch_quotes", "tushare/daily")
    payload = {
        "source_id": "tushare/daily",
        "enforce_baseline": True,
        "quality_status": "passed",
        "records": [{"stock_code": "000001", "trade_date": "2026-07-21", "close": 10}],
    }
    first = client.post("/api/v2/history/stock-daily", json=payload)
    second = client.post("/api/v2/history/stock-daily", json=payload)
    assert first.json()["ok"] is True
    assert second.json()["ok"] is True
    assert first.json()["data"]["baseline_id"] == governance["baseline_id"]
    rows = list_stock_daily_records("000001", source_id="tushare/daily")
    assert len(rows) == 1
    assert rows[0]["baseline_id"] == governance["baseline_id"]
    assert rows[0]["source_probe_job_id"] == governance["source_probe_job_id"]

    # A legacy refresh without governance metadata must not erase the audit link.
    upsert_stock_daily_records(
        [{"stock_code": "000001", "trade_date": "2026-07-21", "close": 10.1}],
        source_id="tushare/daily",
        data_version="legacy_refresh",
    )
    preserved = list_stock_daily_records("000001", source_id="tushare/daily")
    assert preserved[0]["baseline_id"] == governance["baseline_id"]
    assert preserved[0]["source_probe_job_id"] == governance["source_probe_job_id"]
