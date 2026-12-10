from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.coverage import get_table_coverage
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import (
    get_official_history_scope,
    get_open_trade_dates,
    get_trade_calendar_quality,
    list_trade_calendar_records,
    upsert_trade_calendar_records,
)
from app.data_sources import router as data_router
from app.data_sources.router import DataRouteRequest


from app.db import connection
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "calendar.db")


def test_trade_calendar_write_is_normalized_and_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    records = [
        {"cal_date": "20260801", "is_open": 1},
        {"trade_date": "2026-08-02", "is_open": "0"},
        {"trade_date": "2026/08/03", "is_open": True},
        {"trade_date": "invalid", "is_open": 1},
    ]
    first = upsert_trade_calendar_records(records, source_id="tushare/trade_cal")
    second = upsert_trade_calendar_records(records[:3], source_id="tushare/trade_cal", quality_status="passed")

    assert first["written_count"] == 3
    assert first["skipped_count"] == 1
    assert second["written_count"] == 3
    assert len(list_trade_calendar_records(open_only=False)) == 3
    assert get_open_trade_dates("2026-08-01", "2026-08-03") == ["2026-08-01", "2026-08-03"]
    quality = get_trade_calendar_quality()
    assert quality["open_date_count"] == 2
    assert quality["date_count"] == 3
    assert quality["calendar_status"] == "ready"


def test_official_history_scope_uses_first_open_date(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2024-09-01", "is_open": 0},
            {"trade_date": "2024-09-02", "is_open": 1},
            {"trade_date": "2024-09-03", "is_open": 1},
        ],
        source_id="calendar/source",
    )

    scope = get_official_history_scope()

    assert scope["configured_start_date"] == "2024-09-01"
    assert scope["start_date"] == "2024-09-02"
    assert scope["end_date"] == "2024-09-03"
    assert scope["expected_date_count"] == 2


def test_official_history_scope_waits_for_latest_core_fact(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2024-09-01", "is_open": 0},
            {"trade_date": "2024-09-02", "is_open": 1},
            {"trade_date": "2024-09-03", "is_open": 1},
            {"trade_date": "2024-09-04", "is_open": 1},
        ],
        source_id="calendar/source",
    )
    upsert_stock_daily_records(
        [
            {"stock_code": "000001", "trade_date": "2024-09-02", "close": 10},
            {"stock_code": "000001", "trade_date": "2024-09-03", "close": 11},
        ],
        source_id="tushare/daily",
    )

    scope = get_official_history_scope()

    assert scope["calendar_latest_date"] == "2024-09-04"
    assert scope["core_fact_latest_dates"]["stock_daily_v2"] == "2024-09-03"
    assert scope["end_date"] == "2024-09-03"
    assert scope["settlement_rule"] == "min_core_fact_latest_date"


def test_stock_daily_coverage_reports_actual_missing_trade_dates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-01", "is_open": 1},
            {"trade_date": "2026-08-02", "is_open": 1},
            {"trade_date": "2026-08-03", "is_open": 1},
        ],
        source_id="calendar/source",
    )
    upsert_stock_daily_records(
        [
            {"stock_code": "000001", "trade_date": "2026-08-01", "close": 10},
            {"stock_code": "000001", "trade_date": "2026-08-03", "close": 11},
        ],
        source_id="tushare/daily",
    )

    coverage = get_table_coverage(
        "stock_daily_v2",
        stock_code="000001",
        start_date="2026-08-01",
        end_date="2026-08-03",
    )

    assert coverage["expected_date_count"] == 3
    assert coverage["covered_date_count"] == 2
    assert coverage["missing_date_count"] == 1
    assert coverage["missing_dates"] == ["2026-08-02"]
    assert coverage["coverage_pct"] == 66.67
    assert coverage["coverage_status"] == "warning"


def test_calendar_and_coverage_api_roundtrip(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    write = client.post(
        "/api/v2/history/trade-calendar",
        json={
            "source_id": "calendar/api",
            "records": [
                {"trade_date": "2026-08-01", "is_open": 1},
                {"trade_date": "2026-08-02", "is_open": 1},
            ],
        },
    )
    quality = client.get("/api/v2/history/quality/trade-calendar")
    matrix = client.get(
        "/api/v2/history/quality/coverage"
        "?table_key=stock_daily_v2&stock_code=300750"
        "&start_date=2026-08-01&end_date=2026-08-02"
    )
    matrix_default = client.get("/api/v2/history/quality/coverage")

    assert write.status_code == 200
    assert write.json()["data"]["written_count"] == 2
    assert quality.status_code == 200
    assert quality.json()["data"]["open_date_count"] == 2
    assert matrix.status_code == 200
    assert matrix.json()["data"]["coverage_status"] == "failed"
    assert matrix.json()["data"]["missing_dates"] == ["2026-08-01", "2026-08-02"]
    assert matrix_default.status_code == 200
    assert matrix_default.json()["data"]["start_date"] == "2026-07-03"
    stock_row = next(row for row in matrix_default.json()["data"]["tables"] if row["table_key"] == "stock_daily_v2")
    assert stock_row["expected_date_count"] == 2
    assert stock_row["coverage_status"] == "failed"


def test_tushare_calendar_provider_normalizes_cal_date(monkeypatch):
    monkeypatch.setattr(
        data_router,
        "_post_tushare",
        lambda api_name, params, fields: {
            "fields": ["exchange", "cal_date", "is_open"],
            "items": [["SSE", "20260801", 1], ["SSE", "20260802", 0]],
        },
    )
    result = data_router._read_tushare_trade_calendar(
        DataRouteRequest(
            category="trade_calendar",
            start_date="2026-08-01",
            end_date="2026-08-02",
            limit=5000,
        )
    )
    assert [row["trade_date"] for row in result.records] == ["20260801", "20260802"]
    assert [row["is_open"] for row in result.records] == [1, 0]
