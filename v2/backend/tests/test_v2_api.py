from fastapi.testclient import TestClient

from app.data_sources.audit import run_audit
from app.data_sources.models import AuditCategory
from app.data_sources.probes import placeholder_probe
from app.main import app


def test_health_check():
    client = TestClient(app)
    response = client.get("/api/v2/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["service"] == "serendipity-v2-api"


def test_historical_research_event_preview_uses_formal_materialized_replay(monkeypatch):
    calls: list[str] = []

    def materialized(**kwargs):
        calls.append("materialized")
        return {
            "status": "succeeded",
            "source_mode": "formal_materialized_snapshots",
            "formal_materialization_confirmed": True,
            "strict_ready": True,
            "domain_id": kwargs["domain_id"],
            "universe_snapshot_id": kwargs["universe_snapshot_id"],
            "theme_series": [],
            "version_contract": {},
        }

    monkeypatch.setattr("app.api.scheduler.replay_historical_materialized_analysis", materialized)
    monkeypatch.setattr(
        "app.api.scheduler.build_historical_research_event_linkage",
        lambda replay, **kwargs: {
            "status": replay["status"],
            "source_mode": replay["source_mode"],
            "formal_materialization_confirmed": replay["formal_materialization_confirmed"],
            "blocking_reasons": [],
            "events": [],
            "event_count": 0,
            "writes_performed": False,
            "future_data_used": False,
            "strict_ready": True,
            "version_contract": {},
        },
    )

    response = TestClient(app).get(
        "/api/v2/scheduler/historical-replay/research-event-preview"
        "?start_date=2026-08-11&end_date=2026-08-11&domain_id=demo"
        "&universe_snapshot_id=scope-1&mode=strict"
    )

    assert response.status_code == 200
    assert response.json()["data"]["source_mode"] == "formal_materialized_snapshots"
    assert calls == ["materialized"]


def test_historical_analysis_materialization_readiness_endpoint(monkeypatch):
    monkeypatch.setattr(
        "app.api.scheduler.inspect_historical_analysis_readiness",
        lambda **kwargs: {
            "status": "passed",
            "strict_ready": True,
            "covered_date_count": 1,
            "blocking_reasons": [],
        },
    )

    response = TestClient(app).get(
        "/api/v2/scheduler/historical-replay/analysis-materialization-readiness"
        "?start_date=2026-08-11&end_date=2026-08-11&domain_id=demo&universe_snapshot_id=scope-1"
    )

    assert response.status_code == 200
    assert response.json()["data"]["strict_ready"] is True


def test_historical_theme_v2_readiness_endpoint(monkeypatch):
    monkeypatch.setattr(
        "app.api.scheduler.inspect_historical_theme_v2_readiness",
        lambda **kwargs: {
            "readiness_version": "historical_theme_score_v2_readiness_v1",
            "trade_date": kwargs["trade_date"],
            "domain_id": kwargs["domain_id"],
            "universe_snapshot_id": kwargs["universe_snapshot_id"],
            "status": "strict_ready",
            "strict_ready": True,
            "blocking_reasons": [],
            "layers": [],
            "writes_performed": False,
            "future_data_used": False,
            "score_versions": {"mainline": "theme_mainline_dynamic_v2"},
            "rules": {},
        },
    )
    client = TestClient(app)
    response = client.get(
        "/api/v2/scheduler/historical-replay/theme-score-v2-readiness"
        "?trade_date=2026-08-04&domain_id=demo&universe_snapshot_id=scope-1"
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["readiness_version"] == "historical_theme_score_v2_readiness_v1"
    assert payload["data"]["score_versions"]["mainline"] == "theme_mainline_dynamic_v2"


def test_historical_theme_v2_input_refill_endpoint(monkeypatch):
    monkeypatch.setattr(
        "app.api.scheduler.create_historical_theme_v2_daily_refill_job",
        lambda **kwargs: {
            "created": True,
            "idempotency_key": "key-1",
            "job": {"job_id": "daily-job-1", "status": "queued"},
            "selection": {"stock_count": 2, "missing_date_count": 3},
        },
    )
    client = TestClient(app)
    response = client.post(
        "/api/v2/scheduler/historical-replay/theme-score-v2-input-refill",
        json={
            "trade_date": "2026-08-04",
            "domain_id": "demo",
            "universe_snapshot_id": "scope-1",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["job"]["job_id"] == "daily-job-1"


def test_historical_theme_v2_financial_refill_endpoint(monkeypatch):
    monkeypatch.setattr(
        "app.api.scheduler.create_historical_theme_v2_financial_refill_job",
        lambda **kwargs: {
            "created": True,
            "idempotency_key": "financial-key-1",
            "job": {"job_id": "financial-job-1", "status": "queued"},
            "selection": {"stock_count": 2, "report_period_count": 2},
        },
    )
    client = TestClient(app)
    response = client.post(
        "/api/v2/scheduler/historical-replay/theme-score-v2-financial-refill",
        json={
            "trade_date": "2026-08-14",
            "domain_id": "demo",
            "universe_snapshot_id": "scope-1",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["job"]["job_id"] == "financial-job-1"
    assert payload["data"]["selection"]["report_period_count"] == 2


def test_historical_theme_v2_materialization_endpoint(monkeypatch):
    monkeypatch.setattr(
        "app.api.scheduler.materialize_historical_theme_v2_scores",
        lambda **kwargs: {
            "status": "succeeded",
            "trade_date": kwargs["trade_date"],
            "domain_id": kwargs["domain_id"],
            "universe_snapshot_id": kwargs["universe_snapshot_id"],
            "writes_performed": True,
            "future_data_used": False,
            "blocking_reasons": [],
            "result_count": 12,
            "written_count": 12,
            "partial_count": 0,
            "failed_count": 0,
            "results": [],
        },
    )
    client = TestClient(app)
    response = client.post(
        "/api/v2/scheduler/historical-replay/theme-score-v2-materialize",
        json={
            "trade_date": "2026-08-14",
            "domain_id": "minor_metals_all",
            "universe_snapshot_id": "scope-1",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["written_count"] == 12
    assert payload["data"]["future_data_used"] is False


def test_historical_theme_v2_batch_endpoint(monkeypatch, tmp_path):
    monkeypatch.setattr("app.api.scheduler.create_daily_run", lambda **kwargs: {
        "run_id": "batch-run-1",
        "status": "queued",
        "config": {
            "profile": kwargs["profile"],
            "start_date": kwargs["start_date"],
            "end_date": kwargs["end_date"],
        },
    })
    monkeypatch.setattr("app.api.scheduler.execute_daily_run", lambda run_id: None)
    client = TestClient(app)
    response = client.post(
        "/api/v2/scheduler/historical-replay/theme-score-v2-batch",
        json={
            "start_date": "2026-08-03",
            "end_date": "2026-08-14",
            "domain_id": "minor_metals_all",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["run_id"] == "batch-run-1"
    assert payload["data"]["config"]["profile"] == "historical_theme_v2_batch"


def test_historical_analysis_materialization_batch_endpoint(monkeypatch):
    monkeypatch.setattr("app.api.scheduler.create_daily_run", lambda **kwargs: {
        "run_id": "analysis-batch-run-1",
        "status": "queued",
        "config": {
            "profile": kwargs["profile"],
            "start_date": kwargs["start_date"],
            "end_date": kwargs["end_date"],
        },
    })
    monkeypatch.setattr("app.api.scheduler.execute_daily_run", lambda run_id: None)
    client = TestClient(app)
    response = client.post(
        "/api/v2/scheduler/historical-replay/analysis-materialization-batch",
        json={
            "start_date": "2026-08-11",
            "end_date": "2026-08-14",
            "domain_id": "ai_hardware",
            "universe_snapshot_id": "scope-1",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["run_id"] == "analysis-batch-run-1"
    assert payload["data"]["config"]["profile"] == "historical_analysis_materialization_batch"


def test_favicon_endpoint():
    client = TestClient(app)
    response = client.get("/favicon.ico")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in response.text


def test_data_source_audit_run_endpoint(monkeypatch, tmp_path):
    def fake_run_audit(mode="fast"):
        return run_audit(categories=[AuditCategory.stock_daily], probe_fn=placeholder_probe, mode=mode)

    monkeypatch.setattr("app.api.data_sources.run_audit", fake_run_audit)
    monkeypatch.setattr("app.api.data_sources.persist_audit_run", lambda result: None)
    monkeypatch.setattr("app.api.data_sources.write_audit_artifacts", lambda result: tmp_path)
    monkeypatch.setattr("app.api.data_sources.recommended_config_with_recent_success", lambda result: {})
    client = TestClient(app)
    response = client.post("/api/v2/data-sources/audit/run?mode=fast")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["status"] == "skipped"
    assert payload["summary"]["item_count"] == 1
    assert payload["mode"] == "fast"


def test_data_source_audit_job_endpoints(monkeypatch):
    created_jobs = {}

    def fake_create_audit_job(mode):
        job = {
            "job_id": "job-1",
            "mode": mode,
            "status": "queued",
            "requested_at": "2026-08-01T00:00:00",
            "started_at": None,
            "finished_at": None,
            "run_id": None,
            "output_dir": None,
            "summary": {},
            "error_message": None,
        }
        created_jobs[job["job_id"]] = job
        return job

    def fake_execute_audit_job(job_id, mode):
        created_jobs[job_id] = {
            **created_jobs[job_id],
            "status": "succeeded",
            "started_at": "2026-08-01T00:00:01",
            "finished_at": "2026-08-01T00:00:02",
            "run_id": "run-1",
            "summary": {"mode": mode, "item_count": 1},
        }

    monkeypatch.setattr("app.api.data_sources.create_audit_job", fake_create_audit_job)
    monkeypatch.setattr("app.api.data_sources.execute_audit_job", fake_execute_audit_job)
    monkeypatch.setattr("app.api.data_sources.get_latest_audit_job", lambda: created_jobs.get("job-1"))
    monkeypatch.setattr("app.api.data_sources.get_audit_job", lambda job_id: created_jobs.get(job_id))

    client = TestClient(app)
    response = client.post("/api/v2/data-sources/audit/jobs?mode=fast")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["job_id"] == "job-1"

    latest = client.get("/api/v2/data-sources/audit/jobs/latest").json()
    assert latest["data"]["status"] == "succeeded"
    assert latest["data"]["summary"]["mode"] == "fast"

    detail = client.get("/api/v2/data-sources/audit/jobs/job-1").json()
    assert detail["data"]["run_id"] == "run-1"


def test_data_source_audit_job_not_found(monkeypatch):
    monkeypatch.setattr("app.api.data_sources.get_audit_job", lambda job_id: None)
    client = TestClient(app)
    response = client.get("/api/v2/data-sources/audit/jobs/missing")
    assert response.status_code == 404
