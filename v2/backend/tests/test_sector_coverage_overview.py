from pathlib import Path

from fastapi.testclient import TestClient

from app.api import market_universe as universe_api
from app.db import connection
from app.data_history import sector_daily_canonical as canonical
from app.data_history.sector_daily import upsert_sector_daily_records
from app.data_history.stock_daily import upsert_stock_daily_records
from app.main import app
from app.market_universe.sectors import (
    get_full_market_sector_coverage,
    upsert_sector_membership_records,
    upsert_sector_registry_records,
)


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "sector-coverage.db")


def _seed_facts() -> None:
    upsert_sector_registry_records(
        [
            {"sector_type": "concept", "sector_code": "BK001", "sector_name": "AI Hardware"},
            {"sector_type": "industry", "sector_code": "IND001", "sector_name": "Solar PV"},
            {"sector_type": "board", "sector_code": "BRD001", "sector_name": "Main Board"},
        ],
        source_id="fake/catalog",
        quality_status="verified",
    )
    upsert_sector_membership_records(
        [
            {
                "sector_type": "concept",
                "sector_code": "BK001",
                "sector_name": "AI Hardware",
                "stock_code": "000001.SZ",
                "as_of_date": "2026-08-28",
            }
        ],
        source_id="fake/membership",
        quality_status="verified",
    )
    upsert_sector_daily_records(
        [
            {"sector_code": "BK001", "sector_name": "AI Hardware", "trade_date": "2026-08-28", "pct_change": 1.2},
            {"sector_code": "IND001", "sector_name": "Solar PV", "trade_date": "2026-08-28", "pct_change": -0.4},
        ],
        source_id="fake/daily",
        quality_status="partial",
    )


def test_full_market_sector_coverage_separates_layers(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_facts()

    result = get_full_market_sector_coverage()

    assert result["status"] == "partial"
    assert result["read_only"] is True
    assert result["ready_for_full_market_use"] is False
    assert result["catalog"]["sector_count"] == 3
    assert result["daily"]["trade_date"] == "2026-08-28"
    assert result["daily"]["covered_sector_count"] == 2
    assert result["daily"]["coverage_pct"] == 66.67
    assert result["current_membership"]["by_type"]["concept"]["status"] == "passed"
    assert result["current_membership"]["by_type"]["industry"]["status"] == "blocked"
    assert result["gaps"]["summary"]["current_membership_count"] == 1
    assert result["gaps"]["summary"]["daily_count"] == 1
    assert result["gaps"]["summary"]["historical_industry_count"] == 1
    assert result["gaps"]["daily"][0]["reason"] == "system_unresolved_sector_daily"
    assert result["gaps"]["summary"]["raw_daily_count"] == 1
    assert result["gaps"]["historical_industry"][0]["reason"] == "catalog_identity_alignment_required"
    assert result["historical_industry"]["identity_alignment_status"] == "unavailable"
    assert result["historical_industry"]["status"] == "blocked"
    assert result["historical_industry"]["strict_ready"] is False
    assert "sector_daily_system_coverage_incomplete" in result["blockers"]
    assert "historical_industry_interval_coverage_incomplete" not in result["blockers"]
    assert "sector_daily_amount_missing" in result["warnings"]


def test_full_market_sector_coverage_api_accepts_explicit_date(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_facts()
    client = TestClient(app)

    response = client.get(
        "/api/v2/universe/sectors/quality/overview",
        params={"as_of_date": "2026-08-28"},
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["as_of_date"] == "2026-08-28"
    assert response.json()["data"]["sector_source_id"] == "choice/sector"
    assert response.json()["data"]["daily"]["status"] == "blocked"


def test_full_market_sector_coverage_uses_canonical_rows_for_business_gaps(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_sector_registry_records(
        [
            {"sector_type": "concept", "sector_code": "BK001", "sector_name": "AI Hardware"},
            {"sector_type": "concept", "sector_code": "BK002", "sector_name": "Liquid Cooling"},
        ],
        source_id="fake/catalog",
        quality_status="verified",
    )
    upsert_sector_membership_records(
        [
            {
                "sector_type": "concept",
                "sector_code": "BK001",
                "sector_name": "AI Hardware",
                "stock_code": "000001.SZ",
                "as_of_date": "2026-08-28",
            },
            {
                "sector_type": "concept",
                "sector_code": "BK002",
                "sector_name": "Liquid Cooling",
                "stock_code": "600000.SH",
                "as_of_date": "2026-08-28",
            },
        ],
        source_id="fake/membership",
        quality_status="verified",
    )
    upsert_sector_daily_records(
        [{"sector_code": "BK001", "sector_name": "AI Hardware", "trade_date": "2026-08-28", "pct_change": 1.2}],
        source_id="fake/daily",
        quality_status="partial",
    )
    upsert_stock_daily_records(
        [{"trade_date": "2026-08-28", "stock_code": "600000.SH", "stock_name": "浦发银行", "pct_change": 2.4, "amount": 200, "volume": 20}],
        source_id="tushare/daily",
        quality_status="verified",
    )
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-08-28"])
    materialized = canonical.materialize_sector_daily_canonical(
        start_date="2026-08-28",
        end_date="2026-08-28",
        only_missing_raw=True,
    )

    assert materialized["written_count"] == 1
    result = get_full_market_sector_coverage(as_of_date="2026-08-28")

    assert result["system_daily"]["coverage_pct"] == 100.0
    assert result["system_daily"]["canonical_sector_count"] == 1
    assert result["gaps"]["summary"]["daily_count"] == 0
    assert result["gaps"]["summary"]["raw_daily_count"] == 1
    assert "sector_daily_system_coverage_incomplete" not in result["blockers"]
