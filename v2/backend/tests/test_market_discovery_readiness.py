from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app
from app.market_discovery.readiness import get_market_discovery_readiness
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market-discovery.db")
    init_db()


def _seed_core(*, with_membership_date: str = "2026-08-28") -> None:
    upsert_trade_calendar_records(
        [{"trade_date": "2026-08-28", "is_open": 1}],
        source_id="test/calendar",
        quality_status="passed",
    )
    now = "2026-08-28T15:00:00+00:00"
    upsert_stock_daily_records(
        [{"stock_code": "000001", "trade_date": "2026-08-28", "close": 10.0, "pct_change": 2.0, "amount": 100.0, "volume": 10.0}],
        source_id="test/stock-daily",
        quality_status="passed",
    )
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES ('concept:BK001', 'concept', 'BK001', 'AI Hardware', '[]', 'CN_A_SHARE', ?, ?,
                    'choice-sector-v1', 'verified', '{}', ?)
            """,
            (CHOICE_SECTOR_SOURCE_ID, now, now),
        )
        conn.execute(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member,
             source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES ('concept:BK001', 'concept', 'BK001', '000001', ?, 1, ?, 'test', ?,
                    'choice-sector-v1', 'verified', '{}')
            """,
            (with_membership_date, CHOICE_SECTOR_SOURCE_ID, now),
        )
        conn.execute(
            """
            INSERT INTO sector_daily_canonical_v2
            (trade_date, sector_id, sector_type, sector_code, sector_name,
             pct_change, amount, volume, turnover, stock_count, observed_stock_count,
             missing_stock_count, leader_stock_code, leader_stock_name, member_source_id,
             membership_as_of_date, stock_daily_source_id, calculation_method,
             coverage_pct, quality_status, data_version, evidence_json, calculated_at)
            VALUES ('2026-08-28', 'concept:BK001', 'concept', 'BK001', 'AI Hardware',
                    2.0, 100.0, 10.0, 10.0, 1, 1, 0, '000001', 'Example Co', ?, ?,
                    'test/stock-daily', 'equal_weight_constituent_return_v1',
                    100.0, 'passed', 'choice-canonical-v1', '{}', ?)
            """,
            (CHOICE_SECTOR_SOURCE_ID, with_membership_date, now),
        )
        conn.execute(
            """
            INSERT INTO market_snapshot_daily_v2
            (snapshot_id, snapshot_at, trade_date, snapshot_type, market_status,
             market_breadth_json, sector_leaders_json, watch_quotes_json,
             source_summary_json, quality_flags_json, evidence_refs_json, created_at)
            VALUES (?, ?, ?, 'close', 'passed', '{}', '[]', '[]', '[]', '[]', '[]', ?)
            """,
            ("snapshot-2026-08-28", "2026-08-28T15:00:00+08:00", "2026-08-28", "2026-08-28T15:00:00+08:00"),
        )
        conn.commit()
    finally:
        conn.close()


def test_readiness_uses_exact_membership_date(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_core(with_membership_date="2026-08-28")

    result = get_market_discovery_readiness(
        "2026-08-27",
        sector_type="concept",
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )

    assert result["status"] == "blocked"
    assert result["future_data_used"] is False
    assert "point_in_time_membership_missing" in result["blocking_reasons"]
    assert result["sectors"][0]["member_count"] == 0


def test_readiness_keeps_price_core_available_when_capital_is_missing(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_core()

    result = get_market_discovery_readiness(
        "2026-08-28",
        sector_type="concept",
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )

    assert result["status"] == "partial"
    assert result["core_status"] == "passed"
    assert result["can_compute_base_anomaly"] is True
    assert result["can_compute_capital_score"] is False
    assert result["capital_data_mode"] == "missing"
    assert "capital_flow_direct_coverage_incomplete" in result["warnings"]
    assert result["layers"]["capital_flow"]["complete_member_count"] == 0


def test_readiness_api_filters_sector_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_core()

    response = TestClient(app).get(
        "/api/v2/market-discovery/readiness",
        params={"trade_date": "20260828", "sector_type": "concept", "sector_code": "BK001"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["sector_scope"] == {
        "sector_type": "concept",
        "sector_code": "BK001",
        "sector_count": 1,
        "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
    }
    assert payload["data"]["writes_performed"] is False


def test_readiness_excludes_confirmed_empty_and_verified_suspended_members(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_core()
    conn = get_conn()
    try:
        now = "2026-08-28T15:00:00+00:00"
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES ('concept:EMPTY', 'concept', 'EMPTY', 'Confirmed Empty', '[]', 'CN_A_SHARE', ?, ?,
                    'choice-sector-v1', 'catalog_only', '{}', ?)
            """,
            (CHOICE_SECTOR_SOURCE_ID, now, now),
        )
        conn.execute(
            """
            INSERT INTO choice_sector_observation_v2
            (observation_id, sector_id, sector_type, sector_code, as_of_date, catalog_version,
             source_status, observation_state, verification_state, materialization_status,
             is_accounted, retryable, attempt_count, raw_member_count, parsed_member_count,
             eligible_member_count, usable_member_count, malformed_count, duplicate_count,
             unmatched_codes_json, excluded_codes_json, error_code, error_message,
             evidence_json, source_run_id, fetched_at, updated_at)
            VALUES ('obs-empty', 'concept:EMPTY', 'concept', 'EMPTY', '2026-08-28',
                    'choice-sector-catalog-v2', 'no_observation', 'empty_pending_check',
                    'confirmed', 'not_ready', 1, 0, 1, 0, 0, 0, 0, 0, 0, '[]', '[]',
                    10000009, 'no data', '{}', 'test', ?, ?)
            """,
            (now, now),
        )
        conn.execute(
            """
            INSERT INTO stock_master_history_v2
            (stock_code, entity_id, as_of_date, canonical_name, list_status, is_st,
             is_suspended, list_date, delist_date, source_id, source_run_id, fetched_at,
             data_version, quality_status, raw_json)
            VALUES ('000001', 'stock:000001.SZ', '2026-08-28', 'Example Co', 'L', 0, 1,
                    '1991-04-03', NULL, 'test/history-state', 'test', ?,
                    'history-state-v1', 'verified', '{}')
            """,
            (now,),
        )
        conn.commit()
    finally:
        conn.close()

    result = get_market_discovery_readiness(
        "2026-08-28",
        sector_type="all",
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )

    assert result["core_status"] == "passed"
    assert result["status"] == "passed"
    assert result["can_compute_base_anomaly"] is False
    assert result["layers"]["point_in_time_membership"]["confirmed_empty_sector_count"] == 1
    assert result["layers"]["stock_daily"]["suspended_member_count"] == 1
    assert "point_in_time_membership_incomplete" not in result["warnings"]
    assert "stock_daily_required_fields_or_coverage_incomplete" not in result["warnings"]
    assert "capital_flow_direct_coverage_incomplete" not in result["warnings"]
