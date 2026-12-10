from pathlib import Path

from app.db import connection
from app.db.connection import get_conn, init_db
from app.catalysts.effects import FORMAL_CATALYST_ORIGIN
from app.catalysts.repository import persist_catalyst_events
from app.signals.historical_recompute import recompute_historical_decision
from app.signals.historical_replay_readiness import inspect_historical_replay_readiness
from app.themes.historical_stage_recompute import recompute_historical_theme_stage


def _seed_ready_database(path: Path, monkeypatch) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: path)
    monkeypatch.setattr(
        "app.signals.historical_replay_readiness.get_open_trade_dates",
        lambda start, end, market: [
            value for value in ("2026-08-01", "2026-08-04") if str(start) <= value <= str(end)
        ],
    )
    monkeypatch.setattr(
        "app.signals.historical_replay_readiness.get_domain_history_metadata",
        lambda domain_id: {
            "policy_version": "domain_history_policy_v1",
            "status": "passed",
            "strict_ready": True,
            "effective_from": "2026-07-01",
            "config_version": "domain_config_test_v1",
            "chain_version": "chain_config_test_v1",
            "blocking_reasons": [],
        },
    )
    from app.object_graph import service as graph_service
    monkeypatch.setattr(graph_service, "domain_context", lambda domain: ([{"node_id": "node-a", "a_share_tickers": ["000001"]}], "fixture"))
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             status, member_count, quality_status, state_quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("scope-1", "BACKTEST_A", "v1", "A_SHARE", "2026-08-01", "2026-08-01T16:00:00Z", "completed", 2, "passed", "verified"),
        )
        for trade_date in ("2026-08-01", "2026-08-04"):
            conn.execute(
                "INSERT INTO market_snapshot_daily_v2 (snapshot_id, snapshot_at, trade_date, market_status, created_at) VALUES (?, ?, ?, ?, ?)",
                (f"market-{trade_date}", f"{trade_date}T16:00:00+08:00", trade_date, "closed", f"{trade_date}T16:00:00Z"),
            )
            conn.execute(
                "INSERT INTO market_environment_snapshot_v2 (snapshot_id, trade_date, as_of, score_version, total_score, regime_label, quality_status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"env-{trade_date}", trade_date, f"{trade_date}T16:00:00+08:00", "env-v1", 70, "risk_on", "passed", f"{trade_date}T16:00:00Z", f"{trade_date}T16:00:00Z"),
            )
            conn.execute(
                "INSERT INTO theme_score_snapshot_v2 (snapshot_id, domain_id, theme_id, score_version, snapshot_date, as_of, total_score, universe_snapshot_id, scope_status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"theme-{trade_date}", "demo", "theme-a", "theme_mainline_dynamic_v3", trade_date, f"{trade_date}T16:00:00+08:00", 72, "scope-1", "resolved", f"{trade_date}T16:00:00Z", f"{trade_date}T16:00:00Z"),
            )
            conn.execute(
                "INSERT INTO theme_stage_snapshot_v2 (stage_snapshot_id, domain_id, theme_id, stage_version, score_version, snapshot_date, as_of, stage_label, stage_score, universe_snapshot_id, scope_status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"stage-{trade_date}", "demo", "theme-a", "stage-v1", "theme_mainline_dynamic_v3", trade_date, f"{trade_date}T16:00:00+08:00", "发酵", 60, "scope-1", "resolved", f"{trade_date}T16:00:00Z", f"{trade_date}T16:00:00Z"),
            )
            conn.execute(
                "INSERT INTO chain_opportunity_snapshot_v2 (snapshot_id, domain_id, node_id, node_name, score_version, snapshot_date, as_of, total_score, universe_snapshot_id, scope_status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"chain-{trade_date}", "demo", "node-a", "节点 A", "chain-v1", trade_date, f"{trade_date}T16:00:00+08:00", 66, "scope-1", "resolved", f"{trade_date}T16:00:00Z", f"{trade_date}T16:00:00Z"),
            )
            conn.execute(
                "INSERT INTO stock_score_snapshot_v2 (snapshot_id, stock_code, score_version, snapshot_date, as_of, total_score, universe_snapshot_id, scope_status, created_at, updated_at, score_kind, analysis_cutoff, domain_id, chain_node_id, config_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'research_fit', ?5, 'demo', 'node-a', 'fixture')",
                (f"stock-score-{trade_date}", "000001", "stock_alpha_rule_v1", trade_date, f"{trade_date}T16:00:00+08:00", 68, "scope-1", "resolved", f"{trade_date}T16:00:00Z", f"{trade_date}T16:00:00Z"),
            )
            conn.execute(
                "INSERT INTO trade_signal_snapshot_v2 (snapshot_id, stock_code, domain_id, theme_id, chain_node_id, score_version, snapshot_date, as_of, total_score, action_label, universe_snapshot_id, scope_status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"signal-{trade_date}", "000001", "demo", "theme-a", "node-a", "signal-v1", trade_date, f"{trade_date}T16:00:00+08:00", 80, "track", "scope-1", "resolved", f"{trade_date}T16:00:00Z", f"{trade_date}T16:00:00Z"),
            )
        conn.execute(
            "INSERT INTO stock_daily_v2 (trade_date, stock_code, open, close, source_id, fetched_at, quality_status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("2026-08-04", "000001", 10, 10.5, "test/daily", "2026-08-04T16:00:00Z", "passed"),
        )
        for suffix, effective_at in (
            ("visible", "2026-08-04T08:00:00+08:00"),
            ("future", "2026-08-05T08:00:00+08:00"),
        ):
            evidence_id = f"ev-{suffix}"
            relation_id = f"rel-{suffix}"
            conn.execute(
                """
                INSERT INTO raw_evidence_v2
                (evidence_id, evidence_type, source_provider, fetched_at, created_at)
                VALUES (?, 'news', 'test', ?, ?)
                """,
                (evidence_id, effective_at, effective_at),
            )
            conn.execute(
                """
                INSERT INTO evidence_relation_v2
                (relation_id, evidence_id, target_type, target_id, relation_type, match_method,
                 matched_terms_json, confidence, review_status, created_at)
                VALUES (?, ?, 'fact', ?, 'mentions', 'human', '[]', 1, 'confirmed', ?)
                """,
                (relation_id, evidence_id, evidence_id, effective_at),
            )
            conn.execute(
                """
                INSERT INTO evidence_relation_review_event_v2
                (review_event_id, relation_id, review_status, effective_at, reviewer_kind,
                 review_reason, created_at)
                VALUES (?, ?, 'confirmed', ?, 'human', 'fixture', ?)
                """,
                (f"rrev-{suffix}", relation_id, effective_at, effective_at),
            )
        conn.commit()
    finally:
        conn.close()
    persist_catalyst_events([
        {
            "event_id": "event-visible",
            "news_id": "news-visible",
            "event_date": "2026-08-04",
            "event_time": "2026-08-04 09:00:00",
            "as_of": "2026-08-04T23:59:59+08:00",
            "published_at": "2026-08-04 09:00:00",
            "event_type": "policy",
            "direction": "positive",
            "impact_scope": "theme",
            "impact_score": 4,
            "freshness_score": 90,
            "confidence": 90,
            "domain_id": "demo",
            "theme_id": "theme-a",
            "title": "visible catalyst",
            "summary": "visible at target date",
            "source": "test",
            "source_id": "test/news",
            "features": {
                "formal_origin": FORMAL_CATALYST_ORIGIN,
                "evidence_relation_id": "rel-visible",
                "base_impact_score": 4,
            },
            "quality_status": "passed",
        },
        {
            "event_id": "event-future",
            "news_id": "news-future",
            "event_date": "2026-08-04",
            "event_time": "2026-08-05 09:00:00",
            "as_of": "2026-08-05T23:59:59+08:00",
            "published_at": "2026-08-05 09:00:00",
            "event_type": "policy",
            "direction": "positive",
            "impact_scope": "theme",
            "impact_score": 99,
            "freshness_score": 90,
            "confidence": 90,
            "domain_id": "demo",
            "theme_id": "theme-a",
            "title": "future catalyst",
            "summary": "must be excluded",
            "source": "test",
            "source_id": "test/news",
            "features": {
                "formal_origin": FORMAL_CATALYST_ORIGIN,
                "evidence_relation_id": "rel-future",
                "base_impact_score": 99,
            },
            "quality_status": "passed",
        },
    ])


def test_historical_replay_readiness_passes_for_complete_inputs(monkeypatch, tmp_path: Path):
    _seed_ready_database(tmp_path / "readiness.db", monkeypatch)

    result = inspect_historical_replay_readiness(
        start_date="2026-08-01",
        end_date="2026-08-04",
        domain_ids=["demo"],
        universe_snapshot_id="scope-1",
    )

    assert result["strict_ready"] is True
    assert result["status"] == "strict_ready"
    assert result["blocking_reasons"] == []
    assert result["domain_results"][0]["strict_ready"] is True
    assert result["outcome_layer"]["status"] == "partial"
    assert result["outcome_layer"]["signal_stock_count"] == 1


def test_historical_replay_readiness_blocks_missing_domain_layer(monkeypatch, tmp_path: Path):
    _seed_ready_database(tmp_path / "readiness-missing.db", monkeypatch)
    conn = get_conn()
    try:
        conn.execute(
            "DELETE FROM theme_stage_snapshot_v2 WHERE snapshot_date=? AND domain_id=?",
            ("2026-08-04", "demo"),
        )
        conn.commit()
    finally:
        conn.close()

    result = inspect_historical_replay_readiness(
        start_date="2026-08-01",
        end_date="2026-08-04",
        domain_ids=["demo"],
        universe_snapshot_id="scope-1",
    )

    assert result["strict_ready"] is False
    assert result["status"] == "partial"
    assert "demo:theme_stage_coverage_incomplete" in result["blocking_reasons"]
    stage = result["domain_results"][0]["layers"]["theme_stage"]
    assert stage["missing_dates"] == ["2026-08-04"]


def test_historical_decision_recompute_is_read_only(monkeypatch, tmp_path: Path):
    _seed_ready_database(tmp_path / "recompute.db", monkeypatch)

    before = get_conn()
    try:
        before_count = before.execute("SELECT COUNT(*) FROM trade_signal_snapshot_v2").fetchone()[0]
    finally:
        before.close()

    result = recompute_historical_decision(
        trade_date="2026-08-01",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "succeeded"
    assert result["strict_ready"] is True
    assert result["writes_performed"] is False
    assert result["result_count"] == 1
    assert result["results"][0]["stock_code"] == "000001"
    assert result["results"][0]["factor_deltas"]

    after = get_conn()
    try:
        after_count = after.execute("SELECT COUNT(*) FROM trade_signal_snapshot_v2").fetchone()[0]
    finally:
        after.close()
    assert after_count == before_count


def test_historical_decision_recompute_stops_at_readiness_gate(monkeypatch, tmp_path: Path):
    _seed_ready_database(tmp_path / "recompute-blocked.db", monkeypatch)
    conn = get_conn()
    try:
        conn.execute("DELETE FROM market_environment_snapshot_v2 WHERE trade_date=?", ("2026-08-01",))
        conn.commit()
    finally:
        conn.close()

    result = recompute_historical_decision(
        trade_date="2026-08-01",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "blocked"
    assert result["strict_ready"] is False
    assert result["result_count"] == 0
    assert result["results"] == []


def test_historical_theme_stage_recompute_is_read_only_and_excludes_future_events(monkeypatch, tmp_path: Path):
    _seed_ready_database(tmp_path / "stage-recompute.db", monkeypatch)
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO theme_score_snapshot_v2 (snapshot_id, domain_id, theme_id, score_version, snapshot_date, as_of, total_score, universe_snapshot_id, scope_status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("theme-old", "demo", "theme-a", "theme_mainline_dynamic_v3", "2026-07-20", "2026-07-20T16:00:00+08:00", 60, "scope-1", "resolved", "2026-07-20T16:00:00Z", "2026-07-20T16:00:00Z"),
        )
        before_count = conn.execute("SELECT COUNT(*) FROM theme_stage_snapshot_v2").fetchone()[0]
        conn.commit()
    finally:
        conn.close()

    result = recompute_historical_theme_stage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "succeeded"
    assert result["gate"]["strict_ready"] is True
    assert result["writes_performed"] is False
    assert result["future_data_used"] is False
    assert result["result_count"] == 1
    item = result["results"][0]
    assert "catalyst_count" not in item["source_summary"]
    assert item["recomputed"]["features"]["prior_score_5d"] == 60

    after = get_conn()
    try:
        after_count = after.execute("SELECT COUNT(*) FROM theme_stage_snapshot_v2").fetchone()[0]
    finally:
        after.close()
    assert after_count == before_count


def test_historical_theme_stage_recompute_blocks_without_strict_scope(monkeypatch, tmp_path: Path):
    _seed_ready_database(tmp_path / "stage-recompute-blocked.db", monkeypatch)
    result = recompute_historical_theme_stage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="missing-scope",
    )

    assert result["status"] == "blocked"
    assert result["gate"]["strict_ready"] is False
    assert "universe_snapshot_not_strict" in result["gate"]["blocking_reasons"]
    assert result["writes_performed"] is False
