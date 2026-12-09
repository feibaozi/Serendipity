from pathlib import Path

from app.db import connection
from app.db.connection import get_conn, init_db
from app.data_history.stock_daily import get_stock_daily_quality, list_stock_daily_records
from app.market_universe.price_backfill import materialize_daily_price_snapshot


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "price-backfill.db")


def _reader(endpoint, params, fields):
    assert endpoint == "daily"
    assert params == {"trade_date": "20250506"}
    return [
        {"ts_code": "000001.SZ", "trade_date": "20250506", "close": 10.0},
        {"ts_code": "600519.SH", "trade_date": "20250506", "close": 1600.0},
    ]


def test_bulk_price_materialization_reports_scope_without_writing(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO market_universe_member_v2 "
            "(snapshot_id, entity_id, stock_code, canonical_name, is_included, is_tradable, "
            "eligibility_status, quality_status, state_quality_status) "
            "VALUES (?, ?, ?, ?, 1, 1, 'eligible', 'passed', 'partial')",
            ("snapshot-test", "stock:000001.SZ", "000001", "One",),
        )
        conn.execute(
            "INSERT INTO market_universe_member_v2 "
            "(snapshot_id, entity_id, stock_code, canonical_name, is_included, is_tradable, "
            "eligibility_status, quality_status, state_quality_status) "
            "VALUES (?, ?, ?, ?, 1, 1, 'eligible', 'passed', 'partial')",
            ("snapshot-test", "stock:600519.SH", "600519", "Two",),
        )
        conn.commit()
    finally:
        conn.close()

    result = materialize_daily_price_snapshot(
        as_of_date="20250506",
        universe_snapshot_id="snapshot-test",
        reader=_reader,
    )

    assert result["write"] is None
    assert result["scope_observed_count"] == 2
    assert result["scope_missing_count"] == 0
    assert get_stock_daily_quality()["row_count"] == 0


def test_bulk_price_materialization_writes_passed_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = materialize_daily_price_snapshot(
        as_of_date="20250506",
        reader=_reader,
        write=True,
    )

    assert result["write"]["written_count"] == 2
    quality = get_stock_daily_quality()
    assert quality["row_count"] == 2
    assert quality["missing_close_count"] == 0


def test_bulk_price_materialization_marks_scope_gap_partial(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO market_universe_member_v2 "
            "(snapshot_id, entity_id, stock_code, canonical_name, is_included, is_tradable, "
            "eligibility_status, quality_status, state_quality_status) "
            "VALUES (?, ?, ?, ?, 1, 1, 'eligible', 'passed', 'verified')",
            ("snapshot-gap", "stock:000001.SZ", "000001", "One"),
        )
        conn.execute(
            "INSERT INTO market_universe_member_v2 "
            "(snapshot_id, entity_id, stock_code, canonical_name, is_included, is_tradable, "
            "eligibility_status, quality_status, state_quality_status) "
            "VALUES (?, ?, ?, ?, 1, 1, 'eligible', 'passed', 'verified')",
            ("snapshot-gap", "stock:600519.SH", "600519", "Two"),
        )
        conn.commit()
    finally:
        conn.close()

    result = materialize_daily_price_snapshot(
        as_of_date="20250506",
        universe_snapshot_id="snapshot-gap",
        reader=lambda *_: [{"ts_code": "000001.SZ", "trade_date": "20250506", "close": 10.0}],
        write=True,
    )
    assert result["source_quality_status"] == "passed"
    assert result["quality_status"] == "partial"
    assert result["persisted_quality_status"] == "passed"
    assert result["scope_missing_count"] == 1
    rows = list_stock_daily_records("000001")
    assert len(rows) == 1
    assert rows[0]["quality_status"] == "passed"
