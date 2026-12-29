"""Multi-Pod Sub-Strategy Composer & Portfolio-Level Drawdown Control (Package Q4C).

Combines 2..10 independent backtest runs (pods):
- Aligns daily return & excess return series.
- Computes pairwise daily excess return correlation matrix.
- Supports ``fixed``, ``inv_volatility``, ``risk_parity``, and ``max_diversification`` allocation.
- Applies causal portfolio-level max-drawdown step-down exposure scaling
  (e.g. DD <= -5% -> 0.70x, DD <= -10% -> 0.40x).
"""
from __future__ import annotations

import json
import logging
import math
from typing import Any, Literal, Mapping
import uuid

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field
from scipy.optimize import minimize

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.contracts import classify_sample_adequacy
from app.quant_studio.multipod_bandit import run_causal_multipod_bandit
from app.quant_studio.optimizer_hrp import solve_risk_parity

logger = logging.getLogger(__name__)


class MultiPodConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=120)
    run_ids: list[str] = Field(..., min_length=2, max_length=10)
    allocation_method: Literal[
        "fixed", "inv_volatility", "risk_parity", "max_diversification", "bandit_dynamic"
    ] = Field(default="inv_volatility")
    fixed_weights: dict[str, float] | None = None
    bandit_algorithm: Literal["exp3_ix", "decay_linucb"] = Field(default="exp3_ix")
    bandit_min_weight: float = Field(default=0.05, ge=0.0, le=0.45)
    bandit_max_weight: float = Field(default=0.65, gt=0.1, le=1.0)
    bandit_max_daily_shift: float = Field(default=0.05, gt=0.0, le=0.5)
    dd_control_enabled: bool = Field(default=True)
    dd_step1_threshold: float = Field(default=-0.05, lt=0.0, gt=-0.95)
    dd_step1_scale: float = Field(default=0.70, gt=0.0, le=1.0)
    dd_step2_threshold: float = Field(default=-0.10, lt=0.0, gt=-0.95)
    dd_step2_scale: float = Field(default=0.40, gt=0.0, le=1.0)
    rebalance_mode: Literal["causal_monthly", "static_full_sample"] = Field(default="causal_monthly")
    cov_lookback_days: int = Field(default=120, ge=20, le=504)
    rebalance_cost_bps: float = Field(default=5.0, ge=0.0, le=50.0)
    cash_parking_rate_annual: float = Field(default=0.018, ge=0.0, le=0.10)
    benchmark_code: str = Field(default="000300.XSHG", max_length=24)
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    oos_split_date: str | None = Field(default=None, max_length=10)
    risk_free_rate: float = Field(default=0.02, ge=0.0, le=0.15)
    persist_backtest_run: bool = Field(default=True)


def _solve_max_diversification(cov: np.ndarray) -> np.ndarray:
    """Maximize diversification ratio (w^T sigma) / sqrt(w^T Sigma w) s.t. w >= 0, sum(w) = 1."""
    n = cov.shape[0]
    sigma = np.sqrt(np.maximum(np.diag(cov), 1e-12))
    w0 = np.ones(n, dtype=np.float64) / n

    def neg_dr(w: np.ndarray) -> float:
        vol = float(np.sqrt(max(float(w @ cov @ w), 1e-14)))
        return -float(w @ sigma) / vol

    res = minimize(
        neg_dr,
        w0,
        method="SLSQP",
        bounds=[(0.0, 1.0)] * n,
        constraints=[{"type": "eq", "fun": lambda w: float(np.sum(w)) - 1.0}],
        options={"ftol": 1e-9, "maxiter": 200},
    )
    if res.success and np.all(np.isfinite(res.x)) and float(np.sum(res.x)) > 1e-9:
        w = np.clip(res.x, 0.0, 1.0)
        return w / float(np.sum(w))
    return w0


def _compute_pod_weights(
    method: str,
    ret_matrix: np.ndarray,
    run_ids: list[str],
    fixed_weights: dict[str, float] | None,
) -> dict[str, float]:
    n = len(run_ids)
    if method == "fixed":
        if fixed_weights:
            raw = np.array([max(0.0, float(fixed_weights.get(rid, 0.0))) for rid in run_ids], dtype=np.float64)
            s = float(np.sum(raw))
            w = raw / s if s > 1e-12 else np.ones(n, dtype=np.float64) / n
        else:
            w = np.ones(n, dtype=np.float64) / n
    else:
        cov = np.cov(ret_matrix, rowvar=False)
        if cov.ndim == 0:
            cov = np.array([[float(cov)]], dtype=np.float64)
        cov = np.nan_to_num(cov, nan=1e-6) + np.eye(n, dtype=np.float64) * 1e-8
        if method == "inv_volatility":
            vols = np.sqrt(np.maximum(np.diag(cov), 1e-12))
            inv_v = 1.0 / vols
            w = inv_v / float(np.sum(inv_v))
        elif method == "risk_parity":
            rp = solve_risk_parity(instruments=run_ids, cov=cov)
            w = np.array([float(rp["weights"].get(rid, 1.0 / n)) for rid in run_ids], dtype=np.float64)
            w = w / max(float(np.sum(w)), 1e-12)
        elif method == "max_diversification":
            w = _solve_max_diversification(cov)
        else:
            w = np.ones(n, dtype=np.float64) / n

    return {rid: round(float(val), 6) for rid, val in zip(run_ids, w.tolist())}


def _load_run_equity_curve(run_id: str, qcfg: QuantStudioConfig) -> pl.DataFrame:
    run_dir = qcfg.runs_dir / run_id
    eq_path = run_dir / "equity.parquet"
    if not eq_path.exists():
        eq_path = run_dir / "equity_curve.parquet"
    if not eq_path.exists():
        raise FileNotFoundError(f"Equity parquet not found for run_id={run_id} under {run_dir}")
    df = pl.read_parquet(eq_path).sort("trade_day")
    cols = set(df.columns)
    nav_col = "nav" if "nav" in cols else ("portfolio_nav" if "portfolio_nav" in cols else None)
    if nav_col is None:
        raise ValueError(f"No nav column in {eq_path}")
    bench_col = "benchmark_nav" if "benchmark_nav" in cols else None

    out = df.select(
        pl.col("trade_day").cast(pl.Utf8),
        pl.col(nav_col).cast(pl.Float64).alias("nav"),
        (pl.col(bench_col).cast(pl.Float64) if bench_col else pl.lit(1.0)).alias("bench_nav"),
    ).with_columns(
        (pl.col("nav") / pl.col("nav").shift(1) - 1.0).fill_null(0.0).alias("ret"),
        (pl.col("bench_nav") / pl.col("bench_nav").shift(1) - 1.0).fill_null(0.0).alias("bench_ret"),
    ).with_columns(
        (pl.col("ret") - pl.col("bench_ret")).alias("excess_ret")
    )
    return out


def _simulate_multipod(
    cfg: MultiPodConfig,
    *,
    qcfg: QuantStudioConfig,
    run_curves_override: Mapping[str, pl.DataFrame] | None = None,
) -> dict[str, Any]:
    """Run strictly-causal Multi-Pod portfolio simulation without DB side effects."""
    curves: dict[str, pl.DataFrame] = {}
    for rid in cfg.run_ids:
        if run_curves_override is not None and rid in run_curves_override:
            df = run_curves_override[rid].sort("trade_day")
            if "ret" not in df.columns:
                df = df.with_columns((pl.col("nav") / pl.col("nav").shift(1) - 1.0).fill_null(0.0).alias("ret"))
            if "excess_ret" not in df.columns:
                df = df.with_columns(pl.col("ret").alias("excess_ret"))
            curves[rid] = df
        else:
            curves[rid] = _load_run_equity_curve(rid, qcfg)

    common_days: set[str] | None = None
    for df in curves.values():
        ds = set(df["trade_day"].to_list())
        common_days = ds if common_days is None else (common_days & ds)
    days = sorted(common_days or set())
    if cfg.start_date:
        sd = cfg.start_date.strip()
        days = [d for d in days if d >= sd]
    if cfg.end_date:
        ed = cfg.end_date.strip()
        days = [d for d in days if d <= ed]
    if len(days) < 5:
        raise ValueError(f"Insufficient overlapping trading days ({len(days)}) across pods {cfg.run_ids}")

    T = len(days)
    M = len(cfg.run_ids)
    ret_mat = np.zeros((T, M), dtype=np.float64)
    exc_mat = np.zeros((T, M), dtype=np.float64)
    for j, rid in enumerate(cfg.run_ids):
        sub = curves[rid].filter(pl.col("trade_day").is_in(days)).sort("trade_day")
        ret_mat[:, j] = sub["ret"].to_numpy().astype(np.float64)
        exc_mat[:, j] = sub["excess_ret"].to_numpy().astype(np.float64)

    # Excess-return correlation matrix
    corr_raw = np.corrcoef(exc_mat, rowvar=False)
    if corr_raw.ndim == 0:
        corr_raw = np.array([[1.0]], dtype=np.float64)
    corr_clean = np.nan_to_num(corr_raw, nan=0.0)
    np.fill_diagonal(corr_clean, 1.0)
    corr_matrix = [[round(float(v), 4) for v in row] for row in corr_clean.tolist()]

    bandit_meta: dict[str, Any] | None = None
    w_traj: np.ndarray | None = None
    rebalance_turnovers = np.zeros(T, dtype=np.float64)
    weight_history: list[dict[str, Any]] = []
    lookahead_free = True

    if cfg.allocation_method == "bandit_dynamic":
        b_res = run_causal_multipod_bandit(
            exc_mat,
            algorithm=cfg.bandit_algorithm,
            min_weight=cfg.bandit_min_weight,
            max_weight=cfg.bandit_max_weight,
            max_daily_shift=cfg.bandit_max_daily_shift,
        )
        w_traj = b_res["weights_trajectory"]
        weights = {rid: round(float(val), 6) for rid, val in zip(cfg.run_ids, b_res["latest_weights"])}
        bandit_meta = {
            "algorithm": b_res["algorithm"],
            "avg_weights": {rid: round(float(val), 6) for rid, val in zip(cfg.run_ids, b_res["avg_weights"])},
            "latest_weights": weights,
            "min_weight": b_res["min_weight"],
            "max_weight": b_res["max_weight"],
            "max_daily_shift": b_res["max_daily_shift"],
            "max_observed_daily_shift": b_res["max_observed_daily_shift"],
            "causal_verified": True,
        }
        w_vec = np.array([weights[rid] for rid in cfg.run_ids], dtype=np.float64)
        for t_idx in range(T):
            if t_idx > 0:
                rebalance_turnovers[t_idx] = float(np.sum(np.abs(w_traj[t_idx] - w_traj[t_idx - 1]))) * 0.5
            if t_idx == 0 or days[t_idx][:7] != days[t_idx - 1][:7]:
                weight_history.append(
                    {
                        "trade_day": days[t_idx],
                        "weights": {rid: round(float(v), 6) for rid, v in zip(cfg.run_ids, w_traj[t_idx].tolist())},
                    }
                )
    elif cfg.allocation_method == "fixed":
        weights = _compute_pod_weights("fixed", ret_mat, cfg.run_ids, cfg.fixed_weights)
        w_vec = np.array([weights[rid] for rid in cfg.run_ids], dtype=np.float64)
        weight_history.append({"trade_day": days[0], "weights": weights})
    elif cfg.rebalance_mode == "causal_monthly":
        # Strictly causal monthly rolling covariance rebalancing (zero lookahead: only uses [t-L : t])
        w_traj = np.zeros((T, M), dtype=np.float64)
        cur_w = np.ones(M, dtype=np.float64) / M
        cur_w_dict = {rid: round(float(v), 6) for rid, v in zip(cfg.run_ids, cur_w.tolist())}
        weight_history.append({"trade_day": days[0], "weights": cur_w_dict})
        warmup = min(20, max(5, cfg.cov_lookback_days // 6))
        for t_idx in range(T):
            is_month_turn = t_idx > 0 and days[t_idx][:7] != days[t_idx - 1][:7]
            if t_idx >= warmup and (t_idx == warmup or is_month_turn):
                hist_start = max(0, t_idx - int(cfg.cov_lookback_days))
                hist_slice = ret_mat[hist_start:t_idx]  # Strictly < t_idx!
                new_w_dict = _compute_pod_weights(cfg.allocation_method, hist_slice, cfg.run_ids, None)
                new_w = np.array([new_w_dict[rid] for rid in cfg.run_ids], dtype=np.float64)
                rebalance_turnovers[t_idx] = float(np.sum(np.abs(new_w - cur_w))) * 0.5
                cur_w = new_w
                cur_w_dict = new_w_dict
                weight_history.append({"trade_day": days[t_idx], "weights": cur_w_dict})
            w_traj[t_idx] = cur_w
        weights = cur_w_dict
        w_vec = cur_w
    else:
        lookahead_free = False
        weights = _compute_pod_weights(cfg.allocation_method, ret_mat, cfg.run_ids, cfg.fixed_weights)
        w_vec = np.array([weights[rid] for rid in cfg.run_ids], dtype=np.float64)
        weight_history.append({"trade_day": days[0], "weights": weights})

    # Causal portfolio-level max-drawdown step-down control
    # Step thresholds ordered: step2 <= step1 < 0
    th1 = max(cfg.dd_step1_threshold, cfg.dd_step2_threshold)
    th2 = min(cfg.dd_step1_threshold, cfg.dd_step2_threshold)

    nav_raw = 1.0
    nav_ctrl = 1.0
    peak_ctrl = 1.0
    exposure = 1.0
    dd_scaling_days = 0
    exposures: list[float] = []
    ctrl_rets: list[float] = []
    curve_rows: list[dict[str, Any]] = []
    daily_cash_rate = float(cfg.cash_parking_rate_annual) / 252.0
    cost_rate = float(cfg.rebalance_cost_bps) / 10000.0

    for t, td in enumerate(days):
        wt = w_traj[t] if w_traj is not None else w_vec
        r_unscaled = float(ret_mat[t] @ wt) - float(rebalance_turnovers[t]) * cost_rate
        idle_yield = max(0.0, 1.0 - exposure) * daily_cash_rate
        r_scaled = r_unscaled * exposure + idle_yield
        nav_raw *= 1.0 + r_unscaled
        nav_ctrl *= 1.0 + r_scaled
        peak_ctrl = max(peak_ctrl, nav_ctrl)
        dd_ctrl = (nav_ctrl / peak_ctrl) - 1.0

        exposures.append(exposure)
        ctrl_rets.append(r_scaled)
        if exposure < 0.999:
            dd_scaling_days += 1

        curve_rows.append(
            {
                "trade_day": td,
                "nav": round(nav_ctrl, 6),
                "unscaled_nav": round(nav_raw, 6),
                "drawdown": round(dd_ctrl, 6),
                "exposure": round(exposure, 4),
            }
        )

        # Update next-day exposure strictly causally from end-of-day drawdown
        if cfg.dd_control_enabled:
            if dd_ctrl <= th2:
                exposure = float(cfg.dd_step2_scale)
            elif dd_ctrl <= th1:
                exposure = float(cfg.dd_step1_scale)
            else:
                exposure = 1.0
        else:
            exposure = 1.0

    rets_arr = np.asarray(ctrl_rets, dtype=np.float64)
    total_ret = nav_ctrl - 1.0
    ann_ret = (nav_ctrl ** (252.0 / max(1, T))) - 1.0 if nav_ctrl > 0 else -1.0
    vol = float(np.std(rets_arr, ddof=1) * math.sqrt(252.0)) if T >= 2 else 0.0
    rf_daily = float(cfg.risk_free_rate) / 252.0
    sharpe = (
        ((float(np.mean(rets_arr)) - rf_daily) / float(np.std(rets_arr, ddof=1)) * math.sqrt(252.0))
        if T >= 2 and float(np.std(rets_arr, ddof=1)) > 1e-12
        else 0.0
    )
    max_dd = min((r["drawdown"] for r in curve_rows), default=0.0)
    calmar = (ann_ret / abs(max_dd)) if abs(max_dd) > 1e-12 else 0.0

    # Calendar-year breakdown for Multi-Pod portfolio
    yr_map: dict[str, list[int]] = {}
    for idx, td in enumerate(days):
        yr_map.setdefault(td[:4], []).append(idx)
    yearly_breakdown: list[dict[str, Any]] = []
    for yr in sorted(yr_map.keys()):
        idxs = yr_map[yr]
        yr_r = rets_arr[idxs]
        yr_nav = np.cumprod(1.0 + yr_r)
        yr_ret = float(yr_nav[-1] - 1.0)
        yr_peaks = np.maximum.accumulate(np.concatenate(([1.0], yr_nav)))
        yr_dd = float(np.min((np.concatenate(([1.0], yr_nav)) / yr_peaks) - 1.0))
        yr_std = float(np.std(yr_r, ddof=1)) if len(yr_r) >= 2 else 0.0
        yr_sh = float(((np.mean(yr_r) - rf_daily) / yr_std) * math.sqrt(252.0)) if yr_std > 1e-12 else 0.0
        yearly_breakdown.append(
            {
                "year": yr,
                "trading_days": len(idxs),
                "strategy_return": round(yr_ret, 6),
                "sharpe": round(yr_sh, 4),
                "max_drawdown": round(yr_dd, 6),
            }
        )

    kpis = {
        "total_return": round(total_ret, 6),
        "annual_return": round(ann_ret, 6),
        "annual_volatility": round(vol, 6),
        "sharpe": round(sharpe, 4),
        "max_drawdown": round(max_dd, 6),
        "calmar": round(calmar, 4),
        "trading_days": T,
        "dd_scaling_days": dd_scaling_days,
        "avg_exposure": round(float(np.mean(exposures)), 4),
        "lookahead_free": lookahead_free,
        "rebalance_mode": cfg.rebalance_mode,
        "yearly_breakdown": yearly_breakdown,
    }

    adequacy = classify_sample_adequacy(T)
    not_for_live = bool(cfg.allocation_method == "bandit_dynamic" and adequacy["level"] == "short_sample_prototype")

    dd_control: dict[str, Any] = {
        "dd_control_enabled": bool(cfg.dd_control_enabled),
        "dd_step1_threshold": th1,
        "dd_step1_scale": cfg.dd_step1_scale,
        "dd_step2_threshold": th2,
        "dd_step2_scale": cfg.dd_step2_scale,
        "requested_allocation_method": cfg.allocation_method,
        "rebalance_mode": cfg.rebalance_mode,
        "cov_lookback_days": cfg.cov_lookback_days,
        "rebalance_cost_bps": cfg.rebalance_cost_bps,
        "cash_parking_rate_annual": cfg.cash_parking_rate_annual,
        "benchmark_code": cfg.benchmark_code,
        "lookahead_free": lookahead_free,
        "weight_history": weight_history,
    }
    if bandit_meta is not None:
        dd_control["bandit_meta"] = bandit_meta

    return {
        "days": days,
        "curve_rows": curve_rows,
        "ctrl_rets": ctrl_rets,
        "exposures": exposures,
        "rebalance_turnovers": rebalance_turnovers.tolist(),
        "weights": weights,
        "weight_history": weight_history,
        "corr_matrix": corr_matrix,
        "bandit_meta": bandit_meta,
        "lookahead_free": lookahead_free,
        "kpis": kpis,
        "yearly_breakdown": yearly_breakdown,
        "adequacy": adequacy,
        "not_for_live": not_for_live,
        "dd_control": dd_control,
    }


def _persist_multipod_backtest_run(
    *,
    multipod_id: str,
    strategy_id: str,
    cfg: MultiPodConfig,
    sim: Mapping[str, Any],
    qcfg: QuantStudioConfig,
    initial_capital: float = 1_000_000.0,
    strategy_profile: str = "auto",
) -> dict[str, Any]:
    """Materialize a Multi-Pod simulation as a standard quant_backtest_run_v1 record + equity.parquet.

    Allows Tab 4 (overlay comparison, Verdict banner, yearly breakdown, IS/OOS, regime slices)
    and Tab 5 (CPCV / PBO / Block Bootstrap) to inspect Multi-Pod runs seamlessly with zero DDL changes.
    """
    from app.quant_studio.backtest_vectorized import compute_backtest_kpis, load_benchmark_returns
    from app.quant_studio.data_provider import QdcDuckDbPanelProvider
    from app.quant_studio.overfit_basic import record_backtest_trial
    from app.quant_studio.strategy_registry import record_lineage_edge

    days: list[str] = list(sim["days"])
    curve_rows: list[dict[str, Any]] = list(sim["curve_rows"])
    ctrl_rets: list[float] = list(sim["ctrl_rets"])
    exposures: list[float] = list(sim["exposures"])
    turnovers: list[float] = list(sim["rebalance_turnovers"])

    bench_ret_map = load_benchmark_returns(cfg.benchmark_code, days, config=qcfg)
    bench_nav = 1.0
    eq_rows: list[dict[str, Any]] = []
    for idx, td in enumerate(days):
        cr = curve_rows[idx]
        d_ret = float(ctrl_rets[idx])
        b_ret = float(bench_ret_map.get(td, 0.0))
        bench_nav *= 1.0 + b_ret
        nav_v = float(cr["nav"])
        exc_nav = nav_v / max(1e-12, bench_nav)
        exp_v = float(exposures[idx])
        eq_rows.append(
            {
                "trade_day": td,
                "equity": round(float(initial_capital) * nav_v, 2),
                "cash": round(float(initial_capital) * nav_v * max(0.0, 1.0 - exp_v), 2),
                "nav": round(nav_v, 6),
                "benchmark_nav": round(bench_nav, 6),
                "daily_return": round(d_ret, 6),
                "benchmark_return": round(b_ret, 6),
                "excess_nav": round(exc_nav, 6),
                "drawdown": round(float(cr["drawdown"]), 6),
                "turnover": round(float(turnovers[idx]), 6),
                "cash_ratio": round(max(0.0, 1.0 - exp_v), 4),
                "gross_exposure": round(exp_v, 4),
                "exposure": round(exp_v, 4),
                "holding_count": len(cfg.run_ids),
                "unscaled_nav": round(float(cr["unscaled_nav"]), 6),
            }
        )

    eq_df = pl.DataFrame(eq_rows)
    empty_trades = pl.DataFrame(
        schema={
            "trade_day": pl.Utf8,
            "instrument_id": pl.Utf8,
            "side": pl.Utf8,
            "filled_qty": pl.Float64,
            "fill_price": pl.Float64,
        }
    )
    empty_blocked = pl.DataFrame(schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "reason": pl.Utf8})

    degraded_warnings: list[str] = []
    regime_df: pl.DataFrame | None = None
    try:
        prov = QdcDuckDbPanelProvider(qcfg)
        rdf = prov.get_market_regime_series(start_date=days[0], end_date=days[-1])
        if rdf is not None and not rdf.is_empty():
            regime_df = rdf
    except Exception as exc:
        logger.warning(
            "[quant_studio.multi_pod] failed to load market regime series (%s..%s): %s",
            days[0],
            days[-1],
            exc,
        )
        degraded_warnings.append(f"市场温度计五档序列读取降级，本次未生成微观市场环境切片（{exc}）")
        regime_df = None

    eff_profile = "multi_asset" if strategy_profile == "auto" else strategy_profile
    std_kpis = compute_backtest_kpis(
        eq_df,
        empty_trades,
        empty_blocked,
        initial_capital=float(initial_capital),
        risk_free_rate=float(cfg.risk_free_rate),
        strategy_profile=eff_profile,
        oos_split_date=cfg.oos_split_date,
        regime_df=regime_df,
    )

    mp_kpis = sim["kpis"]
    dd_ctrl = sim["dd_control"]
    std_kpis["pod_track_type"] = "multi_pod"
    std_kpis["multipod_id"] = multipod_id
    std_kpis["allocation_method"] = cfg.allocation_method
    std_kpis["rebalance_mode"] = cfg.rebalance_mode
    std_kpis["lookahead_free"] = bool(sim["lookahead_free"])
    std_kpis["avg_exposure"] = float(mp_kpis["avg_exposure"])
    std_kpis["dd_scaling_days"] = int(mp_kpis["dd_scaling_days"])
    std_kpis["dd_control_enabled"] = bool(cfg.dd_control_enabled)
    std_kpis["dd_step1_threshold"] = float(dd_ctrl["dd_step1_threshold"])
    std_kpis["dd_step1_scale"] = float(dd_ctrl["dd_step1_scale"])
    std_kpis["dd_step2_threshold"] = float(dd_ctrl["dd_step2_threshold"])
    std_kpis["dd_step2_scale"] = float(dd_ctrl["dd_step2_scale"])
    std_kpis["weights"] = dict(sim["weights"])
    std_kpis["pod_run_ids"] = list(cfg.run_ids)

    run_id = f"bt_mp_{uuid.uuid4().hex[:10]}"
    run_dir = qcfg.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    eq_df.write_parquet(run_dir / "equity.parquet")

    now = utc_now_iso()
    adequacy = sim["adequacy"]
    rel_dir = f"runs/{run_id}"

    # Record immutable trial ledger audit
    try:
        trial_audit = record_backtest_trial(
            strategy_family_id=strategy_id,
            run_id=run_id,
            trial_kind="backtest",
            params={
                "multipod_id": multipod_id,
                "allocation_method": cfg.allocation_method,
                "rebalance_mode": cfg.rebalance_mode,
                "dd_control_enabled": bool(cfg.dd_control_enabled),
                "run_ids": list(cfg.run_ids),
            },
            sharpe_annual=float(std_kpis.get("sharpe_annual") or 0.0),
            returns_skew=float(std_kpis.get("returns_skew") or 0.0),
            returns_kurtosis=float(std_kpis.get("returns_kurtosis") or 3.0),
            trading_days=int(len(days)),
            meta={"engine_type": "multi_pod", "multipod_id": multipod_id, "allocation_method": cfg.allocation_method},
        )
        std_kpis["trial_audit"] = trial_audit
    except Exception as exc:
        logger.warning(
            "[quant_studio.multi_pod] failed to record backtest trial for %s (%s): %s",
            strategy_id,
            run_id,
            exc,
        )
        degraded_warnings.append(f"多重检验账本写入降级（{exc}）")

    if degraded_warnings:
        prev_warn = std_kpis.get("degraded_warnings")
        merged_warn = list(prev_warn) if isinstance(prev_warn, list) else []
        for w in degraded_warnings:
            if w not in merged_warn:
                merged_warn.append(w)
        std_kpis["degraded_warnings"] = merged_warn

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_backtest_run_v1 (
                run_id, strategy_id, strategy_version, engine_type, universe_id,
                benchmark_code, start_date, end_date, trading_days, sample_adequacy,
                status, kpi_json, lake_run_rel_dir, created_at, finished_at
            ) VALUES (?, ?, 'v1', 'event_astock', 'MULTI_POD', ?, ?, ?, ?, ?, 'succeeded', ?, ?, ?, ?)
            """,
            (
                run_id,
                strategy_id,
                cfg.benchmark_code,
                days[0],
                days[-1],
                len(days),
                str(adequacy.get("level") or "short_sample_prototype"),
                json.dumps(std_kpis, ensure_ascii=False),
                rel_dir,
                now,
                now,
            ),
        )
        record_lineage_edge(
            upstream_kind="strategy",
            upstream_id=strategy_id,
            upstream_version="v1",
            downstream_kind="backtest_run",
            downstream_id=run_id,
            downstream_version="",
            relation_type="produces_backtest",
            meta={"pod_track_type": "multi_pod", "multipod_id": multipod_id},
            conn=conn,
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "run_id": run_id,
        "engine_type": "event_astock",
        "strategy_id": strategy_id,
        "strategy_version": "v1",
        "universe_id": "MULTI_POD",
        "benchmark_code": cfg.benchmark_code,
        "start_date": days[0],
        "end_date": days[-1],
        "trading_days": len(days),
        "kpis": std_kpis,
        "equity_curve": eq_rows,
        "degraded_warnings": list(std_kpis.get("degraded_warnings") or []),
    }


def compose_multipod_portfolio(
    cfg: MultiPodConfig,
    *,
    quant_config: QuantStudioConfig | None = None,
    run_curves_override: Mapping[str, pl.DataFrame] | None = None,
) -> dict[str, Any]:
    """Compose 2..10 strategy runs into a Multi-Pod portfolio with DD step-down control."""
    import os

    qcfg = quant_config or get_quant_config()
    sim = _simulate_multipod(cfg, qcfg=qcfg, run_curves_override=run_curves_override)

    # Preserve backward compatibility with existing quant_multipod_v1 CHECK constraint (no destructive DDL)
    db_alloc_method = "risk_parity" if cfg.allocation_method == "bandit_dynamic" else cfg.allocation_method

    multipod_id = f"mpod_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    dd_control = dict(sim["dd_control"])
    kpis = sim["kpis"]
    weights = sim["weights"]

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_multipod_v1 (
                multipod_id, name, allocation_method, run_ids_json, weights_json,
                corr_matrix_json, dd_control_json, kpis_json, curve_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                multipod_id,
                cfg.name.strip(),
                db_alloc_method,
                json.dumps(cfg.run_ids, ensure_ascii=False),
                json.dumps(weights, ensure_ascii=False),
                json.dumps({"pod_ids": cfg.run_ids, "matrix": sim["corr_matrix"]}, ensure_ascii=False),
                json.dumps(dd_control, ensure_ascii=False),
                json.dumps(kpis, ensure_ascii=False),
                json.dumps(sim["curve_rows"], ensure_ascii=False),
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    from app.quant_studio.strategy_registry import register_multipod_strategy

    reg_info = register_multipod_strategy(
        multipod_id=multipod_id,
        name=cfg.name.strip(),
        allocation_method=cfg.allocation_method,
        rebalance_mode=cfg.rebalance_mode,
        run_ids=cfg.run_ids,
        weights=weights,
        kpis=kpis,
        status="testing",
        created_at=now,
    )

    # Guard against legacy synthetic unit tests that pass run_curves_override without isolating quant_lake
    safe_to_write_lake = (
        run_curves_override is None
        or quant_config is not None
        or bool(os.environ.get("SERENDIPITY_QUANT_LAKE_ROOT"))
    )
    backtest_run_id: str | None = None
    if cfg.persist_backtest_run and safe_to_write_lake:
        bt_res = _persist_multipod_backtest_run(
            multipod_id=multipod_id,
            strategy_id=str(reg_info["strategy_id"]),
            cfg=cfg,
            sim=sim,
            qcfg=qcfg,
        )
        backtest_run_id = str(bt_res["run_id"])
        dd_control["backtest_run_id"] = backtest_run_id
        conn = get_conn()
        try:
            conn.execute(
                "UPDATE quant_multipod_v1 SET dd_control_json = ?, updated_at = ? WHERE multipod_id = ?",
                (json.dumps(dd_control, ensure_ascii=False), utc_now_iso(), multipod_id),
            )
            conn.commit()
        finally:
            conn.close()

    return {
        "multipod_id": multipod_id,
        "strategy_id": reg_info["strategy_id"],
        "backtest_run_id": backtest_run_id,
        "name": cfg.name.strip(),
        "allocation_method": cfg.allocation_method,
        "rebalance_mode": cfg.rebalance_mode,
        "lookahead_free": sim["lookahead_free"],
        "run_ids": cfg.run_ids,
        "weights": weights,
        "weight_history": sim["weight_history"],
        "bandit_meta": sim["bandit_meta"],
        "correlation": {"pod_ids": cfg.run_ids, "matrix": sim["corr_matrix"]},
        "dd_control": dd_control,
        "kpis": kpis,
        "yearly_breakdown": sim["yearly_breakdown"],
        "curve": sim["curve_rows"],
        "sample_adequacy": sim["adequacy"],
        "not_for_live_paper": sim["not_for_live"],
        "created_at": now,
    }


def run_multipod_backtest(
    bt_cfg: Any,
    *,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Execute a Tab 4 standard backtest run for a registered multi_pod strategy.

    Re-runs the Multi-Pod causal allocation & drawdown control engine using the strategy's
    saved pod composition plus any Tab 4 overrides (date window, benchmark, IS/OOS split,
    risk-free rate, drawdown step-down thresholds, rebalance mode, covariance lookback).
    """
    qcfg = quant_config or get_quant_config()
    sid = str(bt_cfg.strategy_id).strip()

    conn = get_conn()
    try:
        s_row = conn.execute(
            "SELECT strategy_id, name, strategy_kind, source_metadata_json FROM quant_strategy_v1 WHERE strategy_id = ?",
            (sid,),
        ).fetchone()
        if s_row is None:
            raise KeyError(f"Strategy not found: {sid}")
        if str(s_row["strategy_kind"]) != "multi_pod":
            raise ValueError(f"Strategy {sid} is not a multi_pod strategy")

        meta = json.loads(s_row["source_metadata_json"] or "{}")
        mp_id = str(meta.get("multipod_id") or (sid[3:] if sid.startswith("mp_") else "")).strip()
        mp_row = conn.execute(
            "SELECT * FROM quant_multipod_v1 WHERE multipod_id = ?",
            (mp_id,),
        ).fetchone()
        if mp_row is None:
            raise KeyError(f"Underlying Multi-Pod config not found for {sid} ({mp_id})")
        mp_dict = dict(mp_row)
    finally:
        conn.close()

    dd_ctrl = json.loads(mp_dict["dd_control_json"] or "{}")
    run_ids = json.loads(mp_dict["run_ids_json"] or "[]")
    saved_weights = json.loads(mp_dict["weights_json"] or "{}")
    eff_alloc = str(dd_ctrl.get("requested_allocation_method") or mp_dict["allocation_method"] or "risk_parity")
    eff_rebal = bt_cfg.mp_rebalance_mode or str(dd_ctrl.get("rebalance_mode") or "causal_monthly")
    eff_cov = int(bt_cfg.mp_cov_lookback_days) if bt_cfg.mp_cov_lookback_days is not None else int(dd_ctrl.get("cov_lookback_days") or 120)
    eff_park = (
        float(bt_cfg.mp_cash_parking_rate_annual)
        if bt_cfg.mp_cash_parking_rate_annual is not None
        else float(dd_ctrl.get("cash_parking_rate_annual") if dd_ctrl.get("cash_parking_rate_annual") is not None else 0.018)
    )
    eff_dd_enabled = (
        bool(bt_cfg.mp_dd_control_enabled)
        if bt_cfg.mp_dd_control_enabled is not None
        else bool(dd_ctrl.get("dd_control_enabled", True))
    )
    eff_th1 = (
        float(bt_cfg.mp_dd_step1_threshold)
        if bt_cfg.mp_dd_step1_threshold is not None
        else float(dd_ctrl.get("dd_step1_threshold") or -0.08)
    )
    eff_sc1 = (
        float(bt_cfg.mp_dd_step1_scale)
        if bt_cfg.mp_dd_step1_scale is not None
        else float(dd_ctrl.get("dd_step1_scale") or 0.70)
    )
    eff_th2 = (
        float(bt_cfg.mp_dd_step2_threshold)
        if bt_cfg.mp_dd_step2_threshold is not None
        else float(dd_ctrl.get("dd_step2_threshold") or -0.15)
    )
    eff_sc2 = (
        float(bt_cfg.mp_dd_step2_scale)
        if bt_cfg.mp_dd_step2_scale is not None
        else float(dd_ctrl.get("dd_step2_scale") or 0.40)
    )

    mp_cfg = MultiPodConfig(
        name=str(mp_dict["name"]),
        run_ids=list(run_ids),
        allocation_method=eff_alloc,  # type: ignore[arg-type]
        fixed_weights=saved_weights if eff_alloc == "fixed" else None,
        dd_control_enabled=eff_dd_enabled,
        dd_step1_threshold=eff_th1,
        dd_step1_scale=eff_sc1,
        dd_step2_threshold=eff_th2,
        dd_step2_scale=eff_sc2,
        rebalance_mode=eff_rebal,  # type: ignore[arg-type]
        cov_lookback_days=eff_cov,
        rebalance_cost_bps=float(dd_ctrl.get("rebalance_cost_bps") if dd_ctrl.get("rebalance_cost_bps") is not None else 5.0),
        cash_parking_rate_annual=eff_park,
        benchmark_code=str(bt_cfg.benchmark_code or dd_ctrl.get("benchmark_code") or "000300.XSHG"),
        start_date=bt_cfg.start_date,
        end_date=bt_cfg.end_date,
        oos_split_date=bt_cfg.oos_split_date,
        risk_free_rate=float(bt_cfg.risk_free_rate),
        persist_backtest_run=True,
    )
    sim = _simulate_multipod(mp_cfg, qcfg=qcfg)
    return _persist_multipod_backtest_run(
        multipod_id=mp_id,
        strategy_id=sid,
        cfg=mp_cfg,
        sim=sim,
        qcfg=qcfg,
        initial_capital=float(bt_cfg.initial_capital),
        strategy_profile=str(bt_cfg.strategy_profile or "auto"),
    )


def sync_multipod_backtest_runs(
    *,
    quant_config: QuantStudioConfig | None = None,
    benchmark_code: str = "000905.XSHG",
    oos_split_date: str | None = "2024-01-01",
) -> dict[str, Any]:
    """Idempotently backfill standard quant_backtest_run_v1 mirrors for existing quant_multipod_v1 rows."""
    qcfg = quant_config or get_quant_config()
    pods = list_multipods(limit=200)
    created: list[dict[str, str]] = []
    skipped: list[str] = []
    failed: list[dict[str, str]] = []

    for p in pods:
        mp_id = str(p["multipod_id"])
        sid = f"mp_{mp_id}"
        conn = get_conn()
        try:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM quant_backtest_run_v1 WHERE strategy_id = ?",
                (sid,),
            ).fetchone()[0]
        finally:
            conn.close()
        if int(cnt) > 0:
            skipped.append(mp_id)
            continue

        dd_ctrl = dict(p.get("dd_control") or {})
        mp_cfg = MultiPodConfig(
            name=str(p["name"]),
            run_ids=list(p["run_ids"]),
            allocation_method=str(p["allocation_method"]),  # type: ignore[arg-type]
            fixed_weights=dict(p["weights"]) if p["allocation_method"] == "fixed" else None,
            dd_control_enabled=bool(dd_ctrl.get("dd_control_enabled", True)),
            dd_step1_threshold=float(dd_ctrl.get("dd_step1_threshold") or -0.05),
            dd_step1_scale=float(dd_ctrl.get("dd_step1_scale") or 0.70),
            dd_step2_threshold=float(dd_ctrl.get("dd_step2_threshold") or -0.10),
            dd_step2_scale=float(dd_ctrl.get("dd_step2_scale") or 0.40),
            rebalance_mode=str(p.get("rebalance_mode") or "causal_monthly"),  # type: ignore[arg-type]
            cov_lookback_days=int(dd_ctrl.get("cov_lookback_days") or 120),
            rebalance_cost_bps=float(dd_ctrl.get("rebalance_cost_bps") if dd_ctrl.get("rebalance_cost_bps") is not None else 5.0),
            cash_parking_rate_annual=float(dd_ctrl.get("cash_parking_rate_annual") if dd_ctrl.get("cash_parking_rate_annual") is not None else 0.018),
            benchmark_code=str(dd_ctrl.get("benchmark_code") or benchmark_code),
            oos_split_date=oos_split_date,
            persist_backtest_run=True,
        )
        try:
            sim = _simulate_multipod(mp_cfg, qcfg=qcfg)
            bt = _persist_multipod_backtest_run(
                multipod_id=mp_id,
                strategy_id=sid,
                cfg=mp_cfg,
                sim=sim,
                qcfg=qcfg,
            )
        except (FileNotFoundError, ValueError) as exc:
            failed.append({"multipod_id": mp_id, "reason": str(exc)})
            continue
        dd_ctrl["backtest_run_id"] = bt["run_id"]
        conn = get_conn()
        try:
            conn.execute(
                "UPDATE quant_multipod_v1 SET dd_control_json = ?, updated_at = ? WHERE multipod_id = ?",
                (json.dumps(dd_ctrl, ensure_ascii=False), utc_now_iso(), mp_id),
            )
            conn.commit()
        finally:
            conn.close()
        created.append({"multipod_id": mp_id, "strategy_id": sid, "backtest_run_id": str(bt["run_id"])})

    return {"created_count": len(created), "created": created, "skipped": skipped, "failed": failed}


def list_multipods(limit: int = 30) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM quant_multipod_v1 ORDER BY created_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    finally:
        conn.close()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        dd_ctrl = json.loads(d["dd_control_json"] or "{}")
        eff_method = str(dd_ctrl.get("requested_allocation_method") or d["allocation_method"])
        out.append(
            {
                "multipod_id": d["multipod_id"],
                "strategy_id": f"mp_{d['multipod_id']}",
                "backtest_run_id": dd_ctrl.get("backtest_run_id"),
                "name": d["name"],
                "allocation_method": eff_method,
                "rebalance_mode": str(dd_ctrl.get("rebalance_mode") or "static_full_sample"),
                "lookahead_free": bool(dd_ctrl.get("lookahead_free", False)),
                "run_ids": json.loads(d["run_ids_json"] or "[]"),
                "weights": json.loads(d["weights_json"] or "{}"),
                "weight_history": dd_ctrl.get("weight_history") or [],
                "bandit_meta": dd_ctrl.get("bandit_meta"),
                "correlation": json.loads(d["corr_matrix_json"] or "{}"),
                "dd_control": dd_ctrl,
                "kpis": json.loads(d["kpis_json"] or "{}"),
                "curve": json.loads(d["curve_json"] or "[]"),
                "created_at": d["created_at"],
            }
        )
    return out


def sync_all_multipods_to_strategy_registry() -> dict[str, Any]:
    """Idempotently ensure every saved quant_multipod_v1 row has a synced multi_pod strategy entry."""
    from app.quant_studio.strategy_registry import register_multipod_strategy

    pods = list_multipods(limit=200)
    synced: list[str] = []
    for p in pods:
        res = register_multipod_strategy(
            multipod_id=str(p["multipod_id"]),
            name=str(p["name"]),
            allocation_method=str(p["allocation_method"]),
            rebalance_mode=str(p["rebalance_mode"]),
            run_ids=list(p["run_ids"]),
            weights=dict(p["weights"]),
            kpis=dict(p["kpis"]),
            status="testing",
            created_at=str(p.get("created_at") or utc_now_iso()),
        )
        synced.append(str(res["strategy_id"]))
    return {"synced_count": len(synced), "strategy_ids": synced}


def delete_multipod(multipod_id: str) -> dict[str, Any]:
    """Delete a Multi-Pod record and its synced quant_strategy_v1 entry (with paper-portfolio guard)."""
    from app.quant_studio.strategy_registry import StrategyDeleteBlockedError, delete_strategy

    mp_id = str(multipod_id).strip()
    if not mp_id:
        raise KeyError("Empty multipod_id")

    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT multipod_id FROM quant_multipod_v1 WHERE multipod_id = ?",
            (mp_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Multi-Pod not found: {mp_id}")
    finally:
        conn.close()

    sid = f"mp_{mp_id}"
    synced_deleted = False
    try:
        delete_strategy(sid)
        synced_deleted = True
    except KeyError:
        # No synced strategy row existed; delete multipod directly
        conn = get_conn()
        try:
            conn.execute("DELETE FROM quant_multipod_v1 WHERE multipod_id = ?", (mp_id,))
            conn.commit()
        finally:
            conn.close()
    except StrategyDeleteBlockedError:
        raise

    return {
        "deleted": True,
        "multipod_id": mp_id,
        "strategy_id": sid if synced_deleted else None,
    }
