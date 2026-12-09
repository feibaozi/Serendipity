from types import SimpleNamespace

from app.market_universe import choice_sector_daily_update as choice_daily
from app.scheduler import runs as scheduler_runs


def test_choice_daily_update_skips_closed_date(monkeypatch):
    monkeypatch.setattr(choice_daily, "get_open_trade_dates", lambda *args, **kwargs: [])
    client_called = False

    def load_client():
        nonlocal client_called
        client_called = True
        return object()

    monkeypatch.setattr(choice_daily, "_load_choice_client", load_client)
    result = choice_daily.run_choice_sector_daily_update(as_of_date="2026-09-13")

    assert result["status"] == "not_applicable"
    assert result["error_code"] == "target_date_not_open"
    assert client_called is False


def test_choice_daily_update_persists_traversal_result(monkeypatch):
    monkeypatch.setattr(
        choice_daily,
        "get_open_trade_dates",
        lambda *args, **kwargs: ["2026-09-10"],
    )
    records = [{"board_code": "004001", "board_name": "农林牧渔", "kind": "industry_l1"}]
    monkeypatch.setattr(choice_daily, "load_choice_sector_catalog", lambda: records)
    monkeypatch.setattr(choice_daily, "load_stock_master", lambda: {"000001": {}})
    client = SimpleNamespace(
        start=lambda _options: SimpleNamespace(ErrorCode=0, ErrorMsg="success"),
        stop=lambda: None,
    )
    monkeypatch.setattr(choice_daily, "_load_choice_client", lambda: client)
    traversal_summary = {
        "overall_status": "passed",
        "catalog_count": 1,
        "request_count": 1,
        "confirmed_empty_count": 0,
        "unresolved_empty_count": 0,
        "unresolved_failure_count": 0,
    }
    monkeypatch.setattr(
        choice_daily,
        "run_choice_sector_traversal",
        lambda *args, **kwargs: ([{"sector_code": "004001"}], {}, traversal_summary),
    )
    captured = {}

    def persist(facts, **kwargs):
        captured.update({"facts": facts, **kwargs})
        return {"status": "written", "fact_count": len(facts)}

    monkeypatch.setattr(choice_daily, "persist_choice_sector_facts", persist)
    result = choice_daily.run_choice_sector_daily_update(
        as_of_date="20260910",
        write=True,
        max_retries=2,
    )

    assert result["status"] == "succeeded"
    assert result["quality_status"] == "passed"
    assert result["catalog_count"] == 1
    assert captured["write"] is True
    assert captured["verification_overrides"] == {}
    assert captured["source_run_id"].startswith("choice-sector-daily-")


def test_choice_daily_update_returns_structured_login_failure(monkeypatch):
    monkeypatch.setattr(
        choice_daily,
        "get_open_trade_dates",
        lambda *args, **kwargs: ["2026-09-10"],
    )
    monkeypatch.setattr(
        choice_daily,
        "load_choice_sector_catalog",
        lambda: [{"board_code": "004001", "board_name": "农林牧渔", "kind": "industry_l1"}],
    )
    monkeypatch.setattr(choice_daily, "load_stock_master", lambda: {})
    monkeypatch.setattr(
        choice_daily,
        "get_choice_sector_coverage",
        lambda **kwargs: {"status": "blocked", "missing_sector_count": 1},
    )
    monkeypatch.setattr(
        choice_daily,
        "_load_choice_client",
        lambda: SimpleNamespace(
            start=lambda _options: SimpleNamespace(ErrorCode=401, ErrorMsg="unauthorized"),
            stop=lambda: None,
        ),
    )

    result = choice_daily.run_choice_sector_daily_update(as_of_date="2026-09-10")

    assert result["status"] == "blocked"
    assert result["error_code"] == "choice_login_failed"
    assert result["root_causes"][0]["code"] == "choice_sector.source_unavailable"


def test_choice_daily_login_timeout_degrades_when_same_day_observation_is_complete(monkeypatch):
    monkeypatch.setattr(
        choice_daily,
        "get_open_trade_dates",
        lambda *args, **kwargs: ["2026-09-10"],
    )
    monkeypatch.setattr(
        choice_daily,
        "load_choice_sector_catalog",
        lambda: [{"board_code": "004001", "board_name": "农林牧渔", "kind": "industry_l1"}],
    )
    monkeypatch.setattr(choice_daily, "load_stock_master", lambda: {})
    monkeypatch.setattr(
        choice_daily,
        "_load_choice_client",
        lambda: SimpleNamespace(
            start=lambda _options: SimpleNamespace(ErrorCode=500, ErrorMsg="network connection timeout"),
            stop=lambda: None,
        ),
    )
    monkeypatch.setattr(
        choice_daily,
        "get_choice_sector_coverage",
        lambda **kwargs: {
            "status": "verified",
            "missing_sector_count": 0,
            "as_of_date": "2026-09-10",
        },
    )

    result = choice_daily.run_choice_sector_daily_update(as_of_date="2026-09-10")

    assert result["status"] == "partial"
    assert result["same_day_observation_retained"] is True
    assert result["root_causes"][0]["blocking"] is False


def test_choice_daily_timeout_degrades_when_same_day_observation_is_complete(monkeypatch):
    monkeypatch.setattr(
        choice_daily,
        "get_open_trade_dates",
        lambda *args, **kwargs: ["2026-09-10"],
    )
    records = [{"board_code": "004001", "board_name": "农林牧渔", "kind": "industry_l1"}]
    monkeypatch.setattr(choice_daily, "load_choice_sector_catalog", lambda: records)
    monkeypatch.setattr(choice_daily, "load_stock_master", lambda: {})
    client = SimpleNamespace(
        start=lambda _options: SimpleNamespace(ErrorCode=0, ErrorMsg="success"),
        stop=lambda: None,
    )
    monkeypatch.setattr(choice_daily, "_load_choice_client", lambda: client)
    monkeypatch.setattr(
        choice_daily,
        "run_choice_sector_traversal",
        lambda *args, **kwargs: (
            [{"sector_code": "004001", "as_of_date": "2026-09-10"}],
            {},
            {
                "overall_status": "blocked",
                "unresolved_failure_count": 1,
                "timeout_count": 1,
                "max_attempts_per_request": 3,
            },
        ),
    )
    monkeypatch.setattr(
        choice_daily,
        "persist_choice_sector_facts",
        lambda *args, **kwargs: {"status": "written", "fact_count": 1},
    )
    monkeypatch.setattr(
        choice_daily,
        "get_choice_sector_coverage",
        lambda **kwargs: {
            "status": "verified",
            "missing_sector_count": 0,
            "as_of_date": "2026-09-10",
        },
    )

    result = choice_daily.run_choice_sector_daily_update(as_of_date="2026-09-10")

    assert result["status"] == "partial"
    assert result["same_day_observation_retained"] is True
    assert result["root_causes"][0]["blocking"] is False
    assert "暂时超时" in result["root_causes"][0]["message"]


def test_scheduler_choice_task_binds_target_and_dry_run(monkeypatch):
    captured = {}

    def fake_update(**kwargs):
        captured.update(kwargs)
        return {"status": "succeeded"}

    monkeypatch.setattr(scheduler_runs, "run_choice_sector_daily_update", fake_update)
    result = scheduler_runs._run_choice_sector_membership_update(
        {
            "universe_as_of_date": "2026-09-10",
            "choice_sector_dry_run": True,
            "choice_sector_max_retries": 1,
        }
    )

    assert result["status"] == "succeeded"
    assert captured == {
        "as_of_date": "2026-09-10",
        "write": False,
        "max_retries": 1,
    }


def test_core_daily_default_includes_choice_membership_after_quality_scan(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scheduler.db")
    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="core_daily",
    )

    tasks = run["task_names"]
    assert tasks[tasks.index("market_universe_quality_scan") + 1] == scheduler_runs.CHOICE_SECTOR_TASK
    assert tasks[tasks.index(scheduler_runs.CHOICE_SECTOR_TASK) + 1] == scheduler_runs.CHOICE_SECTOR_CANONICAL_TASK
    assert tasks.count(scheduler_runs.CHOICE_SECTOR_TASK) == 1
    assert tasks.count(scheduler_runs.CHOICE_SECTOR_CANONICAL_TASK) == 1


def test_core_daily_explicit_task_list_does_not_add_choice_membership(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scheduler.db")
    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="core_daily",
        task_names=["market_universe_daily_update", "quality_summary"],
    )

    assert scheduler_runs.CHOICE_SECTOR_TASK not in run["task_names"]


def test_core_daily_empty_task_list_uses_default_choice_schedule(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scheduler.db")
    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="core_daily",
        task_names=[],
    )

    assert scheduler_runs.CHOICE_SECTOR_TASK in run["task_names"]


def test_create_daily_run_derives_choice_dry_run_from_universe_dry_run(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scheduler.db")
    run = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="core_daily",
        universe_daily_dry_run=True,
    )

    assert run["config"]["choice_sector_dry_run"] is True


def test_choice_repair_action_is_registered_and_forces_write(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scheduler.db")
    source = scheduler_runs.create_daily_run(
        symbols=[],
        full_market=True,
        profile="core_daily",
        end_date="2026-09-10",
    )
    scheduler_runs._update_run(
        source["run_id"],
        status="partial",
        summary_json={
            "closeout_gate": {
                "repair_actions": [
                    {
                        "action_id": "retry_choice_sector_membership",
                        "retryable": True,
                    }
                ]
            }
        },
    )

    repair = scheduler_runs.create_quality_repair_run(
        source["run_id"],
        "retry_choice_sector_membership",
    )

    assert repair["task_names"] == [scheduler_runs.CHOICE_SECTOR_TASK, "quality_summary"]
    assert repair["config"]["choice_sector_as_of_date"] == "2026-09-10"
    assert repair["config"]["choice_sector_dry_run"] is False
