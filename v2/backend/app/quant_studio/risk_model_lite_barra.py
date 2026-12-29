"""Lite-Barra 8-Style + Shenwan L1 Industry Risk Model (Package Q3A).

Daily sqrt(circulating_market_cap)-weighted WLS cross-sectional regression estimates:
- Pure factor returns f_t (market + Shenwan L1 industries + 8 Lite-Barra styles)
- Exponential half-life + Newey-West adjusted factor covariance matrix F
- Specific (idiosyncratic) variance diagonal Delta
- Optional scikit-learn Ledoit-Wolf shrinkage covariance estimator
All artifacts are cached under ``quant_lake/risk_models/<model_id>/`` (never in SQLite).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import time
from typing import Any, Mapping, Sequence

import numpy as np
import polars as pl

from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_catalog_qdc import LITE_BARRA_STYLE_SPECS

STYLE_FACTOR_IDS: list[str] = [s["factor_id"] for s in LITE_BARRA_STYLE_SPECS]


def estimate_ledoit_wolf_cov(returns_matrix: np.ndarray, *, annualize: bool = True) -> dict[str, Any]:
    """Compute scikit-learn Ledoit-Wolf shrinkage covariance on a (T, N) return matrix."""
    arr = np.asarray(returns_matrix, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] < 3 or arr.shape[1] < 1:
        raise ValueError("returns_matrix must be 2D with at least 3 observations")
    # Replace remaining non-finite values with column mean (0.0 fallback)
    col_means = np.nanmean(arr, axis=0)
    col_means = np.where(np.isfinite(col_means), col_means, 0.0)
    clean = np.where(np.isfinite(arr), arr, col_means[None, :])
    from sklearn.covariance import LedoitWolf

    lw = LedoitWolf(assume_centered=False).fit(clean)
    cov = lw.covariance_ * (252.0 if annualize else 1.0)
    cov = 0.5 * (cov + cov.T)
    return {
        "covariance": cov,
        "shrinkage": float(lw.shrinkage_),
        "annualized": annualize,
    }


def _exp_weights(n: int, half_life: float) -> np.ndarray:
    """Normalized exponential decay weights (most recent observation has highest weight)."""
    if n <= 0:
        return np.array([], dtype=np.float64)
    lam = math.log(2.0) / max(1.0, float(half_life))
    ages = np.arange(n - 1, -1, -1, dtype=np.float64)
    w = np.exp(-lam * ages)
    return w / np.sum(w)


def _newey_west_exp_cov(
    factor_returns: np.ndarray,
    *,
    half_life: float = 63.0,
    nw_lags: int = 2,
    annualize: bool = True,
) -> np.ndarray:
    """Exponentially weighted factor covariance with Newey-West HAC lag adjustment."""
    t, k = factor_returns.shape
    if t < 2:
        return np.eye(k, dtype=np.float64) * 1e-4
    w = _exp_weights(t, half_life)
    mu = np.sum(factor_returns * w[:, None], axis=0, keepdims=True)
    x = factor_returns - mu
    cov = (x * w[:, None]).T @ x

    max_lag = min(int(nw_lags), max(0, t - 2))
    for lag in range(1, max_lag + 1):
        bartlett = 1.0 - float(lag) / float(max_lag + 1)
        w_lag = w[lag:]
        w_lag = w_lag / np.sum(w_lag)
        gamma = (x[lag:] * w_lag[:, None]).T @ x[:-lag]
        cov = cov + bartlett * (gamma + gamma.T)

    # PSD projection to guarantee numerical stability for CVXPY
    cov = 0.5 * (cov + cov.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    eigvals = np.maximum(eigvals, 1e-8)
    cov_psd = (eigvecs * eigvals[None, :]) @ eigvecs.T
    cov_psd = 0.5 * (cov_psd + cov_psd.T)
    return cov_psd * (252.0 if annualize else 1.0)


def _standardize_cap_weighted(vals: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Cap-weighted cross-sectional z-score (with 3.5-sigma winsorization) for Barra style exposures."""
    out = np.zeros_like(vals, dtype=np.float64)
    fin = np.isfinite(vals) & np.isfinite(weights) & (weights > 0)
    if int(fin.sum()) < 3:
        return out
    v = vals[fin]
    w = weights[fin] / np.sum(weights[fin])
    mu = float(np.sum(w * v))
    sd = float(np.sqrt(max(0.0, np.sum(w * (v - mu) ** 2))))
    if sd > 1e-12:
        z = np.clip((v - mu) / sd, -3.5, 3.5)
        out[fin] = z
    return out


def estimate_lite_barra_risk_model(
    *,
    panel: pl.DataFrame | None = None,
    style_frames: Mapping[str, pl.DataFrame] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    half_life_factor: float = 63.0,
    half_life_specific: float = 42.0,
    nw_lags: int = 2,
    ridge_alpha: float = 1e-4,
    model_id: str = "lite_barra_default",
    persist: bool = True,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Estimate daily WLS Lite-Barra factor returns, covariance F, and specific variance Delta."""
    t0 = time.perf_counter()
    qcfg = quant_config or get_quant_config()

    if panel is None:
        prov = QdcDuckDbPanelProvider(qcfg)
        panel = prov.get_panel(
            start_date=start_date,
            end_date=end_date,
            columns=[
                "trade_day",
                "instrument_id",
                "ret_1d",
                "circulating_market_cap",
                "market_cap",
                "sw_l1_code",
                "sw_l1_name",
                "is_suspended",
            ],
        )

    if panel.is_empty():
        raise ValueError("Empty panel for Lite-Barra risk model estimation")

    # Load 8 style factor frames from quant_lake/factors/<fid>/v1.parquet if not supplied
    styles_map: dict[str, pl.DataFrame] = {}
    if style_frames is not None:
        styles_map = {k: v for k, v in style_frames.items() if not v.is_empty()}
    else:
        for fid in STYLE_FACTOR_IDS:
            p = qcfg.factors_dir / fid / "v1.parquet"
            if p.is_file():
                df = pl.read_parquet(p)
                if start_date:
                    df = df.filter(pl.col("trade_day") >= start_date)
                if end_date:
                    df = df.filter(pl.col("trade_day") <= end_date)
                if not df.is_empty():
                    styles_map[fid] = df

    active_styles = [fid for fid in STYLE_FACTOR_IDS if fid in styles_map]
    # Include any custom style keys passed in unit tests
    for fid in styles_map:
        if fid not in active_styles:
            active_styles.append(fid)

    # Filter tradable rows with finite ret_1d
    base = panel.filter(pl.col("ret_1d").is_not_null() & pl.col("ret_1d").is_finite())
    if "is_suspended" in base.columns:
        base = base.filter(~pl.col("is_suspended").cast(pl.Boolean).fill_null(False))

    cap_col = "circulating_market_cap" if "circulating_market_cap" in base.columns else "market_cap"
    if cap_col not in base.columns:
        base = base.with_columns(pl.lit(1e9).alias("_cap"))
        cap_col = "_cap"

    if "sw_l1_code" not in base.columns:
        base = base.with_columns(pl.lit("IND_OTHER").alias("sw_l1_code"))
    else:
        base = base.with_columns(pl.col("sw_l1_code").fill_null("IND_OTHER").cast(pl.Utf8))

    # Join style factors onto base panel
    merged = base.select(["trade_day", "instrument_id", "ret_1d", cap_col, "sw_l1_code"])
    for fid in active_styles:
        sf = styles_map[fid]
        val_col = "raw_value" if "raw_value" in sf.columns else ("factor_value" if "factor_value" in sf.columns else sf.columns[-1])
        merged = merged.join(
            sf.select(["trade_day", "instrument_id", pl.col(val_col).cast(pl.Float64).alias(fid)]),
            on=["trade_day", "instrument_id"],
            how="left",
        )

    merged = merged.sort(["trade_day", "instrument_id"])
    industries = sorted(merged["sw_l1_code"].unique().to_list())
    ind_to_idx = {code: i for i, code in enumerate(industries)}
    n_ind = len(industries)
    n_sty = len(active_styles)
    factor_names = ["market"] + [f"ind_{c}" for c in industries] + active_styles
    n_factors = len(factor_names)

    days_arr = merged["trade_day"].to_numpy()
    inst_arr = merged["instrument_id"].to_numpy()
    ret_arr = merged["ret_1d"].to_numpy().astype(np.float64)
    cap_arr = merged[cap_col].to_numpy().astype(np.float64)
    ind_codes = merged["sw_l1_code"].to_list()
    ind_idx_arr = np.array([ind_to_idx[c] for c in ind_codes], dtype=np.int32)
    sty_mat = (
        np.column_stack([merged[fid].to_numpy().astype(np.float64) for fid in active_styles])
        if n_sty > 0
        else np.empty((len(days_arr), 0), dtype=np.float64)
    )

    changes = np.flatnonzero(days_arr[1:] != days_arr[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [len(days_arr)]))

    valid_days: list[str] = []
    f_ret_list: list[np.ndarray] = []
    resid_by_inst: dict[str, list[float]] = {}
    r2_list: list[float] = []

    # Small ridge penalty on industry & style blocks to handle collinearity cleanly
    ridge_diag = np.full(n_factors, ridge_alpha, dtype=np.float64)
    ridge_diag[0] = 1e-8  # market intercept essentially unpenalized

    for s, e in zip(starts.tolist(), ends.tolist()):
        m = e - s
        if m < max(5, n_sty + 2):
            continue
        td = str(days_arr[s])
        y = np.clip(ret_arr[s:e], -0.22, 0.22)
        caps = np.where(np.isfinite(cap_arr[s:e]) & (cap_arr[s:e] > 0), cap_arr[s:e], 1e8)
        w_sqrt = np.sqrt(caps)
        w_wls = w_sqrt / np.sum(w_sqrt)  # Barra sqrt(mkt_cap) regression weights

        # Design matrix X: [1 (market), one-hot industries, standardized styles]
        X = np.zeros((m, n_factors), dtype=np.float64)
        X[:, 0] = 1.0
        X[np.arange(m), 1 + ind_idx_arr[s:e]] = 1.0
        for j in range(n_sty):
            X[:, 1 + n_ind + j] = _standardize_cap_weighted(sty_mat[s:e, j], caps)

        # Solve WLS: (X^T W X + R) f = X^T W y
        Xw = X * w_wls[:, None]
        XtWX = Xw.T @ X
        XtWX[np.arange(n_factors), np.arange(n_factors)] += ridge_diag
        XtWy = Xw.T @ y

        try:
            f_t = np.linalg.solve(XtWX, XtWy)
        except np.linalg.LinAlgError:
            f_t, *_ = np.linalg.lstsq(XtWX, XtWy, rcond=None)

        y_hat = X @ f_t
        resid = y - y_hat

        # Weighted R^2
        y_bar = float(np.sum(w_wls * y))
        tss = float(np.sum(w_wls * (y - y_bar) ** 2))
        rss = float(np.sum(w_wls * (resid ** 2)))
        if tss > 1e-12:
            r2_list.append(max(0.0, 1.0 - rss / tss))

        valid_days.append(td)
        f_ret_list.append(f_t)

        day_insts = inst_arr[s:e]
        for idx_i in range(m):
            resid_by_inst.setdefault(str(day_insts[idx_i]), []).append(float(resid[idx_i]))

    if len(f_ret_list) < 2:
        raise ValueError("Insufficient valid cross-sectional days to estimate Lite-Barra risk model")

    f_mat = np.vstack(f_ret_list)  # (T, K)
    factor_cov = _newey_west_exp_cov(
        f_mat,
        half_life=half_life_factor,
        nw_lags=nw_lags,
        annualize=True,
    )

    # Estimate annualized specific variance per instrument (exponentially weighted + floor)
    spec_rows: list[dict[str, Any]] = []
    for inst, res_list in sorted(resid_by_inst.items()):
        r_arr = np.asarray(res_list, dtype=np.float64)
        w_s = _exp_weights(len(r_arr), half_life_specific)
        var_daily = float(np.sum(w_s * (r_arr ** 2))) if len(r_arr) > 0 else 4e-4
        var_ann = max(1e-4, min(4.0, var_daily * 252.0))
        spec_rows.append(
            {
                "instrument_id": inst,
                "specific_var_annual": round(var_ann, 8),
                "specific_vol_annual": round(math.sqrt(var_ann), 6),
                "obs_days": len(res_list),
            }
        )

    # Build Polars outputs
    f_ret_dict: dict[str, Any] = {"trade_day": valid_days}
    for j, name in enumerate(factor_names):
        f_ret_dict[name] = f_mat[:, j].tolist()
    factor_returns_df = pl.DataFrame(f_ret_dict)

    cov_dict: dict[str, Any] = {"factor_name": factor_names}
    for j, name in enumerate(factor_names):
        cov_dict[name] = factor_cov[:, j].tolist()
    factor_cov_df = pl.DataFrame(cov_dict)

    specific_risk_df = pl.DataFrame(spec_rows)
    elapsed = time.perf_counter() - t0

    meta = {
        "model_id": model_id,
        "created_at": utc_now_iso(),
        "start_date": valid_days[0],
        "end_date": valid_days[-1],
        "trading_days": len(valid_days),
        "instrument_count": len(spec_rows),
        "factor_count": n_factors,
        "industry_count": n_ind,
        "style_factors": active_styles,
        "factor_names": factor_names,
        "half_life_factor": half_life_factor,
        "half_life_specific": half_life_specific,
        "nw_lags": nw_lags,
        "mean_daily_r2": round(float(np.mean(r2_list)), 4) if r2_list else 0.0,
        "elapsed_seconds": round(elapsed, 3),
    }

    if persist:
        out_dir = qcfg.risk_models_dir / model_id
        out_dir.mkdir(parents=True, exist_ok=True)
        factor_returns_df.write_parquet(out_dir / "factor_returns.parquet")
        factor_cov_df.write_parquet(out_dir / "factor_cov.parquet")
        specific_risk_df.write_parquet(out_dir / "specific_risk.parquet")
        (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "meta": meta,
        "factor_names": factor_names,
        "factor_cov": factor_cov,
        "factor_returns_df": factor_returns_df,
        "factor_cov_df": factor_cov_df,
        "specific_risk_df": specific_risk_df,
    }


def load_lite_barra_risk_model(
    model_id: str = "lite_barra_default",
    *,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Load persisted Lite-Barra risk model from ``quant_lake/risk_models/<model_id>/``."""
    qcfg = quant_config or get_quant_config()
    out_dir = qcfg.risk_models_dir / model_id
    meta_path = out_dir / "meta.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"Lite-Barra risk model not found: {model_id}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    factor_cov_df = pl.read_parquet(out_dir / "factor_cov.parquet")
    specific_risk_df = pl.read_parquet(out_dir / "specific_risk.parquet")
    factor_returns_df = pl.read_parquet(out_dir / "factor_returns.parquet")
    factor_names = [str(x) for x in factor_cov_df["factor_name"].to_list()]
    cov_mat = np.column_stack([factor_cov_df[name].to_numpy().astype(np.float64) for name in factor_names])
    return {
        "meta": meta,
        "factor_names": factor_names,
        "factor_cov": cov_mat,
        "factor_returns_df": factor_returns_df,
        "factor_cov_df": factor_cov_df,
        "specific_risk_df": specific_risk_df,
    }


def build_asset_covariance_matrix(
    instruments: Sequence[str],
    exposures_matrix: np.ndarray,
    factor_cov: np.ndarray,
    specific_var_map: Mapping[str, float],
    *,
    default_specific_var: float = 0.09,
) -> np.ndarray:
    """Reconstruct N x N asset covariance ``Sigma = X F X^T + Delta`` (guaranteed PSD)."""
    X = np.asarray(exposures_matrix, dtype=np.float64)
    F = np.asarray(factor_cov, dtype=np.float64)
    n = len(instruments)
    if X.shape != (n, F.shape[0]):
        raise ValueError(f"Exposures shape {X.shape} incompatible with instruments ({n}) and F ({F.shape})")
    delta = np.array([max(1e-6, float(specific_var_map.get(inst, default_specific_var))) for inst in instruments], dtype=np.float64)
    sigma = X @ F @ X.T + np.diag(delta)
    sigma = 0.5 * (sigma + sigma.T)
    return sigma
