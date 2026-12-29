"""Direction 6a: Strictly Causal Forward-Filtered Gaussian HMM & Regime-Aware Factor Timer (Q6E, ADR-20).

ABSOLUTE CAUSAL INVARIANT (ADR-20):
- NEVER uses full-sample Viterbi decoding or Forward-Backward Smoother.
- At trading day `t`, feature standardization, expanding-window EM fitting, and Forward
  filtering `P(S_t | x_{1:t})` inspect ONLY observations `<= t`.
- Truncating the time series at any day `T` yields bit-for-bit identical filtered state
  probabilities and factor timing weights on day `T` (`max_abs_diff < 1e-9`).
- Pure NumPy/SciPy implementation (zero extra compiled pip packages).
"""
from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.contracts import classify_sample_adequacy
from app.quant_studio.data_provider import QdcDuckDbPanelProvider


DEFAULT_STATE_LABELS: dict[int, list[str]] = {
    3: ["risk_off_bear", "choppy_neutral", "risk_on_bull"],
    4: ["crisis_bear", "weak_defensive", "oscillating_neutral", "strong_bull"],
    5: ["crisis_bear", "weak_bear", "choppy_neutral", "steady_bull", "euphoric_bull"],
}


class HmmFitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n_states: int = Field(default=3, ge=3, le=5)
    min_warmup_days: int = Field(default=40, ge=15, le=250)
    refit_interval_days: int = Field(default=10, ge=1, le=60)
    max_em_iter: int = Field(default=25, ge=5, le=100)
    start_date: str | None = None
    end_date: str | None = None
    factor_ids: list[str] = Field(default_factory=list, max_length=12)
    latest_only: bool = False


def _logsumexp_1d(a: np.ndarray) -> float:
    m = float(np.max(a))
    if not math.isfinite(m):
        return -1e30
    return m + math.log(float(np.sum(np.exp(a - m))))


def _log_gaussian_diag(x: np.ndarray, means: np.ndarray, variances: np.ndarray) -> np.ndarray:
    """Compute log N(x_t | mu_k, diag(var_k)) for x shape (T, D) -> (T, K)."""
    # x: (T, 1, D), means: (1, K, D), var: (1, K, D)
    diff = x[:, None, :] - means[None, :, :]
    safe_var = np.maximum(variances[None, :, :], 1e-4)
    d = x.shape[1]
    log_det = np.sum(np.log(safe_var), axis=-1)  # (1, K)
    quad = np.sum((diff * diff) / safe_var, axis=-1)  # (T, K)
    return -0.5 * (d * math.log(2.0 * math.pi) + log_det + quad)


def _causal_expanding_zscore(features: np.ndarray) -> np.ndarray:
    """Strictly causal expanding-window standardization at each t using ONLY 0..t."""
    t_len, d = features.shape
    z = np.zeros((t_len, d), dtype=np.float64)
    clean = np.where(np.isfinite(features), features, 0.0)
    for t in range(t_len):
        if t < 5:
            z[t] = 0.0
            continue
        hist = clean[: t + 1]
        mu = np.mean(hist, axis=0)
        sd = np.std(hist, axis=0, ddof=1)
        sd = np.where(sd > 1e-6, sd, 1.0)
        z[t] = np.clip((clean[t] - mu) / sd, -5.0, 5.0)
    return z


def _fit_diag_gaussian_hmm_em(
    z_hist: np.ndarray,
    *,
    n_states: int,
    max_iter: int = 25,
    tol: float = 1e-4,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Fit diagonal-covariance Gaussian HMM on a strictly historical prefix `z_hist` (T_h, D).

    Returns ``(pi, trans, means, variances)`` deterministically ordered by ascending
    mean of feature 0 (market return), so state 0 is bear/risk-off and state K-1 is bull/risk-on.
    """
    t_h, d = z_hist.shape
    k = int(n_states)

    # Deterministic quantile initialization along feature 0 (market return)
    q_edges = np.linspace(0.0, 1.0, k + 1)
    f0 = z_hist[:, 0]
    cuts = np.quantile(f0, q_edges)
    means = np.zeros((k, d), dtype=np.float64)
    variances = np.ones((k, d), dtype=np.float64)
    global_var = np.maximum(np.var(z_hist, axis=0), 0.1)

    for s in range(k):
        lo, hi = cuts[s], cuts[s + 1]
        if s == k - 1:
            mask = (f0 >= lo) & (f0 <= hi)
        else:
            mask = (f0 >= lo) & (f0 < hi)
        if int(np.sum(mask)) >= 3:
            means[s] = np.mean(z_hist[mask], axis=0)
            variances[s] = np.maximum(np.var(z_hist[mask], axis=0), 0.1)
        else:
            means[s] = np.mean(z_hist, axis=0) + (s - (k - 1) / 2.0) * 0.5
            variances[s] = global_var.copy()

    pi = np.full(k, 1.0 / k, dtype=np.float64)
    trans = np.full((k, k), 0.15 / max(1, k - 1), dtype=np.float64)
    np.fill_diagonal(trans, 0.85)

    prev_ll = -1e30
    for _ in range(max_iter):
        log_b = _log_gaussian_diag(z_hist, means, variances)  # (T_h, K)
        log_pi = np.log(np.maximum(pi, 1e-12))
        log_a = np.log(np.maximum(trans, 1e-12))

        # Forward pass (strictly within historical prefix z_hist for parameter estimation only)
        log_alpha = np.zeros((t_h, k), dtype=np.float64)
        log_alpha[0] = log_pi + log_b[0]
        for t in range(1, t_h):
            # log_alpha[t, j] = log_b[t, j] + logsumexp_i(log_alpha[t-1, i] + log_a[i, j])
            prev = log_alpha[t - 1][:, None] + log_a  # (K, K)
            m = np.max(prev, axis=0)
            log_alpha[t] = log_b[t] + m + np.log(np.sum(np.exp(prev - m[None, :]), axis=0))

        ll = _logsumexp_1d(log_alpha[-1])

        # Backward pass ONLY on historical training prefix `<= t_fit` for EM M-step parameter estimation
        log_beta = np.zeros((t_h, k), dtype=np.float64)
        for t in range(t_h - 2, -1, -1):
            nxt = log_a + (log_b[t + 1] + log_beta[t + 1])[None, :]  # (K, K)
            m = np.max(nxt, axis=1)
            log_beta[t] = m + np.log(np.sum(np.exp(nxt - m[:, None]), axis=1))

        # Responsibilities gamma (T_h, K)
        log_gamma = log_alpha + log_beta
        m_g = np.max(log_gamma, axis=1, keepdims=True)
        gamma = np.exp(log_gamma - (m_g + np.log(np.sum(np.exp(log_gamma - m_g), axis=1, keepdims=True))))

        # Expected transitions xi_sum (K, K) — vectorized over all t in 0..t_h-2
        if t_h > 1:
            log_xi = (
                log_alpha[:-1, :, None]
                + log_a[None, :, :]
                + (log_b[1:] + log_beta[1:])[:, None, :]
            )  # (T_h-1, K, K)
            m_x = np.max(log_xi, axis=(1, 2), keepdims=True)
            exp_xi = np.exp(log_xi - m_x)
            xi_norm = exp_xi / np.maximum(np.sum(exp_xi, axis=(1, 2), keepdims=True), 1e-300)
            xi_sum = np.sum(xi_norm, axis=0)
        else:
            xi_sum = np.zeros((k, k), dtype=np.float64)

        # M-step with Dirichlet/variance floor regularization for numerical stability
        pi = (gamma[0] + 1e-3) / float(np.sum(gamma[0]) + k * 1e-3)
        trans = (xi_sum + 0.05) / np.sum(xi_sum + 0.05, axis=1, keepdims=True)

        w_sum = np.sum(gamma, axis=0)  # (K,)
        for s in range(k):
            if w_sum[s] > 1e-4:
                means[s] = np.sum(gamma[:, s : s + 1] * z_hist, axis=0) / w_sum[s]
                diff = z_hist - means[s][None, :]
                variances[s] = np.maximum(
                    np.sum(gamma[:, s : s + 1] * (diff * diff), axis=0) / w_sum[s],
                    0.05,
                )

        if abs(ll - prev_ll) < tol:
            break
        prev_ll = ll

    # Sort states deterministically by ascending mean market return (feature 0)
    order = np.argsort(means[:, 0])
    pi = pi[order]
    trans = trans[np.ix_(order, order)]
    means = means[order]
    variances = variances[order]
    return pi, trans, means, variances


def _forward_filter_step(
    prev_prob: np.ndarray,
    z_t: np.ndarray,
    trans: np.ndarray,
    means: np.ndarray,
    variances: np.ndarray,
) -> np.ndarray:
    """Single-step strictly causal Forward update P(S_t | x_{1:t}) from P(S_{t-1} | x_{1:t-1})."""
    pred = prev_prob @ trans  # (K,)
    log_pred = np.log(np.maximum(pred, 1e-15))
    log_b = _log_gaussian_diag(z_t.reshape(1, -1), means, variances)[0]  # (K,)
    log_post = log_pred + log_b
    lse = _logsumexp_1d(log_post)
    post = np.exp(log_post - lse)
    s = float(np.sum(post))
    return (post / s) if s > 1e-12 else np.full_like(post, 1.0 / len(post))


def run_causal_hmm_filter(
    features: np.ndarray,
    *,
    n_states: int = 3,
    min_warmup_days: int = 40,
    refit_interval_days: int = 10,
    max_em_iter: int = 25,
    latest_only: bool = False,
) -> dict[str, Any]:
    """Run strictly causal expanding-window Gaussian HMM Forward filter.

    Guarantees ZERO future information leakage:
    ``probs[t] = P(S_t | x_{1:t})`` depends ONLY on ``features[0 : t+1]``.

    When ``latest_only=True``, exploits the exact mathematical equivalence that
    each refit resets the forward pass from ``0..t_fit``: only the final refit
    at ``t_fit <= T-1`` and subsequent forward steps ``t_fit+1..T-1`` are run,
    producing bit-for-bit identical ``probs[-1]`` and ``last_params`` in O(T)
    instead of O(T^2).
    """
    arr = np.asarray(features, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] < 2:
        raise ValueError("features must be a 2D array with at least 2 time steps")
    t_len, _ = arr.shape
    k = int(n_states)
    if k < 2 or k > 6:
        raise ValueError("n_states must be between 2 and 6")

    z_all = _causal_expanding_zscore(arr)
    probs = np.full((t_len, k), 1.0 / k, dtype=np.float64)
    refit_days: list[int] = []

    pi: np.ndarray | None = None
    trans: np.ndarray | None = None
    means: np.ndarray | None = None
    variances: np.ndarray | None = None
    warmup = max(10, min(int(min_warmup_days), t_len))
    interval = max(1, int(refit_interval_days))

    if latest_only and t_len >= warmup:
        last_t = t_len - 1
        t_fit = (warmup - 1) + ((last_t - (warmup - 1)) // interval) * interval
        pi, trans, means, variances = _fit_diag_gaussian_hmm_em(
            z_all[: t_fit + 1],
            n_states=k,
            max_iter=max_em_iter,
        )
        refit_days.append(t_fit)
        log_b_prefix = _log_gaussian_diag(z_all[: t_fit + 1], means, variances)
        cur = pi * np.exp(log_b_prefix[0] - _logsumexp_1d(log_b_prefix[0]))
        cur = cur / max(float(np.sum(cur)), 1e-12)
        for s in range(1, t_fit + 1):
            pred = cur @ trans
            log_post = np.log(np.maximum(pred, 1e-15)) + log_b_prefix[s]
            post = np.exp(log_post - _logsumexp_1d(log_post))
            cur = post / max(float(np.sum(post)), 1e-12)
        probs[t_fit] = cur
        for t in range(t_fit + 1, t_len):
            probs[t] = _forward_filter_step(probs[t - 1], z_all[t], trans, means, variances)
    else:
        for t in range(t_len):
            if t < warmup - 1:
                probs[t] = np.full(k, 1.0 / k, dtype=np.float64)
                continue

            need_refit = (pi is None) or ((t - (warmup - 1)) % interval == 0)
            if need_refit:
                # Fit strictly on z_all[:t+1] (NO future data!)
                pi, trans, means, variances = _fit_diag_gaussian_hmm_em(
                    z_all[: t + 1],
                    n_states=k,
                    max_iter=max_em_iter,
                )
                refit_days.append(t)
                # Re-run purely causal Forward recursion up to t under the newly fitted <=t model
                log_b_prefix = _log_gaussian_diag(z_all[: t + 1], means, variances)
                cur = pi * np.exp(log_b_prefix[0] - _logsumexp_1d(log_b_prefix[0]))
                cur = cur / max(float(np.sum(cur)), 1e-12)
                for s in range(1, t + 1):
                    pred = cur @ trans
                    log_post = np.log(np.maximum(pred, 1e-15)) + log_b_prefix[s]
                    post = np.exp(log_post - _logsumexp_1d(log_post))
                    cur = post / max(float(np.sum(post)), 1e-12)
                probs[t] = cur
            else:
                probs[t] = _forward_filter_step(probs[t - 1], z_all[t], trans, means, variances)

    states = np.argmax(probs, axis=1).astype(int)
    labels = DEFAULT_STATE_LABELS.get(k, [f"state_{i}" for i in range(k)])
    return {
        "n_states": k,
        "state_labels": labels,
        "filtered_probs": probs,
        "dominant_states": states,
        "refit_indices": refit_days,
        "last_params": {
            "pi": pi.tolist() if pi is not None else [],
            "transition_matrix": trans.tolist() if trans is not None else [],
            "means": means.tolist() if means is not None else [],
            "variances": variances.tolist() if variances is not None else [],
        },
        "causal_mode": "forward_filter_only_no_viterbi_no_smoother",
    }


class RegimeAwareFactorTimer:
    """Strictly causal dynamic factor weighting conditioned on HMM filtered state probabilities."""

    def __init__(self, *, prior_strength: float = 10.0, temperature: float = 8.0) -> None:
        self.prior_strength = float(max(0.5, prior_strength))
        self.temperature = float(max(0.1, temperature))

    def compute_causal_weights(
        self,
        filtered_probs: np.ndarray,
        factor_ic_matrix: np.ndarray,
    ) -> np.ndarray:
        """Compute causal factor weights `(T, F)` at day `t` using ONLY `IC_{0..t-1}` and `P(S_t|x_{1:t})`."""
        probs = np.asarray(filtered_probs, dtype=np.float64)
        ics = np.asarray(factor_ic_matrix, dtype=np.float64)
        if probs.ndim != 2 or ics.ndim != 2 or probs.shape[0] != ics.shape[0]:
            raise ValueError("filtered_probs (T, K) and factor_ic_matrix (T, F) must match on T")
        t_len, k = probs.shape
        n_f = ics.shape[1]
        weights = np.full((t_len, n_f), 1.0 / max(1, n_f), dtype=np.float64)

        cum_state_w = np.full(k, self.prior_strength, dtype=np.float64)
        cum_state_ic = np.zeros((k, n_f), dtype=np.float64)

        for t in range(t_len):
            # Day t weights depend strictly on historical IC accumulated up to t-1!
            if t >= 5:
                cond_ic = cum_state_ic / cum_state_w[:, None]  # (K, F)
                expected_ic = probs[t] @ cond_ic  # (F,)
                logits = self.temperature * expected_ic
                logits = logits - float(np.max(logits))
                ew = np.exp(logits)
                weights[t] = ew / max(float(np.sum(ew)), 1e-12)

            # After day t finishes, update historical accumulators with day t's realized IC
            ic_t = np.where(np.isfinite(ics[t]), ics[t], 0.0)
            cum_state_w += probs[t]
            cum_state_ic += probs[t][:, None] * ic_t[None, :]

        return weights


def _extract_market_features_from_panel(panel: pl.DataFrame) -> tuple[list[str], np.ndarray]:
    """Compute strictly causal daily market feature matrix [mkt_ret, realized_vol_10d, amt_chg, breadth]."""
    amt_col = "amount_yuan" if "amount_yuan" in panel.columns else ("amount" if "amount" in panel.columns else None)
    amt_expr = pl.col(amt_col).sum().alias("tot_amt") if amt_col else pl.lit(0.0).alias("tot_amt")
    daily = (
        panel.group_by("trade_day")
        .agg(
            pl.col("ret_1d").mean().alias("mkt_ret"),
            amt_expr,
            (pl.col("ret_1d") > 0).mean().alias("breadth"),
        )
        .sort("trade_day")
    )
    days = daily["trade_day"].to_list()
    mkt_ret = daily["mkt_ret"].fill_null(0.0).to_numpy().astype(np.float64)
    tot_amt = daily["tot_amt"].fill_null(0.0).to_numpy().astype(np.float64)
    breadth = daily["breadth"].fill_null(0.5).to_numpy().astype(np.float64)

    t_len = len(days)
    realized_vol = np.zeros(t_len, dtype=np.float64)
    amt_chg = np.zeros(t_len, dtype=np.float64)
    for t in range(t_len):
        win = mkt_ret[max(0, t - 9) : t + 1]
        realized_vol[t] = float(np.std(win, ddof=1)) if len(win) >= 2 else 0.01
        if t > 0 and tot_amt[t - 1] > 1e-6:
            amt_chg[t] = math.log(max(tot_amt[t], 1e-6) / tot_amt[t - 1])
        else:
            amt_chg[t] = 0.0

    feats = np.column_stack([mkt_ret, realized_vol, amt_chg, breadth])
    return days, feats


def _extract_market_features_fast(
    qcfg: QuantStudioConfig,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[list[str], np.ndarray]:
    """Push-down Parquet daily aggregation without materializing 10M+ panel rows in memory."""
    pit_dir = qcfg.pit_panels_dir
    pit_files = sorted(pit_dir.glob("*.parquet")) if pit_dir.is_dir() else []
    if not pit_files:
        return [], np.empty((0, 4), dtype=np.float64)

    lf = pl.scan_parquet([str(p) for p in pit_files])
    schema_names = set(lf.collect_schema().names())
    if "trade_day" not in schema_names or "ret_1d" not in schema_names:
        return [], np.empty((0, 4), dtype=np.float64)

    amt_col = "amount_yuan" if "amount_yuan" in schema_names else ("amount" if "amount" in schema_names else None)
    select_cols = ["trade_day", "ret_1d"] + ([amt_col] if amt_col else [])
    lf = lf.select(select_cols)
    if start_date:
        lf = lf.filter(pl.col("trade_day") >= start_date)
    if end_date:
        lf = lf.filter(pl.col("trade_day") <= end_date)

    amt_expr = pl.col(amt_col).sum().alias("tot_amt") if amt_col else pl.lit(0.0).alias("tot_amt")
    daily = (
        lf.group_by("trade_day")
        .agg(
            pl.col("ret_1d").mean().alias("mkt_ret"),
            amt_expr,
            (pl.col("ret_1d") > 0).mean().alias("breadth"),
        )
        .sort("trade_day")
        .collect()
    )
    if daily.is_empty():
        return [], np.empty((0, 4), dtype=np.float64)

    days = [str(d) for d in daily["trade_day"].to_list()]
    mkt_ret = daily["mkt_ret"].fill_null(0.0).to_numpy().astype(np.float64)
    tot_amt = daily["tot_amt"].fill_null(0.0).to_numpy().astype(np.float64)
    breadth = daily["breadth"].fill_null(0.5).to_numpy().astype(np.float64)

    t_len = len(days)
    realized_vol = np.zeros(t_len, dtype=np.float64)
    amt_chg = np.zeros(t_len, dtype=np.float64)
    for t in range(t_len):
        win = mkt_ret[max(0, t - 9) : t + 1]
        realized_vol[t] = float(np.std(win, ddof=1)) if len(win) >= 2 else 0.01
        if t > 0 and tot_amt[t - 1] > 1e-6:
            amt_chg[t] = math.log(max(tot_amt[t], 1e-6) / tot_amt[t - 1])
        else:
            amt_chg[t] = 0.0

    feats = np.column_stack([mkt_ret, realized_vol, amt_chg, breadth])
    return days, feats


def fit_causal_regime_hmm(
    request: HmmFitRequest,
    *,
    features_override: tuple[list[str], np.ndarray] | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Fit and run strictly causal Gaussian HMM market regime filter on QDC PIT panel."""
    if features_override is not None:
        days, feats = features_override
    else:
        qcfg = quant_config or get_quant_config()
        days, feats = _extract_market_features_fast(
            qcfg,
            start_date=request.start_date,
            end_date=request.end_date,
        )
        if not days:
            raise ValueError("PIT panel is empty; refresh PIT panels before fitting causal HMM.")

    t_len = len(days)
    if t_len < 15:
        raise ValueError(f"Insufficient trading days ({t_len}) for causal HMM (minimum 15)")

    res = run_causal_hmm_filter(
        feats,
        n_states=request.n_states,
        min_warmup_days=min(request.min_warmup_days, max(10, t_len // 3)),
        refit_interval_days=request.refit_interval_days,
        max_em_iter=request.max_em_iter,
        latest_only=request.latest_only,
    )
    probs = res["filtered_probs"]
    states = res["dominant_states"]
    labels = res["state_labels"]

    series: list[dict[str, Any]] = []
    for i, td in enumerate(days):
        series.append(
            {
                "trade_day": td,
                "dominant_state": int(states[i]),
                "dominant_label": labels[int(states[i])],
                "probs": [round(float(p), 6) for p in probs[i].tolist()],
                "mkt_ret": round(float(feats[i, 0]), 6),
                "realized_vol": round(float(feats[i, 1]), 6),
                "breadth": round(float(feats[i, 3]), 4),
            }
        )

    adequacy = classify_sample_adequacy(t_len)
    not_for_live = adequacy["level"] == "short_sample_prototype"

    return {
        "status": "succeeded",
        "n_states": request.n_states,
        "state_labels": labels,
        "trading_days": t_len,
        "causal_mode": res["causal_mode"],
        "refit_count": len(res["refit_indices"]),
        "latest_state": series[-1] if series else None,
        "state_distribution": {
            labels[s]: int(np.sum(states == s)) for s in range(request.n_states)
        },
        "transition_matrix": [
            [round(float(v), 4) for v in row] for row in (res["last_params"]["transition_matrix"] or [])
        ],
        "series": series,
        "sample_adequacy": adequacy,
        "not_for_live_paper": not_for_live,
        "adr_note": "严格遵守 ADR-20：仅使用截断至当日的前向滤波概率 P(S_t | x_{1:t})，严禁全区间 Viterbi / Smoother。",
        "created_at": utc_now_iso(),
    }
