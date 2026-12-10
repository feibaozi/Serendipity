from __future__ import annotations

from pathlib import Path

import pytest

from fastapi.testclient import TestClient

from app.data_history.stock_basic import upsert_stock_basic_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.main import app
from app.market_universe.service import (
    build_universe_snapshot,
    get_universe_coverage,
    list_universe_members,
    list_universe_snapshots,
    refresh_stock_master,
)


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "universe.db")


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
            {
                "ts_code": "688001.SH",
                "name": "Future Tech",
                "exchange": "SSE",
                "market": "科创板",
                "list_status": "L",
                "list_date": "20260802",
            },
            {
                "ts_code": "600001.SH",
                "name": "Delisted Co",
                "exchange": "SSE",
                "market": "Main",
                "list_status": "D",
                "list_date": "20200101",
                "delist_date": "20260701",
            },
        ],
        source_id="tushare/stock_basic",
        quality_status="passed",
    )
    upsert_stock_basic_records(
        [
            {
                "ts_code": "000001.SZ",
                "name": "Old One Bank",
                "exchange": "SZSE",
                "market": "Main",
                "list_status": "L",
                "list_date": "20200101",
            },
        ],
        source_id="eastmoney/stock_basic",
        quality_status="passed",
    )
    upsert_trade_calendar_records(
        [
            {"trade_date": "20260801", "is_open": 1},
            {"trade_date": "20260802", "is_open": 1},
        ],
        source_id="tushare/trade_cal",
        quality_status="passed",
    )


def test_master_refresh_merges_source_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()

    result = refresh_stock_master(source_run_id="run-basic")
    assert result["master_count"] == 4
    assert result["skipped_count"] == 0

    from app.market_universe.service import get_stock_master_quality, list_stock_master_records

    rows = list_stock_master_records(limit=10)
    one = next(row for row in rows if row["stock_code"] == "000001")
    assert one["canonical_name"] == "One Bank"
    assert "Old One Bank" in one["name_aliases_json"]
    assert one["entity_id"] == "stock:000001.SZ"
    assert one["source_run_id"] == "run-basic"
    assert get_stock_master_quality()["stock_count"] == 4


@pytest.mark.parametrize('source_id', ['tushare_relay/stock_basic', 'datahubco/stock_basic'])
def test_targeted_refresh_prefers_new_quant_fact_and_preserves_other_stocks(monkeypatch, tmp_path, source_id):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    refresh_stock_master(source_run_id="before")
    conn = connection.get_conn()
    before = [tuple(r) for r in conn.execute("SELECT * FROM stock_master_v2 WHERE stock_code!='000001' ORDER BY stock_code")]
    conn.close()
    upsert_stock_basic_records([{
        "ts_code":"000001.SZ", "name":"One Bank", "exchange":"SZSE", "market":"Main",
        "list_status":"D", "list_date":"20200101", "delist_date":"20261019",
    }],source_id=source_id,quality_status="passed",fetched_at="2099-01-01T00:00:00+00:00")
    result = refresh_stock_master(stock_codes=["000001"],source_run_id="targeted")
    assert result["written_count"] == 1
    conn = connection.get_conn()
    try:
        row = dict(conn.execute("SELECT * FROM stock_master_v2 WHERE stock_code='000001'").fetchone())
        assert row["list_status"] == "D"
        assert row["delist_date"] == "2026-10-19"
        assert row["source_id"] == source_id
        assert before == [tuple(r) for r in conn.execute("SELECT * FROM stock_master_v2 WHERE stock_code!='000001' ORDER BY stock_code")]
    finally:
        conn.close()


def test_universe_snapshot_is_point_in_time_and_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    refresh_stock_master(source_run_id="run-basic")

    first = build_universe_snapshot(
        rule_id="ALL_A_LISTED",
        as_of_date="2026-08-01",
        source_run_id="run-universe",
    )
    second = build_universe_snapshot(
        rule_id="ALL_A_LISTED",
        as_of_date="2026-08-01",
        source_run_id="run-universe-retry",
    )
    assert first["snapshot_id"] == second["snapshot_id"]
    assert first["replaced_existing"] is False
    assert second["replaced_existing"] is True
    assert second["member_count"] == 2
    assert second["excluded_count"] == 2
    assert len(list_universe_snapshots(rule_id="ALL_A_LISTED")) == 1

    members = list_universe_members(second["snapshot_id"], limit=10)
    by_code = {row["stock_code"]: row for row in members}
    assert by_code["000001"]["is_included"] == 1
    assert by_code["300750"]["is_included"] == 1
    assert by_code["688001"]["exclusion_reason"] == "listed_after_as_of_date"
    assert by_code["600001"]["exclusion_reason"] == "delisted_before_as_of_date"

    tradable = build_universe_snapshot(
        rule_id="TRADABLE_A",
        as_of_date="2026-08-01",
    )
    assert tradable["member_count"] == 1
    assert tradable["excluded_count"] == 3
    tradable_rows = list_universe_members(tradable["snapshot_id"], included_only=False, limit=10)
    st_row = next(row for row in tradable_rows if row["stock_code"] == "300750")
    assert st_row["exclusion_reason"] == "st_risk"


def test_universe_coverage_reports_missing_business_dates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    refresh_stock_master()
    build_universe_snapshot(rule_id="ALL_A_LISTED", as_of_date="2026-08-01")

    coverage = get_universe_coverage(
        rule_id="ALL_A_LISTED",
        start_date="2026-08-01",
        end_date="2026-08-02",
    )
    assert coverage["expected_date_count"] == 2
    assert coverage["covered_date_count"] == 1
    assert coverage["missing_dates"] == ["2026-08-02"]
    assert coverage["coverage_status"] == "warning"


def test_universe_coverage_defaults_to_official_history_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2024-03-01", "is_open": 1},
            {"trade_date": "2024-09-02", "is_open": 1},
            {"trade_date": "2024-09-03", "is_open": 1},
        ],
        source_id="calendar/source",
    )

    coverage = get_universe_coverage(rule_id="ALL_A_LISTED", market="A_SHARE")

    assert coverage["start_date"] == "2024-09-02"
    assert coverage["end_date"] == "2024-09-03"
    assert coverage["expected_date_count"] == 2
    assert coverage["missing_dates"] == ["2024-09-02", "2024-09-03"]


def test_universe_api_roundtrip(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    client = TestClient(app)

    refresh = client.post("/api/v2/universe/master/refresh", json={"source_run_id": "run-api"})
    assert refresh.status_code == 200
    assert refresh.json()["data"]["master_count"] == 4

    rules = client.get("/api/v2/universe/rules")
    assert rules.status_code == 200
    assert {row["rule_id"] for row in rules.json()["data"]["rules"]} >= {
        "ALL_A_LISTED",
        "TRADABLE_A",
        "RESEARCHABLE_A",
        "BACKTEST_A",
    }

    build = client.post(
        "/api/v2/universe/snapshots/build",
        json={
            "rule_id": "TRADABLE_A",
            "as_of_date": "20260801",
            "source_run_id": "run-api",
        },
    )
    assert build.status_code == 200
    assert build.json()["data"]["member_count"] == 1
    snapshot_id = build.json()["data"]["snapshot_id"]

    master = client.get("/api/v2/universe/master?limit=10")
    members = client.get(f"/api/v2/universe/snapshots/{snapshot_id}/members")
    coverage = client.get(
        "/api/v2/universe/coverage?rule_id=TRADABLE_A&start_date=20260801&end_date=20260802"
    )
    assert master.json()["data"]["count"] == 4
    assert members.json()["data"]["count"] == 4
    assert coverage.json()["data"]["missing_dates"] == ["2026-08-02"]

def test_snapshot_prefers_point_in_time_state_and_marks_missing_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    refresh_stock_master()

    from app.market_universe.state import upsert_stock_master_history_records

    upsert_stock_master_history_records(
        [
            {
                "stock_code": "000001",
                "name": "Renamed One Bank",
                "list_status": "L",
                "is_st": 0,
                "is_suspended": 0,
                "list_date": "20200101",
            },
            {
                "stock_code": "300750",
                "name": "*ST Display Name",
                "list_status": "L",
                "is_st": 0,
                "is_suspended": 0,
                "list_date": "20200101",
            },
        ],
        as_of_date="20260801",
        source_id="verified/history",
        quality_status="verified",
    )

    result = build_universe_snapshot(
        rule_id="TRADABLE_A",
        as_of_date="20260801",
    )
    assert result["state_quality_status"] == "unverified"
    assert result["state_observed_count"] == 2
    assert result["state_missing_count"] == 2

    members = list_universe_members(result["snapshot_id"], limit=10)
    by_code = {row["stock_code"]: row for row in members}
    assert by_code["000001"]["canonical_name"] == "Renamed One Bank"
    assert by_code["000001"]["state_quality_status"] == "verified"
    assert by_code["300750"]["canonical_name"] == "*ST Display Name"
    assert by_code["300750"]["is_included"] == 1


def test_missing_name_carries_last_named_open_day_without_changing_st_state(monkeypatch, tmp_path):
    from app.market_universe.state import upsert_stock_master_history_records, list_stock_master_history

    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    refresh_stock_master()
    upsert_trade_calendar_records([
        {"trade_date": "20260729", "is_open": 1},
        {"trade_date": "20260730", "is_open": 1},
        {"trade_date": "20260731", "is_open": 0},
    ], source_id="tushare/trade_cal", quality_status="passed")
    upsert_stock_master_history_records([
        {"ts_code": "000001.SZ", "as_of_date": "20260729", "name": "Older Bank"},
        {"ts_code": "000001.SZ", "as_of_date": "20260730", "name": "*ST Previous Bank"},
        {"ts_code": "000001.SZ", "as_of_date": "20260731", "name": "Closed Day Name"},
        {"ts_code": "000001.SZ", "as_of_date": "20260802", "name": "Future Bank"},
        {"ts_code": "000001.SZ", "as_of_date": "20260801", "list_status": "L", "is_st": 0,
         "is_suspended": 0, "list_date": "20200101"},
    ], source_id="test/names", quality_status="verified")
    upsert_stock_master_history_records([
        {"ts_code": "000001.SH", "as_of_date": "20260730", "name": "Different Exchange"},
    ], source_id="test/other-exchange", quality_status="verified")

    snapshot = build_universe_snapshot(rule_id="TRADABLE_A", as_of_date="20260801")
    first = list_universe_members(snapshot["snapshot_id"], stock_code="000001")[0]
    assert first["canonical_name"] == "*ST Previous Bank（历史名称，2026-07-30）"
    assert first["is_tradable"] == first["is_included"] == 1
    assert first["state_quality_status"] == "verified"
    history = list_stock_master_history(stock_code="000001", as_of_date="20260801")
    assert history[0]["canonical_name"] is None
    # The listing API also resolves an older stored code placeholder, without rewriting it.
    conn = connection.get_conn()
    try:
        conn.execute("UPDATE market_universe_member_v2 SET canonical_name='000001' WHERE snapshot_id=? AND stock_code='000001'",
                     (snapshot["snapshot_id"],))
        conn.commit()
    finally:
        conn.close()
    assert list_universe_members(snapshot["snapshot_id"], stock_code="000001")[0]["canonical_name"] == first["canonical_name"]
    response = TestClient(app).get(
        f"/api/v2/universe/snapshots/{snapshot['snapshot_id']}/members", params={"stock_code": "000001"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["members"][0]["canonical_name"] == first["canonical_name"]


def test_name_without_prior_observation_never_uses_code_or_future_name(monkeypatch, tmp_path):
    from app.market_universe.state import upsert_stock_master_history_records

    _use_temp_db(monkeypatch, tmp_path)
    _seed_inputs()
    refresh_stock_master()
    upsert_stock_master_history_records([
        {"ts_code": "000001.SZ", "as_of_date": "20260801", "list_status": "L", "is_st": 0,
         "is_suspended": 0, "list_date": "20200101"},
        {"ts_code": "000001.SZ", "as_of_date": "20260802", "name": "Future Bank"},
    ], source_id="test/names", quality_status="verified")
    snapshot = build_universe_snapshot(rule_id="BACKTEST_A", as_of_date="20260801")
    member = list_universe_members(snapshot["snapshot_id"], stock_code="000001")[0]
    assert member["canonical_name"] == "名称待补充"
    assert member["is_included"] == 1
