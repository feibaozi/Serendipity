from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.db import connection
from app.db.connection import init_db
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "benchmark-api.db")
    init_db()


def test_benchmark_daily_write_and_coverage_api(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)
    write = client.post(
        "/api/v2/backtests/benchmarks/daily",
        json={
            "benchmark_code": "000300.SH",
            "source_id": "fake/index_daily",
            "quality_status": "passed",
            "records": [{"trade_date": "2026-08-03", "close": 100.0}],
        },
    )
    assert write.status_code == 200
    assert write.json()["data"]["written_count"] == 1

    coverage = client.get(
        "/api/v2/backtests/benchmarks/coverage",
        params={"start_date": "2026-08-03", "end_date": "2026-08-03"},
    )
    assert coverage.status_code == 200
    assert coverage.json()["ok"] is True
    assert coverage.json()["data"]["reason"] == "calendar_has_no_open_dates"
