from pathlib import Path

import pandas as pd
import pytest

from app.data_history.capital_flow import (
    fetch_capital_flow,
    fetch_stock_moneyflow,
    get_capital_flow_coverage,
    normalize_capital_event_record,
    persist_capital_flow,
)
from app.data_history.coverage import get_table_coverage
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "capital-flow.db")


def test_capital_event_normalization_requires_reason():
    try:
        normalize_capital_event_record({"trade_date": "20260821", "ts_code": "000001.SZ"})
    except ValueError as exc:
        assert "reason" in str(exc)
    else:
        raise AssertionError("missing reason must be rejected")


def test_capital_flow_fetch_and_persist_is_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [{"trade_date": "2026-08-21", "is_open": 1}],
        source_id="test/calendar",
        quality_status="passed",
    )

    def fake_query(api_name, *, params=None, fields="", **kwargs):
        if api_name == "moneyflow":
            return pd.DataFrame([{
                "ts_code": "000001.SZ", "trade_date": "20260821",
                "buy_sm_vol": 1, "buy_sm_amount": 2, "buy_md_vol": 3, "buy_md_amount": 4,
                "buy_lg_vol": 5, "buy_lg_amount": 6, "buy_elg_vol": 7, "buy_elg_amount": 8,
                "net_mf_vol": 9, "net_mf_amount": 10,
            }])
        if api_name == "moneyflow_hsgt":
            return pd.DataFrame([{
                "trade_date": "20260821", "ggt_ss": 1, "ggt_sz": 2,
                "hgt": 3, "sgt": 4, "north_money": 5, "south_money": 6,
            }])
        if api_name == "top_list":
            return pd.DataFrame([{
                "trade_date": "20260821", "ts_code": "000001.SZ", "name": "平安银行",
                "close": 10, "pct_chg": 2, "turnover_rate": 3, "amount": 4,
                "l_sell": 5, "l_buy": 6, "l_amount": 7, "net_amount": 8,
                "net_rate": 9, "amount_rate": 10, "float_values": 11, "reason": "测试上榜",
            }])
        raise AssertionError(api_name)

    monkeypatch.setattr("app.data_history.capital_flow.query_tushare_df", fake_query)
    monkeypatch.setattr("app.data_history.capital_flow.query_quant_df", fake_query)
    result = fetch_capital_flow("2026-08-21", "2026-08-21")
    assert result["status"] == "passed"
    assert len(result["stock_rows"]) == 1
    assert len(result["market_rows"]) == 1
    assert len(result["event_rows"]) == 1
    first = persist_capital_flow(result)
    second = persist_capital_flow(result)
    assert first == second

    conn = connection.get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM stock_moneyflow_daily_v2").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM market_moneyflow_daily_v2").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM capital_event_v2").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM capital_flow_fact_coverage_v2").fetchone()[0] == 3
        assert conn.execute(
            "SELECT fetch_status FROM capital_flow_fact_coverage_v2 "
            "WHERE source_id='tushare/moneyflow_hsgt'"
        ).fetchone()[0] == "passed"
    finally:
        conn.close()
    coverage = get_capital_flow_coverage("2026-08-21", "2026-08-21")
    assert coverage["status"] == "passed"
    assert coverage["by_source"]["tushare/top_list"]["covered_date_count"] == 1


def test_stock_connect_closed_day_is_not_a_market_moneyflow_gap(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2025-07-01", "is_open": 1},
            {"trade_date": "2025-07-02", "is_open": 1},
        ],
        source_id="test/calendar",
        quality_status="passed",
    )

    def fake_query(api_name, *, params=None, fields="", **kwargs):
        trade_date = str((params or {}).get("trade_date") or "20250702")
        if api_name == "moneyflow_hsgt":
            return pd.DataFrame([{
                "trade_date": "20250702", "ggt_ss": 1, "ggt_sz": 2,
                "hgt": 3, "sgt": 4, "north_money": 5, "south_money": 6,
            }])
        if api_name == "moneyflow":
            return pd.DataFrame([{
                "ts_code": "000001.SZ", "trade_date": trade_date,
                "buy_sm_vol": 1, "buy_sm_amount": 2, "buy_md_vol": 3, "buy_md_amount": 4,
                "buy_lg_vol": 5, "buy_lg_amount": 6, "buy_elg_vol": 7, "buy_elg_amount": 8,
                "net_mf_vol": 9, "net_mf_amount": 10,
            }])
        if api_name == "top_list":
            return pd.DataFrame([{
                "trade_date": trade_date, "ts_code": "000001.SZ", "name": "平安银行",
                "close": 10, "pct_chg": 2, "turnover_rate": 3, "amount": 4,
                "l_sell": 5, "l_buy": 6, "l_amount": 7, "net_amount": 8,
                "net_rate": 9, "amount_rate": 10, "float_values": 11, "reason": "测试上榜",
            }])
        raise AssertionError(api_name)

    monkeypatch.setattr("app.data_history.capital_flow.query_tushare_df", fake_query)
    monkeypatch.setattr("app.data_history.capital_flow.query_quant_df", fake_query)
    result = fetch_capital_flow("2025-07-01", "2025-07-02")
    closed = next(item for item in result["date_results"] if item["trade_date"] == "2025-07-01")
    assert result["status"] == "passed"
    assert closed["source_results"]["tushare/moneyflow_hsgt"]["status"] == "not_applicable"
    assert closed["errors"] == []

    persist_capital_flow(result)
    coverage = get_capital_flow_coverage(
        "2025-07-01", "2025-07-02", source_id="tushare/moneyflow_hsgt"
    )
    market = coverage["by_source"]["tushare/moneyflow_hsgt"]
    assert market["status"] == "passed"
    assert market["expected_date_count"] == 1
    assert market["covered_date_count"] == 1
    assert market["not_applicable_date_count"] == 1
    assert market["not_applicable_dates"] == ["2025-07-01"]

    table_coverage = get_table_coverage(
        "market_moneyflow_daily_v2",
        start_date="2025-07-01",
        end_date="2025-07-02",
    )
    assert table_coverage["coverage_status"] == "passed"
    assert table_coverage["expected_date_count"] == 1
    assert table_coverage["not_applicable_date_count"] == 1


@pytest.mark.parametrize("records", [
    [{"ts_code": "000001.SZ", "trade_date": "20261022"}],
    [{"ts_code": "000001.SZ", "trade_date": "20261023"}] * 2,
])
def test_stock_moneyflow_rejects_wrong_day_and_duplicates(monkeypatch, records):
    monkeypatch.setattr("app.data_history.capital_flow.query_quant_df", lambda *a, **kw: pd.DataFrame(records))
    with pytest.raises(ValueError):
        fetch_stock_moneyflow("2026-10-23")


def test_stock_only_persist_reports_actual_coverage(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    def reader(api, **kwargs):
        assert api == "moneyflow"
        assert kwargs["identity_fields"] == ("ts_code", "trade_date")
        return pd.DataFrame([{"ts_code": "000001.SZ", "trade_date": "20261023", "net_mf_amount": 10}])
    monkeypatch.setattr("app.data_history.capital_flow.query_quant_df", reader)
    rows = fetch_stock_moneyflow("2026-10-23")
    assert rows[0]["source_id"] == "tushare_relay/moneyflow"
    from app.market_discovery.capital import _source_amount_to_cny
    assert _source_amount_to_cny(10, rows[0]["source_id"], "moneyflow") == 100000
    result = persist_capital_flow({"stock_rows": rows, "status": "passed", "date_results": [
        {"trade_date": "2026-10-23", "source_results": {rows[0]["source_id"]: {"status": "passed", "row_count": 1}}}
    ]})
    assert result["coverage_row_count"] == 1
    assert result["market_rows"] == result["event_rows"] == 0
