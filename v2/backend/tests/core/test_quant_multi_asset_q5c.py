"""Core unit tests for Package Q5C: ETF, Convertible Bond, Index Futures Hedging & Options IV."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from app.main import create_app
from app.quant_studio.contracts import ExecutionContext, TargetIntent
from app.quant_studio.execution_astock import PortfolioLedger
from app.quant_studio.execution_multi_asset import (
    CBExecutionModel,
    ETFExecutionModel,
    FuturesHedgeRequest,
    apply_futures_hedge_to_equity_run,
)
from app.quant_studio.options_iv_timing import compute_options_iv_timing


@pytest.mark.core
def test_etf_zero_stamp_duty_and_t0_cross_border() -> None:
    model = ETFExecutionModel(t_plus_0_symbols={"513100.XSHG"})
    ledger = PortfolioLedger(cash=100_000.0)
    mkt = {"513100.XSHG": {"open": 2.0, "close": 2.0}}
    ctx = ExecutionContext(trade_day="2026-01-05", execution_price_mode="next_open")

    fills_buy, _ = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="513100.XSHG", target_weight=0.5)],
        mkt,
        {"ledger": ledger, "nav_ref": 100_000.0},
        ctx,
    )
    assert len(fills_buy) == 1
    assert fills_buy[0].stamp_duty == 0.0
    # T+0 cross-border ETF can be sold on the exact same day!
    fills_sell, blocked = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="513100.XSHG", target_weight=0.0)],
        mkt,
        {"ledger": ledger, "nav_ref": 100_000.0},
        ctx,
    )
    assert len(blocked) == 0
    assert len(fills_sell) == 1
    assert fills_sell[0].stamp_duty == 0.0


@pytest.mark.core
def test_cb_t0_zero_stamp_duty_and_10_bond_lot() -> None:
    model = CBExecutionModel()
    ledger = PortfolioLedger(cash=100_000.0)
    mkt = {"113050.XSHG": {"open": 120.0, "close": 120.0}}
    ctx = ExecutionContext(trade_day="2026-01-05", execution_price_mode="next_open")

    fills_buy, _ = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="113050.XSHG", target_qty=125)],
        mkt,
        {"ledger": ledger, "nav_ref": 100_000.0},
        ctx,
    )
    assert len(fills_buy) == 1
    assert fills_buy[0].filled_qty == 120.0  # Rounded down to 10-bond lot
    assert fills_buy[0].stamp_duty == 0.0

    # Same-day T+0 full sell succeeds with 0 stamp duty
    fills_sell, blocked = model.execute_day(
        [TargetIntent(trade_day="2026-01-05", instrument_id="113050.XSHG", target_qty=0)],
        mkt,
        {"ledger": ledger, "nav_ref": 100_000.0},
        ctx,
    )
    assert len(blocked) == 0
    assert len(fills_sell) == 1
    assert fills_sell[0].filled_qty == 120.0
    assert fills_sell[0].stamp_duty == 0.0


@pytest.mark.core
def test_futures_dynamic_beta_hedge_converges_net_beta_to_zero() -> None:
    rng = np.random.default_rng(7)
    n_days = 60
    start = date(2026, 1, 2)
    days = [(start + timedelta(days=i)).isoformat() for i in range(n_days)]
    mkt_rets = rng.normal(0.0005, 0.012, size=n_days)
    # Stock portfolio with true beta = 1.0 + steady daily alpha = +0.0008
    stock_rets = 1.0 * mkt_rets + 0.0008 + rng.normal(0.0, 0.001, size=n_days)
    stock_nav = np.cumprod(1.0 + stock_rets)
    bench_nav = np.cumprod(1.0 + mkt_rets)

    eq_df = pl.DataFrame({"trade_day": days, "nav": stock_nav, "benchmark_nav": bench_nav})

    # Futures with contract roll on day 30 (IF2601 -> IF2602 with explicit -15 pt basis discount)
    fut_rows = []
    px_old = 4000.0
    px_new = 3985.0
    for i, td in enumerate(days):
        if i > 0:
            px_old *= 1.0 + mkt_rets[i]
            px_new *= 1.0 + mkt_rets[i]
        if i < 30:
            fut_rows.append({"trade_day": td, "contract_code": "IF2601", "settle_price": px_old, "is_main": True})
        elif i == 30:
            # Both old and new contract prices available on roll day for true MTM + roll
            fut_rows.append({"trade_day": td, "contract_code": "IF2601", "settle_price": px_old, "is_main": False})
            fut_rows.append({"trade_day": td, "contract_code": "IF2602", "settle_price": px_new, "is_main": True})
        else:
            fut_rows.append({"trade_day": td, "contract_code": "IF2602", "settle_price": px_new, "is_main": True})

    res = apply_futures_hedge_to_equity_run(
        FuturesHedgeRequest(
            run_id="synthetic_run",
            variety="IF",
            hedge_ratio=1.0,
            dynamic_beta=True,
            beta_window=15,
            initial_capital=20_000_000.0,
        ),
        equity_curve_override=eq_df,
        futures_bars_override=pl.DataFrame(fut_rows),
    )
    summary = res["summary"]
    assert summary["roll_count"] == 1
    assert abs(summary["unhedged_beta"] - 1.0) < 0.15
    assert abs(summary["hedged_beta"]) <= 0.10, f"Hedged net beta {summary['hedged_beta']} did not converge to 0 +/- 0.1"


@pytest.mark.core
def test_options_iv_timing_and_routes() -> None:
    days = [f"2026-01-{d:02d}" for d in range(1, 26)]
    ivs = [0.16] * 20 + [0.18, 0.22, 0.28, 0.35, 0.42]
    res = compute_options_iv_timing(
        source="index",
        lookback_days=20,
        opt_df_override=pl.DataFrame({"trade_day": days, "atm_iv": ivs}),
    )
    assert res["count"] == 25
    assert res["latest"]["iv_percentile"] >= 0.95
    assert res["latest"]["timing_scaler"] == 0.50

    app = create_app()
    paths = {getattr(rt, "path", "") for rt in app.routes}
    assert "/api/v2/quant/multi-asset/backtest" in paths
    assert "/api/v2/quant/multi-asset/futures-hedge" in paths
    assert "/api/v2/quant/options/iv-timing" in paths
