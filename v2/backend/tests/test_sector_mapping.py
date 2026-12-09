from pathlib import Path

from fastapi.testclient import TestClient

from app.api import market_universe as universe_api
from app.db import connection
from app.main import app
from app.market_universe.sectors import (
    get_sector_mapping_coverage,
    get_sector_mapping_quality,
    list_sector_memberships,
    list_sector_registry,
    upsert_sector_membership_records,
    upsert_sector_registry_records,
)
from app.data_history.trade_calendar import upsert_trade_calendar_records


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "sector_mapping.db")


def _registry_records():
    return [
        {
            "sector_type": "concept",
            "sector_code": "BK001",
            "sector_name": "AI Hardware",
            "aliases": ["AI Computing", "AI Hardware"],
        },
        {
            "sector_type": "industry",
            "sector_code": "IND001",
            "sector_name": "Solar PV",
        },
    ]


def _membership_records():
    return [
        {
            "sector_type": "concept",
            "sector_code": "BK001",
            "sector_name": "AI Hardware",
            "stock_code": "000001.SZ",
            "as_of_date": "20260801",
        },
        {
            "sector_type": "concept",
            "sector_code": "BK001",
            "sector_name": "AI Hardware",
            "stock_code": "600519.SH",
            "as_of_date": "2026-08-01",
        },
    ]


def test_sector_registry_and_membership_are_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    first = upsert_sector_registry_records(_registry_records(), source_id="fake/sector")
    second = upsert_sector_registry_records(_registry_records(), source_id="fake/sector")
    membership = upsert_sector_membership_records(
        _membership_records(),
        source_id="fake/membership",
        source_run_id="run-1",
        quality_status="partial",
    )

    sectors = list_sector_registry(query="AI Computing")
    members = list_sector_memberships(sector_id="concept:BK001", as_of_date="2026-08-01")
    quality = get_sector_mapping_quality()

    assert first["written_count"] == 2
    assert second["written_count"] == 2
    assert membership["written_count"] == 2
    assert sectors[0]["sector_id"] == "concept:BK001"
    assert len(members) == 2
    assert members[0]["stock_code"] in {"000001", "600519"}
    assert quality["registry_count"] == 2
    assert quality["membership_row_count"] == 2
    assert quality["coverage_status"] == "partial"


def test_sector_mapping_rejects_invalid_identity_and_keeps_valid_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    result = upsert_sector_membership_records(
        [
            {
                "sector_type": "unsupported",
                "sector_code": "BAD",
                "sector_name": "Bad",
                "stock_code": "000001",
                "as_of_date": "20260801",
            },
            {
                "sector_type": "concept",
                "sector_name": "Name Only",
                "stock_code": "000001",
                "as_of_date": "20260801",
            },
        ],
        source_id="fake/membership",
    )

    assert result["written_count"] == 1
    assert result["skipped_count"] == 1
    assert list_sector_memberships(sector_id="concept:name:Name Only")[0]["stock_code"] == "000001"


def test_sector_mapping_api_roundtrip(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    write = client.post(
        "/api/v2/universe/sectors",
        json={"source_id": "fake/api", "records": _registry_records()},
    )
    membership = client.post(
        "/api/v2/universe/sectors/memberships",
        json={"source_id": "fake/api", "records": _membership_records(), "quality_status": "passed"},
    )
    sectors = client.get("/api/v2/universe/sectors?sector_type=concept")
    members = client.get("/api/v2/universe/sectors/memberships?sector_code=BK001&as_of_date=2026-08-01")
    quality = client.get("/api/v2/universe/sectors/quality")

    assert write.status_code == 200
    assert write.json()["data"]["sector_count"] == 2
    assert membership.status_code == 200
    assert membership.json()["data"]["stock_count"] == 2
    assert sectors.json()["data"]["count"] == 1
    assert members.json()["data"]["count"] == 2
    assert quality.json()["data"]["coverage_status"] == "verified"


def test_sector_mapping_api_invalid_filter_is_reported(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    response = client.get("/api/v2/universe/sectors?sector_type=bad")

    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert "Unsupported sector_type" in response.json()["error"]


def test_historical_mapping_coverage_requires_every_stock_date_pair(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-03", "is_open": 1},
            {"trade_date": "2026-08-04", "is_open": 1},
        ],
        source_id="fake/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
    )
    upsert_sector_membership_records(
        [
            {"sector_type": "industry", "sector_code": "IND001", "sector_name": "Solar PV", "stock_code": "000001", "as_of_date": "2026-08-03"},
            {"sector_type": "industry", "sector_code": "IND001", "sector_name": "Solar PV", "stock_code": "000001", "as_of_date": "2026-08-04"},
            {"sector_type": "industry", "sector_code": "IND001", "sector_name": "Solar PV", "stock_code": "600519", "as_of_date": "2026-08-03"},
        ],
        source_id="fake/membership",
        quality_status="verified",
    )
    blocked = get_sector_mapping_coverage(
        start_date="2026-08-03",
        end_date="2026-08-04",
        stock_codes=["000001", "600519"],
    )
    assert blocked["strict_ready"] is False
    assert blocked["expected_pair_count"] == 4
    assert blocked["observed_pair_count"] == 3
    assert blocked["missing_pairs_sample"] == [{"stock_code": "600519", "trade_date": "2026-08-04"}]

    upsert_sector_membership_records(
        [{"sector_type": "industry", "sector_code": "IND001", "sector_name": "Solar PV", "stock_code": "600519", "as_of_date": "2026-08-04"}],
        source_id="fake/membership",
        quality_status="verified",
    )
    ready = get_sector_mapping_coverage(
        start_date="2026-08-03",
        end_date="2026-08-04",
        stock_codes=["000001", "600519"],
    )
    assert ready["strict_ready"] is True
    assert ready["coverage_pct"] == 100.0


def test_historical_mapping_coverage_api_is_explicit(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)
    response = client.get(
        "/api/v2/universe/sectors/quality/coverage",
        params={"start_date": "2026-08-03", "end_date": "2026-08-04", "stock_codes": "000001,600519"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["strict_ready"] is False
    assert response.json()["data"]["reason"] == "calendar_has_no_open_dates"
