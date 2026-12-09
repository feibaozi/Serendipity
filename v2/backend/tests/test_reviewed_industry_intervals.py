from pathlib import Path

from app.db import connection
from app.db.connection import get_conn, init_db
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.market_universe.reviewed_industry_intervals import (
    import_reviewed_industry_intervals,
    validate_reviewed_industry_intervals,
)
from app.market_universe.industry_membership import get_industry_membership_evidence


def _record(*, in_date: str = "2024-01-01", out_date: str = "2024-02-01") -> dict:
    return {
        "ts_code": "000001.SZ",
        "name": "Ping An Bank",
        "l1_code": "801080.SI",
        "l1_name": "Electronics",
        "l2_code": "801084.SI",
        "l2_name": "Optical Electronics",
        "l3_code": "850831.SI",
        "l3_name": "Panels",
        "in_date": in_date,
        "out_date": out_date,
    }


def _setup(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "reviewed.db")
    init_db()
    monkeypatch.setattr(
        "app.market_universe.reviewed_industry_intervals._stock_master_codes",
        lambda codes: set(codes),
    )


def test_reviewed_interval_validation_is_dry_run_and_keeps_exclusive_date(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)

    report = validate_reviewed_industry_intervals(
        evidence_ref="manual-review-2026-08-06",
        records=[_record()],
    )

    assert report["ok"] is True
    assert report["status"] == "ready"
    assert report["normalized_count"] == 3
    assert report["audit_id"] is None
    assert report["writes_performed"] is False
    assert report["_normalized_records"][0]["out_date"] == "2024-02-01"
    conn = get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM sector_membership_interval_v2").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM sector_source_audit_v2").fetchone()[0] == 0
    finally:
        conn.close()


def test_reviewed_interval_import_writes_audited_facts(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)

    report = import_reviewed_industry_intervals(
        evidence_ref="manual-review-2026-08-06",
        records=[_record()],
        dry_run=False,
    )

    assert report["ok"] is True
    assert report["writes_performed"] is True
    assert report["write_result"]["written_count"] == 3
    assert report["audit_id"]
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT DISTINCT source_id, data_version, quality_status, out_date "
            "FROM sector_membership_interval_v2"
        ).fetchall()
        assert [tuple(row) for row in rows] == [
            (
                "reviewed/historical_industry_snapshot",
                "reviewed_industry_interval_v1",
                "reviewed",
                "2024-02-01",
            )
        ]
    finally:
        conn.close()

    upsert_trade_calendar_records(
        [{"trade_date": "2024-01-15", "is_open": 1}],
        source_id="reviewed-test/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
    )
    evidence = get_industry_membership_evidence(
        start_date="2024-01-15",
        end_date="2024-01-15",
        stock_codes=["000001"],
    )
    assert evidence["strict_ready"] is True
    assert evidence["evidence"][0]["status"] == "verified"


def test_reviewed_interval_validation_blocks_overlap(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    import_reviewed_industry_intervals(
        evidence_ref="manual-review-1",
        records=[_record()],
        dry_run=False,
    )

    report = validate_reviewed_industry_intervals(
        evidence_ref="manual-review-2",
        records=[_record(in_date="2024-01-15", out_date="2024-02-15")],
    )

    assert report["ok"] is False
    assert "interval_overlap" in report["reason_codes"]
    assert report["overlap_conflict_count"] > 0
