"""Core unit tests for Quant Studio Package Q3B:
Python Event-Driven Strategy SDK (subprocess isolation, LookAheadViolationError, AST gate),
2D Parameter Sensitivity Grid Sweep (4x4 -> N_trials += 16 + plateau score),
and Rolling / Expanding Walk-Forward testing.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from app.db.connection import init_db
from app.main import create_app
from app.quant_studio.declarative_strategy import DeclarativeStrategy, DeclarativeStrategyConfig
from app.quant_studio.factor_combiner import FactorCombineConfig, FactorWeightSpec
from app.quant_studio.overfit_basic import get_trial_ledger_summary
from app.quant_studio.param_sweep import ParamSweepConfig, run_2d_param_sweep
from app.quant_studio.strategy_registry import get_strategy_detail, register_python_sdk_strategy
from app.quant_studio.strategy_sdk import (
    LookAheadViolationError,
    StrategySecurityError,
    run_python_sdk_backtest,
    run_python_strategy_in_subprocess,
)
from app.quant_studio.walk_forward import WalkForwardConfig, run_walk_forward

pytestmark = pytest.mark.core


def _build_panel(n_days: int = 30, n_stocks: int = 12, seed: int = 505) -> tuple[pl.DataFrame, dict[str, pl.DataFrame]]:
    rng = np.random.default_rng(seed)
    start = date(2026, 1, 5)
    days = []
    cur = start
    while len(days) < n_days:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    stocks = [f"{600000 + i:06d}.XSHG" for i in range(n_stocks)]
    prices = np.full(n_stocks, 10.0, dtype=np.float64)
    base_alpha = rng.normal(0.0, 1.0, size=n_stocks)

    rows = []
    fac_rows = []
    for td in days:
        day_alpha = 0.8 * base_alpha + 0.2 * rng.normal(0.0, 1.0, size=n_stocks)
        rets = 0.005 * day_alpha + rng.normal(0.0, 0.015, size=n_stocks)
        prices = prices * (1.0 + np.clip(rets, -0.09, 0.09))
        for i, inst in enumerate(stocks):
            px = float(prices[i])
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "open": px,
                    "high": px * 1.01,
                    "low": px * 0.99,
                    "close": px,
                    "hfq_close": px,
                    "volume_shares": 1_000_000.0,
                    "amount_yuan": 1_000_000.0 * px,
                    "ret_1d": float(rets[i]),
                    "market_cap": 1e10,
                    "up_limit": round(px * 1.1, 2),
                    "down_limit": round(px * 0.9, 2),
                    "is_st": False,
                    "is_suspended": False,
                    "is_limit_up": False,
                    "is_limit_down": False,
                    "is_one_word_limit_up": False,
                    "is_one_word_limit_down": False,
                    "is_tradable": True,
                    "sw_l1_code": "801010",
                }
            )
            fac_rows.append({"trade_day": td, "instrument_id": inst, "raw_value": float(day_alpha[i])})
    return pl.DataFrame(rows), {"f_alpha": pl.DataFrame(fac_rows)}


def test_python_sdk_valid_strategy_end_to_end_fills() -> None:
    """Valid Python SDK strategy runs in isolated subprocess and executes exact fills via AStockExecutionModel."""
    panel, _ = _build_panel(n_days=8, n_stocks=4, seed=601)
    days = sorted(panel["trade_day"].unique().to_list())
    code = """
class MyStrategy(BaseEventStrategy):
    def initialize(self, ctx):
        ctx.user_data["rebal_count"] = 0

    def handle_bar(self, ctx, bar_slice):
        hist = ctx.data.get_history(count=3, fields=["close"])
        if hist.height > 0 and ctx.user_data["rebal_count"] == 0:
            ctx.user_data["rebal_count"] += 1
            for inst in sorted(bar_slice.keys())[:2]:
                ctx.order_target_percent(inst, 0.45, reason="sdk_initial_buy")
"""
    res = run_python_sdk_backtest(
        strategy_id="sdk_demo_q3b",
        code=code,
        panel=panel,
        benchmark_returns={d: 0.0 for d in days},
        corporate_actions={},
        initial_capital=200_000.0,
        persist=False,
        write_db=False,
    )
    assert res["kpis"]["total_trades"] >= 2
    assert len(res["code_sha256"]) == 64
    assert res["kpis"]["trading_days"] == 8


def test_python_sdk_blocks_lookahead_and_unsafe_ast() -> None:
    """Attempting to read T+1 future data must raise LookAheadViolationError;
    dangerous imports must raise StrategySecurityError before subprocess launch."""
    panel, _ = _build_panel(n_days=6, n_stocks=3, seed=602)

    lookahead_code = """
def handle_bar(ctx, bar_slice):
    # Explicitly try to peek at a future date beyond current_day
    ctx.data.get_price("600000.XSHG", trade_day="2099-12-31")
"""
    with pytest.raises(LookAheadViolationError):
        run_python_strategy_in_subprocess(code=lookahead_code, panel=panel)

    lookahead_hist_code = """
def handle_bar(ctx, bar_slice):
    ctx.data.get_history(count=5, end_date="2099-12-31")
"""
    with pytest.raises(LookAheadViolationError):
        run_python_strategy_in_subprocess(code=lookahead_hist_code, panel=panel)

    unsafe_code = """
import os
def handle_bar(ctx, bar_slice):
    os.remove("foo.txt")
"""
    with pytest.raises(StrategySecurityError):
        run_python_strategy_in_subprocess(code=unsafe_code, panel=panel)


def test_python_sdk_strategy_registration_immutable() -> None:
    """Registering a Python SDK strategy stores immutable SHA-256 version with strategy_kind=python_event."""
    init_db()
    code = """
def handle_bar(ctx, bar_slice):
    pass
"""
    r1 = register_python_sdk_strategy(
        strategy_id="sdk_reg_q3b",
        name="Python SDK 示例策略",
        code=code,
        universe_id="HS300",
    )
    assert r1["version"] == "v1"
    assert r1["strategy_kind"] == "python_event"
    assert len(r1["code_sha256"]) == 64

    detail = get_strategy_detail("sdk_reg_q3b")
    assert detail is not None
    assert detail["strategy_kind"] == "python_event"
    assert len(detail["versions"]) == 1


def test_param_sweep_4x4_increments_16_trials_and_full_matrix() -> None:
    """4x4 2D parameter sweep must produce a complete 4x4 matrix (0 missing) and record N_trials += 16."""
    init_db()
    panel, factors = _build_panel(n_days=25, n_stocks=12, seed=701)
    days = sorted(panel["trade_day"].unique().to_list())
    strat = DeclarativeStrategy(
        strategy_id="sweep_strat_q3b",
        version="v1",
        config=DeclarativeStrategyConfig(
            universe_id="ALL_A",
            combine_config=FactorCombineConfig(factors=[FactorWeightSpec(factor_id="f_alpha")]),
            rebalance_freq="weekly",
            top_n=4,
            buy_rank_limit=4,
            hold_rank_limit=6,
            weighting_method="equal",
            max_single_weight=0.35,
            use_regime_scaler=False,
        ),
    )

    before_n = get_trial_ledger_summary("sweep_strat_q3b")["n_trials"]
    res = run_2d_param_sweep(
        ParamSweepConfig(
            strategy_id="sweep_strat_q3b",
            param_x_name="top_n",
            param_x_values=[2, 4, 6, 8],
            param_y_name="hold_rank_limit",
            param_y_values=[4, 6, 8, 10],
            metric="sharpe_annual",
            record_trials=True,
        ),
        base_strategy=strat,
        panel=panel,
        factor_frames=factors,
        benchmark_returns={d: 0.0 for d in days},
    )
    after_n = get_trial_ledger_summary("sweep_strat_q3b")["n_trials"]

    assert after_n - before_n == 16
    assert res["trials_recorded"] == 16
    assert len(res["matrix"]) == 4
    assert all(len(row) == 4 for row in res["matrix"])
    assert all(np.isfinite(val) for row in res["matrix"] for val in row)
    assert 0.0 <= res["plateau"]["plateau_score"] <= 1.0


def test_walk_forward_rolling_and_expanding_non_overlapping_and_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Rolling & Expanding Walk-Forward produce strictly non-overlapping folds + Sample-Adequacy Guard,
    and Q3B routes mount cleanly."""
    panel, factors = _build_panel(n_days=40, n_stocks=10, seed=801)
    days = sorted(panel["trade_day"].unique().to_list())
    strat = DeclarativeStrategy(
        strategy_id="wf_strat_q3b",
        version="v1",
        config=DeclarativeStrategyConfig(
            universe_id="ALL_A",
            combine_config=FactorCombineConfig(factors=[FactorWeightSpec(factor_id="f_alpha")]),
            rebalance_freq="weekly",
            top_n=4,
            buy_rank_limit=4,
            hold_rank_limit=6,
            weighting_method="equal",
            max_single_weight=0.35,
            use_regime_scaler=False,
        ),
    )

    for mode in ("rolling", "expanding"):
        wf = run_walk_forward(
            WalkForwardConfig(
                strategy_id="wf_strat_q3b",
                mode=mode,
                train_days=15,
                test_days=8,
                step_days=8,
                candidate_params=[{"top_n": 3}, {"top_n": 5}],
            ),
            base_strategy=strat,
            panel=panel,
            factor_frames=factors,
            benchmark_returns={d: 0.0 for d in days},
        )
        assert wf["fold_count"] >= 2
        assert wf["sample_adequacy"]["level"] == "short_sample_prototype"
        for f in wf["folds"]:
            assert f["train_end"] < f["test_start"]
        if mode == "expanding":
            assert wf["folds"][1]["train_days"] > wf["folds"][0]["train_days"]

    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    expected = {
        "/api/v2/quant/strategies/python-sdk/dry-run",
        "/api/v2/quant/strategies/python-sdk/register",
        "/api/v2/quant/backtests/param-sweep",
        "/api/v2/quant/backtests/walk-forward",
    }
    assert expected.issubset(paths)


def test_param_sweep_multipod_causal_grid_and_guards(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Multi-Pod strategies natively support 2D parameter sweep on portfolio axes and reject stock-only axes cleanly."""
    from datetime import date, timedelta
    from app.quant_studio.config import get_quant_config
    from app.quant_studio.multi_pod import MultiPodConfig, compose_multipod_portfolio

    init_db()
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(tmp_path / "lake"))
    rng = np.random.default_rng(909)
    days = [(date(2024, 1, 2) + timedelta(days=i)).isoformat() for i in range(90)]
    r1 = rng.normal(0.0008, 0.012, size=len(days))
    r2 = rng.normal(0.0005, 0.007, size=len(days))
    nav1 = np.cumprod(1.0 + r1)
    nav2 = np.cumprod(1.0 + r2)
    curves = {
        "pod_leg_a": pl.DataFrame({"trade_day": days, "nav": nav1, "bench_nav": np.ones(len(days)), "ret": r1, "excess_ret": r1}),
        "pod_leg_b": pl.DataFrame({"trade_day": days, "nav": nav2, "bench_nav": np.ones(len(days)), "ret": r2, "excess_ret": r2}),
    }
    qcfg = get_quant_config()
    qcfg.ensure_lake_dirs()
    composed = compose_multipod_portfolio(
        MultiPodConfig(
            name="测试黄金双轨组合",
            run_ids=["pod_leg_a", "pod_leg_b"],
            allocation_method="risk_parity",
            rebalance_mode="causal_monthly",
            cov_lookback_days=30,
            dd_control_enabled=True,
            dd_step1_threshold=-0.06,
            dd_step2_threshold=-0.12,
            persist_backtest_run=False,
        ),
        quant_config=qcfg,
        run_curves_override=curves,
    )
    mp_sid = f"mp_{composed['multipod_id']}"
    bench_zero = {d: 0.0 for d in days}

    # 1) Valid 3x3 DD threshold sweep on Multi-Pod
    before_n = get_trial_ledger_summary(mp_sid)["n_trials"]
    res = run_2d_param_sweep(
        ParamSweepConfig(
            strategy_id=mp_sid,
            param_x_name="dd_step1_threshold",
            param_x_values=[-0.04, -0.06, -0.08],
            param_y_name="dd_step2_threshold",
            param_y_values=[-0.08, -0.12, -0.16],
            metric="sharpe_annual",
            record_trials=True,
        ),
        run_curves_override=curves,
        benchmark_returns=bench_zero,
        quant_config=qcfg,
    )
    after_n = get_trial_ledger_summary(mp_sid)["n_trials"]
    assert res["strategy_kind"] == "multi_pod"
    assert res["trials_recorded"] == 9
    assert after_n - before_n == 9
    assert len(res["matrix"]) == 3 and all(len(row) == 3 for row in res["matrix"])
    assert all(np.isfinite(val) for row in res["matrix"] for val in row)
    assert 0.0 <= res["plateau"]["plateau_score"] <= 1.0

    # 2) Valid cov_lookback_days x allocation_method sweep
    res2 = run_2d_param_sweep(
        ParamSweepConfig(
            strategy_id=mp_sid,
            param_x_name="cov_lookback_days",
            param_x_values=[25, 40],
            param_y_name="allocation_method",
            param_y_values=["inv_volatility", "risk_parity"],
            metric="calmar_ratio",
            record_trials=False,
        ),
        run_curves_override=curves,
        benchmark_returns=bench_zero,
        quant_config=qcfg,
    )
    assert res2["strategy_kind"] == "multi_pod"
    assert len(res2["cells"]) == 4

    # 3) Stock-only axis on Multi-Pod raises clean human-readable ValueError (never raw DeclarativeStrategyConfig error)
    with pytest.raises(ValueError, match="Multi-Pod 组合策略不支持扫描选股参数"):
        run_2d_param_sweep(
            ParamSweepConfig(
                strategy_id=mp_sid,
                param_x_name="top_n",
                param_x_values=[10, 20],
                param_y_name="hold_rank_limit",
                param_y_values=[30, 50],
                record_trials=False,
            ),
            run_curves_override=curves,
            benchmark_returns=bench_zero,
            quant_config=qcfg,
        )

    # 4) Unsupported python_event strategy raises clean ValueError
    register_python_sdk_strategy(
        strategy_id="sdk_no_sweep_q3b",
        name="SDK 不可扫测试",
        code="def handle_bar(ctx, bar_slice):\n    pass\n",
        universe_id="HS300",
    )
    with pytest.raises(ValueError, match="暂不支持 2D 参数热力图扫描"):
        run_2d_param_sweep(
            ParamSweepConfig(
                strategy_id="sdk_no_sweep_q3b",
                param_x_name="top_n",
                param_x_values=[10, 20],
                param_y_name="hold_rank_limit",
                param_y_values=[30, 50],
                record_trials=False,
            ),
            quant_config=qcfg,
        )

    # 5) Multi-Pod Walk-Forward rolling & expanding strictly chronological & non-overlapping
    for mode in ("rolling", "expanding"):
        wf_mp = run_walk_forward(
            WalkForwardConfig(
                strategy_id=mp_sid,
                mode=mode,
                train_days=30,
                test_days=15,
                step_days=15,
                candidate_params=[{"dd_step1_threshold": -0.05}, {"dd_step1_threshold": -0.08}],
            ),
            run_curves_override=curves,
            benchmark_returns=bench_zero,
            quant_config=qcfg,
        )
        assert wf_mp["strategy_kind"] == "multi_pod"
        assert wf_mp["fold_count"] >= 2
        for f in wf_mp["folds"]:
            assert f["train_end"] < f["test_start"]

    # 6) Unsupported python_event strategy in Walk-Forward raises clean ValueError
    with pytest.raises(ValueError, match="暂不支持 Walk-Forward 滚动验证"):
        run_walk_forward(
            WalkForwardConfig(strategy_id="sdk_no_sweep_q3b", train_days=20, test_days=10),
            quant_config=qcfg,
        )
