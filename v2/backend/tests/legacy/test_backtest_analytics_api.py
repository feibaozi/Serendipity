from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.backtests.static_executor import execute_static_backtest
from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.market_universe.state import upsert_stock_master_history_records


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "backtest-analytics.db")
    init_db()


def _seed_ready_run(snapshot_id: str) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             status, member_count, excluded_count, insufficient_data_count,
             quality_status, state_quality_status)
            VALUES (?, 'BACKTEST_A', 'v1.0', 'A_SHARE', '2026-08-03',
                    '2026-08-03T18:00:00+00:00', 'completed', 2, 0, 0,
                    'verified', 'verified')
            """,
            (snapshot_id,),
        )
        for code in ("000001", "000002"):
            conn.execute(
                """
                INSERT INTO market_universe_member_v2
                (snapshot_id, entity_id, stock_code, canonical_name, is_included,
                 is_tradable, eligibility_status, inclusion_reason, quality_status,
                 state_quality_status)
                VALUES (?, ?, ?, ?, 1, 1, 'included', 'test member', 'verified', 'verified')
                """,
                (snapshot_id, f"stock:{code}", code, f"Stock {code}"),
            )
        conn.commit()
    finally:
        conn.close()
    upsert_stock_master_history_records(
        [
            {"stock_code": "000001", "canonical_name": "Stock 000001", "list_status": "L", "is_st": 0, "is_suspended": 0},
            {"stock_code": "000002", "canonical_name": "Stock 000002", "list_status": "L", "is_st": 0, "is_suspended": 0},
        ],
        as_of_date="2026-08-03",
        source_id="fake/history",
        quality_status="verified",
        fetched_at="2026-08-03T18:01:00+00:00",
    )
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-03", "is_open": 1},
            {"trade_date": "2026-08-04", "is_open": 1},
        ],
        source_id="fake/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
        fetched_at="2026-08-04T18:01:00+00:00",
    )
    upsert_stock_daily_records(
        [
            {"trade_date": "2026-08-03", "stock_code": "000001", "open": 10.0, "close": 10.0},
            {"trade_date": "2026-08-03", "stock_code": "000002", "open": 20.0, "close": 20.0},
            {"trade_date": "2026-08-04", "stock_code": "000001", "open": 10.0, "close": 11.0},
            {"trade_date": "2026-08-04", "stock_code": "000002", "open": 20.0, "close": 20.0},
        ],
        source_id="fake/daily",
        quality_status="passed",
        fetched_at="2026-08-04T18:01:00+00:00",
    )


def test_static_backtest_persists_and_exposes_versioned_analytics(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_ready_run("analytics-scope")

    result = execute_static_backtest(
        universe_snapshot_id="analytics-scope",
        entry_date="2026-08-03",
        end_date="2026-08-04",
    )
    assert result["ok"] is True
    run_id = result["data"]["run_id"]

    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT analytics_version, input_equity_hash FROM backtest_analytics_v2 WHERE run_id=?",
            (run_id,),
        ).fetchone()
        assert row is not None
        assert row["analytics_version"] == "backtest_analytics_v2"
        assert len(row["input_equity_hash"]) == 64
    finally:
        conn.close()

    response = TestClient(app).get(f"/api/v2/backtests/static/{run_id}/analytics")
    payload = response.json()
    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["data"]["analytics_version"] == "backtest_analytics_v2"
    assert payload["data"]["metrics"]["returns"]["cumulative_return_pct"]["value"] == pytest.approx(5.0)
