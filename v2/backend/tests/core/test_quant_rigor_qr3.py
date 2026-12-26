"""Core unit tests for Package QR3: 5-in-1 causal timing, PIT filters, industry caps, stop-loss & cash parking."""
from __future__ import annotations

from datetime import date, timedelta
import math

import numpy as np
import polars as pl
import pytest

from app.quant_studio.backtest_event import run_event_backtest
from app.quant_studio.backtest_vectorized import BacktestRunConfig
from app.quant_studio.contracts import TargetIntent
from app.quant_studio.declarative_strategy import (
    DeclarativeStrategy,
    DeclarativeStrategyConfig,
    HardFilterConfig,
)
from app.quant_studio.factor_combiner import FactorCombineConfig, FactorWeightSpec
from app.quant_studio.timing_overlays import (
    TimingOverlayConfig,
    compute_timing_exposure_series,
)


def _make_weekdays(start: date, count: int) -> list[str]:
    out: list[str] = []
    d = start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


@pytest.mark.core
def test_qr3_pit_hard_filters_industry_caps_and_empty_months() -> None:
    td_normal = "2024-03-04"
    td_empty = "2024-04-01"
    rows = [
        # Passes everything, IND_A
        {"trade_day": td_normal, "instrument_id": "600001.XSHG", "composite_score": 10.0, "sw_l1_code": "IND_A", "stmt_total_operate_income": 5e8, "stmt_netprofit": 5e7, "fin_roe_kcjq": 8.0, "pe_ttm": 15.0, "market_cap": 1e10, "listed_days": 500},
        # Passes everything, IND_A (2nd in IND_A)
        {"trade_day": td_normal, "instrument_id": "600002.XSHG", "composite_score": 9.0, "sw_l1_code": "IND_A", "stmt_total_operate_income": 5e8, "stmt_netprofit": 5e7, "fin_roe_kcjq": 8.0, "pe_ttm": 15.0, "market_cap": 1e10, "listed_days": 500},
        # Passes everything, IND_A (3rd in IND_A -> should be blocked by max_stocks_per_industry=2)
        {"trade_day": td_normal, "instrument_id": "600003.XSHG", "composite_score": 8.5, "sw_l1_code": "IND_A", "stmt_total_operate_income": 5e8, "stmt_netprofit": 5e7, "fin_roe_kcjq": 8.0, "pe_ttm": 15.0, "market_cap": 1e10, "listed_days": 500},
        # Fails guojiutiao (revenue < 1e8)
        {"trade_day": td_normal, "instrument_id": "600004.XSHG", "composite_score": 20.0, "sw_l1_code": "IND_B", "stmt_total_operate_income": 5e7, "stmt_netprofit": 1e7, "fin_roe_kcjq": 5.0, "pe_ttm": 15.0, "market_cap": 1e10, "listed_days": 500},
        # Fails STAR market exclusion (688*)
        {"trade_day": td_normal, "instrument_id": "688001.XSHG", "composite_score": 19.0, "sw_l1_code": "IND_B", "stmt_total_operate_income": 5e8, "stmt_netprofit": 5e7, "fin_roe_kcjq": 8.0, "pe_ttm": 15.0, "market_cap": 1e10, "listed_days": 500},
        # Passes everything, IND_B
        {"trade_day": td_normal, "instrument_id": "000001.XSHE", "composite_score": 7.0, "sw_l1_code": "IND_B", "stmt_total_operate_income": 5e8, "stmt_netprofit": 5e7, "fin_roe_kcjq": 8.0, "pe_ttm": 15.0, "market_cap": 1e10, "listed_days": 500},
        # Passes everything, IND_C
        {"trade_day": td_normal, "instrument_id": "000002.XSHE", "composite_score": 6.0, "sw_l1_code": "IND_C", "stmt_total_operate_income": 5e8, "stmt_netprofit": 5e7, "fin_roe_kcjq": 8.0, "pe_ttm": 15.0, "market_cap": 1e10, "listed_days": 500},
        # Passes everything, IND_D
        {"trade_day": td_normal, "instrument_id": "000003.XSHE", "composite_score": 5.0, "sw_l1_code": "IND_D", "stmt_total_operate_income": 5e8, "stmt_netprofit": 5e7, "fin_roe_kcjq": 8.0, "pe_ttm": 15.0, "market_cap": 1e10, "listed_days": 500},
        # Empty month row
        {"trade_day": td_empty, "instrument_id": "600001.XSHG", "composite_score": 10.0, "sw_l1_code": "IND_A", "stmt_total_operate_income": 5e8, "stmt_netprofit": 5e7, "fin_roe_kcjq": 8.0, "pe_ttm": 15.0, "market_cap": 1e10, "listed_days": 500},
    ]
    panel = pl.DataFrame(rows)
    cfg = DeclarativeStrategyConfig(
        universe_id="ALL_A",
        combine_config=FactorCombineConfig(
            factors=[FactorWeightSpec(factor_id="f1", direction=1, manual_weight=1.0)],
            method="equal",
        ),
        top_n=5,
        buy_rank_limit=10,
        hold_rank_limit=10,
        weighting_method="score_linear",
        max_single_weight=0.50,
        max_industry_weight=0.30,
        max_stocks_per_industry=2,
        empty_months=[1, 4],
        use_regime_scaler=False,
        hard_filters=HardFilterConfig(
            enable_guojiutiao_basic=True,
            exclude_star_market=True,
            min_listed_days=60,
        ),
    )
    strat = DeclarativeStrategy(strategy_id="qr3_test", version="v1", config=cfg)

    intents = strat.generate_intents(panel, td_normal)
    ids = {it.instrument_id for it in intents}
    # Rejected by guojiutiao & STAR filter
    assert "600004.XSHG" not in ids
    assert "688001.XSHG" not in ids
    # Rejected by max_stocks_per_industry=2
    assert "600003.XSHG" not in ids
    assert ids == {"600001.XSHG", "600002.XSHG", "000001.XSHE", "000002.XSHE", "000003.XSHE"}

    # Check industry hard cap (IND_A sum <= 0.30)
    ind_a_w = sum(it.target_weight or 0.0 for it in intents if it.instrument_id in {"600001.XSHG", "600002.XSHG"})
    assert ind_a_w <= 0.30 + 1e-4
    assert abs(sum(it.target_weight or 0.0 for it in intents) - 1.0) < 1e-3

    # Empty month returns 0 intents (full cash)
    assert strat.generate_intents(panel, td_empty) == []


@pytest.mark.core
def test_qr3_all_five_timing_overlays_strictly_causal() -> None:
    days = _make_weekdays(date(2023, 1, 3), 120)
    rng = np.random.default_rng(123)
    cutoff = 80

    # Build synthetic index OHLCV + multi-stock panel + ERP + thermometer
    rets = rng.normal(0.0004, 0.012, size=len(days))
    closes = 3500.0 * np.cumprod(1.0 + rets)
    highs = closes * (1.0 + np.abs(rng.normal(0.008, 0.004, size=len(days))))
    lows = closes * (1.0 - np.abs(rng.normal(0.008, 0.004, size=len(days))))
    vols = rng.uniform(1e9, 3e9, size=len(days))

    ohlcv_orig = pl.DataFrame({"trade_day": days, "high": highs, "low": lows, "close": closes, "volume": vols})
    highs_p = highs.copy()
    lows_p = lows.copy()
    closes_p = closes.copy()
    highs_p[cutoff:] *= 1.8
    lows_p[cutoff:] *= 0.5
    closes_p[cutoff:] *= 1.4
    ohlcv_pert = pl.DataFrame({"trade_day": days, "high": highs_p, "low": lows_p, "close": closes_p, "volume": vols})

    # Synthetic 4-stock panel
    p_rows_orig: list[dict[str, object]] = []
    p_rows_pert: list[dict[str, object]] = []
    for s_idx in range(4):
        s_rets = rng.normal(0.0005, 0.015, size=len(days))
        s_px = 10.0 * np.cumprod(1.0 + s_rets)
        s_rets_p = s_rets.copy()
        s_rets_p[cutoff:] = np.where(np.arange(len(days) - cutoff) % 2 == 0, 0.09, -0.09)
        s_px_p = 10.0 * np.cumprod(1.0 + s_rets_p)
        for i, td in enumerate(days):
            p_rows_orig.append({"trade_day": td, "instrument_id": f"60000{s_idx}.XSHG", "hfq_close": float(s_px[i]), "ret_1d": float(s_rets[i])})
            p_rows_pert.append({"trade_day": td, "instrument_id": f"60000{s_idx}.XSHG", "hfq_close": float(s_px_p[i]), "ret_1d": float(s_rets_p[i])})
    panel_orig = pl.DataFrame(p_rows_orig)
    panel_pert = pl.DataFrame(p_rows_pert)

    erp_orig = {d: float(0.04 + 0.02 * math.sin(i / 10.0)) for i, d in enumerate(days)}
    erp_pert = dict(erp_orig)
    for d in days[cutoff:]:
        erp_pert[d] = 0.25

    reg_orig = pl.DataFrame({"trade_day": days, "regime_label": ["震荡环境"] * len(days), "regime_score": [55.0] * len(days)})
    reg_pert = pl.DataFrame(
        {
            "trade_day": days,
            "regime_label": ["震荡环境"] * cutoff + ["退潮环境"] * (len(days) - cutoff),
            "regime_score": [55.0] * cutoff + [10.0] * (len(days) - cutoff),
        }
    )

    for mode in ("thermometer", "causal_hmm", "vol_rsrs", "market_breadth", "macro_erp"):
        cfg = TimingOverlayConfig(mode=mode, rsrs_window=14, rsrs_zscore_window=30, breadth_ma_window=10)
        res_a = compute_timing_exposure_series(
            cfg, days, panel=panel_orig, regime_series=reg_orig, index_ohlcv=ohlcv_orig, erp_series=erp_orig
        )
        res_b = compute_timing_exposure_series(
            cfg, days, panel=panel_pert, regime_series=reg_pert, index_ohlcv=ohlcv_pert, erp_series=erp_pert
        )
        diffs = [abs(res_a[d]["exposure"] - res_b[d]["exposure"]) for d in days[:cutoff]]
        assert max(diffs) < 1e-12, f"Lookahead leak in timing mode={mode}: max_diff={max(diffs)}"

    # Verify macro_erp graceful 1.0x fallback when empty
    res_empty = compute_timing_exposure_series(
        TimingOverlayConfig(mode="macro_erp"), days[:10], erp_series={}
    )
    assert all(res_empty[d]["exposure"] == 1.0 for d in days[:10])
    assert all(res_empty[d]["label"] == "erp_unavailable_fallback" for d in days[:10])


@pytest.mark.core
def test_qr3_stop_loss_trailing_stop_hold_limit_up_and_cash_parking() -> None:
    days = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08", "2024-01-09"]
    # Stock A: bought day 2 @ 10.0, drops to 8.5 on day 4 -> triggers 10% fixed stop-loss!
    # Stock B: bought day 2 @ 10.0, rises to 12.0 on day 3 (+20% >= 15% activate), drops to 10.8 on day 4 (-10% <= -8% trailing) -> triggers trailing_stop_profit!
    # Stock C: bought day 2 @ 10.0, hits limit-up on day 3; day 4 rebalance drops C, but hold_prev_limit_up=True keeps C!
    rows = []
    series = {
        "600001.XSHG": [(10.0, 10.0, False), (10.0, 10.0, False), (8.5, 8.5, False), (8.5, 8.5, False), (8.5, 8.5, False), (8.5, 8.5, False)],
        "600002.XSHG": [(10.0, 10.0, False), (10.0, 12.0, False), (10.8, 10.8, False), (10.8, 10.8, False), (10.8, 10.8, False), (10.8, 10.8, False)],
        "600003.XSHG": [(10.0, 10.0, False), (10.0, 11.0, True), (11.2, 11.5, False), (11.5, 11.5, False), (11.5, 11.5, False), (11.5, 11.5, False)],
    }
    for inst, pts in series.items():
        for i, td in enumerate(days):
            op, cl, lu = pts[i]
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "open": op,
                    "close": cl,
                    "vwap": op,
                    "ret_1d": 0.0,
                    "amount_yuan": 1e8,
                    "is_suspended": False,
                    "is_limit_up": lu,
                    "is_limit_down": False,
                    "is_one_word_limit_up": False,
                    "is_one_word_limit_down": False,
                    "is_tradable": True,
                }
            )
    panel = pl.DataFrame(rows)

    # Day 1 signal buys A, B, C (25% each, leaving 25% idle cash); Day 2 signal drops C (rebalance on Day 3)
    intents = [
        TargetIntent(trade_day="2024-01-02", instrument_id="600001.XSHG", target_weight=0.25, reason="buy_a"),
        TargetIntent(trade_day="2024-01-02", instrument_id="600002.XSHG", target_weight=0.25, reason="buy_b"),
        TargetIntent(trade_day="2024-01-02", instrument_id="600003.XSHG", target_weight=0.25, reason="buy_c"),
        # Day 2 (2024-01-03) rebalance signal only asks for A & B (drops C), executed on Day 3 (2024-01-04)
        TargetIntent(trade_day="2024-01-03", instrument_id="600001.XSHG", target_weight=0.25, reason="keep_a"),
        TargetIntent(trade_day="2024-01-03", instrument_id="600002.XSHG", target_weight=0.25, reason="keep_b"),
    ]

    res = run_event_backtest(
        BacktestRunConfig(
            strategy_id="qr3_exec_test",
            engine_type="event_astock",
            initial_capital=200_000.0,
            stock_stop_loss_pct=0.10,
            trailing_stop_activate_pct=0.15,
            trailing_stop_drawdown_pct=0.08,
            hold_prev_limit_up=True,
            cash_parking_mode="rf_rate",
            risk_free_rate=0.03,
        ),
        panel=panel,
        intents=intents,
        benchmark_returns={d: 0.0 for d in days},
        corporate_actions={},
        persist=False,
    )

    trades = res["trades_df"].to_dicts()
    sell_reasons = {(t["instrument_id"], str(t["side"]).upper()): t["reason"] for t in trades if str(t["side"]).upper() == "SELL"}
    assert sell_reasons.get(("600001.XSHG", "SELL")) == "stock_stop_loss"
    assert sell_reasons.get(("600002.XSHG", "SELL")) == "trailing_stop_profit"
    # C hit limit-up on 2024-01-03, so on 2024-01-04 rebalance it was retained (NOT sold!)
    assert ("600003.XSHG", "SELL") not in sell_reasons
    assert res["kpis"]["cost_drag"]["cash_parking_return_contrib"] > 0.0

    # Also test ETF cash parking mode with synthetic ETF returns
    res_etf = run_event_backtest(
        BacktestRunConfig(
            strategy_id="qr3_etf_park",
            engine_type="event_astock",
            initial_capital=200_000.0,
            cash_parking_mode="etf",
            cash_parking_symbol="511880.XSHG",
        ),
        panel=panel,
        intents=intents[:3],
        benchmark_returns={d: 0.0 for d in days},
        corporate_actions={},
        etf_parking_returns={d: 0.001 for d in days},
        persist=False,
    )
    assert res_etf["kpis"]["cost_drag"]["cash_parking_return_contrib"] > 0.0
