"""Lite-Barra 8-Style + Shenwan L1 Industry Return & Risk Attribution (Package Q3C).

Decomposes daily portfolio active excess return (R_p - R_b) exactly into:
    Market Beta + Shenwan L1 Industry + 8 Lite-Barra Styles + Specific (Idiosyncratic) Alpha
with Carino logarithmic multi-period linking so that:
    market_beta + industry + total_style + specific_alpha == total_excess_return (error < 1e-6).
"""
from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np
import polars as pl

from app.quant_studio.attribution_brinson import _carino_k, resolve_benchmark_weight_col
from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.risk_model_lite_barra import (
    STYLE_FACTOR_IDS,
    _standardize_cap_weighted,
)


def compute_barra_attribution(
    positions_df: pl.DataFrame,
    panel_df: pl.DataFrame,
    style_frames: Mapping[str, pl.DataFrame],
    *,
    benchmark_weight_col: str = "w_000300",
    ridge_alpha: float = 1e-4,
) -> dict[str, Any]:
    """Run daily WLS cross-sectional factor return decomposition & Carino-linked attribution."""
    empty_res: dict[str, Any] = {
        "benchmark_weight_col": benchmark_weight_col,
        "trading_days": 0,
        "portfolio_return": 0.0,
        "benchmark_return": 0.0,
        "total_excess_return": 0.0,
        "market_beta_effect": 0.0,
        "industry_effect": 0.0,
        "total_style_effect": 0.0,
        "specific_alpha_effect": 0.0,
        "identity_error": 0.0,
        "style_effects": {},
        "avg_active_style_exposures": {},
        "daily_active_exposures": [],
    }
    if positions_df.is_empty() or panel_df.is_empty():
        return empty_res

    trade_days = sorted(panel_df["trade_day"].unique().to_list())
    if len(trade_days) < 2:
        return empty_res

    # Lag portfolio weights by 1 trade day (t-1 holdings earn day-t return, zero lookahead)
    next_day_map = {trade_days[i]: trade_days[i + 1] for i in range(len(trade_days) - 1)}
    lag_pos = (
        positions_df.select(["trade_day", "instrument_id", "weight"])
        .with_columns(
            pl.col("trade_day").replace_strict(next_day_map, default=None).alias("earn_day")
        )
        .filter(pl.col("earn_day").is_not_null())
        .select(
            pl.col("earn_day").alias("trade_day"),
            "instrument_id",
            pl.col("weight").cast(pl.Float64).alias("p_w"),
        )
    )
    earn_days = sorted(lag_pos["trade_day"].unique().to_list())
    if not earn_days:
        return empty_res

    active_styles = [fid for fid in STYLE_FACTOR_IDS if fid in style_frames and not style_frames[fid].is_empty()]
    for fid, sf in style_frames.items():
        if fid not in active_styles and not sf.is_empty():
            active_styles.append(fid)

    base = panel_df.filter(pl.col("trade_day").is_in(earn_days))
    cap_col = "circulating_market_cap" if "circulating_market_cap" in base.columns else (
        "market_cap" if "market_cap" in base.columns else None
    )
    has_bw = benchmark_weight_col in base.columns

    sel_cols: list[Any] = [
        "trade_day",
        "instrument_id",
        pl.col("ret_1d").cast(pl.Float64).fill_null(0.0).alias("ret"),
        (
            pl.col("sw_l1_code").fill_null("IND_OTHER").cast(pl.Utf8).alias("sw_l1_code")
            if "sw_l1_code" in base.columns
            else pl.lit("IND_OTHER").alias("sw_l1_code")
        ),
        (
            pl.col(cap_col).cast(pl.Float64).fill_null(1e8).alias("_cap")
            if cap_col is not None
            else pl.lit(1e8).alias("_cap")
        ),
        (
            pl.col(benchmark_weight_col).cast(pl.Float64).fill_null(0.0).alias("b_w_raw")
            if has_bw
            else pl.lit(1.0).alias("b_w_raw")
        ),
    ]
    merged = base.select(sel_cols).join(lag_pos, on=["trade_day", "instrument_id"], how="left").with_columns(
        pl.col("p_w").fill_null(0.0)
    )

    for fid in active_styles:
        sf = style_frames[fid]
        vcol = "raw_value" if "raw_value" in sf.columns else ("factor_value" if "factor_value" in sf.columns else sf.columns[-1])
        merged = merged.join(
            sf.select(["trade_day", "instrument_id", pl.col(vcol).cast(pl.Float64).alias(fid)]),
            on=["trade_day", "instrument_id"],
            how="left",
        )

    merged = merged.sort(["trade_day", "instrument_id"])
    industries = sorted(merged["sw_l1_code"].unique().to_list())
    ind_to_idx = {c: i for i, c in enumerate(industries)}
    n_ind = len(industries)
    n_sty = len(active_styles)
    n_factors = 1 + n_ind + n_sty
    ridge_diag = np.full(n_factors, ridge_alpha, dtype=np.float64)
    ridge_diag[0] = 1e-8

    days_arr = merged["trade_day"].to_numpy()
    ret_arr = merged["ret"].to_numpy().astype(np.float64)
    cap_arr = merged["_cap"].to_numpy().astype(np.float64)
    pw_arr = merged["p_w"].to_numpy().astype(np.float64)
    bw_arr = merged["b_w_raw"].to_numpy().astype(np.float64)
    ind_idx_arr = np.array([ind_to_idx[c] for c in merged["sw_l1_code"].to_list()], dtype=np.int32)
    sty_mat = (
        np.column_stack([merged[fid].to_numpy().astype(np.float64) for fid in active_styles])
        if n_sty > 0
        else np.empty((len(days_arr), 0), dtype=np.float64)
    )

    changes = np.flatnonzero(days_arr[1:] != days_arr[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [len(days_arr)]))

    cum_p = 1.0
    cum_b = 1.0
    daily_recs: list[dict[str, Any]] = []
    daily_exp_rows: list[dict[str, Any]] = []
    exp_accum = np.zeros(n_sty, dtype=np.float64)

    for s, e in zip(starts.tolist(), ends.tolist()):
        m = e - s
        if m < 3:
            continue
        td = str(days_arr[s])
        y = np.where(np.isfinite(ret_arr[s:e]), ret_arr[s:e], 0.0)
        caps = np.where(np.isfinite(cap_arr[s:e]) & (cap_arr[s:e] > 0), cap_arr[s:e], 1e8)
        w_sqrt = np.sqrt(caps)
        w_wls = w_sqrt / np.sum(w_sqrt)

        wp = pw_arr[s:e]
        wb_raw = bw_arr[s:e]
        wb_sum = float(np.sum(wb_raw))
        if wb_sum <= 1e-12:
            continue
        wb = wb_raw / wb_sum
        wa = wp - wb  # active weights

        X = np.zeros((m, n_factors), dtype=np.float64)
        X[:, 0] = 1.0
        X[np.arange(m), 1 + ind_idx_arr[s:e]] = 1.0
        for j in range(n_sty):
            X[:, 1 + n_ind + j] = _standardize_cap_weighted(sty_mat[s:e, j], caps)

        # Solve daily WLS factor returns f_t; residual u_t = y - X @ f_t is exact!
        Xw = X * w_wls[:, None]
        XtWX = Xw.T @ X
        XtWX[np.arange(n_factors), np.arange(n_factors)] += ridge_diag
        XtWy = Xw.T @ y
        try:
            f_t = np.linalg.solve(XtWX, XtWy)
        except np.linalg.LinAlgError:
            f_t, *_ = np.linalg.lstsq(XtWX, XtWy, rcond=None)
        u_t = y - (X @ f_t)

        # Active exposures & exact daily decomposition: wa^T y == (wa^T X) f_t + wa^T u_t
        active_exp = wa @ X  # (n_factors,)
        mkt_eff = float(active_exp[0] * f_t[0])
        ind_eff = float(np.sum(active_exp[1 : 1 + n_ind] * f_t[1 : 1 + n_ind]))
        sty_effs = active_exp[1 + n_ind :] * f_t[1 + n_ind :]
        spec_eff = float(wa @ u_t)

        r_p = float(wp @ y)
        r_b = float(wb @ y)
        cum_p *= 1.0 + r_p
        cum_b *= 1.0 + r_b

        sty_exp_day = active_exp[1 + n_ind :]
        exp_accum += sty_exp_day
        exp_row: dict[str, Any] = {"trade_day": td}
        for j, fid in enumerate(active_styles):
            exp_row[fid] = round(float(sty_exp_day[j]), 4)
        daily_exp_rows.append(exp_row)

        daily_recs.append(
            {
                "trade_day": td,
                "k_t": _carino_k(r_p, r_b),
                "mkt": mkt_eff,
                "ind": ind_eff,
                "sty": sty_effs,
                "spec": spec_eff,
            }
        )

    if not daily_recs:
        return empty_res

    total_rp = cum_p - 1.0
    total_rb = cum_b - 1.0
    total_excess = total_rp - total_rb
    k_total = _carino_k(total_rp, total_rb)
    n_days = len(daily_recs)

    tot_mkt = 0.0
    tot_ind = 0.0
    tot_sty_vec = np.zeros(n_sty, dtype=np.float64)
    tot_spec = 0.0

    for rec in daily_recs:
        sc = rec["k_t"] / max(k_total, 1e-12)
        tot_mkt += rec["mkt"] * sc
        tot_ind += rec["ind"] * sc
        tot_sty_vec += rec["sty"] * sc
        tot_spec += rec["spec"] * sc

    tot_sty_sum = float(np.sum(tot_sty_vec))
    reconstructed = tot_mkt + tot_ind + tot_sty_sum + tot_spec
    identity_err = abs(reconstructed - total_excess)

    return {
        "benchmark_weight_col": benchmark_weight_col,
        "trading_days": n_days,
        "portfolio_return": round(total_rp, 6),
        "benchmark_return": round(total_rb, 6),
        "total_excess_return": round(total_excess, 6),
        "market_beta_effect": round(tot_mkt, 6),
        "industry_effect": round(tot_ind, 6),
        "total_style_effect": round(tot_sty_sum, 6),
        "specific_alpha_effect": round(tot_spec, 6),
        "identity_error": float(identity_err),
        "style_effects": {active_styles[j]: round(float(tot_sty_vec[j]), 6) for j in range(n_sty)},
        "avg_active_style_exposures": {
            active_styles[j]: round(float(exp_accum[j] / n_days), 4) for j in range(n_sty)
        },
        "daily_active_exposures": daily_exp_rows,
    }


def compute_run_barra_attribution(
    run_id: str,
    *,
    benchmark_code: str = "000300.XSHG",
    start_date: str | None = None,
    end_date: str | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Compute Lite-Barra 8-style + Shenwan L1 attribution for a persisted backtest run."""
    qcfg = quant_config or get_quant_config()
    pos_path = qcfg.runs_dir / run_id / "positions.parquet"
    if not pos_path.is_file():
        raise FileNotFoundError(f"Positions artifact not found for run: {run_id}")
    pos_df = pl.read_parquet(pos_path)
    if pos_df.is_empty():
        return compute_barra_attribution(pos_df, pl.DataFrame(), {})

    s_d = start_date or str(pos_df["trade_day"].min())
    e_d = end_date or str(pos_df["trade_day"].max())
    bw_col = resolve_benchmark_weight_col(benchmark_code)

    prov = QdcDuckDbPanelProvider(qcfg)
    panel = prov.get_panel(
        start_date=s_d,
        end_date=e_d,
        columns=["trade_day", "instrument_id", "ret_1d", "circulating_market_cap", "sw_l1_code", bw_col],
    )
    style_frames: dict[str, pl.DataFrame] = {}
    for fid in STYLE_FACTOR_IDS:
        p = qcfg.factors_dir / fid / "v1.parquet"
        if p.is_file():
            df = pl.read_parquet(p).filter((pl.col("trade_day") >= s_d) & (pl.col("trade_day") <= e_d))
            if not df.is_empty():
                style_frames[fid] = df

    res = compute_barra_attribution(pos_df, panel, style_frames, benchmark_weight_col=bw_col)
    res["run_id"] = run_id
    res["benchmark_code"] = benchmark_code
    return res
