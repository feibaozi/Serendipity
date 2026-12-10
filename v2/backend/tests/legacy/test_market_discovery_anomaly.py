from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app
from app.market_discovery.anomaly import (
    calculate_anomaly_score,
    calculate_breadth,
    calculate_sector_anomaly,
    calculate_dispersion,
    calculate_turnover_expansion,
)
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market-discovery-anomaly.db")
    init_db()


def test_p1_factor_functions_are_deterministic_and_do_not_impute_missing():
    assert calculate_breadth([2.0, -1.0, None])["normalized_value"] == 50.0
    assert calculate_turnover_expansion(200, [100, 100])["raw_value"] == 2.0
    assert calculate_dispersion([2.0, 2.0])["normalized_value"] == 50.0
    result = calculate_anomaly_score(
        {"relative_strength": 80, "breadth": None, "turnover_expansion": 60, "persistence": 50, "leader_consistency": 70, "dispersion": 40}
    )
    assert result["status"] == "partial"
    assert result["score"] is not None
    assert result["factors"][1]["contribution"] is None
    assert "breadth" in result["missing_factors"]


def test_blocked_anomaly_keeps_sector_name_from_registry(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES ('industry:881271.TI', 'industry', '881271.TI', 'IT服务', '[]', 'CN_A_SHARE', ?, ?, 'test', 'verified', '{}', ?)
            """,
            (CHOICE_SECTOR_SOURCE_ID, "2026-08-13T00:00:00", "2026-08-13T00:00:00"),
        )
        conn.commit()
    finally:
        conn.close()

    result = calculate_sector_anomaly(
        "2026-08-13",
        sector_type="industry",
        sector_code="881271.TI",
    )

    assert result["quality_status"] == "blocked"
    assert result["sector_name"] == "IT服务"
    assert "point_in_time_membership_missing" in result["missing_items"]


def _seed_anomaly_facts() -> None:
    dates = [f"2026-08-{day:02d}" for day in range(1, 23)]
    now = "2026-08-22T15:00:00+00:00"
    upsert_trade_calendar_records(
        [{"trade_date": value, "is_open": 1} for value in dates],
        source_id="test/calendar",
        quality_status="passed",
    )
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES (?, 'concept', 'BK001', 'AI Hardware', '[]', 'CN_A_SHARE', ?, ?,
                    'choice-sector-v1', 'verified', '{}', ?)
            """,
            ("concept:BK001", CHOICE_SECTOR_SOURCE_ID, now, now),
        )
        conn.executemany(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member,
             source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES ('concept:BK001', 'concept', 'BK001', '000001', ?, 1, ?, 'test', ?,
                    'choice-sector-v1', 'verified', '{}')
            """,
            [(value, CHOICE_SECTOR_SOURCE_ID, now) for value in dates],
        )
        conn.executemany(
            """
            INSERT INTO sector_daily_canonical_v2
            (trade_date, sector_id, sector_type, sector_code, sector_name,
             pct_change, amount, volume, turnover, stock_count, observed_stock_count,
             missing_stock_count, leader_stock_code, leader_stock_name, member_source_id,
             membership_as_of_date, stock_daily_source_id, calculation_method,
             coverage_pct, quality_status, data_version, evidence_json, calculated_at)
            VALUES (?, 'concept:BK001', 'concept', 'BK001', 'AI Hardware',
                    2.0, 200.0, 20.0, 20.0, 1, 1, 0, '000001', 'Example Co', ?, ?,
                    'test/stock-daily', 'equal_weight_constituent_return_v1',
                    100.0, 'passed', 'choice-canonical-v1', '{}', ?)
            """,
            [(value, CHOICE_SECTOR_SOURCE_ID, value, now) for value in dates],
        )
        conn.commit()
    finally:
        conn.close()
    upsert_stock_daily_records(
        [
            {"stock_code": "000001", "trade_date": value, "close": 10.0, "pct_change": 2.0, "amount": 200.0, "volume": 20.0}
            for value in dates
        ],
        source_id="test/stock-daily",
        quality_status="passed",
    )
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_snapshot_daily_v2
            (snapshot_id, snapshot_at, trade_date, snapshot_type, market_status,
             market_breadth_json, sector_leaders_json, watch_quotes_json,
             source_summary_json, quality_flags_json, evidence_refs_json, created_at)
            VALUES (?, ?, ?, 'close', 'passed', '{}', '[]', '[]', '[]', '[]', '[]', ?)
            """,
            ("snapshot-2026-08-22", "2026-08-22T15:00:00+08:00", "2026-08-22", "2026-08-22T15:00:00+08:00"),
        )
        conn.commit()
    finally:
        conn.close()


def test_p1_anomaly_api_is_read_only_and_returns_explainable_factors(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_anomaly_facts()
    response = TestClient(app).get(
        "/api/v2/market-discovery/anomalies",
        params={"trade_date": "2026-08-22", "sector_type": "concept", "sector_code": "BK001"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["anomaly_score"] is not None
    assert data["rule_version"] == "sector_anomaly_rule_v1"
    assert len(data["factor_details"]) == 6
    assert data["writes_performed"] is False
    assert data["future_data_used"] is False
    assert data["calculation"]["profile_scope"].startswith("price_and_participation_only")
