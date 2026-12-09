from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.financial_coverage import get_financial_coverage, list_financial_period_calendar
from app.data_history.stock_basic import upsert_stock_basic_records
from app.data_history.exceptions import upsert_individual_boundary_case
from app.data_history.stock_financial import upsert_stock_financial_records
from app.db import connection
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "financial_coverage.db")


def _basic() -> list[dict[str, str]]:
    return [
        {
            "stock_code": "000001",
            "stock_name": "Ping An",
            "list_status": "L",
            "list_date": "2010-01-01",
        }
    ]


def _financial(report_period: str, announce_date: str, *, complete: bool = True) -> dict[str, object]:
    record: dict[str, object] = {
        "stock_code": "000001",
        "stock_name": "Ping An",
        "report_period": report_period,
        "announce_date": announce_date,
        "roe": 8.2,
        "revenue_yoy": 4.1,
        "netprofit_yoy": 6.8,
        "grossprofit_margin": 24.5,
        "debt_to_assets": 68.0,
    }
    if not complete:
        record.pop("netprofit_yoy")
        record.pop("debt_to_assets")
    return record


def test_financial_coverage_uses_stock_period_cells_and_field_rules(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_stock_financial_records(
        [
            _financial("2025-06-30", "2025-08-20", complete=False),
            _financial("2025-09-30", "2025-10-30"),
            _financial("2025-12-31", "2026-04-29"),
        ],
        source_id="fake/financial",
    )

    result = get_financial_coverage(
        as_of="2026-05-01",
        start_period="2025-06-30",
        end_period="2025-12-31",
    )

    assert result["universe_ready"] is True
    assert result["due_report_period_count"] == 3
    assert result["expected_cell_count"] == 3
    assert result["usable_cell_count"] == 2
    assert result["reported_incomplete_count"] == 1
    assert result["missing_overdue_count"] == 0
    assert result["coverage_pct"] == 66.67
    assert result["field_completeness_pct"] == 86.67
    assert result["coverage_status"] == "warning"
    assert result["details"][0]["status"] == "reported_incomplete"


def test_financial_coverage_merges_required_fields_across_sources(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_stock_financial_records(
        [_financial("2025-09-30", "2025-10-30", complete=False)],
        source_id="tushare/fina_indicator_vip",
    )
    supplemental = _financial("2025-09-30", "2025-10-30", complete=False)
    supplemental.pop("roe")
    supplemental["netprofit_yoy"] = 6.8
    supplemental["debt_to_assets"] = 68.0
    upsert_stock_financial_records([supplemental], source_id="baostock/financial")

    result = get_financial_coverage(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
    )

    assert result["usable_cell_count"] == 1
    assert result["reported_incomplete_count"] == 0
    assert result["details"] == []


def test_financial_coverage_prefers_exact_source_over_derived_field(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    exact = _financial("2025-09-30", "2025-10-30")
    exact["grossprofit_margin"] = 22.0
    derived = _financial("2025-09-30", "2025-10-30")
    derived["grossprofit_margin"] = -9999.0
    upsert_stock_financial_records([exact], source_id="tushare/fina_indicator_vip")
    upsert_stock_financial_records([derived], source_id="tushare/income_balancesheet_derived")

    result = get_financial_coverage(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
    )

    assert result["usable_cell_count"] == 1
    assert result["details"] == []


def test_financial_coverage_excludes_confirmed_boundary_from_effective_gate(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_individual_boundary_case(
        object_type="stock_financial",
        object_key="000001",
        report_periods=["2025-09-30"],
        fields=["roe", "revenue_yoy", "netprofit_yoy", "grossprofit_margin", "debt_to_assets"],
        evidence={"verification": "two_sources_no_observation"},
    )

    result = get_financial_coverage(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
    )

    assert result["raw_expected_cell_count"] == 1
    assert result["raw_missing_overdue_count"] == 1
    assert result["expected_cell_count"] == 0
    assert result["confirmed_exception_cell_count"] == 1
    assert result["unresolved_gap_count"] == 0
    assert result["coverage_status"] == "passed"


def test_financial_coverage_rejects_future_announcement_for_replay(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_stock_financial_records(
        [_financial("2025-03-31", "2026-01-01")],
        source_id="fake/financial",
    )

    result = get_financial_coverage(
        as_of="2025-12-31",
        start_period="2025-03-31",
        end_period="2025-03-31",
    )

    assert result["expected_cell_count"] == 1
    assert result["usable_cell_count"] == 0
    assert result["reported_incomplete_count"] == 1
    assert result["details"][0]["reason"] == "announce_date_after_as_of"


def test_financial_coverage_excludes_periods_due_before_listing(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(
        [{
            "stock_code": "301707",
            "stock_name": "New Listing",
            "list_status": "L",
            "list_date": "2026-08-07",
        }],
        source_id="fake/basic",
    )

    result = get_financial_coverage(
        as_of="2026-08-08",
        start_period="2026-03-31",
        end_period="2026-03-31",
    )

    assert result["eligible_stock_count"] == 1
    assert result["applicable_stock_count"] == 0
    assert result["expected_cell_count"] == 0
    assert result["not_applicable_cell_count"] == 1
    assert result["detail_count"] == 0
    assert result["coverage_pct"] is None
    assert result["coverage_status"] == "passed"


def test_financial_coverage_does_not_calculate_without_stock_universe(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_financial_records(
        [_financial("2025-09-30", "2025-10-30")],
        source_id="fake/financial",
    )

    result = get_financial_coverage(
        as_of="2026-04-29",
        start_period="2025-09-30",
        end_period="2025-09-30",
    )

    assert result["universe_ready"] is False
    assert result["coverage_status"] == "stock_universe_missing"
    assert result["coverage_pct"] is None


def test_financial_coverage_api_exposes_rule_and_details(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    financial = client.post(
        "/api/v2/history/stock-financial",
        json={
            "source_id": "fake/financial",
            "records": [_financial("2025-09-30", "2025-10-30", complete=False)],
        },
    )
    coverage = client.get(
        "/api/v2/history/quality/financial-coverage"
        "?as_of=2026-05-01&start_period=2025-09-30&end_period=2025-09-30"
    )
    calendar = client.get(
        "/api/v2/history/financial-period-calendar"
        "?as_of=2026-05-01&start_period=2025-09-30&end_period=2025-09-30"
    )

    assert financial.status_code == 200
    assert coverage.status_code == 200
    assert coverage.json()["data"]["rule_version"] == "v1.1"
    assert coverage.json()["data"]["details"][0]["missing_fields"] == ["netprofit_yoy", "debt_to_assets"]
    assert calendar.status_code == 200
    assert calendar.json()["data"]["count"] == 1


def test_financial_coverage_applies_industry_field_exceptions(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(
        [{
            "stock_code": "000001",
            "stock_name": "Ping An Bank",
            "industry": "银行",
            "list_status": "L",
            "list_date": "2010-01-01",
        }],
        source_id="fake/basic",
    )
    record = _financial("2025-09-30", "2025-10-30")
    record.pop("grossprofit_margin")
    upsert_stock_financial_records([record], source_id="fake/financial")

    result = get_financial_coverage(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
    )

    assert result["coverage_status"] == "passed"
    assert result["coverage_pct"] == 100.0
    assert result["field_completeness_pct"] == 100.0
    assert result["detail_count"] == 0
    assert result["field_rules"]["grossprofit_margin"]["financial_institution"] == "optional"


def test_financial_coverage_treats_multi_finance_as_financial_institution(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(
        [{
            "stock_code": "000563",
            "stock_name": "陕国投A",
            "industry": "多元金融",
            "list_status": "L",
            "list_date": "2010-01-01",
        }],
        source_id="fake/basic",
    )
    record = _financial("2025-09-30", "2025-10-30")
    record["stock_code"] = "000563"
    record.pop("grossprofit_margin")
    upsert_stock_financial_records([record], source_id="fake/financial")

    result = get_financial_coverage(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
    )

    assert result["coverage_status"] == "passed"
    assert result["coverage_pct"] == 100.0
    assert result["field_completeness_pct"] == 100.0
    assert result["detail_count"] == 0


def test_default_financial_calendar_respects_official_history_start(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    periods = list_financial_period_calendar(as_of="2026-09-10", limit=100)
    report_periods = {row["report_period"] for row in periods}

    assert "2024-09-30" in report_periods
    assert "2024-06-30" not in report_periods

    explicit_legacy = list_financial_period_calendar(
        as_of="2026-09-10",
        start_period="2024-06-30",
        end_period="2024-06-30",
        limit=10,
    )
    assert [row["report_period"] for row in explicit_legacy] == ["2024-06-30"]
