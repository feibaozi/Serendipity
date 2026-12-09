from __future__ import annotations

import pandas as pd


def test_bulk_membership_job_dry_run_persists_progress_without_fact_writes(monkeypatch, tmp_path):
    import app.db.connection as connection
    import app.market_universe.sector_membership_bulk as bulk

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "bulk.db")
    monkeypatch.setattr(
        bulk,
        "list_sector_registry",
        lambda **kwargs: [
            {"sector_type": "concept", "sector_code": "885800.TI", "canonical_name": "Concept A"}
        ],
    )
    monkeypatch.setattr(
        bulk,
        "query_tushare_df",
        lambda *args, **kwargs: pd.DataFrame(
            [{"con_code": "000001.SZ", "con_name": "Ping An Bank"}]
        ),
    )
    monkeypatch.setattr(
        bulk,
        "_stock_master_codes",
        lambda codes: set(codes),
    )
    writes: list[list[dict]] = []
    monkeypatch.setattr(bulk, "upsert_sector_membership_records", lambda records, **kwargs: writes.append(records))

    job = bulk.create_sector_membership_bulk_job(
        as_of_date="20260828",
        sector_types=["concept"],
        batch_size=1,
        confirm_write=False,
    )
    result = bulk.execute_sector_membership_bulk_job(job["job_id"])

    assert result["status"] == "succeeded"
    assert result["processed_sector_count"] == 1
    assert result["passed_sector_count"] == 1
    assert result["written_member_count"] == 0
    assert writes == []


def test_bulk_membership_job_can_start_from_catalog_offset(monkeypatch, tmp_path):
    import app.db.connection as connection
    import app.market_universe.sector_membership_bulk as bulk

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "bulk-offset.db")
    monkeypatch.setattr(
        bulk,
        "list_sector_registry",
        lambda **kwargs: [
            {"sector_type": "industry", "sector_code": "700301.TI", "canonical_name": "Industry A"},
            {"sector_type": "industry", "sector_code": "700302.TI", "canonical_name": "Industry B"},
            {"sector_type": "industry", "sector_code": "700303.TI", "canonical_name": "Industry C"},
        ],
    )

    job = bulk.create_sector_membership_bulk_job(
        as_of_date="20260828",
        sector_types=["industry"],
        sector_offset=1,
        sector_limit=1,
        batch_size=1,
    )

    assert job["total_sector_count"] == 1
    assert job["summary"]["sector_offset"] == 1


def test_bulk_membership_job_confirm_write_calls_idempotent_fact_writer(monkeypatch, tmp_path):
    import app.db.connection as connection
    import app.market_universe.sector_membership_bulk as bulk

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "bulk-write.db")
    monkeypatch.setattr(
        bulk,
        "list_sector_registry",
        lambda **kwargs: [
            {"sector_type": "industry", "sector_code": "700301.TI", "canonical_name": "Industry A"}
        ],
    )
    monkeypatch.setattr(
        bulk,
        "query_tushare_df",
        lambda *args, **kwargs: pd.DataFrame(
            [
                {"con_code": f"{index:06d}.SZ", "con_name": f"Stock {index}"}
                for index in range(1, 51)
            ]
            + [{"con_code": "999999.SZ", "con_name": "Unknown Stock"}]
        ),
    )
    monkeypatch.setattr(bulk, "_stock_master_codes", lambda codes: {f"{index:06d}" for index in range(1, 51)})
    captured: list[dict] = []

    def fake_write(records, **kwargs):
        captured.append({"records": records, "kwargs": kwargs})
        return {"written_count": len(records)}

    monkeypatch.setattr(bulk, "upsert_sector_membership_records", fake_write)

    job = bulk.create_sector_membership_bulk_job(
        as_of_date="2026-08-28",
        sector_types=["industry"],
        batch_size=1,
        confirm_write=True,
    )
    result = bulk.execute_sector_membership_bulk_job(job["job_id"])

    assert result["status"] == "succeeded"
    assert result["written_member_count"] == 50
    assert captured[0]["records"][0]["sector_code"] == "700301.TI"
    assert len(captured[0]["records"]) == 50
    assert all(record["stock_code"] != "999999" for record in captured[0]["records"])
    assert captured[0]["kwargs"]["source_id"] == "tushare/ths_member"


def test_bulk_membership_items_are_readable_after_execution(monkeypatch, tmp_path):
    import app.db.connection as connection
    import app.market_universe.sector_membership_bulk as bulk

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "bulk-items.db")
    monkeypatch.setattr(
        bulk,
        "list_sector_registry",
        lambda **kwargs: [
            {"sector_type": "concept", "sector_code": "885800.TI", "canonical_name": "Concept A"}
        ],
    )
    monkeypatch.setattr(
        bulk,
        "query_tushare_df",
        lambda *args, **kwargs: pd.DataFrame([{"con_code": "000001.SZ", "con_name": "Ping An Bank"}]),
    )
    monkeypatch.setattr(bulk, "_stock_master_codes", lambda codes: set(codes))

    job = bulk.create_sector_membership_bulk_job(
        as_of_date="20260828",
        sector_types=["concept"],
        batch_size=1,
    )
    bulk.execute_sector_membership_bulk_job(job["job_id"])
    items = bulk.list_sector_membership_bulk_items(job["job_id"])

    assert len(items) == 1
    assert items[0]["status"] == "passed"
    assert items[0]["sample"][0]["con_code"] == "000001.SZ"


def test_bulk_membership_marks_empty_source_as_source_no_observation(monkeypatch, tmp_path):
    import app.db.connection as connection
    import app.market_universe.sector_membership_bulk as bulk

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "bulk-empty.db")
    monkeypatch.setattr(
        bulk,
        "list_sector_registry",
        lambda **kwargs: [
            {"sector_type": "industry", "sector_code": "884253.TI", "canonical_name": "示例行业"}
        ],
    )
    monkeypatch.setattr(bulk, "query_tushare_df", lambda *args, **kwargs: pd.DataFrame())

    job = bulk.create_sector_membership_bulk_job(
        as_of_date="2026-08-28",
        sector_types=["industry"],
        batch_size=1,
    )
    result = bulk.execute_sector_membership_bulk_job(job["job_id"])
    items = bulk.list_sector_membership_bulk_items(job["job_id"])

    assert result["status"] == "partial"
    assert result["failed_sector_count"] == 0
    assert result["summary"]["source_no_observation_sector_count"] == 1
    assert items[0]["status"] == "source_no_observation"


def test_bulk_membership_items_api_exposes_item_evidence(monkeypatch):
    import app.api.market_universe as market_universe_api
    from app.main import app

    monkeypatch.setattr(
        market_universe_api,
        "get_sector_membership_bulk_job",
        lambda job_id: {"job_id": job_id},
    )
    monkeypatch.setattr(
        market_universe_api,
        "list_sector_membership_bulk_items",
        lambda job_id, *, limit, status: [{"job_id": job_id, "status": status or "passed"}],
    )

    from fastapi.testclient import TestClient

    response = TestClient(app).get(
        "/api/v2/universe/sectors/membership-bulk/jobs/job-1/items?status=failed"
    )

    assert response.status_code == 200
    assert response.json()["data"]["items"][0]["status"] == "failed"
