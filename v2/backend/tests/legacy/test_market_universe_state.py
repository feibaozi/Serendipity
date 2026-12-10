from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.db import connection
from app.main import app
from app.market_universe.state import (
    get_preferred_stock_master_history,
    get_stock_master_history_quality,
    list_stock_master_history,
    upsert_stock_master_history_records,
    verify_stock_master_history_records,
)
from app.market_universe.service import _state_quality


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "state.db")


def test_history_upsert_is_idempotent_and_preserves_sources(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first = upsert_stock_master_history_records(
        [
            {
                "ts_code": "000001.SZ",
                "name": "One Bank",
                "list_status": "L",
                "is_suspended": 0,
                "list_date": "20200101",
            },
            {
                "stock_code": "300001",
                "name": "*ST Copper",
                "list_status": "P",
                "is_suspended": 1,
                "list_date": "20210101",
            },
            {"stock_code": "not-a-stock", "name": "Skipped"},
        ],
        as_of_date="20260803",
        source_id="tushare/stock_basic_history",
        quality_status="passed",
    )
    assert first["written_count"] == 2
    assert first["skipped_count"] == 1

    updated = upsert_stock_master_history_records(
        [
            {
                "ts_code": "000001.SZ",
                "name": "One Bank Renamed",
                "list_status": "L",
                "is_suspended": 0,
            }
        ],
        as_of_date="20260803",
        source_id="tushare/stock_basic_history",
        quality_status="verified",
    )
    assert updated["written_count"] == 1

    second_source = upsert_stock_master_history_records(
        [
            {
                "ts_code": "000001.SZ",
                "name": "Bank Alias",
                "list_status": "L",
                "is_suspended": 0,
            }
        ],
        as_of_date="20260803",
        source_id="eastmoney/stock_basic_history",
        quality_status="warning",
    )
    assert second_source["written_count"] == 1

    rows = list_stock_master_history(as_of_date="20260803", limit=10)
    assert len(rows) == 3
    one = get_preferred_stock_master_history("000001", "20260803")
    assert one is not None
    assert one["canonical_name"] == "One Bank Renamed"
    assert one["quality_status"] == "verified"

    quality = get_stock_master_history_quality()
    assert quality["row_count"] == 3
    assert quality["stock_count"] == 2
    assert quality["date_count"] == 1
    assert quality["source_count"] == 2
    assert quality["unknown_suspended_count"] == 0
    assert quality["coverage_status"] == "warning"
    assert quality["non_strict_quality_count"] == 1


def test_history_upsert_accepts_per_record_dates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = upsert_stock_master_history_records(
        [
            {"stock_code": "000004", "as_of_date": "20250428", "name": "Old Name"},
            {"stock_code": "000004", "as_of_date": "20250430", "name": "New Name"},
        ],
        source_id="tushare/history-state-sample",
        source_run_id="sample-run",
        quality_status="partial",
    )
    assert result["written_count"] == 2
    assert result["as_of_date"] is None
    assert result["as_of_dates"] == ["2025-04-28", "2025-04-30"]
    rows = list_stock_master_history(
        stock_code="000004",
        source_id="tushare/history-state-sample",
        limit=10,
    )
    assert [row["as_of_date"] for row in rows] == ["2025-04-30", "2025-04-28"]


def test_history_verification_promotes_complete_active_and_boundary_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = upsert_stock_master_history_records(
        [
            {
                "stock_code": "000001",
                "as_of_date": "2025-05-06",
                "name": "One Bank",
                "list_status": "L",
                "is_st": 0,
                "is_suspended": 0,
                "list_date": "20200101",
                "raw_evidence": {
                    "name_source": "current_master_fallback",
                    "st_membership_on_date": False,
                    "suspension_source": "daily_quote_reference",
                },
            },
            {
                "stock_code": "000002",
                "as_of_date": "2025-05-06",
                "list_status": "L",
                "list_date": "20260101",
            },
        ],
        source_id="tushare/history-state-materialized",
        source_run_id="verification-test",
        quality_status="partial",
    )
    assert result["written_count"] == 2
    report = verify_stock_master_history_records(
        source_id="tushare/history-state-materialized",
        source_run_id="verification-test",
        write=True,
    )
    assert report["strict_ready"] is True
    assert report["verified_count"] == 2
    rows = list_stock_master_history(source_id="tushare/history-state-materialized", limit=10)
    assert {row["quality_status"] for row in rows} == {"verified"}


def test_delisted_history_row_does_not_require_active_state_fields():
    assert _state_quality(
        {
            "quality_status": "verified",
            "list_status": "D",
            "list_date": "20100101",
            "delist_date": "20260706",
            "canonical_name": "Delisted Stock",
            "is_st": 0,
            "is_suspended": None,
        },
        as_of=date(2026, 7, 6),
    ) == "verified"


def test_name_is_display_only_but_unknown_suspension_still_blocks(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    base = {"as_of_date": "2026-08-07", "list_status": "L", "list_date": "20200101", "is_st": 0,
            "raw_evidence": {"st_membership_on_date": False, "suspension_source": "daily_quote_reference"}}
    upsert_stock_master_history_records([
        {**base, "stock_code": "000001", "is_suspended": 0},
        {**base, "stock_code": "000002", "is_suspended": None},
    ], source_id="test/display-only", quality_status="partial")
    report = verify_stock_master_history_records(source_id="test/display-only", write=True)
    assert report["verified_count"] == 1
    records = {row["stock_code"]: row for row in list_stock_master_history(source_id="test/display-only")}
    assert _state_quality(records["000001"], as_of=date(2026, 8, 7)) == "verified"
    assert _state_quality(records["000002"], as_of=date(2026, 8, 7)) == "partial"


def test_history_api_roundtrip(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    response = client.post(
        "/api/v2/universe/master/history",
        json={
            "as_of_date": "20260803",
            "source_id": "test/history",
            "quality_status": "passed",
            "records": [
                {
                    "ts_code": "688001.SH",
                    "name": "Future Tech",
                    "list_status": "L",
                    "is_suspended": 0,
                }
            ],
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]["written_count"] == 1

    rows = client.get(
        "/api/v2/universe/master/history",
        params={"stock_code": "688001", "as_of_date": "2026-08-03"},
    )
    assert rows.status_code == 200
    assert rows.json()["data"]["count"] == 1
    assert rows.json()["data"]["records"][0]["canonical_name"] == "Future Tech"

    quality = client.get("/api/v2/universe/master/history/quality")
    assert quality.status_code == 200
    assert quality.json()["data"]["coverage_status"] == "ready"
