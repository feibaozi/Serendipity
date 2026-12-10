import json
from pathlib import Path

from app.db import connection
from app.db.connection import get_conn, init_db
from app.scoring.explainable import STOCK_ALPHA_SCORE_VERSION
from app.signals import historical_linkage_recompute as linkage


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


def _stock_score() -> dict:
    return {
        "score_type": "stock_alpha",
        "score_version": STOCK_ALPHA_SCORE_VERSION,
        "total_score": 72.5,
        "rating": "watch",
        "quality_status": "passed",
        "factors": [
            {
                "factor_id": "capital_behavior",
                "raw_value": {"volume_ratio": 1.2},
                "score": 68,
            }
        ],
        "source_quality": {"quality_status": "passed"},
    }


def _theme_score(strict_ready: bool = True) -> dict:
    return {
        "status": "partial" if strict_ready else "blocked",
        "gate": {
            "strict_ready": strict_ready,
            "blocking_reasons": [] if strict_ready else ["theme_score_input_incomplete"],
        },
        "result_count": 1 if strict_ready else 0,
        "partial_count": 1 if strict_ready else 0,
        "blocked_count": 0,
        "results": [
            {
                "theme_id": "theme-a",
                "theme_name": "Theme A",
                "status": "partial",
                "missing_inputs": [],
                "recomputed": {
                    "score_version": "theme_mainline_dynamic_v3",
                    "total_score": 63.0,
                    "rating": "neutral",
                    "quality_status": "partial",
                    "formula": "bottleneck*0.40 + mapping*0.20 + catalyst*0.20 + momentum*0.20",
                    "methodology": "fixture score",
                    "weights": {"bottleneck": 0.40, "mapping": 0.20, "catalyst": 0.20, "momentum": 0.20},
                    "factors": [],
                    "source_quality": {"quality_status": "partial"},
                },
            }
        ] if strict_ready else [],
    }


def _prepare(monkeypatch, tmp_path: Path, *, strict_ready: bool = True) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "historical-linkage.db")
    monkeypatch.setattr(linkage, "load_domain_chain", lambda domain_id: {"layers": []})
    monkeypatch.setattr(linkage, "flatten_chain_nodes", lambda chain: [NODE])
    monkeypatch.setattr(linkage, "resolve_universe_scope", lambda snapshot_id: {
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
    monkeypatch.setattr(linkage, "recompute_historical_theme_score", lambda **kwargs: _theme_score(strict_ready))

    from app.object_graph import service as graph_service
    monkeypatch.setattr(graph_service, "domain_context", lambda domain: ([NODE], "fixture"))
    init_db()
    conn = get_conn()
    try:
        score = _stock_score()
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
            INSERT INTO market_environment_snapshot_v2
            (snapshot_id, trade_date, as_of, score_version, total_score,
             regime_label, quality_status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "env-1", "2026-08-04", "2026-08-04T16:00:00+08:00", "market_environment_rule_v1",
                58.0, "neutral", "passed", "2026-08-04T16:00:00Z", "2026-08-04T16:00:00Z",
            ),
        )
        conn.commit()
    finally:
        conn.close()


def test_historical_linkage_is_read_only_and_chains_four_layers(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    conn = get_conn()
    try:
        before = conn.execute("SELECT COUNT(*) FROM theme_score_snapshot_v2").fetchone()[0]
    finally:
        conn.close()

    result = linkage.recompute_historical_scoring_linkage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "partial"
    assert result["gate"]["strict_ready"] is True
    assert result["writes_performed"] is False
    assert result["future_data_used"] is False
    assert result["theme_count"] == 1
    assert result["signal_count"] == 1
    assert result["layers"]["theme_score"]["result_count"] == 1
    assert result["layers"]["theme_stage"]["result_count"] == 1
    assert result["layers"]["chain_opportunity"]["result_count"] == 1
    assert result["layers"]["trade_signal"]["result_count"] == 1
    assert result["themes"][0]["signals"][0]["stock_code"] == "000001"
    assert result["explanation_policy"]["contract_version"] == "historical_scoring_explanation_v1"
    assert result["quality_summary"]["evidence_count"] >= 1
    theme = result["themes"][0]
    assert theme["explanation"]["component_count"] == 4
    assert theme["theme_score"]["recomputed"]["calculation_explanation"]["formula"]
    assert theme["theme_stage"]["calculation_explanation"]["rule_checks"]
    assert theme["chain_opportunity"]["calculation_explanation"]["formula"]
    signal = theme["signals"][0]
    assert signal["source_quality"]["theme_score_version"] == "theme_mainline_dynamic_v3"
    assert signal["source_quality"]["linkage_status"] == "aligned"
    assert signal["calculation_explanation"]["formula"]
    assert signal["calculation_explanation"]["rule_checks"]

    conn = get_conn()
    try:
        after = conn.execute("SELECT COUNT(*) FROM theme_score_snapshot_v2").fetchone()[0]
    finally:
        conn.close()
    assert after == before


def test_historical_linkage_blocks_before_downstream_calculation(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path, strict_ready=False)

    result = linkage.recompute_historical_scoring_linkage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["status"] == "blocked"
    assert result["gate"]["strict_ready"] is False
    assert result["themes"] == []
    assert result["writes_performed"] is False


def test_historical_linkage_excludes_confirmed_financial_boundary(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    monkeypatch.setattr(
        linkage,
        "list_confirmed_financial_exemption_cells",
        lambda: [{
            "case_id": "exc-1",
            "stock_code": "000001",
            "report_period": "2026-06-30",
            "field": "netprofit_yoy",
            "evidence": {"source_ids": ["tushare/fina_indicator", "baostock/financial"]},
        }],
    )

    result = linkage.recompute_historical_scoring_linkage(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    signal = result["themes"][0]["signals"][0]
    assert signal["status"] == "excluded"
    assert signal["quality_status"] == "individual_boundary"
    assert signal["total_score"] is None
    assert signal["boundary_cells"][0]["field"] == "netprofit_yoy"
    assert result["excluded_signal_count"] == 1
    assert result["layers"]["trade_signal"]["status"] == "succeeded"
