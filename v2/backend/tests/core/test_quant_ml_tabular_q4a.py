"""Core unit tests for Quant Studio Package Q4A:
PurgedEmbargoSplitter zero-overlap, TrainOnlyFeatureScaler isolation,
LightGBM LambdaRank OOS RankIC > random, SHAP signal vs noise separation,
and ADR-19 short-sample ML paper deployment hard-block.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from app.db.connection import init_db
from app.main import create_app
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.ml_splitter import (
    DataLeakageError,
    PurgedEmbargoSplitter,
    TrainOnlyFeatureScaler,
)
from app.quant_studio.ml_tabular import (
    MlTabularTrainConfig,
    assert_ml_model_paper_eligible,
    train_tabular_ml_model,
)
from app.quant_studio.paper_trading import deploy_paper_portfolio

pytestmark = pytest.mark.core


def _build_nonlinear_ml_panel(n_days: int = 110, n_stocks: int = 40, seed: int = 401) -> pl.DataFrame:
    """Synthetic panel where f_sig1 & f_sig2 drive target_ret non-linearly, while f_noise is pure noise."""
    rng = np.random.default_rng(seed)
    start = date(2026, 1, 5)
    days = []
    cur = start
    while len(days) < n_days:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    stocks = [f"{600000 + i:06d}.XSHG" for i in range(n_stocks)]
    rows = []
    for td in days:
        s1 = rng.normal(0.0, 1.0, size=n_stocks)
        s2 = rng.normal(0.0, 1.0, size=n_stocks)
        noise = rng.normal(0.0, 1.0, size=n_stocks)
        # Strong non-linear signal + small noise
        y = 0.03 * np.tanh(s1) + 0.02 * (s1 * s2) + 0.015 * s2 + rng.normal(0.0, 0.012, size=n_stocks)
        for i, inst in enumerate(stocks):
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "f_sig1": float(s1[i]),
                    "f_sig2": float(s2[i]),
                    "f_noise": float(noise[i]),
                    "target_ret": float(y[i]),
                }
            )
    return pl.DataFrame(rows)


def test_purged_embargo_splitter_zero_overlap_and_train_only_scaler() -> None:
    """PurgedEmbargoSplitter must enforce max(train_label_end) < min(val_signal_day)
    and reject embargo_days < horizon_days; TrainOnlyFeatureScaler must fit only on train rows."""
    days = [f"2026-{(i // 20) + 1:02d}-{(i % 20) + 1:02d}" for i in range(120)]

    with pytest.raises(DataLeakageError):
        PurgedEmbargoSplitter(train_days=40, val_days=15, horizon_days=5, embargo_days=2)

    splitter = PurgedEmbargoSplitter(train_days=40, val_days=15, step_days=15, horizon_days=5, embargo_days=5)
    folds = splitter.split(days)
    assert len(folds) >= 3
    for f in folds:
        assert f.train_label_end < f.val_signal_start
        assert len(set(f.train_days) & set(f.val_days)) == 0

    # Train-only scaler must ignore extreme outlier in validation set when computing mean/std
    X_tr = np.array([[0.0, 10.0], [2.0, 12.0], [4.0, 14.0]])
    X_va = np.array([[1000.0, 12.0]])
    sc = TrainOnlyFeatureScaler(clip_z=10.0).fit(X_tr)
    assert sc.fitted_rows_ == 3
    assert sc.means_[0] == pytest.approx(2.0)
    Z_va = sc.transform(X_va)
    assert Z_va[0, 0] == pytest.approx(10.0)  # clipped using train stats, not shifted by 1000


def test_lightgbm_lambdarank_oos_ic_shap_separation_and_short_sample_paper_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """LightGBM LambdaRank must achieve strong OOS RankIC on synthetic non-linear data,
    SHAP must rank signal features above pure noise, and short-sample ML model must be blocked
    from paper trading deployment (ADR-19)."""
    init_db()
    panel = _build_nonlinear_ml_panel(n_days=100, n_stocks=40, seed=402)
    qcfg = QuantStudioConfig(
        qdc_root=tmp_path / "qdc",
        quant_lake_root=tmp_path / "lake",
        market_db_path=None,
        app_db_path=tmp_path / "app.sqlite",
    )

    res = train_tabular_ml_model(
        MlTabularTrainConfig(
            model_id="lgb_rank_q4a",
            name="LambdaRank Q4A Test",
            model_family="lightgbm_lambdarank",
            feature_ids=["f_sig1", "f_sig2", "f_noise"],
            target_horizon=5,
            train_days=40,
            val_days=15,
            step_days=15,
            embargo_days=5,
            n_estimators=50,
        ),
        panel=panel,
        persist=True,
        write_db=True,
        quant_config=qcfg,
    )
    assert res["fold_count"] >= 2
    assert res["oos_rank_ic"] > 0.25, f"Expected strong OOS RankIC, got {res['oos_rank_ic']}"
    assert res["not_for_live_paper"] is True
    assert res["sample_adequacy"]["level"] == "short_sample_prototype"
    assert (qcfg.models_dir / "lgb_rank_q4a" / "v1" / "pred.parquet").is_file()

    # SHAP must rank f_sig1 & f_sig2 strictly above f_noise
    imp = res["shap"]["overall_importance"]
    assert imp["f_sig1"] > imp["f_noise"] * 2.0
    assert imp["f_sig2"] > imp["f_noise"] * 1.5
    assert len(res["shap"]["drift_series"]) == res["fold_count"]

    # ADR-19 short-sample guard must block paper deployment
    with pytest.raises(PermissionError):
        assert_ml_model_paper_eligible("lgb_rank_q4a")
    with pytest.raises(PermissionError):
        deploy_paper_portfolio(name="Blocked Short-Sample ML Paper", strategy_id="lgb_rank_q4a")

    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    assert "/api/v2/quant/ml/models" in paths
    assert "/api/v2/quant/ml/train-tabular" in paths
