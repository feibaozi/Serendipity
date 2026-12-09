from pathlib import Path
from copy import deepcopy

from app.db import connection
from app.db.connection import get_conn, init_db
from app.themes import historical_theme_v2_readiness as audit


CHAIN = {
    "layers": [
        {"layer": 0, "nodes": [{"id": "root", "name": "Root"}]},
        {
            "layer": 2,
            "nodes": [
                {
                    "id": "theme",
                    "name": "Theme",
                    "mapping_scope": "a_share",
                    "a_share_tickers": ["000001"],
                    "key_suppliers": ["Supplier"],
                    "supply_data": {
                        "supply_gap_pct": 20,
                        "expansion_cycle_months": 12,
                        "domestic_substitution_rate": 30,
                        "supplier_concentration": 60,
                    },
                },
                {
                    "id": "overseas_reference",
                    "name": "Overseas Reference",
                    "mapping_scope": "overseas_reference",
                    "international_mapping": {"example": "reference evidence"},
                    "supply_data": {
                        "supply_gap_pct": 10,
                        "expansion_cycle_months": 12,
                        "domestic_substitution_rate": 20,
                        "supplier_concentration": 40,
                    },
                }
            ],
        },
    ],
}


def _prepare(monkeypatch, tmp_path: Path, *, complete: bool = True):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "readiness.db")
    monkeypatch.setattr(audit, "load_domain_chain", lambda domain_id: CHAIN)
    monkeypatch.setattr(audit, "get_open_trade_dates", lambda start, end, market: ["2026-08-03", "2026-08-04"])
    monkeypatch.setattr(
        audit,
        "get_domain_history_metadata",
        lambda domain_id: {
            "blocking_reasons": [],
            "effective_from": "2026-07-01",
            "config_version": "domain_config_test_v1",
            "chain_version": "chain_config_test_v1",
        },
    )
    monkeypatch.setattr(
        audit,
        "_load_universe_scope",
        lambda universe_snapshot_id: {"strict_ready": True, "status": "passed", "snapshot": {"snapshot_id": universe_snapshot_id}},
    )
    monkeypatch.setattr(
        audit,
        "get_fact_coverage_summary",
        lambda **kwargs: {
            "status": "passed" if complete else "partial",
            "complete_stock_count": 1 if complete else 0,
            "stock_count": 1,
            "layers": [],
        },
    )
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
            ("scope-1", "stock:000001", "000001", 1, 1, "eligible", "passed", "verified"),
        )
        for trade_date in ["2026-08-03", "2026-08-04"]:
            conn.execute(
                "INSERT INTO stock_daily_v2 (trade_date, stock_code, open, close, source_id, fetched_at, quality_status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (trade_date, "000001", 10, 10.5, "tushare/daily", f"{trade_date}T16:00:00Z", "verified"),
            )
        conn.execute(
            """
            INSERT INTO stock_financial_v2
            (report_period, stock_code, announce_date, roe, grossprofit_margin,
             revenue_yoy, netprofit_yoy, debt_to_assets, source_id, fetched_at, quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("2026-06-30", "000001", "2026-07-20", 10, 20, 8, 9, 45, "tushare/fina_indicator", "2026-08-04T16:00:00Z", "verified"),
        )
        conn.commit()
    finally:
        conn.close()


def test_v2_readiness_passes_and_marks_catalyst_non_blocking(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    result = audit.inspect_historical_theme_v2_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    assert result["readiness_version"] == "historical_theme_score_v2_readiness_v1"
    assert result["strict_ready"] is True
    assert result["writes_performed"] is False
    assert result["future_data_used"] is False
    assert result["score_versions"]["industrial_logic"] == "theme_industrial_logic_v1"
    assert not any(item["key"] == "catalyst_evidence" for item in result["layers"])
    mapping = next(item for item in result["layers"] if item["key"] == "chain_a_share_mapping")
    assert mapping["expected_count"] == 1
    assert mapping["covered_count"] == 1
    assert mapping["reference_only_detail_node_count"] == 1


def test_v2_readiness_allows_optional_industrial_neutral_fields(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    chain = deepcopy(CHAIN)
    for layer in chain["layers"]:
        for node in layer.get("nodes", []):
            node.get("supply_data", {}).pop("supplier_concentration", None)
    monkeypatch.setattr(audit, "load_domain_chain", lambda domain_id: chain)

    result = audit.inspect_historical_theme_v2_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    assert result["strict_ready"] is True
    industrial = next(item for item in result["layers"] if item["key"] == "industrial_logic_inputs")
    assert industrial["status"] == "passed"
    assert industrial["defaulted_items"]


def test_v2_readiness_allows_reference_nodes_without_local_supply_fields(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    chain = deepcopy(CHAIN)
    reference = chain["layers"][1]["nodes"][1]
    reference["supply_data"] = {}
    monkeypatch.setattr(audit, "load_domain_chain", lambda domain_id: chain)

    result = audit.inspect_historical_theme_v2_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    industrial = next(item for item in result["layers"] if item["key"] == "industrial_logic_inputs")
    assert industrial["status"] == "passed"
    assert industrial["missing_items"] == []


def test_v2_readiness_uses_financial_institution_field_rule(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO stock_basic_v2
            (stock_code, stock_name, industry, source_id, fetched_at, quality_status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("000001", "Demo Securities", "证券", "tushare/stock_basic", "2026-08-04T16:00:00Z", "passed"),
        )
        conn.execute(
            "UPDATE stock_financial_v2 SET grossprofit_margin=NULL WHERE stock_code=?",
            ("000001",),
        )
        conn.commit()
    finally:
        conn.close()

    result = audit.inspect_historical_theme_v2_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    financial = next(item for item in result["layers"] if item["key"] == "stock_financial_history")
    assert financial["status"] == "passed"
    assert financial["missing_items"] == []


def test_v2_readiness_blocks_incomplete_fact_inputs(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path, complete=False)
    result = audit.inspect_historical_theme_v2_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    assert result["strict_ready"] is False
    assert "stock_fact_rule_v2_inputs_incomplete" in result["blocking_reasons"]


def test_v2_readiness_rejects_date_before_domain_effective_from(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    monkeypatch.setattr(
        audit,
        "get_domain_history_metadata",
        lambda domain_id: {
            "blocking_reasons": [],
            "effective_from": "2026-08-05",
            "config_version": "domain_config_test_v1",
            "chain_version": "chain_config_test_v1",
        },
    )
    result = audit.inspect_historical_theme_v2_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    assert "domain_config_not_effective_on_target" in result["blocking_reasons"]


def test_v2_readiness_exposes_actionable_fact_and_daily_gaps(monkeypatch, tmp_path: Path):
    _prepare(monkeypatch, tmp_path)
    monkeypatch.setattr(
        audit,
        "get_fact_coverage_summary",
        lambda **kwargs: {
            "status": "partial",
            "complete_stock_count": 0,
            "stock_count": 1,
            "incomplete_layers": ["stock_daily_v2"],
            "truncated": False,
            "layers": [
                {
                    "key": "stock_daily_v2",
                    "status": "partial",
                    "missing_stock_codes": ["000001"],
                    "partial_stock_codes": [],
                }
            ],
        },
    )
    monkeypatch.setattr(audit, "_query_stock_daily_pairs", lambda stock_codes, history_dates: {("2026-08-04", "000001")})

    result = audit.inspect_historical_theme_v2_readiness(
        trade_date="2026-08-04",
        domain_id="demo",
        universe_snapshot_id="scope-1",
        lookback_sessions=2,
    )

    fact = next(item for item in result["layers"] if item["key"] == "stock_fact_rule_v2_inputs")
    daily = next(item for item in result["layers"] if item["key"] == "stock_daily_lookback")
    assert any(item.startswith("stock_daily_v2:") and "000001" in item for item in fact["missing_items"])
    assert fact["gap_summary"]["missing_stock_codes_by_layer"] == {"stock_daily_v2": ["000001"]}
    assert daily["gap_summary"]["missing_pair_count"] == 1
    assert daily["gap_summary"]["missing_dates"] == ["2026-08-03"]
