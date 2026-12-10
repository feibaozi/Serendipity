from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api import data_history as data_history_api
from app.data_history import gap_jobs
from app.data_history.stock_basic import upsert_stock_basic_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "gap-jobs.db")


def _seed_calendar_and_universe() -> None:
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-03", "is_open": 1},
            {"trade_date": "2026-08-04", "is_open": 1},
            {"trade_date": "2026-08-05", "is_open": 1},
        ],
        source_id="fake/calendar",
        fetched_at="2026-08-06T00:00:00+00:00",
    )
    upsert_stock_basic_records(
        [
            {"stock_code": "000001", "stock_name": "One"},
            {"stock_code": "600519", "stock_name": "Two"},
        ],
        source_id="fake/basic",
        fetched_at="2026-08-06T00:00:00+00:00",
    )


def test_gap_job_recomputes_missing_dates_and_estimate(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_calendar_and_universe()

    job = gap_jobs.create_coverage_gap_job(
        table_key="stock_daily_v2",
        start_date="20260803",
        end_date="20260805",
        max_symbols=10,
    )

    assert job["status"] == "queued"
    assert job["table_key"] == "stock_daily_v2"
    assert job["missing_dates"] == ["2026-08-03", "2026-08-04", "2026-08-05"]
    assert job["summary"]["execution_capability"] == "auto"
    assert job["summary"]["estimated_symbol_count"] == 2
    assert job["summary"]["estimated_cell_count"] == 6
    assert job["summary"]["created_without_external_request"] is True


def test_gap_job_api_create_and_list(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_calendar_and_universe()

    client = TestClient(app)
    response = client.post(
        "/api/v2/history/quality/gap-jobs",
        json={
            "table_key": "stock_daily_v2",
            "start_date": "2026-08-03",
            "end_date": "2026-08-05",
            "max_symbols": 10,
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    job_id = response.json()["data"]["job_id"]

    listed = client.get("/api/v2/history/quality/gap-jobs?limit=5")
    assert listed.status_code == 200
    assert listed.json()["data"]["jobs"][0]["job_id"] == job_id


def test_quality_repair_api_dispatches_one_coverage_executor(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_calendar_and_universe()
    captured: list[str] = []
    monkeypatch.setattr(
        data_history_api,
        "execute_coverage_gap_job",
        lambda job_id: captured.append(job_id),
    )

    response = TestClient(app).post(
        "/api/v2/history/quality/repair",
        json={"table_key": "stock_daily_v2"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["job_type"] == "coverage"
    assert payload["data"]["job_id"] in captured


def test_quality_repair_api_maps_sector_daily_row_key(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_calendar_and_universe()
    captured: list[str] = []
    monkeypatch.setattr(
        data_history_api,
        "execute_coverage_gap_job",
        lambda job_id: captured.append(job_id),
    )

    response = TestClient(app).post(
        "/api/v2/history/quality/repair",
        json={"table_key": "daily"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["job"]["table_key"] == "sector_daily_v2"
    assert payload["data"]["job_id"] in captured


def test_quality_repair_api_refreshes_trade_calendar_in_place(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_calendar_and_universe()
    monkeypatch.setattr(
        data_history_api,
        "refresh_trade_calendar",
        lambda **kwargs: {"ok": True, "write": {"written_count": 3}},
    )

    response = TestClient(app).post(
        "/api/v2/history/quality/repair",
        json={"table_key": "trade_calendar_v2"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["job_type"] == "immediate"
    assert payload["data"]["job_id"].startswith("calendar-")


def test_gap_job_refills_sector_daily(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_calendar_and_universe()

    original_coverage = gap_jobs.get_table_coverage
    coverage_calls = 0

    def fake_coverage(*args, **kwargs):
        nonlocal coverage_calls
        coverage_calls += 1
        if coverage_calls == 1:
            return original_coverage(*args, **kwargs)
        return {"missing_dates": [], "coverage_status": "passed"}

    monkeypatch.setattr(gap_jobs, "get_table_coverage", fake_coverage)
    monkeypatch.setattr(
        gap_jobs,
        "materialize_sector_daily_canonical",
        lambda **kwargs: {
            "status": "passed",
            "written_count": 1,
            "skipped_existing_count": 2,
            "unresolved_raw_missing_sector_count": 0,
        },
    )

    job = gap_jobs.create_coverage_gap_job(
        table_key="sector_daily_v2",
        start_date="20260803",
        end_date="20260805",
    )
    assert job["summary"]["execution_capability"] == "auto"
    gap_jobs.execute_coverage_gap_job(job["job_id"])
    result = gap_jobs.get_coverage_gap_job(job["job_id"])

    assert result is not None
    assert result["status"] == "succeeded"
    assert result["success_count"] == 3
    assert result["rows_written"] == 3
    assert result["summary"]["canonical_materialization"] == {
        "status": "passed",
        "written_count": 3,
        "skipped_existing_count": 6,
        "unresolved_raw_missing_sector_count": 0,
        "failed_dates": [],
    }


def test_gap_job_refills_market_moneyflow_in_chunks(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    missing_dates = [f"2026-08-{index:02d}" for index in range(1, 106)]
    coverage_calls = 0

    def fake_coverage(*args, **kwargs):
        nonlocal coverage_calls
        coverage_calls += 1
        return (
            {"missing_dates": missing_dates, "coverage_status": "partial"}
            if coverage_calls == 1
            else {"missing_dates": [], "coverage_status": "passed"}
        )

    monkeypatch.setattr(gap_jobs, "get_table_coverage", fake_coverage)

    def fake_fetch(start_date, end_date, **kwargs):
        dates = [start_date] if start_date == end_date else missing_dates[
            missing_dates.index(start_date):missing_dates.index(end_date) + 1
        ]
        return {
            "date_results": [
                {
                    "trade_date": date,
                    "source_results": {
                        "tushare/moneyflow_hsgt": {
                            "status": "passed",
                            "row_count": 1,
                        }
                    },
                }
                for date in dates
            ],
            "market_rows": [
                {"trade_date": date, "source_id": "tushare/moneyflow_hsgt"}
                for date in dates
            ],
        }

    monkeypatch.setattr(gap_jobs, "fetch_capital_flow", fake_fetch)
    monkeypatch.setattr(
        gap_jobs,
        "persist_capital_flow",
        lambda result: {"market_rows": len(result["market_rows"])},
    )

    job = gap_jobs.create_coverage_gap_job(
        table_key="market_moneyflow_daily_v2",
        start_date="2026-08-01",
        end_date="2026-08-31",
    )
    gap_jobs.execute_coverage_gap_job(job["job_id"])
    result = gap_jobs.get_coverage_gap_job(job["job_id"])

    assert result is not None
    assert result["status"] == "succeeded"
    assert result["success_count"] == len(missing_dates)
    assert result["failed_count"] == 0


def test_gap_job_recovers_running_job_after_backend_restart(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_calendar_and_universe()
    job = gap_jobs.create_coverage_gap_job(
        table_key="stock_daily_v2",
        start_date="20260803",
        end_date="20260805",
        max_symbols=10,
    )

    conn = connection.get_conn()
    try:
        conn.execute(
            """
            UPDATE coverage_gap_job_v2
            SET status='running', started_at=?
            WHERE job_id=?
            """,
            ("2026-01-01T00:00:00+00:00", job["job_id"]),
        )
        conn.commit()
    finally:
        conn.close()

    recovered = gap_jobs.recover_stale_coverage_gap_jobs()
    result = gap_jobs.get_coverage_gap_job(job["job_id"])

    assert recovered == 1
    assert result["status"] == "failed"
    assert result["summary"]["recovered_after_restart"] is True
    assert result["summary"]["recovery_reason"] == "backend_restart"
    assert "服务重启" in (result["error_message"] or "")


def test_gap_job_recovers_queued_job_after_backend_restart(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_calendar_and_universe()
    job = gap_jobs.create_coverage_gap_job(
        table_key="stock_daily_v2",
        start_date="20260803",
        end_date="20260805",
        max_symbols=10,
    )

    conn = connection.get_conn()
    try:
        conn.execute(
            "UPDATE coverage_gap_job_v2 SET requested_at=? WHERE job_id=?",
            ("2026-01-01T00:00:00+00:00", job["job_id"]),
        )
        conn.commit()
    finally:
        conn.close()

    assert gap_jobs.recover_stale_coverage_gap_jobs() == 1
    result = gap_jobs.get_coverage_gap_job(job["job_id"])

    assert result["status"] == "failed"
    assert result["summary"]["recovered_after_restart"] is True
