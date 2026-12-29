"""2D Parameter Sensitivity Grid Sweep & Plateau Robustness Scorer (Package Q3B).

Every evaluated grid cell is automatically appended to the immutable ``quant_trial_ledger_v1``
table (``trial_kind="param_sweep"``) to prevent hidden data-snooping / p-hacking.
"""
from __future__ import annotations

import copy
import json
import math
from typing import Any, Mapping, Sequence
import uuid

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.db.connection import get_conn
from app.quant_studio.backtest_vectorized import (
    BacktestRunConfig,
    compute_backtest_kpis,
    load_benchmark_returns,
    run_vectorized_backtest,
)
from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.declarative_strategy import DeclarativeStrategy, DeclarativeStrategyConfig
from app.quant_studio.overfit_basic import record_backtest_trial
from app.quant_studio.strategy_capabilities import resolve_strategy_capabilities_from_db
from app.quant_studio.strategy_registry import load_declarative_strategy

MULTIPOD_SWEEP_ALLOWED_PARAMS: frozenset[str] = frozenset(
    {
        "dd_step1_threshold",
        "dd_step2_threshold",
        "dd_step1_scale",
        "dd_step2_scale",
        "cov_lookback_days",
        "allocation_method",
        "rebalance_cost_bps",
        "cash_parking_rate_annual",
    }
)


class ParamSweepConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    strategy_id: str = Field(..., min_length=1)
    strategy_version: str | None = None
    param_x_name: str = Field(..., min_length=1)
    param_x_values: list[Any] = Field(..., min_length=1, max_length=12)
    param_y_name: str = Field(..., min_length=1)
    param_y_values: list[Any] = Field(..., min_length=1, max_length=12)
    metric: str = Field(default="sharpe_annual")
    universe_id: str | None = None
    benchmark_code: str = Field(default="000300.XSHG")
    start_date: str | None = None
    end_date: str | None = None
    record_trials: bool = Field(default=True)


def _apply_dot_param(cfg_dict: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    out = copy.deepcopy(cfg_dict)
    parts = [p.strip() for p in path.split(".") if p.strip()]
    cur: Any = out
    for p in parts[:-1]:
        if p not in cur or not isinstance(cur[p], dict):
            cur[p] = {}
        cur = cur[p]
    cur[parts[-1]] = value
    # Keep buy/hold rank buffer consistent when sweeping top_n or buy_rank_limit
    if parts[-1] == "top_n":
        out["buy_rank_limit"] = int(value)
        if int(out.get("hold_rank_limit", 0)) < int(value):
            out["hold_rank_limit"] = int(value)
    elif parts[-1] == "buy_rank_limit":
        if int(out.get("hold_rank_limit", 0)) < int(value):
            out["hold_rank_limit"] = int(value)
    return out


def _compute_plateau_score(matrix: np.ndarray) -> dict[str, Any]:
    """Evaluate parameter plateau robustness in [0, 1] (high = smooth plateau, low = overfitted spike)."""
    fin = np.isfinite(matrix)
    if not np.any(fin):
        return {"plateau_score": 0.0, "best_value": None, "mean_value": None, "std_value": None}

    vals = matrix[fin]
    best_val = float(np.max(vals))
    mean_val = float(np.mean(vals))
    std_val = float(np.std(vals))

    # Locate peak cell & measure neighbor stability around peak
    best_flat = int(np.nanargmax(matrix))
    ny, nx = matrix.shape
    by, bx = divmod(best_flat, nx)

    neighbors: list[float] = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy == 0 and dx == 0:
                continue
            yy, xx = by + dy, bx + dx
            if 0 <= yy < ny and 0 <= xx < nx and math.isfinite(float(matrix[yy, xx])):
                neighbors.append(float(matrix[yy, xx]))

    denom = max(abs(best_val), 0.25)
    # 1) Fraction of grid within 70% of peak (or within 0.30 of peak for near-zero metrics)
    thresh = best_val - 0.30 * denom
    plateau_frac = float(np.mean(vals >= thresh))
    # 2) Neighbor dropoff stability
    if neighbors:
        nb_mean = float(np.mean(neighbors))
        nb_stability = max(0.0, min(1.0, 1.0 - abs(best_val - nb_mean) / denom))
    else:
        nb_stability = plateau_frac

    score = round(0.5 * plateau_frac + 0.5 * nb_stability, 4)
    return {
        "plateau_score": score,
        "best_value": round(best_val, 6),
        "best_indices": {"y_idx": by, "x_idx": bx},
        "mean_value": round(mean_val, 6),
        "std_value": round(std_val, 6),
        "plateau_fraction": round(plateau_frac, 4),
    }


def _run_multipod_2d_param_sweep(
    sweep_cfg: ParamSweepConfig,
    *,
    meta_json: str,
    qcfg: QuantStudioConfig,
    run_curves_override: Mapping[str, pl.DataFrame] | None = None,
    benchmark_returns: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Run strictly-causal 2D parameter sweep on a Multi-Pod portfolio (preloading child curves once)."""
    from app.quant_studio.multi_pod import MultiPodConfig, _load_run_equity_curve, _simulate_multipod

    for axis_name in (sweep_cfg.param_x_name, sweep_cfg.param_y_name):
        if axis_name not in MULTIPOD_SWEEP_ALLOWED_PARAMS:
            allowed = ", ".join(sorted(MULTIPOD_SWEEP_ALLOWED_PARAMS))
            raise ValueError(
                f"Multi-Pod 组合策略不支持扫描选股参数 '{axis_name}'；请改选组合参数：{allowed}"
            )

    sid = sweep_cfg.strategy_id.strip()
    meta = json.loads(meta_json or "{}")
    mp_id = str(meta.get("multipod_id") or (sid[3:] if sid.startswith("mp_") else "")).strip()

    conn = get_conn()
    try:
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
    run_ids = list(json.loads(mp_dict["run_ids_json"] or "[]"))
    saved_weights = json.loads(mp_dict["weights_json"] or "{}")
    eff_alloc = str(dd_ctrl.get("requested_allocation_method") or mp_dict["allocation_method"] or "risk_parity")
    eff_rebal = str(dd_ctrl.get("rebalance_mode") or "causal_monthly")
    eff_cov = int(dd_ctrl.get("cov_lookback_days") or 120)
    eff_cost = float(dd_ctrl.get("rebalance_cost_bps") if dd_ctrl.get("rebalance_cost_bps") is not None else 5.0)
    eff_park = float(
        dd_ctrl.get("cash_parking_rate_annual") if dd_ctrl.get("cash_parking_rate_annual") is not None else 0.018
    )
    eff_dd_enabled = bool(dd_ctrl.get("dd_control_enabled", True))
    eff_th1 = float(dd_ctrl.get("dd_step1_threshold") if dd_ctrl.get("dd_step1_threshold") is not None else -0.08)
    eff_sc1 = float(dd_ctrl.get("dd_step1_scale") if dd_ctrl.get("dd_step1_scale") is not None else 0.70)
    eff_th2 = float(dd_ctrl.get("dd_step2_threshold") if dd_ctrl.get("dd_step2_threshold") is not None else -0.15)
    eff_sc2 = float(dd_ctrl.get("dd_step2_scale") if dd_ctrl.get("dd_step2_scale") is not None else 0.40)
    eff_bench = str(sweep_cfg.benchmark_code or dd_ctrl.get("benchmark_code") or "000300.XSHG")

    # Preload child equity curves ONCE outside grid loop
    preloaded_curves: dict[str, pl.DataFrame] = {}
    for rid in run_ids:
        if run_curves_override is not None and rid in run_curves_override:
            preloaded_curves[rid] = run_curves_override[rid]
        else:
            preloaded_curves[rid] = _load_run_equity_curve(rid, qcfg)

    base_mp_dict: dict[str, Any] = {
        "name": str(mp_dict["name"]),
        "run_ids": run_ids,
        "allocation_method": eff_alloc,
        "fixed_weights": saved_weights if eff_alloc == "fixed" else None,
        "dd_control_enabled": eff_dd_enabled,
        "dd_step1_threshold": eff_th1,
        "dd_step1_scale": eff_sc1,
        "dd_step2_threshold": eff_th2,
        "dd_step2_scale": eff_sc2,
        "rebalance_mode": eff_rebal,
        "cov_lookback_days": eff_cov,
        "rebalance_cost_bps": eff_cost,
        "cash_parking_rate_annual": eff_park,
        "benchmark_code": eff_bench,
        "start_date": sweep_cfg.start_date,
        "end_date": sweep_cfg.end_date,
        "persist_backtest_run": False,
    }

    # Preload benchmark returns ONCE
    common_days: list[str] | None = None
    for df in preloaded_curves.values():
        dset = set(df["trade_day"].cast(pl.Utf8).to_list())
        common_days = sorted(dset) if common_days is None else sorted(set(common_days) & dset)
    common_days = common_days or []
    if sweep_cfg.start_date:
        common_days = [d for d in common_days if d >= sweep_cfg.start_date]
    if sweep_cfg.end_date:
        common_days = [d for d in common_days if d <= sweep_cfg.end_date]

    bench_ret_map: Mapping[str, float] = (
        benchmark_returns
        if benchmark_returns is not None
        else load_benchmark_returns(eff_bench, common_days, config=qcfg)
    )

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

    ny = len(sweep_cfg.param_y_values)
    nx = len(sweep_cfg.param_x_values)
    mat = np.full((ny, nx), np.nan, dtype=np.float64)
    cells: list[dict[str, Any]] = []
    trials_recorded = 0
    latest_trial_audit: dict[str, Any] | None = None

    for yi, yv in enumerate(sweep_cfg.param_y_values):
        for xi, xv in enumerate(sweep_cfg.param_x_values):
            cell_dict = copy.deepcopy(base_mp_dict)
            for pname, pval in ((sweep_cfg.param_x_name, xv), (sweep_cfg.param_y_name, yv)):
                if pname == "cov_lookback_days":
                    cell_dict[pname] = int(pval)
                elif pname == "allocation_method":
                    cell_dict[pname] = str(pval)
                    cell_dict["fixed_weights"] = saved_weights if str(pval) == "fixed" else None
                else:
                    cell_dict[pname] = float(pval)
            # Ensure DD control enabled whenever sweeping DD parameters
            if any(p.startswith("dd_step") for p in (sweep_cfg.param_x_name, sweep_cfg.param_y_name)):
                cell_dict["dd_control_enabled"] = True
            # Keep step2 threshold strictly deeper than step1 threshold and step2 scale <= step1 scale
            if float(cell_dict["dd_step2_threshold"]) >= float(cell_dict["dd_step1_threshold"]):
                cell_dict["dd_step2_threshold"] = round(max(-0.90, float(cell_dict["dd_step1_threshold"]) - 0.02), 4)
            if float(cell_dict["dd_step2_scale"]) > float(cell_dict["dd_step1_scale"]):
                cell_dict["dd_step2_scale"] = float(cell_dict["dd_step1_scale"])

            cell_cfg = MultiPodConfig.model_validate(cell_dict)
            sim = _simulate_multipod(cell_cfg, qcfg=qcfg, run_curves_override=preloaded_curves)

            days = list(sim["days"])
            curve_rows = list(sim["curve_rows"])
            ctrl_rets = list(sim["ctrl_rets"])
            exposures = list(sim["exposures"])
            turnovers = list(sim["rebalance_turnovers"])

            bench_nav = 1.0
            eq_rows: list[dict[str, Any]] = []
            for idx, td in enumerate(days):
                cr = curve_rows[idx]
                d_ret = float(ctrl_rets[idx])
                b_ret = float(bench_ret_map.get(td, 0.0))
                bench_nav *= 1.0 + b_ret
                nav_v = float(cr["nav"])
                exp_v = float(exposures[idx])
                eq_rows.append(
                    {
                        "trade_day": td,
                        "equity": 1_000_000.0 * nav_v,
                        "cash": 1_000_000.0 * nav_v * max(0.0, 1.0 - exp_v),
                        "nav": nav_v,
                        "benchmark_nav": bench_nav,
                        "daily_return": d_ret,
                        "benchmark_return": b_ret,
                        "excess_nav": nav_v / max(1e-12, bench_nav),
                        "drawdown": float(cr["drawdown"]),
                        "turnover": float(turnovers[idx]),
                        "cash_ratio": max(0.0, 1.0 - exp_v),
                        "gross_exposure": exp_v,
                        "exposure": exp_v,
                        "holding_count": len(run_ids),
                    }
                )

            eq_df = pl.DataFrame(eq_rows)
            kpis = compute_backtest_kpis(
                eq_df,
                empty_trades,
                empty_blocked,
                initial_capital=1_000_000.0,
                risk_free_rate=float(cell_cfg.risk_free_rate),
                strategy_profile="multi_asset",
            )
            metric_val = float(kpis.get(sweep_cfg.metric, 0.0) or 0.0)
            mat[yi, xi] = metric_val

            if sweep_cfg.record_trials:
                latest_trial_audit = record_backtest_trial(
                    strategy_family_id=sid,
                    run_id=f"sweep_mp_{uuid.uuid4().hex[:10]}",
                    trial_kind="param_sweep",
                    params={sweep_cfg.param_x_name: xv, sweep_cfg.param_y_name: yv},
                    sharpe_annual=float(kpis.get("sharpe_annual") or 0.0),
                    returns_skew=float(kpis.get("returns_skew") or 0.0),
                    returns_kurtosis=float(kpis.get("returns_kurtosis") or 3.0),
                    trading_days=int(kpis.get("trading_days") or 0),
                    meta={"sweep_metric": sweep_cfg.metric, "strategy_kind": "multi_pod", "multipod_id": mp_id},
                )
                trials_recorded += 1

            cells.append(
                {
                    "x_idx": xi,
                    "y_idx": yi,
                    "param_x": xv,
                    "param_y": yv,
                    "metric_value": round(metric_val, 6),
                    "total_return": kpis.get("total_return"),
                    "sharpe_annual": kpis.get("sharpe_annual"),
                    "max_drawdown": kpis.get("max_drawdown"),
                }
            )

    plateau = _compute_plateau_score(mat)
    return {
        "strategy_id": sid,
        "strategy_version": sweep_cfg.strategy_version or "v1",
        "strategy_kind": "multi_pod",
        "metric": sweep_cfg.metric,
        "param_x_name": sweep_cfg.param_x_name,
        "param_x_values": sweep_cfg.param_x_values,
        "param_y_name": sweep_cfg.param_y_name,
        "param_y_values": sweep_cfg.param_y_values,
        "matrix": [[round(float(mat[yi, xi]), 6) for xi in range(nx)] for yi in range(ny)],
        "cells": cells,
        "plateau": plateau,
        "trials_recorded": trials_recorded,
        "latest_trial_audit": latest_trial_audit,
    }


def run_2d_param_sweep(
    sweep_cfg: ParamSweepConfig,
    *,
    base_strategy: DeclarativeStrategy | None = None,
    panel: pl.DataFrame | None = None,
    factor_frames: Mapping[str, pl.DataFrame] | None = None,
    benchmark_returns: Mapping[str, float] | None = None,
    run_curves_override: Mapping[str, pl.DataFrame] | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Run 2D parameter sensitivity grid sweep for declarative strategies or Multi-Pod portfolios."""
    qcfg = quant_config or get_quant_config()
    if base_strategy is None:
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT strategy_kind, source_metadata_json FROM quant_strategy_v1 WHERE strategy_id = ?",
                (sweep_cfg.strategy_id.strip(),),
            ).fetchone()
        finally:
            conn.close()
        if row is not None:
            caps = resolve_strategy_capabilities_from_db(sweep_cfg.strategy_id.strip())
            if caps["execution_mode"] == "multi_pod":
                return _run_multipod_2d_param_sweep(
                    sweep_cfg,
                    meta_json=str(row["source_metadata_json"] or "{}"),
                    qcfg=qcfg,
                    run_curves_override=run_curves_override,
                    benchmark_returns=benchmark_returns,
                )
            if not caps["can_param_sweep"]:
                reason = caps["unsupported_reasons"].get("param_sweep") or (
                    f"策略 {sweep_cfg.strategy_id}（形态：{caps['mode_label']}）暂不支持 2D 参数热力图扫描；当前支持声明式选股策略与 Multi-Pod 多策略组合。"
                )
                raise ValueError(reason)

    strat = base_strategy or load_declarative_strategy(
        sweep_cfg.strategy_id, version=sweep_cfg.strategy_version
    )
    base_dict = strat.config.model_dump()
    universe_id = sweep_cfg.universe_id or strat.config.universe_id

    prov = QdcDuckDbPanelProvider(qcfg)
    if panel is None:
        panel = prov.get_panel(
            start_date=sweep_cfg.start_date,
            end_date=sweep_cfg.end_date,
            universe=universe_id,
            columns=[
                "trade_day",
                "instrument_id",
                "close",
                "hfq_close",
                "ret_1d",
                "market_cap",
                "amount_yuan",
                "listed_days",
                "is_st",
                "is_suspended",
                "is_one_word_limit_up",
                "is_one_word_limit_down",
                "is_tradable",
                "sw_l1_code",
                "sw_l2_code",
            ],
        )

    ny = len(sweep_cfg.param_y_values)
    nx = len(sweep_cfg.param_x_values)
    mat = np.full((ny, nx), np.nan, dtype=np.float64)
    cells: list[dict[str, Any]] = []
    trials_recorded = 0
    latest_trial_audit: dict[str, Any] | None = None

    for yi, yv in enumerate(sweep_cfg.param_y_values):
        for xi, xv in enumerate(sweep_cfg.param_x_values):
            d1 = _apply_dot_param(base_dict, sweep_cfg.param_x_name, xv)
            d2 = _apply_dot_param(d1, sweep_cfg.param_y_name, yv)
            cell_cfg = DeclarativeStrategyConfig.model_validate(d2)
            cell_strat = DeclarativeStrategy(
                strategy_id=strat.strategy_id,
                version=strat.version,
                config=cell_cfg,
            )
            bt_res = run_vectorized_backtest(
                BacktestRunConfig(
                    strategy_id=strat.strategy_id,
                    strategy_version=strat.version,
                    engine_type="vectorized",
                    universe_id=universe_id,
                    benchmark_code=sweep_cfg.benchmark_code,
                    start_date=sweep_cfg.start_date,
                    end_date=sweep_cfg.end_date,
                ),
                strategy=cell_strat,
                provider=prov,
                panel=panel,
                factor_frames=factor_frames,
                benchmark_returns=benchmark_returns,
                persist=False,
                write_db=False,
                quant_config=qcfg,
            )
            kpis = bt_res["kpis"]
            metric_val = float(kpis.get(sweep_cfg.metric, 0.0) or 0.0)
            mat[yi, xi] = metric_val

            if sweep_cfg.record_trials:
                latest_trial_audit = record_backtest_trial(
                    strategy_family_id=strat.strategy_id,
                    run_id=bt_res["run_id"],
                    trial_kind="param_sweep",
                    params={sweep_cfg.param_x_name: xv, sweep_cfg.param_y_name: yv},
                    sharpe_annual=float(kpis.get("sharpe_annual") or 0.0),
                    returns_skew=float(kpis.get("returns_skew") or 0.0),
                    returns_kurtosis=float(kpis.get("returns_kurtosis") or 3.0),
                    trading_days=int(kpis.get("trading_days") or 0),
                    meta={"sweep_metric": sweep_cfg.metric},
                )
                trials_recorded += 1

            cells.append(
                {
                    "x_idx": xi,
                    "y_idx": yi,
                    "param_x": xv,
                    "param_y": yv,
                    "metric_value": round(metric_val, 6),
                    "total_return": kpis.get("total_return"),
                    "sharpe_annual": kpis.get("sharpe_annual"),
                    "max_drawdown": kpis.get("max_drawdown"),
                }
            )

    plateau = _compute_plateau_score(mat)
    return {
        "strategy_id": strat.strategy_id,
        "strategy_version": strat.version,
        "strategy_kind": "declarative",
        "metric": sweep_cfg.metric,
        "param_x_name": sweep_cfg.param_x_name,
        "param_x_values": sweep_cfg.param_x_values,
        "param_y_name": sweep_cfg.param_y_name,
        "param_y_values": sweep_cfg.param_y_values,
        "matrix": [[round(float(mat[yi, xi]), 6) for xi in range(nx)] for yi in range(ny)],
        "cells": cells,
        "plateau": plateau,
        "trials_recorded": trials_recorded,
        "latest_trial_audit": latest_trial_audit,
    }
