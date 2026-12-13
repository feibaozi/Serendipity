"""Black-Litterman Subjective-Objective Fusion Optimizer (Package Q3A).

Strictly adheres to ADR-05:
- Subjective views (Serendipity confirmed domain/board/frozen-news directions or manual
  absolute/relative views) flow ONLY into quant posterior returns & portfolio weights.
- Never mutates or writes back to subjective ``stock_fact_rule_v3`` scores.
- Every view ``(P, Q, Omega)`` is explicitly audited in ``audit_trail``.
"""
from __future__ import annotations

import math
from typing import Any, Literal, Mapping, Sequence

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.config import utc_now_iso
from app.quant_studio.optimizer_cvxpy import MvoConstraints, solve_mvo_cvxpy


class BlViewSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    view_id: str = Field(default="view_1")
    source: Literal["manual", "serendipity_domain", "serendipity_board", "serendipity_news"] = Field(
        default="manual"
    )
    view_type: Literal["absolute", "relative"] = Field(default="absolute")
    long_instruments: list[str] = Field(..., min_length=1)
    short_instruments: list[str] = Field(default_factory=list)
    expected_return: float = Field(..., description="Annualized expected return (absolute or spread)")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    explicit_omega: float | None = Field(default=None, gt=0.0)
    rationale: str = Field(default="")


def solve_black_litterman(
    *,
    instruments: Sequence[str],
    cov: np.ndarray,
    market_weights: np.ndarray | None = None,
    prior_returns: np.ndarray | None = None,
    views: Sequence[BlViewSpec] = (),
    risk_aversion: float = 2.5,
    tau: float = 0.05,
    constraints: MvoConstraints | None = None,
    industry_labels: Sequence[str] | None = None,
    style_exposures: np.ndarray | None = None,
    w_prev: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute Black-Litterman posterior returns, covariance, optimal weights & view audit trail."""
    n = len(instruments)
    if n == 0:
        raise ValueError("Empty instrument list for Black-Litterman")

    sigma = np.asarray(cov, dtype=np.float64)
    if sigma.shape != (n, n):
        raise ValueError(f"cov shape {sigma.shape} does not match n={n}")
    sigma = 0.5 * (sigma + sigma.T)
    eigvals, eigvecs = np.linalg.eigh(sigma)
    eigvals = np.maximum(eigvals, 1e-8)
    sigma = (eigvecs * eigvals[None, :]) @ eigvecs.T
    sigma = 0.5 * (sigma + sigma.T)

    # Prior expected returns: explicit multi-factor prior OR equilibrium Pi = delta * Sigma * w_mkt
    if market_weights is not None:
        w_mkt = np.asarray(market_weights, dtype=np.float64).reshape(n)
        w_mkt = np.maximum(0.0, np.where(np.isfinite(w_mkt), w_mkt, 0.0))
        s_m = float(np.sum(w_mkt))
        w_mkt = (w_mkt / s_m) if s_m > 1e-12 else np.full(n, 1.0 / n)
    else:
        w_mkt = np.full(n, 1.0 / n, dtype=np.float64)

    if prior_returns is not None:
        pi = np.asarray(prior_returns, dtype=np.float64).reshape(n)
        pi = np.where(np.isfinite(pi), pi, 0.0)
        prior_mode = "custom_alpha_prior"
    else:
        pi = float(risk_aversion) * (sigma @ w_mkt)
        prior_mode = "market_equilibrium"

    inst_idx = {inst: i for i, inst in enumerate(instruments)}
    tau_sigma = max(1e-6, float(tau)) * sigma

    # Encode views into (P, Q, Omega)
    p_rows: list[np.ndarray] = []
    q_vals: list[float] = []
    omega_diag: list[float] = []
    audit_views: list[dict[str, Any]] = []

    for v in views:
        long_ix = [inst_idx[x] for x in v.long_instruments if x in inst_idx]
        short_ix = [inst_idx[x] for x in v.short_instruments if x in inst_idx]
        if not long_ix:
            continue
        p_vec = np.zeros(n, dtype=np.float64)
        for ix in long_ix:
            p_vec[ix] += 1.0 / len(long_ix)
        if v.view_type == "relative" and short_ix:
            for ix in short_ix:
                p_vec[ix] -= 1.0 / len(short_ix)

        # Idzorek confidence -> Omega scaling:
        # confidence -> 0 => omega -> +inf (prior recovery)
        # confidence -> 1 => omega -> tiny (strong tilt to view)
        view_var = max(1e-8, float(p_vec @ tau_sigma @ p_vec))
        if v.explicit_omega is not None:
            om = float(v.explicit_omega)
        elif v.confidence <= 1e-6:
            om = 1e12
        else:
            c = min(0.9999, max(1e-6, float(v.confidence)))
            om = view_var * ((1.0 - c) / c)

        p_rows.append(p_vec)
        q_vals.append(float(v.expected_return))
        omega_diag.append(om)
        audit_views.append(
            {
                "view_id": v.view_id,
                "source": v.source,
                "view_type": v.view_type,
                "long_instruments": [instruments[ix] for ix in long_ix],
                "short_instruments": [instruments[ix] for ix in short_ix],
                "expected_return": round(float(v.expected_return), 6),
                "confidence": round(float(v.confidence), 4),
                "omega": float(om),
                "rationale": v.rationale,
            }
        )

    if p_rows:
        P = np.vstack(p_rows)  # (K, N)
        Q = np.asarray(q_vals, dtype=np.float64)
        omega_inv = np.diag([1.0 / max(1e-12, om) for om in omega_diag])
        tau_sigma_inv = np.linalg.inv(tau_sigma)
        mid_inv = np.linalg.inv(tau_sigma_inv + P.T @ omega_inv @ P)
        mu_bl = mid_inv @ (tau_sigma_inv @ pi + P.T @ omega_inv @ Q)
        sigma_bl = sigma + mid_inv
        sigma_bl = 0.5 * (sigma_bl + sigma_bl.T)
    else:
        mu_bl = pi.copy()
        sigma_bl = sigma.copy()

    # Optimize portfolio weights using posterior (mu_bl, sigma_bl) via CVXPY MVO
    mvo_cfg = constraints or MvoConstraints(
        target_gross=1.0,
        max_single_weight=max(0.20, 1.0 / max(1, n)),
        risk_aversion=risk_aversion,
        turnover_penalty=0.0,
    )
    opt_res = solve_mvo_cvxpy(
        instruments=instruments,
        alpha=mu_bl,
        cov=sigma_bl,
        constraints=mvo_cfg,
        w_bench=w_mkt if mvo_cfg.max_industry_dev is not None or mvo_cfg.max_style_dev is not None else None,
        w_prev=w_prev,
        industry_labels=industry_labels,
        style_exposures=style_exposures,
    )

    # View sensitivity: posterior minus prior per asset
    delta_mu = mu_bl - pi
    return {
        "prior_mode": prior_mode,
        "risk_aversion": risk_aversion,
        "tau": tau,
        "prior_returns": {instruments[i]: round(float(pi[i]), 6) for i in range(n)},
        "posterior_returns": {instruments[i]: round(float(mu_bl[i]), 6) for i in range(n)},
        "return_tilt": {instruments[i]: round(float(delta_mu[i]), 6) for i in range(n)},
        "optimization": opt_res,
        "weights": opt_res.get("weights", {}),
        "audit_trail": {
            "adr_05_direction": "subjective_to_quant_only_no_writeback",
            "generated_at": utc_now_iso(),
            "view_count": len(audit_views),
            "views": audit_views,
        },
    }
