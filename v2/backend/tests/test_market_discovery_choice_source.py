from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.stock_daily import upsert_stock_daily_records
from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app
from app.market_discovery.anomaly import calculate_sector_anomaly
from app.market_discovery.readiness import get_market_discovery_readiness
from app.market_discovery.snapshots import (
    list_sector_anomaly_snapshots,
    run_sector_anomaly_snapshot_batch,
)
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market-discovery-choice.db")
    init_db()


def _seed_choice_facts() -> None:
    dates = [f"2026-08-{day:02d}" for day in range(1, 23)]
    now = "2026-08-22T15:00:00+00:00"
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES (?, 'concept', 'BK001', 'AI硬件', '[]', 'CN_A_SHARE', ?, ?, 'choice-sector-v1', 'verified', '{}', ?)
            """,
            ("concept:BK001", CHOICE_SECTOR_SOURCE_ID, now, now),
        )
        conn.executemany(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member,
             source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES ('concept:BK001', 'concept', 'BK001', '000001', ?, 1, ?, 'test', ?, 'choice-sector-v1', 'verified', ?)
            """,
            [(day, CHOICE_SECTOR_SOURCE_ID, now, json.dumps({"stock_code": "000001"})) for day in dates],
        )
        conn.executemany(
            """
            INSERT INTO sector_daily_canonical_v2
            (trade_date, sector_id, sector_type, sector_code, sector_name,
             pct_change, amount, volume, turnover, stock_count, observed_stock_count,
             missing_stock_count, leader_stock_code, leader_stock_name, member_source_id,
             membership_as_of_date, stock_daily_source_id, calculation_method,
             coverage_pct, quality_status, data_version, evidence_json, calculated_at)
            VALUES (?, 'concept:BK001', 'concept', 'BK001', 'AI硬件', 2.0, 200.0, 20.0,
                    20.0, 1, 1, 0, '000001', '平安银行', ?, ?, 'test/stock-daily',
                    'equal_weight_constituent_return_v1', 100.0, 'passed', 'choice-canonical-v1', '{}', ?)
            """,
            [(day, CHOICE_SECTOR_SOURCE_ID, day, now) for day in dates],
        )
        conn.executemany(
            """
            INSERT INTO trade_calendar_v2
            (trade_date, market, is_open, source_id, fetched_at, quality_status)
            VALUES (?, 'CN_A_SHARE', 1, 'test/calendar', ?, 'passed')
            """,
            [(day, now) for day in dates],
        )
        conn.execute(
            """
            INSERT INTO market_snapshot_daily_v2
            (snapshot_id, snapshot_at, trade_date, snapshot_type, market_status,
             market_breadth_json, sector_leaders_json, watch_quotes_json,
             source_summary_json, quality_flags_json, evidence_refs_json, created_at)
            VALUES (?, ?, ?, 'close', 'passed', '{}', '[]', '[]', '[]', '[]', '[]', ?)
            """,
            ("snapshot-2026-08-22", now, "2026-08-22", now),
        )
        conn.commit()
    finally:
        conn.close()
    upsert_stock_daily_records(
        [
            {
                "stock_code": "000001",
                "trade_date": day,
                "close": 10.0,
                "pct_change": 2.0,
                "amount": 200.0,
                "volume": 20.0,
            }
            for day in dates
        ],
        source_id="test/stock-daily",
        quality_status="passed",
    )


def test_choice_readiness_and_anomaly_use_only_choice_facts(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_choice_facts()

    readiness = get_market_discovery_readiness(
        "2026-08-22",
        sector_type="concept",
        sector_code="BK001",
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )
    assert readiness["sector_scope"]["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert readiness["sector_scope"]["sector_count"] == 1
    assert readiness["core_status"] == "passed"

    result = calculate_sector_anomaly(
        "2026-08-22",
        sector_type="concept",
        sector_code="BK001",
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )
    assert result["quality_status"] == "passed"
    assert result["sector_name"] == "AI硬件"
    assert result["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert {item["table"] for item in result["source_refs"][:2]} == {
        "sector_daily_canonical_v2",
        "choice_sector_membership_v2",
    }

    response = TestClient(app).get(
        "/api/v2/market-discovery/anomalies",
        params={
            "trade_date": "2026-08-22",
            "sector_type": "concept",
            "sector_code": "BK001",
            "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID


def test_choice_catalog_only_registry_is_strict_for_point_in_time_readiness(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_choice_facts()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE choice_sector_registry_v2 SET quality_status='catalog_only' WHERE source_id=?",
            (CHOICE_SECTOR_SOURCE_ID,),
        )
        conn.commit()
    finally:
        conn.close()

    readiness = get_market_discovery_readiness(
        "2026-08-22",
        sector_type="concept",
        sector_code="BK001",
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )
    assert readiness["layers"]["sector_catalog"]["status"] == "passed"
    assert readiness["core_status"] == "passed"


def test_choice_snapshot_identity_is_separate_and_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_choice_facts()

    first = run_sector_anomaly_snapshot_batch(
        trade_date="2026-08-22",
        sector_type="concept",
        sector_limit=10,
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )
    second = run_sector_anomaly_snapshot_batch(
        trade_date="2026-08-22",
        sector_type="concept",
        sector_limit=10,
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )

    assert first["processed_count"] == 1
    assert first["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert second["updated_count"] == 1
    listed = list_sector_anomaly_snapshots(
        trade_date="2026-08-22",
        sector_type="concept",
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )
    assert listed["count"] == 1
    assert listed["snapshots"][0]["universe_snapshot_id"] == "market_all_v1:choice/sector"
    assert listed["snapshots"][0]["components"]["sector_source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert list_sector_anomaly_snapshots(
        trade_date="2026-08-22",
        sector_type="concept",
    )["count"] == 1
