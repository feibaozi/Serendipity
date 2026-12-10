from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.stock_basic import upsert_stock_basic_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.main import app
from app.market_universe import state_backfill_jobs
from app.market_universe.service import refresh_stock_master


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "state-jobs.db")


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
            }
        ],
        source_id="tushare/stock_basic",
        quality_status="passed",
    )
    upsert_trade_calendar_records(
        [{"trade_date": "20250804", "is_open": 1}],
        source_id="tushare/trade_cal",
        quality_status="passed",
    )
    refresh_stock_master(source_run_id="state-job-test")


def _materialized(as_of_date: str, *, write: bool, source_run_id: str, **_: object) -> dict:
    return {
        "as_of_date": as_of_date,
        "source_errors": [],
        "source_row_counts": {"namechange": 1, "suspend_d": 0, "stock_st": 0, "daily": 1},
        "counts": {"master_count": 1},
        "record_count": 1,
        "write": {"written_count": 1} if write else None,
        "source_run_id": source_run_id,
    }


def test_state_backfill_job_runs_verification_and_rebuilds_snapshot(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    monkeypatch.setattr(state_backfill_jobs, "materialize_history_state", _materialized)
    monkeypatch.setattr(
        state_backfill_jobs,
        "verify_stock_master_history_records",
        lambda **_: {
            "verified_count": 1,
            "by_date": {"2025-08-04": {"total": 1, "verified": 1}},
        },
    )
    rebuilt = []
    monkeypatch.setattr(
        state_backfill_jobs,
        "build_universe_snapshot",
        lambda **kwargs: rebuilt.append(kwargs) or {
            "snapshot_id": "snapshot-test",
            "state_quality_status": "verified",
        },
    )

    job = state_backfill_jobs.create_state_backfill_job(
        as_of_dates=["20250804"],
        dry_run=False,
        source_run_id="state-job-test-run",
    )
    result = state_backfill_jobs.execute_state_backfill_job(job["job_id"])

    assert result["status"] == "succeeded"
    assert result["processed_date_count"] == 1
    assert result["strict_date_count"] == 1
    assert result["history_rows_written"] == 1
    assert result["verified_rows"] == 1
    assert result["snapshot_count"] == 1
    assert rebuilt[0]["as_of_date"] == "2025-08-04"
    assert result["summary"]["overall_quality_status"] == "verified"


def test_state_backfill_job_preserves_partial_verification(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    monkeypatch.setattr(state_backfill_jobs, "materialize_history_state", _materialized)
    monkeypatch.setattr(
        state_backfill_jobs,
        "verify_stock_master_history_records",
        lambda **_: {
            "verified_count": 0,
            "by_date": {"2025-08-04": {"total": 1, "verified": 0, "partial": 1}},
        },
    )
    monkeypatch.setattr(
        state_backfill_jobs,
        "build_universe_snapshot",
        lambda **_: {"snapshot_id": "snapshot-test", "state_quality_status": "unverified"},
    )

    job = state_backfill_jobs.create_state_backfill_job(
        as_of_dates=["2025-08-04"],
        dry_run=False,
    )
    result = state_backfill_jobs.execute_state_backfill_job(job["job_id"])

    assert result["status"] == "succeeded"
    assert result["strict_date_count"] == 0
    assert result["partial_date_count"] == 1
    assert result["summary"]["overall_quality_status"] == "partial"


def test_state_backfill_job_defaults_to_dry_run_and_does_not_rebuild(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    monkeypatch.setattr(state_backfill_jobs, "materialize_history_state", _materialized)
    rebuilt = []
    monkeypatch.setattr(state_backfill_jobs, "build_universe_snapshot", lambda **kwargs: rebuilt.append(kwargs))

    job = state_backfill_jobs.create_state_backfill_job(as_of_dates=["2025-08-04"])
    assert job["max_dates"] == 10
    result = state_backfill_jobs.execute_state_backfill_job(job["job_id"])

    assert result["dry_run"] is True
    assert result["status"] == "succeeded"
    assert result["history_rows_written"] == 0
    assert result["snapshot_count"] == 0
    assert rebuilt == []


def test_state_backfill_api_contract_is_registered():
    schema = TestClient(app).get("/openapi.json").json()

    assert "/api/v2/universe/master/history/backfill" in schema["paths"]
    assert "/api/v2/universe/master/history/backfill/{job_id}" in schema["paths"]
    assert "/api/v2/universe/master/history/backfill/{job_id}/resume" in schema["paths"]


def test_state_backfill_job_persists_each_successful_date_before_failure(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    upsert_trade_calendar_records(
        [{"trade_date": "20250805", "is_open": 1}],
        source_id="tushare/trade_cal",
        quality_status="passed",
    )

    def flaky_materializer(as_of_date, **kwargs):
        if as_of_date == "2025-08-05":
            raise RuntimeError("second date failed")
        return _materialized(as_of_date, **kwargs)

    monkeypatch.setattr(state_backfill_jobs, "materialize_history_state", flaky_materializer)
    job = state_backfill_jobs.create_state_backfill_job(
        as_of_dates=["2025-08-04", "2025-08-05"],
        dry_run=False,
        max_dates=2,
    )
    result = state_backfill_jobs.execute_state_backfill_job(job["job_id"])

    assert result["status"] == "partial"
    assert result["processed_date_count"] == 1
    assert result["last_completed_date"] == "2025-08-04"


def test_state_backfill_job_clears_recovered_failure_on_resume(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    calls = {"count": 0}

    def flaky_materializer(as_of_date, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("temporary provider failure")
        return _materialized(as_of_date, **kwargs)

    monkeypatch.setattr(state_backfill_jobs, "materialize_history_state", flaky_materializer)
    monkeypatch.setattr(
        state_backfill_jobs,
        "verify_stock_master_history_records",
        lambda **_: {"verified_count": 1, "by_date": {"2025-08-04": {"total": 1, "verified": 1}}},
    )
    monkeypatch.setattr(
        state_backfill_jobs,
        "build_universe_snapshot",
        lambda **_: {"snapshot_id": "snapshot-test", "state_quality_status": "verified"},
    )

    job = state_backfill_jobs.create_state_backfill_job(
        as_of_dates=["2025-08-04"],
        dry_run=False,
    )
    first = state_backfill_jobs.execute_state_backfill_job(job["job_id"])
    assert first["status"] == "failed"
    assert first["failed_date_count"] == 1

    resumed = state_backfill_jobs.resume_state_backfill_job(job["job_id"])
    assert resumed["status"] == "succeeded"
    assert resumed["failed_date_count"] == 0
    assert resumed["summary"]["failed_dates"] == []
    assert resumed["summary"]["recovered_dates"][0]["as_of_date"] == "2025-08-04"
    assert resumed["summary"]["retry_failures"][0]["as_of_date"] == "2025-08-04"
