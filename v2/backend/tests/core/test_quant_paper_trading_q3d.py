"""Core unit tests for Quant Studio Package Q3D:
Manual EOD Paper Trading (5-day advance, strict idempotency, limit-up block audit,
Implementation Shortfall) & ADR-05 Read-Only Subjective Bridge.
"""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from app.db.connection import get_conn, init_db
from app.main import create_app
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.contracts import TargetIntent
from app.quant_studio.paper_trading import (
    advance_paper_portfolio_eod,
    deploy_paper_portfolio,
    get_paper_portfolio_detail,
    list_paper_portfolios,
)
from app.quant_studio.subjective_bridge import (
    get_stock_quant_reference,
    get_workspace_quant_summary,
)

pytestmark = pytest.mark.core


def _bar(td: str, inst: str, px: float, *, ret_1d: float = 0.0, is_one_word_up: bool = False) -> dict:
    return {
        "trade_day": td,
        "instrument_id": inst,
        "open": px,
        "high": px,
        "low": px,
        "close": px,
        "hfq_close": px,
        "volume_shares": 2_000_000.0,
        "amount_yuan": 2_000_000.0 * px,
        "ret_1d": ret_1d,
        "up_limit": round(px * 1.1, 2) if not is_one_word_up else px,
        "down_limit": round(px * 0.9, 2),
        "is_st": False,
        "is_suspended": False,
        "is_limit_up": is_one_word_up,
        "is_limit_down": False,
        "is_one_word_limit_up": is_one_word_up,
        "is_one_word_limit_down": False,
        "is_tradable": True,
    }


def test_paper_trading_5_day_advance_idempotent_and_limit_up_block() -> None:
    """5 consecutive manual EOD advances + duplicate same-day idempotency (0 duplicates)
    + one-word limit-up buy blocked cleanly + Implementation Shortfall calculated."""
    init_db()
    port = deploy_paper_portfolio(
        name="价值动量测试模拟盘",
        strategy_id="strat_paper_q3d",
        strategy_version="v1",
        initial_capital=500_000.0,
    )
    pid = port["portfolio_id"]
    assert any(p["portfolio_id"] == pid for p in list_paper_portfolios())

    days = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"]
    panel = pl.DataFrame(
        [
            _bar("2026-01-05", "600000.XSHG", 10.0, ret_1d=0.0),
            _bar("2026-01-05", "600001.XSHG", 20.0, ret_1d=0.0),
            # Day 2: 600001 hits one-word limit-up -> buy blocked!
            _bar("2026-01-06", "600000.XSHG", 10.2, ret_1d=0.02),
            _bar("2026-01-06", "600001.XSHG", 22.0, ret_1d=0.10, is_one_word_up=True),
            _bar("2026-01-07", "600000.XSHG", 10.5, ret_1d=0.0294),
            _bar("2026-01-07", "600001.XSHG", 22.5, ret_1d=0.0227),
            _bar("2026-01-08", "600000.XSHG", 10.4, ret_1d=-0.0095),
            _bar("2026-01-08", "600001.XSHG", 22.2, ret_1d=-0.0133),
            _bar("2026-01-09", "600000.XSHG", 10.8, ret_1d=0.0385),
            _bar("2026-01-09", "600001.XSHG", 23.0, ret_1d=0.0360),
        ]
    )

    for idx, td in enumerate(days):
        intents = [
            TargetIntent(trade_day=td, instrument_id="600000.XSHG", target_weight=0.50),
            TargetIntent(trade_day=td, instrument_id="600001.XSHG", target_weight=0.40),
        ]
        r = advance_paper_portfolio_eod(
            pid,
            trade_day=td,
            panel=panel,
            next_day_intents=intents,
            benchmark_return=0.005,
        )
        assert r["already_processed"] is False
        if idx == 1:
            # On 2026-01-06, 600000 fills and 600001 is blocked by one-word limit-up
            assert r["orders_executed"] >= 1
            assert r["orders_blocked"] >= 1

    # Re-advancing the same day must be strictly idempotent (0 duplicate rows!)
    dup = advance_paper_portfolio_eod(pid, trade_day="2026-01-09", panel=panel, next_day_intents=[])
    assert dup["already_processed"] is True
    assert dup["orders_executed"] == 0

    detail = get_paper_portfolio_detail(pid)
    assert detail is not None
    assert len(detail["nav_curve"]) == 5
    assert any(o["status"] == "blocked" and o["block_reason"] == "one_word_limit" for o in detail["recent_orders"])
    assert isinstance(detail["nav_curve"][-1]["implementation_shortfall_bps"], float)


def test_subjective_bridge_read_only_and_zero_score_mutation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Subjective bridge returns style percentiles & paper holdings strictly read-only,
    leaving subjective stock_score_snapshot_v2 rows untouched; Q3D routes mount cleanly."""
    init_db()
    qcfg = QuantStudioConfig(
        qdc_root=tmp_path / "qdc",
        quant_lake_root=tmp_path / "lake",
        market_db_path=None,
        app_db_path=tmp_path / "app.sqlite",
    )
    # Seed 1 style factor parquet in isolated tmp_path lake
    fdir = qcfg.factors_dir / "style_value_bp"
    fdir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [
            {"trade_day": "2026-12-08", "instrument_id": "600519.XSHG", "raw_value": 0.25},
            {"trade_day": "2026-12-08", "instrument_id": "600000.XSHG", "raw_value": 0.85},
            {"trade_day": "2026-12-08", "instrument_id": "000001.XSHE", "raw_value": 0.55},
        ]
    ).write_parquet(fdir / "v1.parquet")

    conn = get_conn()
    try:
        before_cnt = conn.execute("SELECT COUNT(*) FROM stock_score_snapshot_v2").fetchone()[0]
    finally:
        conn.close()

    ref = get_stock_quant_reference("600519", quant_config=qcfg)
    assert ref["instrument_id"] == "600519.XSHG"
    assert ref["adr_05_read_only"] is True
    assert len(ref["style_exposures"]) == 1
    assert ref["style_exposures"][0]["factor_id"] == "style_value_bp"
    assert 0.0 <= ref["style_exposures"][0]["percentile"] <= 100.0

    ws = get_workspace_quant_summary()
    assert ws["adr_05_read_only"] is True

    conn = get_conn()
    try:
        after_cnt = conn.execute("SELECT COUNT(*) FROM stock_score_snapshot_v2").fetchone()[0]
    finally:
        conn.close()
    assert after_cnt == before_cnt

    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    expected = {
        "/api/v2/quant/paper/portfolios",
        "/api/v2/quant/paper/portfolios/{portfolio_id}",
        "/api/v2/quant/paper/portfolios/{portfolio_id}/advance",
        "/api/v2/quant/subjective-bridge/stock/{symbol}",
        "/api/v2/quant/subjective-bridge/workspace",
    }
    assert expected.issubset(paths)
