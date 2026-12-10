import pandas as pd

from app.data_history import financial_vip


def test_vip_fetch_filters_target_stocks_and_keeps_exact_fields(monkeypatch):
    captured = {}

    def fake_query(api_name, **kwargs):
        captured["api_name"] = api_name
        captured.update(kwargs)
        return pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "end_date": "20250930",
                    "ann_date": "20251030",
                    "roe": 8.2,
                    "grossprofit_margin": 24.5,
                    "netprofit_margin": 10.1,
                    "debt_to_assets": 68.0,
                    "or_yoy": 4.1,
                    "netprofit_yoy": 6.8,
                },
                {
                    "ts_code": "600000.SH",
                    "end_date": "20250930",
                    "ann_date": "20251030",
                    "roe": 7.0,
                    "grossprofit_margin": None,
                    "netprofit_margin": 9.0,
                    "debt_to_assets": 72.0,
                    "or_yoy": 3.0,
                    "netprofit_yoy": 4.0,
                },
            ]
        )

    monkeypatch.setattr(financial_vip, "query_tushare_df_paginated", fake_query)
    result = financial_vip.fetch_tushare_financial_vip_records(
        report_periods=["2025-09-30"],
        stock_codes=["000001"],
    )

    assert captured["api_name"] == "fina_indicator_vip"
    assert captured["params"] == {"period": "20250930"}
    assert captured["strict_complete"] is True
    assert len(result["records"]) == 1
    assert result["records"][0]["stock_code"] == "000001"
    assert result["records"][0]["report_period"] == "2025-09-30"
    assert result["records"][0]["data_version"] == "fina-indicator-vip-v1"
    assert result["missing_target_cells"] == []


def test_vip_fetch_reports_missing_target_cells_and_retries_period(monkeypatch):
    calls = 0

    def flaky_query(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("temporary source failure")
        return pd.DataFrame(
            [{
                "ts_code": "000001.SZ",
                "end_date": "20260630",
                "ann_date": "20260730",
                "roe": 8.2,
                "grossprofit_margin": 24.5,
                "netprofit_margin": 10.1,
                "debt_to_assets": 68.0,
                "or_yoy": 4.1,
                "netprofit_yoy": 6.8,
            }]
        )

    monkeypatch.setattr(financial_vip, "query_tushare_df_paginated", flaky_query)
    result = financial_vip.fetch_tushare_financial_vip_records(
        report_periods=["2026-06-30"],
        stock_codes=["000001", "002731"],
        target_cells=[
            {"stock_code": "000001", "report_period": "2026-06-30"},
            {"stock_code": "002731", "report_period": "2025-12-31"},
        ],
        max_retries=1,
    )

    assert calls == 2
    assert result["observed_periods"] == ["2026-06-30"]
    assert result["errors"] == []
    assert result["missing_target_cells"] == [
        {"stock_code": "002731", "report_period": "2025-12-31"}
    ]


def test_statement_derived_fetch_uses_statement_facts_for_target_cells(monkeypatch):
    def fake_query(api_name, **kwargs):
        if api_name == "income":
            return pd.DataFrame([
                {"ts_code": "000001.SZ", "ann_date": "2026-08-20", "end_date": "2026-06-30", "total_revenue": 120, "total_cogs": 90, "n_income_attr_p": 12},
                {"ts_code": "000001.SZ", "ann_date": "2025-08-20", "end_date": "2025-06-30", "total_revenue": 100, "total_cogs": 80, "n_income_attr_p": 10},
            ])
        return pd.DataFrame([
            {"ts_code": "000001.SZ", "ann_date": "2026-08-20", "end_date": "2026-06-30", "total_assets": 500, "total_liab": 300, "total_hldr_eqy_exc_min_int": 200},
            {"ts_code": "000001.SZ", "ann_date": "2025-08-20", "end_date": "2025-06-30", "total_assets": 450, "total_liab": 270, "total_hldr_eqy_exc_min_int": 180},
        ])

    monkeypatch.setattr(financial_vip, "query_tushare_df", fake_query)
    result = financial_vip.fetch_tushare_financial_statement_derived_records(
        report_periods=["2026-06-30"],
        stock_codes=["000001"],
        target_cells=[{"stock_code": "000001", "report_period": "2026-06-30"}],
        as_of="2026-09-20",
    )

    assert len(result["records"]) == 1
    assert result["records"][0]["roe"] == 6.315789
    assert result["records"][0]["revenue_yoy"] == 20.0
    assert result["missing_target_cells"] == []


def test_statement_derived_fetch_uses_bj_exchange_for_920_codes(monkeypatch):
    calls = []

    def fake_query(api_name, **kwargs):
        calls.append(kwargs["params"]["ts_code"])
        return pd.DataFrame()

    monkeypatch.setattr(financial_vip, "query_tushare_df", fake_query)
    financial_vip.fetch_tushare_financial_statement_derived_records(
        report_periods=["2026-06-30"],
        stock_codes=["920575"],
        target_cells=[{"stock_code": "920575", "report_period": "2026-06-30"}],
        as_of="2026-09-20",
    )

    assert calls == ["920575.BJ", "920575.BJ"]
