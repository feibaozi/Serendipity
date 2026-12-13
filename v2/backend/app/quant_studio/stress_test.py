"""Historical Crisis Window & Serendipity 5-Regime Stress Testing (Package Q3C).

Strictly adheres to ADR-19 Sample-Adequacy Guard:
- Never fabricates returns for historical crises outside the backtest date range;
  uncovered windows are explicitly tagged ``status="data_not_covered"``.
- Always provides 5-state Serendipity Market Environment Thermometer stress slicing.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl

from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.contracts import classify_sample_adequacy
from app.quant_studio.data_provider import QdcDuckDbPanelProvider

HISTORICAL_CRISIS_WINDOWS: list[dict[str, str]] = [
    {"window_id": "2015_leverage_crash", "name": "2015 股灾去杠杆", "start_date": "2015-06-15", "end_date": "2015-08-26"},
    {"window_id": "2018_trade_war", "name": "2018 贸易战与去杠杆熊市", "start_date": "2018-01-29", "end_date": "2018-12-28"},
    {"window_id": "2020_covid_shock", "name": "2020 疫情冲击", "start_date": "2020-01-20", "end_date": "2020-03-23"},
    {"window_id": "2022_lockdown_drawdown", "name": "2022 宏观与疫情双杀", "start_date": "2022-01-04", "end_date": "2022-04-26"},
    {"window_id": "2024_smallcap_liquidity", "name": "2024 小微盘流动性踩踏", "start_date": "2024-01-02", "end_date": "2024-02-05"},
]


def _slice_stress_metrics(rets: np.ndarray, bench_rets: np.ndarray) -> dict[str, Any]:
    if len(rets) == 0:
        return {
            "days": 0,
            "cumulative_return": 0.0,
            "benchmark_return": 0.0,
            "excess_return": 0.0,
            "max_drawdown": 0.0,
            "daily_win_rate": 0.0,
            "worst_day_return": 0.0,
        }
    nav = np.cumprod(1.0 + np.clip(rets, -0.99, 10.0))
    b_nav = np.cumprod(1.0 + np.clip(bench_rets, -0.99, 10.0))
    peaks = np.maximum.accumulate(np.concatenate(([1.0], nav)))[1:]
    dd = (nav / np.maximum(peaks, 1e-12)) - 1.0
    cum_r = float(nav[-1] - 1.0)
    b_r = float(b_nav[-1] - 1.0)
    return {
        "days": int(len(rets)),
        "cumulative_return": round(cum_r, 6),
        "benchmark_return": round(b_r, 6),
        "excess_return": round(cum_r - b_r, 6),
        "max_drawdown": round(float(np.min(dd)), 6),
        "daily_win_rate": round(float(np.mean(rets > 0.0)), 4),
        "worst_day_return": round(float(np.min(rets)), 6),
    }


def run_stress_test(
    equity_df: pl.DataFrame,
    regime_df: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """Evaluate strategy resilience across historical crisis windows & 5 Serendipity market regimes."""
    n_days = equity_df.height
    adequacy = classify_sample_adequacy(n_days)
    if n_days == 0:
        return {
            "trading_days": 0,
            "sample_adequacy": adequacy,
            "historical_crises": [
                {**w, "status": "data_not_covered", "metrics": None} for w in HISTORICAL_CRISIS_WINDOWS
            ],
            "regime_stress_slices": [],
        }

    eq = equity_df.sort("trade_day")
    min_d = str(eq["trade_day"][0])
    max_d = str(eq["trade_day"][-1])

    # 1. Historical crisis windows (strictly honest: uncovered -> data_not_covered)
    crisis_results: list[dict[str, Any]] = []
    for w in HISTORICAL_CRISIS_WINDOWS:
        sub = eq.filter((pl.col("trade_day") >= w["start_date"]) & (pl.col("trade_day") <= w["end_date"]))
        if sub.height < 5:
            crisis_results.append(
                {
                    **w,
                    "status": "data_not_covered",
                    "covered_days": sub.height,
                    "metrics": None,
                }
            )
        else:
            r = sub["daily_return"].to_numpy().astype(np.float64)
            br = sub["benchmark_return"].to_numpy().astype(np.float64) if "benchmark_return" in sub.columns else np.zeros_like(r)
            crisis_results.append(
                {
                    **w,
                    "status": "covered",
                    "covered_days": sub.height,
                    "metrics": _slice_stress_metrics(r, br),
                }
            )

    # 2. Serendipity 5-Regime Market Environment Thermometer slicing
    regime_slices: list[dict[str, Any]] = []
    if regime_df is not None and not regime_df.is_empty():
        joined = eq.join(
            regime_df.select(["trade_day", "regime_label"]),
            on="trade_day",
            how="left",
        ).with_columns(pl.col("regime_label").fill_null("未标注状态"))
        for lbl in ["主升环境", "可交易环境", "震荡环境", "弱势环境", "退潮环境", "未标注状态"]:
            sub = joined.filter(pl.col("regime_label") == lbl)
            if sub.is_empty():
                continue
            r = sub["daily_return"].to_numpy().astype(np.float64)
            br = sub["benchmark_return"].to_numpy().astype(np.float64) if "benchmark_return" in sub.columns else np.zeros_like(r)
            regime_slices.append({"regime_label": lbl, **_slice_stress_metrics(r, br)})

    return {
        "start_date": min_d,
        "end_date": max_d,
        "trading_days": n_days,
        "sample_adequacy": adequacy,
        "historical_crises": crisis_results,
        "regime_stress_slices": regime_slices,
    }


def compute_run_stress_test(
    run_id: str,
    *,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Run historical crisis + 5-regime stress test on a persisted backtest run."""
    qcfg = quant_config or get_quant_config()
    eq_path = qcfg.runs_dir / run_id / "equity.parquet"
    if not eq_path.is_file():
        raise FileNotFoundError(f"Equity artifact not found for run: {run_id}")
    eq_df = pl.read_parquet(eq_path)
    prov = QdcDuckDbPanelProvider(qcfg)
    s_d = str(eq_df["trade_day"].min()) if not eq_df.is_empty() else None
    e_d = str(eq_df["trade_day"].max()) if not eq_df.is_empty() else None
    reg_df = prov.get_market_regime_series(start_date=s_d, end_date=e_d)
    res = run_stress_test(eq_df, reg_df)
    res["run_id"] = run_id
    return res
