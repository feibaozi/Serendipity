from __future__ import annotations

import sys
import types

import pandas as pd
import pytest

from app.data_history import financial_baostock


class _Result:
    error_code = "0"
    error_msg = "success"

    def __init__(self, rows):
        self._rows = rows

    def get_data(self):
        return pd.DataFrame(self._rows)


def test_baostock_normalizes_ratios_and_derives_revenue_growth(monkeypatch):
    calls = []

    def query_profit_data(*, code, year, quarter):
        calls.append(("profit", code, year, quarter))
        if year == 2025:
            return _Result([{
                "statDate": "2025-12-31",
                "pubDate": "2026-03-21",
                "roeAvg": "0.1",
                "gpMargin": "0.2",
                "npMargin": "0.05",
                "MBRevenue": "120",
            }])
        return _Result([{"statDate": "2024-12-31", "MBRevenue": "100"}])

    fake = types.SimpleNamespace(
        login=lambda: types.SimpleNamespace(error_code="0", error_msg="success"),
        logout=lambda: None,
        query_profit_data=query_profit_data,
        query_growth_data=lambda **kwargs: _Result([{"statDate": "2025-12-31", "YOYPNI": "0.3"}]),
        query_balance_data=lambda **kwargs: _Result([{"statDate": "2025-12-31", "liabilityToAsset": "0.4"}]),
    )
    monkeypatch.setitem(sys.modules, "baostock", fake)

    result = financial_baostock.fetch_baostock_financial_records(
        report_periods=["2025-12-31"],
        stock_codes=["000001"],
    )

    assert result["missing_target_cells"] == []
    assert result["observed_periods"] == ["2025-12-31"]
    record = result["records"][0]
    assert record["roe"] == 10.0
    assert record["grossprofit_margin"] == 20.0
    assert record["debt_to_assets"] == 40.0
    assert record["netprofit_yoy"] == 30.0
    assert record["revenue_yoy"] == pytest.approx(20.0)
    assert record["derivation"]["revenue_yoy"]["formula"]
    assert ("profit", "sz.000001", 2024, 4) in calls


def test_baostock_reports_no_observation_without_fabricating_a_row(monkeypatch):
    fake = types.SimpleNamespace(
        login=lambda: types.SimpleNamespace(error_code="0", error_msg="success"),
        logout=lambda: None,
        query_profit_data=lambda **kwargs: _Result([]),
        query_growth_data=lambda **kwargs: _Result([]),
        query_balance_data=lambda **kwargs: _Result([]),
    )
    monkeypatch.setitem(sys.modules, "baostock", fake)

    result = financial_baostock.fetch_baostock_financial_records(
        report_periods=["2026-06-30"],
        stock_codes=["002731"],
    )

    assert result["records"] == []
    assert result["source_no_observation_periods"] == ["2026-06-30"]
    assert result["missing_target_cells"] == [{"stock_code": "002731", "report_period": "2026-06-30"}]
