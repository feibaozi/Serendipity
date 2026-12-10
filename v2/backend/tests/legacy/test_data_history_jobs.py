from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

from app.data_history import jobs
from app.api import data_history
from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app
from app.themes.opportunities import get_chain_opportunity_snapshot_quality


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "jobs.db")


def test_stock_daily_job_records_partial_results(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    def fake_get_stock_daily(*, symbol, start_date=None, end_date=None, limit=500, prefer_history=True):
        if symbol == "000002":
            return {"ok": False, "data": None, "error": "source unavailable"}
        return {
            "ok": True,
            "data": {
                "records": [{"stock_code": symbol, "trade_date": "2026-08-01", "close": 10}],
                "source": {"source_id": "fake/source"},
                "quality_flags": [],
            },
            "error": None,
        }

    monkeypatch.setattr(jobs, "get_stock_daily", fake_get_stock_daily)
    job = jobs.create_stock_daily_job(symbols=["000001", "000002"], per_stock_limit=10)
    jobs.execute_stock_daily_job(job["job_id"])
    result = jobs.get_stock_daily_job(job["job_id"])

    assert result is not None
    assert result["status"] == "partial"
    assert result["summary"]["success_count"] == 1
    assert result["summary"]["failed_count"] == 1
    assert result["summary"]["rows_written"] == 1
    assert result["total_count"] == 2
    assert result["processed_count"] == 2
    assert result["failed_count"] == 1
    assert result["summary"]["attempts_total"] == 3


def test_stock_daily_job_api_payload_can_be_created(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    job = jobs.create_stock_daily_job(symbols=["300750"], start_date="20260801", end_date="20260802")
    assert job["status"] == "queued"
    assert job["symbols"] == ["300750"]
    assert job["start_date"] == "20260801"


def test_stock_daily_job_recovers_orphaned_running_job(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    job = jobs.create_stock_daily_job(symbols=["300750"])
    old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE historical_data_job_v2
            SET status='running', started_at=?, summary_json=?
            WHERE job_id=?
            """,
            (old, '{"progress_updated_at":"' + old + '"}', job["job_id"]),
        )
        conn.commit()
    finally:
        conn.close()

    assert jobs.recover_stale_stock_daily_jobs() == 1
    recovered = jobs.get_stock_daily_job(job["job_id"])
    assert recovered is not None
    assert recovered["status"] == "failed"
    assert recovered["error_message"].startswith("stale_job_recovered:")
    assert recovered["summary"]["stale_recovery"]["reason"] == "no_progress_heartbeat"


def test_stock_daily_job_api_endpoint(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr("app.api.data_history.execute_stock_daily_job", lambda job_id: None)
    response = TestClient(app).post(
        "/api/v2/history/jobs/stock-daily",
        json={"symbols": ["300750"], "per_stock_limit": 10},
    )

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "queued"
    assert response.json()["data"]["symbols"] == ["300750"]


def test_stock_daily_job_discovers_and_persists_stock_universe(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    monkeypatch.setattr(
        jobs,
        "get_stock_basic",
        lambda limit=5000, prefer_history=False: {
            "ok": True,
            "data": {
                "records": [{"stock_code": "000001", "name": "One"}, {"stock_code": "600519", "name": "Two"}],
                "source": {"source_id": "fake/basic"},
                "quality_flags": [],
            },
            "error": None,
        },
    )
    monkeypatch.setattr(
        jobs,
        "get_stock_daily",
        lambda *, symbol, start_date=None, end_date=None, limit=500, prefer_history=False: {
            "ok": True,
            "data": {
                "records": [{"stock_code": symbol, "trade_date": "2026-08-01", "close": 10}],
                "source": {"source_id": "fake/daily"},
                "quality_flags": [],
            },
            "error": None,
        },
    )
    job = jobs.create_stock_daily_job(per_stock_limit=10)
    jobs.execute_stock_daily_job(job["job_id"])
    result = jobs.get_stock_daily_job(job["job_id"])

    from app.data_history.stock_basic import list_stock_basic_records
    basic_rows = list_stock_basic_records(limit=10)
    assert result is not None
    assert result["status"] == "succeeded"
    assert result["summary"]["requested_count"] == 2
    assert len(basic_rows) == 2


def test_stock_daily_job_api_rejects_implicit_full_market(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    response = TestClient(app).post("/api/v2/history/jobs/stock-daily", json={})

    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert "full_market=true" in response.json()["error"]


def test_stock_daily_job_retries_failed_symbols(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    state = {"fail": True}

    def fake_get_stock_daily(*, symbol, start_date=None, end_date=None, limit=500, prefer_history=False):
        if state["fail"]:
            return {"ok": False, "data": None, "error": "temporary source failure"}
        return {
            "ok": True,
            "data": {
                "records": [{"stock_code": symbol, "trade_date": "2026-08-01", "close": 10}],
                "source": {"source_id": "fake/daily"},
                "quality_flags": [],
            },
            "error": None,
        }

    monkeypatch.setattr(jobs, "get_stock_daily", fake_get_stock_daily)
    job = jobs.create_stock_daily_job(symbols=["000002"], max_retries=0)
    jobs.execute_stock_daily_job(job["job_id"])
    assert jobs.get_stock_daily_job(job["job_id"])["status"] == "failed"

    state["fail"] = False
    retry_job = jobs.retry_failed_stock_daily_job(job["job_id"])
    jobs.execute_stock_daily_job(retry_job["job_id"])
    result = jobs.get_stock_daily_job(retry_job["job_id"])

    assert retry_job["symbols"] == ["000002"]
    assert result["status"] == "succeeded"
    assert result["processed_count"] == 1


def test_existing_history_job_table_gets_progress_columns(monkeypatch, tmp_path):
    db_path = tmp_path / "jobs.db"
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: db_path)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE historical_data_job_v2 (
            job_id TEXT PRIMARY KEY, job_type TEXT NOT NULL, status TEXT NOT NULL,
            requested_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
            symbols_json TEXT NOT NULL DEFAULT '[]', start_date TEXT, end_date TEXT,
            per_stock_limit INTEGER NOT NULL DEFAULT 500, summary_json TEXT NOT NULL DEFAULT '{}',
            error_message TEXT
        )
        """
    )
    conn.commit()
    conn.close()

    job = jobs.create_stock_daily_job(symbols=["000001"], batch_size=3, max_retries=2)
    assert job["total_count"] == 1
    assert job["batch_size"] == 3
    assert job["max_retries"] == 2
    assert job["processed_count"] == 0


def test_history_quality_overview_and_job_history_api(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    jobs.create_stock_daily_job(symbols=["000001"], batch_size=5, max_retries=2)
    client = TestClient(app)

    job_history = client.get("/api/v2/history/jobs/stock-daily?limit=10")
    overview = client.get("/api/v2/history/quality/overview")

    assert job_history.status_code == 200
    assert job_history.json()["data"]["count"] == 1
    assert job_history.json()["data"]["jobs"][0]["total_count"] == 1
    assert overview.status_code == 200
    payload = overview.json()["data"]
    assert "coverage_matrix" in payload
    assert "stock_basic_v2" in payload["tables"]
    assert payload["jobs"]["stock_daily_update"]["latest"] is not None
    assert payload["summary"]["coverage_ready"] is False
    assert payload["summary"]["calendar_status"] == "pending"
    stock_daily = payload["tables"]["stock_daily_v2"]
    assert stock_daily["table_key"] == "stock_daily_v2"
    assert stock_daily["coverage_dimension"] == "trade_date"
    assert "latest_business_date" in stock_daily
    assert stock_daily["coverage_status"] == "pending_calendar"
    assert len(payload["quality_domains"]) == 17
    assert any(item["domain_id"] == "trade_calendar" for item in payload["quality_domains"])
    assert any(item["domain_id"] == "market_moneyflow" for item in payload["quality_domains"])
    assert any(item["domain_id"] == "theme_stage" for item in payload["quality_domains"])
    assert any(item["domain_id"] == "chain_opportunity" for item in payload["quality_domains"])
    core_domain = next(item for item in payload["quality_domains"] if item["domain_id"] == "core_universe")
    assert core_domain["business_date_label"] == "最新开市日"
    assert core_domain["rule_note"]
    assert "observed_range" in core_domain
    assert "source_details" in core_domain
    assert core_domain["action_priority"] == "P0"
    assert core_domain["data_layer"] == "derived_materialization"
    assert core_domain["impact_scope"]
    assert core_domain["recommended_action"]
    assert isinstance(core_domain["repairable"], bool)
    stock_master_domain = next(item for item in payload["quality_domains"] if item["domain_id"] == "stock_master")
    assert stock_master_domain["business_date_label"] == "上市范围"
    industry_mapping_domain = next(item for item in payload["quality_domains"] if item["domain_id"] == "industry_mapping")
    assert industry_mapping_domain["action_priority"] == "P1"
    assert industry_mapping_domain["recommended_action"] == "refresh_industry_membership"
    universe_history_domain = next(item for item in payload["quality_domains"] if item["domain_id"] == "universe_history")
    assert universe_history_domain["action_priority"] == "P0"
    assert universe_history_domain["recommended_action"] == "create_universe_backfill_job"
    assert "quality_domain_status_counts" in payload["summary"]
    assert "quality_domain_action_priority_counts" in payload["summary"]
    assert "quality_domain_data_layer_counts" in payload["summary"]
    assert sum(payload["summary"]["quality_domain_data_layer_counts"].values()) == 17
    assert "quality_domain_recommended_action_counts" in payload["summary"]
    assert "quality_domain_repairable_count" in payload["summary"]
    assert "quality_domain_manual_review_count" in payload["summary"]
    assert "core_universe_strict_ready" in payload["summary"]
    assert "all_quality_domains_status" in payload["summary"]
    financial_coverage = payload["financial_coverage"]
    assert financial_coverage["effective_coverage_pct"] is None
    assert financial_coverage["raw_coverage_pct"] is None
    assert financial_coverage["confirmed_exception_cell_count"] == 0
    assert financial_coverage["unresolved_gap_count"] == 0


def test_history_quality_overview_anchors_core_universe_to_official_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    init_db()
    captured = {}

    monkeypatch.setattr(
        data_history,
        "get_official_history_scope",
        lambda: {
            "market": "CN_A_SHARE",
            "start_date": "2024-09-02",
            "end_date": "2026-09-07",
            "calendar_available": True,
            "calendar_status": "ready",
            "expected_date_count": 488,
        },
    )
    monkeypatch.setattr(
        data_history,
        "get_trade_calendar_quality",
        lambda: {
            "calendar_status": "ready",
            "row_count": 492,
            "open_date_count": 492,
            "source_count": 1,
            "min_trade_date": "2024-09-02",
            "max_trade_date": "2026-09-11",
            "sources": [],
        },
    )

    def fake_daily_quality(*, as_of_date=None, market=None):
        captured["as_of_date"] = as_of_date
        captured["market"] = market
        return {
            "strict_ready": True,
            "as_of_date": as_of_date,
            "stock_master_count": 1,
            "history_state": {"row_count": 1, "coverage_pct": 100, "latest_fetched_at": None},
            "daily_price": {"stock_count": 1, "coverage_pct": 100, "missing_close_count": 0, "latest_fetched_at": None},
            "universe_snapshot": {"snapshot_id": "uv2-test"},
            "blocking_reasons": [],
        }

    monkeypatch.setattr(data_history, "get_daily_update_quality", fake_daily_quality)
    payload = data_history.history_quality_overview().data

    assert captured == {"as_of_date": "2026-09-07", "market": "A_SHARE"}
    assert payload["summary"]["calendar_latest_date"] == "2026-09-07"
    assert payload["summary"]["calendar_observed_latest_date"] == "2026-09-11"
    core_domain = next(item for item in payload["quality_domains"] if item["domain_id"] == "core_universe")
    assert core_domain["status"] == "passed"


def test_core_universe_quality_repair_uses_official_end_date(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}

    monkeypatch.setattr(
        data_history,
        "_official_quality_date_range",
        lambda: ("2024-09-02", "2026-09-07"),
    )
    monkeypatch.setattr(
        "app.scheduler.runs.list_pipeline_runs",
        lambda limit=100: [],
    )

    def fake_create_daily_run(**kwargs):
        captured.update(kwargs)
        return {"run_id": "run-core-quality-repair"}

    monkeypatch.setattr("app.scheduler.runs.create_daily_run", fake_create_daily_run)

    response = data_history.repair_history_quality_gap(
        data_history.QualityGapRepairRequest(table_key="market_universe_daily"),
        BackgroundTasks(),
    )

    assert response.ok is True
    assert captured["start_date"] == "2026-09-07"
    assert captured["end_date"] == "2026-09-07"
    assert captured["universe_as_of_date"] == "2026-09-07"
    assert captured["universe_daily_dry_run"] is False
    assert captured["universe_scan_start_date"] == "2026-09-07"
    assert captured["universe_scan_end_date"] == "2026-09-07"
    assert captured["universe_scan_scope"] == "target_day"


def test_chain_opportunity_quality_reports_mapping_coverage(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO chain_opportunity_snapshot_v2
            (snapshot_id, domain_id, node_id, node_name, score_version, snapshot_date,
             as_of, total_score, quality_status, score_json, created_at, updated_at)
            VALUES ('chain-quality-1', 'demo', 'node-a', 'Node A', 'chain_v1',
                    '2026-08-20', '2026-08-20T00:00:00+08:00', 60, 'partial',
                    '{"a_share_tickers": ["000001.SZ"]}',
                    '2026-08-20T00:00:00+08:00', '2026-08-20T00:00:00+08:00')
            """
        )
        conn.execute(
            """
            INSERT INTO chain_opportunity_snapshot_v2
            (snapshot_id, domain_id, node_id, node_name, score_version, snapshot_date,
             as_of, total_score, quality_status, score_json, created_at, updated_at)
            VALUES ('chain-quality-2', 'demo', 'node-a', 'Node A', 'chain_v1',
                    '2026-08-21', '2026-08-21T00:00:00+08:00', 61, 'partial',
                    '{"factors": []}',
                    '2026-08-21T00:00:00+08:00', '2026-08-21T00:00:00+08:00')
            """
        )
        conn.commit()
    finally:
        conn.close()

    quality = get_chain_opportunity_snapshot_quality()
    assert quality["row_count"] == 2
    assert quality["mapping_present_count"] == 1
    assert quality["mapping_missing_count"] == 1
    assert quality["mapping_coverage_pct"] == 50.0
    assert quality["latest_mapping_row_count"] == 1
    assert quality["latest_mapping_coverage_pct"] == 0.0
    assert quality["latest_mapping_quality_status"] == "missing"
