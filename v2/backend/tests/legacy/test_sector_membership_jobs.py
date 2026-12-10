from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_universe.sector_membership_jobs import (
    create_sector_membership_import_job,
    execute_sector_membership_import_job,
)
from app.main import app
from app.market_universe.sector_sources import persist_sector_source_audit


def _setup(monkeypatch, tmp_path: Path, *, audit_status: str = "passed") -> str:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "membership_jobs.db")
    init_db()
    conn = get_conn()
    try:
        for code in ("000001", "600519", "300750"):
            conn.execute(
                """
                INSERT INTO stock_master_v2
                (entity_id, stock_code, canonical_name, data_version, source_id,
                 fetched_at, updated_at, quality_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"entity:{code}",
                    code,
                    f"Name {code}",
                    "v1",
                    "test/master",
                    "2026-08-04T00:00:00+00:00",
                    "2026-08-04T00:00:00+00:00",
                    "verified",
                ),
            )
        conn.commit()
    finally:
        conn.close()
    return persist_sector_source_audit(
        {
            "adapter_id": "tushare/ths_member",
            "source_id": "tushare/ths_member",
            "names_source_id": "tushare/ths_index",
            "sector_type": "concept",
            "sector_name": "AI Hardware",
            "status": audit_status,
            "row_count": 3,
            "usable_row_count": 3,
            "missing_code_count": 0,
            "latency_ms": 1,
            "latest_date": "2026-08-04",
            "error_type": None if audit_status == "passed" else "source_error",
            "error_message": None if audit_status == "passed" else "source failed",
            "sample": [],
            "writes_performed": False,
            "requested_at": "2026-08-04T00:00:00+00:00",
            "completed_at": "2026-08-04T00:00:01+00:00",
        }
    )


def test_membership_job_paginates_and_keeps_dry_run_default(monkeypatch, tmp_path: Path):
    audit_id = _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.market_universe.sector_membership_jobs._resolve_tushare_sector_code",
        lambda name, sector_type: "885800.TI",
    )

    pages = {
        0: pd.DataFrame(
            [
                {"ts_code": "885800.TI", "con_code": "000001.SZ", "con_name": "Name 000001"},
                {"ts_code": "885800.TI", "con_code": "600519.SH", "con_name": "Name 600519"},
            ]
        ),
        2: pd.DataFrame(
            [{"ts_code": "885800.TI", "con_code": "300750.SZ", "con_name": "Name 300750"}]
        ),
    }

    def fake_query(api_name, *, params=None, fields=""):
        assert api_name == "ths_member"
        return pages[int(params["offset"])]

    monkeypatch.setattr("app.market_universe.sector_membership_jobs.query_tushare_df", fake_query)

    job = create_sector_membership_import_job(
        audit_id=audit_id,
        sector_type="concept",
        sector_name="AI Hardware",
        as_of_date="20260804",
        page_size=2,
    )
    result = execute_sector_membership_import_job(job["job_id"])

    assert result["status"] == "succeeded"
    assert result["dry_run"] is True
    assert result["page_count"] == 2
    assert result["raw_count"] == 3
    assert result["written_count"] == 0
    assert result["summary"]["report"]["stock_master_match_rate"] == 1.0

    conn = get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM sector_membership_import_page_v2").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM sector_membership_v2").fetchone()[0] == 0
    finally:
        conn.close()


def test_membership_job_explicit_write_uses_import_gate(monkeypatch, tmp_path: Path):
    audit_id = _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.market_universe.sector_membership_jobs._resolve_tushare_sector_code",
        lambda name, sector_type: "885800.TI",
    )
    monkeypatch.setattr(
        "app.market_universe.sector_membership_jobs.query_tushare_df",
        lambda *args, **kwargs: pd.DataFrame(
            [{"ts_code": "885800.TI", "con_code": "000001.SZ", "con_name": "Name 000001"}]
        ),
    )

    job = create_sector_membership_import_job(
        audit_id=audit_id,
        sector_type="concept",
        sector_name="AI Hardware",
        as_of_date="20260804",
        page_size=10,
        dry_run=False,
    )
    result = execute_sector_membership_import_job(job["job_id"])

    assert result["status"] == "succeeded"
    assert result["written_count"] == 1
    conn = get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM sector_membership_v2").fetchone()[0] == 1
    finally:
        conn.close()


def test_membership_job_requires_passed_audit(monkeypatch, tmp_path: Path):
    audit_id = _setup(monkeypatch, tmp_path, audit_status="failed")

    try:
        create_sector_membership_import_job(
            audit_id=audit_id,
            sector_type="concept",
            sector_name="AI Hardware",
            as_of_date="20260804",
        )
    except ValueError as exc:
        assert "audit" in str(exc)
    else:
        raise AssertionError("a failed audit must block job creation")


def test_historical_membership_job_rejects_snapshot_without_interval_fields(monkeypatch, tmp_path: Path):
    audit_id = _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.market_universe.sector_membership_jobs._resolve_tushare_sector_code",
        lambda name, sector_type: "885800.TI",
    )
    monkeypatch.setattr(
        "app.market_universe.sector_membership_jobs.query_tushare_df",
        lambda *args, **kwargs: pd.DataFrame(
            [{"ts_code": "885800.TI", "con_code": "000001.SZ", "con_name": "Name 000001"}]
        ),
    )

    job = create_sector_membership_import_job(
        audit_id=audit_id,
        sector_type="concept",
        sector_name="AI Hardware",
        as_of_date="20260803",
        page_size=10,
        dry_run=False,
    )
    result = execute_sector_membership_import_job(job["job_id"])

    assert result["status"] == "failed"
    assert "requires source in_date/out_date fields" in result["error_message"]


def test_membership_job_api_rejects_legacy_writer(monkeypatch, tmp_path: Path):
    audit_id = _setup(monkeypatch, tmp_path)
    client = TestClient(app)
    response = client.post(
        "/api/v2/universe/sectors/membership-backfill/jobs",
        json={
            "audit_id": audit_id,
            "sector_type": "concept",
            "sector_name": "AI Hardware",
            "as_of_date": "20260804",
            "dry_run": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert response.json()["data"]["code"] == "legacy_ths_membership_writer_disabled"
    assert response.json()["data"]["replacement"] == "choice_sector_membership_update"
