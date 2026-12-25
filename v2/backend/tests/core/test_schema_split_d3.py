from __future__ import annotations

import sqlite3
from pathlib import Path

from app.db.connection import get_conn, init_db
from app.platform_data import query_facade, sync_engine
from app.scheduler import qdc_runs, runs


def test_default_init_db_loads_only_core_schema(monkeypatch) -> None:
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    monkeypatch.delenv("SERENDIPITY_INCLUDE_LEGACY_SCHEMA", raising=False)

    init_db()
    conn = get_conn()
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert len(tables) == 89
        assert "user_compare_preset_v1" in tables
        assert "user_chart_drawing_v1" in tables
        assert "standard_object_v2" in tables
        assert "user_research_note_v1" in tables
        assert "user_external_signal_link_v1" in tables
        assert "pipeline_run_v2" in tables
        assert "backtest_run_v2" in tables
        assert "quant_factor_v1" in tables
        assert "quant_trial_ledger_v1" in tables
        assert "quant_paper_portfolio_v1" in tables
        assert "quant_paper_nav_v1" in tables
        assert "quant_paper_position_v1" in tables
        assert "quant_paper_order_v1" in tables
        assert "quant_ml_model_v1" in tables
        assert "quant_ml_train_run_v1" in tables
        assert "quant_gp_job_v1" in tables
        assert "quant_multipod_v1" in tables
        assert "quant_copilot_run_v1" in tables
        assert "quant_alpha_evolve_session_v1" in tables
        assert "user_watchlist_item_v1" in tables
        assert "stock_daily_v2" not in tables
        assert "knowledge_change_set_v2" not in tables
        assert "market_universe_snapshot_v2" not in tables
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_legacy_compat_schema_loads_only_when_opted_in(monkeypatch) -> None:
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "1")

    init_db()
    conn = get_conn()
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert len(tables) == 163
        assert "stock_daily_v2" in tables
        assert "knowledge_change_set_v2" in tables
        assert "market_universe_snapshot_v2" in tables
    finally:
        conn.close()


def test_modularized_backend_facades_preserve_exports() -> None:
    assert callable(sync_engine.sync_qdc_market)
    assert callable(sync_engine.run_qdc_platform_sync)
    assert callable(query_facade.get_watermarks)
    assert callable(query_facade.get_qdc_watermarks_overview)
    assert callable(query_facade.get_stock_qdc_five_domains)
    assert callable(query_facade.get_backtest_price_grid)
    assert callable(query_facade.get_market_pulse)
    assert callable(qdc_runs.get_pipeline_run)
    assert callable(qdc_runs.run_qdc_eod_update_stage)
    assert runs.get_pipeline_run is qdc_runs.get_pipeline_run
    assert "qdc_platform_sync" in runs.ALLOWED_TASKS
    assert "qdc_eod_update" in runs.ALLOWED_TASKS
