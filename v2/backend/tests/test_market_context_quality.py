from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.market_breadth import upsert_market_breadth_records
from app.data_history.market_context_quality import get_market_context_quality
from app.data_history.market_snapshot import upsert_market_snapshot
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market_context.db")


def _calendar() -> None:
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-01", "is_open": 1},
            {"trade_date": "2026-08-02", "is_open": 1},
            {"trade_date": "2026-08-03", "is_open": 1},
        ],
        source_id="calendar/test",
    )


def test_market_context_does_not_scan_unrelated_coverage(monkeypatch, tmp_path):
    from app.data_history import coverage
    _use_temp_db(monkeypatch, tmp_path)
    _calendar()

    def forbidden(**kwargs):
        raise AssertionError("market context must not scan whole database")

    monkeypatch.setattr(coverage, "get_coverage_matrix", forbidden)
    result = get_market_context_quality()
    assert result["end_date"] == "2026-08-03"
    assert result["start_date"] == "2026-07-04"
    assert result["expected_date_count"] == 3


def _complete_breadth(trade_date: str) -> dict:
    return {
        "trade_date": trade_date,
        "amount": 603100000000,
        "up_count": 3200,
        "down_count": 1800,
        "limit_up_count": 57,
        "limit_down_count": 9,
        "broken_board_count": 18,
        "total_stock_count": 5200,
    }


def _snapshot(trade_date: str, status: str = "passed") -> dict:
    return {
        "snapshot_at": f"{trade_date}T15:05:00+08:00",
        "status": status,
        "market_breadth": {"up_count": 3200, "down_count": 1800},
        "source_summary": [{"label": "market_breadth", "source_id": "fake/breadth"}],
        "quality_flags": [] if status == "passed" else ["partial_snapshot"],
    }


def test_market_context_quality_exposes_date_field_and_dependency_gaps(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _calendar()
    upsert_market_breadth_records(
        [
            _complete_breadth("2026-08-01"),
            {**_complete_breadth("2026-08-02"), "broken_board_count": None},
        ],
        source_id="fake/breadth",
    )
    upsert_market_snapshot(_snapshot("2026-08-01"))
    upsert_market_snapshot(_snapshot("2026-08-02", status="degraded"))

    result = get_market_context_quality(
        start_date="2026-08-01",
        end_date="2026-08-03",
    )

    assert result["read_only"] is True
    assert result["expected_date_count"] == 3
    assert result["breadth"]["missing_dates"] == ["2026-08-03"]
    assert result["breadth"]["incomplete_dates"] == ["2026-08-02"]
    assert result["breadth"]["field_missing_dates"]["broken_board_count"] == ["2026-08-02"]
    assert result["snapshot"]["non_passed_dates"] == ["2026-08-02"]
    assert result["snapshot"]["dependency_missing_dates"] == ["2026-08-02", "2026-08-03"]
    assert "market_snapshot_breadth_dependency_incomplete" in result["blocking_reasons"]
    assert result["overall_status"] == "warning"


def test_market_context_quality_api_reports_no_data_as_blocking(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _calendar()
    client = TestClient(app)

    response = client.get(
        "/api/v2/history/quality/market-context"
        "?start_date=2026-08-01&end_date=2026-08-03"
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["overall_status"] == "failed"
    assert payload["data"]["breadth"]["status"] == "failed"
    assert payload["data"]["snapshot"]["status"] == "failed"
    assert payload["data"]["read_only"] is True


def test_market_context_audit_job_is_read_only_and_traceable(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _calendar()
    upsert_market_breadth_records(
        [_complete_breadth("2026-08-01")],
        source_id="fake/breadth",
    )
    client = TestClient(app)

    created = client.post(
        "/api/v2/history/quality/market-context/jobs",
        json={
            "start_date": "2026-08-01",
            "end_date": "2026-08-03",
        },
    )
    jobs = client.get("/api/v2/history/quality/market-context/jobs")
    job_id = created.json()["data"]["job_id"]
    detail = client.get(f"/api/v2/history/quality/market-context/jobs/{job_id}")

    assert created.status_code == 200
    assert created.json()["data"]["status"] == "queued"
    assert jobs.json()["data"]["count"] == 1
    assert detail.json()["data"]["status"] == "failed"
    assert detail.json()["data"]["summary"]["read_only"] is True
    assert detail.json()["data"]["summary"]["result"]["breadth"]["row_count"] == 1
    assert detail.json()["data"]["processed_date_count"] == 3

    rerun = client.post(f"/api/v2/history/quality/market-context/jobs/{job_id}/run")
    rerun_detail = client.get(f"/api/v2/history/quality/market-context/jobs/{job_id}")
    assert rerun.status_code == 200
    assert rerun_detail.json()["data"]["status"] == "failed"
    assert rerun_detail.json()["data"]["summary"]["read_only"] is True


def test_market_context_repair_requires_confirmation_and_is_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _calendar()
    daily_records = []
    for trade_date in ("2026-08-01", "2026-08-02"):
        daily_records.extend([
            {"trade_date": trade_date, "stock_code": "000001", "pct_change": 9.9, "amount": 100.0},
            {"trade_date": trade_date, "stock_code": "000002", "pct_change": -2.0, "amount": 200.0},
        ])
    upsert_stock_daily_records(daily_records, source_id="tushare/daily", quality_status="passed")
    client = TestClient(app)

    rejected = client.post(
        "/api/v2/history/quality/market-context/repairs",
        json={"start_date": "2026-08-01", "end_date": "2026-08-03"},
    )
    assert rejected.json()["ok"] is False
    assert "confirm_write" in rejected.json()["error"]

    created = client.post(
        "/api/v2/history/quality/market-context/repairs",
        json={
            "start_date": "2026-08-01",
            "end_date": "2026-08-03",
            "confirm_write": True,
        },
    )
    job_id = created.json()["data"]["job_id"]
    detail = client.get(f"/api/v2/history/quality/market-context/repairs/{job_id}").json()["data"]
    assert created.json()["data"]["status"] == "queued"
    assert detail["status"] == "partial"
    assert detail["breadth_written_count"] == 2
    assert detail["snapshot_written_count"] == 2
    assert detail["failed_date_count"] == 1
    assert detail["summary"]["read_only"] is False
    assert detail["summary"]["repair_policy"]["historical_broken_board"] == "not_invented_when_unavailable"

    rows = client.get("/api/v2/history/market-breadth?start_date=2026-08-01&end_date=2026-08-03").json()["data"]["records"]
    snapshots = client.get("/api/v2/history/market-snapshots?start_date=2026-08-01&end_date=2026-08-03").json()["data"]["snapshots"]
    assert len(rows) == 2
    assert len(snapshots) == 2

    rerun = client.post(f"/api/v2/history/quality/market-context/repairs/{job_id}/run")
    rerun_detail = client.get(f"/api/v2/history/quality/market-context/repairs/{job_id}").json()["data"]
    assert rerun.status_code == 200
    assert rerun_detail["status"] == "partial"
    assert rerun_detail["breadth_written_count"] == 2
    assert rerun_detail["snapshot_written_count"] == 2
