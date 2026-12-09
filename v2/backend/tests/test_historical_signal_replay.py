from pathlib import Path

from app.db import connection
from app.signals.historical_replay import (
    list_historical_signal_replay_results,
    run_historical_signal_replay,
)
from app.signals.trade_execution import persist_trade_signal_snapshot
from app.data_history.stock_daily import upsert_stock_daily_records
from app.scheduler import runs as scheduler_runs


def test_historical_signal_replay_is_date_scoped_and_idempotent(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "replay.db")
    monkeypatch.setattr(
        "app.signals.historical_replay.get_open_trade_dates",
        lambda start, end, market: ["2026-08-01", "2026-08-04"],
    )
    persist_trade_signal_snapshot(
        "000001",
        {
            "score_version": "trade_signal_rule_v1",
            "score_schema_version": "score_v2_protocol_v1",
            "as_of": "2026-08-01T15:00:00+08:00",
            "total_score": 82,
            "action_label": "candidate",
            "context": {"domain_id": "demo", "theme_id": "theme-a"},
        },
        stock_name="Test Stock",
        domain_id="demo",
        theme_id="theme-a",
    )
    upsert_stock_daily_records(
        [
            {"trade_date": "2026-08-04", "stock_code": "000001", "open": 10, "close": 10.5},
            {"trade_date": "2026-08-05", "stock_code": "000001", "open": 10.5, "close": 11},
        ],
        source_id="test/daily",
        quality_status="passed",
    )

    first = run_historical_signal_replay(
        run_id="replay-run-1",
        start_date="2026-08-01",
        end_date="2026-08-05",
        domain_ids=["demo"],
        horizons=[1],
    )
    second = run_historical_signal_replay(
        run_id="replay-run-2",
        start_date="2026-08-01",
        end_date="2026-08-05",
        domain_ids=["demo"],
        horizons=[1],
    )

    assert first["signal_snapshot_count"] == 1
    assert first["date_result_count"] == 2
    assert first["succeeded_date_count"] == 1
    assert first["blocked_date_count"] == 1
    assert second["signal_snapshot_count"] == 1
    rows = list_historical_signal_replay_results(limit=20)
    assert len(rows) == 2
    assert {row["run_id"] for row in rows} == {"replay-run-2"}
    assert len({row["replay_key"] for row in rows}) == 2


def test_historical_replay_scheduler_profile_uses_one_task(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scheduler.db")
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        scheduler_runs,
        "run_historical_signal_replay",
        lambda **kwargs: captured.update(kwargs) or {"status": "succeeded", "results": []},
    )
    run = scheduler_runs.create_daily_run(
        symbols=[],
        profile="historical_replay",
        start_date="2026-08-01",
        end_date="2026-08-05",
        theme_domain_ids=["demo"],
        replay_horizons=[5, 10],
    )

    assert run["run_type"] == "historical_signal_replay"
    assert run["task_names"] == ["historical_signal_replay"]
    scheduler_runs.execute_daily_run(run["run_id"])
    result = scheduler_runs.get_pipeline_run(run["run_id"])
    assert result["status"] == "succeeded"
    assert captured["run_id"] == run["run_id"]
    assert captured["domain_ids"] == ["demo"]
    assert captured["horizons"] == [5, 10]
