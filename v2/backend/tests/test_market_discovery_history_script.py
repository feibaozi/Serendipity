from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace


SCRIPT_PATH = Path(__file__).resolve().parents[3] / "scripts" / "backfill_market_discovery_history.py"
SPEC = importlib.util.spec_from_file_location("backfill_market_discovery_history", SCRIPT_PATH)
assert SPEC and SPEC.loader
history_script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(history_script)


def test_explicit_dates_must_exist_in_trade_calendar(monkeypatch):
    monkeypatch.setattr(
        history_script,
        "get_open_trade_dates",
        lambda start, end: ["2026-08-14"],
    )
    args = SimpleNamespace(
        trade_dates=["2026-08-14"],
        start_date=None,
        end_date=None,
        max_dates=20,
    )
    assert history_script._resolve_requested_dates(args) == ["2026-08-14"]

    args.trade_dates = ["2026-08-15"]
    try:
        history_script._resolve_requested_dates(args)
    except ValueError as exc:
        assert "not open trade dates" in str(exc)
    else:
        raise AssertionError("a date outside the open-trade calendar must be rejected")


def test_one_date_reuses_snapshot_batch_and_reports_progress(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(
        history_script,
        "_membership_preflight",
        lambda trade_date, sector_type: {
            "registry_sector_count": 1,
            "strict_membership_sector_count": 1,
        },
    )

    def fake_batch(**kwargs):
        calls.append(kwargs)
        kwargs["progress_callback"]({
            "processed_count": 1,
            "total_count": 1,
            "passed_count": 1,
            "partial_count": 0,
            "blocked_count": 0,
        })
        return {
            "status": "succeeded",
            "inserted_count": 1,
            "updated_count": 0,
            "scored_count": 1,
            "writes_performed": True,
        }

    monkeypatch.setattr(history_script, "run_sector_anomaly_snapshot_batch", fake_batch)
    result = history_script._run_one_date(
        trade_date="2026-08-14",
        sector_type="all",
        profile_id="market_confirmation",
        sector_limit=5000,
        index=1,
        total=1,
    )

    assert result["status"] == "succeeded"
    assert calls[0]["trade_date"] == "2026-08-14"
    assert calls[0]["progress_callback"] is not None
    assert "materialize historical anomaly sample" in capsys.readouterr().out
