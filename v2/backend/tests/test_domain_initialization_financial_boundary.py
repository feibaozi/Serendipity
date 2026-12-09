from __future__ import annotations

from datetime import date as real_date
from pathlib import Path

from app.data_history.exceptions import upsert_individual_boundary_case
from app.data_history.financial_coverage import ensure_default_financial_periods
from app.data_history.stock_financial import upsert_stock_financial_records
from app.db import connection
from app.domains import initialization


def test_domain_financial_quality_excludes_confirmed_field_boundaries(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "domain_init.db")

    class FrozenDate:
        @classmethod
        def today(cls):
            return real_date(2025, 5, 1)

    monkeypatch.setattr(initialization, "date", FrozenDate)
    ensure_default_financial_periods(as_of="2025-05-01", start_year=2025, end_year=2025)
    upsert_stock_financial_records(
        [{
            "stock_code": "002731",
            "report_period": "2025-03-31",
            "announce_date": "2025-04-20",
        }],
        source_id="fake/financial",
    )
    upsert_individual_boundary_case(
        object_type="stock_financial",
        object_key="002731",
        report_periods=["2025-03-31"],
        fields=["roe", "revenue_yoy", "netprofit_yoy", "grossprofit_margin", "debt_to_assets"],
        evidence={"verification": "fallback_chain_exhausted"},
    )

    result = initialization._domain_financial_quality(["002731", "000001"])

    assert result["expected_cells"] == 1
    assert result["usable_cells"] == 0
    assert result["incomplete_cells"] == 1
    assert result["missing_field_counts"] == {
        "debt_to_assets": 1,
        "grossprofit_margin": 1,
        "netprofit_yoy": 1,
        "revenue_yoy": 1,
        "roe": 1,
    }
    assert result["exception_cell_count"] == 1
    assert result["exception_field_count"] == 5
