from __future__ import annotations

from pathlib import Path

from app.data_history import market_environment_backfill as backfill
from app.backtests.benchmark import upsert_benchmark_daily_records
from app.db import connection


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market-environment-backfill.db")


def test_broken_board_count_requires_successful_source_coverage(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    connection.init_db()

    assert backfill._limit_event_broken_board_count("2026-09-10") is None

    conn = connection.get_conn()
    try:
        conn.execute(
            """
            INSERT INTO stock_limit_fact_coverage_v2
            (trade_date, source_id, fetch_status, row_count, fetched_at, quality_status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "2026-09-10",
                backfill.BROKEN_BOARD_SOURCE_ID,
                "failed",
                0,
                "2026-09-10T16:00:00Z",
                "failed",
            ),
        )
        conn.commit()
    finally:
        conn.close()
    assert backfill._limit_event_broken_board_count("2026-09-10") is None

    conn = connection.get_conn()
    try:
        conn.execute(
            """
            UPDATE stock_limit_fact_coverage_v2
            SET fetch_status='passed', quality_status='passed'
            WHERE trade_date=? AND source_id=?
            """,
            ("2026-09-10", backfill.BROKEN_BOARD_SOURCE_ID),
        )
        conn.commit()
    finally:
        conn.close()
    assert backfill._limit_event_broken_board_count("2026-09-10") == 0


def test_benchmark_context_does_not_use_previous_date_as_current(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_benchmark_daily_records(
        [{"benchmark_code": "000300.SH", "trade_date": "2026-09-07", "pct_change": 1.2}],
        source_id="test/benchmark",
        quality_status="passed",
    )

    current, history = backfill._benchmark_context("2026-09-10")

    assert current is None
    assert history == []


def test_benchmark_history_counts_one_observation_per_trade_day(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    for source, value, fetched in [('tushare/index_daily', 1.2, '2026-10-23T16:00:00Z'),
                                   ('tushare_relay/index_daily', 2.3, '2026-10-24T16:00:00Z')]:
        upsert_benchmark_daily_records([
            {'benchmark_code': '000300.SH', 'trade_date': '2026-10-23', 'pct_change': value},
        ], source_id=source, fetched_at=fetched, quality_status='passed')
    current, history = backfill._benchmark_context('2026-10-23')
    assert current == 2.3 and history == [2.3]


def test_backfill_marks_missing_daily_source_blocked_and_writes_real_derived_rows(monkeypatch):
    monkeypatch.setattr(backfill, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-07-17", "2026-07-20"])
    monkeypatch.setattr(backfill, "_limit_event_broken_board_count", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(backfill, "_benchmark_context", lambda *_args, **_kwargs: (None, []))
    monkeypatch.setattr(
        backfill,
        "derive_market_breadth_from_stock_daily",
        lambda trade_date, **_kwargs: None
        if trade_date == "2026-07-20"
        else {
            "trade_date": trade_date,
            "_derived_quality": {"capability_gaps": ["broken_board_count"]},
            "amount": 100,
            "up_count": 3,
            "down_count": 2,
            "limit_up_count": 1,
            "limit_down_count": 0,
        },
    )
    monkeypatch.setattr(backfill, "normalize_market_breadth_record", lambda record, **kwargs: {**record, **kwargs})
    monkeypatch.setattr(backfill, "upsert_market_breadth_records", lambda *args, **kwargs: None)
    monkeypatch.setattr(backfill, "list_market_breadth_records", lambda **_kwargs: [])
    monkeypatch.setattr(
        backfill,
        "compute_market_environment_score",
        lambda rows: {"quality_status": "partial", "total_score": 55, "data_warnings": ["index_trend_unavailable"], "source_quality": {}, "rows_seen": len(rows)},
    )
    monkeypatch.setattr(backfill, "persist_market_environment_score", lambda score: {"snapshot_id": f"me-{score['total_score']}"})

    result = backfill.backfill_market_environment_from_stock_daily(
        start_date="2026-07-17",
        end_date="2026-07-20",
        dry_run=False,
    )

    assert result["status"] == "partial"
    assert result["partial_count"] == 1
    assert result["blocked_count"] == 1
    assert result["writes_performed"] is True
    assert result["results"][0]["breadth_quality_status"] == "partial"
    assert result["results"][1]["reason"] == "stock_daily_source_missing"


def test_dry_run_includes_pending_breadth_row_in_history(monkeypatch):
    monkeypatch.setattr(backfill, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-07-17"])
    monkeypatch.setattr(backfill, "_limit_event_broken_board_count", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(backfill, "_benchmark_context", lambda *_args, **_kwargs: (None, []))
    derived = {
        "trade_date": "2026-07-17",
        "_derived_quality": {"capability_gaps": ["broken_board_count"]},
        "amount": 100,
        "up_count": 3,
        "down_count": 2,
        "limit_up_count": 1,
        "limit_down_count": 0,
    }
    monkeypatch.setattr(backfill, "derive_market_breadth_from_stock_daily", lambda *_args, **_kwargs: derived)
    monkeypatch.setattr(backfill, "normalize_market_breadth_record", lambda record, **kwargs: {**record, **kwargs})
    monkeypatch.setattr(backfill, "list_market_breadth_records", lambda **_kwargs: [])
    seen = []
    monkeypatch.setattr(
        backfill,
        "compute_market_environment_score",
        lambda rows: seen.append(rows) or {"quality_status": "partial", "total_score": 50, "data_warnings": [], "source_quality": {}},
    )

    result = backfill.backfill_market_environment_from_stock_daily(
        start_date="2026-07-17",
        end_date="2026-07-17",
        dry_run=True,
    )

    assert result["writes_performed"] is False
    assert len(seen) == 1
    assert len(seen[0]) == 1
    assert seen[0][0]["trade_date"] == "2026-07-17"
