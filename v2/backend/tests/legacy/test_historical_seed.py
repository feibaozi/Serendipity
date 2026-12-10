from __future__ import annotations

import json
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app
from app.api import research as research_api
from app.research import service
from app.research.historical_seed import (
    CHAIN_OPPORTUNITY_SCORE_VERSION,
    HISTORICAL_SEED_VERSION,
    TRADE_SIGNAL_SCORE_VERSION,
    THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
    THEME_STAGE_VERSION,
    get_historical_seed_selection,
    list_historical_seed_candidates,
)


def _setup_db(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "historical-seed.db")
    init_db()


def _write_fixture():
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO market_universe_snapshot_v2
        (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
         source_run_id, status, member_count, excluded_count,
         insufficient_data_count, quality_status, state_quality_status,
         state_observed_count, state_missing_count, state_degraded_count)
        VALUES (?, 'BACKTEST_A', 'v2', 'A_SHARE', ?, '2026-08-29T00:00:00Z',
                'fixture', 'completed', 3, 0, 0, 'verified', 'verified', 3, 0, 0)
        """,
        (f"scope-{date.today().isoformat()}", date.today().isoformat()),
    )
    # Use historical-looking dates while keeping the universe scope exact for
    # the scanner. Each date gets its own verified point-in-time scope.
    conn.execute("DELETE FROM market_universe_snapshot_v2")
    dates = ["2026-08-01", "2026-08-02", "2026-08-03"]
    for index, trade_date in enumerate(dates):
        scope = f"scope-{index + 1}"
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             source_run_id, status, member_count, excluded_count,
             insufficient_data_count, quality_status, state_quality_status,
             state_observed_count, state_missing_count, state_degraded_count)
            VALUES (?, 'BACKTEST_A', 'v2', 'A_SHARE', ?, '2026-08-29T00:00:00Z',
                    'fixture', 'completed', 3, 0, 0, 'verified', 'verified', 3, 0, 0)
            """,
            (scope, trade_date),
        )
        conn.execute(
            """
            INSERT INTO theme_score_snapshot_v2
            (snapshot_id, domain_id, theme_id, theme_name, score_type, score_version,
             score_schema_version, universe_snapshot_id, scope_status, snapshot_date,
             as_of, total_score, rating, score_json, source_quality_json,
             created_at, updated_at)
            VALUES (?, 'demo', 'theme-a', 'Theme A', 'theme_mainline', ?, 'score_v2',
                    ?, 'resolved', ?, ?, ?, 'strong', ?, '{}', ?, ?)
            """,
            (f"score-{index}", THEME_MAINLINE_DYNAMIC_SCORE_VERSION, scope, trade_date,
             f"{trade_date}T16:00:00+08:00", 70 + index, json.dumps({"total_score": 70 + index}),
             f"{trade_date}T16:00:00+08:00", f"{trade_date}T16:00:00+08:00"),
        )
        conn.execute(
            """
            INSERT INTO theme_stage_snapshot_v2
            (stage_snapshot_id, domain_id, theme_id, theme_name, stage_version, score_version,
             universe_snapshot_id, scope_status, snapshot_date, as_of, stage_label,
             stage_score, confidence, features_json, weights_json, source_quality_json,
             evidence_refs_json, created_at, updated_at)
            VALUES (?, 'demo', 'theme-a', 'Theme A', ?, ?, ?, 'resolved', ?, ?, '发酵',
                    ?, 0.9, '{}', '{}', '{}', '[]', ?, ?)
            """,
            (f"stage-{index}", THEME_STAGE_VERSION, THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
             scope, trade_date, f"{trade_date}T16:00:00+08:00", 65 + index,
             f"{trade_date}T16:00:00+08:00", f"{trade_date}T16:00:00+08:00"),
        )
        conn.execute(
            """
            INSERT INTO chain_opportunity_snapshot_v2
            (snapshot_id, domain_id, node_id, node_name, parent_node_id, layer, layer_name,
             score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
             total_score, rating, quality_status, score_json, source_quality_json,
             evidence_refs_json, created_at, updated_at)
            VALUES (?, 'demo', 'theme-a', 'Theme A chain', NULL, 1, 'theme', ?, ?,
                    'resolved', ?, ?, ?, 'strong', 'verified', ?, '{}', '[]', ?, ?)
            """,
            (f"chain-{index}", CHAIN_OPPORTUNITY_SCORE_VERSION, scope, trade_date,
             f"{trade_date}T16:00:00+08:00", 60 + index,
             json.dumps({"total_score": 60 + index}),
             f"{trade_date}T16:00:00+08:00", f"{trade_date}T16:00:00+08:00"),
        )
        for stock_index, (code, name, action, score) in enumerate(
            [("000001", "Alpha", "candidate", 90), ("000002", "Beta", "track", 80)]
        ):
            conn.execute(
                """
                INSERT INTO trade_signal_snapshot_v2
                (snapshot_id, stock_code, stock_name, domain_id, theme_id, chain_node_id,
                 score_type, score_version, score_schema_version, universe_snapshot_id,
                 scope_status, snapshot_date, as_of, total_score, action_label,
                 score_json, source_quality_json, created_at, updated_at)
                VALUES (?, ?, ?, 'demo', 'theme-a', 'theme-a', 'trade_signal', ?,
                        'score_v2', ?, 'resolved', ?, ?, ?, ?, ?, '{}', ?, ?)
                """,
                (f"signal-{index}-{stock_index}", code, name, TRADE_SIGNAL_SCORE_VERSION,
                 scope, trade_date, f"{trade_date}T16:00:00+08:00", score, action,
                 json.dumps({"total_score": score, "action_label": action}),
                 f"{trade_date}T16:00:00+08:00", f"{trade_date}T16:00:00+08:00"),
            )
    calendar_start = date.fromisoformat("2026-08-01")
    for offset in range(0, 35):
        trade_date = (calendar_start + timedelta(days=offset)).isoformat()
        conn.execute(
            """
            INSERT INTO trade_calendar_v2
            (trade_date, market, is_open, source_id, fetched_at, data_version,
             quality_status, raw_json)
            VALUES (?, 'CN_A_SHARE', 1, 'fixture', '2026-08-29T00:00:00Z', 'v1', 'verified', '{}')
            """,
            (trade_date,),
        )
        for code, name in [("000001", "Alpha"), ("000002", "Beta")]:
            conn.execute(
                """
                INSERT INTO stock_daily_v2
                (trade_date, stock_code, stock_name, open, high, low, close,
                 source_id, fetched_at, data_version, quality_status)
                VALUES (?, ?, ?, 10, 11, 9, ?, 'fixture', '2026-08-29T00:00:00Z', 'v1', 'verified')
                """,
                (trade_date, code, name, 10 + offset / 10),
            )
        conn.execute(
            """
            INSERT INTO benchmark_daily_v2
            (benchmark_code, trade_date, open, high, low, close, source_id,
             fetched_at, data_version, quality_status)
            VALUES ('000300.SH', ?, 100, 101, 99, ?, 'fixture',
                    '2026-08-29T00:00:00Z', 'v1', 'verified')
            """,
            (trade_date, 100 + offset / 10),
        )
    conn.commit()
    conn.close()


def test_historical_seed_candidates_choose_three_deterministic_dates(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    _write_fixture()

    result = list_historical_seed_candidates(
        domain_id="demo",
        start_date="2026-08-01",
        end_date="2026-08-05",
        stock_limit=2,
    )

    assert result["ok"] is True
    data = result["data"]
    assert data["candidate_count"] == 1
    candidate = data["candidates"][0]
    assert candidate["primary_date"] == "2026-08-01"
    assert candidate["confirmation_date"] == "2026-08-02"
    assert candidate["lagged_date"] == "2026-08-03"
    assert [item["seed_type"] for item in candidate["seed_options"]] == [
        "first_valid", "confirmation", "lagged"
    ]
    assert all(item["future_data_used"] is False for item in data["candidates"])
    assert candidate["seed_options"][0]["settlement"]["ready_for_all_standard_horizons"] is True


def test_historical_seed_exact_scope_blocks_missing_layer(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    _write_fixture()
    conn = get_conn()
    conn.execute(
        "DELETE FROM theme_stage_snapshot_v2 WHERE domain_id='demo' AND snapshot_date='2026-08-02'"
    )
    conn.commit()
    conn.close()

    result = get_historical_seed_selection(
        domain_id="demo",
        theme_id="theme-a",
        trigger_date="2026-08-02",
        universe_snapshot_id="scope-2",
    )

    assert result["ok"] is False
    assert "theme_stage_missing" in result["error"]


def test_create_historical_seed_is_idempotent_and_defers_returns(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    _write_fixture()

    first = service.create_research_event_from_historical_seed(
        domain_id="demo",
        theme_id="theme-a",
        trigger_date="2026-08-01",
        universe_snapshot_id="scope-1",
        seed_type="first_valid",
        stock_limit=2,
    )
    second = service.create_research_event_from_historical_seed(
        domain_id="demo",
        theme_id="theme-a",
        trigger_date="2026-08-01",
        universe_snapshot_id="scope-1",
        seed_type="first_valid",
        stock_limit=2,
    )

    assert first["ok"] is True
    assert first["data"]["created"] is True
    assert first["data"]["returns"] == []
    assert first["data"]["event"]["metadata"]["historical_seed_version"] == HISTORICAL_SEED_VERSION
    assert first["data"]["event"]["metadata"]["event_origin"] == "historical_reconstructed"
    assert first["data"]["event"]["metadata"]["future_data_used"] is False
    assert len(first["data"]["basket"]) == 2
    assert sum(row["weight"] for row in first["data"]["basket"]) == 1.0
    assert second["ok"] is True
    assert second["data"]["created"] is False
    assert second["data"]["already_exists"] is True

    conn = get_conn()
    assert conn.execute("SELECT COUNT(*) FROM research_event_v2").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM research_basket_return_v2").fetchone()[0] == 0
    conn.close()


def test_create_historical_seed_uses_selected_confirmation_date(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    _write_fixture()

    result = service.create_research_event_from_historical_seed(
        domain_id="demo",
        theme_id="theme-a",
        trigger_date="2026-08-02",
        universe_snapshot_id="scope-2",
        seed_type="confirmation",
        stock_limit=2,
    )

    assert result["ok"] is True
    assert result["data"]["trigger_date"] == "2026-08-02"
    assert result["data"]["event"]["event_time"].startswith("2026-08-02T09:30")


def test_historical_seed_requires_t20_stock_and_benchmark_coverage(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    _write_fixture()
    conn = get_conn()
    conn.execute("DELETE FROM benchmark_daily_v2 WHERE trade_date='2026-08-21'")
    conn.commit()
    conn.close()

    result = list_historical_seed_candidates(
        domain_id="demo",
        start_date="2026-08-01",
        end_date="2026-08-01",
        stock_limit=2,
    )

    assert result["ok"] is True
    assert result["data"]["candidate_count"] == 0
    assert result["data"]["excluded_dates"][0]["reasons"] == ["t20_settlement_data_incomplete"]


def test_historical_seed_routes_expose_read_and_create_contract(monkeypatch):
    monkeypatch.setattr(
        research_api,
        "list_historical_seed_candidates",
        lambda **kwargs: {
            "ok": True,
            "data": {"candidate_count": 1, "candidates": []},
            "error": None,
        },
    )
    monkeypatch.setattr(
        research_api,
        "create_research_event_from_historical_seed",
        lambda **kwargs: {
            "ok": True,
            "data": {"created": True, "already_exists": False},
            "error": None,
        },
    )
    client = TestClient(app)

    listed = client.get(
        "/api/v2/research/historical-seeds/candidates"
        "?domain_id=demo&start_date=2026-08-01&end_date=2026-08-05"
    )
    assert listed.status_code == 200
    assert listed.json()["ok"] is True
    assert listed.json()["data"]["candidate_count"] == 1

    created = client.post(
        "/api/v2/research/historical-seeds/create",
        json={
            "domain_id": "demo",
            "theme_id": "theme-a",
            "trigger_date": "2026-08-01",
            "universe_snapshot_id": "scope-1",
            "seed_type": "first_valid",
            "stock_limit": 2,
        },
    )
    assert created.status_code == 200
    assert created.json()["ok"] is True
    assert created.json()["data"]["created"] is True
