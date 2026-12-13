"""Multi-factor combination engine (equal, rolling IC/ICIR, half-life decay, symmetric & Gram-Schmidt orthogonalization).

Zero-lookahead invariant:
When computing dynamic weights on trade day ``T`` using historical IC of horizon ``h``,
only realized IC values from days ``t <= T - h`` are visible (since ``IC(t)`` depends on
the forward return ``t -> t + h``). Future ICs are strictly unreachable.
"""
from __future__ import annotations

import math
from typing import Any, Literal, Mapping, Sequence

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_registry import load_factor_values
from app.quant_studio.preprocessing import PreprocessConfig, preprocess_factor_panel


class FactorWeightSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    factor_id: str = Field(..., min_length=1)
    factor_version: str | None = None
    direction: int = Field(default=1)
    manual_weight: float = Field(default=1.0, ge=0.0)


class FactorCombineConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    factors: list[FactorWeightSpec] = Field(..., min_length=1)
    method: Literal[
        "equal",
        "manual",
        "rolling_ic",
        "rolling_icir",
        "half_life_ic",
        "half_life_icir",
    ] = Field(default="equal")
    orthogonalize: Literal["none", "symmetric", "gram_schmidt"] = Field(default="none")
    ic_window: int = Field(default=20, ge=3, le=250)
    ic_horizon: int = Field(default=1, ge=1, le=60)
    half_life_days: float = Field(default=10.0, gt=0.5)
    drop_invalid_ic_threshold: float | None = Field(default=None)
    preprocess_config: PreprocessConfig | None = None


def _zscore_cols(mat: np.ndarray) -> np.ndarray:
    """Column-wise standardization ignoring NaNs (preserves NaNs)."""
    out = mat.copy()
    for j in range(out.shape[1]):
        col = out[:, j]
        fin = np.isfinite(col)
        if int(fin.sum()) < 2:
            continue
        m = float(np.mean(col[fin]))
        s = float(np.std(col[fin]))
        if s > 1e-12:
            out[fin, j] = (col[fin] - m) / s
        else:
            out[fin, j] = 0.0
    return out


def _orthogonalize_matrix(mat: np.ndarray, mode: str) -> np.ndarray:
    """Apply cross-sectional symmetric (Löwdin) or Gram-Schmidt orthogonalization."""
    if mode == "none" or mat.shape[1] < 2:
        return mat
    # Operate on rows where all columns are finite
    valid = np.all(np.isfinite(mat), axis=1)
    n_valid = int(valid.sum())
    k = mat.shape[1]
    if n_valid <= k + 2:
        return mat

    F = mat[valid].copy()
    # Center and scale columns before orthogonalization
    F = F - np.mean(F, axis=0, keepdims=True)
    stds = np.std(F, axis=0, keepdims=True)
    stds = np.where(stds > 1e-12, stds, 1.0)
    F = F / stds

    if mode == "symmetric":
        # Symmetric (Löwdin) orthogonalization: F_orth = F * (F^T F / N)^(-1/2)
        cov = (F.T @ F) / float(n_valid)
        eigvals, eigvecs = np.linalg.eigh(cov)
        inv_sqrt = np.where(eigvals > 1e-8, 1.0 / np.sqrt(np.maximum(eigvals, 1e-8)), 0.0)
        trans = (eigvecs * inv_sqrt[None, :]) @ eigvecs.T
        F_orth = F @ trans
    elif mode == "gram_schmidt":
        F_orth = np.zeros_like(F)
        for j in range(k):
            v = F[:, j].copy()
            for p in range(j):
                u = F_orth[:, p]
                denom = float(np.dot(u, u))
                if denom > 1e-12:
                    v = v - (float(np.dot(v, u)) / denom) * u
            sd = float(np.std(v))
            F_orth[:, j] = (v - float(np.mean(v))) / sd if sd > 1e-12 else 0.0
    else:
        return mat

    # Re-standardize orthogonalized columns
    F_orth = _zscore_cols(F_orth)
    out = mat.copy()
    out[valid] = F_orth
    return out


def _compute_realized_daily_rank_ic(
    panel_days: list[str],
    day_slices: list[tuple[int, int]],
    factor_mat: np.ndarray,
    fwd_ret: np.ndarray,
) -> np.ndarray:
    """Compute (n_days, K) daily cross-sectional Spearman RankIC matrix."""
    n_days = len(panel_days)
    k = factor_mat.shape[1]
    ic_mat = np.full((n_days, k), np.nan, dtype=np.float64)

    from scipy.stats import rankdata

    for di, (s, e) in enumerate(day_slices):
        r = fwd_ret[s:e]
        r_fin = np.isfinite(r)
        if int(r_fin.sum()) < 5:
            continue
        for j in range(k):
            f = factor_mat[s:e, j]
            mask = r_fin & np.isfinite(f)
            if int(mask.sum()) < 5:
                continue
            fr = rankdata(f[mask])
            rr = rankdata(r[mask])
            fs = float(np.std(fr))
            rs = float(np.std(rr))
            if fs > 1e-12 and rs > 1e-12:
                ic_mat[di, j] = float(np.corrcoef(fr, rr)[0, 1])
    return ic_mat


def _compute_day_weights(
    day_idx: int,
    ic_mat: np.ndarray,
    cfg: FactorCombineConfig,
) -> tuple[np.ndarray, list[str]]:
    """Compute strictly causal factor weights for ``day_idx`` using ONLY ``t <= day_idx - ic_horizon``."""
    k = len(cfg.factors)
    factor_ids = [f.factor_id for f in cfg.factors]
    equal_w = np.full(k, 1.0 / k, dtype=np.float64)

    if cfg.method == "equal":
        return equal_w, []

    if cfg.method == "manual":
        raw = np.asarray([max(0.0, float(f.manual_weight)) for f in cfg.factors], dtype=np.float64)
        total = float(np.sum(raw))
        return (raw / total if total > 1e-12 else equal_w), []

    # Strictly causal historical IC window ending at end_idx = day_idx - ic_horizon
    end_idx = day_idx - int(cfg.ic_horizon)
    if end_idx < 2:
        # Warm-up period before enough realized historical IC exists -> equal weight
        return equal_w, []
    start_idx = max(0, end_idx - int(cfg.ic_window) + 1)
    hist_ic = ic_mat[start_idx : end_idx + 1, :]  # shape (L, K)
    win_len = hist_ic.shape[0]
    if win_len < 3:
        return equal_w, []

    # Exponential decay weights (most recent realized day has weight 1.0)
    if cfg.method in {"half_life_ic", "half_life_icir"}:
        lam = math.log(2.0) / float(cfg.half_life_days)
        ages = np.arange(win_len - 1, -1, -1, dtype=np.float64)
        decay_w = np.exp(-lam * ages)
    else:
        decay_w = np.ones(win_len, dtype=np.float64)

    scores = np.zeros(k, dtype=np.float64)
    dropped: list[str] = []
    for j in range(k):
        col = hist_ic[:, j]
        fin = np.isfinite(col)
        if int(fin.sum()) < 3:
            scores[j] = 0.0
            continue
        w_sub = decay_w[fin]
        w_sub = w_sub / float(np.sum(w_sub))
        vals = col[fin]
        mean_ic = float(np.sum(w_sub * vals))
        if cfg.drop_invalid_ic_threshold is not None and mean_ic < float(cfg.drop_invalid_ic_threshold):
            scores[j] = 0.0
            dropped.append(factor_ids[j])
            continue
        if cfg.method in {"rolling_icir", "half_life_icir"}:
            var_ic = float(np.sum(w_sub * ((vals - mean_ic) ** 2)))
            std_ic = math.sqrt(max(var_ic, 0.0))
            scores[j] = mean_ic / std_ic if std_ic > 1e-8 else mean_ic
        else:
            scores[j] = mean_ic

    # Only positive scores receive weight; if all non-positive, fall back to equal weight over non-dropped
    pos = np.maximum(scores, 0.0)
    pos_sum = float(np.sum(pos))
    if pos_sum > 1e-12:
        return pos / pos_sum, dropped
    # Fallback when no factor had positive trailing IC
    return equal_w, dropped


def combine_factors(
    config: FactorCombineConfig,
    *,
    provider: QdcDuckDbPanelProvider | None = None,
    panel: pl.DataFrame | None = None,
    factor_frames: Mapping[str, pl.DataFrame] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    universe_id: str | None = None,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Combine multiple factors strictly causally and return ``(composite_df, report)``."""
    prov = provider or QdcDuckDbPanelProvider()
    eff_univ = universe_id or (config.preprocess_config.universe_id if config.preprocess_config else "ALL_A")

    req_cols = [
        "trade_day",
        "instrument_id",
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
    ]
    base_panel = (
        panel
        if panel is not None
        else prov.get_panel(start_date=start_date, end_date=end_date, universe=eff_univ, columns=req_cols)
    )
    if base_panel.is_empty():
        empty = pl.DataFrame(
            schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "composite_score": pl.Float64}
        )
        return empty, {"method": config.method, "orthogonalize": config.orthogonalize, "weights_history": []}

    # Compute forward return for historical IC tracking (strictly lagged by ic_horizon in weight calc!)
    h = int(config.ic_horizon)
    fwd_df = (
        base_panel.select(["trade_day", "instrument_id", "hfq_close"])
        .sort(["instrument_id", "trade_day"])
        .with_columns(
            pl.when(
                pl.col("hfq_close").is_finite()
                & (pl.col("hfq_close") > 0)
                & pl.col("hfq_close").shift(-h).over("instrument_id").is_finite()
            )
            .then(pl.col("hfq_close").shift(-h).over("instrument_id") / pl.col("hfq_close") - 1.0)
            .otherwise(None)
            .alias("_fwd_ret")
        )
        .select(["trade_day", "instrument_id", "_fwd_ret"])
    )

    merged = base_panel.select(["trade_day", "instrument_id"]).unique().join(
        fwd_df, on=["trade_day", "instrument_id"], how="left"
    )

    factor_cols: list[str] = []
    for idx, fspec in enumerate(config.factors):
        fdf = (
            factor_frames.get(fspec.factor_id)
            if (factor_frames is not None and fspec.factor_id in factor_frames)
            else load_factor_values(
                fspec.factor_id,
                version=fspec.factor_version,
                config=prov.config,
                start_date=start_date,
                end_date=end_date,
            )
        )
        if fdf is None or fdf.is_empty():
            raise ValueError(f"Factor values unavailable for '{fspec.factor_id}'")

        # Apply optional preprocessing (or default direction + cross-sectional z-score)
        if config.preprocess_config is not None:
            proc, _ = preprocess_factor_panel(fdf, base_panel, config.preprocess_config, provider=prov)
            f_clean = proc.select(
                "trade_day",
                "instrument_id",
                (pl.col("factor_value") * float(1 if fspec.direction >= 0 else -1)).alias(f"_f_{idx}"),
            )
        else:
            f_clean = (
                fdf.select(
                    "trade_day",
                    "instrument_id",
                    (pl.col("raw_value").cast(pl.Float64) * float(1 if fspec.direction >= 0 else -1)).alias(f"_f_{idx}"),
                )
            )
        merged = merged.join(f_clean, on=["trade_day", "instrument_id"], how="left")
        factor_cols.append(f"_f_{idx}")

    merged = merged.sort(["trade_day", "instrument_id"])
    days_arr = merged["trade_day"].to_numpy()
    changes = np.flatnonzero(days_arr[1:] != days_arr[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [len(days_arr)]))
    day_slices = list(zip(starts.tolist(), ends.tolist()))
    panel_days = [str(days_arr[s]) for s in starts]

    factor_mat = np.column_stack(
        [merged[c].to_numpy().astype(np.float64, copy=True) for c in factor_cols]
    )
    fwd_ret_arr = merged["_fwd_ret"].to_numpy().astype(np.float64, copy=False)

    # Cross-sectionally standardize + orthogonalize each day (strictly day-T only, zero lookahead)
    for s, e in day_slices:
        day_m = _zscore_cols(factor_mat[s:e, :])
        day_m = _orthogonalize_matrix(day_m, config.orthogonalize)
        factor_mat[s:e, :] = day_m

    # Compute realized IC matrix only if dynamic IC/ICIR weighting requested
    need_ic = config.method in {"rolling_ic", "rolling_icir", "half_life_ic", "half_life_icir"}
    ic_mat = (
        _compute_realized_daily_rank_ic(panel_days, day_slices, factor_mat, fwd_ret_arr)
        if need_ic
        else np.empty((len(panel_days), len(factor_cols)), dtype=np.float64)
    )

    composite = np.full(len(days_arr), np.nan, dtype=np.float64)
    weights_history: list[dict[str, Any]] = []
    fids = [f.factor_id for f in config.factors]
    w_accum = np.zeros(len(fids), dtype=np.float64)

    for di, (s, e) in enumerate(day_slices):
        w, dropped = _compute_day_weights(di, ic_mat, config)
        w_accum += w
        weights_history.append(
            {
                "trade_day": panel_days[di],
                "weights": {fids[j]: round(float(w[j]), 6) for j in range(len(fids))},
                "dropped_factors": dropped,
            }
        )
        day_m = factor_mat[s:e, :]
        # Weighted average over available finite factors per stock (ADR-02: never zero-fill missing!)
        fin_mask = np.isfinite(day_m)
        w_mat = np.where(fin_mask, w[None, :], 0.0)
        w_sum = np.sum(w_mat, axis=1)
        safe_vals = np.where(fin_mask, day_m, 0.0)
        num = np.sum(safe_vals * w_mat, axis=1)
        day_score = np.where(w_sum > 1e-12, num / np.where(w_sum > 1e-12, w_sum, 1.0), np.nan)

        # Standardize composite score cross-sectionally
        fin_c = np.isfinite(day_score)
        if int(fin_c.sum()) >= 2:
            sd = float(np.std(day_score[fin_c]))
            if sd > 1e-12:
                day_score[fin_c] = (day_score[fin_c] - float(np.mean(day_score[fin_c]))) / sd
        composite[s:e] = day_score

    out_df = merged.select(["trade_day", "instrument_id"]).with_columns(
        pl.Series(name="composite_score", values=composite, dtype=pl.Float64)
    )
    avg_w = (w_accum / max(1, len(panel_days))).tolist()
    report = {
        "method": config.method,
        "orthogonalize": config.orthogonalize,
        "ic_window": config.ic_window,
        "ic_horizon": config.ic_horizon,
        "causal_ic_lag_days": config.ic_horizon,
        "trading_days": len(panel_days),
        "average_weights": {fids[j]: round(float(avg_w[j]), 6) for j in range(len(fids))},
        "weights_history": weights_history,
    }
    return out_df, report
