
from pathlib import Path

from fastapi.testclient import TestClient

from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app
from app.market_universe.sector_import import import_sector_membership_records
from app.market_universe.sector_sources import persist_sector_source_audit


def _seed_gate_database(monkeypatch, tmp_path: Path, *, audit_status: str = "passed") -> str:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "sector_import.db")
    init_db()
    conn = get_conn()
    try:
        for code in ("000001", "600519"):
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
            "adapter_id": "test/membership",
            "source_id": "test/membership_endpoint",
            "names_source_id": "test/names",
            "sector_type": "concept",
            "sector_name": "AI Hardware",
            "status": audit_status,
            "row_count": 2,
            "usable_row_count": 2,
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


def _records():
    return [
        {
            "sector_type": "concept",
            "sector_code": "C001",
            "sector_name": "AI Hardware",
            "stock_code": "000001.SZ",
            "as_of_date": "2026-08-04",
        },
        {
            "sector_type": "concept",
            "sector_code": "C001",
            "sector_name": "AI Hardware",
            "stock_code": "600519.SH",
            "as_of_date": "2026-08-04",
        },
    ]


def test_sector_import_gate_dry_run_then_explicit_write(monkeypatch, tmp_path: Path):
    audit_id = _seed_gate_database(monkeypatch, tmp_path)

    preview = import_sector_membership_records(
        audit_id=audit_id,
        records=_records(),
        dry_run=True,
    )
    assert preview["status"] == "ready"
    assert preview["stock_master_match_rate"] == 1.0
    assert preview["writes_performed"] is False

    conn = get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM sector_membership_v2").fetchone()[0] == 0
    finally:
        conn.close()

    written = import_sector_membership_records(
        audit_id=audit_id,
        records=_records(),
        dry_run=False,
    )
    assert written["status"] == "ready"
    assert written["writes_performed"] is True
    assert written["write_result"]["written_count"] == 2


def test_sector_import_gate_blocks_failed_audit_without_writing(monkeypatch, tmp_path: Path):
    audit_id = _seed_gate_database(monkeypatch, tmp_path, audit_status="failed")

    result = import_sector_membership_records(
        audit_id=audit_id,
        records=_records(),
        dry_run=False,
    )

    assert result["status"] == "blocked"
    assert result["reason_codes"] == ["audit_not_passed"]
    assert result["writes_performed"] is False

    conn = get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM sector_membership_v2").fetchone()[0] == 0
    finally:
        conn.close()


def test_sector_import_validation_api_returns_blocked_report():
    client = TestClient(app)
    response = client.post(
        "/api/v2/universe/sectors/memberships/validate-import",
        json={"audit_id": "missing-audit", "records": []},
    )

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "blocked"
    assert response.json()["data"]["reason_codes"] == ["audit_not_found"]
