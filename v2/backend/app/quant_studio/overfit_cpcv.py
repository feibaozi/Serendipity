"""CPCV (Combinatorial Purged Cross-Validation), PBO & Block Bootstrap Suite (Package Q3C).

Implements:
1. CPCV: partitions T trading days into N contiguous blocks, evaluates all C(N, k) test
   combinations with explicit Purge & Embargo buffers (strictly 0 train/test overlap).
2. PBO (Probability of Backtest Overfitting): Bailey et al. (2017) rank-logit estimator
   across M candidate strategies/variants on the C(N, k) combinatorial splits.
3. Circular Block Bootstrap: 5% / 50% / 95% confidence intervals for Sharpe & total return.
4. Always overlays ADR-19 Sample-Adequacy Guard.
"""
from __future__ import annotations

from itertools import combinations
import math
from typing import Any, Sequence

import numpy as np
import polars as pl

from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.contracts import classify_sample_adequacy


def _annual_sharpe(rets: np.ndarray) -> float:
    fin = rets[np.isfinite(rets)]
    if len(fin) < 2:
        return 0.0
    sd = float(np.std(fin, ddof=1))
    if sd <= 1e-12:
        return 0.0
    return float((np.mean(fin) / sd) * math.sqrt(252.0))


def _total_return(rets: np.ndarray) -> float:
    fin = rets[np.isfinite(rets)]
    if len(fin) == 0:
        return 0.0
    return float(np.prod(1.0 + np.clip(fin, -0.99, 10.0)) - 1.0)


def run_block_bootstrap(
    daily_returns: Sequence[float] | np.ndarray,
    *,
    block_size: int = 10,
    n_boot: int = 500,
    seed: int = 202603,
) -> dict[str, Any]:
    """Circular Block Bootstrap confidence intervals for annualized Sharpe & total return."""
    r = np.asarray(daily_returns, dtype=np.float64)
    r = r[np.isfinite(r)]
    t = len(r)
    if t < 5:
        return {
            "n_boot": 0,
            "block_size": block_size,
            "sharpe_ci": {"p05": 0.0, "p50": 0.0, "p95": 0.0},
            "return_ci": {"p05": 0.0, "p50": 0.0, "p95": 0.0},
            "prob_positive_sharpe": 0.0,
        }

    b = max(1, min(int(block_size), t))
    n_blocks = int(math.ceil(t / b))
    rng = np.random.default_rng(seed)
    sharpes = np.empty(n_boot, dtype=np.float64)
    tot_rets = np.empty(n_boot, dtype=np.float64)

    for i in range(n_boot):
        starts = rng.integers(0, t, size=n_blocks)
        idx = np.concatenate([(np.arange(s, s + b) % t) for s in starts])[:t]
        sample = r[idx]
        sharpes[i] = _annual_sharpe(sample)
        tot_rets[i] = _total_return(sample)

    return {
        "n_boot": int(n_boot),
        "block_size": b,
        "sharpe_ci": {
            "p05": round(float(np.percentile(sharpes, 5)), 4),
            "p50": round(float(np.percentile(sharpes, 50)), 4),
            "p95": round(float(np.percentile(sharpes, 95)), 4),
        },
        "return_ci": {
            "p05": round(float(np.percentile(tot_rets, 5)), 6),
            "p50": round(float(np.percentile(tot_rets, 50)), 6),
            "p95": round(float(np.percentile(tot_rets, 95)), 6),
        },
        "prob_positive_sharpe": round(float(np.mean(sharpes > 0.0)), 4),
    }


def run_cpcv_and_pbo(
    returns_matrix: np.ndarray,
    *,
    n_groups: int = 6,
    k_test_groups: int = 2,
    purge_days: int = 2,
    embargo_days: int = 2,
    block_size: int = 10,
    n_boot: int = 400,
    seed: int = 202603,
) -> dict[str, Any]:
    """Run Combinatorial Purged Cross-Validation & Probability of Backtest Overfitting.

    ``returns_matrix`` has shape ``(T, M)`` where ``T`` is trading days and ``M >= 1`` is
    candidate strategy/parameter variants. When ``M == 1``, synthetic jittered benchmark
    variants are not fabricated; PBO evaluates relative to 0-return null while CPCV still
    produces all ``C(N, k)`` purged OOS paths and Block Bootstrap CIs.
    """
    mat = np.asarray(returns_matrix, dtype=np.float64)
    if mat.ndim == 1:
        mat = mat[:, None]
    t, m = mat.shape
    if n_groups < 3 or k_test_groups < 1 or k_test_groups >= n_groups:
        raise ValueError(f"Invalid CPCV split: n_groups={n_groups}, k_test_groups={k_test_groups}")
    if t < n_groups * 3:
        raise ValueError(f"Insufficient trading days ({t}) for n_groups={n_groups}")

    # Partition [0..T-1] into N contiguous groups
    edges = np.linspace(0, t, n_groups + 1, dtype=int)
    group_slices = [(int(edges[i]), int(edges[i + 1])) for i in range(n_groups)]

    combos = list(combinations(range(n_groups), k_test_groups))
    paths: list[dict[str, Any]] = []
    logits: list[float] = []
    oos_sharpes: list[float] = []
    oos_returns: list[float] = []

    for cid, test_groups in enumerate(combos, start=1):
        test_mask = np.zeros(t, dtype=bool)
        excluded_from_train = np.zeros(t, dtype=bool)

        for g in test_groups:
            gs, ge = group_slices[g]
            test_mask[gs:ge] = True
            # Purge before test block, Embargo after test block
            p_start = max(0, gs - int(purge_days))
            e_end = min(t, ge + int(embargo_days))
            excluded_from_train[p_start:e_end] = True

        train_mask = ~excluded_from_train
        # Verify zero overlap invariant
        overlap_days = int(np.sum(train_mask & test_mask))
        train_days_cnt = int(np.sum(train_mask))
        test_days_cnt = int(np.sum(test_mask))

        is_scores = np.array([_annual_sharpe(mat[train_mask, j]) for j in range(m)], dtype=np.float64)
        oos_scores = np.array([_annual_sharpe(mat[test_mask, j]) for j in range(m)], dtype=np.float64)
        best_j = int(np.argmax(is_scores))

        oos_ret_series = mat[test_mask, best_j]
        oos_sh = float(oos_scores[best_j])
        oos_tot = _total_return(oos_ret_series)
        oos_sharpes.append(oos_sh)
        oos_returns.append(oos_tot)

        if m >= 2:
            # Rank of IS winner in OOS (1..M) -> relative rank omega in (0, 1)
            rank_oos = float(np.sum(oos_scores <= oos_sh))
            omega = (rank_oos / (m + 1.0))
            omega = min(1.0 - 1e-6, max(1e-6, omega))
            logit = math.log(omega / (1.0 - omega))
            logits.append(logit)
        else:
            logit = 1.0 if oos_sh > 0 else -1.0
            logits.append(logit)

        # Compact OOS equity curve (normalized to 1.0)
        eq_curve = np.cumprod(1.0 + np.clip(oos_ret_series, -0.99, 10.0)).tolist()
        paths.append(
            {
                "path_id": cid,
                "test_groups": list(test_groups),
                "train_days": train_days_cnt,
                "test_days": test_days_cnt,
                "overlap_days": overlap_days,
                "selected_variant_idx": best_j,
                "is_sharpe": round(float(is_scores[best_j]), 4),
                "oos_sharpe": round(oos_sh, 4),
                "oos_total_return": round(oos_tot, 6),
                "logit": round(logit, 4),
                "oos_nav_curve": [round(float(v), 5) for v in eq_curve],
            }
        )

    pbo = float(np.mean(np.asarray(logits) <= 0.0)) if logits else 0.0
    primary_rets = mat[:, 0]
    boot = run_block_bootstrap(primary_rets, block_size=block_size, n_boot=n_boot, seed=seed)

    return {
        "n_groups": n_groups,
        "k_test_groups": k_test_groups,
        "purge_days": purge_days,
        "embargo_days": embargo_days,
        "path_count": len(paths),
        "variant_count": m,
        "trading_days": t,
        "sample_adequacy": classify_sample_adequacy(t),
        "pbo_probability": round(pbo, 4),
        "mean_oos_sharpe": round(float(np.mean(oos_sharpes)), 4),
        "median_oos_sharpe": round(float(np.median(oos_sharpes)), 4),
        "p05_oos_sharpe": round(float(np.percentile(oos_sharpes, 5)), 4),
        "p95_oos_sharpe": round(float(np.percentile(oos_sharpes, 95)), 4),
        "mean_oos_return": round(float(np.mean(oos_returns)), 6),
        "block_bootstrap": boot,
        "paths": paths,
    }


def compute_run_cpcv_analysis(
    run_ids: Sequence[str],
    *,
    n_groups: int = 6,
    k_test_groups: int = 2,
    purge_days: int = 2,
    embargo_days: int = 2,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Run CPCV/PBO/Block-Bootstrap on one or more persisted backtest runs."""
    qcfg = quant_config or get_quant_config()
    if not run_ids:
        raise ValueError("At least one run_id is required")

    frames: list[pl.DataFrame] = []
    for idx, rid in enumerate(run_ids):
        p = qcfg.runs_dir / rid / "equity.parquet"
        if not p.is_file():
            raise FileNotFoundError(f"Equity artifact not found for run: {rid}")
        raw_df = pl.read_parquet(p).sort("trade_day")
        if "daily_return" in raw_df.columns:
            df = raw_df.select(
                pl.col("trade_day").cast(pl.Utf8),
                pl.col("daily_return").cast(pl.Float64).alias(f"r_{idx}"),
            )
        elif "nav" in raw_df.columns or "portfolio_nav" in raw_df.columns:
            nav_col = "nav" if "nav" in raw_df.columns else "portfolio_nav"
            df = (
                raw_df.select(
                    pl.col("trade_day").cast(pl.Utf8),
                    pl.col(nav_col).cast(pl.Float64).alias("_nav"),
                )
                .with_columns(
                    (pl.col("_nav") / pl.col("_nav").shift(1) - 1.0).fill_null(0.0).alias(f"r_{idx}")
                )
                .select(["trade_day", f"r_{idx}"])
            )
        else:
            raise ValueError(f"Equity artifact for run {rid} lacks both daily_return and nav columns")
        frames.append(df)

    merged = frames[0]
    for df in frames[1:]:
        merged = merged.join(df, on="trade_day", how="inner")
    merged = merged.sort("trade_day")
    if merged.height < n_groups * 3:
        n_groups = max(3, min(n_groups, merged.height // 3))
        k_test_groups = min(k_test_groups, n_groups - 1)

    mat = np.column_stack([merged[f"r_{i}"].to_numpy().astype(np.float64) for i in range(len(frames))])
    res = run_cpcv_and_pbo(
        mat,
        n_groups=n_groups,
        k_test_groups=k_test_groups,
        purge_days=purge_days,
        embargo_days=embargo_days,
    )
    res["run_ids"] = list(run_ids)
    return res
