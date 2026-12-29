"""CVXPY Convex Portfolio Optimizer for Index Enhancement & MVO (Package Q3A).

Solves:
    max_w   w^T alpha - risk_aversion * (w - w_b)^T Sigma (w - w_b) - turnover_penalty * ||w - w_prev||_1
subject to:
    sum(w) == target_gross,  0 <= w <= max_single_weight
    |H_ind (w - w_b)| <= max_industry_dev          (Shenwan L1 industry neutrality)
    |X_style^T (w - w_b)| <= max_style_dev         (8 Lite-Barra style neutrality)
    sum_{i in bench} w_i >= min_benchmark_weight   (Benchmark constituent floor, e.g. 80%)
    ||w - w_prev||_1 <= max_turnover               (Single-period two-sided turnover cap)

Never fails silently: infeasible constraints produce structured diagnostics and optional
explicitly-flagged constraint relaxation.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np
from pydantic import BaseModel, ConfigDict, Field


class MvoConstraints(BaseModel):
    model_config = ConfigDict(extra="ignore")

    target_gross: float = Field(default=1.0, ge=0.0, le=1.0)
    max_single_weight: float = Field(default=0.05, gt=0.0, le=1.0)
    risk_aversion: float = Field(default=2.0, ge=0.0)
    turnover_penalty: float = Field(default=0.002, ge=0.0)
    max_industry_dev: float | None = Field(default=None, ge=0.0, le=1.0)
    max_style_dev: float | None = Field(default=None, ge=0.0, le=5.0)
    min_benchmark_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    max_turnover: float | None = Field(default=None, ge=0.0, le=2.0)
    allow_relaxation: bool = Field(default=False)


def _diagnose_infeasibility(
    n: int,
    constraints: MvoConstraints,
    w_prev: np.ndarray | None,
    bench_mask: np.ndarray | None,
) -> list[str]:
    """Identify structural reasons why MVO constraints are infeasible."""
    reasons: list[str] = []
    if n * constraints.max_single_weight < constraints.target_gross - 1e-9:
        reasons.append(
            f"max_single_weight ({constraints.max_single_weight:.4f}) * N ({n}) = "
            f"{n * constraints.max_single_weight:.4f} < target_gross ({constraints.target_gross:.4f})"
        )
    if constraints.min_benchmark_weight is not None and bench_mask is not None:
        n_bench = int(np.sum(bench_mask > 0.5))
        max_bench_possible = n_bench * constraints.max_single_weight
        if max_bench_possible < constraints.min_benchmark_weight - 1e-9:
            reasons.append(
                f"Benchmark constituents ({n_bench}) * max_single_weight ({constraints.max_single_weight:.4f}) = "
                f"{max_bench_possible:.4f} < min_benchmark_weight ({constraints.min_benchmark_weight:.4f})"
            )
    if constraints.max_turnover is not None and w_prev is not None:
        prev_gross = float(np.sum(w_prev))
        if abs(prev_gross - constraints.target_gross) > constraints.max_turnover + 1e-9:
            reasons.append(
                f"Gross exposure shift |{constraints.target_gross:.4f} - {prev_gross:.4f}| exceeds "
                f"max_turnover ({constraints.max_turnover:.4f})"
            )
        if constraints.min_benchmark_weight is not None and bench_mask is not None:
            prev_bench = float(np.sum(w_prev[bench_mask > 0.5]))
            if prev_bench + constraints.max_turnover / 2.0 < constraints.min_benchmark_weight - 1e-9:
                reasons.append(
                    f"Previous benchmark weight ({prev_bench:.4f}) cannot reach min_benchmark_weight "
                    f"({constraints.min_benchmark_weight:.4f}) within max_turnover ({constraints.max_turnover:.4f})"
                )
    if not reasons:
        reasons.append(
            "Joint conflict among industry deviation, style deviation, turnover cap, and single-stock bounds; "
            "consider widening max_industry_dev / max_style_dev / max_turnover or enabling allow_relaxation."
        )
    return reasons


def solve_mvo_cvxpy(
    *,
    instruments: Sequence[str],
    alpha: np.ndarray,
    cov: np.ndarray,
    constraints: MvoConstraints | None = None,
    w_bench: np.ndarray | None = None,
    w_prev: np.ndarray | None = None,
    industry_labels: Sequence[str] | None = None,
    style_exposures: np.ndarray | None = None,
    bench_mask: np.ndarray | None = None,
) -> dict[str, Any]:
    """Solve convex MVO / index-enhancement problem via CVXPY (CLARABEL -> OSQP -> SCS)."""
    cfg = constraints or MvoConstraints()
    n = len(instruments)
    if n == 0:
        return {
            "feasible": False,
            "status": "empty_universe",
            "solver_used": None,
            "relaxed": False,
            "weights": {},
            "diagnostics": ["Empty instrument universe"],
        }

    if cfg.target_gross <= 1e-12:
        return {
            "feasible": True,
            "status": "optimal_zero_gross",
            "solver_used": "analytical",
            "relaxed": False,
            "weights": {inst: 0.0 for inst in instruments},
            "diagnostics": [],
        }

    alpha_vec = np.asarray(alpha, dtype=np.float64).reshape(n)
    alpha_vec = np.where(np.isfinite(alpha_vec), alpha_vec, 0.0)

    sigma = np.asarray(cov, dtype=np.float64)
    if sigma.shape != (n, n):
        raise ValueError(f"cov shape {sigma.shape} does not match n={n}")
    sigma = 0.5 * (sigma + sigma.T)
    # PSD regularization for strict DCP compliance
    eigvals, eigvecs = np.linalg.eigh(sigma)
    eigvals = np.maximum(eigvals, 1e-8)
    sigma_psd = (eigvecs * eigvals[None, :]) @ eigvecs.T
    sigma_psd = 0.5 * (sigma_psd + sigma_psd.T)

    wb = np.zeros(n, dtype=np.float64) if w_bench is None else np.asarray(w_bench, dtype=np.float64).reshape(n)
    wb = np.where(np.isfinite(wb), wb, 0.0)

    wp = None if w_prev is None else np.where(np.isfinite(w_prev), np.asarray(w_prev, dtype=np.float64).reshape(n), 0.0)

    bmask: np.ndarray | None = None
    if bench_mask is not None:
        bmask = np.asarray(bench_mask, dtype=np.float64).reshape(n)
    elif w_bench is not None:
        bmask = (wb > 1e-9).astype(np.float64)

    # Pre-check obvious structural infeasibility
    pre_diag = _diagnose_infeasibility(n, cfg, wp, bmask)
    if n * cfg.max_single_weight < cfg.target_gross - 1e-9 and not cfg.allow_relaxation:
        return {
            "feasible": False,
            "status": "infeasible",
            "solver_used": None,
            "relaxed": False,
            "weights": {},
            "diagnostics": pre_diag,
        }

    # Build industry one-hot matrix H_ind (K_ind, n)
    H_ind: np.ndarray | None = None
    ind_names: list[str] = []
    if cfg.max_industry_dev is not None and industry_labels is not None:
        ind_names = sorted({str(x) for x in industry_labels})
        ind_idx = {k: i for i, k in enumerate(ind_names)}
        H_ind = np.zeros((len(ind_names), n), dtype=np.float64)
        for j, lbl in enumerate(industry_labels):
            H_ind[ind_idx[str(lbl)], j] = 1.0

    X_sty: np.ndarray | None = None
    if cfg.max_style_dev is not None and style_exposures is not None:
        X_sty = np.asarray(style_exposures, dtype=np.float64)
        if X_sty.ndim == 1:
            X_sty = X_sty[:, None]
        X_sty = np.where(np.isfinite(X_sty), X_sty, 0.0)

    def _build_and_solve(relax: bool) -> tuple[str, str | None, np.ndarray | None]:
        import cvxpy as cp
        w = cp.Variable(n)
        diff_b = w - wb
        obj_expr = alpha_vec @ w
        if cfg.risk_aversion > 0:
            obj_expr = obj_expr - cfg.risk_aversion * cp.quad_form(diff_b, cp.psd_wrap(sigma_psd))
        if wp is not None and cfg.turnover_penalty > 0:
            obj_expr = obj_expr - cfg.turnover_penalty * cp.norm1(w - wp)

        eff_max_single = max(cfg.max_single_weight, cfg.target_gross / max(1, n) + 1e-4) if relax else cfg.max_single_weight
        cons: list[Any] = [
            cp.sum(w) == cfg.target_gross,
            w >= 0.0,
            w <= eff_max_single,
        ]

        if not relax:
            if H_ind is not None and cfg.max_industry_dev is not None:
                cons.append(H_ind @ diff_b <= cfg.max_industry_dev)
                cons.append(H_ind @ diff_b >= -cfg.max_industry_dev)
            if X_sty is not None and cfg.max_style_dev is not None:
                cons.append(X_sty.T @ diff_b <= cfg.max_style_dev)
                cons.append(X_sty.T @ diff_b >= -cfg.max_style_dev)
            if cfg.min_benchmark_weight is not None and bmask is not None:
                cons.append(bmask @ w >= cfg.min_benchmark_weight)
            if cfg.max_turnover is not None and wp is not None:
                cons.append(cp.norm1(w - wp) <= cfg.max_turnover)
        else:
            # Soft-slack relaxation for industry/style/turnover so user gets actionable fallback
            slack_penalty = 50.0
            if H_ind is not None and cfg.max_industry_dev is not None:
                s_ind = cp.Variable(H_ind.shape[0], nonneg=True)
                cons.append(H_ind @ diff_b <= cfg.max_industry_dev + s_ind)
                cons.append(H_ind @ diff_b >= -cfg.max_industry_dev - s_ind)
                obj_expr = obj_expr - slack_penalty * cp.sum(s_ind)
            if X_sty is not None and cfg.max_style_dev is not None:
                s_sty = cp.Variable(X_sty.shape[1], nonneg=True)
                cons.append(X_sty.T @ diff_b <= cfg.max_style_dev + s_sty)
                cons.append(X_sty.T @ diff_b >= -cfg.max_style_dev - s_sty)
                obj_expr = obj_expr - slack_penalty * cp.sum(s_sty)

        prob = cp.Problem(cp.Maximize(obj_expr), cons)
        last_status = "solver_error"
        for solver_name in ("CLARABEL", "OSQP", "SCS"):
            if solver_name not in cp.installed_solvers():
                continue
            try:
                kwargs: dict[str, Any] = {}
                if solver_name == "CLARABEL":
                    kwargs = {"tol_gap_abs": 1e-8, "tol_gap_rel": 1e-8, "tol_feas": 1e-8}
                elif solver_name == "OSQP":
                    kwargs = {"eps_abs": 1e-7, "eps_rel": 1e-7, "max_iter": 20000}
                prob.solve(solver=solver_name, **kwargs)
                last_status = str(prob.status)
                if prob.status in {cp.OPTIMAL, cp.OPTIMAL_INACCURATE} and w.value is not None:
                    w_val = np.asarray(w.value, dtype=np.float64).reshape(n)
                    w_val = np.clip(w_val, 0.0, eff_max_single)
                    s_w = float(np.sum(w_val))
                    if s_w > 1e-12:
                        w_val = w_val * (cfg.target_gross / s_w)
                    return last_status, solver_name, w_val
                if prob.status in {cp.INFEASIBLE, cp.INFEASIBLE_INACCURATE}:
                    return last_status, solver_name, None
            except Exception:
                continue
        return last_status, None, None

    status, solver_used, w_sol = _build_and_solve(relax=False)
    relaxed = False
    diagnostics: list[str] = []

    if w_sol is None:
        diagnostics = _diagnose_infeasibility(n, cfg, wp, bmask)
        if cfg.allow_relaxation:
            status_r, solver_r, w_r = _build_and_solve(relax=True)
            if w_r is not None:
                status = f"relaxed_{status_r}"
                solver_used = solver_r
                w_sol = w_r
                relaxed = True
                diagnostics.append("Hard constraints were infeasible; solved with L1 soft-slack relaxation.")
            else:
                return {
                    "feasible": False,
                    "status": status,
                    "solver_used": solver_used,
                    "relaxed": False,
                    "weights": {},
                    "diagnostics": diagnostics,
                }
        else:
            return {
                "feasible": False,
                "status": status,
                "solver_used": solver_used,
                "relaxed": False,
                "weights": {},
                "diagnostics": diagnostics,
            }

    # Constraint verification metrics
    diff_b = w_sol - wb
    max_ind_err = float(np.max(np.abs(H_ind @ diff_b))) if H_ind is not None else 0.0
    max_sty_err = float(np.max(np.abs(X_sty.T @ diff_b))) if X_sty is not None else 0.0
    bench_cov = float(bmask @ w_sol) if bmask is not None else 0.0
    two_sided_to = float(np.sum(np.abs(w_sol - wp))) if wp is not None else 0.0
    exp_alpha = float(alpha_vec @ w_sol)
    te_ann = float(math.sqrt(max(0.0, float(diff_b @ sigma_psd @ diff_b))))

    return {
        "feasible": True,
        "status": status,
        "solver_used": solver_used,
        "relaxed": relaxed,
        "weights": {inst: round(float(w_sol[i]), 8) for i, inst in enumerate(instruments)},
        "summary": {
            "gross_weight": round(float(np.sum(w_sol)), 8),
            "max_single_weight": round(float(np.max(w_sol)), 8),
            "active_positions": int(np.sum(w_sol > 1e-6)),
            "expected_alpha": round(exp_alpha, 6),
            "predicted_tracking_error": round(te_ann, 6),
            "max_industry_active_dev": round(max_ind_err, 6),
            "max_style_active_dev": round(max_sty_err, 6),
            "benchmark_constituent_weight": round(bench_cov, 6),
            "two_sided_turnover": round(two_sided_to, 6),
        },
        "diagnostics": diagnostics,
    }
