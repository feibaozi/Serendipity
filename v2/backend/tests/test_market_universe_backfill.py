from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.stock_basic import upsert_stock_basic_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.main import app
from app.market_universe.backfill import (
    create_universe_backfill_job,
    execute_universe_backfill_job,
    get_universe_backfill_job,
)
from app.market_universe.service import (
    get_universe_coverage,
    list_universe_snapshots,
    refresh_stock_master,
)


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "backfill.db")


def _seed_inputs() -> None:
    upsert_stock_basic_records(
        [
            {
                "ts_code": "000001.SZ",
                "name": "One Bank",
                "exchange": "SZSE",
                "market": "Main",
                "list_status": "L",
                "list_date": "20200101",
            },
            {
                "ts_code": "300750.SZ",
                "name": "*ST Battery",
                "exchange": "SZSE",
                "market": "创业板",
                "list_status": "L",
                "list_date": "20200101",
            },
        ],
        source_id="tushare/stock_basic",
        quality_status="passed",
    )
    upsert_trade_calendar_records(
        [
            {"trade_date": "20260801", "is_open": 1},
            {"trade_date": "20260802", "is_open": 1},
            {"trade_date": "20260803", "is_open": 1},
        ],
        source_id="tushare/trade_cal",
        quality_status="passed",
    )


def test_backfill_job_resumes_by_completed_trade_date(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    refresh_stock_master()

    job = create_universe_backfill_job(
        start_date="20260801",
        end_date="20260803",
        rule_ids=["ALL_A_LISTED", "TRADABLE_A"],
        max_dates=1,
        source_run_id="backfill-test",
    )
    assert job["status"] == "queued"
    assert job["total_date_count"] == 3
    assert job["rule_ids"] == ["ALL_A_LISTED", "TRADABLE_A"]

    first = execute_universe_backfill_job(job["job_id"])
    assert first["status"] == "partial"
    assert first["processed_date_count"] == 1
    assert first["snapshot_count"] == 2
    assert first["last_completed_date"] == "2026-08-01"

    second = execute_universe_backfill_job(job["job_id"])
    assert second["status"] == "partial"
    assert second["processed_date_count"] == 2
    assert second["last_completed_date"] == "2026-08-02"

    third = execute_universe_backfill_job(job["job_id"])
    assert third["status"] == "succeeded"
    assert third["processed_date_count"] == 3
    assert third["snapshot_count"] == 6
    assert third["summary"]["remaining_date_count"] == 0

    coverage = get_universe_coverage(
        rule_id="ALL_A_LISTED",
        start_date="20260801",
        end_date="20260803",
    )
    assert coverage["coverage_status"] == "ready"
    assert coverage["missing_dates"] == []
    assert len(list_universe_snapshots(rule_id="ALL_A_LISTED")) == 3


def test_backfill_api_exposes_job_and_static_route(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    client = TestClient(app)

    response = client.post(
        "/api/v2/universe/master/refresh",
        json={"source_run_id": "api-backfill"},
    )
    assert response.status_code == 200

    create = client.post(
        "/api/v2/universe/snapshots/backfill",
        json={
            "start_date": "20260801",
            "end_date": "20260803",
            "rule_ids": ["ALL_A_LISTED"],
            "max_dates": 1,
            "source_run_id": "api-backfill",
        },
    )
    assert create.status_code == 200
    job_id = create.json()["data"]["job_id"]

    status = client.get(f"/api/v2/universe/snapshots/backfill/{job_id}")
    assert status.status_code == 200
    assert status.json()["data"]["total_date_count"] == 3

    jobs = client.get("/api/v2/universe/snapshots/backfill?limit=10")
    assert jobs.status_code == 200
    assert jobs.json()["data"]["count"] == 1

    current = get_universe_backfill_job(job_id)
    assert current is not None


def test_backfill_api_accepts_backtest_history_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    client = TestClient(app)

    create = client.post(
        "/api/v2/universe/snapshots/backfill",
        json={
            "start_date": "20260801",
            "end_date": "20260803",
            "rule_ids": ["BACKTEST_A"],
            "market": "A_SHARE",
            "max_dates": 20,
        },
    )
    assert create.status_code == 200
    payload = create.json()["data"]
    assert payload["rule_ids"] == ["BACKTEST_A"]
    assert payload["market"] == "A_SHARE"
    assert payload["max_dates"] == 20
