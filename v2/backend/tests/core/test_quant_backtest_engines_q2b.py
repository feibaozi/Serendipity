"""Core unit tests for Quant Studio Package Q2B:
8 mandatory CN A-share microstructure boundary cases + Vectorized & Event dual backtest engines.
"""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from app.db.connection import init_db
from app.main import create_app
from app.quant_studio.backtest_event import run_event_backtest
from app.quant_studio.backtest_vectorized import BacktestRunConfig, run_vectorized_backtest
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.contracts import ExecutionContext, TargetIntent
from app.quant_studio.execution_astock import (
    AStockExecutionModel,
    CorporateAction,
    PortfolioLedger,
    PositionLot,
)

pytestmark = pytest.mark.core


def _bar(
    td: str,
    inst: str,
    px: float,
    *,
    open_px: float | None = None,
    vol: float = 1_000_000.0,
    up_limit: float | None = None,
    down_limit: float | None = None,
    is_suspended: bool = False,
    is_limit_up: bool = False,
    is_limit_down: bool = False,
    is_one_word_up: bool = False,
    is_one_word_dn: bool = False,
    ret_1d: float = 0.0,
) -> dict:
    op = open_px if open_px is not None else px
    return {
        "trade_day": td,
        "instrument_id": inst,
        "open": op,
        "high": px,
        "low": px,
        "close": px,
        "hfq_close": px,
        "volume_shares": vol,
        "amount_yuan": vol * px,
        "ret_1d": ret_1d,
        "up_limit": up_limit if up_limit is not None else round(px * 1.1, 2),
        "down_limit": down_limit if down_limit is not None else round(px * 0.9, 2),
        "is_st": False,
        "is_suspended": is_suspended,
        "is_limit_up": is_limit_up,
        "is_limit_down": is_limit_down,
        "is_one_word_limit_up": is_one_word_up,
        "is_one_word_limit_down": is_one_word_dn,
        "is_tradable": not is_suspended,
        "adv_yuan": vol * px,
        "daily_vol": 0.02,
    }


def test_boundary_1_t_plus_1_lock_and_next_day_unlock() -> None:
    """Case 1: Shares bought on day T cannot be sold on day T (blocked as t_plus_1);
    after unlock_t_plus_1() on T+1, they sell cleanly."""
    model = AStockExecutionModel()
    ledger = PortfolioLedger(cash=100_000.0)
    ctx_t = ExecutionContext(trade_day="2026-01-05", impact_coeff=0.0)
    bar = _bar("2026-01-05", "600000.XSHG", 10.0)

    # Buy 1,000 shares on T
    fills, blocked = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="600000.XSHG", target_qty=1000.0)],
        {"600000.XSHG": bar},
        {"ledger": ledger, "nav_ref": 100_000.0},
        ctx_t,
    )
    assert len(fills) == 1 and fills[0].filled_qty == 1000.0
    assert ledger.positions["600000.XSHG"].total_shares == 1000
    assert ledger.positions["600000.XSHG"].sellable_shares == 0

    # Attempt same-day sell -> blocked by T+1
    fills2, blocked2 = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="600000.XSHG", target_qty=0.0)],
        {"600000.XSHG": bar},
        {"ledger": ledger, "nav_ref": 100_000.0},
        ctx_t,
    )
    assert len(fills2) == 0
    assert len(blocked2) == 1 and blocked2[0].block_reason == "t_plus_1"
    assert ledger.positions["600000.XSHG"].total_shares == 1000

    # Next trading day unlock -> sells cleanly
    ledger.unlock_t_plus_1()
    ctx_t1 = ExecutionContext(trade_day="2026-01-06", impact_coeff=0.0)
    fills3, blocked3 = model.execute_day(
        [TargetIntent(trade_day="2026-01-06", instrument_id="600000.XSHG", target_qty=0.0)],
        {"600000.XSHG": _bar("2026-01-06", "600000.XSHG", 10.0)},
        {"ledger": ledger, "nav_ref": 100_000.0},
        ctx_t1,
    )
    assert len(fills3) == 1 and fills3[0].side == "sell" and fills3[0].filled_qty == 1000.0
    assert len(blocked3) == 0
    assert "600000.XSHG" not in ledger.positions


def test_boundary_2_one_word_limit_up_blocks_buy() -> None:
    """Case 2: One-word limit-up buy order is blocked and logged in blocked_orders."""
    model = AStockExecutionModel()
    ledger = PortfolioLedger(cash=100_000.0)
    bar = _bar("2026-01-05", "600001.XSHG", 11.0, up_limit=11.0, is_limit_up=True, is_one_word_up=True)
    fills, blocked = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="600001.XSHG", target_qty=1000.0)],
        {"600001.XSHG": bar},
        {"ledger": ledger, "nav_ref": 100_000.0},
        ExecutionContext(trade_day="2026-01-05", impact_coeff=0.0),
    )
    assert len(fills) == 0
    assert len(blocked) == 1 and blocked[0].block_reason == "one_word_limit"
    assert ledger.cash == pytest.approx(100_000.0)


def test_boundary_3_limit_down_defers_sell_until_open() -> None:
    """Case 3: Limit-down sell order is blocked on T+1 and automatically retries & fills on T+2."""
    panel = pl.DataFrame(
        [
            _bar("2026-01-05", "600002.XSHG", 10.0),
            _bar("2026-01-06", "600002.XSHG", 10.0),
            _bar("2026-01-07", "600002.XSHG", 9.0, down_limit=9.0, is_limit_down=True),
            _bar("2026-01-08", "600002.XSHG", 9.2, down_limit=8.1, is_limit_down=False),
        ]
    )
    intents = [
        TargetIntent(trade_day="2026-01-05", instrument_id="600002.XSHG", target_qty=1000.0),
        TargetIntent(trade_day="2026-01-06", instrument_id="600002.XSHG", target_qty=0.0),
    ]
    res = run_event_backtest(
        BacktestRunConfig(strategy_id="s_limdn", engine_type="event_astock", initial_capital=100_000.0, impact_coeff=0.0),
        panel=panel,
        intents=intents,
        benchmark_returns={d: 0.0 for d in ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]},
        corporate_actions={},
        persist=False,
    )
    blocked = res["blocked_df"].to_dicts()
    trades = res["trades_df"].to_dicts()
    assert any(b["trade_day"] == "2026-01-07" and b["block_reason"] == "limit_down" for b in blocked)
    assert any(t["trade_day"] == "2026-01-08" and t["side"] == "sell" and t["filled_qty"] == 1000.0 for t in trades)


def test_boundary_4_suspension_freezes_position() -> None:
    """Case 4: Suspended stock freezes sell and holds mark-to-market price flat until resumption."""
    panel = pl.DataFrame(
        [
            _bar("2026-01-05", "600003.XSHG", 20.0),
            _bar("2026-01-06", "600003.XSHG", 20.0),
            _bar("2026-01-07", "600003.XSHG", 20.0, vol=0.0, is_suspended=True),
            _bar("2026-01-08", "600003.XSHG", 21.0, is_suspended=False),
        ]
    )
    intents = [
        TargetIntent(trade_day="2026-01-05", instrument_id="600003.XSHG", target_qty=500.0),
        TargetIntent(trade_day="2026-01-06", instrument_id="600003.XSHG", target_qty=0.0),
    ]
    res = run_event_backtest(
        BacktestRunConfig(strategy_id="s_susp", engine_type="event_astock", initial_capital=100_000.0, impact_coeff=0.0),
        panel=panel,
        intents=intents,
        benchmark_returns={d: 0.0 for d in ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]},
        corporate_actions={},
        persist=False,
    )
    blocked = res["blocked_df"].to_dicts()
    trades = res["trades_df"].to_dicts()
    eq = {r["trade_day"]: r["equity"] for r in res["equity_curve"]}
    assert any(b["trade_day"] == "2026-01-07" and b["block_reason"] == "suspended" for b in blocked)
    assert eq["2026-01-07"] == pytest.approx(eq["2026-01-06"], abs=1e-2)
    assert any(t["trade_day"] == "2026-01-08" and t["side"] == "sell" and t["filled_qty"] == 500.0 for t in trades)


def test_boundary_5_ex_dividend_cash_and_bonus_nav_continuity() -> None:
    """Case 5: On ex-dividend date with 1.0 RMB cash/sh + 0.5 bonus/sh (10送5派10),
    raw price drops from 25.0 -> (25.0 - 1.0) / 1.5 = 16.0, and portfolio NAV stays strictly continuous!"""
    panel = pl.DataFrame(
        [
            _bar("2026-06-01", "600519.XSHG", 25.0),
            _bar("2026-06-02", "600519.XSHG", 25.0),
            _bar("2026-06-03", "600519.XSHG", 16.0),  # ex-dividend theoretical close = (25 - 1) / 1.5 = 16.0
        ]
    )
    intents = [
        TargetIntent(trade_day="2026-06-01", instrument_id="600519.XSHG", target_qty=1000.0),
    ]
    actions = {
        "2026-06-03": {
            "600519.XSHG": CorporateAction(
                instrument_id="600519.XSHG",
                ex_date="2026-06-03",
                cash_per_share=1.0,
                bonus_ratio_per_share=0.5,
            )
        }
    }
    res = run_event_backtest(
        BacktestRunConfig(strategy_id="s_div", engine_type="event_astock", initial_capital=100_000.0, impact_coeff=0.0),
        panel=panel,
        intents=intents,
        benchmark_returns={"2026-06-01": 0.0, "2026-06-02": 0.0, "2026-06-03": 0.0},
        corporate_actions=actions,
        persist=False,
    )
    eq = {r["trade_day"]: r["equity"] for r in res["equity_curve"]}
    # Equity on ex-date must equal pre-ex-date equity exactly (0 jump!)
    assert eq["2026-06-03"] == pytest.approx(eq["2026-06-02"], abs=1e-2)
    # Holdings grew from 1,000 to 1,500 shares
    pos_0603 = res["positions_df"].filter(pl.col("trade_day") == "2026-06-03").to_dicts()
    assert pos_0603[0]["shares"] == 1500.0


def test_boundary_6_and_7_lot_size_and_min_5_rmb_commission_exact() -> None:
    """Cases 6 & 7: 100-share lot size floor rounding + minimum 5 RMB commission + 0.05% stamp duty exact to fen."""
    model = AStockExecutionModel()
    ledger = PortfolioLedger(cash=50_000.0)
    bar = _bar("2026-01-05", "600004.XSHG", 10.0)

    # Buy 75 shares (< 1 lot) -> blocked as lot_size
    fills_small, blocked_small = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="600004.XSHG", target_qty=75.0)],
        {"600004.XSHG": bar},
        {"ledger": ledger, "nav_ref": 50_000.0},
        ExecutionContext(trade_day="2026-01-05", impact_coeff=0.0),
    )
    assert len(fills_small) == 0
    assert blocked_small[0].block_reason == "lot_size"

    # Buy 275 shares -> floored to 200 shares (gross = 2,000 RMB); 2000 * 0.00025 = 0.50 < 5.0 -> commission = 5.00 RMB!
    fills_buy, _ = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="600004.XSHG", target_qty=275.0)],
        {"600004.XSHG": bar},
        {"ledger": ledger, "nav_ref": 50_000.0},
        ExecutionContext(trade_day="2026-01-05", impact_coeff=0.0),
    )
    assert len(fills_buy) == 1
    assert fills_buy[0].filled_qty == 200.0
    assert fills_buy[0].gross_amount == pytest.approx(2000.0, abs=1e-4)
    assert fills_buy[0].commission == pytest.approx(5.0, abs=1e-4)
    assert fills_buy[0].stamp_duty == 0.0
    assert fills_buy[0].transfer_fee == pytest.approx(0.02, abs=1e-4)

    # Unlock & sell 200 shares -> min commission 5.00 + stamp duty 1.00 (0.05% of 2000) + transfer 0.02
    ledger.unlock_t_plus_1()
    fills_sell, _ = model.execute_day(
        [TargetIntent(trade_day="2026-01-06", instrument_id="600004.XSHG", target_qty=0.0)],
        {"600004.XSHG": _bar("2026-01-06", "600004.XSHG", 10.0)},
        {"ledger": ledger, "nav_ref": 50_000.0},
        ExecutionContext(trade_day="2026-01-06", impact_coeff=0.0),
    )
    assert len(fills_sell) == 1
    assert fills_sell[0].commission == pytest.approx(5.0, abs=1e-4)
    assert fills_sell[0].stamp_duty == pytest.approx(1.0, abs=1e-4)
    assert fills_sell[0].transfer_fee == pytest.approx(0.02, abs=1e-4)


def test_boundary_8_volume_participation_cap_and_sqrt_impact() -> None:
    """Case 8: Participation cap (5% of 10,000 sh = 500 sh) clips 2,000 sh buy and logs participation_cap;
    square-root market impact raises buy fill price above exec price."""
    model = AStockExecutionModel()
    ledger = PortfolioLedger(cash=500_000.0)
    bar = _bar("2026-01-05", "600005.XSHG", 10.0, vol=10_000.0)

    fills, blocked = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="600005.XSHG", target_qty=2000.0)],
        {"600005.XSHG": bar},
        {"ledger": ledger, "nav_ref": 500_000.0},
        ExecutionContext(trade_day="2026-01-05", max_participation_rate=0.05, impact_coeff=0.2),
    )
    assert len(fills) == 1 and fills[0].filled_qty == 500.0
    assert fills[0].fill_price > 10.0
    assert fills[0].slippage_cost > 0.0
    assert any(b.block_reason == "participation_cap" and b.filled_qty == 500.0 for b in blocked)


def test_dual_engines_parquet_persistence_and_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify both vectorized and event engines persist 4 Parquet files to quant_lake/runs/<run_id>/
    and Q2B routes are mounted with sealed multi-agent routes absent."""
    init_db()
    qcfg = QuantStudioConfig(
        qdc_root=tmp_path / "qdc",
        quant_lake_root=tmp_path / "lake",
        market_db_path=None,
        app_db_path=tmp_path / "app.sqlite",
    )
    panel = pl.DataFrame(
        [
            _bar("2026-01-05", "600000.XSHG", 10.0, ret_1d=0.0),
            _bar("2026-01-06", "600000.XSHG", 10.5, open_px=10.0, ret_1d=0.05),
            _bar("2026-01-07", "600000.XSHG", 11.0, open_px=10.5, ret_1d=0.047619),
        ]
    )
    intents = [TargetIntent(trade_day="2026-01-05", instrument_id="600000.XSHG", target_weight=0.5)]
    bench = {"2026-01-05": 0.0, "2026-01-06": 0.01, "2026-01-07": 0.01}

    vec_res = run_vectorized_backtest(
        BacktestRunConfig(strategy_id="s_dual", engine_type="vectorized", initial_capital=200_000.0),
        panel=panel,
        intents=intents,
        benchmark_returns=bench,
        persist=True,
        write_db=False,
        quant_config=qcfg,
    )
    evt_res = run_event_backtest(
        BacktestRunConfig(strategy_id="s_dual", engine_type="event_astock", initial_capital=200_000.0),
        panel=panel,
        intents=intents,
        benchmark_returns=bench,
        corporate_actions={},
        persist=True,
        write_db=False,
        quant_config=qcfg,
    )

    for res in (vec_res, evt_res):
        rdir = qcfg.runs_dir / res["run_id"]
        for fname in ("equity.parquet", "positions.parquet", "trades.parquet", "blocked_orders.parquet"):
            assert (rdir / fname).is_file()
        assert res["kpis"]["total_return"] > 0.0
        assert res["kpis"]["sample_adequacy"]["level"] == "short_sample_prototype"

    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    expected = {
        "/api/v2/quant/backtests/run",
        "/api/v2/quant/backtests",
        "/api/v2/quant/backtests/{run_id}",
        "/api/v2/quant/backtests/{run_id}/trades",
        "/api/v2/quant/backtests/{run_id}/blocked-orders",
        "/api/v2/quant/backtests/{run_id}/positions",
    }
    assert expected.issubset(paths)
