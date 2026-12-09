from app.data_sources.financial_derivation import (
    DERIVED_FINANCIAL_SOURCE_ID,
    derive_financial_records,
)


def test_derive_financial_records_keeps_report_period_and_formula_evidence():
    income = [
        {
            "ts_code": "000001.SZ",
            "ann_date": "2026-08-20",
            "end_date": "2026-06-30",
            "total_revenue": 120.0,
            "oper_cost": 90.0,
            "n_income_attr_p": 12.0,
        },
        {
            "ts_code": "000001.SZ",
            "ann_date": "2025-08-20",
            "end_date": "2025-06-30",
            "total_revenue": 100.0,
            "oper_cost": 80.0,
            "n_income_attr_p": 10.0,
        },
    ]
    balance = [
        {
            "ts_code": "000001.SZ",
            "ann_date": "2026-08-20",
            "end_date": "2026-06-30",
            "total_assets": 500.0,
            "total_liab": 300.0,
            "total_hldr_eqy_exc_min_int": 200.0,
        },
        {
            "ts_code": "000001.SZ",
            "ann_date": "2025-08-20",
            "end_date": "2025-06-30",
            "total_assets": 450.0,
            "total_liab": 270.0,
            "total_hldr_eqy_exc_min_int": 180.0,
        },
    ]

    records = derive_financial_records(income, balance, start_period="2026-06-30", end_period="2026-06-30")

    assert len(records) == 1
    record = records[0]
    assert record["report_period"] == "2026-06-30"
    assert record["grossprofit_margin"] == 25.0
    assert record["debt_to_assets"] == 60.0
    assert record["revenue_yoy"] == 20.0
    assert record["netprofit_yoy"] == 20.0
    assert record["roe"] == 6.315789
    assert record["derivation"]["source_id"] == DERIVED_FINANCIAL_SOURCE_ID
    assert record["derivation"]["endpoints"] == ["income", "balancesheet"]


def test_derive_financial_records_does_not_fill_missing_values_with_zero():
    records = derive_financial_records(
        [{"ts_code": "000001.SZ", "end_date": "2026-06-30", "total_revenue": 100}],
        [],
        start_period="2026-06-30",
        end_period="2026-06-30",
    )

    assert records == []


def test_derive_financial_records_prefers_operating_cost_for_gross_margin():
    records = derive_financial_records(
        [{
            "ts_code": "000001.SZ",
            "ann_date": "2026-08-20",
            "end_date": "2026-06-30",
            "total_revenue": 100.0,
            "oper_cost": 40.0,
            "total_cogs": 80.0,
            "n_income_attr_p": 10.0,
        }],
        [],
        start_period="2026-06-30",
        end_period="2026-06-30",
    )

    assert records[0]["grossprofit_margin"] == 60.0
    assert records[0]["data_version"] == "derived-v2"


def test_derive_financial_records_does_not_treat_total_cogs_as_gross_cost():
    records = derive_financial_records(
        [{
            "ts_code": "000001.SZ",
            "ann_date": "2026-08-20",
            "end_date": "2026-06-30",
            "total_revenue": 100.0,
            "total_cogs": 80.0,
            "n_income_attr_p": 10.0,
        }],
        [],
        start_period="2026-06-30",
        end_period="2026-06-30",
    )

    assert records[0]["grossprofit_margin"] is None
