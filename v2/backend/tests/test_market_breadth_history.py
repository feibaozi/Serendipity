from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.data_history.market_breadth import (
    derive_market_breadth_from_stock_daily,
    get_market_breadth_quality,
    list_market_breadth_records,
    upsert_market_breadth_records,
)
from app.data_history import market_breadth_adapter
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_sources import router as data_router
from app.db import connection
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "breadth.db")


def _records():
    return [
        {
            "trade_date": "20260801",
            "amount": "603100000000",
            "amount_unit": "yuan",
            "up_count": 3200,
            "down_count": 1800,
            "limit_up_count": 57,
            "limit_down_count": 9,
            "broken_board_count": 18,
            "total_stock_count": 5200,
            "derivation": {"formula_version": "test-v1", "amount": "sum(provider_amount)"},
        },
        {
            "trade_date": "20260731",
            "amount": 510000000000,
            "up_count": 2400,
            "down_count": 2600,
            "limit_up_count": 41,
            "limit_down_count": 12,
        },
    ]


def test_market_breadth_upsert_is_idempotent_and_quality_is_traceable(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first = upsert_market_breadth_records(_records(), source_id="fake/spot")
    second = upsert_market_breadth_records(_records(), source_id="fake/spot")

    rows = list_market_breadth_records(limit=10)
    quality = get_market_breadth_quality()

    assert first["written_count"] == 2
    assert second["written_count"] == 2
    assert len(rows) == 2
    assert rows[0]["trade_date"] == "2026-08-01"
    assert rows[0]["amount_unit"] == "yuan"
    assert '"formula_version": "test-v1"' in rows[0]["derivation_json"]
    assert quality["row_count"] == 2
    assert quality["date_count"] == 2
    assert quality["source_count"] == 1
    assert quality["missing_broken_board_count"] == 1
    assert quality["max_trade_date"] == "2026-08-01"


def test_market_breadth_history_api(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    written = client.post(
        "/api/v2/history/market-breadth",
        json={"source_id": "fake/spot", "records": _records()},
    )
    read = client.get("/api/v2/history/market-breadth?trade_date=2026-08-01")
    quality = client.get("/api/v2/history/quality/market-breadth")
    overview = client.get("/api/v2/history/quality/overview")

    assert written.status_code == 200
    assert written.json()["data"]["written_count"] == 2
    assert read.json()["data"]["count"] == 1
    assert quality.json()["data"]["row_count"] == 2
    assert overview.json()["data"]["tables"]["market_breadth_daily_v2"]["date_count"] == 2


def test_market_breadth_router_prefers_local_history(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_market_breadth_records(_records(), source_id="fake/spot")

    def fail_external(*args, **kwargs):
        raise AssertionError("external breadth source should not be called")

    monkeypatch.setattr(data_router, "read_category", fail_external)
    result = data_router.get_market_breadth(limit=5)

    assert result["ok"] is True
    assert result["data"]["source"]["audit_status"] == "historical_local"
    assert result["data"]["records"][0]["trade_date"] == "2026-08-01"
    assert result["data"]["records"][0]["derivation"]["formula_version"] == "test-v1"


def test_market_breadth_derivation_is_complete_only_when_inputs_are_complete(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_daily_records(
        [
            {"stock_code": "000001", "trade_date": "2026-08-01", "pct_change": 10, "amount": 100},
            {"stock_code": "000002", "trade_date": "2026-08-01", "pct_change": -10, "amount": 200},
        ],
        source_id="tushare/daily",
    )

    record = derive_market_breadth_from_stock_daily("20260801")

    assert record is not None
    assert record["amount"] == 300000
    assert record["amount_unit"] == "CNY"
    assert record["up_count"] == 1
    assert record["down_count"] == 1
    assert record["limit_up_count"] == 1
    assert record["limit_down_count"] == 1
    assert record["broken_board_count"] is None
    assert record["derivation"]["input_source_id"] == "tushare/daily"

    upsert_stock_daily_records(
        [{"stock_code": "000003", "trade_date": "2026-08-02", "pct_change": 1}],
        source_id="tushare/daily",
    )
    partial = derive_market_breadth_from_stock_daily("2026-08-02")

    assert partial is not None
    assert partial["amount"] is None
    assert partial["up_count"] == 1
    assert partial["derivation"]["missing_amount_count"] == 1
    assert partial["derivation"]["source_amount_unit"] == "thousand_CNY"


def test_market_breadth_adapter_requires_approved_baseline(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_daily_records(
        [{"stock_code": "000001", "trade_date": "2026-08-01", "pct_change": 1, "amount": 100}],
        source_id="tushare/daily",
    )

    with pytest.raises(ValueError, match="No approved primary source baseline"):
        market_breadth_adapter.fetch_and_write_market_breadth("2026-08-01")


def test_relay_facts_use_daily_contract_not_live_quote_channel(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_daily_records([
        {"stock_code": "000001", "trade_date": "2026-08-01", "pct_change": 1, "amount": 100},
    ], source_id="tushare_relay/daily", quality_status="passed")
    def baseline(category, source_id):
        assert category == "market_breadth"
        return {"baseline_id": "approved-breadth", "source_probe_job_id": "probe"}
    monkeypatch.setattr(market_breadth_adapter, "require_approved_baseline", baseline)
    result = market_breadth_adapter.fetch_and_write_market_breadth("2026-08-01")
    assert result["input_governance"][0]["source_id"] == "tushare_relay/daily"


def test_unverified_daily_facts_cannot_enter_governed_width(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_daily_records([
        {"stock_code": "000001", "trade_date": "2026-08-01", "pct_change": 1, "amount": 100},
    ], source_id="tushare_relay/daily", quality_status="unknown")
    monkeypatch.setattr(market_breadth_adapter, "require_approved_baseline", lambda *a: {})
    with pytest.raises(ValueError, match="verified persisted daily"):
        market_breadth_adapter.fetch_and_write_market_breadth("2026-08-01")
    assert not list_market_breadth_records(trade_date="2026-08-01")


def test_market_breadth_adapter_writes_idempotently_and_keeps_quality_trace(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_daily_records(
        [{"stock_code": "000001", "trade_date": "2026-08-01", "pct_change": 1, "amount": 100}],
        source_id="tushare/daily",
        quality_status="passed",
    )
    monkeypatch.setattr(
        market_breadth_adapter,
        "require_approved_baseline",
        lambda category, source_id: {
            "baseline_id": f"baseline-{category}",
            "source_probe_job_id": f"probe-{category}",
        },
    )

    first = market_breadth_adapter.fetch_and_write_market_breadth("2026-08-01")
    second = market_breadth_adapter.fetch_and_write_market_breadth("2026-08-01")
    rows = list_market_breadth_records(source_id="derived/stock_daily_v2", limit=10)

    assert first["quality_status"] == "partial"
    assert "derived_from_stock_daily_v2" in first["quality_flags"]
    assert "source_capability_gap:broken_board_count" in first["quality_flags"]
    assert first["governance"]["baseline_id"] == "baseline-market_breadth"
    assert first["input_governance"][0]["contract"] == "persisted_daily_fact_v1"
    assert first["input_governance"][0]["source_id"] == "tushare/daily"
    assert second["write"]["written_count"] == 1
    assert len(rows) == 1
    assert rows[0]["baseline_id"] == "baseline-market_breadth"
    assert rows[0]["source_probe_job_id"] == "probe-market_breadth"
    assert '"contract": "persisted_daily_fact_v1"' in rows[0]["derivation_json"]


def test_market_breadth_adapter_uses_verified_limit_event_coverage(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_daily_records(
        [{"stock_code": "000001", "trade_date": "2026-08-01", "pct_change": 1, "amount": 100}],
        source_id="tushare/daily",
        quality_status="passed",
    )
    connection.init_db()
    conn = connection.get_conn()
    try:
        conn.execute(
            """
            INSERT INTO stock_limit_fact_coverage_v2
            (trade_date, source_id, fetch_status, row_count, fetched_at, quality_status)
            VALUES (?, ?, 'passed', 1, ?, 'passed')
            """,
            ("2026-08-01", "tushare_relay/limit_list_d", "2026-08-01T16:00:00Z"),
        )
        conn.execute(
            """
            INSERT INTO stock_limit_event_v2
            (trade_date, stock_code, limit_type, source_id, fetched_at)
            VALUES (?, ?, 'broken_board', ?, ?)
            """,
            ("2026-08-01", "000001", "tushare_relay/limit_list_d", "2026-08-01T16:00:00Z"),
        )
        conn.commit()
    finally:
        conn.close()
    monkeypatch.setattr(
        market_breadth_adapter,
        "require_approved_baseline",
        lambda category, source_id: {
            "baseline_id": f"baseline-{category}",
            "source_probe_job_id": f"probe-{category}",
        },
    )

    result = market_breadth_adapter.fetch_and_write_market_breadth("2026-08-01")
    rows = list_market_breadth_records(source_id="derived/stock_daily_v2", limit=10)

    assert result["quality_status"] == "passed"
    assert result["read"]["capability_gaps"] == []
    assert rows[0]["broken_board_count"] == 1
    assert rows[0]["data_version"] == "market_breadth_from_stock_daily_plus_limit_coverage_v2"
    assert rows[0]["derivation_json"]
    assert '"formula_version": "market_breadth_from_stock_daily_plus_limit_coverage_v2"' in rows[0]["derivation_json"]


def test_market_breadth_fetch_write_api_requires_explicit_confirmation(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    response = client.post(
        "/api/v2/history/market-breadth/fetch-write",
        json={"trade_date": "2026-08-01"},
    )

    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert response.json()["data"]["code"] == "write_confirmation_required"
