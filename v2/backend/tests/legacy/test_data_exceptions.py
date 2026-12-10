from __future__ import annotations

from pathlib import Path

from app.api import data_history
from app.data_history.exceptions import (
    get_exception_summary,
    list_exception_cases,
    list_confirmed_financial_exemption_cells,
    materialize_financial_boundary_cases,
    sync_financial_exception_cases,
    upsert_individual_boundary_case,
    upsert_source_no_observation_case,
)
from app.db import connection


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "exceptions.db")


def _coverage(*, missing_codes: list[str], reported_incomplete: int = 0) -> dict:
    return {
        "as_of": "2026-09-07",
        "details": [
            {
                "stock_code": code,
                "report_period": "2026-06-30",
                "expected_due_date": "2026-08-31",
                "source_id": None,
                "status": "missing_overdue",
                "reason": "no_record",
            }
            for code in missing_codes
        ],
        "missing_overdue_stock_codes": missing_codes,
        "missing_overdue_count": len(missing_codes),
        "reported_incomplete_count": reported_incomplete,
        "source_failed_count": 0,
        "coverage_status": "warning" if missing_codes or reported_incomplete else "passed",
        "coverage_pct": 99.0,
        "usable_cell_count": 99,
        "due_report_period_count": 1,
        "report_periods": [{"report_period": "2026-06-30"}],
    }


def test_source_no_observation_case_is_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first = upsert_source_no_observation_case(
        object_type="stock_financial",
        object_key="002731",
        affected_periods=["2026-06-30", "2025-12-31"],
    )
    second = upsert_source_no_observation_case(
        object_type="stock_financial",
        object_key="002731",
        affected_periods=["2025-12-31", "2026-06-30"],
    )

    assert first["case_id"] == second["case_id"]
    assert get_exception_summary()["total_count"] == 1
    assert list_exception_cases(object_key="002731")[0]["blocking"] is False


def test_individual_boundary_is_exact_and_non_retryable(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    case = upsert_individual_boundary_case(
        object_type="stock_financial",
        object_key="002731",
        report_periods=["2025-12-31", "2026-03-31"],
        fields=["roe", "revenue_yoy"],
        source_ids=["tushare/fina_indicator_vip", "baostock/financial"],
        evidence={"verification": "two_sources_no_observation", "verified_by": "manual_review"},
    )

    assert case["exception_type"] == "individual_boundary"
    assert case["resolution_state"] == "confirmed"
    assert case["blocking"] is False
    assert case["retryable"] is False
    cells = list_confirmed_financial_exemption_cells()
    assert {(item["report_period"], item["field"]) for item in cells} == {
        ("2025-12-31", "roe"),
        ("2025-12-31", "revenue_yoy"),
        ("2026-03-31", "roe"),
        ("2026-03-31", "revenue_yoy"),
    }


def test_individual_boundary_keeps_non_cartesian_field_cells(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_individual_boundary_case(
        object_type="stock_financial",
        object_key="688197",
        report_periods=["2026-03-31", "2026-06-30"],
        fields=["revenue_yoy", "grossprofit_margin"],
        field_cells=[
            {"report_period": "2026-03-31", "field": "revenue_yoy"},
            {"report_period": "2026-06-30", "field": "grossprofit_margin"},
        ],
        evidence={"verification": "fallback_chain_exhausted"},
    )

    cells = list_confirmed_financial_exemption_cells()
    assert {(item["report_period"], item["field"]) for item in cells} == {
        ("2026-03-31", "revenue_yoy"),
        ("2026-06-30", "grossprofit_margin"),
    }


def test_materialize_financial_boundary_cases_groups_exact_missing_fields(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = materialize_financial_boundary_cases(
        {
            "as_of": "2026-09-20",
            "source_failed_count": 0,
            "details": [
                {
                    "stock_code": "688197",
                    "report_period": "2026-03-31",
                    "status": "reported_incomplete",
                    "missing_fields": ["revenue_yoy"],
                },
                {
                    "stock_code": "688197",
                    "report_period": "2026-06-30",
                    "status": "missing_overdue",
                    "missing_fields": ["grossprofit_margin", "netprofit_yoy"],
                },
            ],
        },
        source_ids=["tushare/fina_indicator_vip", "baostock/financial"],
        source_run_id="gap-job-test",
    )

    assert result["created_or_updated_count"] == 1
    assert result["cell_count"] == 3
    cells = list_confirmed_financial_exemption_cells()
    assert {(item["report_period"], item["field"]) for item in cells} == {
        ("2026-03-31", "revenue_yoy"),
        ("2026-06-30", "grossprofit_margin"),
        ("2026-06-30", "netprofit_yoy"),
    }


def test_financial_quality_is_known_exception_when_all_missing_codes_are_isolated(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    sync_financial_exception_cases(_coverage(missing_codes=["002731"]))
    result = data_history._quality_domain_status(
        "stock_financial_v2",
        {"row_count": 100, "source_count": 1, "sources": []},
        None,
        _coverage(missing_codes=["002731"]),
        list_exception_cases(limit=20),
    )

    assert result["status"] == "known_exception"
    assert result["blocking_reasons"] == []
    assert result["recommended_action"] == "investigate_data_exceptions"


def test_isolated_missing_code_does_not_hide_other_reported_incomplete_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    sync_financial_exception_cases(_coverage(missing_codes=["002731"], reported_incomplete=3))
    result = data_history._quality_domain_status(
        "stock_financial_v2",
        {"row_count": 100, "source_count": 1, "sources": []},
        None,
        _coverage(missing_codes=["002731"], reported_incomplete=3),
        list_exception_cases(limit=20),
    )

    assert result["status"] == "warning"
    assert result["blocking_reasons"] == []
    assert "known_exception:source_no_observation" in result["quality_flags"]


def test_historical_derived_gap_does_not_block_current_operation(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = data_history._quality_domain_status(
        "theme_score_snapshot_v2",
        {"row_count": 10, "source_count": 1, "sources": []},
        {
            "coverage_status": "warning",
            "expected_start_date": "2024-09-02",
            "expected_end_date": "2026-09-07",
            "covered_date_count": 45,
            "expected_date_count": 488,
            "missing_date_count": 443,
            "missing_dates": ["2024-09-02"],
        },
        None,
        [],
    )

    assert result["blocking_reasons"] == ["date_coverage_incomplete"]
    assert result["blocking_scope"] == "historical_replay"


def test_current_day_gap_remains_operational_blocking(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = data_history._quality_domain_status(
        "theme_score_snapshot_v2",
        {"row_count": 10, "source_count": 1, "sources": []},
        {
            "coverage_status": "warning",
            "expected_start_date": "2024-09-02",
            "expected_end_date": "2026-09-07",
            "covered_date_count": 44,
            "expected_date_count": 488,
            "missing_date_count": 444,
            "missing_dates": ["2026-09-07"],
        },
        None,
        [],
    )

    assert result["blocking_reasons"] == ["date_coverage_incomplete"]
    assert result["blocking_scope"] == "operational"
