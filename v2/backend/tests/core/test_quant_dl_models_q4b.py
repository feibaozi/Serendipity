"""Core unit tests for Package Q4B: Pure-PyTorch DL models, IndustryChainGAT & DL Trainer."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from app.db.connection import init_db
from app.quant_studio.config import get_quant_config
from app.quant_studio.dl_models import build_dl_model, build_loss_fn
from app.quant_studio.dl_trainer import DlTrainConfig, train_dl_model
from app.quant_studio.dl_worker import get_gpu_device_status, train_fold_in_process


def _make_synthetic_panel(n_days: int = 45, n_stocks: int = 16, seed: int = 11) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    start = date(2026, 1, 2)
    days = [(start + timedelta(days=i)).isoformat() for i in range(n_days)]
    stocks = [f"60{i:04d}.XSHG" for i in range(n_stocks)]
    rows = []
    for t, td in enumerate(days):
        f1 = rng.normal(0.0, 1.0, size=n_stocks)
        f2 = rng.normal(0.0, 1.0, size=n_stocks)
        f3 = rng.normal(0.0, 1.0, size=n_stocks)
        ret = 0.015 * f1 - 0.008 * f2 + rng.normal(0.0, 0.01, size=n_stocks)
        for i, sym in enumerate(stocks):
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": sym,
                    "hfq_close": 10.0 * float(np.exp(0.01 * t + ret[i])),
                    "ret_1d": float(ret[i]),
                    "f_sig1": float(f1[i]),
                    "f_sig2": float(f2[i]),
                    "f_noise": float(f3[i]),
                }
            )
    return pl.DataFrame(rows)


@pytest.mark.core
@pytest.mark.parametrize("arch", ["mlp", "gru", "transformer", "industry_chain_gat"])
def test_dl_models_cpu_forward_backward_ic_loss_drops(arch: str) -> None:
    """All 4 architectures must run forward/backward on CPU and reduce IC Loss."""
    import torch

    torch.manual_seed(7)
    rng = np.random.default_rng(7)
    N, L, F = 24, 6, 4
    X_np = rng.normal(0.0, 1.0, size=(N, L, F)).astype(np.float32)
    # Deterministic signal on feature 0 of latest step
    y_np = (2.0 * X_np[:, -1, 0] - 1.0 * X_np[:, -1, 1]).astype(np.float32)

    X = torch.tensor(X_np)
    y = torch.tensor(y_np)
    adj = torch.eye(N)
    if arch == "industry_chain_gat":
        adj[0, 1] = 1.0
        adj[2, 0] = 1.0

    model = build_dl_model(arch, input_dim=F, hidden_dim=16, seq_len=L, num_heads=2, dropout=0.0)
    loss_fn = build_loss_fn("ic_loss")
    opt = torch.optim.Adam(model.parameters(), lr=0.03)

    losses = []
    for _ in range(18):
        opt.zero_grad()
        pred = model(X if arch in ("gru", "transformer") else X[:, -1, :], adj=adj)
        assert pred.shape == (N,)
        assert torch.isfinite(pred).all()
        loss = loss_fn(pred, y)
        loss.backward()
        opt.step()
        losses.append(float(loss.item()))

    assert losses[-1] < losses[0], f"{arch} IC loss did not decrease: {losses[0]} -> {losses[-1]}"


@pytest.mark.core
def test_industry_chain_gat_empty_edges_self_loop_fallback() -> None:
    """IndustryChainGAT must gracefully degrade to self-loop attention when adj is None."""
    import torch

    torch.manual_seed(3)
    N, F = 12, 4
    X = torch.randn(N, F)
    model = build_dl_model("industry_chain_gat", input_dim=F, hidden_dim=16, num_heads=2, dropout=0.0)
    out = model(X, adj=None)
    assert out.shape == (N,)
    assert torch.isfinite(out).all()
    assert model.last_attention is not None
    # With identity adjacency, attention should be concentrated on the diagonal (~1.0)
    diag = torch.diag(model.last_attention)
    assert torch.allclose(diag, torch.ones(N), atol=1e-4)


@pytest.mark.core
def test_dl_trainer_end_to_end_cpu_and_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_db = tmp_path / "app.sqlite"
    lake_root = tmp_path / "quant_lake"
    monkeypatch.setenv("SERENDIPITY_APP_DB_PATH", str(app_db))
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_root))
    init_db()

    qcfg = get_quant_config()
    panel = _make_synthetic_panel(n_days=45, n_stocks=16)

    res = train_dl_model(
        DlTrainConfig(
            model_name="Q4B CPU GAT Smoke",
            architecture="industry_chain_gat",
            feature_factor_ids=["f_sig1", "f_sig2", "f_noise"],
            universe_id="ALL_A",
            horizon_days=2,
            hidden_dim=16,
            epochs=2,
            device="cpu",
            use_subprocess=False,
            train_window_days=20,
            val_window_days=8,
            step_days=10,
            embargo_days=2,
        ),
        quant_config=qcfg,
        panel_override=panel,
    )
    assert res["not_for_live_paper"] is True
    assert Path(res["pred_parquet_path"]).exists()
    assert len(res["epoch_history"]) == 2

    gpu = get_gpu_device_status()
    assert "cuda_available" in gpu and "device_name" in gpu

    from app.main import create_app

    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    assert "/api/v2/quant/ml/gpu-status" in paths
    assert "/api/v2/quant/ml/train-dl" in paths
