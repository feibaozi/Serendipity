"""Rolling / Expanding Walk-Forward Out-of-Sample Testing (Package Q3B).

Evaluates chronological non-overlapping (train, test) folds and reports per-fold
in-sample vs out-of-sample return/Sharpe, OOS/IS decay ratio, stitched OOS curve,
and ADR-19 Sample-Adequacy Guard classification.
"""
from __future__ import annotations

import copy
import json
from typing import Any, Literal, Mapping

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
from app.quant_studio.contracts import classify_sample_adequacy
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.declarative_strategy import DeclarativeStrategy, DeclarativeStrategyConfig
from app.quant_studio.param_sweep import MULTIPOD_SWEEP_ALLOWED_PARAMS, _apply_dot_param
from app.quant_studio.strategy_capabilities import resolve_strategy_capabilities_from_db
from app.quant_studio.strategy_registry import load_declarative_strategy


class WalkForwardConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    strategy_id: str = Field(..., min_length=1)
    strategy_version: str | None = None
    mode: Literal["rolling", "expanding"] = Field(default="rolling")
    train_days: int = Field(default=60, ge=10, le=500)
    test_days: int = Field(default=20, ge=5, le=250)
    step_days: int | None = Field(default=None, ge=5, le=250)
    candidate_params: list[dict[str, Any]] = Field(default_factory=list)
    selection_metric: str = Field(default="sharpe_annual")
    universe_id: str | None = None
    benchmark_code: str = Field(default="000300.XSHG")
    start_date: str | None = None
    end_date: str | None = None


def _run_multipod_walk_forward(
    wf_cfg: WalkForwardConfig,
    *,
    meta_json: str,
    qcfg: QuantStudioConfig,
    run_curves_override: Mapping[str, pl.DataFrame] | None = None,
    benchmark_returns: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Chronological strictly non-overlapping Rolling / Expanding Walk-Forward for Multi-Pod portfolios."""
    from app.quant_studio.multi_pod import MultiPodConfig, _load_run_equity_curve, _simulate_multipod

    sid = wf_cfg.strategy_id.strip()
    meta = json.loads(meta_json or "{}")
    mp_id = str(meta.get("multipod_id") or (sid[3:] if sid.startswith("mp_") else "")).strip()

    conn = get_conn()
    try:
        mp_row = conn.execute("SELECT * FROM quant_multipod_v1 WHERE multipod_id = ?", (mp_id,)).fetchone()
        if mp_row is None:
            raise KeyError(f"Underlying Multi-Pod config not found for {sid} ({mp_id})")
        mp_dict = dict(mp_row)
    finally:
        conn.close()

    dd_ctrl = json.loads(mp_dict["dd_control_json"] or "{}")
    run_ids = list(json.loads(mp_dict["run_ids_json"] or "[]"))
    saved_weights = json.loads(mp_dict["weights_json"] or "{}")
    eff_alloc = str(dd_ctrl.get("requested_allocation_method") or mp_dict["allocation_method"] or "risk_parity")
    eff_bench = str(wf_cfg.benchmark_code or dd_ctrl.get("benchmark_code") or "000300.XSHG")

    preloaded: dict[str, pl.DataFrame] = {}
    for rid in run_ids:
        preloaded[rid] = (
            run_curves_override[rid]
            if (run_curves_override is not None and rid in run_curves_override)
            else _load_run_equity_curve(rid, qcfg)
        )

    common_days: list[str] | None = None
    for df in preloaded.values():
        dset = set(df["trade_day"].cast(pl.Utf8).to_list())
        common_days = sorted(dset) if common_days is None else sorted(set(common_days) & dset)
    trade_days = common_days or []
    if wf_cfg.start_date:
        trade_days = [d for d in trade_days if d >= wf_cfg.start_date]
    if wf_cfg.end_date:
        trade_days = [d for d in trade_days if d <= wf_cfg.end_date]

    total_days = len(trade_days)
    step = wf_cfg.step_days or wf_cfg.test_days
    if total_days < wf_cfg.train_days + wf_cfg.test_days:
        raise ValueError(
            f"Insufficient trading days ({total_days}) for train_days={wf_cfg.train_days} + test_days={wf_cfg.test_days}"
        )

    bench_ret_map = (
        benchmark_returns
        if benchmark_returns is not None
        else load_benchmark_returns(eff_bench, trade_days, config=qcfg)
    )
    base_mp_dict: dict[str, Any] = {
        "name": str(mp_dict["name"]),
        "run_ids": run_ids,
        "allocation_method": eff_alloc,
        "fixed_weights": saved_weights if eff_alloc == "fixed" else None,
        "dd_control_enabled": bool(dd_ctrl.get("dd_control_enabled", True)),
        "dd_step1_threshold": float(dd_ctrl.get("dd_step1_threshold") if dd_ctrl.get("dd_step1_threshold") is not None else -0.08),
        "dd_step1_scale": float(dd_ctrl.get("dd_step1_scale") if dd_ctrl.get("dd_step1_scale") is not None else 0.70),
        "dd_step2_threshold": float(dd_ctrl.get("dd_step2_threshold") if dd_ctrl.get("dd_step2_threshold") is not None else -0.15),
        "dd_step2_scale": float(dd_ctrl.get("dd_step2_scale") if dd_ctrl.get("dd_step2_scale") is not None else 0.40),
        "rebalance_mode": str(dd_ctrl.get("rebalance_mode") or "causal_monthly"),
        "cov_lookback_days": int(dd_ctrl.get("cov_lookback_days") or 120),
        "rebalance_cost_bps": float(dd_ctrl.get("rebalance_cost_bps") if dd_ctrl.get("rebalance_cost_bps") is not None else 5.0),
        "cash_parking_rate_annual": float(dd_ctrl.get("cash_parking_rate_annual") if dd_ctrl.get("cash_parking_rate_annual") is not None else 0.018),
        "benchmark_code": eff_bench,
        "persist_backtest_run": False,
    }
    empty_trades = pl.DataFrame(
        schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "side": pl.Utf8, "filled_qty": pl.Float64, "fill_price": pl.Float64}
    )
    empty_blocked = pl.DataFrame(schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "reason": pl.Utf8})

    def _eval_slice(cand: dict[str, Any], s_day: str, e_day: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        d = copy.deepcopy(base_mp_dict)
        for k, v in cand.items():
            if k in MULTIPOD_SWEEP_ALLOWED_PARAMS:
                d[k] = int(v) if k == "cov_lookback_days" else (str(v) if k == "allocation_method" else float(v))
        if float(d["dd_step2_threshold"]) >= float(d["dd_step1_threshold"]):
            d["dd_step2_threshold"] = round(max(-0.90, float(d["dd_step1_threshold"]) - 0.02), 4)
        d["start_date"] = s_day
        d["end_date"] = e_day
        cfg_obj = MultiPodConfig.model_validate(d)
        sim = _simulate_multipod(cfg_obj, qcfg=qcfg, run_curves_override=preloaded)
        days_s = list(sim["days"])
        c_rows = list(sim["curve_rows"])
        rets_s = list(sim["ctrl_rets"])
        exps_s = list(sim["exposures"])
        turns_s = list(sim["rebalance_turnovers"])
        b_nav = 1.0
        eq_rows = []
        for idx, td in enumerate(days_s):
            br = float(bench_ret_map.get(td, 0.0))
            b_nav *= 1.0 + br
            nv = float(c_rows[idx]["nav"])
            eq_rows.append(
                {
                    "trade_day": td,
                    "equity": 1_000_000.0 * nv,
                    "cash": 1_000_000.0 * nv * max(0.0, 1.0 - float(exps_s[idx])),
                    "nav": nv,
                    "benchmark_nav": b_nav,
                    "daily_return": float(rets_s[idx]),
                    "benchmark_return": br,
                    "excess_nav": nv / max(1e-12, b_nav),
                    "drawdown": float(c_rows[idx]["drawdown"]),
                    "turnover": float(turns_s[idx]),
                    "cash_ratio": max(0.0, 1.0 - float(exps_s[idx])),
                    "gross_exposure": float(exps_s[idx]),
                    "exposure": float(exps_s[idx]),
                    "holding_count": len(run_ids),
                }
            )
        kpis = compute_backtest_kpis(
            pl.DataFrame(eq_rows), empty_trades, empty_blocked, initial_capital=1_000_000.0, strategy_profile="multi_asset"
        )
        return kpis, eq_rows

    candidates = wf_cfg.candidate_params if wf_cfg.candidate_params else [{}]
    folds: list[dict[str, Any]] = []
    stitched_oos_nav = 1.0
    stitched_curve: list[dict[str, Any]] = []
    fold_idx = 0
    cursor = wf_cfg.train_days
    while cursor + wf_cfg.test_days <= total_days:
        fold_idx += 1
        train_start_idx = 0 if wf_cfg.mode == "expanding" else (cursor - wf_cfg.train_days)
        tr_slice = trade_days[train_start_idx:cursor]
        te_slice = trade_days[cursor : cursor + wf_cfg.test_days]

        best_cand: dict[str, Any] = {}
        best_is_kpis: dict[str, Any] | None = None
        best_score = -1e18
        for cand in candidates:
            kpis_tr, _ = _eval_slice(cand, tr_slice[0], tr_slice[-1])
            sc = float(kpis_tr.get(wf_cfg.selection_metric) or 0.0)
            if sc > best_score:
                best_score = sc
                best_cand = cand
                best_is_kpis = kpis_tr

        oos_kpis, oos_eq = _eval_slice(best_cand, te_slice[0], te_slice[-1])
        for pt in oos_eq:
            stitched_oos_nav *= 1.0 + float(pt["daily_return"])
            stitched_curve.append(
                {
                    "trade_day": pt["trade_day"],
                    "fold_id": fold_idx,
                    "oos_nav": round(stitched_oos_nav, 6),
                    "daily_return": round(float(pt["daily_return"]), 6),
                }
            )
        is_sh = float((best_is_kpis or {}).get("sharpe_annual") or 0.0)
        oos_sh = float(oos_kpis.get("sharpe_annual") or 0.0)
        folds.append(
            {
                "fold_id": fold_idx,
                "train_start": tr_slice[0],
                "train_end": tr_slice[-1],
                "train_days": len(tr_slice),
                "test_start": te_slice[0],
                "test_end": te_slice[-1],
                "test_days": len(te_slice),
                "selected_params": best_cand,
                "is_total_return": round(float((best_is_kpis or {}).get("total_return") or 0.0), 6),
                "is_sharpe": round(is_sh, 4),
                "oos_total_return": round(float(oos_kpis.get("total_return") or 0.0), 6),
                "oos_sharpe": round(oos_sh, 4),
                "oos_max_drawdown": round(float(oos_kpis.get("max_drawdown") or 0.0), 6),
            }
        )
        cursor += step

    mean_is = float(np.mean([f["is_sharpe"] for f in folds])) if folds else 0.0
    mean_oos = float(np.mean([f["oos_sharpe"] for f in folds])) if folds else 0.0
    decay_ratio = round(mean_oos / mean_is, 4) if abs(mean_is) > 1e-6 else None
    adequacy = classify_sample_adequacy(total_days)
    return {
        "strategy_id": sid,
        "strategy_version": wf_cfg.strategy_version or "v1",
        "strategy_kind": "multi_pod",
        "mode": wf_cfg.mode,
        "train_days": wf_cfg.train_days,
        "test_days": wf_cfg.test_days,
        "step_days": step,
        "fold_count": len(folds),
        "total_trading_days": total_days,
        "sample_adequacy": adequacy,
        "mean_is_sharpe": round(mean_is, 4),
        "mean_oos_sharpe": round(mean_oos, 4),
        "oos_is_decay_ratio": decay_ratio,
        "stitched_oos_total_return": round(stitched_oos_nav - 1.0, 6),
        "folds": folds,
        "stitched_oos_curve": stitched_curve,
    }


def run_walk_forward(
    wf_cfg: WalkForwardConfig,
    *,
    base_strategy: DeclarativeStrategy | None = None,
    panel: pl.DataFrame | None = None,
    factor_frames: Mapping[str, pl.DataFrame] | None = None,
    benchmark_returns: Mapping[str, float] | None = None,
    run_curves_override: Mapping[str, pl.DataFrame] | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Run Rolling or Expanding Walk-Forward validation with strict chronological train/test separation."""
    qcfg = quant_config or get_quant_config()
    if base_strategy is None:
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT strategy_kind, source_metadata_json FROM quant_strategy_v1 WHERE strategy_id = ?",
                (wf_cfg.strategy_id.strip(),),
            ).fetchone()
        finally:
            conn.close()
        if row is not None:
            caps = resolve_strategy_capabilities_from_db(wf_cfg.strategy_id.strip())
            if caps["execution_mode"] == "multi_pod":
                return _run_multipod_walk_forward(
                    wf_cfg,
                    meta_json=str(row["source_metadata_json"] or "{}"),
                    qcfg=qcfg,
                    run_curves_override=run_curves_override,
                    benchmark_returns=benchmark_returns,
                )
            if not caps["can_walk_forward"]:
                reason = caps["unsupported_reasons"].get("walk_forward") or (
                    f"策略 {wf_cfg.strategy_id}（形态：{caps['mode_label']}）暂不支持 Walk-Forward 滚动验证；当前支持声明式选股策略与 Multi-Pod 组合。"
                )
                raise ValueError(reason)

    strat = base_strategy or load_declarative_strategy(
        wf_cfg.strategy_id, version=wf_cfg.strategy_version
    )
    base_dict = strat.config.model_dump()
    universe_id = wf_cfg.universe_id or strat.config.universe_id

    prov = QdcDuckDbPanelProvider(qcfg)
    if panel is None:
        panel = prov.get_panel(
            start_date=wf_cfg.start_date,
            end_date=wf_cfg.end_date,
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

    trade_days = sorted(panel["trade_day"].unique().to_list())
    total_days = len(trade_days)
    step = wf_cfg.step_days or wf_cfg.test_days
    if total_days < wf_cfg.train_days + wf_cfg.test_days:
        raise ValueError(
            f"Insufficient trading days ({total_days}) for train_days={wf_cfg.train_days} + test_days={wf_cfg.test_days}"
        )

    candidates = wf_cfg.candidate_params if wf_cfg.candidate_params else [{}]
    folds: list[dict[str, Any]] = []
    stitched_oos_nav = 1.0
    stitched_curve: list[dict[str, Any]] = []

    fold_idx = 0
    cursor = wf_cfg.train_days
    while cursor + wf_cfg.test_days <= total_days:
        fold_idx += 1
        train_start_idx = 0 if wf_cfg.mode == "expanding" else (cursor - wf_cfg.train_days)
        train_days_slice = trade_days[train_start_idx:cursor]
        test_days_slice = trade_days[cursor : cursor + wf_cfg.test_days]

        tr_panel = panel.filter(pl.col("trade_day").is_in(train_days_slice))
        te_panel = panel.filter(pl.col("trade_day").is_in(test_days_slice))
        tr_factors = (
            {k: v.filter(pl.col("trade_day").is_in(train_days_slice)) for k, v in factor_frames.items()}
            if factor_frames is not None
            else None
        )
        te_factors = (
            {k: v.filter(pl.col("trade_day").is_in(test_days_slice)) for k, v in factor_frames.items()}
            if factor_frames is not None
            else None
        )

        # Select best candidate strictly on training window
        best_cand: dict[str, Any] = {}
        best_is_kpis: dict[str, Any] | None = None
        best_score = -1e18

        for cand in candidates:
            d = dict(base_dict)
            for k, v in cand.items():
                d = _apply_dot_param(d, k, v)
            c_strat = DeclarativeStrategy(
                strategy_id=strat.strategy_id,
                version=strat.version,
                config=DeclarativeStrategyConfig.model_validate(d),
            )
            tr_res = run_vectorized_backtest(
                BacktestRunConfig(
                    strategy_id=strat.strategy_id,
                    strategy_version=strat.version,
                    engine_type="vectorized",
                    universe_id=universe_id,
                    benchmark_code=wf_cfg.benchmark_code,
                    start_date=train_days_slice[0],
                    end_date=train_days_slice[-1],
                ),
                strategy=c_strat,
                provider=prov,
                panel=tr_panel,
                factor_frames=tr_factors,
                benchmark_returns=benchmark_returns,
                persist=False,
                write_db=False,
                quant_config=qcfg,
            )
            sc = float(tr_res["kpis"].get(wf_cfg.selection_metric) or 0.0)
            if sc > best_score:
                best_score = sc
                best_cand = cand
                best_is_kpis = tr_res["kpis"]

        # Evaluate selected parameters strictly out-of-sample on test window
        d_sel = dict(base_dict)
        for k, v in best_cand.items():
            d_sel = _apply_dot_param(d_sel, k, v)
        sel_strat = DeclarativeStrategy(
            strategy_id=strat.strategy_id,
            version=strat.version,
            config=DeclarativeStrategyConfig.model_validate(d_sel),
        )
        te_res = run_vectorized_backtest(
            BacktestRunConfig(
                strategy_id=strat.strategy_id,
                strategy_version=strat.version,
                engine_type="vectorized",
                universe_id=universe_id,
                benchmark_code=wf_cfg.benchmark_code,
                start_date=test_days_slice[0],
                end_date=test_days_slice[-1],
            ),
            strategy=sel_strat,
            provider=prov,
            panel=te_panel,
            factor_frames=te_factors,
            benchmark_returns=benchmark_returns,
            persist=False,
            write_db=False,
            quant_config=qcfg,
        )
        oos_kpis = te_res["kpis"]
        assert best_is_kpis is not None

        for pt in te_res["equity_curve"]:
            stitched_oos_nav *= 1.0 + float(pt["daily_return"])
            stitched_curve.append(
                {
                    "trade_day": pt["trade_day"],
                    "fold": fold_idx,
                    "oos_nav": round(stitched_oos_nav, 6),
                    "daily_return": pt["daily_return"],
                }
            )

        is_sh = float(best_is_kpis.get("sharpe_annual") or 0.0)
        oos_sh = float(oos_kpis.get("sharpe_annual") or 0.0)
        decay_ratio = round(oos_sh / is_sh, 4) if abs(is_sh) > 1e-6 else None

        folds.append(
            {
                "fold": fold_idx,
                "train_start": train_days_slice[0],
                "train_end": train_days_slice[-1],
                "test_start": test_days_slice[0],
                "test_end": test_days_slice[-1],
                "train_days": len(train_days_slice),
                "test_days": len(test_days_slice),
                "selected_params": best_cand,
                "is_return": best_is_kpis.get("total_return"),
                "oos_return": oos_kpis.get("total_return"),
                "is_sharpe": best_is_kpis.get("sharpe_annual"),
                "oos_sharpe": oos_kpis.get("sharpe_annual"),
                "sharpe_decay_ratio": decay_ratio,
            }
        )
        cursor += step

    mean_is_sh = float(np.mean([f["is_sharpe"] for f in folds])) if folds else 0.0
    mean_oos_sh = float(np.mean([f["oos_sharpe"] for f in folds])) if folds else 0.0
    agg_decay = round(mean_oos_sh / mean_is_sh, 4) if abs(mean_is_sh) > 1e-6 else None

    return {
        "strategy_id": strat.strategy_id,
        "strategy_version": strat.version,
        "mode": wf_cfg.mode,
        "fold_count": len(folds),
        "total_trading_days": total_days,
        "sample_adequacy": classify_sample_adequacy(total_days),
        "mean_is_sharpe": round(mean_is_sh, 4),
        "mean_oos_sharpe": round(mean_oos_sh, 4),
        "overall_sharpe_decay_ratio": agg_decay,
        "stitched_oos_total_return": round(stitched_oos_nav - 1.0, 6),
        "folds": folds,
        "stitched_oos_curve": stitched_curve,
    }
