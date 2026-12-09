from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.main import app
from app.market_universe import daily_quality_scan


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "daily-quality-scan.db")


def _seed_open_dates() -> None:
    upsert_trade_calendar_records(
        [
            {"trade_date": "20260805", "is_open": 1},
            {"trade_date": "20260806", "is_open": 1},
            {"trade_date": "20260807", "is_open": 1},
        ],
        source_id="fake/trade_cal",
        quality_status="passed",
    )


def test_quality_scan_classifies_partial_and_retryable_dates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_dates()
    reports = {
        "2026-08-05": {
            "as_of_date": "2026-08-05",
            "strict_ready": True,
            "quality_status": "passed",
            "blocking_reasons": [],
            "history_state": {},
            "daily_price": {},
            "universe_snapshot": {"snapshot_id": "snapshot-5"},
        },
        "2026-08-06": {
            "as_of_date": "2026-08-06",
            "strict_ready": False,
            "quality_status": "partial",
            "blocking_reasons": ["daily_price_missing"],
            "history_state": {},
            "daily_price": {},
            "universe_snapshot": None,
        },
        "2026-08-07": {
            "as_of_date": "2026-08-07",
            "strict_ready": False,
            "quality_status": "partial",
            "blocking_reasons": ["daily_price_missing"],
            "history_state": {},
            "daily_price": {},
            "universe_snapshot": None,
        },
    }
    monkeypatch.setattr(
        daily_quality_scan,
        "get_daily_update_quality",
        lambda *, as_of_date, market: reports[as_of_date],
    )

    job = daily_quality_scan.create_daily_quality_scan_job(
        start_date="2026-08-05",
        end_date="2026-08-07",
        max_dates=3,
    )
    result = daily_quality_scan.execute_daily_quality_scan_job(job["job_id"])

    assert result is not None
    assert result["status"] == "succeeded"
    assert result["passed_date_count"] == 1
    assert result["partial_date_count"] == 0
    assert result["missing_date_count"] == 2
    assert result["retryable_date_count"] == 2
    assert result["summary"]["retryable_dates"] == ["2026-08-06", "2026-08-07"]
    action_summary = result["summary"]["action_summary"]
    assert action_summary["version"] == 1
    assert action_summary["attention_date_count"] == 2
    assert action_summary["retryable_date_count"] == 2
    assert action_summary["manual_review_date_count"] == 0
    assert action_summary["reason_counts"] == {"daily_price_missing": 2}
    assert [item["next_action"] for item in action_summary["attention_dates"]] == [
        "create_audit_retry",
        "create_audit_retry",
    ]

    retry_result = daily_quality_scan.create_retry_jobs_from_daily_quality_scan(
        job["job_id"],
        dry_run=True,
    )
    assert len(retry_result["retry_jobs_created"]) == 2
    assert [job["as_of_date"] for job in retry_result["retry_jobs_created"]] == [
        "2026-08-06",
        "2026-08-07",
    ]


def test_quality_scan_action_summary_separates_manual_review(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    summary = {
        "date_results": [
            {
                "as_of_date": "2026-08-05",
                "quality_status": "partial",
                "retryable": False,
                "retryable_reasons": [],
                "blocking_reasons": ["history_state_not_strict", "source_permission_missing"],
            },
            {
                "as_of_date": "2026-08-06",
                "quality_status": "missing",
                "retryable": True,
                "retryable_reasons": ["daily_price_missing"],
                "blocking_reasons": ["daily_price_missing"],
            },
            {"as_of_date": "2026-08-07", "quality_status": "passed"},
        ]
    }

    action_summary = daily_quality_scan.build_quality_scan_action_summary(summary)

    assert action_summary["attention_date_count"] == 2
    assert action_summary["retryable_date_count"] == 1
    assert action_summary["manual_review_date_count"] == 1
    assert action_summary["reason_counts"] == {
        "daily_price_missing": 1,
        "history_state_not_strict": 1,
        "source_permission_missing": 1,
    }
    assert action_summary["next_actions"] == [
        "create_audit_retry",
        "manual_review_source_gap",
        "inspect_date_evidence",
    ]


def test_quality_scan_api_creates_lists_and_retries(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return {"job_id": "scan-api-job", "status": "queued"}

    monkeypatch.setattr("app.api.market_universe.create_daily_quality_scan_job", fake_create)
    monkeypatch.setattr("app.api.market_universe.execute_daily_quality_scan_job", lambda _: None)
    monkeypatch.setattr(
        "app.api.market_universe.list_daily_quality_scan_jobs",
        lambda limit: [{"job_id": "scan-api-job", "status": "succeeded"}],
    )
    client = TestClient(app)

    response = client.post(
        "/api/v2/universe/daily-update/quality-scans",
        json={"start_date": "2026-08-05", "end_date": "2026-08-07", "max_dates": 3},
    )
    assert response.status_code == 200
    assert response.json()["data"]["job_id"] == "scan-api-job"
    assert captured["max_dates"] == 3

    listed = client.get("/api/v2/universe/daily-update/quality-scans?limit=5")
    assert listed.status_code == 200
    assert listed.json()["data"]["count"] == 1


def test_quality_scan_rejects_duplicate_active_scan_and_recovers_orphan(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_dates()
    first = daily_quality_scan.create_daily_quality_scan_job(
        start_date="2026-08-07",
        end_date="2026-08-07",
        max_dates=1,
    )
    try:
        daily_quality_scan.create_daily_quality_scan_job(
            start_date="2026-08-07",
            end_date="2026-08-07",
            max_dates=1,
        )
    except ValueError as exc:
        assert "another daily quality scan is active" in str(exc).lower()
    else:
        raise AssertionError("an active quality scan should block duplicate creation")

    conn = connection.get_conn()
    try:
        conn.execute(
            "UPDATE market_universe_daily_quality_scan_job_v2 SET requested_at=? WHERE job_id=?",
            ("2020-01-01T00:00:00+00:00", first["job_id"]),
        )
        conn.commit()
    finally:
        conn.close()

    rows = daily_quality_scan.list_daily_quality_scan_jobs()
    recovered = next(item for item in rows if item["job_id"] == first["job_id"])
    assert recovered["status"] == "failed"
    assert recovered["summary"]["recovery"]["reason"] == "stale_queued_job"


def test_quality_scan_retry_reuses_existing_active_date(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_dates()
    reports = {
        target: {
            "as_of_date": target,
            "strict_ready": False,
            "quality_status": "partial",
            "blocking_reasons": ["daily_price_missing"],
            "history_state": {},
            "daily_price": {},
            "universe_snapshot": None,
        }
        for target in ("2026-08-05", "2026-08-06")
    }
    monkeypatch.setattr(
        daily_quality_scan,
        "get_daily_update_quality",
        lambda *, as_of_date, market: reports[as_of_date],
    )
    scan = daily_quality_scan.create_daily_quality_scan_job(
        start_date="2026-08-05",
        end_date="2026-08-06",
        max_dates=2,
    )
    daily_quality_scan.execute_daily_quality_scan_job(scan["job_id"])
    active = daily_quality_scan.create_daily_update_job(as_of_date="2026-08-05")

    result = daily_quality_scan.create_retry_jobs_from_daily_quality_scan(
        scan["job_id"],
        dry_run=True,
        max_dates=2,
    )

    assert [job["as_of_date"] for job in result["retry_jobs_created"]] == [
        "2026-08-05",
        "2026-08-06",
    ]
    assert result["retry_jobs_created"][0]["job_id"] == active["job_id"]
    assert result["retry_reused_active_dates"] == ["2026-08-05"]


def test_quality_scan_retry_refreshes_original_scan(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_dates()
    state = {"ready": False}

    def quality_report(*, as_of_date, market):
        if state["ready"]:
            return {
                "as_of_date": as_of_date,
                "strict_ready": True,
                "quality_status": "passed",
                "blocking_reasons": [],
                "history_state": {},
                "daily_price": {},
                "universe_snapshot": {"snapshot_id": f"snapshot-{as_of_date}"},
            }
        return {
            "as_of_date": as_of_date,
            "strict_ready": False,
            "quality_status": "partial",
            "blocking_reasons": ["daily_price_missing"],
            "history_state": {},
            "daily_price": {},
            "universe_snapshot": None,
        }

    monkeypatch.setattr(daily_quality_scan, "get_daily_update_quality", quality_report)
    monkeypatch.setattr(
        daily_quality_scan,
        "create_daily_update_job",
        lambda *, as_of_date, market="A_SHARE", dry_run=True, allow_queue=True: {
            "job_id": f"retry-{as_of_date}",
            "as_of_date": as_of_date,
            "status": "queued",
        },
    )

    scan = daily_quality_scan.create_daily_quality_scan_job(
        start_date="2026-08-05",
        end_date="2026-08-07",
        max_dates=3,
    )
    initial = daily_quality_scan.execute_daily_quality_scan_job(scan["job_id"])
    assert initial is not None
    assert initial["missing_date_count"] == 3

    retry = daily_quality_scan.create_retry_jobs_from_daily_quality_scan(
        scan["job_id"],
        dry_run=False,
    )
    assert retry["summary"]["retry_execution"]["status"] == "queued"

    def finish_retry_jobs(jobs):
        assert len(jobs) == 3
        state["ready"] = True

    monkeypatch.setattr(daily_quality_scan, "execute_retry_jobs", finish_retry_jobs)
    refreshed = daily_quality_scan.execute_retry_jobs_and_refresh_scan(
        scan["job_id"],
        retry["retry_jobs_created"],
    )

    assert refreshed is not None
    assert refreshed["job_id"] == scan["job_id"]
    assert refreshed["passed_date_count"] == 3
    assert refreshed["partial_date_count"] == 0
    assert refreshed["missing_date_count"] == 0
    assert refreshed["retryable_date_count"] == 0
    assert refreshed["summary"]["retry_execution"]["status"] == "succeeded"
    assert refreshed["summary"]["retry_execution"]["refresh_applied"] is True
