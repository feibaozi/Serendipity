"""Deep Learning Trainer with Purged+Embargo Rolling Splits & Graph Adjacency (Package Q4B).

Connects ``PurgedEmbargoSplitter`` (Q4A), ``dl_models`` / ``dl_worker`` (Q4B),
Serendipity's read-only industry-chain graph adjacency, and ``quant_lake/models/<id>/v1/pred.parquet``.
Enforces ADR-19 short-sample guard (``< 250`` trading days -> ``not_for_live_paper=True``).
"""
from __future__ import annotations

import json
import math
from typing import Any, Literal
import uuid

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import spearmanr

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.dl_worker import run_dl_worker_subprocess, train_fold_in_process
from app.quant_studio.factor_evaluator import classify_sample_adequacy
from app.quant_studio.factor_registry import load_factor_values
from app.quant_studio.ml_splitter import PurgedEmbargoSplitter, TrainOnlyFeatureScaler


class DlTrainConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_name: str = Field(..., min_length=1, max_length=120)
    architecture: Literal["mlp", "gru", "transformer", "industry_chain_gat"] = Field(default="gru")
    feature_factor_ids: list[str] = Field(..., min_length=2, max_length=60)
    universe_id: str = Field(default="ALL_A")
    start_date: str | None = None
    end_date: str | None = None
    horizon_days: int = Field(default=5, ge=1, le=20)
    seq_len: int = Field(default=20, ge=2, le=60)
    hidden_dim: int = Field(default=64, ge=8, le=256)
    epochs: int = Field(default=6, ge=1, le=50)
    learning_rate: float = Field(default=1e-3, gt=1e-6, lt=0.5)
    loss_type: Literal["ic_loss", "cosine_rank"] = Field(default="ic_loss")
    device: Literal["auto", "cuda", "cpu"] = Field(default="auto")
    max_vram_gb: float = Field(default=6.0, ge=1.0, le=7.0)
    use_subprocess: bool = Field(default=True)
    train_window_days: int = Field(default=60, ge=10, le=2000)
    val_window_days: int = Field(default=15, ge=5, le=250)
    step_days: int = Field(default=15, ge=5, le=250)
    embargo_days: int = Field(default=5, ge=1, le=60)
    expanding: bool = Field(default=False)
    max_stocks: int = Field(default=300, ge=10, le=2000)
    random_seed: int = Field(default=42)


def _spearman_ic(p: np.ndarray, y: np.ndarray) -> float:
    mask = np.isfinite(p) & np.isfinite(y)
    if int(mask.sum()) < 5:
        return float("nan")
    pf, yf = p[mask], y[mask]
    if float(np.std(pf)) <= 1e-12 or float(np.std(yf)) <= 1e-12:
        return float("nan")
    rho, _ = spearmanr(pf, yf)
    return float(rho) if rho is not None and math.isfinite(float(rho)) else float("nan")


def _assemble_dl_panel(
    *,
    provider: QdcDuckDbPanelProvider,
    feature_factor_ids: list[str],
    universe_id: str,
    start_date: str | None,
    end_date: str | None,
    horizon_days: int,
    qcfg: QuantStudioConfig,
    panel_override: pl.DataFrame | None,
) -> tuple[pl.DataFrame, list[str]]:
    if panel_override is not None:
        df = panel_override.clone()
    else:
        df = provider.get_panel(
            start_date=start_date,
            end_date=end_date,
            universe=universe_id,
            columns=["trade_day", "instrument_id", "hfq_close", "is_suspended"],
        )
    if df.is_empty():
        raise ValueError("Empty PIT panel for DL training")

    df = df.sort(["instrument_id", "trade_day"])
    if "fwd_ret" not in df.columns:
        px_col = "hfq_close" if "hfq_close" in df.columns else "close"
        df = df.with_columns(
            (pl.col(px_col).shift(-horizon_days).over("instrument_id") / pl.col(px_col) - 1.0).alias("fwd_ret")
        )

    feat_cols: list[str] = []
    for fid in feature_factor_ids:
        if fid in df.columns:
            feat_cols.append(fid)
            continue
        fdf = load_factor_values(fid, start_date=start_date, end_date=end_date, config=qcfg)
        if fdf is not None and not fdf.is_empty():
            val_col = "raw_value" if "raw_value" in fdf.columns else fdf.columns[-1]
            sub_f = fdf.select(["trade_day", "instrument_id", pl.col(val_col).cast(pl.Float64).alias(fid)])
            df = df.join(sub_f, on=["trade_day", "instrument_id"], how="left")
            feat_cols.append(fid)

    if len(feat_cols) < 2:
        raise ValueError(f"At least 2 valid feature factors required for DL training; resolved: {feat_cols}")

    return df, feat_cols


def _build_tensor_grid(
    df: pl.DataFrame,
    feature_cols: list[str],
    *,
    max_stocks: int,
    seq_len: int,
    needs_sequence: bool,
) -> tuple[list[str], list[str], np.ndarray, np.ndarray]:
    inst_counts = (
        df.group_by("instrument_id")
        .len()
        .sort(["len", "instrument_id"], descending=[True, False])
        .head(max_stocks)
    )
    instruments = inst_counts["instrument_id"].to_list()
    days = sorted(df["trade_day"].unique().to_list())

    day_idx = {d: i for i, d in enumerate(days)}
    inst_idx = {s: i for i, s in enumerate(instruments)}

    T = len(days)
    N = len(instruments)
    F = len(feature_cols)

    sub = df.filter(pl.col("instrument_id").is_in(instruments))
    X_raw = np.full((T, N, F), np.nan, dtype=np.float32)
    y_raw = np.full((T, N), np.nan, dtype=np.float32)

    d_arr = np.array([day_idx[d] for d in sub["trade_day"].to_list()], dtype=np.int32)
    i_arr = np.array([inst_idx[s] for s in sub["instrument_id"].to_list()], dtype=np.int32)
    for fi, col in enumerate(feature_cols):
        X_raw[d_arr, i_arr, fi] = sub[col].to_numpy().astype(np.float32)
    y_raw[d_arr, i_arr] = sub["fwd_ret"].to_numpy().astype(np.float32)

    if not needs_sequence:
        return days, instruments, X_raw, y_raw

    L = max(2, int(seq_len))
    X_seq = np.zeros((T, N, L, F), dtype=np.float32)
    for t in range(T):
        start_t = max(0, t - L + 1)
        window = X_raw[start_t : t + 1]
        w_len = window.shape[0]
        X_seq[t, :, L - w_len :, :] = np.transpose(window, (1, 0, 2))
    return days, instruments, X_seq, y_raw


def _build_graph_adjacency_matrix(
    provider: QdcDuckDbPanelProvider,
    instruments: list[str],
) -> tuple[np.ndarray, int]:
    N = len(instruments)
    adj = np.eye(N, dtype=np.float32)
    edge_count = 0
    try:
        edges_df = provider.get_graph_adjacency()
    except Exception:
        return adj, 0
    if edges_df.is_empty():
        return adj, 0
    idx_map = {inst: idx for idx, inst in enumerate(instruments)}
    for row in edges_df.iter_rows(named=True):
        u = idx_map.get(str(row.get("upstream_instrument_id", "")))
        v = idx_map.get(str(row.get("downstream_instrument_id", "")))
        if u is not None and v is not None and u != v:
            w = float(row.get("weight", 1.0) or 1.0)
            adj[v, u] = max(adj[v, u], float(max(0.1, w)))
            edge_count += 1
    return adj, edge_count


def train_dl_model(
    cfg: DlTrainConfig,
    *,
    quant_config: QuantStudioConfig | None = None,
    panel_override: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """Train a PyTorch DL model across Purged+Embargo rolling folds."""
    qcfg = quant_config or get_quant_config()
    provider = QdcDuckDbPanelProvider(qcfg)

    df, feat_cols = _assemble_dl_panel(
        provider=provider,
        feature_factor_ids=cfg.feature_factor_ids,
        universe_id=cfg.universe_id,
        start_date=cfg.start_date,
        end_date=cfg.end_date,
        horizon_days=cfg.horizon_days,
        qcfg=qcfg,
        panel_override=panel_override,
    )

    needs_seq = cfg.architecture in ("gru", "transformer")
    days, instruments, X_grid, y_grid = _build_tensor_grid(
        df,
        feat_cols,
        max_stocks=cfg.max_stocks,
        seq_len=cfg.seq_len,
        needs_sequence=needs_seq,
    )

    splitter = PurgedEmbargoSplitter(
        train_days=cfg.train_window_days,
        val_days=cfg.val_window_days,
        step_days=cfg.step_days,
        horizon_days=cfg.horizon_days,
        embargo_days=max(cfg.embargo_days, cfg.horizon_days),
        mode="expanding" if cfg.expanding else "rolling",
    )
    folds = splitter.split(days)
    day_to_idx = {d: i for i, d in enumerate(days)}

    adj_matrix: np.ndarray | None = None
    graph_edge_count = 0
    if cfg.architecture == "industry_chain_gat":
        adj_matrix, graph_edge_count = _build_graph_adjacency_matrix(provider, instruments)

    model_id = f"dl_{cfg.architecture}_{uuid.uuid4().hex[:8]}"
    train_run_id = f"dlrun_{uuid.uuid4().hex[:10]}"
    model_dir = qcfg.models_dir / model_id / "v1"
    model_dir.mkdir(parents=True, exist_ok=True)

    oos_records: list[dict[str, Any]] = []
    fold_summaries: list[dict[str, Any]] = []
    daily_oos_ics: list[float] = []
    peak_vram_mb = 0.0
    post_cleanup_vram_mb = 0.0
    device_used = "cpu"
    last_epoch_history: list[dict[str, Any]] = []
    gat_top_edges: list[dict[str, Any]] = []

    for fold in folds:
        tr_idx = [day_to_idx[d] for d in fold.train_days]
        va_idx = [day_to_idx[d] for d in fold.val_days]

        X_tr = X_grid[tr_idx].copy()
        y_tr = y_grid[tr_idx].copy()
        X_va = X_grid[va_idx].copy()
        y_va = y_grid[va_idx].copy()

        F = X_tr.shape[-1]
        scaler = TrainOnlyFeatureScaler()
        X_tr_flat = X_tr.reshape(-1, F).astype(np.float64)
        scaler.fit(X_tr_flat)
        X_tr_s = scaler.transform(X_tr_flat).reshape(X_tr.shape).astype(np.float32)
        X_va_s = scaler.transform(X_va.reshape(-1, F).astype(np.float64)).reshape(X_va.shape).astype(np.float32)

        fold_work = model_dir / f"fold_{fold.fold_id}"
        if cfg.use_subprocess:
            res = run_dl_worker_subprocess(
                architecture=cfg.architecture,
                X_train=X_tr_s,
                y_train=y_tr,
                X_val=X_va_s,
                y_val=y_va,
                adj_matrix=adj_matrix,
                work_dir=fold_work,
                hidden_dim=cfg.hidden_dim,
                seq_len=cfg.seq_len,
                epochs=cfg.epochs,
                learning_rate=cfg.learning_rate,
                loss_type=cfg.loss_type,
                device_pref=cfg.device,
                max_vram_gb=cfg.max_vram_gb,
                seed=cfg.random_seed + fold.fold_id,
            )
        else:
            res = train_fold_in_process(
                architecture=cfg.architecture,
                X_train=X_tr_s,
                y_train=y_tr,
                X_val=X_va_s,
                y_val=y_va,
                adj_matrix=adj_matrix,
                hidden_dim=cfg.hidden_dim,
                seq_len=cfg.seq_len,
                epochs=cfg.epochs,
                learning_rate=cfg.learning_rate,
                loss_type=cfg.loss_type,
                device_pref=cfg.device,
                max_vram_gb=cfg.max_vram_gb,
                seed=cfg.random_seed + fold.fold_id,
                work_dir=fold_work,
            )

        device_used = str(res["device_used"])
        peak_vram_mb = max(peak_vram_mb, float(res["peak_vram_mb"]))
        post_cleanup_vram_mb = float(res["post_cleanup_vram_mb"])
        last_epoch_history = list(res["epoch_history"])

        val_preds = res["val_preds"]
        fold_ics: list[float] = []
        for local_i, td in enumerate(fold.val_days):
            p_vec = val_preds[local_i]
            y_vec = y_va[local_i]
            ic = _spearman_ic(p_vec, y_vec)
            if math.isfinite(ic):
                fold_ics.append(ic)
                daily_oos_ics.append(ic)
            for s_i, inst in enumerate(instruments):
                pv = float(p_vec[s_i])
                if math.isfinite(pv):
                    oos_records.append(
                        {"trade_day": td, "instrument_id": inst, "pred_score": pv}
                    )

        if res.get("gat_attention") is not None and adj_matrix is not None:
            attn = res["gat_attention"]
            edge_candidates: list[tuple[float, str, str]] = []
            N = len(instruments)
            for dst_i in range(N):
                for src_i in range(N):
                    if dst_i != src_i and adj_matrix[dst_i, src_i] > 0:
                        edge_candidates.append((float(attn[dst_i, src_i]), instruments[src_i], instruments[dst_i]))
            edge_candidates.sort(reverse=True)
            gat_top_edges = [
                {"upstream": u, "downstream": v, "attention_weight": round(w, 4)}
                for w, u, v in edge_candidates[:15]
            ]

        fold_summaries.append(
            {
                "fold_id": fold.fold_id,
                "train_start": fold.train_signal_start,
                "train_end": fold.train_signal_end,
                "val_start": fold.val_signal_start,
                "val_end": fold.val_signal_end,
                "mean_val_rank_ic": round(float(np.mean(fold_ics)) if fold_ics else 0.0, 6),
                "elapsed_seconds": res["elapsed_seconds"],
                "peak_vram_mb": res["peak_vram_mb"],
            }
        )

    pred_df = (
        pl.DataFrame(oos_records)
        .unique(subset=["trade_day", "instrument_id"], keep="last")
        .sort(["trade_day", "instrument_id"])
    )
    pred_path = model_dir / "pred.parquet"
    pred_df.write_parquet(pred_path)
    rel_pred_path = f"models/{model_id}/v1/pred.parquet"

    mean_ic = float(np.mean(daily_oos_ics)) if daily_oos_ics else 0.0
    std_ic = float(np.std(daily_oos_ics, ddof=1)) if len(daily_oos_ics) >= 2 else 0.0
    icir = float(mean_ic / std_ic) if std_ic > 1e-12 else 0.0

    effective_days = len(days)
    adequacy = classify_sample_adequacy(effective_days)
    not_for_live_paper = bool(effective_days < 250)

    metrics = {
        "architecture": cfg.architecture,
        "oos_rank_ic_mean": round(mean_ic, 6),
        "oos_rank_ic_std": round(std_ic, 6),
        "oos_icir": round(icir, 4),
        "oos_days": len(daily_oos_ics),
        "n_folds": len(folds),
        "device_used": device_used,
        "peak_vram_mb": round(peak_vram_mb, 2),
        "post_cleanup_vram_mb": round(post_cleanup_vram_mb, 2),
        "graph_edge_count": graph_edge_count,
        "sample_adequacy": adequacy,
        "not_for_live_paper": not_for_live_paper,
    }

    now = utc_now_iso()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_ml_model_v1 (
                model_id, name, model_family, active_version, feature_ids_json,
                target_horizon, sample_adequacy, not_for_live_paper, status, meta_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, 'v1', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                model_id,
                cfg.model_name.strip(),
                "industry_gat" if cfg.architecture == "industry_chain_gat" else cfg.architecture,
                json.dumps(feat_cols, ensure_ascii=False),
                cfg.horizon_days,
                str(adequacy["level"]),
                1 if not_for_live_paper else 0,
                "prototype" if not_for_live_paper else "validated",
                json.dumps({"universe_id": cfg.universe_id, "loss_type": cfg.loss_type}, ensure_ascii=False),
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
            ) VALUES (?, ?, 'v1', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'succeeded', ?, ?)
            """,
            (
                train_run_id,
                model_id,
                device_used,
                effective_days,
                len(folds),
                round(mean_ic, 6),
                round(icir, 4),
                round(peak_vram_mb, 2),
                rel_pred_path,
                json.dumps({"epoch_history": last_epoch_history, "gat_top_edges": gat_top_edges}, ensure_ascii=False),
                json.dumps(metrics, ensure_ascii=False),
                str(adequacy["level"]),
                1 if not_for_live_paper else 0,
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "model_id": model_id,
        "train_run_id": train_run_id,
        "name": cfg.model_name.strip(),
        "architecture": cfg.architecture,
        "feature_ids": feat_cols,
        "universe_id": cfg.universe_id,
        "effective_days": effective_days,
        "sample_adequacy": adequacy,
        "not_for_live_paper": not_for_live_paper,
        "metrics": metrics,
        "folds": fold_summaries,
        "epoch_history": last_epoch_history,
        "gat_top_edges": gat_top_edges,
        "pred_parquet_path": str(pred_path),
        "created_at": now,
    }
