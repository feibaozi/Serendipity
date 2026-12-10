from pathlib import Path

from app.data_history.overseas_facts import (
    _classify_source_result,
    _is_missing_observation,
    get_overseas_fact_catalog,
    get_overseas_fact_coverage,
    normalize_commodity_record,
    normalize_macro_record,
    persist_overseas_facts,
)
from app.db import connection


def test_overseas_catalog_is_explicit_and_stable():
    catalog = get_overseas_fact_catalog()
    assert [item["series_id"] for item in catalog] == ["GC", "SI", "HG", "CL", "DGS10"]
    assert {item["category"] for item in catalog} == {"commodity", "macro"}
    assert all(item["source_id"] and item["fields"] for item in catalog)
    assert all(item["coverage_rule"] == "source_observed" for item in catalog)


def test_overseas_coverage_reports_empty_catalog_as_blocked(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "coverage.db")
    coverage = get_overseas_fact_coverage("2026-09-01", "2026-09-01")
    assert set(coverage["by_series"]) == {"GC", "SI", "HG", "CL", "DGS10"}
    assert all(item["status"] == "blocked" for item in coverage["by_series"].values())


def test_overseas_source_status_does_not_compare_with_cn_trading_days():
    assert _classify_source_result(5, 0, 0) == "passed"
    assert _classify_source_result(0, 0, 0) == "normal_empty"
    assert _classify_source_result(2, 1, 0) == "partial"
    assert _classify_source_result(2, 0, 1) == "partial"
    assert _is_missing_observation(float("nan")) is True
    assert _is_missing_observation("bad-value") is False


def test_overseas_normalization_preserves_provider_units():
    commodity = normalize_commodity_record(
        {"date": "20260821", "open": 100, "high": 110, "low": 90, "close": 105, "volume": 0},
        series_id="GC",
        series_name="COMEX黄金",
    )
    macro = normalize_macro_record(
        {"date": "2026-08-21", "value": 4.65},
        series_id="DGS10",
        series_name="美国10年期国债收益率",
    )
    assert commodity["trade_date"] == "2026-08-21"
    assert commodity["value_unit"] == "source_native"
    assert macro["value"] == 4.65
    assert macro["value_unit"] == "percent"


def test_overseas_persist_is_idempotent(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "overseas.db")
    result = {
        "start_date": "2026-08-21",
        "end_date": "2026-08-22",
        "coverage_dates": ["2026-08-21", "2026-08-22"],
        "source_results": [
            {"source_id": "akshare/futures_foreign_hist", "series_id": "GC", "status": "passed", "observed_dates": ["2026-08-21"], "error_message": None},
            {"source_id": "fred/DGS10", "series_id": "DGS10", "status": "normal_empty", "observed_dates": [], "error_message": None},
        ],
        "commodity_rows": [normalize_commodity_record({"date": "20260821", "close": 105}, series_id="GC", series_name="COMEX黄金")],
        "macro_rows": [],
        "status": "partial",
    }
    persist_overseas_facts(result)
    persist_overseas_facts(result)
    conn = connection.get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM overseas_commodity_daily_v2").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM overseas_fact_coverage_v2").fetchone()[0] == 4
        assert conn.execute("SELECT COUNT(*) FROM overseas_fact_coverage_v2 WHERE series_id='DGS10' AND fetch_status='normal_empty'").fetchone()[0] == 2
    finally:
        conn.close()
    gc_coverage = get_overseas_fact_coverage("2026-08-21", "2026-08-22", series_id="GC")
    assert gc_coverage["status"] == "passed"
    assert gc_coverage["by_series"]["GC"]["normal_empty_date_count"] == 1
    assert gc_coverage["by_series"]["GC"]["status"] == "passed"
    macro_coverage = get_overseas_fact_coverage("2026-08-21", "2026-08-22", series_id="DGS10")
    assert macro_coverage["status"] == "passed"
    assert macro_coverage["by_series"]["DGS10"]["normal_empty_date_count"] == 2
    assert macro_coverage["by_series"]["DGS10"]["status"] == "passed"
