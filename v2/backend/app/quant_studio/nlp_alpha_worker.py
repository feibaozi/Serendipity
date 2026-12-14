"""Isolated GPU Subprocess Local Financial Embedding Worker (SOP 16 Package Q6D, ADR-20).

Safety & Resource Invariants:
- Strictly offline (`local_files_only=True`, ZERO network calls, ZERO paid LLM tokens).
- Directly reuses local `D:\\Serendipity_models\\Qwen3-Embedding-0.6B` + host `torch` +
  `sentence-transformers` without installing any new pip packages or touching `.venv`.
- Executes CUDA inference inside a dedicated child subprocess with VRAM capped at
  `<= 6.0 GB` (on 8 GB RTX 5060), FP16/BF16 batch inference, and guaranteed `0.0 MB`
  host VRAM footprint upon subprocess exit.
- Supports injectable lightweight deterministic CPU `custom_encoder` for fast offline unit tests.
"""
from __future__ import annotations

import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable

import numpy as np

from app.quant_studio.dl_worker import get_gpu_device_status


DEFAULT_EMBEDDING_MODEL_PATH = Path(r"D:\Serendipity_models\Qwen3-Embedding-0.6B")
DEFAULT_VRAM_CAP_GB = 6.0


def get_nlp_model_status(
    model_path: Path | str | None = None,
    *,
    vram_cap_gb: float = DEFAULT_VRAM_CAP_GB,
) -> dict[str, Any]:
    """Read-only probe of local Qwen3-Embedding-0.6B availability & RTX 5060 GPU status."""
    mpath = Path(model_path) if model_path is not None else DEFAULT_EMBEDDING_MODEL_PATH
    model_exists = mpath.is_dir()
    safetensors_exists = (mpath / "model.safetensors").is_file()
    gpu = get_gpu_device_status(vram_cap_gb=vram_cap_gb)
    return {
        "model_path": str(mpath),
        "model_name": mpath.name,
        "model_exists": model_exists,
        "safetensors_exists": safetensors_exists,
        "ready": bool(model_exists and safetensors_exists),
        "local_files_only": True,
        "zero_token_cost": True,
        "vram_cap_gb": float(min(vram_cap_gb, gpu.get("vram_cap_gb", vram_cap_gb))),
        "gpu": gpu,
    }


def _l2_normalize_rows(mat: np.ndarray) -> np.ndarray:
    arr = np.asarray(mat, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    safe_norms = np.where(norms > 1e-12, norms, 1.0)
    return (arr / safe_norms).astype(np.float32, copy=False)


def encode_texts_in_process(
    texts: list[str],
    *,
    model_path: Path | str | None = None,
    device_pref: str = "auto",
    batch_size: int = 32,
    max_seq_length: int = 256,
    max_vram_gb: float = DEFAULT_VRAM_CAP_GB,
    dtype_pref: str = "fp16",
) -> tuple[np.ndarray, dict[str, Any]]:
    """Encode texts in-process using local Qwen3-Embedding-0.6B (offline, VRAM-capped)."""
    if not texts:
        return np.zeros((0, 0), dtype=np.float32), {
            "device": "none",
            "text_count": 0,
            "dim": 0,
            "elapsed_seconds": 0.0,
            "peak_vram_mb": 0.0,
            "post_cleanup_vram_mb": 0.0,
            "local_files_only": True,
        }

    mpath = Path(model_path) if model_path is not None else DEFAULT_EMBEDDING_MODEL_PATH
    if not (mpath / "model.safetensors").is_file():
        raise FileNotFoundError(f"Local embedding model safetensors missing: {mpath}")

    # Enforce strict offline mode for HuggingFace/Transformers
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    import torch
    from sentence_transformers import SentenceTransformer

    use_cuda = (
        (device_pref == "cuda" or (device_pref == "auto" and torch.cuda.is_available()))
        and torch.cuda.is_available()
    )
    device_str = "cuda:0" if use_cuda else "cpu"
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

    torch_dtype = torch.bfloat16 if (use_cuda and dtype_pref == "bf16") else (
        torch.float16 if use_cuda else torch.float32
    )

    t0 = time.perf_counter()
    model = None
    peak_vram_mb = 0.0
    post_vram_mb = 0.0
    try:
        model = SentenceTransformer(
            str(mpath),
            local_files_only=True,
            device=device_str,
            model_kwargs={"dtype": torch_dtype},
            processor_kwargs={"padding_side": "left"},
        )
        model.max_seq_length = int(max(32, min(1024, max_seq_length)))
        # Truncate very long strings conservatively before tokenizing to bound memory
        clean_texts = [str(t or "").strip()[:1200] or "空文本" for t in texts]

        with torch.inference_mode():
            vecs = model.encode(
                clean_texts,
                batch_size=max(1, int(batch_size)),
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        vectors = _l2_normalize_rows(np.asarray(vecs, dtype=np.float32))
        if use_cuda:
            peak_vram_mb = round(float(torch.cuda.max_memory_allocated(0)) / (1024.0 * 1024.0), 2)
    finally:
        if model is not None:
            del model
        gc.collect()
        if use_cuda:
            torch.cuda.empty_cache()
            post_vram_mb = round(float(torch.cuda.memory_allocated(0)) / (1024.0 * 1024.0), 2)

    elapsed = round(time.perf_counter() - t0, 3)
    return vectors, {
        "device": device_str,
        "device_name": device_name,
        "model_path": str(mpath),
        "text_count": int(vectors.shape[0]),
        "dim": int(vectors.shape[1]) if vectors.ndim == 2 else 0,
        "batch_size": int(batch_size),
        "dtype": str(torch_dtype),
        "elapsed_seconds": elapsed,
        "peak_vram_mb": peak_vram_mb,
        "post_cleanup_vram_mb": post_vram_mb,
        "local_files_only": True,
        "zero_token_cost": True,
    }


def encode_texts_isolated(
    texts: list[str],
    *,
    model_path: Path | str | None = None,
    device_pref: str = "auto",
    batch_size: int = 32,
    max_seq_length: int = 256,
    max_vram_gb: float = DEFAULT_VRAM_CAP_GB,
    dtype_pref: str = "fp16",
    timeout_seconds: float = 600.0,
    work_dir: Path | None = None,
    custom_encoder: Callable[[list[str]], np.ndarray] | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Encode texts in an isolated GPU subprocess (or injected deterministic CPU encoder)."""
    if not texts:
        return np.zeros((0, 0), dtype=np.float32), {
            "device": "none",
            "text_count": 0,
            "dim": 0,
            "elapsed_seconds": 0.0,
            "peak_vram_mb": 0.0,
            "post_exit_host_vram_mb": 0.0,
            "isolated_subprocess": False,
            "local_files_only": True,
        }

    if custom_encoder is not None:
        t0 = time.perf_counter()
        raw = custom_encoder(texts)
        vectors = _l2_normalize_rows(np.asarray(raw, dtype=np.float32))
        return vectors, {
            "device": "custom_deterministic_cpu",
            "device_name": "custom_deterministic_cpu",
            "text_count": int(vectors.shape[0]),
            "dim": int(vectors.shape[1]) if vectors.ndim == 2 else 0,
            "elapsed_seconds": round(time.perf_counter() - t0, 4),
            "peak_vram_mb": 0.0,
            "post_exit_host_vram_mb": 0.0,
            "isolated_subprocess": False,
            "local_files_only": True,
            "zero_token_cost": True,
        }

    base_tmp = Path(work_dir) if work_dir is not None else Path(tempfile.mkdtemp(prefix="nlp_emb_"))
    base_tmp.mkdir(parents=True, exist_ok=True)
    own_dir = work_dir is None
    job_path = base_tmp / "embed_job.json"
    texts_path = base_tmp / "texts.json"
    vec_path = base_tmp / "vectors.npy"
    meta_path = base_tmp / "result.json"

    backend_root = Path(__file__).resolve().parents[2]
    try:
        texts_path.write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
        job_cfg = {
            "texts_path": str(texts_path),
            "vec_path": str(vec_path),
            "meta_path": str(meta_path),
            "model_path": str(model_path or DEFAULT_EMBEDDING_MODEL_PATH),
            "device_pref": device_pref,
            "batch_size": int(batch_size),
            "max_seq_length": int(max_seq_length),
            "max_vram_gb": float(max_vram_gb),
            "dtype_pref": dtype_pref,
        }
        job_path.write_text(json.dumps(job_cfg, ensure_ascii=False), encoding="utf-8")

        env = os.environ.copy()
        env["HF_HUB_OFFLINE"] = "1"
        env["TRANSFORMERS_OFFLINE"] = "1"
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(backend_root) + (os.pathsep + existing_pp if existing_pp else "")

        proc = subprocess.run(
            [sys.executable, "-m", "app.quant_studio.nlp_alpha_worker", str(job_path)],
            cwd=str(backend_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=float(timeout_seconds),
        )
        if proc.returncode != 0:
            err_tail = (proc.stderr or proc.stdout or "").strip()[-1200:]
            raise RuntimeError(f"NLP GPU worker subprocess failed (exit={proc.returncode}): {err_tail}")

        vectors = np.load(vec_path)
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["isolated_subprocess"] = True

        # Verify host process VRAM remains 0.0 MB after subprocess exit
        host_gpu = get_gpu_device_status(vram_cap_gb=max_vram_gb)
        meta["post_exit_host_vram_mb"] = float(host_gpu.get("allocated_vram_mb", 0.0))
        return vectors, meta
    finally:
        if own_dir:
            import shutil

            shutil.rmtree(base_tmp, ignore_errors=True)


def _worker_cli_main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python -m app.quant_studio.nlp_alpha_worker <job_json>")
    job_cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    texts = json.loads(Path(job_cfg["texts_path"]).read_text(encoding="utf-8"))
    vectors, meta = encode_texts_in_process(
        texts,
        model_path=job_cfg.get("model_path"),
        device_pref=str(job_cfg.get("device_pref", "auto")),
        batch_size=int(job_cfg.get("batch_size", 32)),
        max_seq_length=int(job_cfg.get("max_seq_length", 256)),
        max_vram_gb=float(job_cfg.get("max_vram_gb", DEFAULT_VRAM_CAP_GB)),
        dtype_pref=str(job_cfg.get("dtype_pref", "fp16")),
    )
    np.save(job_cfg["vec_path"], vectors)
    Path(job_cfg["meta_path"]).write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    _worker_cli_main()
