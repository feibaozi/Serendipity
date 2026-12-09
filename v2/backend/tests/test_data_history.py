from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.stock_daily import (
    get_stock_daily_quality,
    list_stock_daily_records,
    upsert_stock_daily_records,
)
from app.db import connection
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "history.db")


def test_stock_daily_upsert_is_idempotent_and_normalized(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    records = [
        {
            "ts_code": "000001.SZ",
            "name": "PingAn",
            "trade_date": "20260801",
            "open": "10.0",
            "high": "10.8",
            "low": "9.9",
            "close": "10.5",
            "pre_close": "10.2",
            "pct_chg": "2.94",
            "vol": "12345",
            "amount": "1000000",
        }
    ]
    first = upsert_stock_daily_records(records, source_id="tushare/daily")
    second = upsert_stock_daily_records(records, source_id="tushare/daily", quality_status="passed")

    assert first["written_count"] == 1
    assert second["written_count"] == 1
    assert second["skipped_count"] == 0
    rows = list_stock_daily_records("000001", source_id="tushare/daily")
    assert len(rows) == 1
    assert rows[0]["trade_date"] == "2026-08-01"
    assert rows[0]["stock_code"] == "000001"
    assert rows[0]["close"] == 10.5
    assert rows[0]["quality_status"] == "passed"


def test_stock_daily_quality_reports_coverage_and_invalid_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = upsert_stock_daily_records(
        [
            {"stock_code": "600519", "date": "2026-08-01", "close": 1500},
            {"stock_code": "", "date": "2026-08-01", "close": 1},
        ],
        source_id="source/a",
    )
    quality = get_stock_daily_quality()

    assert result["written_count"] == 1
    assert result["skipped_count"] == 1
    assert quality["row_count"] == 1
    assert quality["stock_count"] == 1
    assert quality["max_trade_date"] == "2026-08-01"
    assert quality["missing_close_rate"] == 0
    assert quality["sources"][0]["source_id"] == "source/a"
    assert quality["source_count"] == 1
    assert quality["latest_fetched_at"] is not None
    assert quality["quality_counts"] == {"unknown": 1}
    assert quality["quality_review_row_count"] == 1
    assert quality["quality_review_rows"][0]["stock_code"] == "600519"


def test_stock_daily_history_api_roundtrip(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)
    write = client.post(
        "/api/v2/history/stock-daily",
        json={
            "source_id": "tushare/daily",
            "records": [{"stock_code": "300750", "trade_date": "20260801", "close": 300}],
        },
    )
    history = client.get("/api/v2/history/stock-daily?symbol=300750")
    quality = client.get("/api/v2/history/quality/stock-daily")

    assert write.status_code == 200
    assert write.json()["data"]["written_count"] == 1
    assert history.status_code == 200
    assert history.json()["data"]["records"][0]["stock_code"] == "300750"
    assert quality.status_code == 200
    assert quality.json()["data"]["stock_count"] == 1
