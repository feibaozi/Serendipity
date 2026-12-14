"""Direction 6b: Decision-Focused Learning (DFL) End-to-End Net-of-Cost Differentiable Portfolio (Q6E).

Architecture & Guardrails (ADR-19 / ADR-20):
- PyTorch CUDA/CPU end-to-end differentiable portfolio optimization inside an isolated
  subprocess (VRAM capped `<= 6.0 GB`, `0.0 MB` host VRAM after exit).
- Directly maximizes Differentiable Net-of-Cost Sharpe:
    `r_net[t] = w_t^T r_{t+1} - c * ||w_t - w_{t-1}||_1`
    with differentiable simplex + `max_single_weight` cap projection and learnable
    soft-persistence blending so raising turnover cost `c` monotonically reduces turnover.
- Strictly uses Q4A ``PurgedEmbargoSplitter`` & ``TrainOnlyFeatureScaler`` (zero leakage).
- Enforces ADR-19 short-sample guard: ``trading_days < 250`` -> ``not_for_live_paper=True``
  and registered in ``quant_ml_model_v1`` so ``deploy_paper_portfolio`` hard-blocks with 403.
"""
from __future__ import annotations

import gc
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Literal
import uuid

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.contracts import classify_sample_adequacy
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.dl_worker import get_gpu_device_status
from app.quant_studio.ml_splitter import PurgedEmbargoSplitter, TrainOnlyFeatureScaler


DEFAULT_DFL_VRAM_CAP_GB = 6.0


class DflTrainConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="DFL Net-Sharpe Prototype", min_length=1, max_length=120)
    feature_columns: list[str] = Field(
        default_factory=lambda: ["ret_1d", "turnover_free", "pb", "pe_ttm"],
        min_length=1,
        max_length=32,
    )
    universe_id: str = Field(default="HS300", max_length=64)
    max_stocks: int = Field(default=60, ge=5, le=500)
    hidden_dim: int = Field(default=32, ge=8, le=256)
    max_single_weight: float = Field(default=0.10, gt=0.01, le=0.50)
    turnover_cost_bps: float = Field(default=15.0, ge=0.0, le=500.0)
    concentration_lambda: float = Field(default=0.05, ge=0.0, le=5.0)
    epochs: int = Field(default=25, ge=2, le=200)
    learning_rate: float = Field(default=0.02, gt=1e-5, le=0.5)
    n_splits: int = Field(default=3, ge=2, le=6)
    purge_days: int = Field(default=2, ge=1, le=20)
    embargo_days: int = Field(default=2, ge=0, le=20)
    device_pref: Literal["auto", "cuda", "cpu"] = "auto"
    max_vram_gb: float = Field(default=DEFAULT_DFL_VRAM_CAP_GB, ge=1.0, le=6.0)
    seed: int = Field(default=42)
    start_date: str | None = None
    end_date: str | None = None
    register_in_db: bool = True


def _build_dfl_net_and_train(
    *,
    X_train: np.ndarray,
    R_train: np.ndarray,
    M_train: np.ndarray,
    X_val: np.ndarray,
    R_val: np.ndarray,
    M_val: np.ndarray,
    hidden_dim: int,
    max_single_weight: float,
    turnover_cost_bps: float,
    concentration_lambda: float,
    epochs: int,
    learning_rate: float,
    device_pref: str,
    max_vram_gb: float,
    seed: int,
) -> dict[str, Any]:
    """Train one Purged-Embargo DFL fold in PyTorch (CUDA AMP/FP32 or CPU)."""
    import torch
    import torch.nn as nn

    torch.manual_seed(seed)
    np.random.seed(seed)

    use_cuda = (
        (device_pref == "cuda" or (device_pref == "auto" and torch.cuda.is_available()))
        and torch.cuda.is_available()
    )
    device = torch.device("cuda:0" if use_cuda else "cpu")
    device_name = str(torch.cuda.get_device_name(0)) if use_cuda else "cpu"

    if use_cuda:
        props = torch.cuda.get_device_properties(0)
        total_gb = float(props.total_memory) / (1024.0 ** 3)
        cap_gb = min(float(max_vram_gb), max(1.0, total_gb - 1.5))
        frac = max(0.1, min(0.85, cap_gb / max(total_gb, 1e-6)))
        try:
            torch.cuda.set_per_process_memory_fraction(frac, device=0)
        except Exception:
            pass
        torch.cuda.reset_peak_memory_stats(0)

    n_assets = int(X_train.shape[1])
    n_features = int(X_train.shape[2])
    eff_cap = max(float(max_single_weight), 1.05 / max(1, n_assets))
    cost_rate = float(turnover_cost_bps) / 10000.0

    class DflPortfolioNet(nn.Module):
        def __init__(self, f_dim: int, h_dim: int) -> None:
            super().__init__()
            self.net = nn.Sequential(
                nn.Linear(f_dim, h_dim),
                nn.GELU(),
                nn.Linear(h_dim, 1),
            )
            # Learnable persistence logit controls smooth turnover inertia w_t = (1-a)*w_raw + a*w_{t-1}
            self.persistence_logit = nn.Parameter(torch.tensor(0.0, dtype=torch.float32))
            self.log_temp = nn.Parameter(torch.tensor(0.0, dtype=torch.float32))

        def project_capped_simplex(self, w: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
            w = w * mask
            w = w / (w.sum(dim=-1, keepdim=True) + 1e-8)
            # Differentiable iterative projection onto {w <= eff_cap, sum(w) = 1}
            for _ in range(4):
                excess = torch.clamp(w - eff_cap, min=0.0).sum(dim=-1, keepdim=True)
                w = torch.clamp(w, max=eff_cap)
                room = torch.clamp(eff_cap - w, min=0.0) * mask
                room_sum = room.sum(dim=-1, keepdim=True) + 1e-8
                w = w + excess * (room / room_sum)
            return w / (w.sum(dim=-1, keepdim=True) + 1e-8)

        def forward(self, x_seq: torch.Tensor, mask_seq: torch.Tensor) -> torch.Tensor:
            # x_seq: (T, N, F), mask_seq: (T, N)
            raw_scores = self.net(x_seq).squeeze(-1)  # (T, N)
            temp = torch.clamp(torch.exp(self.log_temp), min=0.2, max=5.0)
            masked_scores = raw_scores / temp + (1.0 - mask_seq) * (-1e4)
            w_raw = torch.softmax(masked_scores, dim=-1)
            w_raw = self.project_capped_simplex(w_raw, mask_seq)

            alpha = torch.sigmoid(self.persistence_logit) * 0.92
            t_len = x_seq.shape[0]
            w_list = [w_raw[0]]
            for t in range(1, t_len):
                w_blend = (1.0 - alpha) * w_raw[t] + alpha * w_list[-1]
                w_list.append(self.project_capped_simplex(w_blend, mask_seq[t]))
            return torch.stack(w_list, dim=0)

    def _compute_metrics(w_seq: torch.Tensor, r_seq: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        gross_ret = (w_seq * r_seq).sum(dim=-1)  # (T,)
        if w_seq.shape[0] >= 2:
            turn = torch.abs(w_seq[1:] - w_seq[:-1]).sum(dim=-1)
            turn_full = torch.cat([torch.zeros(1, device=w_seq.device, dtype=w_seq.dtype), turn], dim=0)
        else:
            turn_full = torch.zeros_like(gross_ret)
        net_ret = gross_ret - cost_rate * turn_full
        conc = (w_seq * w_seq).sum(dim=-1).mean()
        mu = net_ret.mean()
        sd = torch.sqrt(net_ret.var(unbiased=False) + 1e-8)
        net_sharpe = mu / (sd + 1e-4)
        # Explicit differentiable cost-aware objective
        loss = -net_sharpe + (cost_rate * 25.0) * turn_full.mean() + float(concentration_lambda) * conc
        return loss, net_ret, turn_full, net_sharpe

    t0 = time.perf_counter()
    model = DflPortfolioNet(n_features, int(hidden_dim)).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=float(learning_rate), weight_decay=1e-4)

    xt = torch.tensor(X_train, dtype=torch.float32, device=device)
    rt = torch.tensor(R_train, dtype=torch.float32, device=device)
    mt = torch.tensor(M_train, dtype=torch.float32, device=device)

    xv = torch.tensor(X_val, dtype=torch.float32, device=device)
    rv = torch.tensor(R_val, dtype=torch.float32, device=device)
    mv = torch.tensor(M_val, dtype=torch.float32, device=device)

    peak_vram_mb = 0.0
    post_vram_mb = 0.0
    try:
        model.train()
        for _ in range(max(1, int(epochs))):
            optimizer.zero_grad(set_to_none=True)
            w_tr = model(xt, mt)
            loss, _, _, _ = _compute_metrics(w_tr, rt)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            optimizer.step()

        model.eval()
        with torch.no_grad():
            w_val = model(xv, mv)
            _, net_val, turn_val, sharpe_val = _compute_metrics(w_val, rv)
            gross_val = (w_val * rv).sum(dim=-1)
            net_np = net_val.detach().cpu().numpy().astype(np.float64)
            gross_np = gross_val.detach().cpu().numpy().astype(np.float64)
            turn_np = turn_val.detach().cpu().numpy().astype(np.float64)
            w_val_np = w_val.detach().cpu().numpy().astype(np.float64)
            persistence_val = float(torch.sigmoid(model.persistence_logit).item() * 0.92)

        if use_cuda:
            peak_vram_mb = round(float(torch.cuda.max_memory_allocated(0)) / (1024.0 * 1024.0), 2)
    finally:
        del model, optimizer, xt, rt, mt, xv, rv, mv
        gc.collect()
        if use_cuda:
            torch.cuda.empty_cache()
            post_vram_mb = round(float(torch.cuda.memory_allocated(0)) / (1024.0 * 1024.0), 2)

    elapsed = round(time.perf_counter() - t0, 3)
    ann_net_sharpe = (
        float(np.mean(net_np) / max(float(np.std(net_np, ddof=1)), 1e-8) * math.sqrt(252.0))
        if len(net_np) >= 2
        else 0.0
    )
    avg_turnover = float(np.mean(turn_np[1:])) if len(turn_np) >= 2 else 0.0
    max_weight_obs = float(np.max(w_val_np)) if w_val_np.size > 0 else 0.0

    return {
        "device": str(device),
        "device_name": device_name,
        "elapsed_seconds": elapsed,
        "peak_vram_mb": peak_vram_mb,
        "post_cleanup_vram_mb": post_vram_mb,
        "oos_net_returns": net_np.tolist(),
        "oos_gross_returns": gross_np.tolist(),
        "oos_avg_turnover": round(avg_turnover, 6),
        "oos_net_sharpe_annual": round(ann_net_sharpe, 4),
        "max_observed_weight": round(max_weight_obs, 6),
        "learned_persistence": round(persistence_val, 4),
        "last_weights": [round(float(v), 6) for v in w_val_np[-1].tolist()] if w_val_np.shape[0] > 0 else [],
    }


def _run_dfl_fold_subprocess(
    *,
    X_train: np.ndarray,
    R_train: np.ndarray,
    M_train: np.ndarray,
    X_val: np.ndarray,
    R_val: np.ndarray,
    M_val: np.ndarray,
    cfg: DflTrainConfig,
    seed: int,
    timeout_seconds: float = 300.0,
) -> dict[str, Any]:
    tmp_dir = Path(tempfile.mkdtemp(prefix="dfl_worker_"))
    backend_root = Path(__file__).resolve().parents[2]
    try:
        npz_path = tmp_dir / "fold_data.npz"
        job_path = tmp_dir / "dfl_job.json"
        out_path = tmp_dir / "dfl_out.json"
        np.savez(
            npz_path,
            X_train=X_train.astype(np.float32),
            R_train=R_train.astype(np.float32),
            M_train=M_train.astype(np.float32),
            X_val=X_val.astype(np.float32),
            R_val=R_val.astype(np.float32),
            M_val=M_val.astype(np.float32),
        )
        job_path.write_text(
            json.dumps(
                {
                    "npz_path": str(npz_path),
                    "out_path": str(out_path),
                    "hidden_dim": cfg.hidden_dim,
                    "max_single_weight": cfg.max_single_weight,
                    "turnover_cost_bps": cfg.turnover_cost_bps,
                    "concentration_lambda": cfg.concentration_lambda,
                    "epochs": cfg.epochs,
                    "learning_rate": cfg.learning_rate,
                    "device_pref": cfg.device_pref,
                    "max_vram_gb": cfg.max_vram_gb,
                    "seed": int(seed),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        env = os.environ.copy()
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(backend_root) + (os.pathsep + existing_pp if existing_pp else "")
        proc = subprocess.run(
            [sys.executable, "-m", "app.quant_studio.dfl_portfolio", str(job_path)],
            cwd=str(backend_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip()[-1200:]
            raise RuntimeError(f"DFL worker subprocess failed (exit={proc.returncode}): {tail}")
        res = json.loads(out_path.read_text(encoding="utf-8"))
        res["isolated_subprocess"] = True
        host_gpu = get_gpu_device_status(vram_cap_gb=cfg.max_vram_gb)
        res["post_exit_host_vram_mb"] = float(host_gpu.get("allocated_vram_mb", 0.0))
        return res
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _panel_to_dfl_tensors(
    panel: pl.DataFrame,
    feature_columns: list[str],
    max_stocks: int,
) -> tuple[list[str], list[str], np.ndarray, np.ndarray, np.ndarray]:
    """Convert PIT panel to aligned (T, N, F) features, next-day returns (T, N), and tradable mask (T, N)."""
    avail_cols = [c for c in feature_columns if c in panel.columns]
    if not avail_cols:
        raise ValueError(f"None of requested feature_columns {feature_columns} exist in panel")

    price_col = "hfq_close" if "hfq_close" in panel.columns else "close"
    df = (
        panel.sort(["instrument_id", "trade_day"])
        .with_columns(
            (pl.col(price_col).shift(-1).over("instrument_id") / pl.col(price_col) - 1.0).alias("_next_ret")
        )
        .filter(pl.col("_next_ret").is_finite())
    )
    # Pick top `max_stocks` instruments by observation count
    top_insts = (
        df.group_by("instrument_id")
        .len()
        .sort(["len", "instrument_id"], descending=[True, False])
        .head(int(max_stocks))["instrument_id"]
        .to_list()
    )
    df = df.filter(pl.col("instrument_id").is_in(top_insts))
    days = sorted(df["trade_day"].unique().to_list())
    insts = sorted(top_insts)
    t_len, n_len, f_len = len(days), len(insts), len(avail_cols)
    if t_len < 15 or n_len < 4:
        raise ValueError(f"Insufficient DFL tensor size (T={t_len}, N={n_len})")

    day_idx = {d: i for i, d in enumerate(days)}
    inst_idx = {s: j for j, s in enumerate(insts)}
    X = np.zeros((t_len, n_len, f_len), dtype=np.float32)
    R = np.zeros((t_len, n_len), dtype=np.float32)
    M = np.zeros((t_len, n_len), dtype=np.float32)

    sel_cols = ["trade_day", "instrument_id", "_next_ret"] + avail_cols
    for row in df.select(sel_cols).iter_rows():
        ti = day_idx[row[0]]
        ni = inst_idx[row[1]]
        r_val = float(row[2]) if row[2] is not None and math.isfinite(float(row[2])) else 0.0
        R[ti, ni] = float(np.clip(r_val, -0.25, 0.25))
        M[ti, ni] = 1.0
        for fi, v in enumerate(row[3:]):
            fv = float(v) if v is not None and math.isfinite(float(v)) else 0.0
            X[ti, ni, fi] = fv

    return days, insts, X, R, M


def train_dfl_portfolio(
    cfg: DflTrainConfig,
    *,
    quant_config: QuantStudioConfig | None = None,
    tensors_override: tuple[list[str], list[str], np.ndarray, np.ndarray, np.ndarray] | None = None,
    use_subprocess: bool = True,
) -> dict[str, Any]:
    """Train DFL net-of-cost differentiable portfolio model under PurgedEmbargo CV + ADR-19 guard."""
    if tensors_override is not None:
        days, insts, X, R, M = tensors_override
    else:
        qcfg = quant_config or get_quant_config()
        provider = QdcDuckDbPanelProvider(qcfg)
        cols = list(dict.fromkeys(["trade_day", "instrument_id", "close", "hfq_close"] + cfg.feature_columns))
        panel = provider.get_panel(
            start_date=cfg.start_date,
            end_date=cfg.end_date,
            columns=cols,
        )
        if panel.is_empty():
            raise ValueError("PIT panel is empty; refresh PIT panels before training DFL portfolio.")
        days, insts, X, R, M = _panel_to_dfl_tensors(panel, cfg.feature_columns, cfg.max_stocks)

    t_len = len(days)
    day_to_idx = {d: i for i, d in enumerate(days)}
    horizon_days = max(1, int(cfg.purge_days))
    eff_embargo = max(horizon_days, int(cfg.embargo_days))
    gap = max(horizon_days + 1, eff_embargo + 1)
    # Choose valid chronological train/val window sizes respecting n_splits
    val_days = max(8, min(25, (t_len - gap - 15) // max(1, cfg.n_splits)))
    train_days = max(15, min(60, t_len - gap - val_days))
    step_days = max(5, val_days)
    splitter = PurgedEmbargoSplitter(
        train_days=train_days,
        val_days=val_days,
        step_days=step_days,
        horizon_days=horizon_days,
        embargo_days=eff_embargo,
        mode="expanding",
    )
    folds = splitter.split(days)[: cfg.n_splits]

    fold_reports: list[dict[str, Any]] = []
    oos_net_all: list[float] = []
    oos_turn_list: list[float] = []
    peak_vram_max = 0.0
    post_exit_vram_max = 0.0
    device_used = "cpu"
    device_name = "cpu"

    for fold in folds:
        tr_idx = [day_to_idx[d] for d in fold.train_days]
        va_idx = [day_to_idx[d] for d in fold.val_days]

        # Strict Train-Only Feature Scaling (zero validation leakage!)
        scaler = TrainOnlyFeatureScaler()
        x_tr_flat = X[tr_idx].reshape(-1, X.shape[-1])
        x_va_flat = X[va_idx].reshape(-1, X.shape[-1])
        scaler.fit(x_tr_flat)
        x_tr_scaled = scaler.transform(x_tr_flat).reshape(len(tr_idx), X.shape[1], X.shape[2])
        x_va_scaled = scaler.transform(x_va_flat).reshape(len(va_idx), X.shape[1], X.shape[2])

        if use_subprocess:
            res = _run_dfl_fold_subprocess(
                X_train=x_tr_scaled,
                R_train=R[tr_idx],
                M_train=M[tr_idx],
                X_val=x_va_scaled,
                R_val=R[va_idx],
                M_val=M[va_idx],
                cfg=cfg,
                seed=cfg.seed + fold.fold_id,
            )
        else:
            res = _build_dfl_net_and_train(
                X_train=x_tr_scaled,
                R_train=R[tr_idx],
                M_train=M[tr_idx],
                X_val=x_va_scaled,
                R_val=R[va_idx],
                M_val=M[va_idx],
                hidden_dim=cfg.hidden_dim,
                max_single_weight=cfg.max_single_weight,
                turnover_cost_bps=cfg.turnover_cost_bps,
                concentration_lambda=cfg.concentration_lambda,
                epochs=cfg.epochs,
                learning_rate=cfg.learning_rate,
                device_pref=cfg.device_pref,
                max_vram_gb=cfg.max_vram_gb,
                seed=cfg.seed + fold.fold_id,
            )
            res["isolated_subprocess"] = False
            res["post_exit_host_vram_mb"] = 0.0

        device_used = str(res.get("device", "cpu"))
        device_name = str(res.get("device_name", "cpu"))
        peak_vram_max = max(peak_vram_max, float(res.get("peak_vram_mb", 0.0)))
        post_exit_vram_max = max(post_exit_vram_max, float(res.get("post_exit_host_vram_mb", 0.0)))
        oos_net_all.extend(res["oos_net_returns"])
        oos_turn_list.append(float(res["oos_avg_turnover"]))
        fold_reports.append(
            {
                "fold_id": fold.fold_id,
                "train_days": len(tr_idx),
                "val_days": len(va_idx),
                "oos_net_sharpe_annual": res["oos_net_sharpe_annual"],
                "oos_avg_turnover": res["oos_avg_turnover"],
                "max_observed_weight": res["max_observed_weight"],
                "learned_persistence": res["learned_persistence"],
                "peak_vram_mb": res["peak_vram_mb"],
                "elapsed_seconds": res["elapsed_seconds"],
            }
        )

    net_arr = np.asarray(oos_net_all, dtype=np.float64)
    overall_sharpe = (
        float(np.mean(net_arr) / max(float(np.std(net_arr, ddof=1)), 1e-8) * math.sqrt(252.0))
        if len(net_arr) >= 2
        else 0.0
    )
    avg_turnover = float(np.mean(oos_turn_list)) if oos_turn_list else 0.0

    adequacy = classify_sample_adequacy(t_len)
    not_for_live_paper = bool(t_len < 250 or adequacy["level"] == "short_sample_prototype")

    model_id = f"dfl_{uuid.uuid4().hex[:10]}"
    train_run_id = f"dflrun_{uuid.uuid4().hex[:10]}"
    now_iso = utc_now_iso()

    if cfg.register_in_db:
        meta_obj = {
            "sub_family": "dfl_net_sharpe_portfolio",
            "turnover_cost_bps": cfg.turnover_cost_bps,
            "max_single_weight": cfg.max_single_weight,
            "concentration_lambda": cfg.concentration_lambda,
            "oos_net_sharpe_annual": round(overall_sharpe, 4),
            "oos_avg_turnover": round(avg_turnover, 6),
        }
        conn = get_conn()
        try:
            conn.execute(
                """
                INSERT INTO quant_ml_model_v1 (
                    model_id, name, model_family, active_version, feature_ids_json,
                    target_horizon, sample_adequacy, not_for_live_paper, status,
                    meta_json, created_at, updated_at
                ) VALUES (?, ?, 'mlp', 'v1', ?, 1, ?, ?, 'prototype', ?, ?, ?)
                """,
                (
                    model_id,
                    cfg.name.strip(),
                    json.dumps(cfg.feature_columns, ensure_ascii=False),
                    adequacy["level"],
                    1 if not_for_live_paper else 0,
                    json.dumps(meta_obj, ensure_ascii=False),
                    now_iso,
                    now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO quant_ml_train_run_v1 (
                    train_run_id, model_id, model_version, device, trading_days, fold_count,
                    oos_rank_ic, oos_rank_icir, peak_vram_mb, metrics_json,
                    sample_adequacy, not_for_live_paper, status, created_at, finished_at
                ) VALUES (?, ?, 'v1', ?, ?, ?, NULL, ?, ?, ?, ?, ?, 'succeeded', ?, ?)
                """,
                (
                    train_run_id,
                    model_id,
                    device_used,
                    t_len,
                    len(folds),
                    round(overall_sharpe, 4),
                    round(peak_vram_max, 2),
                    json.dumps(
                        {
                            "oos_net_sharpe_annual": round(overall_sharpe, 4),
                            "oos_avg_turnover": round(avg_turnover, 6),
                            "turnover_cost_bps": cfg.turnover_cost_bps,
                            "folds": fold_reports,
                        },
                        ensure_ascii=False,
                    ),
                    adequacy["level"],
                    1 if not_for_live_paper else 0,
                    now_iso,
                    now_iso,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    return {
        "status": "succeeded",
        "model_id": model_id,
        "train_run_id": train_run_id,
        "name": cfg.name.strip(),
        "sub_family": "dfl_net_sharpe_portfolio",
        "device": device_used,
        "device_name": device_name,
        "trading_days": t_len,
        "instrument_count": len(insts),
        "fold_count": len(folds),
        "turnover_cost_bps": cfg.turnover_cost_bps,
        "max_single_weight": cfg.max_single_weight,
        "oos_net_sharpe_annual": round(overall_sharpe, 4),
        "oos_avg_turnover": round(avg_turnover, 6),
        "peak_vram_mb": round(peak_vram_max, 2),
        "post_exit_host_vram_mb": round(post_exit_vram_max, 2),
        "folds": fold_reports,
        "sample_adequacy": adequacy,
        "not_for_live_paper": not_for_live_paper,
        "adr_note": (
            "严格遵守 ADR-19/ADR-20：走 PurgedEmbargoSplitter 防泄漏切分；"
            "当前样本 < 250 日强标 short_sample_prototype 且禁止一键部署盘后模拟盘。"
            if not_for_live_paper
            else "已满足样本充分度，仍需人工审阅后方可部署模拟盘。"
        ),
        "created_at": now_iso,
    }


def _dfl_worker_cli_main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python -m app.quant_studio.dfl_portfolio <job_json>")
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    data = np.load(job["npz_path"])
    res = _build_dfl_net_and_train(
        X_train=data["X_train"],
        R_train=data["R_train"],
        M_train=data["M_train"],
        X_val=data["X_val"],
        R_val=data["R_val"],
        M_val=data["M_val"],
        hidden_dim=int(job["hidden_dim"]),
        max_single_weight=float(job["max_single_weight"]),
        turnover_cost_bps=float(job["turnover_cost_bps"]),
        concentration_lambda=float(job["concentration_lambda"]),
        epochs=int(job["epochs"]),
        learning_rate=float(job["learning_rate"]),
        device_pref=str(job["device_pref"]),
        max_vram_gb=float(job["max_vram_gb"]),
        seed=int(job["seed"]),
    )
    Path(job["out_path"]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    _dfl_worker_cli_main()
