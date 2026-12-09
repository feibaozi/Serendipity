from __future__ import annotations

from pathlib import Path

import pytest

from app.data_history import gap_jobs
from app.data_history.exceptions import upsert_individual_boundary_case
from app.data_history.financial_coverage import get_financial_coverage
from app.data_history.stock_basic import upsert_stock_basic_records
from app.data_history.stock_financial import list_stock_financial_records, upsert_stock_financial_records
from app.db import connection


@pytest.fixture(autouse=True)
def _disable_live_baostock(monkeypatch):
    monkeypatch.setattr(
        gap_jobs,
        "fetch_baostock_financial_records",
        lambda **kwargs: {
            "source_id": "baostock/financial",
            "data_version": "baostock-financial-v1",
            "records": [],
            "observed_periods": [],
            "source_no_observation_periods": [],
            "missing_target_cells": [],
            "errors": [],
            "warnings": [],
        },
    )
    monkeypatch.setattr(
        gap_jobs,
        "fetch_tushare_financial_statement_derived_records",
        lambda **kwargs: {
            "source_id": "tushare/income_balancesheet_derived",
            "data_version": "derived-v2",
            "records": [],
            "observed_periods": [],
            "source_no_observation_periods": [],
            "missing_target_cells": [],
            "errors": [],
            "warnings": [],
        },
    )


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "financial_gap_jobs.db")


def _basic() -> list[dict[str, str]]:
    return [{
        "stock_code": "000001",
        "stock_name": "Ping An",
        "list_status": "L",
        "list_date": "2010-01-01",
    }]


def _record(complete: bool = True) -> dict[str, object]:
    record: dict[str, object] = {
        "stock_code": "000001",
        "stock_name": "Ping An",
        "report_period": "2025-09-30",
        "announce_date": "2025-10-30",
        "roe": 8.2,
        "revenue_yoy": 4.1,
        "netprofit_yoy": 6.8,
        "grossprofit_margin": 24.5,
        "debt_to_assets": 68.0,
    }
    if not complete:
        record.pop("netprofit_yoy")
    return record


def test_financial_gap_job_refills_and_recalculates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_stock_financial_records([_record(complete=False)], source_id="fake/local")

    job = gap_jobs.create_financial_coverage_gap_job(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
        stock_codes=["000001"],
    )

    assert job["status"] == "queued"
    assert job["table_key"] == "stock_financial_v2"
    assert job["total_count"] == 1
    assert job["missing_dates"] == ["2025-09-30"]


def test_financial_gap_job_writes_external_rows_and_is_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_stock_financial_records([_record(complete=False)], source_id="fake/local")
    job = gap_jobs.create_financial_coverage_gap_job(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
        stock_codes=["000001"],
    )
    monkeypatch.setattr(
        gap_jobs,
        "fetch_tushare_financial_vip_records",
        lambda **kwargs: {
            "source_id": "tushare/fina_indicator_vip",
            "data_version": "fina-indicator-vip-v1",
            "records": [_record(complete=True)],
            "observed_periods": ["2025-09-30"],
            "source_no_observation_periods": [],
            "missing_target_cells": [],
            "errors": [],
        },
    )

    gap_jobs.execute_coverage_gap_job(job["job_id"])
    completed = gap_jobs.get_coverage_gap_job(job["job_id"])
    coverage = get_financial_coverage(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
    )
    rows = list_stock_financial_records("000001", start_date="2025-09-30", end_date="2025-09-30")

    assert completed["status"] == "succeeded"
    assert completed["success_count"] == 1
    assert completed["rows_written"] == 1
    assert completed["summary"]["remaining_gap_count"] == 0
    assert completed["summary"]["progress_updated_at"]
    assert completed["summary"]["current_period"] == "2025-09-30"
    assert coverage["coverage_pct"] == 100.0
    assert len(rows) == 2
    assert {row["source_id"] for row in rows} == {"fake/local", "tushare/fina_indicator_vip"}

    gap_jobs.execute_coverage_gap_job(job["job_id"])
    unchanged = gap_jobs.get_coverage_gap_job(job["job_id"])
    assert unchanged["status"] == "succeeded"
    assert unchanged["processed_count"] == 1


def test_financial_gap_job_merges_baostock_field_supplement(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_stock_financial_records([_record(complete=False)], source_id="fake/local")
    job = gap_jobs.create_financial_coverage_gap_job(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
        stock_codes=["000001"],
    )
    monkeypatch.setattr(
        gap_jobs,
        "fetch_tushare_financial_vip_records",
        lambda **kwargs: {
            "source_id": "tushare/fina_indicator_vip",
            "data_version": "fina-indicator-vip-v1",
            "records": [_record(complete=False)],
            "observed_periods": ["2025-09-30"],
            "source_no_observation_periods": [],
            "missing_target_cells": [],
            "errors": [],
        },
    )
    supplemental = {
        "stock_code": "000001",
        "report_period": "2025-09-30",
        "announce_date": "2025-10-30",
        "netprofit_yoy": 6.8,
    }
    monkeypatch.setattr(
        gap_jobs,
        "fetch_baostock_financial_records",
        lambda **kwargs: {
            "source_id": "baostock/financial",
            "data_version": "baostock-financial-v1",
            "records": [supplemental],
            "observed_periods": ["2025-09-30"],
            "source_no_observation_periods": [],
            "missing_target_cells": [],
            "errors": [],
            "warnings": [],
        },
    )

    gap_jobs.execute_coverage_gap_job(job["job_id"])
    completed = gap_jobs.get_coverage_gap_job(job["job_id"])

    assert completed["status"] == "succeeded"
    assert completed["rows_written"] == 2
    assert completed["summary"]["source_counts"] == {
        "tushare/fina_indicator_vip": 1,
        "baostock/financial": 1,
    }
    assert completed["summary"]["coverage_after"]["reported_incomplete_count"] == 0


def test_financial_gap_job_records_provider_failure(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_stock_financial_records([_record(complete=False)], source_id="fake/local")
    job = gap_jobs.create_financial_coverage_gap_job(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
        stock_codes=["000001"],
    )

    monkeypatch.setattr(
        gap_jobs,
        "fetch_tushare_financial_vip_records",
        lambda **kwargs: {
            "source_id": "tushare/fina_indicator_vip",
            "records": [],
            "observed_periods": [],
            "source_no_observation_periods": [],
            "missing_target_cells": [],
            "errors": [{"period": "2025-09-30", "error": "provider unavailable"}],
        },
    )
    gap_jobs.execute_coverage_gap_job(job["job_id"])
    failed = gap_jobs.get_coverage_gap_job(job["job_id"])

    assert failed["status"] == "failed"
    assert failed["failed_count"] == 1
    assert failed["summary"]["failed_periods"][0]["period"] == "2025-09-30"
    assert failed["summary"]["boundary_cases_created"] == 0
    assert failed["summary"]["boundary_materialization_skipped_reason"] == "financial_source_error"
    assert failed["summary"]["progress_updated_at"]


def test_financial_gap_job_records_source_no_observation(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    job = gap_jobs.create_financial_coverage_gap_job(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
        stock_codes=["000001"],
    )

    monkeypatch.setattr(
        gap_jobs,
        "fetch_tushare_financial_vip_records",
        lambda **kwargs: {
            "source_id": "tushare/fina_indicator_vip",
            "records": [],
            "observed_periods": [],
            "source_no_observation_periods": ["2025-09-30"],
            "missing_target_cells": [{"stock_code": "000001", "report_period": "2025-09-30"}],
            "errors": [],
        },
    )
    gap_jobs.execute_coverage_gap_job(job["job_id"])
    completed = gap_jobs.get_coverage_gap_job(job["job_id"])

    assert completed["status"] == "succeeded"
    assert completed["failed_count"] == 0
    assert completed["summary"]["boundary_cases_created"] == 1
    assert completed["summary"]["boundary_cells_recorded"] == 5
    assert completed["summary"]["source_no_observation"] == [
        {"period": "2025-09-30", "message": "已核验 Tushare 与 Baostock，源端未返回目标报告期的目标股票记录"}
    ]


def test_financial_gap_job_targets_reported_incomplete_only(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_stock_financial_records([_record(complete=False)], source_id="fake/local")

    job = gap_jobs.create_financial_coverage_gap_job(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
    )
    assert job["status"] == "queued"
    assert job["total_count"] == 1


def test_financial_gap_job_does_not_target_confirmed_boundary(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    upsert_individual_boundary_case(
        object_type="stock_financial",
        object_key="000001",
        report_periods=["2025-09-30"],
        fields=["roe", "revenue_yoy", "netprofit_yoy", "grossprofit_margin", "debt_to_assets"],
        evidence={"verification": "two_sources_no_observation"},
    )

    with pytest.raises(ValueError, match="No repairable financial stock gap"):
        gap_jobs.create_financial_coverage_gap_job(
            as_of="2026-05-01",
            start_period="2025-09-30",
            end_period="2025-09-30",
            stock_codes=["000001"],
        )


def test_financial_gap_job_keeps_reported_incomplete_after_refill_visible(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    coverage_calls = 0

    def fake_coverage(**kwargs):
        nonlocal coverage_calls
        coverage_calls += 1
        return {
            "as_of": "2026-05-01",
            "report_periods": [{"report_period": "2025-09-30"}],
            "universe_ready": True,
            "missing_overdue_stock_codes": ["000001"] if coverage_calls == 1 else [],
            "missing_overdue_count": 1 if coverage_calls == 1 else 0,
            "reported_incomplete_count": 0 if coverage_calls == 1 else 9,
            "detail_count": 1 if coverage_calls == 1 else 9,
        }

    monkeypatch.setattr(gap_jobs, "get_financial_coverage", fake_coverage)
    monkeypatch.setattr(
        gap_jobs,
        "fetch_tushare_financial_vip_records",
        lambda **kwargs: {
            "source_id": "tushare/fina_indicator_vip",
            "data_version": "fina-indicator-vip-v1",
            "records": [_record(complete=True)],
            "observed_periods": ["2025-09-30"],
            "source_no_observation_periods": [],
            "missing_target_cells": [],
            "errors": [],
        },
    )
    job = gap_jobs.create_financial_coverage_gap_job(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-09-30",
        stock_codes=["000001"],
    )

    gap_jobs.execute_coverage_gap_job(job["job_id"])
    completed = gap_jobs.get_coverage_gap_job(job["job_id"])

    assert completed["status"] == "partial"
    assert completed["summary"]["remaining_gap_count"] == 0
    assert completed["summary"]["reported_incomplete_after"] == 9


def test_financial_gap_job_records_missing_target_periods_from_partial_source(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records(_basic(), source_id="fake/basic")
    coverage_calls = 0

    def fake_coverage(**kwargs):
        nonlocal coverage_calls
        coverage_calls += 1
        return {
            "as_of": "2026-05-01",
            "report_periods": [
                {"report_period": "2025-09-30"},
                {"report_period": "2025-12-31"},
            ],
            "universe_ready": True,
            "missing_overdue_stock_codes": ["000001"] if coverage_calls == 1 else ["000001"],
            "missing_overdue_count": 2 if coverage_calls == 1 else 1,
            "reported_incomplete_count": 0,
            "detail_count": 2 if coverage_calls == 1 else 1,
        }

    monkeypatch.setattr(gap_jobs, "get_financial_coverage", fake_coverage)
    monkeypatch.setattr(
        gap_jobs,
        "fetch_tushare_financial_vip_records",
        lambda **kwargs: {
            "source_id": "tushare/fina_indicator_vip",
            "data_version": "fina-indicator-vip-v1",
            "records": [_record(complete=True)],
            "observed_periods": ["2025-09-30"],
            "source_no_observation_periods": [],
            "missing_target_cells": [{"stock_code": "000001", "report_period": "2025-12-31"}],
            "errors": [],
        },
    )
    job = gap_jobs.create_financial_coverage_gap_job(
        as_of="2026-05-01",
        start_period="2025-09-30",
        end_period="2025-12-31",
        stock_codes=["000001"],
    )

    gap_jobs.execute_coverage_gap_job(job["job_id"])
    completed = gap_jobs.get_coverage_gap_job(job["job_id"])

    assert completed["status"] == "partial"
    assert completed["summary"]["source_missing_cells"] == [
        {"stock_code": "000001", "report_period": "2025-12-31"}
    ]
