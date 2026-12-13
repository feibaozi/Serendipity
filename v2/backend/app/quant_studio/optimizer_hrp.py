"""Risk Parity (ERC) & Lopez de Prado Hierarchical Risk Parity (HRP) optimizers (Package Q3A).

HRP pipeline:
1. Convert covariance matrix Sigma -> correlation matrix rho -> distance matrix d_ij = sqrt(0.5 * (1 - rho_ij))
2. Hierarchical agglomerative clustering via ``scipy.cluster.hierarchy.linkage``
3. Quasi-diagonalization via ``leaves_list``
4. Recursive bisection assigning inverse-variance cluster weights
"""
from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.optimize import minimize
from scipy.spatial.distance import squareform


def _ensure_psd_cov(cov: np.ndarray) -> np.ndarray:
    sigma = np.asarray(cov, dtype=np.float64)
    sigma = 0.5 * (sigma + sigma.T)
    eigvals, eigvecs = np.linalg.eigh(sigma)
    eigvals = np.maximum(eigvals, 1e-8)
    psd = (eigvecs * eigvals[None, :]) @ eigvecs.T
    return 0.5 * (psd + psd.T)


def _cluster_variance(cov: np.ndarray, indices: list[int]) -> float:
    """Inverse-variance portfolio variance within a cluster."""
    sub = cov[np.ix_(indices, indices)]
    diag = np.maximum(np.diag(sub), 1e-10)
    ivp = 1.0 / diag
    ivp = ivp / np.sum(ivp)
    return float(ivp @ sub @ ivp)


def solve_hrp(
    *,
    instruments: Sequence[str],
    cov: np.ndarray,
    linkage_method: str = "single",
    target_gross: float = 1.0,
) -> dict[str, Any]:
    """Compute Hierarchical Risk Parity (HRP) weights."""
    n = len(instruments)
    if n == 0:
        return {"weights": {}, "ordered_instruments": [], "portfolio_vol": 0.0}
    if n == 1:
        v = float(max(0.0, cov[0, 0]))
        return {
            "weights": {instruments[0]: round(float(target_gross), 8)},
            "ordered_instruments": [instruments[0]],
            "portfolio_vol": round(math.sqrt(v) * target_gross, 6),
        }

    sigma = _ensure_psd_cov(cov)
    stds = np.sqrt(np.maximum(np.diag(sigma), 1e-10))
    corr = sigma / np.outer(stds, stds)
    corr = np.clip(corr, -1.0, 1.0)
    np.fill_diagonal(corr, 1.0)

    # Correlation distance matrix
    dist = np.sqrt(np.maximum(0.0, 0.5 * (1.0 - corr)))
    np.fill_diagonal(dist, 0.0)
    condensed = squareform(dist, checks=False)
    link = linkage(condensed, method=linkage_method)
    sort_ix = leaves_list(link).tolist()

    # Recursive bisection
    w = np.ones(n, dtype=np.float64)
    clusters: list[list[int]] = [sort_ix]
    while clusters:
        next_clusters: list[list[int]] = []
        for cluster in clusters:
            if len(cluster) <= 1:
                continue
            mid = len(cluster) // 2
            left = cluster[:mid]
            right = cluster[mid:]
            v_left = _cluster_variance(sigma, left)
            v_right = _cluster_variance(sigma, right)
            denom = v_left + v_right
            alpha = 1.0 - (v_left / denom) if denom > 1e-12 else 0.5
            w[left] *= alpha
            w[right] *= 1.0 - alpha
            if len(left) > 1:
                next_clusters.append(left)
            if len(right) > 1:
                next_clusters.append(right)
        clusters = next_clusters

    w_sum = float(np.sum(w))
    if w_sum > 1e-12:
        w = w * (float(target_gross) / w_sum)

    port_var = float(w @ sigma @ w)
    return {
        "method": "hrp",
        "linkage_method": linkage_method,
        "weights": {instruments[i]: round(float(w[i]), 8) for i in range(n)},
        "ordered_instruments": [instruments[i] for i in sort_ix],
        "gross_weight": round(float(np.sum(w)), 8),
        "portfolio_vol": round(math.sqrt(max(0.0, port_var)), 6),
    }


def solve_risk_parity(
    *,
    instruments: Sequence[str],
    cov: np.ndarray,
    target_gross: float = 1.0,
) -> dict[str, Any]:
    """Compute Equal Risk Contribution (ERC / Risk Parity) weights via convex log-barrier."""
    n = len(instruments)
    if n == 0:
        return {"weights": {}, "risk_contributions": {}, "portfolio_vol": 0.0}
    if n == 1:
        v = float(max(0.0, cov[0, 0]))
        return {
            "method": "risk_parity",
            "weights": {instruments[0]: round(float(target_gross), 8)},
            "risk_contributions": {instruments[0]: 1.0},
            "gross_weight": round(float(target_gross), 8),
            "portfolio_vol": round(math.sqrt(v) * target_gross, 6),
        }

    sigma = _ensure_psd_cov(cov)
    # Spinu (2013) unconstrained convex formulation: min 0.5 * y^T Sigma y - (1/n) * sum(log(y_i))
    inv_vol = 1.0 / np.sqrt(np.maximum(np.diag(sigma), 1e-10))
    y0 = inv_vol / np.sum(inv_vol)

    def _obj(y: np.ndarray) -> float:
        return 0.5 * float(y @ sigma @ y) - (1.0 / n) * float(np.sum(np.log(np.maximum(y, 1e-12))))

    def _grad(y: np.ndarray) -> np.ndarray:
        return (sigma @ y) - (1.0 / n) / np.maximum(y, 1e-12)

    res = minimize(
        _obj,
        y0,
        jac=_grad,
        method="L-BFGS-B",
        bounds=[(1e-8, None)] * n,
        options={"ftol": 1e-14, "gtol": 1e-10, "maxiter": 500},
    )
    y_opt = np.maximum(res.x, 1e-12)
    w = y_opt * (float(target_gross) / float(np.sum(y_opt)))

    port_var = max(1e-12, float(w @ sigma @ w))
    mrc = sigma @ w
    rc_pct = (w * mrc) / port_var

    return {
        "method": "risk_parity",
        "weights": {instruments[i]: round(float(w[i]), 8) for i in range(n)},
        "risk_contributions": {instruments[i]: round(float(rc_pct[i]), 6) for i in range(n)},
        "gross_weight": round(float(np.sum(w)), 8),
        "portfolio_vol": round(math.sqrt(port_var), 6),
    }
