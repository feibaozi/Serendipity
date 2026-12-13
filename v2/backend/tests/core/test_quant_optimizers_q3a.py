"""Core unit tests for Quant Studio Package Q3A:
Lite-Barra WLS risk model + Ledoit-Wolf shrinkage,
CVXPY MVO hard constraints (< 1e-5) & infeasibility diagnostics,
HRP & Risk Parity, and Black-Litterman subjective-objective fusion.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from app.main import create_app
from app.quant_studio.black_litterman import BlViewSpec, solve_black_litterman
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.declarative_strategy import DeclarativeStrategy, DeclarativeStrategyConfig
from app.quant_studio.factor_combiner import FactorCombineConfig, FactorWeightSpec
from app.quant_studio.optimizer_cvxpy import MvoConstraints, solve_mvo_cvxpy
from app.quant_studio.optimizer_hrp import solve_hrp, solve_risk_parity
from app.quant_studio.risk_model_lite_barra import (
    build_asset_covariance_matrix,
    estimate_ledoit_wolf_cov,
    estimate_lite_barra_risk_model,
    load_lite_barra_risk_model,
)

pytestmark = pytest.mark.core


def _synthetic_cov(n: int = 12, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    A = rng.normal(0.0, 0.12, size=(n, 4))
    diag = np.diag(rng.uniform(0.02, 0.08, size=n))
    cov = A @ A.T + diag
    return 0.5 * (cov + cov.T)


def test_lite_barra_wls_risk_model_and_ledoit_wolf_persistence(tmp_path: Path) -> None:
    """Verify daily WLS Lite-Barra estimation, PSD covariance F, Ledoit-Wolf shrinkage, and Parquet cache."""
    rng = np.random.default_rng(301)
    n_days, n_stocks = 30, 25
    start = date(2026, 1, 5)
    days = []
    cur = start
    while len(days) < n_days:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    stocks = [f"{600000 + i:06d}.XSHG" for i in range(n_stocks)]
    inds = ["801010" if i < 12 else "801080" for i in range(n_stocks)]
    caps = np.exp(rng.normal(23.0, 0.7, size=n_stocks))
    size_exp = rng.normal(0.0, 1.0, size=n_stocks)
    val_exp = rng.normal(0.0, 1.0, size=n_stocks)

    panel_rows = []
    sty_size_rows = []
    sty_val_rows = []
    ret_mat = np.zeros((n_days, n_stocks))
    for di, td in enumerate(days):
        f_mkt = rng.normal(0.0, 0.01)
        f_size = rng.normal(0.0, 0.005)
        f_val = rng.normal(0.0, 0.004)
        eps = rng.normal(0.0, 0.015, size=n_stocks)
        r = f_mkt + f_size * size_exp + f_val * val_exp + eps
        ret_mat[di] = r
        for si, inst in enumerate(stocks):
            panel_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "ret_1d": float(r[si]),
                    "circulating_market_cap": float(caps[si]),
                    "sw_l1_code": inds[si],
                    "is_suspended": False,
                }
            )
            sty_size_rows.append({"trade_day": td, "instrument_id": inst, "raw_value": float(size_exp[si])})
            sty_val_rows.append({"trade_day": td, "instrument_id": inst, "raw_value": float(val_exp[si])})

    qcfg = QuantStudioConfig(
        qdc_root=tmp_path / "qdc",
        quant_lake_root=tmp_path / "lake",
        market_db_path=None,
        app_db_path=tmp_path / "app.sqlite",
    )
    res = estimate_lite_barra_risk_model(
        panel=pl.DataFrame(panel_rows),
        style_frames={
            "style_size": pl.DataFrame(sty_size_rows),
            "style_value_bp": pl.DataFrame(sty_val_rows),
        },
        model_id="test_barra_v1",
        persist=True,
        quant_config=qcfg,
    )
    assert res["meta"]["trading_days"] == n_days
    assert res["meta"]["instrument_count"] == n_stocks
    eigvals = np.linalg.eigvalsh(res["factor_cov"])
    assert float(np.min(eigvals)) > 0.0

    # Reload from Parquet cache & reconstruct N x N asset covariance
    loaded = load_lite_barra_risk_model("test_barra_v1", quant_config=qcfg)
    assert loaded["factor_cov"].shape == res["factor_cov"].shape
    X = np.zeros((n_stocks, len(loaded["factor_names"])))
    X[:, 0] = 1.0
    spec_map = dict(zip(loaded["specific_risk_df"]["instrument_id"].to_list(), loaded["specific_risk_df"]["specific_var_annual"].to_list()))
    sigma = build_asset_covariance_matrix(stocks, X, loaded["factor_cov"], spec_map)
    assert sigma.shape == (n_stocks, n_stocks)
    assert float(np.min(np.linalg.eigvalsh(sigma))) > 0.0

    # Ledoit-Wolf shrinkage check
    lw = estimate_ledoit_wolf_cov(ret_mat, annualize=True)
    assert 0.0 <= lw["shrinkage"] <= 1.0
    assert lw["covariance"].shape == (n_stocks, n_stocks)


def test_cvxpy_mvo_all_hard_constraints_and_infeasibility_diagnostics() -> None:
    """MVO must satisfy sum=1, nonneg, single-stock cap, industry dev, style dev,
    benchmark constituent floor >= 0.80, and turnover cap all within < 1e-5;
    infeasible constraints must return structured diagnostics (never silent)."""
    n = 20
    rng = np.random.default_rng(123)
    insts = [f"{600000 + i:06d}.XSHG" for i in range(n)]
    alpha = rng.normal(0.05, 0.04, size=n)
    cov = _synthetic_cov(n, seed=123)

    # First 16 are benchmark constituents, last 4 are non-benchmark
    w_bench = np.zeros(n)
    w_bench[:16] = 1.0 / 16.0
    bench_mask = np.array([1.0 if i < 16 else 0.0 for i in range(n)])
    w_prev = w_bench.copy()
    ind_labels = ["IND_A" if i % 2 == 0 else "IND_B" for i in range(n)]
    style_exp = rng.normal(0.0, 1.0, size=(n, 3))

    cons = MvoConstraints(
        target_gross=1.0,
        max_single_weight=0.12,
        risk_aversion=2.0,
        turnover_penalty=0.001,
        max_industry_dev=0.03,
        max_style_dev=0.25,
        min_benchmark_weight=0.80,
        max_turnover=0.40,
    )
    res = solve_mvo_cvxpy(
        instruments=insts,
        alpha=alpha,
        cov=cov,
        constraints=cons,
        w_bench=w_bench,
        w_prev=w_prev,
        industry_labels=ind_labels,
        style_exposures=style_exp,
        bench_mask=bench_mask,
    )
    assert res["feasible"] is True
    w = np.array([res["weights"][k] for k in insts])
    assert abs(float(np.sum(w)) - 1.0) < 1e-5
    assert float(np.min(w)) >= -1e-6
    assert float(np.max(w)) <= 0.12 + 1e-5
    assert res["summary"]["max_industry_active_dev"] <= 0.03 + 1e-5
    assert res["summary"]["max_style_active_dev"] <= 0.25 + 1e-5
    assert res["summary"]["benchmark_constituent_weight"] >= 0.80 - 1e-5
    assert res["summary"]["two_sided_turnover"] <= 0.40 + 1e-5

    # Deliberately infeasible: 20 stocks * 0.03 max = 0.60 < 1.0 target_gross
    infeas = solve_mvo_cvxpy(
        instruments=insts,
        alpha=alpha,
        cov=cov,
        constraints=MvoConstraints(target_gross=1.0, max_single_weight=0.03, allow_relaxation=False),
    )
    assert infeas["feasible"] is False
    assert len(infeas["diagnostics"]) >= 1

    # With allow_relaxation=True, returns relaxed solution + diagnostics
    rel = solve_mvo_cvxpy(
        instruments=insts,
        alpha=alpha,
        cov=cov,
        constraints=MvoConstraints(target_gross=1.0, max_single_weight=0.03, allow_relaxation=True),
    )
    assert rel["feasible"] is True
    assert rel["relaxed"] is True
    assert len(rel["diagnostics"]) >= 1


def test_hrp_and_risk_parity_weights_and_low_vol_preference() -> None:
    """HRP & Risk Parity weights sum to 1.0, are non-negative, and assign higher weight to low-vol assets."""
    insts = ["LOW_VOL", "MID_VOL_A", "MID_VOL_B", "HIGH_VOL"]
    vols = np.array([0.10, 0.20, 0.22, 0.45])
    corr = np.array(
        [
            [1.0, 0.1, 0.1, 0.1],
            [0.1, 1.0, 0.7, 0.2],
            [0.1, 0.7, 1.0, 0.2],
            [0.1, 0.2, 0.2, 1.0],
        ]
    )
    cov = np.outer(vols, vols) * corr

    hrp = solve_hrp(instruments=insts, cov=cov)
    assert abs(sum(hrp["weights"].values()) - 1.0) < 1e-6
    assert all(v > 0 for v in hrp["weights"].values())
    assert hrp["weights"]["LOW_VOL"] > hrp["weights"]["HIGH_VOL"]

    rp = solve_risk_parity(instruments=insts, cov=cov)
    assert abs(sum(rp["weights"].values()) - 1.0) < 1e-6
    assert rp["weights"]["LOW_VOL"] > rp["weights"]["HIGH_VOL"]
    rc_vals = list(rp["risk_contributions"].values())
    assert max(rc_vals) - min(rc_vals) < 1e-3


def test_black_litterman_prior_degeneration_and_monotonic_tilt() -> None:
    """When Omega -> inf (confidence=0), BL posterior equals prior;
    as bullish view confidence rises, target weight monotonically tilts toward bullish asset."""
    insts = ["A", "B", "C", "D"]
    cov = np.diag([0.04, 0.04, 0.04, 0.04])
    w_mkt = np.array([0.25, 0.25, 0.25, 0.25])

    # 1. Omega -> inf degenerates to exact prior
    res_inf = solve_black_litterman(
        instruments=insts,
        cov=cov,
        market_weights=w_mkt,
        views=[
            BlViewSpec(
                view_id="v_inf",
                source="serendipity_domain",
                view_type="absolute",
                long_instruments=["A"],
                expected_return=0.30,
                confidence=0.0,
                rationale="Zero confidence test",
            )
        ],
    )
    max_tilt = max(abs(v) for v in res_inf["return_tilt"].values())
    assert max_tilt < 1e-5
    assert res_inf["audit_trail"]["adr_05_direction"] == "subjective_to_quant_only_no_writeback"

    # 2. Increasing bullish confidence monotonically tilts weight toward A
    weights_a: list[float] = []
    for conf in (0.1, 0.5, 0.9):
        res_c = solve_black_litterman(
            instruments=insts,
            cov=cov,
            market_weights=w_mkt,
            views=[
                BlViewSpec(
                    view_id=f"v_{conf}",
                    source="serendipity_news",
                    view_type="absolute",
                    long_instruments=["A"],
                    expected_return=0.25,
                    confidence=conf,
                    rationale="Bullish catalyst",
                )
            ],
            constraints=MvoConstraints(target_gross=1.0, max_single_weight=0.60, risk_aversion=2.5, turnover_penalty=0.0),
        )
        weights_a.append(res_c["weights"]["A"])
    assert weights_a[0] < weights_a[1] < weights_a[2], f"Expected monotonic tilt, got {weights_a}"


def test_declarative_strategy_with_q3a_optimizers_and_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify DeclarativeStrategy runs with mvo_cvxpy & hrp weighting methods and Q3A routes mount cleanly."""
    panel = pl.DataFrame(
        [
            {
                "trade_day": d,
                "instrument_id": f"{600000 + i:06d}.XSHG",
                "hfq_close": 10.0 + 0.05 * di,
                "ret_1d": 0.005 * ((i % 3) - 1),
                "market_cap": 1e10,
                "is_st": False,
                "is_suspended": False,
                "is_one_word_limit_up": False,
                "is_one_word_limit_down": False,
                "is_tradable": True,
                "sw_l1_code": "801010" if i < 5 else "801080",
            }
            for di, d in enumerate(["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"])
            for i in range(10)
        ]
    )
    fac = {
        "f1": pl.DataFrame(
            [
                {"trade_day": d, "instrument_id": f"{600000 + i:06d}.XSHG", "raw_value": float(i)}
                for d in ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"]
                for i in range(10)
            ]
        )
    }
    for wm in ("mvo_cvxpy", "hrp", "risk_parity"):
        strat = DeclarativeStrategy(
            strategy_id=f"strat_{wm}",
            version="v1",
            config=DeclarativeStrategyConfig(
                universe_id="ALL_A",
                combine_config=FactorCombineConfig(factors=[FactorWeightSpec(factor_id="f1")]),
                rebalance_freq="weekly",
                top_n=8,
                buy_rank_limit=8,
                hold_rank_limit=8,
                weighting_method=wm,
                max_single_weight=0.25,
                use_regime_scaler=False,
            ),
        )
        intents, _ = strat.generate_all_intents(panel=panel, factor_frames=fac)
        assert len(intents) > 0
        assert sum(it.target_weight or 0.0 for it in intents) == pytest.approx(1.0, abs=1e-4)

    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    expected = {
        "/api/v2/quant/risk-models/lite-barra/refresh",
        "/api/v2/quant/risk-models/lite-barra",
        "/api/v2/quant/optimize/portfolio",
        "/api/v2/quant/optimize/black-litterman",
    }
    assert expected.issubset(paths)
