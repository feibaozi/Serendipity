from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.main import app
from app.scheduler import runs as scheduler_runs
from app.scheduler.rollout import _evaluate_run, get_core_daily_rollout_assessment


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "rollout.db")


def _insert_breadth_fact(trade_date: str) -> None:
    connection.init_db()
    conn = connection.get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_breadth_daily_v2
            (trade_date, amount, amount_unit, up_count, down_count,
             limit_up_count, limit_down_count, broken_board_count,
            total_stock_count, source_id, fetched_at, quality_status,
             raw_json, derivation_json)
            VALUES (?, ?, 'CNY', 10, 5, 2, 1, NULL, 20, ?,
                    '2026-08-13T00:00:00+00:00', 'partial', '{}', ?)
            """,
            (
                trade_date,
                1000000,
                "derived/stock_daily_v2",
                json.dumps({"quality_flags": ["derived_from_stock_daily_v2", "source_capability_gap:broken_board_count"]}),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _insert_formal_run(trade_date: str) -> None:
    run = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=[
            "market_universe_daily_update",
            "market_breadth_formal_update",
            "market_universe_quality_scan",
            "quality_summary",
        ],
        profile="core_daily",
        formal_market_breadth_write=True,
        universe_as_of_date=trade_date,
        universe_daily_dry_run=False,
    )
    scheduler_runs._update_run(
        run["run_id"],
        status="succeeded",
        finished_at="2026-08-13T00:00:00",
        summary_json={
            "market_universe_daily_update": {
                "status": "succeeded",
                "snapshot_id": f"snapshot-{trade_date}",
                "summary": {"quality_status": "verified"},
            },
            "market_breadth_formal_update": {
                "status": "succeeded",
                "trade_date": trade_date,
                "quality_status": "partial",
                "quality_flags": [
                    "derived_from_stock_daily_v2",
                    "source_capability_gap:broken_board_count",
                ],
                "read": {"missing_pct_change_count": 0, "missing_amount_count": 0},
                "write": {"written_count": 1},
            },
            "market_universe_quality_scan": {
                "status": "succeeded",
                "summary": {"overall_quality_status": "passed"},
            },
        },
    )


def _seed_calendar(monkeypatch, tmp_path: Path) -> None:
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [{"trade_date": date_key, "is_open": 1} for date_key in ("2026-08-05", "2026-08-06", "2026-08-07")],
        source_id="test/trade_calendar",
        market="CN_A_SHARE",
    )


def test_rollout_assessment_stays_observing_until_three_dates(monkeypatch, tmp_path):
    _seed_calendar(monkeypatch, tmp_path)
    for date_key in ("2026-08-06", "2026-08-07"):
        _insert_breadth_fact(date_key)
        _insert_formal_run(date_key)

    result = get_core_daily_rollout_assessment()

    assert result["status"] == "observing"
    assert result["decision"] == "continue_observation"
    assert result["qualifying_date_count"] == 2
    assert result["missing_dates"] == ["2026-08-05"]
    assert result["auto_enable_allowed"] is False


def test_rollout_assessment_reaches_manual_review_without_enabling_auto(monkeypatch, tmp_path):
    _seed_calendar(monkeypatch, tmp_path)
    for date_key in ("2026-08-05", "2026-08-06", "2026-08-07"):
        _insert_breadth_fact(date_key)
        _insert_formal_run(date_key)

    result = get_core_daily_rollout_assessment()

    assert result["status"] == "ready_for_manual_review"
    assert result["decision"] == "manual_review"
    assert result["fact_integrity_passed"] is True
    assert result["duplicate_fact_dates"] == []
    assert result["auto_enable_allowed"] is False


def test_rollout_assessment_endpoint_is_read_only(monkeypatch, tmp_path):
    _seed_calendar(monkeypatch, tmp_path)
    _insert_breadth_fact("2026-08-07")
    _insert_formal_run("2026-08-07")
    client = TestClient(app)

    response = client.get("/api/v2/scheduler/rollout-assessment")

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["auto_enable_allowed"] is False


def test_partial_run_preserves_strict_checks_but_passes_core_gate():
    result = _evaluate_run(
        {
            "run_id": "partial-core-run",
            "status": "partial",
            "config": {"universe_as_of_date": "2026-08-13"},
            "summary": {
                "market_universe_daily_update": {
                    "status": "succeeded",
                    "snapshot_id": "snapshot-1",
                    "summary": {"quality_status": "verified"},
                },
                "market_breadth_formal_update": {
                    "status": "succeeded",
                    "trade_date": "2026-08-13",
                    "quality_status": "partial",
                    "quality_flags": [
                        "derived_from_stock_daily_v2",
                        "source_capability_gap:broken_board_count",
                    ],
                    "read": {"missing_pct_change_count": 0, "missing_amount_count": 0},
                    "write": {"written_count": 1},
                },
                "market_universe_quality_scan": {
                    "status": "partial",
                    "summary": {
                        "overall_quality_status": "attention",
                        "target_gate": {
                            "target_date": "2026-08-13",
                            "quality_status": "passed",
                            "strict_ready": True,
                            "passed": True,
                            "blocking_reasons": [],
                        },
                    },
                },
            },
        },
        "2026-08-13",
    )

    assert result["status"] == "passed"
    assert result["core_gate_passed"] is True
    assert result["checks"]["run_succeeded"] is False
    assert result["checks"]["run_completed"] is True
    assert result["checks"]["scan_succeeded"] is False
    assert result["checks"]["scan_completed"] is True
