"""Anti-Leakage Rolling Tabular Financial ML Engine (Package Q4A).

Supports:
- Linear regularized models: ``ridge``, ``lasso``, ``elasticnet`` (scikit-learn)
- Gradient boosted trees (lazy-imported ``lightgbm``):
  - ``lightgbm_reg`` (regression)
  - ``lightgbm_binary`` (cross-sectional top-half binary classification)
  - ``lightgbm_lambdarank`` (cross-sectional per-day LambdaRank ranking)
- Enforces ``PurgedEmbargoSplitter`` + ``TrainOnlyFeatureScaler`` (zero leakage).
- Persists OOS predictions to ``quant_lake/models/<model_id>/<version>/pred.parquet``.
- Strictly enforces ADR-19 Sample-Adequacy Guard: when ``trading_days < 250``,
  ``not_for_live_paper=True`` and paper-trading deployment is hard-blocked.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence
import uuid

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import spearmanr

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.contracts import classify_sample_adequacy
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.ml_shap import aggregate_shap_time_drift, compute_fold_shap_values
from app.quant_studio.ml_splitter import (
    PurgedEmbargoSplitter,
    PurgedFold,
    RollingWindowTrainer,
    TrainOnlyFeatureScaler,
)


class MlTabularTrainConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    model_id: str = Field(..., min_length=1, max_length=120)
    name: str = Field(default="Rolling ML Alpha Model", min_length=1, max_length=200)
    model_family: Literal[
        "ridge",
        "lasso",
        "elasticnet",
        "lightgbm_reg",
        "lightgbm_binary",
        "lightgbm_lambdarank",
    ] = Field(default="lightgbm_lambdarank")
    feature_ids: list[str] = Field(..., min_length=1, max_length=64)
    universe_id: str = Field(default="HS300")
    target_horizon: int = Field(default=5, ge=1, le=60)
    train_days: int = Field(default=60, ge=10, le=500)
    val_days: int = Field(default=20, ge=5, le=250)
    step_days: int | None = Field(default=None, ge=5, le=250)
    embargo_days: int | None = Field(default=None, ge=1, le=60)
    mode: Literal["rolling", "expanding"] = Field(default="rolling")
    start_date: str | None = None
    end_date: str | None = None
    alpha: float = Field(default=1.0, gt=0.0)
    n_estimators: int = Field(default=80, ge=10, le=1000)
    learning_rate: float = Field(default=0.05, gt=0.001, le=0.5)
    num_leaves: int = Field(default=15, ge=4, le=128)
    max_depth: int = Field(default=4, ge=2, le=12)
    seed: int = Field(default=202604)


def _daily_rank_ic(days: np.ndarray, preds: np.ndarray, targets: np.ndarray) -> tuple[float, float, list[dict[str, Any]]]:
    """Compute cross-sectional daily Spearman RankIC mean, ICIR, and series."""
    order = np.argsort(days, kind="mergesort")
    d_s = days[order]
    p_s = preds[order]
    y_s = targets[order]
    changes = np.flatnonzero(d_s[1:] != d_s[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [len(d_s)]))

    ics: list[float] = []
    series: list[dict[str, Any]] = []
    for s, e in zip(starts.tolist(), ends.tolist()):
        p = p_s[s:e]
        y = y_s[s:e]
        fin = np.isfinite(p) & np.isfinite(y)
        if int(fin.sum()) < 5:
            continue
        p_f, y_f = p[fin], y[fin]
        if float(np.std(p_f)) <= 1e-12 or float(np.std(y_f)) <= 1e-12:
            continue
        rho, _ = spearmanr(p_f, y_f)
        if rho is not None and math.isfinite(float(rho)):
            ics.append(float(rho))
            series.append({"trade_day": str(d_s[s]), "rank_ic": round(float(rho), 6)})

    if not ics:
        return 0.0, 0.0, series
    ic_arr = np.asarray(ics, dtype=np.float64)
    ic_mean = float(np.mean(ic_arr))
    ic_sd = float(np.std(ic_arr, ddof=1)) if len(ic_arr) >= 2 else 0.0
    icir = (ic_mean / ic_sd) if ic_sd > 1e-12 else 0.0
    return round(ic_mean, 6), round(icir, 4), series


def _make_rank_labels_and_groups(days: np.ndarray, y: np.ndarray, n_bins: int = 5) -> tuple[np.ndarray, list[int]]:
    """Convert continuous forward returns into per-day integer quantile relevance labels 0..(n_bins-1)."""
    n = len(days)
    labels = np.zeros(n, dtype=np.int32)
    groups: list[int] = []
    if n == 0:
        return labels, groups
    changes = np.flatnonzero(days[1:] != days[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [n]))
    for s, e in zip(starts.tolist(), ends.tolist()):
        m = e - s
        groups.append(m)
        if m <= 1:
            labels[s:e] = 0
            continue
        ranks = np.argsort(np.argsort(y[s:e]))
        bins = np.floor((ranks / float(m)) * n_bins).astype(np.int32)
        labels[s:e] = np.clip(bins, 0, n_bins - 1)
    return labels, groups


def _fit_and_predict_model(
    cfg: MlTabularTrainConfig,
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    d_tr: np.ndarray,
    X_va: np.ndarray,
    y_va: np.ndarray,
    d_va: np.ndarray,
) -> tuple[Any, np.ndarray]:
    fam = cfg.model_family
    if fam in {"ridge", "lasso", "elasticnet"}:
        from sklearn.linear_model import ElasticNet, Lasso, Ridge
    if fam == "ridge":
        mdl = Ridge(alpha=cfg.alpha, random_state=cfg.seed)
        mdl.fit(X_tr, y_tr)
        return mdl, mdl.predict(X_va)
    if fam == "lasso":
        mdl = Lasso(alpha=min(cfg.alpha * 0.01, 0.5), random_state=cfg.seed, max_iter=2000)
        mdl.fit(X_tr, y_tr)
        return mdl, mdl.predict(X_va)
    if fam == "elasticnet":
        mdl = ElasticNet(alpha=min(cfg.alpha * 0.01, 0.5), l1_ratio=0.5, random_state=cfg.seed, max_iter=2000)
        mdl.fit(X_tr, y_tr)
        return mdl, mdl.predict(X_va)

    # Lazy import LightGBM so missing dependency never breaks FastAPI startup
    try:
        import lightgbm as lgb
    except ImportError as exc:
        raise RuntimeError(
            "lightgbm is not installed in host Python; install lightgbm (QG6) or use ridge/lasso/elasticnet."
        ) from exc

    common_params: dict[str, Any] = {
        "n_estimators": cfg.n_estimators,
        "learning_rate": cfg.learning_rate,
        "num_leaves": cfg.num_leaves,
        "max_depth": cfg.max_depth,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "random_state": cfg.seed,
        "verbose": -1,
        "n_jobs": 2,
    }

    if fam == "lightgbm_reg":
        mdl = lgb.LGBMRegressor(objective="regression", **common_params)
        mdl.fit(X_tr, y_tr)
        return mdl, mdl.predict(X_va)

    if fam == "lightgbm_binary":
        # Cross-sectional top-half binary label per day
        y_bin = np.zeros(len(y_tr), dtype=np.int32)
        changes = np.flatnonzero(d_tr[1:] != d_tr[:-1]) + 1
        starts = np.concatenate(([0], changes))
        ends = np.concatenate((changes, [len(d_tr)]))
        for s, e in zip(starts.tolist(), ends.tolist()):
            med = float(np.median(y_tr[s:e]))
            y_bin[s:e] = (y_tr[s:e] > med).astype(np.int32)
        mdl = lgb.LGBMClassifier(objective="binary", **common_params)
        mdl.fit(X_tr, y_bin)
        return mdl, mdl.predict_proba(X_va)[:, 1]

    if fam == "lightgbm_lambdarank":
        # Sort training rows by trade_day so group boundaries are contiguous
        ord_tr = np.argsort(d_tr, kind="mergesort")
        X_tr_s = X_tr[ord_tr]
        y_tr_s = y_tr[ord_tr]
        d_tr_s = d_tr[ord_tr]
        y_rel, groups_tr = _make_rank_labels_and_groups(d_tr_s, y_tr_s, n_bins=5)
        mdl = lgb.LGBMRanker(objective="lambdarank", **common_params)
        mdl.fit(X_tr_s, y_rel, group=groups_tr)
        return mdl, mdl.predict(X_va)

    raise ValueError(f"Unsupported model_family: {fam}")


def train_tabular_ml_model(
    cfg: MlTabularTrainConfig,
    *,
    panel: pl.DataFrame | None = None,
    feature_frames: Mapping[str, pl.DataFrame] | None = None,
    persist: bool = True,
    write_db: bool = True,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Run anti-leakage rolling tabular ML training + SHAP time-drift + Parquet persistence."""
    qcfg = quant_config or get_quant_config()

    # 1. Assemble (trade_day, instrument_id, forward_return, *features)
    if panel is None:
        prov = QdcDuckDbPanelProvider(qcfg)
        panel = prov.get_panel(
            start_date=cfg.start_date,
            end_date=cfg.end_date,
            universe=cfg.universe_id,
            columns=["trade_day", "instrument_id", "hfq_close", "is_suspended"],
        )
    if panel.is_empty():
        raise ValueError("Empty PIT panel for ML tabular training")

    df = panel.sort(["instrument_id", "trade_day"])
    if "target_ret" not in df.columns:
        px_col = "hfq_close" if "hfq_close" in df.columns else "close"
        df = df.with_columns(
            (pl.col(px_col).shift(-cfg.target_horizon).over("instrument_id") / pl.col(px_col) - 1.0).alias(
                "target_ret"
            )
        )

    # Join requested feature frames from quant_lake/factors/ if not already in panel
    missing_fids = [fid for fid in cfg.feature_ids if fid not in df.columns]
    for fid in missing_fids:
        sf: pl.DataFrame | None = None
        if feature_frames is not None and fid in feature_frames:
            sf = feature_frames[fid]
        else:
            p = qcfg.factors_dir / fid / "v1.parquet"
            if p.is_file():
                sf = pl.read_parquet(p)
        if sf is None or sf.is_empty():
            raise ValueError(f"Feature factor not found or empty: {fid}")
        vcol = "raw_value" if "raw_value" in sf.columns else ("factor_value" if "factor_value" in sf.columns else sf.columns[-1])
        df = df.join(
            sf.select(["trade_day", "instrument_id", pl.col(vcol).cast(pl.Float64).alias(fid)]),
            on=["trade_day", "instrument_id"],
            how="left",
        )

    df = df.filter(pl.col("target_ret").is_not_null() & pl.col("target_ret").is_finite()).sort(
        ["trade_day", "instrument_id"]
    )
    trade_days = sorted(df["trade_day"].unique().to_list())
    total_days = len(trade_days)
    adequacy = classify_sample_adequacy(total_days)
    not_for_live_paper = not bool(adequacy["ml_live_allowed"])

    splitter = PurgedEmbargoSplitter(
        train_days=cfg.train_days,
        val_days=cfg.val_days,
        step_days=cfg.step_days,
        horizon_days=cfg.target_horizon,
        embargo_days=cfg.embargo_days if cfg.embargo_days is not None else cfg.target_horizon,
        mode=cfg.mode,
    )
    trainer = RollingWindowTrainer(splitter)

    days_col = df["trade_day"].to_numpy()
    inst_col = df["instrument_id"].to_numpy()
    y_all = df["target_ret"].to_numpy().astype(np.float64)
    X_all = np.column_stack([df[fid].to_numpy().astype(np.float64) for fid in cfg.feature_ids])

    oos_days: list[np.ndarray] = []
    oos_insts: list[np.ndarray] = []
    oos_preds: list[np.ndarray] = []
    oos_targets: list[np.ndarray] = []
    fold_shap_recs: list[dict[str, Any]] = []

    def _fit_fold(fold: PurgedFold) -> dict[str, Any]:
        tr_set = set(fold.train_days)
        va_set = set(fold.val_days)
        tr_mask = np.isin(days_col, list(tr_set))
        va_mask = np.isin(days_col, list(va_set))

        scaler = TrainOnlyFeatureScaler(clip_z=5.0)
        X_tr = scaler.fit_transform(X_all[tr_mask])
        X_va = scaler.transform(X_all[va_mask])
        y_tr = y_all[tr_mask]
        y_va = y_all[va_mask]
        d_tr = days_col[tr_mask]
        d_va = days_col[va_mask]

        mdl, preds = _fit_and_predict_model(cfg, X_tr, y_tr, d_tr, X_va, y_va, d_va)
        ic_mean, icir, _ = _daily_rank_ic(d_va, preds, y_va)

        shap_fold = compute_fold_shap_values(
            mdl, X_va, cfg.feature_ids, model_family=cfg.model_family, seed=cfg.seed + fold.fold_id
        )
        fold_shap_recs.append(
            {
                "fold_id": fold.fold_id,
                "val_signal_start": fold.val_signal_start,
                "val_signal_end": fold.val_signal_end,
                **shap_fold,
            }
        )

        oos_days.append(d_va)
        oos_insts.append(inst_col[va_mask])
        oos_preds.append(preds)
        oos_targets.append(y_va)
        return {
            "train_rows": int(np.sum(tr_mask)),
            "val_rows": int(np.sum(va_mask)),
            "scaler_fitted_rows": scaler.fitted_rows_,
            "val_rank_ic": ic_mean,
            "val_rank_icir": icir,
            "explainer": shap_fold.get("explainer"),
        }

    fold_reports = trainer.run(trade_days, _fit_fold)

    all_d = np.concatenate(oos_days) if oos_days else np.array([], dtype=object)
    all_i = np.concatenate(oos_insts) if oos_insts else np.array([], dtype=object)
    all_p = np.concatenate(oos_preds) if oos_preds else np.array([], dtype=np.float64)
    all_y = np.concatenate(oos_targets) if oos_targets else np.array([], dtype=np.float64)

    oos_ic, oos_icir, ic_series = _daily_rank_ic(all_d, all_p, all_y)
    shap_drift = aggregate_shap_time_drift(fold_shap_recs, cfg.feature_ids)

    pred_df = pl.DataFrame(
        {
            "trade_day": [str(x) for x in all_d.tolist()],
            "instrument_id": [str(x) for x in all_i.tolist()],
            "raw_value": all_p.tolist(),
        }
    )

    train_run_id = f"mlr_{uuid.uuid4().hex[:12]}"
    version = "v1"
    rel_pred_path = f"models/{cfg.model_id}/{version}/pred.parquet"

    if persist:
        out_dir = qcfg.models_dir / cfg.model_id / version
        out_dir.mkdir(parents=True, exist_ok=True)
        pred_df.write_parquet(out_dir / "pred.parquet")

    if write_db:
        now = utc_now_iso()
        conn = get_conn()
        try:
            conn.execute(
                """
                INSERT INTO quant_ml_model_v1 (
                    model_id, name, model_family, active_version, feature_ids_json,
                    target_horizon, sample_adequacy, not_for_live_paper, status, meta_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(model_id) DO UPDATE SET
                    name = excluded.name,
                    model_family = excluded.model_family,
                    feature_ids_json = excluded.feature_ids_json,
                    target_horizon = excluded.target_horizon,
                    sample_adequacy = excluded.sample_adequacy,
                    not_for_live_paper = excluded.not_for_live_paper,
                    updated_at = excluded.updated_at
                """,
                (
                    cfg.model_id,
                    cfg.name,
                    cfg.model_family,
                    version,
                    json.dumps(cfg.feature_ids, ensure_ascii=False),
                    cfg.target_horizon,
                    adequacy["level"],
                    1 if not_for_live_paper else 0,
                    "prototype" if not_for_live_paper else "validated",
                    json.dumps({"universe_id": cfg.universe_id, "mode": cfg.mode}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO quant_ml_train_run_v1 (
                    train_run_id, model_id, model_version, device, trading_days, fold_count,
                    oos_rank_ic, oos_rank_icir, peak_vram_mb, pred_parquet_rel_path,
                    shap_summary_json, metrics_json, sample_adequacy, not_for_live_paper,
                    status, created_at, finished_at
                ) VALUES (?, ?, ?, 'cpu', ?, ?, ?, ?, 0.0, ?, ?, ?, ?, ?, 'succeeded', ?, ?)
                """,
                (
                    train_run_id,
                    cfg.model_id,
                    version,
                    total_days,
                    len(fold_reports),
                    oos_ic,
                    oos_icir,
                    rel_pred_path if persist else None,
                    json.dumps(shap_drift, ensure_ascii=False),
                    json.dumps({"folds": fold_reports}, ensure_ascii=False),
                    adequacy["level"],
                    1 if not_for_live_paper else 0,
                    now,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    return {
        "train_run_id": train_run_id,
        "model_id": cfg.model_id,
        "model_version": version,
        "model_family": cfg.model_family,
        "trading_days": total_days,
        "fold_count": len(fold_reports),
        "oos_rank_ic": oos_ic,
        "oos_rank_icir": oos_icir,
        "sample_adequacy": adequacy,
        "not_for_live_paper": not_for_live_paper,
        "pred_parquet_rel_path": rel_pred_path if persist else None,
        "folds": fold_reports,
        "shap": shap_drift,
        "ic_series": ic_series,
        "pred_df": pred_df,
    }


def list_ml_models() -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT m.*, r.train_run_id, r.oos_rank_ic, r.oos_rank_icir, r.device,
                   r.peak_vram_mb, r.shap_summary_json, r.fold_count
            FROM quant_ml_model_v1 m
            LEFT JOIN quant_ml_train_run_v1 r
              ON r.train_run_id = (
                  SELECT train_run_id FROM quant_ml_train_run_v1
                  WHERE model_id = m.model_id ORDER BY created_at DESC LIMIT 1
              )
            ORDER BY m.updated_at DESC
            """
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["feature_ids"] = json.loads(d.pop("feature_ids_json", "[]") or "[]")
            d["meta"] = json.loads(d.pop("meta_json", "{}") or "{}")
            d["shap"] = json.loads(d.pop("shap_summary_json", "{}") or "{}")
            d["not_for_live_paper"] = bool(d.get("not_for_live_paper"))
            out.append(d)
        return out
    finally:
        conn.close()


def assert_ml_model_paper_eligible(model_id: str) -> None:
    """Hard ADR-19 gate: block deploying short-sample ML models to live paper trading."""
    conn = get_conn()
    try:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_ml_model_v1'"
        ).fetchone()
        if not has_tbl:
            return
        row = conn.execute(
            "SELECT model_id, not_for_live_paper, sample_adequacy FROM quant_ml_model_v1 WHERE model_id = ?",
            (model_id,),
        ).fetchone()
        if row is not None and bool(row["not_for_live_paper"]):
            raise PermissionError(
                f"ADR-19 Short-Sample Guard: ML model '{model_id}' is marked not_for_live_paper=True "
                f"(sample_adequacy={row['sample_adequacy']}). Backfill >= 250 trading days before paper deployment."
            )
    finally:
        conn.close()
