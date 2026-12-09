from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_sources import router as data_router
from app.data_history.stock_financial import (
    get_stock_financial_quality,
    list_stock_financial_records,
    upsert_stock_financial_records,
)
from app.db import connection
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "financial.db")


def _records():
    return [
        {
            "ts_code": "000001.SZ",
            "name": "Ping An",
            "end_date": "20251231",
            "ann_date": "20260328",
            "roe": "8.2",
            "grossprofit_margin": "24.5",
            "netprofit_margin": "10.1",
            "debt_to_assets": "68.0",
            "or_yoy": "4.1",
            "netprofit_yoy": "6.8",
        },
        {
            "stock_code": "000001",
            "stock_name": "Ping An",
            "report_period": "20250930",
            "roe": 7.9,
            "netprofit_yoy": 2.3,
        },
    ]


def test_financial_upsert_is_idempotent_and_quality_is_traceable(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first = upsert_stock_financial_records(_records(), source_id="fake/fina_indicator")
    second = upsert_stock_financial_records(_records(), source_id="fake/fina_indicator")

    rows = list_stock_financial_records("000001", limit=10)
    quality = get_stock_financial_quality()

    assert first["written_count"] == 2
    assert second["written_count"] == 2
    assert len(rows) == 2
    assert quality["row_count"] == 2
    assert quality["stock_count"] == 1
    assert quality["min_report_period"] == "2025-09-30"
    assert quality["max_report_period"] == "2025-12-31"
    assert quality["missing_roe_count"] == 0


def test_financial_history_api(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    written = client.post(
        "/api/v2/history/stock-financial",
        json={"source_id": "fake/fina_indicator", "records": _records()},
    )
    read = client.get("/api/v2/history/stock-financial?symbol=000001")
    quality = client.get("/api/v2/history/quality/stock-financial")
    overview = client.get("/api/v2/history/quality/overview")

    assert written.status_code == 200
    assert written.json()["data"]["written_count"] == 2
    assert read.json()["data"]["count"] == 2
    assert quality.json()["data"]["row_count"] == 2
    assert overview.json()["data"]["tables"]["stock_financial_v2"]["stock_count"] == 1


def test_financial_router_prefers_local_history(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_financial_records(_records(), source_id="fake/fina_indicator")

    def fail_external(*args, **kwargs):
        raise AssertionError("external financial source should not be called")

    monkeypatch.setattr(data_router, "read_category", fail_external)
    result = data_router.get_financial("000001", limit=5)

    assert result["ok"] is True
    assert result["data"]["source"]["audit_status"] == "historical_local"
    assert result["data"]["records"][0]["report_period"] == "2025-12-31"
