"""SHAP Feature Importance & Time-Drift Attribution for Rolling ML Models (Package Q4A).

Lazy-imports ``shap`` so missing optional dependency never blocks FastAPI startup.
"""
from __future__ import annotations

from typing import Any, Sequence

import numpy as np


def compute_fold_shap_values(
    model: Any,
    X_val: np.ndarray,
    feature_names: Sequence[str],
    *,
    model_family: str,
    max_samples: int = 400,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute mean absolute SHAP importance per feature for one validation fold."""
    arr = np.asarray(X_val, dtype=np.float64)
    n, k = arr.shape
    if n == 0 or k == 0:
        return {"mean_abs_shap": {f: 0.0 for f in feature_names}, "explainer": "empty"}

    if n > max_samples:
        rng = np.random.default_rng(seed)
        idx = rng.choice(n, size=max_samples, replace=False)
        sample = arr[idx]
    else:
        sample = arr

    shap_vals: np.ndarray | None = None
    explainer_used = "analytical_linear"

    if model_family.startswith("lightgbm"):
        try:
            import shap

            exp = shap.TreeExplainer(model)
            sv = exp.shap_values(sample)
            if isinstance(sv, list):
                sv = sv[-1]
            shap_vals = np.asarray(sv, dtype=np.float64)
            explainer_used = "shap.TreeExplainer"
        except Exception:
            shap_vals = None

    if shap_vals is None and hasattr(model, "coef_"):
        coef = np.asarray(model.coef_, dtype=np.float64).reshape(-1)
        if len(coef) == k:
            centered = sample - np.mean(sample, axis=0, keepdims=True)
            shap_vals = centered * coef[None, :]
            explainer_used = "linear_exact_shap"

    if shap_vals is None and hasattr(model, "feature_importances_"):
        imp = np.asarray(model.feature_importances_, dtype=np.float64).reshape(-1)
        s = float(np.sum(np.abs(imp))) or 1.0
        return {
            "mean_abs_shap": {feature_names[j]: round(float(abs(imp[j]) / s), 6) for j in range(k)},
            "explainer": "gain_fallback",
        }

    if shap_vals is None:
        return {"mean_abs_shap": {f: 0.0 for f in feature_names}, "explainer": "unavailable"}

    mean_abs = np.mean(np.abs(shap_vals), axis=0)
    return {
        "mean_abs_shap": {feature_names[j]: round(float(mean_abs[j]), 6) for j in range(k)},
        "explainer": explainer_used,
    }


def aggregate_shap_time_drift(
    fold_shap_records: list[dict[str, Any]],
    feature_names: Sequence[str],
) -> dict[str, Any]:
    """Aggregate per-fold SHAP importances into overall ranking & time-drift curve."""
    if not fold_shap_records:
        return {"overall_importance": {}, "drift_series": [], "top_features": []}

    accum = {f: [] for f in feature_names}
    drift_series: list[dict[str, Any]] = []
    for rec in fold_shap_records:
        imp = rec.get("mean_abs_shap") or {}
        row: dict[str, Any] = {
            "fold_id": rec.get("fold_id"),
            "val_start": rec.get("val_signal_start"),
            "val_end": rec.get("val_signal_end"),
        }
        tot = sum(abs(float(imp.get(f, 0.0))) for f in feature_names) or 1.0
        for f in feature_names:
            val = float(imp.get(f, 0.0))
            accum[f].append(val)
            row[f] = round(val / tot, 4)  # normalized share per window for clean drift plot
        drift_series.append(row)

    overall = {f: round(float(np.mean(accum[f])), 6) for f in feature_names}
    ranked = sorted(overall.items(), key=lambda kv: kv[1], reverse=True)
    return {
        "overall_importance": overall,
        "top_features": [{"feature": k, "mean_abs_shap": v} for k, v in ranked],
        "drift_series": drift_series,
    }
