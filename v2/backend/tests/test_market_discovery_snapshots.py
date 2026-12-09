from __future__ import annotations

from pathlib import Path

from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_discovery.anomaly import ANOMALY_RULE_VERSION, DEFAULT_PROFILE_ID
from app.market_discovery.snapshots import (
    list_sector_anomaly_snapshots,
    run_sector_anomaly_snapshot_batch,
)
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID
from app.market_universe.sectors import upsert_sector_registry_records


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market-discovery-snapshots.db")
    init_db()


def _seed_facts() -> None:
    dates = [f"2026-08-{day:02d}" for day in range(1, 23)]
    upsert_trade_calendar_records(
        [{"trade_date": value, "is_open": 1} for value in dates],
        source_id="test/calendar",
        quality_status="passed",
    )
    conn = get_conn()
    try:
        now = "2026-08-22T15:00:00+00:00"
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES ('concept:BK001', 'concept', 'BK001', 'AI Hardware', '[]', 'CN_A_SHARE', ?, ?, 'test', 'verified', '{}', ?)
            """,
            (CHOICE_SECTOR_SOURCE_ID, now, now),
        )
        conn.executemany(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member,
             source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES ('concept:BK001', 'concept', 'BK001', '000001', ?, 1, ?, 'test', ?, 'test', 'verified', '{}')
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
            VALUES (?, 'concept:BK001', 'concept', 'BK001', 'AI Hardware', 2.0, 200.0, 20.0,
                    20.0, 1, 1, 0, '000001', '测试股', ?, ?, 'test/stock-daily',
                    'equal_weight_constituent_return_v1', 100.0, 'passed', 'test', '{}', ?)
            """,
            [(value, CHOICE_SECTOR_SOURCE_ID, value, now) for value in dates],
        )
        conn.commit()
    finally:
        conn.close()
    upsert_stock_daily_records(
        [
            {
                "stock_code": "000001",
                "trade_date": value,
                "close": 10.0,
                "pct_change": 2.0,
                "amount": 200.0,
                "volume": 20.0,
            }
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


def test_anomaly_snapshot_batch_is_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_facts()

    first = run_sector_anomaly_snapshot_batch(
        trade_date="2026-08-22",
        sector_type="concept",
        sector_limit=10,
    )
    second = run_sector_anomaly_snapshot_batch(
        trade_date="2026-08-22",
        sector_type="concept",
        sector_limit=10,
    )

    assert first["processed_count"] == 1
    assert first["inserted_count"] == 1
    assert second["processed_count"] == 1
    assert second["updated_count"] == 1
    listed = list_sector_anomaly_snapshots(trade_date="2026-08-22", sector_type="concept")
    assert listed["count"] == 1
    assert listed["snapshots"][0]["sector_name"] == "AI Hardware"
    assert listed["snapshots"][0]["components"]["factor_details"]
    assert listed["snapshots"][0]["components"]["attribution_rule_version"] == "sector_attribution_rule_v1"
    assert listed["snapshots"][0]["components"]["cause_confidence_status"] == "blocked"
    assert listed["snapshots"][0]["future_data_used"] is False


def test_all_anomaly_snapshot_batch_excludes_board_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_facts()
    upsert_sector_registry_records(
        [{"sector_type": "board", "sector_code": "B001", "sector_name": "普通板块"}],
        source_id="test/catalog-board",
        quality_status="verified",
    )

    result = run_sector_anomaly_snapshot_batch(
        trade_date="2026-08-22",
        sector_type="all",
        sector_limit=10,
    )

    assert result["processed_count"] == 1
    assert result["status"] == "partial"
    listed = list_sector_anomaly_snapshots(trade_date="2026-08-22", sector_type="all")
    assert listed["count"] == 1
    assert listed["snapshots"][0]["sector_type"] == "concept"


def test_listing_excludes_legacy_snapshot_scope(monkeypatch, tmp_path):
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
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO sector_anomaly_snapshot_v2
            (snapshot_id, trade_date, sector_id, sector_type, sector_code, sector_name,
             universe_snapshot_id, rule_version, profile_id, anomaly_score, quality_status,
             capital_score, cause_confidence, preheat_score, risk_score, capital_data_mode,
             components_json, evidence_json, missing_items_json, future_data_used,
             created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, NULL, ?, NULL, NULL, NULL, NULL, 'missing', ?, ?, ?, 0, ?, ?)
            """,
            (
                "snapshot-legacy-name",
                "2026-08-13",
                "industry:881271.TI",
                "industry",
                "881271.TI",
                "market_all_v1",
                ANOMALY_RULE_VERSION,
                DEFAULT_PROFILE_ID,
                "blocked",
                "[]",
                "{}",
                "[]",
                "2026-08-13T00:00:00",
                "2026-08-13T00:00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    listed = list_sector_anomaly_snapshots(trade_date="2026-08-13", sector_type="industry")
    assert listed["count"] == 0
