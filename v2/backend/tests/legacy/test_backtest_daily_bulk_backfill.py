from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.backtests.daily_backfill import (
    create_bulk_daily_backfill_job,
    create_bulk_daily_backfill_retry_job,
    execute_bulk_daily_backfill_job,
    get_bulk_daily_backfill_job,
)
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "bulk-backfill.db")
    init_db()


def _seed_scope(snapshot_id: str) -> None:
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
                     is_tradable, eligibility_status, quality_status, state_quality_status)
                VALUES (?, ?, ?, ?, 1, 1, 'included', 'verified', 'verified')
                """,
                (snapshot_id, f"stock:{code}", code, f"Stock {code}"),
            )
        conn.commit()
    finally:
        conn.close()


def _seed_calendar() -> None:
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-03", "is_open": 1},
            {"trade_date": "2026-08-04", "is_open": 1},
            {"trade_date": "2026-08-05", "is_open": 1},
        ],
        source_id="fake/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
    )


def test_create_bulk_backfill_only_keeps_incomplete_dates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_scope("scope-bulk-create")
    _seed_calendar()
    upsert_stock_daily_records(
        [
            {"trade_date": "2026-08-03", "stock_code": "000001", "close": 10.0},
            {"trade_date": "2026-08-03", "stock_code": "000002", "close": 20.0},
            {"trade_date": "2026-08-04", "stock_code": "000001", "close": 10.5},
        ],
        source_id="fake/daily",
        quality_status="passed",
    )

    job = create_bulk_daily_backfill_job(
        universe_snapshot_id="scope-bulk-create",
        end_date="2026-08-05",
    )

    assert job["status"] == "queued"
    assert job["trade_dates"] == ["2026-08-04", "2026-08-05"]
    assert job["total_count"] == 2
    assert job["summary"]["member_count"] == 2


def test_execute_bulk_backfill_records_per_date_progress(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_scope("scope-bulk-execute")
    _seed_calendar()
    upsert_stock_daily_records(
        [
            {"trade_date": "2026-08-03", "stock_code": "000001", "close": 10.0},
            {"trade_date": "2026-08-03", "stock_code": "000002", "close": 20.0},
        ],
        source_id="fake/daily",
        quality_status="passed",
    )
    job = create_bulk_daily_backfill_job(
        universe_snapshot_id="scope-bulk-execute",
        end_date="2026-08-05",
    )

    def fake_materialize(**kwargs):
        return {
            "source_row_count": 2,
            "scope_missing_count": 0,
            "source_error": None,
            "write": {"written_count": 2},
        }

    monkeypatch.setattr(
        "app.backtests.daily_backfill.materialize_daily_price_snapshot",
        fake_materialize,
    )
    monkeypatch.setattr(
        "app.backtests.daily_backfill.get_backtest_readiness",
        lambda *args, **kwargs: {"ok": True, "data": {"strict_ready": True}},
    )

    execute_bulk_daily_backfill_job(job["job_id"])
    loaded = get_bulk_daily_backfill_job(job["job_id"])

    assert loaded is not None
    assert loaded["status"] == "succeeded"
    assert loaded["processed_count"] == 2
    assert loaded["success_count"] == 2
    assert loaded["failed_count"] == 0
    assert loaded["rows_written"] == 4
    assert loaded["summary"]["source_rows_by_date"] == {
        "2026-08-04": 2,
        "2026-08-05": 2,
    }


def test_execute_bulk_backfill_keeps_partial_and_failed_dates_visible(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_scope("scope-bulk-partial")
    _seed_calendar()
    upsert_stock_daily_records(
        [
            {"trade_date": "2026-08-03", "stock_code": "000001", "close": 10.0},
            {"trade_date": "2026-08-03", "stock_code": "000002", "close": 20.0},
        ],
        source_id="fake/daily",
        quality_status="passed",
    )
    job = create_bulk_daily_backfill_job(
        universe_snapshot_id="scope-bulk-partial",
        end_date="2026-08-05",
        max_retries=0,
    )

    def fake_materialize(**kwargs):
        if kwargs["as_of_date"] == "2026-08-04":
            return {
                "source_row_count": 2,
                "scope_missing_count": 1,
                "source_error": None,
                "write": {"written_count": 2},
            }
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(
        "app.backtests.daily_backfill.materialize_daily_price_snapshot",
        fake_materialize,
    )
    monkeypatch.setattr(
        "app.backtests.daily_backfill.get_backtest_readiness",
        lambda *args, **kwargs: {"ok": True, "data": {"strict_ready": False}},
    )

    execute_bulk_daily_backfill_job(job["job_id"])
    loaded = get_bulk_daily_backfill_job(job["job_id"])

    assert loaded is not None
    assert loaded["status"] == "partial"
    assert loaded["partial_count"] == 1
    assert loaded["failed_count"] == 1
    assert loaded["summary"]["partial_dates"] == ["2026-08-04"]
    assert loaded["summary"]["failed_dates"][0]["trade_date"] == "2026-08-05"


def test_bulk_backfill_api_queues_date_batched_job(monkeypatch):
    observed: dict[str, str] = {}
    monkeypatch.setattr(
        "app.api.backtests.create_bulk_daily_backfill_job",
        lambda **kwargs: {
            "job_id": "bulk-job-1",
            "universe_snapshot_id": kwargs["universe_snapshot_id"],
            "status": "queued",
        },
    )
    monkeypatch.setattr(
        "app.api.backtests.execute_bulk_daily_backfill_job",
        lambda job_id: observed.setdefault("job_id", job_id),
    )

    response = TestClient(app).post(
        "/api/v2/backtests/daily-backfill/bulk",
        json={"universe_snapshot_id": "scope-api", "start_date": "2026-08-03", "end_date": "2026-08-05"},
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["job_id"] == "bulk-job-1"
    assert observed["job_id"] == "bulk-job-1"


def test_retry_job_contains_only_parent_failed_dates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_scope("scope-bulk-retry")
    _seed_calendar()
    upsert_stock_daily_records(
        [
            {"trade_date": "2026-08-03", "stock_code": "000001", "close": 10.0},
            {"trade_date": "2026-08-03", "stock_code": "000002", "close": 20.0},
        ],
        source_id="fake/daily",
        quality_status="passed",
    )
    parent = create_bulk_daily_backfill_job(
        universe_snapshot_id="scope-bulk-retry",
        end_date="2026-08-05",
    )
    from app.backtests.daily_backfill import _update_job

    _update_job(
        parent["job_id"],
        status="partial",
        summary={
            **parent["summary"],
            "failed_dates": [{"trade_date": "2026-08-05", "error": "timeout"}],
        },
    )

    retry = create_bulk_daily_backfill_retry_job(parent["job_id"])
    assert retry["trade_dates"] == ["2026-08-05"]
    assert retry["summary"]["retry_of"] == parent["job_id"]
    assert retry["total_count"] == 1
