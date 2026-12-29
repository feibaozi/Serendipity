"""Core unit tests for Package QR1: institutional backtest KPIs & causal Multi-Pod."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from app.db.connection import init_db
from app.quant_studio.backtest_event import run_event_backtest
from app.quant_studio.backtest_vectorized import (
    BacktestRunConfig,
    compute_backtest_kpis,
)
from app.quant_studio.contracts import TargetIntent
from app.quant_studio.execution_astock import CorporateAction
from app.quant_studio.multi_pod import MultiPodConfig, compose_multipod_portfolio


def _make_weekdays(start: date, count: int) -> list[str]:
    out: list[str] = []
    d = start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _make_synthetic_equity_df(
    days: list[str],
    daily_rets: np.ndarray,
    bench_rets: np.ndarray,
    initial_capital: float = 1_000_000.0,
) -> pl.DataFrame:
    nav = np.cumprod(1.0 + daily_rets)
    bnav = np.cumprod(1.0 + bench_rets)
    eq = initial_capital * nav
    return pl.DataFrame(
        {
            "trade_day": days,
            "equity": eq.tolist(),
            "cash": (eq * 0.15).tolist(),
            "nav": nav.tolist(),
            "benchmark_nav": bnav.tolist(),
            "daily_return": daily_rets.tolist(),
            "benchmark_return": bench_rets.tolist(),
            "turnover": [0.02] * len(days),
            "gross_exposure": [0.85] * len(days),
        }
    )


@pytest.mark.core
def test_qr1_sharpe_rf_yearly_decay_is_oos_and_regime() -> None:
    days = _make_weekdays(date(2022, 1, 3), 800)  # ~3.1 years spanning 2022-2025
    rng = np.random.default_rng(42)
    # 2022-2023 strong alpha, 2024-2025 weaker alpha to test decay & IS/OOS
    daily_rets = np.zeros(len(days), dtype=np.float64)
    bench_rets = rng.normal(0.0001, 0.010, size=len(days))
    for i, td in enumerate(days):
        if td < "2024-01-01":
            daily_rets[i] = bench_rets[i] + 0.0012 + rng.normal(0.0, 0.006)
        else:
            daily_rets[i] = bench_rets[i] + 0.0002 + rng.normal(0.0, 0.008)

    eq_df = _make_synthetic_equity_df(days, daily_rets, bench_rets)
    empty_trades = pl.DataFrame(
        schema={
            "trade_day": pl.Utf8,
            "instrument_id": pl.Utf8,
            "side": pl.Utf8,
            "filled_qty": pl.Float64,
            "fill_price": pl.Float64,
            "commission": pl.Float64,
            "stamp_duty": pl.Float64,
            "transfer_fee": pl.Float64,
            "slippage_cost": pl.Float64,
        }
    )
    empty_blocked = pl.DataFrame(
        schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "block_reason": pl.Utf8}
    )
    regime_labels = ["过热", "偏强", "震荡", "偏弱", "冰点"]
    regime_df = pl.DataFrame(
        {
            "trade_day": days,
            "regime_label": [regime_labels[i % 5] for i in range(len(days))],
            "regime_score": [float((i % 5) * 20 + 10) for i in range(len(days))],
        }
    )

    kpis_rf2 = compute_backtest_kpis(
        eq_df,
        empty_trades,
        empty_blocked,
        initial_capital=1_000_000.0,
        risk_free_rate=0.02,
        strategy_profile="index_enhancement",
        oos_split_date="2024-01-01",
        regime_df=regime_df,
        data_sanity_audit={
            "corrupt_dividends_blocked": 2,
            "extreme_ret_days_flagged": 1,
            "universe_exit_bars_backfilled": 15,
        },
    )
    kpis_rf0 = compute_backtest_kpis(
        eq_df,
        empty_trades,
        empty_blocked,
        initial_capital=1_000_000.0,
        risk_free_rate=0.0,
    )

    # Risk-free rate deduction verified
    assert kpis_rf2["sharpe_annual"] < kpis_rf2["sharpe_raw_rf0"]
    assert abs(kpis_rf0["sharpe_annual"] - kpis_rf0["sharpe_raw_rf0"]) < 1e-6
    assert kpis_rf2["strategy_profile"] == "index_enhancement"
    assert kpis_rf2["excess_max_drawdown"] <= 0.0
    assert kpis_rf2["max_underwater_days"] == kpis_rf2["max_drawdown_days"]

    # Yearly breakdown & concentration
    yb = kpis_rf2["yearly_breakdown"]
    assert len(yb) >= 3
    assert [y["year"] for y in yb] == sorted(y["year"] for y in yb)
    assert kpis_rf2["yearly_excess_win_rate"] is not None
    assert 0.0 <= kpis_rf2["yearly_excess_win_rate"] <= 1.0
    assert kpis_rf2["top_year_profit_share"] is not None
    assert 0.0 < kpis_rf2["top_year_profit_share"] <= 1.0

    # ADR-02: no closed trades -> None (never 0)
    assert kpis_rf2["trade_stats"]["closed_trades"] == 0
    assert kpis_rf2["trade_stats"]["trade_win_rate"] is None
    assert kpis_rf2["trade_stats"]["profit_loss_ratio"] is None

    # Period decay (1Y / 3Y / Full)
    pd_map = kpis_rf2["period_decay"]
    assert pd_map["recent_1y"] is not None
    assert pd_map["recent_3y"] is not None
    assert pd_map["full"] is not None
    assert pd_map["recent_1y"]["trading_days"] == 252
    assert pd_map["recent_3y"]["trading_days"] == 756

    # IS / OOS split
    split = kpis_rf2["is_oos_split"]
    assert split is not None
    assert split["split_date"] == "2024-01-01"
    assert split["is_days"] + split["oos_days"] == len(days)
    assert split["is_kpis"]["sharpe"] > split["oos_kpis"]["sharpe"]
    assert split["oos_sharpe_decay_ratio"] is not None

    # 5-tier market regime breakdown
    rb = kpis_rf2["regime_breakdown"]
    assert len(rb) == 5
    assert [r["regime_label"] for r in rb] == ["过热", "偏强", "震荡", "偏弱", "冰点"]

    # Cost drag & data sanity audit
    assert abs(kpis_rf2["cost_drag"]["avg_cash_ratio"] - 0.15) < 1e-4
    assert kpis_rf2["data_sanity_audit"] == {
        "corrupt_dividends_blocked": 2,
        "extreme_ret_days_flagged": 1,
        "universe_exit_bars_backfilled": 15,
    }


@pytest.mark.core
def test_qr1_fifo_trade_stats_and_dual_track_blocked_breakdown() -> None:
    days = _make_weekdays(date(2024, 1, 2), 30)
    eq_df = _make_synthetic_equity_df(
        days,
        np.full(len(days), 0.001, dtype=np.float64),
        np.full(len(days), 0.0005, dtype=np.float64),
    )
    # 3 closed FIFO trades: 2 wins (+10%, +20%), 1 loss (-5%)
    trades_df = pl.DataFrame(
        {
            "trade_day": [
                "2024-01-02", "2024-01-12",  # A: buy 100 @ 10, sell 100 @ 11 -> +10%, 10d
                "2024-01-03", "2024-01-18",  # B: buy 100 @ 20, sell 100 @ 24 -> +20%, 15d
                "2024-01-04", "2024-01-09",  # C: buy 100 @ 10, sell 100 @ 9.5 -> -5%, 5d
            ],
            "instrument_id": ["000001.XSHE", "000001.XSHE", "000002.XSHE", "000002.XSHE", "000003.XSHE", "000003.XSHE"],
            "side": ["BUY", "SELL", "BUY", "SELL", "BUY", "SELL"],
            "filled_qty": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0],
            "fill_price": [10.0, 11.0, 20.0, 24.0, 10.0, 9.5],
            "commission": [0.0] * 6,
            "stamp_duty": [0.0] * 6,
            "transfer_fee": [0.0] * 6,
            "slippage_cost": [5.0] * 6,
        }
    )
    blocked_df = pl.DataFrame(
        {
            "trade_day": ["2024-01-05"] * 5,
            "instrument_id": ["000001.XSHE"] * 5,
            "block_reason": [
                "limit_up",
                "suspended",
                "insufficient_cash",
                "insufficient_cash",
                "min_lot_size",
            ],
        }
    )

    kpis = compute_backtest_kpis(
        eq_df,
        trades_df,
        blocked_df,
        initial_capital=1_000_000.0,
    )
    ts = kpis["trade_stats"]
    assert ts["closed_trades"] == 3
    assert ts["win_trades"] == 2
    assert ts["loss_trades"] == 1
    assert abs(ts["trade_win_rate"] - (2.0 / 3.0)) < 1e-3
    assert abs(ts["avg_win_pct"] - 0.15) < 1e-4
    assert abs(ts["avg_loss_pct"] - (-0.05)) < 1e-4
    assert abs(ts["profit_loss_ratio"] - 3.0) < 1e-3
    assert abs(ts["avg_holding_days"] - 10.0) < 1e-2

    bb = kpis["blocked_breakdown"]
    assert bb["market_blocked_count"] == 2
    assert bb["sizing_blocked_count"] == 3
    assert bb["total_blocked_count"] == 5
    # market_blocked_rate = 2 / (6 + 2) = 0.25
    assert abs(bb["market_blocked_rate"] - 0.25) < 1e-6
    # total_blocked_rate = 5 / (6 + 5) = 5/11
    assert abs(bb["total_blocked_rate"] - (5.0 / 11.0)) < 1e-5
    assert bb["by_reason"]["insufficient_cash"] == 2
    assert bb["by_reason"]["limit_up"] == 1


@pytest.mark.core
def test_qr1_event_backtest_data_sanity_audit_counts_corrupt_dividends() -> None:
    days = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    panel = pl.DataFrame(
        {
            "trade_day": days,
            "instrument_id": ["601658.XSHG"] * 4,
            "open": [5.0, 5.0, 5.1, 5.2],
            "close": [5.0, 5.1, 5.2, 5.3],
            "vwap": [5.0, 5.05, 5.15, 5.25],
            "ret_1d": [0.0, 0.02, 0.40, 0.019],  # 1 extreme > 35% day
            "amount_yuan": [1e8] * 4,
            "is_suspended": [False] * 4,
            "is_limit_up": [False] * 4,
            "is_limit_down": [False] * 4,
            "is_one_word_limit_up": [False] * 4,
            "is_one_word_limit_down": [False] * 4,
            "is_tradable": [True] * 4,
        }
    )
    intents = [
        TargetIntent(
            trade_day="2024-01-02",
            instrument_id="601658.XSHG",
            target_weight=0.80,
            reason="test",
        )
    ]
    corrupt_actions = {
        "2024-01-04": {
            "601658.XSHG": CorporateAction(
                instrument_id="601658.XSHG",
                ex_date="2024-01-04",
                cash_per_share=2026.0,  # Corrupt upstream year-as-dividend
                bonus_ratio_per_share=0.0,
            )
        }
    }
    res = run_event_backtest(
        BacktestRunConfig(
            strategy_id="test_qr1_sanity",
            engine_type="event_astock",
            initial_capital=100_000.0,
            strategy_profile="absolute_return",
        ),
        panel=panel,
        intents=intents,
        benchmark_returns={d: 0.0 for d in days},
        corporate_actions=corrupt_actions,
        persist=False,
    )
    audit = res["kpis"]["data_sanity_audit"]
    assert audit["corrupt_dividends_blocked"] == 1
    assert audit["extreme_ret_days_flagged"] == 1
    assert res["kpis"]["strategy_profile"] == "absolute_return"


@pytest.mark.core
def test_qr1_multipod_causal_monthly_zero_lookahead_and_cash_parking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "test_multipod_qr1.sqlite"
    monkeypatch.setenv("SERENDIPITY_DB_PATH", str(db_path))
    init_db()

    days = _make_weekdays(date(2023, 1, 3), 260)  # ~12 months
    rng = np.random.default_rng(7)
    r1 = rng.normal(0.0005, 0.006, size=len(days))
    r2 = rng.normal(0.0004, 0.014, size=len(days))

    # Induce a sharp drawdown on pod1+pod2 around day 140..150 to trigger exposure step-down & cash parking
    r1[140:146] = -0.025
    r2[140:146] = -0.025

    def _df_from_r(r: np.ndarray) -> pl.DataFrame:
        return pl.DataFrame(
            {
                "trade_day": days,
                "nav": np.cumprod(1.0 + r).tolist(),
                "ret": r.tolist(),
                "excess_ret": r.tolist(),
            }
        )

    cfg = MultiPodConfig(
        name="qr1_causal_test",
        run_ids=["pod_lowvol", "pod_highvol"],
        allocation_method="inv_volatility",
        rebalance_mode="causal_monthly",
        cov_lookback_days=60,
        rebalance_cost_bps=5.0,
        cash_parking_rate_annual=0.018,
    )
    res_orig = compose_multipod_portfolio(
        cfg,
        run_curves_override={"pod_lowvol": _df_from_r(r1), "pod_highvol": _df_from_r(r2)},
    )

    # Perturb the future tail [180:] violently; prefix [0:180] MUST be bit-for-bit identical!
    cutoff = 180
    r1_pert = r1.copy()
    r2_pert = r2.copy()
    r1_pert[cutoff:] = 0.25 * np.where(np.arange(len(days) - cutoff) % 2 == 0, 1.0, -1.0)
    r2_pert[cutoff:] = -0.30 * np.where(np.arange(len(days) - cutoff) % 2 == 0, 1.0, -1.0)

    res_pert = compose_multipod_portfolio(
        cfg.model_copy(update={"name": "qr1_causal_perturbed"}),
        run_curves_override={"pod_lowvol": _df_from_r(r1_pert), "pod_highvol": _df_from_r(r2_pert)},
    )

    nav_orig = np.array([row["nav"] for row in res_orig["curve"][:cutoff]], dtype=np.float64)
    nav_pert = np.array([row["nav"] for row in res_pert["curve"][:cutoff]], dtype=np.float64)
    max_diff = float(np.max(np.abs(nav_orig - nav_pert)))
    assert max_diff < 1e-12, f"Lookahead leak detected in causal_monthly: max_diff={max_diff}"

    assert res_orig["lookahead_free"] is True
    assert res_orig["rebalance_mode"] == "causal_monthly"
    assert len(res_orig["weight_history"]) >= 8
    assert len(res_orig["yearly_breakdown"]) >= 1
    assert res_orig["kpis"]["dd_scaling_days"] > 0

    # Verify cash parking improves NAV when exposure < 1.0
    res_no_park = compose_multipod_portfolio(
        cfg.model_copy(update={"name": "qr1_no_park", "cash_parking_rate_annual": 0.0}),
        run_curves_override={"pod_lowvol": _df_from_r(r1), "pod_highvol": _df_from_r(r2)},
    )
    assert res_orig["kpis"]["total_return"] > res_no_park["kpis"]["total_return"]


@pytest.mark.core
def test_qr1_blocked_breakdown_deduplicates_delisted_sell_retries() -> None:
    """Consecutive daily deferred-sell retries of delisted/long-suspended stocks collapse to 1 episode each."""
    days = _make_weekdays(date(2024, 1, 2), 120)
    eq_df = _make_synthetic_equity_df(
        days,
        np.full(len(days), 0.0005, dtype=np.float64),
        np.full(len(days), 0.0003, dtype=np.float64),
    )
    trades_df = pl.DataFrame(
        {
            "trade_day": [days[0]] * 100,
            "instrument_id": [f"{i:06d}.XSHE" for i in range(1, 101)],
            "side": ["BUY"] * 100,
            "filled_qty": [100.0] * 100,
            "fill_price": [10.0] * 100,
            "commission": [0.0] * 100,
            "stamp_duty": [0.0] * 100,
            "transfer_fee": [0.0] * 100,
            "slippage_cost": [0.0] * 100,
        }
    )
    # 2 delisted stocks each retried every day for 100 trading days (200 raw suspended sell rows),
    # plus 3 distinct buy limit_up blocks (must NOT be deduplicated) and 5 lot_size rows.
    blocked_rows = []
    for td in days[:100]:
        blocked_rows.append({"trade_day": td, "instrument_id": "000979.XSHE", "side": "sell", "block_reason": "suspended"})
        blocked_rows.append({"trade_day": td, "instrument_id": "000418.XSHE", "side": "sell", "block_reason": "suspended"})
    for idx in range(3):
        blocked_rows.append({"trade_day": days[idx], "instrument_id": "600519.XSHG", "side": "buy", "block_reason": "limit_up"})
    for idx in range(5):
        blocked_rows.append({"trade_day": days[idx], "instrument_id": "000001.XSHE", "side": "buy", "block_reason": "lot_size"})
    blocked_df = pl.DataFrame(blocked_rows)

    kpis = compute_backtest_kpis(eq_df, trades_df, blocked_df, initial_capital=1_000_000.0)
    bb = kpis["blocked_breakdown"]
    assert bb["dedup_applied"] is True
    assert bb["raw_market_blocked_count"] == 203
    assert bb["market_blocked_count"] == 5  # 2 delisted episodes + 3 buy limit_up blocks
    assert bb["deduplicated_retry_rows"] == 198
    assert bb["sizing_blocked_count"] == 5
    # market_blocked_rate = 5 / (100 + 5) ≈ 4.76% (NOT 203 / 303 = 67%!)
    assert abs(bb["market_blocked_rate"] - (5.0 / 105.0)) < 1e-5


@pytest.mark.core
def test_qr1_execution_model_respects_frozen_suspended_insts() -> None:
    """AStockExecutionModel suppresses zombie daily retries for frozen delisted/long-suspended holdings."""
    from app.quant_studio.contracts import ExecutionContext, TargetIntent
    from app.quant_studio.execution_astock import AStockExecutionModel, PortfolioLedger, PositionLot

    ledger = PortfolioLedger(cash=100_000.0)
    ledger.positions["000979.XSHE"] = PositionLot(
        instrument_id="000979.XSHE",
        total_shares=1000,
        sellable_shares=1000,
        avg_cost=1.0,
        last_price=0.28,
    )
    model = AStockExecutionModel()
    ctx = ExecutionContext(trade_day="2020-01-02")
    intents = [TargetIntent(trade_day="2020-01-02", instrument_id="000979.XSHE", target_qty=0.0, side="sell")]

    # Without frozen set -> logs suspended blocked order
    fills1, blk1 = model.execute_day(intents, {}, {"ledger": ledger, "nav_ref": 100_280.0}, ctx)
    assert len(fills1) == 0 and len(blk1) == 1 and blk1[0].block_reason == "suspended"

    # With frozen set -> suppresses zombie retry spam
    fills2, blk2 = model.execute_day(
        intents,
        {},
        {"ledger": ledger, "nav_ref": 100_280.0, "frozen_suspended_insts": {"000979.XSHE"}},
        ctx,
    )
    assert len(fills2) == 0 and len(blk2) == 0


@pytest.mark.core
def test_qr1_active_routes_conserved_at_384() -> None:
    from app.main import create_app

    app = create_app()
    v2_routes = [
        r for r in app.routes if hasattr(r, "path") and str(r.path).startswith("/api/v2")
    ]
    assert len(v2_routes) == 396
