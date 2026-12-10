from pathlib import Path

from app.db import connection
from app.db.connection import get_conn, init_db
from app.themes import historical_score_readiness as audit


CHAIN = {
    "chain_id": "demo",
    "layers": [
        {"layer": 0, "nodes": [{"id": "root", "name": "Root", "children": ["sub"]}]},
        {"layer": 1, "nodes": [{"id": "sub", "name": "Sub", "parent": "root", "children": ["grouping-node"]}]},
        {
            "layer": 2,
            "nodes": [
                {
                    "id": "grouping-node",
                    "name": "Grouping Node",
                    "parent": "sub",
                    "children": ["theme"],
                },
                {
                    "id": "theme",
                    "name": "Theme",
                    "parent": "grouping-node",
                    "a_share_tickers": ["000001"],
                    "stocks": {"a_share": ["平安银行"]},
                    "supply_data": {
                        "supply_gap_pct": 20,
                        "expansion_cycle_months": 12,
                        "price_change_6m": 10,
                        "domestic_substitution_rate": 30,
                        "supplier_concentration": 60,
                        "sanctions_risk": False,
                    },
                }
            ],
        },
    ],
}


def _prepare(monkeypatch, tmp_path: Path, *, missing_daily: bool = False):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "readiness.db")
    monkeypatch.setattr(audit, "load_domain_chain", lambda domain_id: CHAIN)
    monkeypatch.setattr(audit, "get_open_trade_dates", lambda start, end, market: ["2026-08-03", "2026-08-04"])
    monkeypatch.setattr(
        audit,
        "get_domain_history_metadata",
        lambda domain_id: {
            "policy_version": "domain_history_policy_v1",
            "blocking_reasons": [],
            "effective_from": "2026-07-01",
            "config_version": "domain_config_test_v1",
            "chain_version": "chain_config_test_v1",
        },
    )
    monkeypatch.setattr(
        audit,
        "_load_universe_scope",
        lambda universe_snapshot_id: {"strict_ready": True, "status": "passed", "reason": None, "snapshot": {"snapshot_id": universe_snapshot_id}},
    )
    from app.object_graph import service as graph_service
    from app.domains.catalog import flatten_chain_nodes
    monkeypatch.setattr(graph_service, "domain_context", lambda domain: (flatten_chain_nodes(CHAIN), "fixture"))
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_member_v2
            (snapshot_id, entity_id, stock_code, is_included, is_tradable,
             eligibility_status, quality_status, state_quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("scope-1", "stock:000001.SZ", "000001", 1, 1, "eligible", "passed", "verified"),
        )
        for trade_date in ([] if missing_daily else ["2026-08-03", "2026-08-04"]):
            conn.execute(
                "INSERT INTO stock_daily_v2 (trade_date, stock_code, open, close, source_id, fetched_at, quality_status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (trade_date, "000001", 10, 10.5, "tushare/daily", f"{trade_date}T16:00:00Z", "verified"),
            )
        conn.execute(
            "INSERT INTO stock_score_snapshot_v2 (snapshot_id, stock_code, score_version, snapshot_date, as_of, total_score, universe_snapshot_id, scope_status, created_at, updated_at, score_kind, analysis_cutoff, domain_id, chain_node_id, config_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'research_fit', ?5, 'demo', 'theme', 'fixture')",
            ("stock-score-1", "000001", "stock_alpha_rule_v1", "2026-08-04", "2026-08-04T16:00:00+08:00", 70, "scope-1", "resolved", "2026-08-04T16:00:00Z", "2026-08-04T16:00:00Z"),
        )
        conn.commit()
    finally:
        conn.close()


def test_historical_theme_score_readiness_passes_for_complete_inputs(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)

    result = audit.inspect_historical_theme_score_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    assert result["strict_ready"] is True
    assert result["status"] == "strict_ready"
    assert result["writes_performed"] is False
    assert result["future_data_used"] is False


def test_historical_theme_score_readiness_aggregates_grouping_node_inputs(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)

    result = audit.inspect_historical_theme_score_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    mapping = next(item for item in result["layers"] if item["key"] == "chain_a_share_mapping")
    bottleneck = next(item for item in result["layers"] if item["key"] == "theme_bottleneck_inputs")
    assert mapping["expected_count"] == 2
    assert bottleneck["expected_count"] == 2
    assert result["strict_ready"] is True


def test_historical_theme_score_readiness_blocks_missing_daily_fact(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path, missing_daily=True)

    result = audit.inspect_historical_theme_score_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    assert result["strict_ready"] is False
    assert "stock_daily_lookback_incomplete" in result["blocking_reasons"]
    daily = next(item for item in result["layers"] if item["key"] == "stock_daily_lookback")
    assert daily["missing_count"] == 2


def test_historical_theme_score_readiness_blocks_before_config_effective_date(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    monkeypatch.setattr(
        audit,
        "get_domain_history_metadata",
        lambda domain_id: {
            "policy_version": "domain_history_policy_v1",
            "blocking_reasons": [],
            "effective_from": "2026-08-05",
            "config_version": "domain_config_test_v1",
            "chain_version": "chain_config_test_v1",
        },
    )

    result = audit.inspect_historical_theme_score_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    assert "domain_config_not_effective_on_target" in result["blocking_reasons"]
