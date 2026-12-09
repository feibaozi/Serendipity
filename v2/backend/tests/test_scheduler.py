from __future__ import annotations

from pathlib import Path
from datetime import date, timedelta

from fastapi.testclient import TestClient
import pytest

from app.data_history import jobs
from app.data_history.source_governance import SourceBaselineGateError
from app.db import connection
from app.api import scheduler as scheduler_api
from app.main import app
from app.scheduler import runs as scheduler_runs
from app.scheduler import rollout as scheduler_rollout
from app.scheduler.quality_contract import classify_source_attempts


@pytest.fixture(autouse=True)
def isolate_scheduler_database(monkeypatch, tmp_path):
    # Even read-oriented stage tests may call schema initialization indirectly.
    # A missing per-test override must never point them at the user's database.
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scheduler-default.db")


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scheduler.db")




def test_retired_catalyst_task_is_not_available():
    assert "catalyst_event_update" not in scheduler_runs.ALLOWED_TASKS
    assert not hasattr(scheduler_runs, "_run_catalyst_event_update")


def test_overseas_fact_update_requires_date_and_persists_explicit_result(monkeypatch):
    missing = scheduler_runs._run_overseas_fact_update({})
    assert missing["status"] == "blocked"
    assert missing["error_code"] == "overseas_fact_date_required"

    monkeypatch.setattr(
        scheduler_runs,
        "fetch_overseas_facts",
        lambda start_date, end_date: {
            "start_date": start_date,
            "end_date": end_date,
            "status": "partial",
            "source_results": [{"series_id": "GC", "status": "partial"}],
        },
    )
    monkeypatch.setattr(
        scheduler_runs,
        "persist_overseas_facts",
        lambda result: {"commodity_rows": 1, "macro_rows": 0, "coverage_rows": 1, "writes_performed": True},
    )
    result = scheduler_runs._run_overseas_fact_update({"start_date": "2026-09-01", "end_date": "2026-09-10"})
    assert result["status"] == "partial"
    assert result["start_date"] == "2026-09-01"
    assert result["end_date"] == "2026-09-10"
    assert "overseas_fact_update" in scheduler_runs.ALLOWED_TASKS

    target_result = scheduler_runs._run_overseas_fact_update({"universe_as_of_date": "2026-09-11"})
    assert target_result["start_date"] == "2026-09-11"
    assert target_result["end_date"] == "2026-09-11"


def test_overseas_fact_metrics_update_requires_date_and_calls_materializer(monkeypatch):
    missing = scheduler_runs._run_overseas_fact_metrics_update({})
    assert missing["status"] == "blocked"
    assert missing["error_code"] == "overseas_fact_metrics_date_required"

    monkeypatch.setattr(
        scheduler_runs,
        "materialize_overseas_fact_metrics",
        lambda start_date, end_date: {
            "status": "passed",
            "start_date": start_date,
            "end_date": end_date,
            "rows_written": 1,
        },
    )
    result = scheduler_runs._run_overseas_fact_metrics_update(
        {"start_date": "2026-09-01", "end_date": "2026-09-10"}
    )
    assert result["status"] == "passed"
    assert result["rows_written"] == 1
    assert "overseas_fact_metrics_update" in scheduler_runs.ALLOWED_TASKS


def test_overseas_fact_context_linkage_update_requires_date_and_calls_materializer(monkeypatch):
    missing = scheduler_runs._run_overseas_fact_context_linkage_update({})
    assert missing["status"] == "blocked"
    assert missing["error_code"] == "overseas_fact_context_date_required"

    monkeypatch.setattr(
        scheduler_runs,
        "materialize_overseas_fact_context_links",
        lambda start_date, end_date: {
            "status": "passed",
            "start_date": start_date,
            "end_date": end_date,
            "rows_written": 2,
        },
    )
    result = scheduler_runs._run_overseas_fact_context_linkage_update(
        {"start_date": "2026-09-01", "end_date": "2026-09-10"}
    )
    assert result["status"] == "passed"
    assert result["rows_written"] == 2
    assert "overseas_fact_context_linkage_update" in scheduler_runs.ALLOWED_TASKS


def test_pipeline_run_has_single_instance_guard(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first = scheduler_runs.create_daily_run(symbols=["000001"], task_names=["quality_summary"])
    assert first["status"] == "queued"

    try:
        scheduler_runs.create_daily_run(symbols=["000002"], task_names=["quality_summary"])
    except ValueError as exc:
        assert "active" in str(exc)
    else:
        raise AssertionError("second active pipeline run should be rejected")


def test_quality_repair_run_requires_recorded_action_and_preserves_target_date(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-10",
        universe_as_of_date="2026-09-10",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [
                    {
                        "action_id": "retry_news_for_target_date",
                        "retryable": True,
                    }
                ]
            }
        },
    )

    repair = scheduler_runs.create_quality_repair_run(
        source["run_id"],
        "retry_news_for_target_date",
    )

    assert repair["config"]["repair_of_run_id"] == source["run_id"]
    assert repair["config"]["repair_action_id"] == "retry_news_for_target_date"
    assert repair["config"]["end_date"] == "2026-09-10"
    assert repair["task_names"] == ["news_policy_update", "quality_summary"]

    try:
        scheduler_runs.create_quality_repair_run(source["run_id"], "retry_financial_symbols")
    except ValueError as exc:
        assert "not recorded" in str(exc)
    else:
        raise AssertionError("unrecorded repair action should be rejected")


def test_market_environment_update_uses_target_date_history_from_one_source(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    source_id = "derived/stock_daily_v2+limit_list_d"
    rows = [
        {
            "trade_date": f"2026-09-{10 - index:02d}",
            "source_id": source_id,
            "quality_status": "passed",
            "fetched_at": f"2026-09-{10 - index:02d}T18:00:00+08:00",
            "amount": 100 + index,
            "up_count": 3000,
            "down_count": 2000,
            "limit_up_count": 60,
            "limit_down_count": 10,
        }
        for index in range(7)
    ]
    rows.append({
        **rows[0],
        "source_id": "other/market-breadth",
        "fetched_at": "2026-09-10T19:00:00+08:00",
    })
    captured = {}
    monkeypatch.setattr(scheduler_runs, "list_market_breadth_records", lambda **kwargs: rows)
    monkeypatch.setattr(scheduler_runs, "_benchmark_context", lambda trade_date: (1.5, [1.5, 1.0, 0.5, -0.5, 0.0]))
    monkeypatch.setattr(
        scheduler_runs,
        "compute_market_environment_score",
        lambda selected, **kwargs: captured.update({"rows": selected, "benchmark": kwargs}) or {
            "quality_status": "passed",
            "missing_items": [],
            "data_warnings": [],
        },
    )
    monkeypatch.setattr(
        scheduler_runs,
        "persist_market_environment_score",
        lambda score: {
            "snapshot_id": "me-test",
            "trade_date": "2026-09-10",
            "quality_status": "passed",
            "regime_label": "可交易环境",
            "total_score": 60,
            "confidence": 100,
        },
    )

    result = scheduler_runs._run_market_environment_update({"end_date": "2026-09-10"})

    assert result["status"] == "succeeded"
    assert result["source_id"] == source_id
    assert result["history_count"] == 7
    assert {row["source_id"] for row in captured["rows"]} == {source_id}
    assert captured["rows"][0]["trade_date"] == "2026-09-10"
    assert captured["benchmark"] == {
        "index_return": 1.5,
        "index_history": [1.5, 1.0, 0.5, -0.5, 0.0],
    }


def test_market_environment_repair_runs_backfill_before_recompute(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-10",
        universe_as_of_date="2026-09-10",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [{
                    "action_id": "backfill_market_environment_inputs",
                    "retryable": True,
                }]
            }
        },
    )
    calendar_dates = [
        f"2026-08-{22 + index:02d}" if index < 9 else f"2026-09-{index - 8:02d}"
        for index in range(20)
    ]
    captured = {}
    monkeypatch.setattr(scheduler_runs, "get_open_trade_dates", lambda *_args, **_kwargs: calendar_dates)
    monkeypatch.setattr(
        scheduler_runs,
        "backfill_market_environment_from_stock_daily",
        lambda **kwargs: captured.update(kwargs) or {"status": "succeeded", "target_date_count": 20},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_environment_update",
        lambda config=None: {"status": "succeeded", "trade_date": config.get("end_date")},
    )
    monkeypatch.setattr(scheduler_runs, "_run_quality_summary", lambda: {})

    repair = scheduler_runs.create_quality_repair_run(
        source["run_id"],
        "backfill_market_environment_inputs",
    )
    scheduler_runs.execute_daily_run(repair["run_id"])
    result = scheduler_runs.get_pipeline_run(repair["run_id"])

    assert repair["task_names"] == [
        "market_environment_inputs_backfill",
        "market_environment_update",
        "quality_summary",
    ]
    assert captured == {
        "start_date": "2026-08-22",
        "end_date": "2026-09-10",
        "dry_run": False,
    }
    assert result["status"] == "succeeded"


def test_quality_repair_run_supports_market_universe_retry(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-10",
        universe_as_of_date="2026-09-10",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [
                    {
                        "action_id": "retry_market_universe",
                        "retryable": True,
                    }
                ]
            }
        },
    )

    repair = scheduler_runs.create_quality_repair_run(
        source["run_id"],
        "retry_market_universe",
    )

    assert repair["config"]["repair_of_run_id"] == source["run_id"]
    assert repair["config"]["repair_action_id"] == "retry_market_universe"
    assert repair["config"]["universe_as_of_date"] == "2026-09-10"
    assert repair["task_names"] == ["market_universe_daily_update", "quality_summary"]


def test_derived_repair_runs_only_the_requested_snapshot_stage(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-10",
        universe_as_of_date="2026-09-10",
        analysis_universe_snapshot_id="uv-analysis-1",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [{
                    "action_id": "retry_chain_opportunity_snapshot",
                    "retryable": True,
                }]
            }
        },
    )

    repair = scheduler_runs.create_quality_repair_run(
        source["run_id"],
        "retry_chain_opportunity_snapshot",
    )

    assert repair["task_names"] == [
        "chain_opportunity_snapshot_update",
        "quality_summary",
    ]
    assert repair["config"]["profile"] == "analysis_snapshot"


def test_targeted_analysis_repair_reuses_existing_environment_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "get_latest_market_environment_snapshot",
        lambda trade_date=None: {"trade_date": trade_date, "quality_status": "passed"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "resolve_universe_scope",
        lambda snapshot_id: {
            "status": "resolved",
            "universe_snapshot_id": snapshot_id,
            "is_strict": True,
            "trade_date": "2026-09-10",
            "snapshot": {"as_of_date": "2026-09-10"},
        },
    )
    monkeypatch.setattr(
        scheduler_runs,
        "run_theme_score_snapshot_batch",
        lambda **kwargs: {"status": "succeeded", "candidate_count": 1, "results": []},
    )
    run = scheduler_runs.create_daily_run(
        symbols=[],
        profile="analysis_snapshot",
        task_names=["theme_score_snapshot_update", "quality_summary"],
        end_date="2026-09-10",
        analysis_universe_snapshot_id="uv-analysis-1",
    )

    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result["summary"]["analysis_scope_gate"]["status"] == "ready"
    assert result["summary"]["theme_score_snapshot_update"]["status"] == "succeeded"




def test_quality_repair_run_reuses_active_and_successful_attempts(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-10",
        universe_as_of_date="2026-09-10",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [{
                    "action_id": "retry_news_for_target_date",
                    "retryable": True,
                }]
            }
        },
    )

    first = scheduler_runs.create_quality_repair_run(
        source["run_id"],
        "retry_news_for_target_date",
    )
    active_repeat = scheduler_runs.create_quality_repair_run(
        source["run_id"],
        "retry_news_for_target_date",
    )

    assert active_repeat["run_id"] == first["run_id"]
    assert active_repeat["repair_reused"] is True

    scheduler_runs._update_run(first["run_id"], status="succeeded")
    successful_repeat = scheduler_runs.create_quality_repair_run(
        source["run_id"],
        "retry_news_for_target_date",
    )
    assert successful_repeat["run_id"] == first["run_id"]
    assert successful_repeat["repair_reused"] is True


def test_quality_repair_run_stops_after_maximum_attempts(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-10",
        universe_as_of_date="2026-09-10",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [{
                    "action_id": "retry_news_for_target_date",
                    "retryable": True,
                }]
            }
        },
    )

    for attempt in range(1, scheduler_runs.MAX_REPAIR_ATTEMPTS + 1):
        repair = scheduler_runs.create_quality_repair_run(
            source["run_id"],
            "retry_news_for_target_date",
        )
        assert repair["config"]["repair_attempt"] == attempt
        scheduler_runs._update_run(repair["run_id"], status="failed")

    try:
        scheduler_runs.create_quality_repair_run(
            source["run_id"],
            "retry_news_for_target_date",
        )
    except ValueError as exc:
        assert "maximum" in str(exc)
    else:
        raise AssertionError("repair action should stop after the maximum attempts")


def test_repair_outcome_reports_root_cause_changes():
    source = {
        "run_id": "source-run",
        "summary": {
            "closeout_gate": {
                "root_causes": [
                    {"code": "news.source_not_ready"},
                    {"code": "financial.missing_overdue"},
                ]
            }
        },
    }
    resolved = scheduler_runs._build_repair_outcome(
        source,
        {"news_policy_update": {"status": "succeeded"}},
        "succeeded",
        action_id="retry_news_for_target_date",
        attempt=1,
    )
    assert resolved["status"] == "resolved"
    assert resolved["resolved_root_cause_codes"] == [
        "financial.missing_overdue",
        "news.source_not_ready",
    ]
    assert resolved["remaining_root_cause_codes"] == []

    partial = scheduler_runs._build_repair_outcome(
        source,
        {
            "news_policy_update": {
                "status": "degraded",
                "root_causes": [{"code": "news.source_not_ready"}],
            }
        },
        "partial",
        action_id="retry_news_for_target_date",
        attempt=2,
    )
    assert partial["status"] == "partial"
    assert partial["remaining_root_cause_codes"] == ["news.source_not_ready"]
    assert partial["resolved_root_cause_codes"] == ["financial.missing_overdue"]


def test_repair_execution_persists_terminal_outcome(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-10",
        universe_as_of_date="2026-09-10",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [{
                    "action_id": "retry_news_for_target_date",
                    "retryable": True,
                }],
                "root_causes": [{"code": "news.source_not_ready"}],
            }
        },
    )
    repair = scheduler_runs.create_quality_repair_run(
        source["run_id"],
        "retry_news_for_target_date",
    )
    monkeypatch.setattr(
        scheduler_runs,
        "_run_news_policy_update",
        lambda config=None: {"status": "succeeded"},
    )
    monkeypatch.setattr(scheduler_runs, "_run_quality_summary", lambda: {})

    scheduler_runs.execute_daily_run(repair["run_id"])
    result = scheduler_runs.get_pipeline_run(repair["run_id"])

    assert result is not None
    assert result["status"] == "succeeded"
    assert result["summary"]["repair_outcome"] == {
        "status": "resolved",
        "action_id": "retry_news_for_target_date",
        "attempt": 1,
        "source_run_id": source["run_id"],
        "source_root_cause_codes": ["news.source_not_ready"],
        "resolved_root_cause_codes": ["news.source_not_ready"],
        "remaining_root_cause_codes": [],
        "updated_at": result["summary"]["repair_outcome"]["updated_at"],
    }


def test_classify_source_attempts_distinguishes_empty_and_failed_reads():
    assert classify_source_attempts([
        {"status": "degraded", "error": "empty_result"},
    ]) == "source_no_observation"
    assert classify_source_attempts([
        {"status": "failed", "error": "timeout"},
    ]) == "source_read_failed"
    assert classify_source_attempts([
        {"status": "skipped", "error": "not_configured"},
    ]) == "source_not_implemented"


def test_quality_repair_api_enqueues_recorded_action(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-10",
        universe_as_of_date="2026-09-10",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [
                    {
                        "action_id": "retry_news_for_target_date",
                        "retryable": True,
                    }
                ]
            }
        },
    )
    queued: list[str] = []
    monkeypatch.setattr(scheduler_api, "execute_daily_run", lambda run_id: queued.append(run_id))

    response = TestClient(app).post(
        f"/api/v2/scheduler/runs/{source['run_id']}/repair",
        json={"action_id": "retry_news_for_target_date"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["config"]["repair_action_id"] == "retry_news_for_target_date"
    assert payload["data"]["config"]["end_date"] == "2026-09-10"
    assert queued == [payload["data"]["run_id"]]


def test_historical_theme_v2_batch_profile_uses_dated_task(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}
    monkeypatch.setattr(
        scheduler_runs,
        "_run_historical_theme_v2_score_batch",
        lambda config, run_id: captured.update(config) or {
            "status": "succeeded",
            "coverage": {"coverage_pct": 100.0, "written_date_count": 2},
            "date_results": [],
        },
    )
    run = scheduler_runs.create_daily_run(
        symbols=[],
        profile="historical_theme_v2_batch",
        start_date="2026-08-03",
        end_date="2026-08-04",
        historical_theme_v2_domain_id="demo",
        historical_theme_v2_universe_snapshot_id="scope-1",
    )

    assert run["run_type"] == "historical_theme_v2_score_batch"
    assert run["task_names"] == ["historical_theme_v2_score_batch"]
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert captured["historical_theme_v2_domain_id"] == "demo"
    assert result is not None
    assert result["status"] == "succeeded"
    assert result["summary"]["historical_theme_v2_score_batch"]["coverage"]["coverage_pct"] == 100.0


def test_historical_theme_v2_batch_profile_allows_per_date_scope_resolution(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}
    monkeypatch.setattr(
        scheduler_runs,
        "_run_historical_theme_v2_score_batch",
        lambda config, run_id: captured.update(config) or {"status": "succeeded", "date_results": []},
    )
    run = scheduler_runs.create_daily_run(
        symbols=[],
        profile="historical_theme_v2_batch",
        start_date="2026-08-03",
        end_date="2026-08-04",
        historical_theme_v2_domain_id="demo",
    )

    scheduler_runs.execute_daily_run(run["run_id"])

    assert captured["historical_theme_v2_domain_id"] == "demo"
    assert captured["historical_theme_v2_universe_snapshot_id"] is None


def test_historical_analysis_materialization_batch_profile_uses_four_layer_task(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}
    monkeypatch.setattr(
        scheduler_runs,
        "_run_historical_analysis_materialization_batch",
        lambda config, run_id: captured.update(config) or {
            "status": "succeeded",
            "coverage": {"coverage_pct": 100.0, "written_date_count": 2},
            "date_results": [],
        },
    )
    run = scheduler_runs.create_daily_run(
        symbols=[],
        profile="historical_analysis_materialization_batch",
        start_date="2026-08-03",
        end_date="2026-08-04",
        historical_analysis_domain_id="demo",
        historical_analysis_universe_snapshot_id="scope-1",
    )

    assert run["run_type"] == "historical_analysis_materialization_batch"
    assert run["task_names"] == ["historical_analysis_materialization_batch"]
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert captured["historical_analysis_domain_id"] == "demo"
    assert captured["historical_analysis_universe_snapshot_id"] == "scope-1"
    assert result is not None
    assert result["status"] == "succeeded"
    assert result["summary"]["historical_analysis_materialization_batch"]["coverage"]["coverage_pct"] == 100.0


def test_pipeline_run_executes_history_and_quality_tasks(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "create_stock_daily_job",
        lambda **kwargs: {"job_id": "history-job-1"},
    )
    monkeypatch.setattr(scheduler_runs, "execute_stock_daily_job", lambda job_id: None)
    monkeypatch.setattr(
        scheduler_runs,
        "get_stock_daily_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "succeeded",
            "summary": {"rows_written": 2},
        },
    )
    monkeypatch.setattr(scheduler_runs, "get_stock_basic_quality", lambda: {"row_count": 2})
    monkeypatch.setattr(scheduler_runs, "get_stock_daily_quality", lambda: {"row_count": 4})

    run = scheduler_runs.create_daily_run(
        symbols=["000001"],
        task_names=["stock_daily_update", "quality_summary"],
    )
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    assert result["status"] == "succeeded"
    assert result["summary"]["stock_daily_update"]["job_id"] == "history-job-1"
    assert result["summary"]["quality_summary"]["stock_daily_v2"]["row_count"] == 4
    assert result["summary"]["pipeline_progress"]["status"] == "succeeded"
    assert result["summary"]["pipeline_progress"]["completed_count"] == 2


def test_pipeline_run_persists_current_task_before_handler(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    observed: list[str | None] = []
    run_id: str | None = None

    def fake_market_breadth():
        current = scheduler_runs.get_pipeline_run(run_id or "")
        observed.append(
            ((current or {}).get("summary") or {}).get("pipeline_progress", {}).get("current_task")
        )
        return {"status": "succeeded"}

    monkeypatch.setattr(scheduler_runs, "_run_market_breadth_update", fake_market_breadth)
    monkeypatch.setattr(scheduler_runs, "_run_quality_summary", lambda: {})
    run = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=["market_breadth_update", "quality_summary"],
    )
    run_id = run["run_id"]

    scheduler_runs.execute_daily_run(run_id)

    result = scheduler_runs.get_pipeline_run(run_id)
    assert observed == ["market_breadth_update"]
    assert result is not None
    assert result["summary"]["pipeline_progress"]["completed_tasks"] == [
        "market_breadth_update",
        "quality_summary",
    ]


def test_pipeline_run_recovers_active_record_from_previous_process(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    run = scheduler_runs.create_daily_run(symbols=[], task_names=["quality_summary"])
    monkeypatch.setattr(
        scheduler_runs,
        "_process_owner_status",
        lambda owner: 'dead',
        raising=False,
    )

    assert scheduler_runs.recover_stale_pipeline_runs() == 1
    recovered = scheduler_runs.get_pipeline_run(run["run_id"])

    assert recovered is not None
    assert recovered["status"] == "failed"
    assert "进程" in recovered["error_message"]
    assert recovered["summary"]["pipeline_progress"]["status"] == "failed"


def test_active_run_age_is_not_proof_its_owner_died(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    run = scheduler_runs.create_daily_run(symbols=[], task_names=['quality_summary'])
    conn = connection.get_conn()
    conn.execute("UPDATE pipeline_run_v2 SET requested_at='2000-01-01T00:00:00' WHERE run_id=?", (run['run_id'],))
    conn.commit()
    conn.close()
    assert scheduler_runs.recover_stale_pipeline_runs() == 0
    assert scheduler_runs.get_pipeline_run(run['run_id'])['status'] == 'queued'
    assert run['config']['process_owner']['pid'] > 0
    with pytest.raises(ValueError, match='Another pipeline run is active'):
        scheduler_runs.create_daily_run(symbols=[], task_names=['quality_summary'])
    assert scheduler_runs.get_pipeline_run(run['run_id'])['status'] == 'queued'


def test_process_owner_check_distinguishes_pid_reuse_and_access_denied(monkeypatch):
    import psutil
    from types import SimpleNamespace
    monkeypatch.setattr(psutil, 'Process', lambda pid: SimpleNamespace(create_time=lambda: 20))
    assert scheduler_runs._process_owner_status({'pid': 123, 'created_at': 10}) == 'dead'
    assert scheduler_runs._process_owner_status({'pid': 123, 'created_at': 20}) == 'alive'
    def denied(pid):
        raise psutil.AccessDenied(pid)
    monkeypatch.setattr(psutil, 'Process', denied)
    assert scheduler_runs._process_owner_status({'pid': 123, 'created_at': 20}) == 'unknown'


def test_scheduler_api_exposes_status_and_creates_manual_run(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr("app.api.scheduler.execute_daily_run", lambda run_id: None)
    client = TestClient(app)

    status = client.get("/api/v2/scheduler/status")
    response = client.post(
        "/api/v2/scheduler/runs",
        json={"profile": "core_daily", "full_market": True, "enforce_source_baseline": True},
    )

    assert status.status_code == 200
    assert status.json()["data"]["mode"] == "manual_until_validated"
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["status"] == "queued"
    assert response.json()["data"]["config"]["profile"] == "core_daily"
    assert response.json()["data"]["config"]["enforce_source_baseline"] is True
    assert response.json()["data"]["config"]["formal_market_breadth_write"] is True
    assert response.json()["data"]["config"]["formal_market_breadth_mode"] == "core_daily_default"
    assert response.json()["data"]["task_names"][:4] == [
        "source_audit_fast",
        "market_universe_daily_update",
        "market_breadth_formal_update",
        "market_universe_quality_scan",
    ]



def test_theme_snapshot_run_uses_configured_domain_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}

    def fake_batch(**kwargs):
        captured.update(kwargs)
        return {
            "status": "succeeded",
            "candidate_count": 3,
            "succeeded_count": 3,
            "failed_count": 0,
            "results": [],
        }

    monkeypatch.setattr(scheduler_runs, "run_theme_score_snapshot_batch", fake_batch)
    run = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=["theme_score_snapshot_update"],
        theme_domain_ids=["solar_pv", " solar_pv", ""],
        theme_limit=3,
        theme_workers=1,
    )

    assert run["config"]["theme_domain_ids"] == ["solar_pv"]
    assert run["config"]["theme_limit"] == 3
    assert run["config"]["theme_workers"] == 1

    scheduler_runs.execute_daily_run(run["run_id"])

    assert captured == {
        "domain_ids": ["solar_pv"],
        "themes_per_domain": 3,
        "max_workers": 1,
        "analysis_cutoff": None,
        "universe_snapshot_id": None,
    }


def test_analysis_snapshot_profile_isolated_and_scope_configured(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}
    signal_captured = {}

    def fake_batch(**kwargs):
        captured.update(kwargs)
        return {"status": "succeeded", "candidate_count": 1, "results": []}

    monkeypatch.setattr(scheduler_runs, "run_theme_score_snapshot_batch", fake_batch)
    monkeypatch.setattr(
        scheduler_runs,
        "run_trade_signal_snapshot_batch",
        lambda **kwargs: signal_captured.update(kwargs) or {"status": "succeeded", "results": []},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_snapshot_update",
        lambda config=None: {"status": "succeeded", "snapshot_id": "market-1"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_environment_update",
        lambda config=None: {"status": "partial", "trade_date": "2026-08-28"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "resolve_universe_scope",
        lambda snapshot_id: {
            "status": "resolved",
            "universe_snapshot_id": snapshot_id,
            "is_strict": True,
            "trade_date": "2026-08-28",
            "snapshot": {"as_of_date": "2026-08-28"},
        },
    )
    monkeypatch.setattr(scheduler_runs, "_run_quality_summary", lambda: {"stock_score_snapshot_v2": {"row_count": 0}})
    run = scheduler_runs.create_daily_run(
        symbols=[],
        profile="analysis_snapshot",
        theme_domain_ids=["solar_pv"],
        theme_limit=3,
        theme_workers=1,
        analysis_stock_limit=7,
        analysis_universe_snapshot_id="uv-analysis-1",
        end_date="2026-08-28",
    )

    assert run["run_type"] == "daily_analysis_snapshot"
    assert run["task_names"] == [
        "market_snapshot_update",
        "market_environment_update",
        "theme_score_snapshot_update",
        "theme_stage_snapshot_update",
        "chain_opportunity_snapshot_update",
        "trade_signal_snapshot_update",
        "quality_summary",
    ]
    assert run["config"]["persist_stock_scores"] is True
    assert run["config"]["persist_trade_signals"] is False

    scheduler_runs.execute_daily_run(run["run_id"])

    assert captured == {
        "domain_ids": ["solar_pv"],
        "themes_per_domain": 3,
        "max_workers": 1,
        "stock_limit": 7,
        "persist_stock_scores": True,
        "persist_trade_signals": False,
        "universe_snapshot_id": "uv-analysis-1",
        "fact_date": "2026-08-28",
        "analysis_cutoff": "2026-08-28T15:59:59+00:00",
    }
    assert signal_captured == {
        "domain_ids": ["solar_pv"],
        "themes_per_domain": 3,
        "max_workers": 1,
        "stock_limit": 7,
        "universe_snapshot_id": "uv-analysis-1",
        "fact_date": "2026-08-28",
        "analysis_cutoff": "2026-08-28T15:59:59+00:00",
    }


def test_analysis_snapshot_profile_honors_explicit_repair_tasks(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    run = scheduler_runs.create_daily_run(
        symbols=[],
        profile="analysis_snapshot",
        task_names=["theme_score_snapshot_update", "quality_summary"],
        theme_domain_ids=["solar_pv"],
        analysis_universe_snapshot_id="uv-analysis-1",
    )

    assert run["task_names"] == ["theme_score_snapshot_update", "quality_summary"]


def test_analysis_snapshot_blocks_scoped_tasks_without_strict_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    called = {"theme": 0, "signal": 0}
    monkeypatch.setattr(scheduler_runs, "_run_market_snapshot_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_environment_update",
        lambda config=None: {"status": "partial", "trade_date": "2026-08-28"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "resolve_universe_scope_for_trade_date",
        lambda trade_date, market="A_SHARE": {
            "status": "scope_not_found_for_date",
            "universe_snapshot_id": None,
            "is_strict": False,
            "trade_date": trade_date,
            "snapshot": None,
        },
    )
    monkeypatch.setattr(
        scheduler_runs,
        "run_theme_score_snapshot_batch",
        lambda **kwargs: called.__setitem__("theme", called["theme"] + 1) or {"status": "succeeded"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "run_trade_signal_snapshot_batch",
        lambda **kwargs: called.__setitem__("signal", called["signal"] + 1) or {"status": "succeeded"},
    )
    run = scheduler_runs.create_daily_run(
        symbols=[],
        profile="analysis_snapshot",
        theme_domain_ids=["solar_pv"],
        end_date="2026-08-28",
    )

    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result["status"] == "partial"
    gate = result["summary"]["analysis_scope_gate"]
    assert gate["error_code"] == "analysis_universe_scope_not_strict"
    assert result["summary"]["theme_score_snapshot_update"]["error_code"] == "analysis_scope_not_ready"
    assert result["summary"]["trade_signal_snapshot_update"]["error_code"] == "analysis_scope_not_ready"
    assert called == {"theme": 0, "signal": 0}


def test_analysis_snapshot_api_accepts_new_profile(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr("app.api.scheduler.execute_daily_run", lambda run_id: None)
    client = TestClient(app)

    response = client.post(
        "/api/v2/scheduler/runs",
        json={
            "profile": "analysis_snapshot",
            "theme_domain_ids": ["solar_pv"],
            "analysis_stock_limit": 7,
            "analysis_universe_snapshot_id": "uv-analysis-1",
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["run_type"] == "daily_analysis_snapshot"
    assert response.json()["data"]["config"]["analysis_stock_limit"] == 7


def test_daily_closeout_api_accepts_full_market_profile(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr("app.api.scheduler.execute_daily_run", lambda run_id: None)
    client = TestClient(app)

    response = client.post(
        "/api/v2/scheduler/runs",
        json={
            "profile": "daily_closeout",
            "full_market": True,
            "theme_domain_ids": ["solar_pv"],
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["run_type"] == "daily_analysis_closeout"
    assert response.json()["data"]["config"]["profile"] == "daily_closeout"


def test_daily_closeout_places_choice_materialization_before_analysis():
    tasks = scheduler_runs._resolve_pipeline_tasks(None, profile="daily_closeout")

    assert tasks.index(scheduler_runs.CHOICE_SECTOR_TASK) < tasks.index("market_snapshot_update")
    assert tasks.index(scheduler_runs.CHOICE_SECTOR_CANONICAL_TASK) < tasks.index("market_snapshot_update")
    assert tasks.index(scheduler_runs.CHOICE_SECTOR_TASK) < tasks.index(scheduler_runs.CHOICE_SECTOR_CANONICAL_TASK)
    assert scheduler_runs.DATAHUBCO_NEWS_DAILY_TASK in tasks
    assert tasks.index(scheduler_runs.DATAHUBCO_NEWS_DAILY_TASK) < tasks.index("stock_fact_update")
    assert "news_deterministic_linkage_update" not in tasks
    assert tasks.index(scheduler_runs.STANDARD_NEWS_TASK) < tasks.index("theme_score_snapshot_update")
    assert tasks.index("market_snapshot_update") < tasks.index("theme_score_snapshot_update")


def test_datahubco_daily_news_marks_empty_day_as_passed(monkeypatch):
    calls = []

    def import_news(**kwargs):
        calls.append(kwargs)
        return {
            "status": "empty",
            "quality_status": "empty",
            "source_id": "datahubco/news",
            "requested_window": {"start_date": "2026-09-10", "end_date": "2026-09-10"},
        }

    monkeypatch.setattr(scheduler_runs, "collect_news_incremental", import_news)

    result = scheduler_runs._run_datahubco_news_daily_update({
        "universe_as_of_date": "2026-09-10",
    })

    assert calls == [{"cutoff_at": "2026-09-10T23:59:59.999999+08:00", "on_news_ids": None}]
    assert result["status"] == "succeeded"
    assert result["quality_status"] == "passed"
    assert result["quality_state"] == "normal_empty"
    assert result["normal_empty"] is True
    assert result["import_status"] == "empty"


def test_datahubco_daily_news_incremental_does_not_require_analysis_date(monkeypatch):
    calls = []
    monkeypatch.setattr(
        scheduler_runs,
        "collect_news_incremental",
        lambda **kwargs: calls.append(kwargs) or {
            "status": "empty",
            "quality_status": "empty",
            "source_id": "datahubco/news",
        },
    )
    result = scheduler_runs._run_datahubco_news_daily_update({})

    assert len(calls) == 1 and set(calls[0]) == {"cutoff_at", "on_news_ids"}
    assert "+08:00" in calls[0]["cutoff_at"]
    assert result["status"] == "succeeded"
    assert result["quality_state"] == "normal_empty"
    assert result["target_date"] is None


def test_news_pipeline_persists_one_source_cutoff_while_processing_time_advances(monkeypatch, tmp_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    _use_temp_db(monkeypatch, tmp_path)
    captured = []

    class AdvancingClock(datetime):
        minute = 0

        @classmethod
        def now(cls, tz=None):
            value = datetime(2026, 9, 30, 10, cls.minute, tzinfo=ZoneInfo("Asia/Shanghai"))
            cls.minute += 1
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)

    monkeypatch.setattr(scheduler_runs, "datetime", AdvancingClock)
    monkeypatch.setattr(scheduler_runs, "collect_news_incremental", lambda **kw:
                        captured.append(kw) or {"status": "empty"})
    monkeypatch.setattr(scheduler_runs, "run_configured_daily_news", lambda conn, **kw:
                        captured.append(kw) or {"status": "complete"})
    run = scheduler_runs.create_daily_run(
        symbols=[], end_date="2026-09-30", theme_domain_ids=["solar_pv"],
        task_names=[scheduler_runs.DATAHUBCO_NEWS_DAILY_TASK, scheduler_runs.STANDARD_NEWS_TASK],
    )
    scheduler_runs.execute_daily_run(run["run_id"])
    saved = scheduler_runs.get_pipeline_run(run["run_id"])
    assert saved["status"] == "succeeded"
    fixed = saved["config"]["news_source_cutoff_at"]
    assert fixed == captured[0]["cutoff_at"] == captured[1]["source_cutoff"].isoformat()




def test_router_news_excludes_later_same_day_records_without_quality_warning(monkeypatch):
    from app.data_sources.news_window import NewsWindowResult

    records = [{"title": "Earlier", "published_at": "2026-09-30T09:59:00+08:00"},
               {"title": "Later", "published_at": "2026-09-30T10:01:00+08:00"}]
    monkeypatch.setattr(scheduler_runs, "read_news_window", lambda *args, **kwargs: NewsWindowResult(
        source_id="choice/news", source_status="ready", records=records,
        requested_window={"start_date": "2026-09-30", "end_date": "2026-09-30"},
        returned_window={"end_date": "2026-09-30"},
        next_cursor=None, page_count=1, truncated=False, source_request_id="fixture",
    ))
    writes = []
    monkeypatch.setattr(scheduler_runs, "upsert_news_records", lambda rows, **kwargs:
                        writes.extend(rows) or {"written_count": len(rows)})
    config = {"end_date": "2026-09-30", "news_source_cutoff_at": "2026-09-30T10:00:00+08:00"}
    result = scheduler_runs._run_news_policy_update(config)
    assert [row["title"] for row in writes] == ["Earlier"]
    assert result["cutoff_excluded_count"] == 1
    assert result["quality_status"] == "passed"
    records[:] = records[1:]
    empty = scheduler_runs._run_news_policy_update(config)
    assert empty["status"] == "succeeded" and empty["quality_state"] == "normal_empty"


def test_stored_news_cutoff_rejects_naive_or_out_of_observation_time():
    import pytest

    for cutoff in ("2026-09-30", "2026-10-01T00:00:00+08:00"):
        with pytest.raises(ValueError, match="news_source_cutoff_at"):
            scheduler_runs._news_source_cutoff({"end_date": "2026-09-30", "news_source_cutoff_at": cutoff})


def test_daily_closeout_choice_gate_blocks_stale_sector_inputs():
    gate = scheduler_runs._daily_closeout_input_gate({
        "market_universe_daily_update": {"status": "succeeded", "as_of_date": "2026-09-10"},
        scheduler_runs.CHOICE_SECTOR_TASK: {"status": "succeeded", "as_of_date": "2026-09-10"},
        scheduler_runs.CHOICE_SECTOR_CANONICAL_TASK: {"status": "blocked", "as_of_date": "2026-09-10"},
    })

    assert gate["status"] == "blocked"
    assert gate["error_code"] == "choice_sector_pipeline_not_ready"
    assert gate["choice_sector"]["canonical_status"] == "blocked"


def test_daily_closeout_choice_gate_allows_partial_with_warning():
    gate = scheduler_runs._daily_closeout_input_gate({
        "market_universe_daily_update": {"status": "succeeded", "as_of_date": "2026-09-10"},
        scheduler_runs.CHOICE_SECTOR_TASK: {"status": "succeeded", "as_of_date": "2026-09-10"},
        scheduler_runs.CHOICE_SECTOR_CANONICAL_TASK: {"status": "partial", "as_of_date": "2026-09-10"},
    })

    assert gate["status"] == "ready"
    assert gate["choice_sector"]["status"] == "partial"
    assert gate["warnings"] == ["choice_sector_pipeline_partial"]


def test_daily_closeout_choice_gate_degrades_membership_timeout_when_same_day_canonical_ready():
    gate = scheduler_runs._daily_closeout_input_gate({
        "market_universe_daily_update": {"status": "succeeded", "as_of_date": "2026-09-10"},
        scheduler_runs.CHOICE_SECTOR_TASK: {"status": "blocked", "as_of_date": "2026-09-10"},
        scheduler_runs.CHOICE_SECTOR_CANONICAL_TASK: {"status": "succeeded", "as_of_date": "2026-09-10"},
    })

    assert gate["status"] == "ready"
    assert gate["choice_sector"]["status"] == "partial"
    assert gate["choice_sector"]["degradation"] == "membership_timeout_same_day_canonical_ready"
    assert gate["warnings"] == ["choice_sector_pipeline_partial"]


def test_daily_closeout_choice_gate_blocks_when_one_stage_is_missing():
    gate = scheduler_runs._daily_closeout_input_gate({
        "market_universe_daily_update": {"status": "succeeded", "as_of_date": "2026-09-10"},
        scheduler_runs.CHOICE_SECTOR_TASK: {"status": "succeeded", "as_of_date": "2026-09-10"},
    })

    assert gate["status"] == "blocked"
    assert gate["error_code"] == "choice_sector_pipeline_not_ready"
    assert gate["choice_sector"]["canonical_status"] == "pending"


def test_market_discovery_defaults_to_choice_source(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    run = scheduler_runs.create_daily_run(
        symbols=[],
        start_date="2026-09-10",
        profile="market_discovery",
    )

    assert run["config"]["market_discovery_sector_source_id"] == "choice/sector"


def test_daily_closeout_keeps_one_traceable_run(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    from app.object_graph.market_drivers import load_catalog, register_catalog

    connection.init_db()
    conn = connection.get_conn()
    try:
        register_catalog(conn, load_catalog())
        conn.commit()
    finally:
        conn.close()
    success = lambda *args, **kwargs: {"status": "succeeded"}
    monkeypatch.setattr(scheduler_runs, "_run_standard_news_daily_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_audit", success)
    monkeypatch.setattr(scheduler_runs, "_run_market_universe_daily_update", lambda config=None: {"status": "succeeded", "as_of_date": "2026-08-28"})
    monkeypatch.setattr(scheduler_runs, "_run_market_universe_quality_scan", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_choice_sector_membership_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_choice_sector_canonical_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_formal_market_breadth_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_datahubco_news_daily_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_overseas_fact_update", lambda config=None: {"status": "failed"})
    monkeypatch.setattr(scheduler_runs, "_run_overseas_fact_metrics_update", lambda config=None: {"status": "blocked"})
    monkeypatch.setattr(scheduler_runs, "_run_overseas_fact_context_linkage_update", lambda config=None: {"status": "blocked"})
    monkeypatch.setattr(scheduler_runs, "_run_financial_update", lambda config=None: {"status": "skipped"})
    monkeypatch.setattr(scheduler_runs, "_run_stock_fact_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_market_snapshot_update", success)
    monkeypatch.setattr(scheduler_runs, "get_daily_update_quality", lambda **kwargs: {"quality_status": "passed", "strict_ready": True})
    monkeypatch.setattr(
        scheduler_runs,
        "get_market_breadth_quality",
        lambda **kwargs: {
            "trade_date": "2026-08-28",
            "row_count": 1,
            "missing_breadth_count": 0,
            "missing_limit_count": 0,
            "missing_amount_count": 0,
            "missing_broken_board_count": 0,
        },
    )
    monkeypatch.setattr(scheduler_runs, "_run_market_environment_update", lambda config=None: {"status": "succeeded", "trade_date": "2026-08-28"})
    monkeypatch.setattr(scheduler_runs, "_run_theme_score_snapshot_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_theme_stage_snapshot_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_chain_opportunity_snapshot_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_trade_signal_snapshot_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_quality_summary", lambda: {"stock_daily_v2": {"status": "succeeded"}})
    monkeypatch.setattr(scheduler_runs, "_run_daily_brief_update", lambda config=None: {"status": "succeeded", "domain_count": 1})
    monkeypatch.setattr(
        scheduler_runs,
        "resolve_universe_scope_for_trade_date",
        lambda trade_date, market="A_SHARE": {
            "status": "resolved",
            "universe_snapshot_id": "uv-closeout-1",
            "is_strict": True,
            "trade_date": trade_date,
            "snapshot": {"as_of_date": trade_date},
        },
    )

    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        theme_domain_ids=["solar_pv"],
        end_date="2026-08-28",
    )

    assert run["run_type"] == "daily_analysis_closeout"
    assert run["task_names"] == scheduler_runs.DAILY_CLOSEOUT_TASKS
    assert run["config"]["formal_market_breadth_mode"] == "core_daily_default"
    assert run["config"]["financial_mode"] == "daily_incremental"

    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result["status"] == "succeeded"
    assert result["summary"]["overseas_fact_update"]["status"] == "failed"
    assert result["summary"]["overseas_fact_metrics_update"]["status"] == "blocked"
    assert result["summary"]["overseas_fact_context_linkage_update"]["status"] == "blocked"
    assert "knowledge_daily_update" not in result["summary"]
    assert not hasattr(scheduler_runs, "_run_knowledge_daily_update")
    assert result["summary"]["closeout_gate"]["status"] == "passed"
    assert result["summary"]["closeout_gate"]["acceptance"] == {
        "data_refresh_completed": True,
        "gap_review_completed": True,
        "analysis_snapshot_completed": True,
        "daily_brief_built": True,
    }


def test_quality_gap_review_ignores_historical_quality_for_target_date(monkeypatch):
    monkeypatch.setattr(
        scheduler_runs,
        "_run_quality_summary",
        lambda: {
            "stock_basic_v2": {"row_count": 100, "missing_name_count": 0},
            "theme_score_snapshot_v2": {"status": "failed"},
            "chain_opportunity_snapshot_v2": {"quality_status": "partial"},
        },
    )
    monkeypatch.setattr(
        scheduler_runs,
        "get_daily_update_quality",
        lambda **kwargs: {"quality_status": "passed", "strict_ready": True, "blocking_reasons": []},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "get_market_breadth_quality",
        lambda **kwargs: {
            "trade_date": "2026-09-10",
            "row_count": 1,
            "missing_breadth_count": 0,
            "missing_limit_count": 0,
            "missing_amount_count": 0,
            "missing_broken_board_count": 1,
        },
    )

    result = scheduler_runs._run_quality_gap_review({"universe_as_of_date": "2026-09-10"})

    assert result["status"] == "partial"
    assert result["quality_scope"] == "target_date_operational"
    assert result["blocking_tables"] == []
    assert result["attention_tables"] == ["market_breadth_daily_v2"]
    assert "theme_score_snapshot_v2" in result["historical_quality_ignored_tables"]
    assert "chain_opportunity_snapshot_v2" in result["historical_quality_ignored_tables"]


def test_quality_gap_review_blocks_missing_target_universe(monkeypatch):
    monkeypatch.setattr(scheduler_runs, "_run_quality_summary", lambda: {})
    monkeypatch.setattr(
        scheduler_runs,
        "get_daily_update_quality",
        lambda **kwargs: {
            "quality_status": "partial",
            "strict_ready": False,
            "blocking_reasons": ["universe_snapshot_missing"],
        },
    )
    monkeypatch.setattr(
        scheduler_runs,
        "get_market_breadth_quality",
        lambda **kwargs: {
            "trade_date": "2026-09-10",
            "row_count": 1,
            "missing_breadth_count": 0,
            "missing_limit_count": 0,
            "missing_amount_count": 0,
            "missing_broken_board_count": 0,
        },
    )

    result = scheduler_runs._run_quality_gap_review({"universe_as_of_date": "2026-09-10"})

    assert result["status"] == "blocked"
    assert result["blocking_tables"] == ["market_universe_daily_v2"]


def test_daily_closeout_collects_deduplicated_repair_actions(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    success = lambda *args, **kwargs: {"status": "succeeded"}
    for task in ("_run_overseas_fact_update", "_run_overseas_fact_metrics_update", "_run_overseas_fact_context_linkage_update"):
        monkeypatch.setattr(scheduler_runs, task, success)
    monkeypatch.setattr(scheduler_runs, "_run_audit", success)
    monkeypatch.setattr(scheduler_runs, "_run_market_universe_daily_update", lambda config=None: {"status": "succeeded", "as_of_date": "2026-09-10", "snapshot_id": "uv-1"})
    monkeypatch.setattr(scheduler_runs, "_run_market_universe_quality_scan", success)
    monkeypatch.setattr(scheduler_runs, "_run_choice_sector_membership_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_choice_sector_canonical_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_formal_market_breadth_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_datahubco_news_daily_update", lambda config=None, **kwargs: {
        "status": "degraded",
        "quality_status": "source_not_ready",
        "root_causes": [{
            "code": "news.target_date_source_not_ready",
            "layer": "source_fact",
            "message": "no historical rows",
            "retryable": True,
            "blocking": False,
            "action_id": "retry_news_for_target_date",
        }],
    })
    monkeypatch.setattr(scheduler_runs, "_run_financial_update", lambda config=None: {
        "status": "partial",
        "root_causes": [{
            "code": "financial.missing_overdue",
            "layer": "source_fact",
            "message": "missing",
            "retryable": True,
            "blocking": False,
            "action_id": "retry_financial_symbols",
            }],
        })
    monkeypatch.setattr(scheduler_runs, "_run_stock_fact_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_market_snapshot_update", success)
    monkeypatch.setattr(scheduler_runs, "get_daily_update_quality", lambda **kwargs: {"quality_status": "passed", "strict_ready": True})
    monkeypatch.setattr(scheduler_runs, "_run_market_environment_update", lambda config=None: {"status": "succeeded", "trade_date": "2026-09-10"})
    monkeypatch.setattr(scheduler_runs, "_run_theme_score_snapshot_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_theme_stage_snapshot_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_chain_opportunity_snapshot_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_trade_signal_snapshot_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_quality_summary", lambda: {})
    monkeypatch.setattr(scheduler_runs, "_run_daily_brief_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "resolve_universe_scope_for_trade_date", lambda trade_date, market="A_SHARE": {"status": "resolved", "universe_snapshot_id": "uv-1", "is_strict": True, "trade_date": trade_date, "snapshot": {"as_of_date": trade_date}})

    run = scheduler_runs.create_daily_run(symbols=[], full_market=True, profile="daily_closeout")
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    gate = result["summary"]["closeout_gate"]
    assert gate["version"] == "daily_closeout_gate_v2"
    assert gate["root_cause_count"] == 2
    assert {item["action_id"] for item in gate["repair_actions"]} == {
        "retry_news_for_target_date",
        "retry_financial_symbols",
    }


def test_theme_score_history_repair_expands_to_prior_open_sessions(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "get_open_trade_dates",
        lambda start_date, end_date, market="CN_A_SHARE": [
            "2026-09-03", "2026-09-04", "2026-09-07",
            "2026-09-08", "2026-09-09", "2026-09-10",
        ],
    )
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-10",
        universe_as_of_date="2026-09-10",
        theme_domain_ids=["demo"],
        theme_limit=3,
        analysis_universe_snapshot_id="scope-target",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [{
                    "action_id": "materialize_theme_score_history",
                    "retryable": True,
                }],
            },
        },
    )

    repair = scheduler_runs.create_quality_repair_run(
        source["run_id"], "materialize_theme_score_history"
    )

    assert repair["config"]["start_date"] == "2026-09-03"
    assert repair["config"]["end_date"] == "2026-09-10"
    assert repair["config"]["repair_action_id"] == "materialize_theme_score_history"
    assert repair["config"]["theme_limit"] == 100
    assert repair["task_names"] == [
        "stock_fact_update",
        "materialize_theme_score_history",
        "theme_stage_snapshot_update",
        "chain_opportunity_snapshot_update",
        "trade_signal_snapshot_update",
        "quality_summary",
    ]


def test_theme_score_history_warmup_runs_before_downstream_recompute(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "get_open_trade_dates",
        lambda start_date, end_date, market="CN_A_SHARE": [
            "2026-09-03", "2026-09-04", "2026-09-07",
            "2026-09-08", "2026-09-09", "2026-09-10",
        ],
    )
    captured = {}

    def warmup(**kwargs):
        captured["warmup"] = kwargs
        return {"status": "succeeded", "writes_performed": True, "future_data_used": False}

    monkeypatch.setattr(scheduler_runs, "run_historical_theme_v2_batch", warmup)
    monkeypatch.setattr(
        scheduler_runs,
        "_run_theme_stage_snapshot_update",
        lambda config=None: captured.__setitem__("stage", dict(config or {})) or {"status": "succeeded"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "_run_chain_opportunity_snapshot_update",
        lambda config=None: captured.__setitem__("chain", dict(config or {})) or {"status": "succeeded"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "_run_trade_signal_snapshot_update",
        lambda config=None: captured.__setitem__("signal", dict(config or {})) or {"status": "succeeded"},
    )
    monkeypatch.setattr(scheduler_runs, "_run_quality_summary", lambda: {})

    run = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=[
            "materialize_theme_score_history",
            "theme_stage_snapshot_update",
            "chain_opportunity_snapshot_update",
            "trade_signal_snapshot_update",
            "quality_summary",
        ],
        end_date="2026-09-10",
        theme_domain_ids=["demo"],
    )
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result["status"] == "succeeded"
    assert captured["warmup"]["start_date"] == "2026-09-03"
    assert captured["warmup"]["end_date"] == "2026-09-10"
    assert captured["warmup"]["domain_id"] == "demo"
    assert captured["stage"]["end_date"] == "2026-09-10"
    assert captured["chain"]["end_date"] == "2026-09-10"
    assert captured["signal"]["end_date"] == "2026-09-10"


def test_daily_closeout_does_not_use_stale_analysis_when_universe_fails(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    calls = {"environment": 0, "catalyst": 0, "brief": 0}
    success = lambda *args, **kwargs: {"status": "succeeded"}
    for task in ("_run_overseas_fact_update", "_run_overseas_fact_metrics_update", "_run_overseas_fact_context_linkage_update"):
        monkeypatch.setattr(scheduler_runs, task, success)
    monkeypatch.setattr(scheduler_runs, "_run_audit", success)
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_universe_daily_update",
        lambda config=None: {
            "status": "failed",
            "as_of_date": "2026-09-11",
            "error_message": "daily price source returned no rows",
        },
    )
    monkeypatch.setattr(scheduler_runs, "_run_market_universe_quality_scan", lambda config=None: {"status": "partial"})
    monkeypatch.setattr(scheduler_runs, "_run_formal_market_breadth_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_datahubco_news_daily_update", success)
    monkeypatch.setattr(scheduler_runs, "_run_financial_update", lambda config=None: {"status": "skipped"})
    monkeypatch.setattr(scheduler_runs, "_run_market_snapshot_update", success)
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_environment_update",
        lambda config=None: calls.__setitem__("environment", calls["environment"] + 1) or {"status": "succeeded"},
    )
    monkeypatch.setattr(scheduler_runs, "_run_theme_score_snapshot_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_theme_stage_snapshot_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_chain_opportunity_snapshot_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(scheduler_runs, "_run_trade_signal_snapshot_update", lambda config=None: {"status": "succeeded"})
    monkeypatch.setattr(
        scheduler_runs,
        "_run_quality_summary",
        lambda: {"market_universe_daily_v2": {"status": "failed"}},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "_run_daily_brief_update",
        lambda config=None: calls.__setitem__("brief", calls["brief"] + 1) or {"status": "succeeded"},
    )

    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        theme_domain_ids=["solar_pv"],
    )
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    summary = result["summary"]
    assert calls == {"environment": 0, "catalyst": 0, "brief": 0}
    assert summary["daily_closeout_input_gate"]["error_code"] == "daily_closeout_core_data_not_ready"
    assert summary["market_environment_update"]["status"] == "blocked"
    assert "catalyst_event_update" not in summary
    assert summary["daily_brief_update"]["error_code"] == "daily_closeout_analysis_not_ready"
    assert summary["closeout_gate"]["stages"]["data_refresh"] == "blocked"
    assert summary["closeout_gate"]["stages"]["analysis_snapshot"] == "blocked"


def test_market_universe_update_classifies_non_trading_target(monkeypatch):
    monkeypatch.setattr(
        scheduler_runs,
        "create_daily_update_job",
        lambda **kwargs: {"job_id": "universe-closed"},
    )
    monkeypatch.setattr(scheduler_runs, "execute_daily_update_job", lambda job_id: None)
    monkeypatch.setattr(
        scheduler_runs,
        "get_daily_update_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "skipped_no_trade",
            "as_of_date": None,
            "summary": {
                "target_resolution": {
                    "calendar_status": "closed",
                    "calendar_date": "2026-09-13",
                }
            },
        },
    )

    result = scheduler_runs._run_market_universe_daily_update({
        "universe_as_of_date": "2026-09-13",
    })

    assert result["status"] == "skipped_no_trade"
    assert result["quality_state"] == "not_applicable"
    assert result["root_causes"][0]["code"] == "universe.target_date_not_open"
    assert result["repair_actions"] == []


def test_market_universe_update_does_not_retry_historical_empty_source(monkeypatch):
    monkeypatch.setattr(
        scheduler_runs,
        "create_daily_update_job",
        lambda **kwargs: {"job_id": "universe-history-gap"},
    )
    monkeypatch.setattr(scheduler_runs, "execute_daily_update_job", lambda job_id: None)
    monkeypatch.setattr(
        scheduler_runs,
        "get_daily_update_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "failed",
            "as_of_date": "2026-09-10",
            "summary": {},
            "error_message": "TushareNoDataError: No rows returned for endpoint=daily",
        },
    )

    result = scheduler_runs._run_market_universe_daily_update({
        "universe_as_of_date": "2026-09-10",
    })

    assert result["quality_state"] == "source_incomplete"
    assert result["root_causes"][0]["code"] == "universe.source_no_observation"
    assert result["root_causes"][0]["retryable"] is False
    assert result["repair_actions"] == []


def test_market_universe_update_marks_current_empty_source_retryable(monkeypatch):
    target_date = (date.today() + timedelta(days=1)).isoformat()
    monkeypatch.setattr(
        scheduler_runs,
        "create_daily_update_job",
        lambda **kwargs: {"job_id": "universe-current-gap"},
    )
    monkeypatch.setattr(scheduler_runs, "execute_daily_update_job", lambda job_id: None)
    monkeypatch.setattr(
        scheduler_runs,
        "get_daily_update_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "failed",
            "as_of_date": target_date,
            "summary": {},
            "error_message": "No rows returned for endpoint=daily",
        },
    )

    result = scheduler_runs._run_market_universe_daily_update({
        "universe_as_of_date": target_date,
    })

    assert result["quality_state"] == "source_not_ready"
    assert result["root_causes"][0]["code"] == "universe.source_not_ready"
    assert result["root_causes"][0]["retryable"] is True
    assert result["repair_actions"][0]["action_id"] == "retry_market_universe"


def test_market_universe_update_marks_partial_history_as_repairable(monkeypatch):
    monkeypatch.setattr(
        scheduler_runs,
        "create_daily_update_job",
        lambda **kwargs: {"job_id": "universe-partial-history"},
    )
    monkeypatch.setattr(scheduler_runs, "execute_daily_update_job", lambda job_id: None)
    monkeypatch.setattr(
        scheduler_runs,
        "get_daily_update_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "partial",
            "as_of_date": "2026-09-10",
            "summary": {
                "stages": {
                    "history_state": {
                        "status": "partial",
                        "quality_status": "partial",
                        "failed_dates": ["2026-09-09"],
                    }
                }
            },
        },
    )

    result = scheduler_runs._run_market_universe_daily_update({
        "universe_as_of_date": "2026-09-10",
    })

    assert result["quality_state"] == "source_incomplete"
    assert result["root_causes"][0]["code"] == "universe.historical_state_incomplete"
    assert result["repair_actions"][0]["action_id"] == "retry_market_universe"


def test_core_daily_universe_update_retries_partial_once(monkeypatch):
    calls = []
    states = iter([
        {
            "job_id": "universe-retry",
            "status": "partial",
            "as_of_date": "2026-09-10",
            "summary": {"stages": {"history_state": {"status": "partial"}}},
        },
        {
            "job_id": "universe-retry",
            "status": "succeeded",
            "as_of_date": "2026-09-10",
            "snapshot_id": "uv-retry",
            "summary": {"target_date": "2026-09-10"},
        },
    ])
    monkeypatch.setattr(
        scheduler_runs,
        "create_daily_update_job",
        lambda **kwargs: {"job_id": "universe-retry"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "execute_daily_update_job",
        lambda job_id: calls.append(job_id),
    )
    monkeypatch.setattr(scheduler_runs, "get_daily_update_job", lambda job_id: next(states))

    result = scheduler_runs._run_market_universe_daily_update({
        "profile": "core_daily",
        "universe_as_of_date": "2026-09-10",
        "universe_daily_dry_run": False,
    })

    assert calls == ["universe-retry", "universe-retry"]
    assert result["status"] == "succeeded"
    assert result["automatic_retry"] == {
        "enabled": True,
        "attempted": True,
        "rounds": 1,
        "before_status": "partial",
        "after_status": "succeeded",
        "job_id": "universe-retry",
        "skipped_reason": None,
    }


def test_core_daily_universe_update_does_not_retry_historical_empty_source(monkeypatch):
    calls = []
    monkeypatch.setattr(
        scheduler_runs,
        "create_daily_update_job",
        lambda **kwargs: {"job_id": "universe-history-no-observation"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "execute_daily_update_job",
        lambda job_id: calls.append(job_id),
    )
    monkeypatch.setattr(
        scheduler_runs,
        "get_daily_update_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "failed",
            "as_of_date": "2026-09-10",
            "summary": {},
            "error_message": "TushareNoDataError: no rows returned for endpoint=daily",
        },
    )

    result = scheduler_runs._run_market_universe_daily_update({
        "profile": "core_daily",
        "universe_as_of_date": "2026-09-10",
        "universe_daily_dry_run": False,
    })

    assert calls == ["universe-history-no-observation"]
    assert result["automatic_retry"]["attempted"] is False
    assert result["automatic_retry"]["skipped_reason"] == "historical_source_no_observation"


def test_daily_closeout_marks_non_trading_target_not_applicable_and_skips_downstream(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    success = lambda *args, **kwargs: {"status": "succeeded"}
    monkeypatch.setattr(scheduler_runs, "_run_audit", success)
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_universe_daily_update",
        lambda config=None: {
            "status": "skipped_no_trade",
            "quality_state": "not_applicable",
            "as_of_date": "2026-09-13",
            "root_causes": [{
                "code": "universe.target_date_not_open",
                "layer": "date_scope",
                "message": "closed",
                "retryable": False,
                "blocking": False,
            }],
        },
    )
    downstream = [
        "_run_market_universe_quality_scan",
        "_run_formal_market_breadth_update",
        "_run_datahubco_news_daily_update",
        "_run_financial_update",
        "_run_market_snapshot_update",
        "_run_market_environment_update",
        "_run_theme_score_snapshot_update",
        "_run_theme_stage_snapshot_update",
        "_run_chain_opportunity_snapshot_update",
        "_run_trade_signal_snapshot_update",
        "_run_quality_gap_review",
        "_run_daily_brief_update",
        "_run_quality_summary",
    ]
    for name in downstream:
        monkeypatch.setattr(
            scheduler_runs,
            name,
            lambda *args, _name=name, **kwargs: (_ for _ in ()).throw(
                AssertionError(f"non-trading closeout should skip {_name}")
            ),
        )

    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        end_date="2026-09-13",
        universe_as_of_date="2026-09-13",
    )
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    assert result["status"] == "succeeded"
    summary = result["summary"]
    assert summary["daily_closeout_input_gate"]["status"] == "not_applicable"
    assert summary["closeout_gate"]["status"] == "not_applicable"
    assert summary["closeout_gate"]["stages"] == {
        "data_refresh": "not_applicable",
        "gap_review": "not_applicable",
        "analysis_snapshot": "not_applicable",
        "daily_brief": "not_applicable",
    }


def test_daily_closeout_stability_assessment_allows_explained_partial(monkeypatch):
    def build_run(trade_date: str, *, partial: bool = False, scope_ready: bool = True):
        stage_status = "partial" if partial else "passed"
        gate_status = "partial" if partial else "passed"
        return {
            "run_id": f"closeout-{trade_date}",
            "status": "partial" if partial else "succeeded",
            "config": {"profile": "daily_closeout", "universe_as_of_date": trade_date},
            "summary": {
                "closeout_gate": {
                    "status": gate_status,
                    "stages": {
                        "data_refresh": stage_status,
                        "gap_review": "passed",
                        "analysis_snapshot": "passed",
                        "daily_brief": "passed",
                    },
                    "attention_items": ["data_refresh_partial"] if partial else [],
                },
                "analysis_scope_gate": {
                    "status": "ready" if scope_ready else "blocked",
                    "universe_snapshot_id": f"uv-{trade_date}",
                },
            },
        }

    monkeypatch.setattr(
        scheduler_rollout,
        "list_pipeline_runs",
        lambda limit: [
            build_run("2026-09-07"),
            build_run("2026-09-04", partial=True),
            build_run("2026-09-03"),
        ],
    )
    monkeypatch.setattr(
        scheduler_rollout,
        "get_open_trade_dates",
        lambda start_date, end_date, market="CN_A_SHARE": [
            "2026-09-03",
            "2026-09-04",
            "2026-09-07",
        ],
    )

    result = scheduler_rollout.get_daily_closeout_stability_assessment()

    assert result["status"] == "ready_for_manual_review"
    assert result["operational_qualifying_date_count"] == 3
    assert result["strict_qualifying_date_count"] == 2
    assert result["partial_dates"] == ["2026-09-04"]
    assert result["auto_enable_allowed"] is False


def test_daily_closeout_stability_assessment_uses_official_scope_and_does_not_retry_missing_date(monkeypatch):
    def build_run(trade_date: str):
        return {
            "run_id": f"closeout-{trade_date}",
            "status": "partial",
            "config": {"profile": "daily_closeout", "universe_as_of_date": trade_date},
            "summary": {
                "closeout_gate": {
                    "status": "partial",
                    "stages": {
                        "data_refresh": "partial",
                        "gap_review": "passed",
                        "analysis_snapshot": "partial",
                        "daily_brief": "partial",
                    },
                },
                "analysis_scope_gate": {
                    "status": "ready",
                    "universe_snapshot_id": f"uv-{trade_date}",
                },
            },
        }

    monkeypatch.setattr(
        scheduler_rollout,
        "list_pipeline_runs",
        lambda limit: [build_run("2026-09-10"), build_run("2026-09-09")],
    )
    monkeypatch.setattr(
        scheduler_rollout,
        "get_official_history_scope",
        lambda market="CN_A_SHARE": {"end_date": "2026-09-10"},
    )
    monkeypatch.setattr(
        scheduler_rollout,
        "get_open_trade_dates",
        lambda start_date, end_date, market="CN_A_SHARE": [
            "2026-09-08",
            "2026-09-09",
            "2026-09-10",
        ],
    )

    result = scheduler_rollout.get_daily_closeout_stability_assessment()

    assert result["status"] == "observing"
    assert result["official_scope_end_date"] == "2026-09-10"
    assert result["missing_dates"] == ["2026-09-08"]
    assert result["next_actions"] == ["run_next_daily_closeout"]


def test_daily_closeout_stability_assessment_blocks_scope_failure(monkeypatch):
    run = {
        "run_id": "closeout-2026-09-07",
        "status": "succeeded",
        "config": {"profile": "daily_closeout", "universe_as_of_date": "2026-09-07"},
        "summary": {
            "closeout_gate": {
                "status": "blocked",
                "stages": {
                    "data_refresh": "passed",
                    "gap_review": "passed",
                    "analysis_snapshot": "blocked",
                    "daily_brief": "partial",
                },
                "blocking_reasons": ["analysis_snapshot_blocked"],
            },
            "analysis_scope_gate": {
                "status": "blocked",
                "error_code": "analysis_universe_scope_not_strict",
            },
        },
    }
    monkeypatch.setattr(scheduler_rollout, "list_pipeline_runs", lambda limit: [run])
    monkeypatch.setattr(
        scheduler_rollout,
        "get_open_trade_dates",
        lambda start_date, end_date, market="CN_A_SHARE": ["2026-09-07"],
    )

    result = scheduler_rollout.get_daily_closeout_stability_assessment()

    assert result["status"] == "blocked"
    assert result["failed_dates"] == ["2026-09-07"]
    assert result["evaluations"][0]["analysis_scope_error"] == "analysis_universe_scope_not_strict"

def test_market_breadth_task_writes_valid_snapshot(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "get_market_breadth",
        lambda **kwargs: {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/spot", "latest_date": "2026-08-01"},
                "records": [{
                    "date": "2026-08-01",
                    "amount": 603100000000,
                    "up_count": 3200,
                    "down_count": 1800,
                    "limit_up_count": 57,
                    "limit_down_count": 9,
                }],
            },
        },
    )
    result = scheduler_runs._run_market_breadth_update()
    assert result["status"] == "succeeded"
    assert result["write"]["written_count"] == 1


def test_market_breadth_task_retries_transient_source_failure(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    responses = iter([
        {
            "ok": False,
            "data": {
                "source": {"source_id": "fake/sina", "latest_date": "2026-08-01"},
                "records": [],
            },
            "error": "JSONDecodeError",
        },
        {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/sina", "latest_date": "2026-08-01"},
                "records": [{
                    "date": "2026-08-01",
                    "amount": 603100000000,
                    "up_count": 3200,
                    "down_count": 1800,
                    "limit_up_count": 57,
                    "limit_down_count": 9,
                }],
            },
        },
    ])
    monkeypatch.setattr(scheduler_runs, "get_market_breadth", lambda **kwargs: next(responses))
    monkeypatch.setattr(scheduler_runs.time, "sleep", lambda _: None)

    result = scheduler_runs._run_market_breadth_update()

    assert result["status"] == "succeeded"
    assert result["write"]["written_count"] == 1


def test_market_breadth_task_blocks_unapproved_source_when_governed(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "get_market_breadth",
        lambda **kwargs: {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/spot", "latest_date": "2026-08-01"},
                "records": [{
                    "date": "2026-08-01",
                    "amount": 603100000000,
                    "up_count": 3200,
                    "down_count": 1800,
                }],
            },
        },
    )
    monkeypatch.setattr(
        scheduler_runs,
        "require_approved_baseline",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            SourceBaselineGateError(
                "source_not_approved",
                "fake/spot is not approved",
                category="broken_board",
                source_id="fake/spot",
            )
        ),
    )
    monkeypatch.setattr(
        scheduler_runs,
        "upsert_market_breadth_records",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("governed writes must stop before the fact table write")
        ),
    )

    result = scheduler_runs._run_market_breadth_update({"enforce_source_baseline": True})

    assert result["status"] == "blocked"
    assert result["error_code"] == "source_not_approved"
    assert result["source_id"] == "fake/spot"


def test_formal_market_breadth_task_preserves_legacy_and_supports_explicit_core_mode(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    legacy = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=["quality_summary"],
        profile="legacy",
    )
    assert "market_breadth_formal_update" not in legacy["task_names"]
    scheduler_runs.execute_daily_run(legacy["run_id"])

    captured: dict[str, object] = {}
    monkeypatch.setattr(
        scheduler_runs,
        "fetch_and_write_market_breadth",
        lambda trade_date, enforce_baseline: captured.update({
            "trade_date": trade_date,
            "enforce_baseline": enforce_baseline,
        }) or {
            "status": "succeeded",
            "quality_status": "partial",
            "trade_date": trade_date,
        },
    )
    run = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=["quality_summary"],
        profile="core_daily",
        end_date="2026-08-07",
        universe_daily_dry_run=False,
        enforce_source_baseline=True,
        formal_market_breadth_write=True,
    )
    assert "market_breadth_formal_update" in run["task_names"]
    assert run["task_names"].index("market_breadth_formal_update") < run["task_names"].index("quality_summary")
    result = scheduler_runs._run_formal_market_breadth_update({
        "end_date": "2026-08-07",
        "universe_daily_dry_run": False,
        "enforce_source_baseline": True,
    })

    assert captured == {"trade_date": "2026-08-07", "enforce_baseline": True}
    assert result["status"] == "succeeded"


def test_formal_market_breadth_task_blocks_when_universe_stage_did_not_succeed(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "_run_formal_market_breadth_update",
        lambda _config: {"status": "succeeded"},
    )
    run = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=["market_universe_daily_update", "market_breadth_formal_update"],
        profile="legacy",
        universe_daily_dry_run=False,
        enforce_source_baseline=True,
    )
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_universe_daily_update",
        lambda _config: {"status": "partial"},
    )
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    assert result["summary"]["market_breadth_formal_update"]["status"] == "blocked"
    assert result["summary"]["market_breadth_formal_update"]["error_code"] == "universe_stage_not_succeeded"


def test_financial_update_task_reuses_coverage_gap_executor(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return {"job_id": "financial-job-1", "status": "queued", "total_count": 3}

    monkeypatch.setattr(scheduler_runs, "create_financial_coverage_gap_job", fake_create)
    monkeypatch.setattr(scheduler_runs, "execute_coverage_gap_job", lambda job_id: captured.update({"executed": job_id}))
    monkeypatch.setattr(
        scheduler_runs,
        "get_coverage_gap_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "succeeded",
            "total_count": 3,
            "summary": {"request_count": 3, "rows_written": 6},
        },
    )

    run = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=["financial_update"],
        max_retries=2,
        financial_as_of="2026-08-03",
        financial_start_period="2025-09-30",
        financial_end_period="2025-12-31",
        financial_max_symbols=3,
    )
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    assert result["status"] == "succeeded"
    assert result["summary"]["financial_update"]["job_id"] == "financial-job-1"
    assert result["summary"]["financial_update"]["external_request_count"] == 3
    assert captured == {
        "as_of": "2026-08-03",
        "start_period": "2025-09-30",
        "end_period": "2025-12-31",
        "max_symbols": 3,
        "max_retries": 2,
        "executed": "financial-job-1",
    }


def test_financial_update_task_skips_clean_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "create_financial_coverage_gap_job",
        lambda **kwargs: (_ for _ in ()).throw(ValueError("No financial coverage gap in the requested scope")),
    )

    run = scheduler_runs.create_daily_run(symbols=[], task_names=["financial_update"])
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    assert result["status"] == "succeeded"
    assert result["summary"]["financial_update"]["status"] == "skipped"
    assert result["summary"]["financial_update"]["external_request_count"] == 0


def test_financial_update_task_skips_scope_with_only_confirmed_boundaries(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "create_financial_coverage_gap_job",
        lambda **kwargs: (_ for _ in ()).throw(
            ValueError("No repairable financial stock gap in the requested scope")
        ),
    )

    result = scheduler_runs._run_financial_update({"financial_mode": "daily_incremental"})

    assert result["status"] == "skipped"
    assert result["external_request_count"] == 0


def test_core_daily_financial_update_uses_latest_due_period_and_bounded_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}
    monkeypatch.setattr(
        scheduler_runs,
        "get_financial_coverage",
        lambda **kwargs: {
            "report_periods": [
                {"report_period": "2025-12-31"},
                {"report_period": "2026-03-31"},
            ],
            "detail_count": 2,
        },
    )
    monkeypatch.setattr(
        scheduler_runs,
        "create_financial_coverage_gap_job",
        lambda **kwargs: captured.update(kwargs) or {"job_id": "financial-job-daily", "status": "queued", "total_count": 500},
    )
    monkeypatch.setattr(scheduler_runs, "execute_coverage_gap_job", lambda job_id: captured.update(executed=job_id))
    monkeypatch.setattr(
        scheduler_runs,
        "get_coverage_gap_job",
        lambda job_id: {"job_id": job_id, "status": "succeeded", "summary": {"request_count": 500}},
    )

    result = scheduler_runs._run_financial_update({
        "financial_mode": "daily_incremental",
        "financial_max_symbols": 5000,
        "max_retries": 1,
    })

    assert result["status"] == "succeeded"
    assert captured["start_period"] == "2026-03-31"
    assert captured["end_period"] == "2026-03-31"
    assert captured["max_symbols"] == 500
    assert captured["executed"] == "financial-job-daily"


def test_daily_closeout_financial_update_retries_partial_job_once(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    executed = []
    states = iter([
        {
            "job_id": "financial-retry",
            "status": "partial",
            "total_count": 2,
            "summary": {"request_count": 2, "coverage_after": {"missing_overdue_count": 1}},
        },
        {
            "job_id": "financial-retry",
            "status": "succeeded",
            "total_count": 2,
            "summary": {
                "request_count": 2,
                "coverage_after": {
                    "missing_overdue_count": 0,
                    "reported_incomplete_count": 0,
                },
            },
        },
    ])
    monkeypatch.setattr(
        scheduler_runs,
        "create_financial_coverage_gap_job",
        lambda **kwargs: {"job_id": "financial-retry", "status": "queued", "total_count": 2},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "execute_coverage_gap_job",
        lambda job_id: executed.append(job_id),
    )
    monkeypatch.setattr(scheduler_runs, "get_coverage_gap_job", lambda job_id: next(states))

    result = scheduler_runs._run_financial_update({
        "profile": "daily_closeout",
        "financial_mode": "full_gap_refill",
        "financial_as_of": "2026-09-10",
        "financial_start_period": "2026-06-30",
        "financial_end_period": "2026-06-30",
    })

    assert executed == ["financial-retry", "financial-retry"]
    assert result["status"] == "succeeded"
    assert result["automatic_retry"]["attempted"] is True
    assert result["automatic_retry"]["after_status"] == "succeeded"


def test_financial_update_marks_reported_incomplete_as_manual_review(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    executed = []
    monkeypatch.setattr(
        scheduler_runs,
        "create_financial_coverage_gap_job",
        lambda **kwargs: {"job_id": "financial-incomplete", "status": "queued"},
    )
    monkeypatch.setattr(scheduler_runs, "execute_coverage_gap_job", lambda job_id: executed.append(job_id))
    monkeypatch.setattr(
        scheduler_runs,
        "get_coverage_gap_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "partial",
            "summary": {
                "coverage_after": {
                    "missing_overdue_stock_codes": [],
                    "reported_incomplete_count": 50,
                },
            },
        },
    )
    monkeypatch.setattr(
        scheduler_runs,
        "sync_financial_exception_cases",
        lambda *args, **kwargs: {"cases": []},
    )

    result = scheduler_runs._run_financial_update({"profile": "daily_closeout"})

    cause = next(item for item in result["root_causes"] if item["code"] == "financial.reported_incomplete")
    assert cause["retryable"] is False
    assert cause["action_id"] == "review_financial_fields"
    assert executed == ["financial-incomplete"]
    assert result["automatic_retry"]["skipped_reason"] == "known_exception_or_reported_incomplete"


def test_optional_market_universe_update_task_is_opt_in(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return {"job_id": "universe-job-1", "status": "queued"}

    monkeypatch.setattr(scheduler_runs, "create_daily_update_job", fake_create)
    monkeypatch.setattr(scheduler_runs, "execute_daily_update_job", lambda job_id: captured.update(executed=job_id))
    monkeypatch.setattr(
        scheduler_runs,
        "get_daily_update_job",
        lambda job_id: {
            "job_id": job_id,
            "status": "partial",
            "as_of_date": "2026-08-07",
            "snapshot_id": None,
            "summary": {"quality_status": "partial"},
            "error_message": None,
        },
    )

    run = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=["market_universe_daily_update"],
        universe_daily_dry_run=True,
    )
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    assert result["status"] == "partial"
    assert result["summary"]["market_universe_daily_update"]["job_id"] == "universe-job-1"
    assert captured["dry_run"] is True
    assert captured["executed"] == "universe-job-1"


def test_core_daily_profile_replaces_duplicate_universe_stages(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="core_daily",
    )

    assert run["config"]["profile"] == "core_daily"
    assert run["config"]["formal_market_breadth_write"] is True
    assert run["config"]["formal_market_breadth_mode"] == "core_daily_default"
    assert run["config"]["universe_daily_dry_run"] is False
    assert run["config"]["universe_scan_scope"] == "target_day"
    assert run["config"]["enforce_source_baseline"] is True
    assert run["task_names"][:4] == [
        "source_audit_fast",
        "market_universe_daily_update",
        "market_breadth_formal_update",
        "market_universe_quality_scan",
    ]
    assert "stock_basic_update" not in run["task_names"]
    assert "stock_daily_update" not in run["task_names"]
    assert "market_breadth_update" not in run["task_names"]
    assert run["task_names"].count("quality_summary") == 1


def test_core_daily_explicit_false_keeps_formal_writer_disabled(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="core_daily",
        formal_market_breadth_write=False,
    )

    assert run["config"]["formal_market_breadth_write"] is False
    assert run["config"]["formal_market_breadth_mode"] == "disabled"
    assert run["config"]["universe_daily_dry_run"] is True
    assert "market_breadth_formal_update" not in run["task_names"]


def test_formal_writer_always_enforces_source_baseline(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="daily_closeout",
        formal_market_breadth_write=True,
    )

    assert run["config"]["formal_market_breadth_write"] is True
    assert run["config"]["enforce_source_baseline"] is True
    assert run["config"]["formal_market_breadth_mode"] == "explicit"


def test_core_daily_passes_resolved_universe_date_to_formal_writer(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured: dict[str, object] = {}
    monkeypatch.setattr(scheduler_runs, "_run_audit", lambda: {"status": "succeeded"})
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_universe_daily_update",
        lambda _config: {"status": "succeeded", "as_of_date": "2026-08-12"},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "_run_market_universe_quality_scan",
        lambda _config: {"status": "succeeded", "summary": {"overall_quality_status": "passed"}},
    )
    monkeypatch.setattr(scheduler_runs, "_run_quality_summary", lambda: {"status": "succeeded"})

    def fake_formal(config):
        captured.update(config)
        return {"status": "succeeded", "trade_date": config["universe_as_of_date"]}

    monkeypatch.setattr(scheduler_runs, "_run_formal_market_breadth_update", fake_formal)
    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="core_daily",
        task_names=["market_universe_daily_update", "quality_summary"],
        universe_daily_dry_run=False,
        enforce_source_baseline=True,
    )

    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    assert result["status"] == "succeeded"
    assert captured["universe_as_of_date"] == "2026-08-12"
    assert result["summary"]["market_breadth_formal_update"]["trade_date"] == "2026-08-12"


def test_optional_quality_scan_can_create_audit_retries(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}
    scan = {
        "job_id": "scan-job-1",
        "status": "succeeded",
        "summary": {"overall_quality_status": "attention", "retryable_dates": ["2026-08-06"]},
        "error_message": None,
    }
    monkeypatch.setattr(
        scheduler_runs,
        "create_daily_quality_scan_job",
        lambda **kwargs: captured.update(scan_create=kwargs) or scan,
    )
    monkeypatch.setattr(scheduler_runs, "execute_daily_quality_scan_job", lambda job_id: captured.update(scan_execute=job_id))
    monkeypatch.setattr(scheduler_runs, "get_daily_quality_scan_job", lambda job_id: scan)
    monkeypatch.setattr(
        scheduler_runs,
        "create_retry_jobs_from_daily_quality_scan",
        lambda *args, **kwargs: captured.update(retry_create=(args, kwargs))
        or {"retry_jobs_created": [{"job_id": "retry-job-1"}], "retry_skipped_active_dates": []},
    )
    monkeypatch.setattr(
        scheduler_runs,
        "execute_retry_jobs_and_refresh_scan",
        lambda scan_job_id, jobs: captured.update(
            retry_scan=scan_job_id,
            retry_execute=[job["job_id"] for job in jobs],
        ) or scan,
    )

    run = scheduler_runs.create_daily_run(
        symbols=[],
        task_names=["market_universe_quality_scan"],
        universe_auto_retry=True,
        universe_retry_dry_run=True,
    )
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])

    assert result is not None
    assert result["status"] == "partial"
    assert captured["scan_execute"] == "scan-job-1"
    assert captured["retry_create"][1]["dry_run"] is True
    assert captured["retry_scan"] == "scan-job-1"
    assert captured["retry_execute"] == ["retry-job-1"]


def test_core_quality_scan_persists_target_day_gate(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}
    scan = {
        "job_id": "scan-target-1",
        "status": "succeeded",
        "summary": {
            "overall_quality_status": "passed",
            "target_dates": ["2026-08-13"],
            "date_results": [
                {
                    "as_of_date": "2026-08-13",
                    "quality_status": "passed",
                    "strict_ready": True,
                    "blocking_reasons": [],
                }
            ],
        },
        "error_message": None,
    }
    monkeypatch.setattr(
        scheduler_runs,
        "create_daily_quality_scan_job",
        lambda **kwargs: captured.update(scan_create=kwargs) or scan,
    )
    monkeypatch.setattr(scheduler_runs, "execute_daily_quality_scan_job", lambda job_id: None)
    monkeypatch.setattr(scheduler_runs, "get_daily_quality_scan_job", lambda job_id: scan)

    result = scheduler_runs._run_market_universe_quality_scan(
        {
            "profile": "core_daily",
            "universe_as_of_date": "2026-08-13",
            "universe_market": "A_SHARE",
            "universe_scan_scope": "target_day",
        }
    )

    assert captured["scan_create"] == {
        "start_date": "2026-08-13",
        "end_date": "2026-08-13",
        "market": "A_SHARE",
        "max_dates": 1,
    }
    assert result["status"] == "succeeded"
    assert result["summary"]["scan_scope"] == "target_day"
    assert result["summary"]["target_gate"]["passed"] is True


def test_stock_basic_update_is_explicit_and_writes_quality(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "get_stock_basic",
        lambda **kwargs: {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/stock_basic", "latest_date": "2026-08-03"},
                "records": [
                    {"stock_code": "000001.SZ", "stock_name": "Ping An", "list_status": "L", "list_date": "20100101"},
                    {"stock_code": "600519.SH", "stock_name": "Moutai", "list_status": "L", "list_date": "20010827"},
                ],
            },
        },
    )

    result = scheduler_runs._run_stock_basic_update()

    assert result["status"] == "succeeded"
    assert result["write"]["written_count"] == 2
    assert result["missing_name_count"] == 0
    assert result["source_id"] == "fake/stock_basic"
