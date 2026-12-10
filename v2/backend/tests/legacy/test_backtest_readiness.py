from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.backtests.readiness import get_backtest_readiness
from app.backtests.static_executor import (
    _apply_execution_constraints,
    _build_v1_valuation,
    execute_static_backtest,
    get_static_backtest,
)
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.jobs import create_backtest_daily_backfill_job, get_stock_daily_job
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app
from app.market_universe.state import upsert_stock_master_history_records


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "backtest-readiness.db")
    init_db()


def _seed_backtest_universe(snapshot_id: str, *, strict: bool = True) -> None:
    state_quality = "verified" if strict else "unverified"
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             status, member_count, excluded_count, insufficient_data_count,
             quality_status, state_quality_status)
            VALUES (?, 'BACKTEST_A', 'v1.0', 'A_SHARE', '2026-08-03',
                    '2026-08-03T18:00:00+00:00', 'completed', 2, 0, 0,
                    'verified', ?)
            """,
            (snapshot_id, state_quality),
        )
        for code in ("000001", "000002"):
            conn.execute(
                """
                INSERT INTO market_universe_member_v2
                (snapshot_id, entity_id, stock_code, canonical_name, is_included,
                 is_tradable, eligibility_status, inclusion_reason, quality_status,
                 state_quality_status)
                VALUES (?, ?, ?, ?, 1, 1, 'included', 'test member', 'verified', ?)
                """,
                (snapshot_id, f"stock:{code}", code, f"Stock {code}", state_quality),
            )
        conn.commit()
    finally:
        conn.close()


def _seed_strict_facts() -> None:
    upsert_stock_master_history_records(
        [
            {"stock_code": "000001", "canonical_name": "Stock 000001", "list_status": "L", "is_st": 0, "is_suspended": 0},
            {"stock_code": "000002", "canonical_name": "Stock 000002", "list_status": "L", "is_st": 0, "is_suspended": 0},
        ],
        as_of_date="2026-08-03",
        source_id="fake/history",
        quality_status="verified",
        fetched_at="2026-08-03T18:01:00+00:00",
    )
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-03", "is_open": 1},
            {"trade_date": "2026-08-04", "is_open": 1},
            {"trade_date": "2026-08-05", "is_open": 1},
        ],
        source_id="fake/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
        fetched_at="2026-08-04T18:01:00+00:00",
    )
    upsert_stock_daily_records(
        [
            {"trade_date": "2026-08-03", "stock_code": "000001", "open": 10.0, "close": 10.0},
            {"trade_date": "2026-08-03", "stock_code": "000002", "open": 20.0, "close": 20.0},
            {"trade_date": "2026-08-04", "stock_code": "000001", "open": 10.4, "close": 10.5},
            {"trade_date": "2026-08-04", "stock_code": "000002", "open": 19.7, "close": 19.5},
        ],
        source_id="fake/daily",
        quality_status="passed",
        fetched_at="2026-08-04T18:01:00+00:00",
    )


def test_backtest_readiness_requires_explicit_strict_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    missing = get_backtest_readiness(None)
    assert missing["ok"] is True
    assert missing["data"]["status"] == "blocked"
    assert missing["data"]["blocking_reasons"] == ["universe_scope_scope_missing"]

    _seed_backtest_universe("scope-not-strict", strict=False)
    blocked = get_backtest_readiness("scope-not-strict")
    assert blocked["data"]["strict_ready"] is False
    assert "universe_scope_not_strict" in blocked["data"]["blocking_reasons"]
    assert "historical_state_coverage_incomplete" in blocked["data"]["blocking_reasons"]


def test_backtest_readiness_allows_only_complete_point_in_time_v2_facts(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-ready")
    _seed_strict_facts()

    ready = get_backtest_readiness("scope-ready", end_date="2026-08-04")
    assert ready["ok"] is True
    assert ready["data"]["status"] == "ready"
    assert ready["data"]["strict_ready"] is True
    assert ready["data"]["execution_policy"] == "allow_static_backtest"
    assert all(check["status"] == "passed" for check in ready["data"]["checks"])

    misaligned = get_backtest_readiness("scope-ready", entry_date="2026-08-04")
    assert misaligned["data"]["status"] == "blocked"
    assert "entry_date_not_equal_universe_as_of_date" in misaligned["data"]["blocking_reasons"]


def test_backtest_readiness_api_exposes_blocking_evidence(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-api")
    _seed_strict_facts()
    client = TestClient(app)

    response = client.get("/api/v2/backtests/readiness?universe_snapshot_id=scope-api&end_date=2026-08-04")
    payload = response.json()
    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["data"]["strict_ready"] is True
    assert payload["data"]["universe_scope"]["universe_snapshot_id"] == "scope-api"


def test_carry_forward_readiness_blocks_when_source_stops_before_end_date(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-source-gap")
    _seed_strict_facts()

    result = get_backtest_readiness(
        "scope-source-gap",
        entry_date="2026-08-03",
        end_date="2026-08-05",
        valuation_policy="carry_forward_last_close",
    )

    assert result["data"]["strict_ready"] is False
    assert "valuation_source_date_coverage_incomplete" in result["data"]["blocking_reasons"]



def test_backtest_daily_backfill_job_is_snapshot_scoped_and_bounded(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-daily-backfill", strict=False)

    prepared = create_backtest_daily_backfill_job(
        universe_snapshot_id="scope-daily-backfill",
        start_date="2026-08-03",
        end_date="2026-08-04",
        member_limit=1,
        member_offset=1,
        batch_size=1,
    )
    job = prepared["job"]
    assert prepared["selection"]["selected_count"] == 1
    assert prepared["selection"]["next_member_offset"] is None
    assert job["universe_snapshot_id"] == "scope-daily-backfill"
    assert job["symbols"] == ["000002"]
    assert job["job_context"]["purpose"] == "backtest_precondition_price_backfill"
    assert job["job_context"]["strict_scope_at_request"] is False

    loaded = get_stock_daily_job(job["job_id"])
    assert loaded is not None
    assert loaded["universe_snapshot_id"] == "scope-daily-backfill"
    assert loaded["job_context"]["member_offset"] == 1


def test_backtest_daily_backfill_uses_entry_executable_members_only(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-executable-filter", strict=False)
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE market_universe_member_v2 SET is_tradable=0 "
            "WHERE snapshot_id=? AND stock_code=?",
            ("scope-executable-filter", "000001"),
        )
        conn.commit()
    finally:
        conn.close()

    prepared = create_backtest_daily_backfill_job(
        universe_snapshot_id="scope-executable-filter",
        start_date="2026-08-03",
        end_date="2026-08-03",
        member_limit=10,
    )

    assert prepared["selection"]["total_member_count"] == 1
    assert prepared["selection"]["selected_count"] == 1
    assert prepared["job"]["symbols"] == ["000002"]
    assert prepared["job"]["job_context"]["member_selection"] == (
        "is_included=1 AND is_tradable=1"
    )


def test_backtest_daily_backfill_api_creates_job_without_running_backtest(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    from app.api import backtests as api_backtests

    observed: dict[str, object] = {}
    monkeypatch.setattr(
        api_backtests,
        "create_backtest_daily_backfill_job",
        lambda **kwargs: {
            "job": {"job_id": "daily-job-1", "universe_snapshot_id": kwargs["universe_snapshot_id"]},
            "selection": {"selected_count": 1},
            "universe_scope": {"status": "resolved"},
        },
    )
    monkeypatch.setattr(api_backtests, "execute_stock_daily_job", lambda job_id: observed.setdefault("job_id", job_id))

    response = TestClient(app).post(
        "/api/v2/backtests/daily-backfill",
        json={"universe_snapshot_id": "scope-api", "member_limit": 1},
    )
    payload = response.json()
    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["data"]["job"]["job_id"] == "daily-job-1"
    assert observed["job_id"] == "daily-job-1"


def test_static_backtest_persists_equal_weight_positions_only_after_readiness(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-static")
    _seed_strict_facts()

    result = execute_static_backtest(
        universe_snapshot_id="scope-static",
        entry_date="2026-08-03",
        end_date="2026-08-04",
    )
    assert result["ok"] is True
    data = result["data"]
    assert data["status"] == "succeeded"
    assert data["position_count"] == 2
    assert data["exit_date"] == "2026-08-04"
    assert round(data["summary"]["gross_return_pct"], 4) == 1.25
    loaded = get_static_backtest(data["run_id"])
    assert loaded is not None
    assert len(loaded["positions"]) == 2
    assert len(loaded["equity_curve"]) == 2
    assert loaded["positions"][0]["entry_valuation_method"] == "actual_open"
    assert loaded["universe_snapshot_id"] == "scope-static"


def test_v1_valuation_delays_entry_and_marks_missing_exit_close_as_stale():
    members = [
        {"stock_code": "000001", "canonical_name": "Stock 000001"},
        {"stock_code": "000002", "canonical_name": "Stock 000002"},
    ]
    dates = ["2026-08-03", "2026-08-04", "2026-08-05"]
    prices = {
        ("000001", "2026-08-03"): {"open": 10.0, "close": 10.0, "quality_status": "passed", "source_id": "fake"},
        ("000001", "2026-08-04"): {"open": None, "close": None, "quality_status": "passed", "source_id": "fake"},
        ("000001", "2026-08-05"): {"open": 10.5, "close": None, "quality_status": "passed", "source_id": "fake"},
        ("000002", "2026-08-04"): {"open": 20.0, "close": 21.0, "quality_status": "passed", "source_id": "fake"},
        ("000002", "2026-08-05"): {"open": 21.0, "close": 22.0, "quality_status": "passed", "source_id": "fake"},
    }

    positions, curve, summary = _build_v1_valuation(members, dates, prices)

    delayed = next(item for item in positions if item["stock_code"] == "000002")
    stale_exit = next(item for item in positions if item["stock_code"] == "000001")
    assert delayed["actual_entry_date"] == "2026-08-04"
    assert delayed["entry_valuation_method"] == "actual_open"
    assert stale_exit["actual_exit_date"] == "2026-08-03"
    assert stale_exit["exit_valuation_method"] == "carry_forward_last_close"
    assert stale_exit["is_stale_mark"] == 1
    assert stale_exit["is_realizable"] == 0
    assert curve[0]["cash_value"] == 0.5
    assert curve[1]["delayed_entry_count"] == 0
    assert curve[1]["stale_mark_count"] == 1
    assert round(curve[1]["portfolio_value"], 4) == 1.025
    assert curve[2]["stale_mark_count"] == 1
    assert summary["delayed_entry_count"] == 1
    assert summary["stale_mark_position_count"] == 1


def test_simple_bps_valuation_exposes_net_return_and_cost_breakdown():
    members = [{"stock_code": "000001", "canonical_name": "Stock 000001"}]
    dates = ["2026-08-03", "2026-08-04"]
    prices = {
        ("000001", "2026-08-03"): {"open": 10.0, "close": 10.0, "quality_status": "passed", "source_id": "fake"},
        ("000001", "2026-08-04"): {"open": 10.0, "close": 11.0, "quality_status": "passed", "source_id": "fake"},
    }

    positions, curve, summary = _build_v1_valuation(
        members,
        dates,
        prices,
        cost_model="simple_bps_v1",
        buy_cost_bps=100,
        sell_cost_bps=100,
        slippage_bps=100,
    )

    assert summary["cost_model"] == "simple_bps_v1"
    assert summary["net_return_pct"] < summary["gross_return_pct"]
    assert summary["cost_summary"]["total_cost_value"] > 0
    assert positions[0]["return_pct"] == positions[0]["net_return_pct"]
    assert positions[0]["gross_return_pct"] > positions[0]["net_return_pct"]
    assert curve[-1]["portfolio_value"] == summary["final_portfolio_value"]


def test_static_backtest_persists_simple_bps_parameters(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-static-cost")
    _seed_strict_facts()

    result = execute_static_backtest(
        universe_snapshot_id="scope-static-cost",
        entry_date="2026-08-03",
        end_date="2026-08-04",
        cost_model="simple_bps_v1",
        buy_cost_bps=10,
        sell_cost_bps=20,
        slippage_bps=5,
    )
    assert result["ok"] is True
    data = result["data"]
    assert data["cost_model"] == "simple_bps_v1"
    assert data["provenance"]["cost_parameters"]["sell_cost_bps"] == 20.0
    loaded = get_static_backtest(data["run_id"])
    assert loaded is not None
    assert loaded["cost_model"] == "simple_bps_v1"
    assert loaded["summary"]["cost_summary"]["slippage_bps"] == 5.0


def test_execution_constraint_check_marks_same_day_exit_as_t_plus_one_blocked():
    positions = [
        {
            "stock_code": "000001",
            "actual_entry_date": "2026-08-04",
            "is_stale_mark": 0,
            "is_realizable": 1,
        }
    ]
    curve = [{"trade_date": "2026-08-04", "stale_mark_count": 0}]
    prices = {
        ("000001", "2026-08-04"): {"pct_change": 10.0},
    }

    updated, _, summary = _apply_execution_constraints(
        positions,
        curve,
        ["2026-08-04"],
        prices,
        execution_constraint_model="a_share_fact_check_v1",
    )

    assert updated[0]["is_realizable"] == 0
    assert updated[0]["execution_constraint_reasons"] == ["t_plus_one_exit_blocked"]
    assert summary["status"] == "partial"
    assert summary["t_plus_one"]["status"] == "blocked"
    assert summary["t_plus_one"]["blocked_position_count"] == 1
    assert summary["limit_events"]["possible_up_count"] == 1
    assert "board_specific_limit_rule" in summary["missing_authoritative_facts"]


def test_static_backtest_persists_execution_constraint_summary(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-static-constraint")
    _seed_strict_facts()
    upsert_stock_daily_records(
        [{"trade_date": "2026-08-03", "stock_code": "000002", "open": None, "close": 20.0}],
        source_id="fake/daily",
        quality_status="passed",
        fetched_at="2026-08-04T18:01:00+00:00",
    )

    result = execute_static_backtest(
        universe_snapshot_id="scope-static-constraint",
        entry_date="2026-08-03",
        end_date="2026-08-04",
        execution_constraint_model="a_share_fact_check_v1",
    )

    assert result["ok"] is True
    data = result["data"]
    assert data["execution_constraint_model"] == "a_share_fact_check_v1"
    assert data["summary"]["execution_constraint_summary"]["t_plus_one"]["blocked_position_count"] == 1
    loaded = get_static_backtest(data["run_id"])
    assert loaded is not None
    assert loaded["execution_constraint_model"] == "a_share_fact_check_v1"
    assert loaded["summary"]["execution_constraint_summary"]["status"] == "partial"
    assert loaded["provenance"]["execution_rule_audit"]["status"] == "pending"
    assert loaded["provenance"]["execution_order_observation"]["status"] == "partial"
    assert loaded["provenance"]["execution_order_observation"]["hard_block_applied"] is False
    assert loaded["provenance"]["execution_order_replay"]["status"] == "partial"
    assert loaded["provenance"]["execution_order_replay"]["entry_order_timing"] == "market_open"
    assert loaded["provenance"]["execution_order_replay"]["hard_block_applied"] is False
    assert loaded["provenance"]["hard_block_gate"]["status"] == "blocked"
    assert loaded["provenance"]["hard_block_gate"]["hard_block_enabled"] is False
    assert loaded["provenance"]["execution_order_source_probe"]["status"] == "blocked"
    assert loaded["provenance"]["hard_block_gate"]["order_source_status"] == "blocked"
    assert sum(item["is_realizable"] == 0 for item in loaded["positions"]) == 1


def test_static_backtest_blocked_scope_creates_no_run(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-static-blocked", strict=False)
    result = execute_static_backtest(
        universe_snapshot_id="scope-static-blocked",
        entry_date="2026-08-03",
        end_date="2026-08-03",
    )
    assert result["ok"] is False
    assert result["data"]["execution_policy"] == "no_run_created"
    conn = get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM backtest_run_v2").fetchone()[0] == 0
    finally:
        conn.close()


def test_static_backtest_api_returns_auditable_result(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-static-api")
    _seed_strict_facts()
    client = TestClient(app)

    response = client.post(
        "/api/v2/backtests/static",
        json={
            "universe_snapshot_id": "scope-static-api",
            "entry_date": "2026-08-03",
            "end_date": "2026-08-04",
        },
    )
    payload = response.json()
    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["data"]["strategy_id"] == "equal_weight_buy_hold_v1"
    assert payload["data"]["provenance"]["universe_snapshot_id"] == "scope-static-api"

    detail = client.get(f"/api/v2/backtests/static/{payload['data']['run_id']}")
    assert detail.status_code == 200
    assert detail.json()["data"]["position_count"] == 2

    history = client.get("/api/v2/backtests/static?limit=10")
    history_payload = history.json()
    assert history.status_code == 200
    assert history_payload["ok"] is True
    assert history_payload["data"]["count"] == 1
    assert history_payload["data"]["runs"][0]["run_id"] == payload["data"]["run_id"]


def test_order_fact_api_updates_audit_without_changing_valuation(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_backtest_universe("scope-order-facts-api")
    _seed_strict_facts()
    client = TestClient(app)

    created = client.post(
        "/api/v2/backtests/static",
        json={
            "universe_snapshot_id": "scope-order-facts-api",
            "entry_date": "2026-08-03",
            "end_date": "2026-08-04",
            "execution_constraint_model": "a_share_fact_check_v1",
        },
    )
    assert created.status_code == 200
    run_id = created.json()["data"]["run_id"]
    before = get_static_backtest(run_id)
    assert before is not None

    write = client.post(
        f"/api/v2/backtests/static/{run_id}/execution-facts/orders",
        json={
            "source_id": "manual/test",
            "records": [
                {
                    "order_id": "entry-000001",
                    "stock_code": "000001.SZ",
                    "order_side": "entry",
                    "trade_date": "2026-08-03",
                    "order_timestamp": "2026-08-03T09:30:00+08:00",
                    "order_status": "filled",
                    "order_quantity": 100,
                    "filled_quantity": 100,
                    "average_fill_price": 10.0,
                    "queue_position": 1,
                    "matched_volume": 1000,
                    "partial_fill_rule": "partial_fill_v1",
                }
            ],
        },
    )
    assert write.status_code == 200
    assert write.json()["data"]["fetch_status"] == "passed"
    assert write.json()["data"]["written_count"] == 1

    evaluated = client.post(f"/api/v2/backtests/static/{run_id}/execution-facts/orders/evaluate")
    assert evaluated.status_code == 200
    after = evaluated.json()["data"]
    fill_facts = after["summary"]["execution_constraint_summary"]["limit_events"]["order_fill_facts"]
    assert fill_facts["status"] == "partial"
    assert fill_facts["fact_count"] == 1
    assert after["provenance"]["execution_order_facts"]["writes_performed"] is False
    assert after["provenance"]["hard_block_gate"]["hard_block_enabled"] is False
    assert after["provenance"]["execution_order_source_probe"]["status"] == "blocked"
    assert "order_source_capability_blocked" in after["provenance"]["hard_block_gate"]["blocking_reasons"]

    loaded = get_static_backtest(run_id)
    assert loaded is not None
    assert loaded["equity_curve"] == before["equity_curve"]
    assert loaded["positions"] == before["positions"]
