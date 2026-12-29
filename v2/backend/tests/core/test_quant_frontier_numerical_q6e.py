"""Core unit tests for SOP 16 Package Q6E: Causal HMM, DFL Portfolio, and Multi-Pod Bandit.

Verifies:
1. Ironclad causal truncation proof for `regime_hmm.py` (filtered probabilities + RegimeAwareFactorTimer):
   full-range vs truncated-at-T `max_abs_diff < 1e-9` (zero future leakage, no Viterbi/Smoother).
2. Ironclad causal truncation proof for `multipod_bandit.py` (both `exp3_ix` & `decay_linucb`) +
   `multi_pod.py` `bandit_dynamic` integration + daily smoothing & weight bounds.
3. `dfl_portfolio.py`: increasing turnover penalty `c` strictly monotonically decreases average
   two-way turnover; hard single-stock weight cap respected; short sample (< 250 days) marks
   `not_for_live_paper=True` and deploying to paper portfolio returns HTTP 403.
"""
from __future__ import annotations

from fastapi import HTTPException
import numpy as np
import polars as pl
import pytest

from app.api.quant_studio import PaperPortfolioCreateRequest, api_create_paper_portfolio
from app.db.connection import init_db
from app.quant_studio.dfl_portfolio import DflTrainConfig, train_dfl_portfolio
from app.quant_studio.multi_pod import MultiPodConfig, compose_multipod_portfolio, list_multipods
from app.quant_studio.multipod_bandit import run_causal_multipod_bandit
from app.quant_studio.regime_hmm import (
    HmmFitRequest,
    RegimeAwareFactorTimer,
    fit_causal_regime_hmm,
    run_causal_hmm_filter,
)


pytestmark = pytest.mark.core


def test_regime_hmm_and_factor_timer_strict_causal_truncation_proof() -> None:
    rng = np.random.default_rng(7)
    t_full = 120
    # Synthetic 3-regime market feature series: bear -> choppy -> bull
    f_bear = rng.normal(loc=[-0.015, 0.030, -0.10, 0.25], scale=[0.008, 0.005, 0.05, 0.08], size=(40, 4))
    f_mid = rng.normal(loc=[0.000, 0.015, 0.00, 0.50], scale=[0.006, 0.004, 0.05, 0.08], size=(40, 4))
    f_bull = rng.normal(loc=[0.015, 0.012, 0.12, 0.75], scale=[0.008, 0.004, 0.05, 0.08], size=(40, 4))
    feats_full = np.vstack([f_bear, f_mid, f_bull])

    # Run full range
    full_res = run_causal_hmm_filter(
        feats_full,
        n_states=3,
        min_warmup_days=30,
        refit_interval_days=10,
        max_em_iter=15,
    )
    assert full_res["causal_mode"] == "forward_filter_only_no_viterbi_no_smoother"

    # Run truncated at T_cut = 65 and T_cut = 95 -> MUST match bit-for-bit (< 1e-9)!
    for t_cut in (65, 95):
        trunc_res = run_causal_hmm_filter(
            feats_full[:t_cut],
            n_states=3,
            min_warmup_days=30,
            refit_interval_days=10,
            max_em_iter=15,
        )
        max_diff = float(np.max(np.abs(full_res["filtered_probs"][:t_cut] - trunc_res["filtered_probs"])))
        assert max_diff < 1e-9, f"HMM causal leak at cutoff {t_cut}: max_abs_diff={max_diff}"

    # Verify RegimeAwareFactorTimer is also strictly causal (< 1e-9)
    factor_ics_full = rng.normal(0.02, 0.05, size=(t_full, 4))
    timer = RegimeAwareFactorTimer(prior_strength=8.0, temperature=6.0)
    w_full = timer.compute_causal_weights(full_res["filtered_probs"], factor_ics_full)
    t_cut = 80
    trunc_probs = run_causal_hmm_filter(
        feats_full[:t_cut], n_states=3, min_warmup_days=30, refit_interval_days=10, max_em_iter=15
    )["filtered_probs"]
    w_trunc = timer.compute_causal_weights(trunc_probs, factor_ics_full[:t_cut])
    max_w_diff = float(np.max(np.abs(w_full[:t_cut] - w_trunc)))
    assert max_w_diff < 1e-9

    # Verify latest_only=True matches full run bit-for-bit on the final day (< 1e-12)
    fast_res = run_causal_hmm_filter(
        feats_full,
        n_states=3,
        min_warmup_days=30,
        refit_interval_days=10,
        max_em_iter=15,
        latest_only=True,
    )
    assert len(fast_res["refit_indices"]) == 1
    assert float(np.max(np.abs(full_res["filtered_probs"][-1] - fast_res["filtered_probs"][-1]))) < 1e-12

    # Verify API wrapper marks short sample properly (< 250 days)
    days = [f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}" for i in range(t_full)]
    api_out = fit_causal_regime_hmm(
        HmmFitRequest(n_states=3, min_warmup_days=30, refit_interval_days=10),
        features_override=(days, feats_full),
    )
    assert api_out["trading_days"] == t_full
    assert api_out["not_for_live_paper"] is True
    assert api_out["sample_adequacy"]["level"] == "short_sample_prototype"


def test_multipod_bandit_strict_causal_truncation_and_integration() -> None:
    init_db()
    rng = np.random.default_rng(99)
    t_full, m = 90, 3
    exc_full = rng.normal(0.0005, 0.01, size=(t_full, m))
    # Make pod 0 clearly outperform in second half
    exc_full[30:, 0] += 0.004
    ctx_full = np.column_stack([np.ones(t_full), rng.normal(0.0, 1.0, size=(t_full, 2))])

    for algo in ("exp3_ix", "decay_linucb"):
        full_b = run_causal_multipod_bandit(
            exc_full,
            algorithm=algo,
            context_matrix=ctx_full,
            min_weight=0.05,
            max_weight=0.65,
            max_daily_shift=0.05,
        )
        assert full_b["max_observed_daily_shift"] <= 0.05 + 1e-6
        assert np.all(full_b["weights_trajectory"] >= 0.05 - 1e-6)
        assert np.all(full_b["weights_trajectory"] <= 0.65 + 1e-6)
        assert np.allclose(np.sum(full_b["weights_trajectory"], axis=1), 1.0, atol=1e-6)

        # Truncation proof at T_cut = 55
        t_cut = 55
        trunc_b = run_causal_multipod_bandit(
            exc_full[:t_cut],
            algorithm=algo,
            context_matrix=ctx_full[:t_cut],
            min_weight=0.05,
            max_weight=0.65,
            max_daily_shift=0.05,
        )
        max_diff = float(np.max(np.abs(full_b["weights_trajectory"][:t_cut] - trunc_b["weights_trajectory"])))
        assert max_diff < 1e-9, f"Bandit {algo} causal leak: max_abs_diff={max_diff}"

    # Verify multi_pod.py integration with allocation_method="bandit_dynamic"
    days = [f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}" for i in range(t_full)]
    curves = {}
    for j in range(m):
        nav = np.cumprod(1.0 + exc_full[:, j])
        curves[f"run_pod_{j}"] = pl.DataFrame(
            {"trade_day": days, "nav": nav, "ret": exc_full[:, j], "excess_ret": exc_full[:, j]}
        )

    mp = compose_multipod_portfolio(
        MultiPodConfig(
            name="Bandit Dynamic Test",
            run_ids=["run_pod_0", "run_pod_1", "run_pod_2"],
            allocation_method="bandit_dynamic",
            bandit_algorithm="exp3_ix",
            bandit_min_weight=0.10,
            bandit_max_weight=0.60,
            bandit_max_daily_shift=0.05,
        ),
        run_curves_override=curves,
    )
    assert mp["allocation_method"] == "bandit_dynamic"
    assert mp["bandit_meta"]["causal_verified"] is True
    assert mp["not_for_live_paper"] is True
    listed = list_multipods(limit=5)
    assert listed[0]["allocation_method"] == "bandit_dynamic"


def test_dfl_portfolio_turnover_monotonicity_and_short_sample_403_guard() -> None:
    init_db()
    rng = np.random.default_rng(2026)
    t_len, n_assets, n_feats = 60, 12, 4
    days = [f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}" for i in range(t_len)]
    insts = [f"{600000 + i:06d}.XSHG" for i in range(n_assets)]

    # Fast-varying features that create high raw turnover unless penalized by cost c
    X = rng.normal(0.0, 1.0, size=(t_len, n_assets, n_feats)).astype(np.float32)
    true_w = np.array([0.008, -0.004, 0.003, 0.0], dtype=np.float32)
    R = (np.tensordot(X, true_w, axes=([-1], [0])) + rng.normal(0.0, 0.015, size=(t_len, n_assets))).astype(np.float32)
    M = np.ones((t_len, n_assets), dtype=np.float32)
    tensors = (days, insts, X, R, M)

    turnovers: list[float] = []
    last_model_id = ""
    for cost_bps in (0.0, 40.0, 200.0):
        cfg = DflTrainConfig(
            name=f"DFL Cost {cost_bps}bps",
            feature_columns=["f0", "f1", "f2", "f3"],
            max_single_weight=0.20,
            turnover_cost_bps=cost_bps,
            epochs=35,
            learning_rate=0.04,
            n_splits=2,
            purge_days=1,
            embargo_days=1,
            device_pref="cpu",
            seed=42,
            register_in_db=(cost_bps == 40.0),
        )
        res = train_dfl_portfolio(cfg, tensors_override=tensors, use_subprocess=False)
        assert res["not_for_live_paper"] is True
        assert res["sample_adequacy"]["level"] == "short_sample_prototype"
        for f in res["folds"]:
            assert f["max_observed_weight"] <= 0.20 + 1e-4
        turnovers.append(float(res["oos_avg_turnover"]))
        if cost_bps == 40.0:
            last_model_id = res["model_id"]

    # Strictly monotonically decreasing average two-way turnover as cost penalty c rises!
    assert turnovers[0] > turnovers[1] > turnovers[2], f"Expected strict turnover decrease, got {turnovers}"

    # ADR-19 short-sample guard: deploying this short-sample DFL model to paper trading MUST return 403!
    with pytest.raises(HTTPException) as exc403:
        api_create_paper_portfolio(
            PaperPortfolioCreateRequest(
                name="Blocked DFL Paper",
                strategy_id=last_model_id,
                universe_id="HS300",
            )
        )
    assert exc403.value.status_code == 403
