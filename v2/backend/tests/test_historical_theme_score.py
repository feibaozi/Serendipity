import json
from pathlib import Path

from app.db import connection
from app.db.connection import get_conn, init_db
from app.scoring.explainable import STOCK_ALPHA_SCORE_VERSION
from app.themes import historical_theme_score as recompute


NODE = {
    "node_id": "theme-a",
    "name": "Theme A",
    "layer": 2,
    "layer_name": "midstream",
    "a_share_tickers": ["000001"],
    "a_share_names": ["Example Co"],
    "key_suppliers": ["Supplier A"],
    "supply_data": {
        "supply_gap_pct": 20,
        "expansion_cycle_months": 18,
        "price_change_6m": 12,
        "domestic_substitution_rate": 30,
        "supplier_concentration": "medium",
        "sanctions_risk": False,
    },
}


def _score() -> dict:
    return {
        "score_type": "stock_alpha",
        "score_version": STOCK_ALPHA_SCORE_VERSION,
        "total_score": 72.5,
        "rating": "watch",
        "quality_status": "partial",
        "factors": [
            {
                "factor_id": "technical_structure",
                "raw_value": {"return_20d": 12.0, "return_60d": None},
                "score": 70,
            }
        ],
        "source_quality": {"quality_status": "partial"},
    }


def _prepare(monkeypatch, tmp_path: Path, *, strict_ready: bool = True) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "historical-theme.db")
    monkeypatch.setattr(recompute, "load_domain_chain", lambda domain_id: {"layers": []})
    monkeypatch.setattr(recompute, "flatten_chain_nodes", lambda chain: [NODE])
    monkeypatch.setattr(recompute, "resolve_universe_scope", lambda snapshot_id: {
        "status": "resolved",
        "universe_snapshot_id": snapshot_id,
        "snapshot": {
            "snapshot_id": snapshot_id,
            "status": "completed",
            "quality_status": "passed",
            "state_quality_status": "verified",
        },
        "is_strict": True,
    })
    monkeypatch.setattr(recompute, "inspect_historical_theme_score_readiness", lambda **kwargs: {
        "strict_ready": strict_ready,
        "status": "strict_ready" if strict_ready else "blocked",
        "blocking_reasons": [] if strict_ready else ["stock_score_snapshot_incomplete"],
    })
    from app.object_graph import service as graph_service
    monkeypatch.setattr(graph_service, "domain_context", lambda domain: ([NODE], "fixture"))
    init_db()
    conn = get_conn()
    try:
        score = _score()
        conn.execute(
            """
            INSERT INTO stock_score_snapshot_v2 (snapshot_id, stock_code, stock_name, score_type, score_version,
             universe_snapshot_id, scope_status, snapshot_date, as_of,
             total_score, rating, score_json, source_quality_json, created_at, updated_at, score_kind, analysis_cutoff, domain_id, chain_node_id, config_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'research_fit', ?9, 'demo', 'theme-a', 'fixture')
            """,
            (
                "stock-alpha-1", "000001", "Example Co", "stock_alpha", STOCK_ALPHA_SCORE_VERSION,
                "scope-1", "resolved", "2026-08-04", "2026-08-04T16:00:00+08:00",
                score["total_score"], score["rating"], json.dumps(score), json.dumps(score["source_quality"]),
                "2026-08-04T16:00:00Z", "2026-08-04T16:00:00Z",
            ),
        )
        conn.execute(
            """
            INSERT INTO theme_score_snapshot_v2
            (snapshot_id, domain_id, theme_id, theme_name, score_type, score_version,
             universe_snapshot_id, scope_status, snapshot_date, as_of, total_score,
             rating, score_json, source_quality_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "theme-old-1", "demo", "theme-a", "Theme A", "theme_mainline",
                "theme_mainline_dynamic_v0", "scope-1", "resolved", "2026-08-04",
                "2026-08-04T16:00:00+08:00", 60.0, "neutral", "{}", "{}",
                "2026-08-04T16:00:00Z", "2026-08-04T16:00:00Z",
            ),
        )
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2
            (news_id, published_at, event_date, title, summary, source_id, fetched_at, quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("news-visible", "2026-08-04T09:00:00+08:00", "2026-08-04", "Theme A policy", "visible", "test/news", "2026-08-04T16:00:00Z", "passed"),
        )
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2
            (news_id, published_at, event_date, title, summary, source_id, fetched_at, quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("news-future", "2026-08-05T09:00:00+08:00", "2026-08-05", "Theme A future", "excluded", "test/news", "2026-08-05T16:00:00Z", "passed"),
        )
        conn.commit()
    finally:
        conn.close()


def test_historical_theme_score_is_read_only_and_date_bounded(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    conn = get_conn()
    try:
        before = conn.execute("SELECT COUNT(*) FROM theme_score_snapshot_v2").fetchone()[0]
    finally:
        conn.close()

    result = recompute.recompute_historical_theme_score(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "partial"
    assert result["gate"]["strict_ready"] is True
    assert result["writes_performed"] is False
    assert result["future_data_used"] is False
    assert result["result_count"] == 1
    item = result["results"][0]
    assert item["source_summary"]["historical_news_count"] == 1
    assert item["source_summary"]["future_news_excluded_count"] == 1
    assert item["recomputed"]["quality_status"] == "partial"
    conn = get_conn()
    try:
        after = conn.execute("SELECT COUNT(*) FROM theme_score_snapshot_v2").fetchone()[0]
    finally:
        conn.close()
    assert after == before


def test_historical_theme_score_blocks_when_readiness_is_not_strict(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path, strict_ready=False)

    result = recompute.recompute_historical_theme_score(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "blocked"
    assert result["gate"]["strict_ready"] is False
    assert result["results"] == []
