"""Four-gate pre-registration Factor Auditor with Truncation-Perturbation Lookahead Detection (ADR-18).

Gates:
1. Truncation-Perturbation Lookahead Gate: selects 3 historical cutoff dates ``T_1, T_2, T_3``,
   recomputes the factor strictly on data ``<= T_k``, and compares the ``T_k`` cross-section
   against the full-range computation. Any ``max_abs_diff > 1e-9`` or finite-mask mismatch
   triggers a hard red card (``lookahead_passed=False``, ``audit_status='blocked'``).
2. Distribution & Coverage Health: coverage rate, null rate, zero ratio, constant-day ratio,
   skewness, excess kurtosis, quantiles.
3. Redundancy / Correlation Gate: mean cross-sectional Spearman rank correlation against
   existing ``validated`` factors & cached Lite-Barra style benchmarks (warns if ``|corr| >= 0.85``).
4. Compute & Resource Latency Profile.
"""
from __future__ import annotations

import random
from time import perf_counter
from typing import Any, Callable, Mapping

import numpy as np
import polars as pl
from scipy import stats as sp_stats


LOOKAHEAD_TOLERANCE = 1e-9
HIGH_CORR_WARNING_THRESHOLD = 0.85


def _select_cutoff_days(
    trade_days: list[str],
    *,
    num_cutoffs: int = 3,
    seed: int = 20261213,
) -> list[str]:
    n = len(trade_days)
    if n < 3:
        return trade_days[-1:] if n > 0 else []
    lo = max(1, int(n * 0.25))
    hi = max(lo + 1, min(n - 1, int(n * 0.85)))
    candidates = trade_days[lo:hi]
    if len(candidates) <= num_cutoffs:
        # Ensure we still get up to num_cutoffs distinct interior days if possible
        interior = trade_days[1:-1] if n >= 4 else trade_days[:-1]
        if len(interior) <= num_cutoffs:
            return interior
        rng = random.Random(seed)
        return sorted(rng.sample(interior, num_cutoffs))
    rng = random.Random(seed)
    return sorted(rng.sample(candidates, num_cutoffs))


def run_lookahead_truncation_test(
    full_df: pl.DataFrame,
    panel: pl.DataFrame,
    recompute_fn: Callable[[pl.DataFrame, str], pl.DataFrame],
    *,
    num_cutoffs: int = 3,
    tolerance: float = LOOKAHEAD_TOLERANCE,
    seed: int = 20261213,
) -> dict[str, Any]:
    """Run truncation-perturbation lookahead test at 3 historical cutoffs (ADR-18 hard gate)."""
    trade_days = sorted(panel["trade_day"].unique().to_list())
    cutoffs = _select_cutoff_days(trade_days, num_cutoffs=num_cutoffs, seed=seed)
    if not cutoffs:
        return {
            "passed": False,
            "mode": "truncation_perturbation",
            "reason": "Insufficient trading days for truncation lookahead audit",
            "cutoffs": [],
            "max_abs_diff": None,
            "finite_mismatch_total": 0,
        }

    cutoff_details: list[dict[str, Any]] = []
    global_max_diff = 0.0
    total_finite_mismatches = 0
    passed = True

    for cutoff_day in cutoffs:
        trunc_panel = panel.filter(pl.col("trade_day") <= cutoff_day)
        trunc_df = recompute_fn(trunc_panel, cutoff_day)

        full_slice = full_df.filter(pl.col("trade_day") == cutoff_day).select(
            "instrument_id", pl.col("raw_value").cast(pl.Float64).alias("full_val")
        )
        trunc_slice = trunc_df.filter(pl.col("trade_day") == cutoff_day).select(
            "instrument_id", pl.col("raw_value").cast(pl.Float64).alias("trunc_val")
        )

        comp = full_slice.join(trunc_slice, on="instrument_id", how="full", coalesce=True)
        fv = comp["full_val"].to_numpy().astype(np.float64, copy=False)
        tv = comp["trunc_val"].to_numpy().astype(np.float64, copy=False)

        f_fin = np.isfinite(fv)
        t_fin = np.isfinite(tv)
        mismatch = int(np.sum(f_fin != t_fin))
        both_fin = f_fin & t_fin
        if np.any(both_fin):
            max_diff = float(np.max(np.abs(fv[both_fin] - tv[both_fin])))
        else:
            max_diff = 0.0

        total_finite_mismatches += mismatch
        if max_diff > global_max_diff:
            global_max_diff = max_diff

        cutoff_ok = (mismatch == 0) and (max_diff <= tolerance)
        if not cutoff_ok:
            passed = False

        cutoff_details.append(
            {
                "cutoff_day": cutoff_day,
                "compared_instruments": int(comp.height),
                "both_finite_count": int(np.sum(both_fin)),
                "finite_mismatch_count": mismatch,
                "max_abs_diff": max_diff,
                "passed": cutoff_ok,
            }
        )

    return {
        "passed": passed,
        "mode": "truncation_perturbation",
        "tolerance": tolerance,
        "cutoffs": cutoff_details,
        "max_abs_diff": global_max_diff,
        "finite_mismatch_total": total_finite_mismatches,
        "reason": (
            None
            if passed
            else (
                f"LOOKAHEAD LEAK DETECTED: max_abs_diff={global_max_diff:.3e} "
                f"(tol={tolerance:.1e}), finite_mismatches={total_finite_mismatches}"
            )
        ),
    }


def compute_distribution_health(
    factor_df: pl.DataFrame,
    panel: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """Gate #2: Coverage, null rate, zero ratio, constant-day ratio, skewness & kurtosis."""
    if factor_df.is_empty():
        return {
            "total_rows": 0,
            "valid_rows": 0,
            "coverage_rate": 0.0,
            "null_rate": 1.0,
            "zero_ratio": 0.0,
            "constant_day_ratio": 1.0,
            "skewness": None,
            "kurtosis": None,
            "quantiles": {},
        }

    vals = factor_df["raw_value"].to_numpy().astype(np.float64, copy=False)
    fin_mask = np.isfinite(vals)
    valid = vals[fin_mask]
    total_rows = int(len(vals))
    valid_rows = int(len(valid))

    denom_tradable = total_rows
    if panel is not None and not panel.is_empty() and "is_tradable" in panel.columns:
        tradable_cnt = int(panel.filter(pl.col("is_tradable") == 1).height)
        if tradable_cnt > 0:
            denom_tradable = tradable_cnt

    coverage_rate = min(1.0, valid_rows / denom_tradable) if denom_tradable > 0 else 0.0
    null_rate = 1.0 - (valid_rows / total_rows) if total_rows > 0 else 1.0
    zero_ratio = float(np.mean(np.abs(valid) < 1e-12)) if valid_rows > 0 else 0.0

    # Constant cross-section day ratio
    day_stds = (
        factor_df.group_by("trade_day")
        .agg(pl.col("raw_value").std().alias("_s"), pl.col("raw_value").is_finite().sum().alias("_n"))
        .collect()
        if isinstance(factor_df, pl.LazyFrame)
        else factor_df.group_by("trade_day").agg(
            pl.col("raw_value").std().alias("_s"), pl.col("raw_value").is_finite().sum().alias("_n")
        )
    )
    total_days = int(day_stds.height)
    const_days = int(
        day_stds.filter(
            (pl.col("_n") < 2) | pl.col("_s").is_null() | (pl.col("_s") < 1e-12)
        ).height
    )
    const_day_ratio = const_days / total_days if total_days > 0 else 1.0

    skew_v: float | None = None
    kurt_v: float | None = None
    quantiles: dict[str, float] = {}
    if valid_rows >= 5:
        if float(np.std(valid)) > 1e-12:
            skew_v = float(sp_stats.skew(valid))
            kurt_v = float(sp_stats.kurtosis(valid, fisher=True))
        q = np.quantile(valid, [0.0, 0.05, 0.25, 0.5, 0.75, 0.95, 1.0])
        quantiles = {
            "min": round(float(q[0]), 6),
            "p05": round(float(q[1]), 6),
            "p25": round(float(q[2]), 6),
            "median": round(float(q[3]), 6),
            "p75": round(float(q[4]), 6),
            "p95": round(float(q[5]), 6),
            "max": round(float(q[6]), 6),
        }

    return {
        "total_rows": total_rows,
        "valid_rows": valid_rows,
        "trading_days": total_days,
        "coverage_rate": round(coverage_rate, 6),
        "null_rate": round(null_rate, 6),
        "zero_ratio": round(zero_ratio, 6),
        "constant_day_ratio": round(const_day_ratio, 6),
        "skewness": round(skew_v, 6) if skew_v is not None and np.isfinite(skew_v) else None,
        "kurtosis": round(kurt_v, 6) if kurt_v is not None and np.isfinite(kurt_v) else None,
        "quantiles": quantiles,
    }


def compute_rank_correlation_against_references(
    factor_df: pl.DataFrame,
    reference_factors: Mapping[str, pl.DataFrame],
    *,
    max_sample_days: int = 30,
) -> dict[str, Any]:
    """Gate #3: Cross-sectional Spearman rank correlation vs existing validated / style factors."""
    if factor_df.is_empty() or not reference_factors:
        return {
            "correlations": {},
            "max_abs_corr": 0.0,
            "most_similar_factor": None,
            "high_correlation_warning": False,
        }

    days = sorted(factor_df["trade_day"].unique().to_list())
    if len(days) > max_sample_days:
        step = max(1, len(days) // max_sample_days)
        sample_days = days[::step][:max_sample_days]
    else:
        sample_days = days

    base_sub = (
        factor_df.filter(pl.col("trade_day").is_in(sample_days))
        .select("trade_day", "instrument_id", pl.col("raw_value").cast(pl.Float64).alias("_cand"))
        .filter(pl.col("_cand").is_finite())
        .with_columns(pl.col("_cand").rank(method="average").over("trade_day").alias("_cand_rk"))
    )

    corrs: dict[str, float] = {}
    for ref_id, ref_df in reference_factors.items():
        if ref_df is None or ref_df.is_empty():
            continue
        ref_sub = (
            ref_df.filter(pl.col("trade_day").is_in(sample_days))
            .select("trade_day", "instrument_id", pl.col("raw_value").cast(pl.Float64).alias("_ref"))
            .filter(pl.col("_ref").is_finite())
        )
        joined = base_sub.join(ref_sub, on=["trade_day", "instrument_id"], how="inner")
        if joined.height < 10:
            continue
        # Daily Spearman = Pearson of daily ranks
        daily_c = (
            joined.with_columns(
                pl.col("_ref").rank(method="average").over("trade_day").alias("_ref_rk")
            )
            .group_by("trade_day")
            .agg(
                pl.corr("_cand_rk", "_ref_rk").alias("r"),
                pl.len().alias("n"),
            )
            .filter(pl.col("n") >= 5)
            .filter(pl.col("r").is_finite())
        )
        if not daily_c.is_empty():
            mean_r = float(daily_c["r"].mean())
            if np.isfinite(mean_r):
                corrs[ref_id] = round(mean_r, 6)

    most_similar: str | None = None
    max_abs = 0.0
    for k, v in corrs.items():
        if abs(v) > max_abs:
            max_abs = abs(v)
            most_similar = k

    return {
        "correlations": corrs,
        "max_abs_corr": round(max_abs, 6),
        "most_similar_factor": most_similar,
        "high_correlation_warning": max_abs >= HIGH_CORR_WARNING_THRESHOLD,
    }


def run_full_factor_audit(
    factor_df: pl.DataFrame,
    *,
    panel: pl.DataFrame | None = None,
    recompute_fn: Callable[[pl.DataFrame, str], pl.DataFrame] | None = None,
    reference_factors: Mapping[str, pl.DataFrame] | None = None,
    compute_elapsed_seconds: float = 0.0,
    peak_memory_mb: float | None = None,
    external_static_only: bool = False,
) -> dict[str, Any]:
    """Execute all 4 pre-registration gates and synthesize final ``audit_status``."""
    t0 = perf_counter()

    # Gate 1: Lookahead
    if recompute_fn is not None and panel is not None and not panel.is_empty():
        lookahead = run_lookahead_truncation_test(factor_df, panel, recompute_fn)
    elif external_static_only:
        pit_max = str(panel["trade_day"].max()) if (panel is not None and not panel.is_empty()) else None
        fac_max = str(factor_df["trade_day"].max()) if not factor_df.is_empty() else None
        within_bounds = (pit_max is None) or (fac_max is None) or (fac_max <= pit_max)
        lookahead = {
            "passed": within_bounds,
            "mode": "external_static_verified",
            "cutoffs": [],
            "max_abs_diff": None,
            "finite_mismatch_total": 0,
            "warning": "外部预计算因子无法重放生成器，已核验时间边界与 A 股日历对齐；请确保上游供应商无前视泄漏。",
            "reason": None if within_bounds else f"External factor max_date {fac_max} exceeds PIT max_date {pit_max}",
        }
    else:
        lookahead = {
            "passed": False,
            "mode": "missing_recompute_fn",
            "cutoffs": [],
            "max_abs_diff": None,
            "finite_mismatch_total": 0,
            "reason": "Missing recompute_fn for lookahead truncation check",
        }

    # Gate 2: Distribution & coverage
    distribution = compute_distribution_health(factor_df, panel=panel)

    # Gate 3: Redundancy / correlation
    redundancy = compute_rank_correlation_against_references(
        factor_df, reference_factors or {}
    )

    # Gate 4: Compute profile
    audit_elapsed = round(perf_counter() - t0, 3)
    performance = {
        "compute_elapsed_seconds": round(float(compute_elapsed_seconds), 3),
        "audit_elapsed_seconds": audit_elapsed,
        "peak_memory_mb": peak_memory_mb,
        "row_count": factor_df.height,
    }

    # Final verdict
    warnings: list[str] = []
    if not lookahead["passed"]:
        audit_status = "blocked"
    else:
        if distribution["valid_rows"] == 0 or distribution["constant_day_ratio"] >= 0.99:
            warnings.append("因子有效样本极低或几乎全部为常量横截面")
        if distribution["coverage_rate"] < 0.1:
            warnings.append(f"因子覆盖率偏低 ({distribution['coverage_rate']:.1%})")
        if redundancy["high_correlation_warning"]:
            warnings.append(
                f"与已有因子 {redundancy['most_similar_factor']} 高度相关 "
                f"(|RankCorr|={redundancy['max_abs_corr']:.3f} >= {HIGH_CORR_WARNING_THRESHOLD})"
            )
        if external_static_only:
            warnings.append("外部预计算因子：仅静态日历校验")
        audit_status = "warning" if warnings else "passed"

    return {
        "audit_status": audit_status,
        "lookahead_passed": bool(lookahead["passed"]),
        "lookahead": lookahead,
        "distribution": distribution,
        "redundancy": redundancy,
        "performance": performance,
        "warnings": warnings,
    }
