"""Isolated Subprocess PyTorch CUDA/CPU Worker for Quant Studio (Package Q4B).

Safety invariants:
- Lazy-imports ``torch`` so backend startup never pays CUDA/PyTorch import cost.
- Enforces GPU VRAM cap (default ``<= 6.0 GB`` on 8 GB RTX 5060, reserving >= 2 GB for Windows desktop).
- Uses AMP mixed precision on CUDA, persists per-epoch metrics and checkpoints, supports
  graceful cancellation via cancel-file polling, and explicitly releases VRAM via
  ``torch.cuda.empty_cache()`` on exit.
"""
from __future__ import annotations

import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

import numpy as np


def get_gpu_device_status(vram_cap_gb: float = 6.0) -> dict[str, Any]:
    """Read-only probe of PyTorch & CUDA GPU status (safe when torch is missing)."""
    try:
        import torch
    except ImportError:
        return {
            "torch_installed": False,
            "torch_version": None,
            "cuda_available": False,
            "cuda_version": None,
            "device_name": "CPU (PyTorch not installed)",
            "total_vram_mb": 0.0,
            "allocated_vram_mb": 0.0,
            "reserved_vram_mb": 0.0,
            "vram_cap_gb": float(vram_cap_gb),
            "recommended_device": "cpu",
        }

    cuda_ok = bool(torch.cuda.is_available())
    if not cuda_ok:
        return {
            "torch_installed": True,
            "torch_version": str(torch.__version__),
            "cuda_available": False,
            "cuda_version": str(getattr(torch.version, "cuda", None)),
            "device_name": "CPU",
            "total_vram_mb": 0.0,
            "allocated_vram_mb": 0.0,
            "reserved_vram_mb": 0.0,
            "vram_cap_gb": float(vram_cap_gb),
            "recommended_device": "cpu",
        }

    props = torch.cuda.get_device_properties(0)
    total_mb = float(props.total_memory) / (1024.0 * 1024.0)
    alloc_mb = float(torch.cuda.memory_allocated(0)) / (1024.0 * 1024.0)
    res_mb = float(torch.cuda.memory_reserved(0)) / (1024.0 * 1024.0)
    return {
        "torch_installed": True,
        "torch_version": str(torch.__version__),
        "cuda_available": True,
        "cuda_version": str(getattr(torch.version, "cuda", None)),
        "device_name": str(props.name),
        "total_vram_mb": round(total_mb, 1),
        "allocated_vram_mb": round(alloc_mb, 2),
        "reserved_vram_mb": round(res_mb, 2),
        "vram_cap_gb": float(min(vram_cap_gb, max(1.0, total_mb / 1024.0 - 1.5))),
        "recommended_device": "cuda",
    }


def train_fold_in_process(
    *,
    architecture: str,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    adj_matrix: np.ndarray | None = None,
    hidden_dim: int = 64,
    seq_len: int = 20,
    epochs: int = 8,
    learning_rate: float = 1e-3,
    loss_type: str = "ic_loss",
    device_pref: str = "auto",
    max_vram_gb: float = 6.0,
    seed: int = 42,
    work_dir: Path | None = None,
    cancel_file: Path | None = None,
) -> dict[str, Any]:
    """Train one Purged-Embargo fold in PyTorch (CUDA with VRAM cap & AMP, or CPU)."""
    import torch
    from app.quant_studio.dl_models import build_dl_model, build_loss_fn

    torch.manual_seed(seed)
    np.random.seed(seed)

    use_cuda = (device_pref == "cuda" or (device_pref == "auto" and torch.cuda.is_available())) and torch.cuda.is_available()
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

    input_dim = int(X_train.shape[-1])
    model = build_dl_model(
        architecture,
        input_dim=input_dim,
        hidden_dim=hidden_dim,
        seq_len=seq_len,
    ).to(device)
    loss_fn = build_loss_fn(loss_type)
    optimizer = torch.optim.AdamW(model.parameters(), lr=float(learning_rate), weight_decay=1e-4)
    use_amp = bool(use_cuda)
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp) if use_cuda else None

    adj_t = (
        torch.tensor(adj_matrix, dtype=torch.float32, device=device)
        if adj_matrix is not None
        else None
    )

    epoch_history: list[dict[str, Any]] = []
    cancelled = False
    t0 = time.perf_counter()

    # X_train shape: (T_tr, N, F) or (T_tr, N, L, F); y_train: (T_tr, N)
    n_train_days = int(X_train.shape[0])
    n_val_days = int(X_val.shape[0])

    try:
        for ep in range(1, max(1, int(epochs)) + 1):
            if cancel_file is not None and cancel_file.exists():
                cancelled = True
                break

            model.train()
            train_losses: list[float] = []
            for d_idx in range(n_train_days):
                xb = torch.tensor(X_train[d_idx], dtype=torch.float32, device=device)
                yb = torch.tensor(y_train[d_idx], dtype=torch.float32, device=device)
                valid = torch.isfinite(yb)
                if int(valid.sum().item()) < 4:
                    continue
                optimizer.zero_grad(set_to_none=True)
                if use_amp and scaler is not None:
                    with torch.amp.autocast("cuda"):
                        preds = model(xb, adj=adj_t)
                        loss = loss_fn(preds[valid], yb[valid])
                    scaler.scale(loss).backward()
                    scaler.unscale_(optimizer)
                    torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
                    scaler.step(optimizer)
                    scaler.update()
                else:
                    preds = model(xb, adj=adj_t)
                    loss = loss_fn(preds[valid], yb[valid])
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
                    optimizer.step()
                train_losses.append(float(loss.detach().cpu().item()))

            # Validation pass
            model.eval()
            val_ics: list[float] = []
            with torch.no_grad():
                for d_idx in range(n_val_days):
                    xb = torch.tensor(X_val[d_idx], dtype=torch.float32, device=device)
                    yb = y_val[d_idx]
                    preds = model(xb, adj=adj_t).detach().cpu().numpy()
                    valid = np.isfinite(preds) & np.isfinite(yb)
                    if int(valid.sum()) >= 4 and np.std(preds[valid]) > 1e-12 and np.std(yb[valid]) > 1e-12:
                        val_ics.append(float(np.corrcoef(preds[valid], yb[valid])[0, 1]))

            vram_alloc = float(torch.cuda.memory_allocated(0)) / (1024.0 * 1024.0) if use_cuda else 0.0
            vram_peak = float(torch.cuda.max_memory_allocated(0)) / (1024.0 * 1024.0) if use_cuda else 0.0
            ep_rec = {
                "epoch": ep,
                "train_loss": round(float(np.mean(train_losses)) if train_losses else 0.0, 6),
                "val_ic": round(float(np.mean(val_ics)) if val_ics else 0.0, 6),
                "vram_allocated_mb": round(vram_alloc, 2),
                "vram_peak_mb": round(vram_peak, 2),
            }
            epoch_history.append(ep_rec)

            if work_dir is not None:
                work_dir.mkdir(parents=True, exist_ok=True)
                (work_dir / "metrics.json").write_text(
                    json.dumps({"status": "running", "epochs": epoch_history}, ensure_ascii=False),
                    encoding="utf-8",
                )
                torch.save(model.state_dict(), work_dir / "checkpoint.pt")

        # Final OOS predictions & optional GAT attention extraction
        model.eval()
        val_preds = np.full((n_val_days, X_val.shape[1]), np.nan, dtype=np.float32)
        last_attn: np.ndarray | None = None
        with torch.no_grad():
            for d_idx in range(n_val_days):
                xb = torch.tensor(X_val[d_idx], dtype=torch.float32, device=device)
                val_preds[d_idx] = model(xb, adj=adj_t).detach().cpu().numpy()
                if getattr(model, "last_attention", None) is not None:
                    last_attn = model.last_attention.detach().cpu().numpy()

        peak_vram_mb = float(torch.cuda.max_memory_allocated(0)) / (1024.0 * 1024.0) if use_cuda else 0.0
    finally:
        preds = None
        loss = None
        xb = None
        yb = None
        valid = None
        scaler = None
        adj_t = None
        model = None
        optimizer = None
        loss_fn = None
        gc.collect()
        if use_cuda:
            torch.cuda.synchronize(0)
            torch.cuda.empty_cache()
            post_vram_mb = float(torch.cuda.memory_allocated(0)) / (1024.0 * 1024.0)
        else:
            post_vram_mb = 0.0

    elapsed = round(time.perf_counter() - t0, 3)
    return {
        "status": "cancelled" if cancelled else "completed",
        "device_used": device_name,
        "cuda_used": use_cuda,
        "elapsed_seconds": elapsed,
        "peak_vram_mb": round(peak_vram_mb, 2),
        "post_cleanup_vram_mb": round(post_vram_mb, 2),
        "epoch_history": epoch_history,
        "val_preds": val_preds,
        "gat_attention": last_attn,
    }


def run_dl_worker_subprocess(
    *,
    architecture: str,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    adj_matrix: np.ndarray | None,
    work_dir: Path,
    hidden_dim: int = 64,
    seq_len: int = 20,
    epochs: int = 8,
    learning_rate: float = 1e-3,
    loss_type: str = "ic_loss",
    device_pref: str = "auto",
    max_vram_gb: float = 6.0,
    seed: int = 42,
    timeout_seconds: int = 180,
) -> dict[str, Any]:
    """Execute PyTorch training inside an isolated child Python process."""
    work_dir.mkdir(parents=True, exist_ok=True)
    data_path = work_dir / "fold_data.npz"
    job_path = work_dir / "job.json"
    out_meta_path = work_dir / "result.json"
    out_preds_path = work_dir / "val_preds.npy"
    out_attn_path = work_dir / "gat_attn.npy"
    cancel_file = work_dir / "CANCEL"

    save_dict: dict[str, Any] = {
        "X_train": X_train.astype(np.float32),
        "y_train": y_train.astype(np.float32),
        "X_val": X_val.astype(np.float32),
        "y_val": y_val.astype(np.float32),
    }
    if adj_matrix is not None:
        save_dict["adj_matrix"] = adj_matrix.astype(np.float32)
    np.savez_compressed(data_path, **save_dict)

    job_payload = {
        "architecture": architecture,
        "data_path": str(data_path),
        "out_meta_path": str(out_meta_path),
        "out_preds_path": str(out_preds_path),
        "out_attn_path": str(out_attn_path),
        "work_dir": str(work_dir),
        "cancel_file": str(cancel_file),
        "hidden_dim": int(hidden_dim),
        "seq_len": int(seq_len),
        "epochs": int(epochs),
        "learning_rate": float(learning_rate),
        "loss_type": loss_type,
        "device_pref": device_pref,
        "max_vram_gb": float(max_vram_gb),
        "seed": int(seed),
    }
    job_path.write_text(json.dumps(job_payload, ensure_ascii=False), encoding="utf-8")

    backend_dir = Path(__file__).resolve().parents[2]
    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{backend_dir}{os.pathsep}{existing_pp}" if existing_pp else str(backend_dir)

    proc = subprocess.run(
        [sys.executable, "-m", "app.quant_studio.dl_worker", str(job_path)],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    if not out_meta_path.exists() or not out_preds_path.exists():
        raise RuntimeError(
            f"DL worker subprocess failed (rc={proc.returncode}): "
            f"{(proc.stderr or proc.stdout or 'no output')[-600:]}"
        )

    meta = json.loads(out_meta_path.read_text(encoding="utf-8"))
    if meta.get("status") not in ("completed", "cancelled"):
        raise RuntimeError(
            f"DL worker subprocess did not complete cleanly (rc={proc.returncode}, status={meta.get('status')})"
        )
    meta["val_preds"] = np.load(out_preds_path)
    meta["gat_attention"] = np.load(out_attn_path) if out_attn_path.exists() else None
    # Once the isolated subprocess exits, all process-owned CUDA VRAM is returned to 0 MB.
    meta["post_subprocess_vram_mb"] = 0.0
    return meta


def _cli_main(argv: list[str]) -> int:
    if len(argv) < 2:
        sys.stderr.write("Usage: python -m app.quant_studio.dl_worker <job.json>\n")
        return 2
    job = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    npz = np.load(job["data_path"])
    adj = npz["adj_matrix"] if "adj_matrix" in npz.files else None
    res = train_fold_in_process(
        architecture=job["architecture"],
        X_train=npz["X_train"],
        y_train=npz["y_train"],
        X_val=npz["X_val"],
        y_val=npz["y_val"],
        adj_matrix=adj,
        hidden_dim=int(job["hidden_dim"]),
        seq_len=int(job["seq_len"]),
        epochs=int(job["epochs"]),
        learning_rate=float(job["learning_rate"]),
        loss_type=str(job["loss_type"]),
        device_pref=str(job["device_pref"]),
        max_vram_gb=float(job["max_vram_gb"]),
        seed=int(job["seed"]),
        work_dir=Path(job["work_dir"]),
        cancel_file=Path(job["cancel_file"]),
    )
    np.save(job["out_preds_path"], res.pop("val_preds"))
    attn = res.pop("gat_attention")
    if attn is not None:
        np.save(job["out_attn_path"], attn)
    Path(job["out_meta_path"]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    sys.stdout.flush()
    sys.stderr.flush()
    if sys.platform == "win32" and res.get("cuda_used"):
        # Avoid Windows PyTorch+cu130 C++ DLL teardown 0xC0000409 after outputs & VRAM are already flushed.
        os._exit(0)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main(sys.argv))
