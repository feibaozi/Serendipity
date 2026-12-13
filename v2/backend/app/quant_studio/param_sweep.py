"""2D Parameter Sensitivity Grid Sweep & Plateau Robustness Scorer (Package Q3B).

Every evaluated grid cell is automatically appended to the immutable ``quant_trial_ledger_v1``
table (``trial_kind="param_sweep"``) to prevent hidden data-snooping / p-hacking.
"""
from __future__ import annotations

import copy
import math
from typing import Any, Mapping, Sequence

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.backtest_vectorized import BacktestRunConfig, run_vectorized_backtest
from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.declarative_strategy import DeclarativeStrategy, DeclarativeStrategyConfig
from app.quant_studio.overfit_basic import record_backtest_trial
from app.quant_studio.strategy_registry import load_declarative_strategy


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


def run_2d_param_sweep(
    sweep_cfg: ParamSweepConfig,
    *,
    base_strategy: DeclarativeStrategy | None = None,
    panel: pl.DataFrame | None = None,
    factor_frames: Mapping[str, pl.DataFrame] | None = None,
    benchmark_returns: Mapping[str, float] | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Run 2D parameter sensitivity grid sweep via fast vectorized engine & log all trials."""
    qcfg = quant_config or get_quant_config()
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
