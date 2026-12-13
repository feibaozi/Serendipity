"""Core unit tests for Quant Studio Package Q3C:
Lite-Barra 8-style attribution (identity < 1e-4 & pure small-cap size detection),
CPCV (C(N,k) paths, zero overlap) / PBO / Block Bootstrap,
and Stress Test (short_sample_prototype + data_not_covered honesty + 5-regime slices).
"""
from __future__ import annotations

from datetime import date, timedelta
import math

import numpy as np
import polars as pl
import pytest

from app.main import create_app
from app.quant_studio.attribution_barra import compute_barra_attribution
from app.quant_studio.overfit_cpcv import run_cpcv_and_pbo
from app.quant_studio.stress_test import HISTORICAL_CRISIS_WINDOWS, run_stress_test

pytestmark = pytest.mark.core


def test_barra_attribution_exact_identity_and_pure_smallcap_size_detection() -> None:
    """A pure small-cap portfolio (style_size exposure ~ -2 sigma) driven by a small-cap rally
    must be attributed primarily to style_size (NOT specific alpha), with identity error < 1e-4."""
    rng = np.random.default_rng(901)
    n_days, n_stocks = 15, 30
    start = date(2026, 1, 5)
    days = []
    cur = start
    while len(days) < n_days:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    stocks = [f"{600000 + i:06d}.XSHG" for i in range(n_stocks)]
    # Stocks 0..9 are small-cap (size_raw = -2.0), 10..29 are large-cap (size_raw = +1.0)
    size_raw = np.array([-2.0 if i < 10 else 1.0 for i in range(n_stocks)], dtype=np.float64)
    caps = np.array([2e9 if i < 10 else 2e10 for i in range(n_stocks)], dtype=np.float64)
    inds = ["801010" if i % 2 == 0 else "801080" for i in range(n_stocks)]

    panel_rows = []
    size_rows = []
    pos_rows = []
    for di, td in enumerate(days):
        # Negative size factor return => small-cap outperforms strongly every day!
        f_mkt = 0.002
        f_size = -0.006  # small-cap (-2) earns +1.2% / day
        eps = rng.normal(0.0, 0.0005, size=n_stocks)
        r = f_mkt + f_size * size_raw + eps
        for i, inst in enumerate(stocks):
            panel_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "ret_1d": float(r[i]),
                    "circulating_market_cap": float(caps[i]),
                    "sw_l1_code": inds[i],
                    "w_000300": float(caps[i] / np.sum(caps)),
                }
            )
            size_rows.append({"trade_day": td, "instrument_id": inst, "raw_value": float(size_raw[i])})
            # Pure small-cap portfolio holds only stocks 0..9 equally
            if i < 10 and di < n_days - 1:
                pos_rows.append({"trade_day": td, "instrument_id": inst, "weight": 0.10})

    res = compute_barra_attribution(
        pl.DataFrame(pos_rows),
        pl.DataFrame(panel_rows),
        {"style_size": pl.DataFrame(size_rows)},
        benchmark_weight_col="w_000300",
    )
    assert res["trading_days"] == n_days - 1
    assert res["identity_error"] < 1e-4
    reconstructed = (
        res["market_beta_effect"]
        + res["industry_effect"]
        + res["total_style_effect"]
        + res["specific_alpha_effect"]
    )
    assert reconstructed == pytest.approx(res["total_excess_return"], abs=1e-4)
    # Small-cap size factor must dominate attribution over specific alpha
    assert res["avg_active_style_exposures"]["style_size"] < -1.0
    assert res["style_effects"]["style_size"] > 0.05
    assert res["style_effects"]["style_size"] > abs(res["specific_alpha_effect"]) * 5.0


def test_cpcv_combinatorial_paths_zero_overlap_pbo_and_bootstrap() -> None:
    """CPCV with N=6, k=2 must emit exactly C(6,2)=15 paths with 0 train/test overlap,
    valid PBO in [0,1], Block Bootstrap CIs, and ADR-19 short_sample_prototype for 225 days."""
    rng = np.random.default_rng(902)
    t, m = 225, 4
    rets = rng.normal(0.0005, 0.012, size=(t, m))

    res = run_cpcv_and_pbo(rets, n_groups=6, k_test_groups=2, purge_days=2, embargo_days=2, n_boot=200)
    assert res["path_count"] == math.comb(6, 2) == 15
    assert all(p["overlap_days"] == 0 for p in res["paths"])
    assert 0.0 <= res["pbo_probability"] <= 1.0
    assert res["sample_adequacy"]["level"] == "short_sample_prototype"
    ci = res["block_bootstrap"]["sharpe_ci"]
    assert ci["p05"] <= ci["p50"] <= ci["p95"]


def test_stress_test_honest_data_not_covered_and_regime_slices(monkeypatch: pytest.MonkeyPatch) -> None:
    """225-day 2026 run must flag short_sample_prototype & mark all 2015-2024 crises as data_not_covered,
    while accurately slicing across Serendipity 5 market regimes; Q3C routes must be mounted."""
    start = date(2026, 1, 5)
    days = []
    cur = start
    while len(days) < 225:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    rng = np.random.default_rng(903)
    eq_df = pl.DataFrame(
        {
            "trade_day": days,
            "daily_return": rng.normal(0.0003, 0.01, size=225).tolist(),
            "benchmark_return": rng.normal(0.0002, 0.01, size=225).tolist(),
        }
    )
    regimes = ["主升环境", "可交易环境", "震荡环境", "弱势环境", "退潮环境"]
    reg_df = pl.DataFrame(
        {
            "trade_day": days,
            "regime_label": [regimes[i % 5] for i in range(225)],
        }
    )

    res = run_stress_test(eq_df, reg_df)
    assert res["sample_adequacy"]["level"] == "short_sample_prototype"
    assert len(res["historical_crises"]) == len(HISTORICAL_CRISIS_WINDOWS)
    assert all(c["status"] == "data_not_covered" and c["metrics"] is None for c in res["historical_crises"])
    assert len(res["regime_stress_slices"]) == 5
    assert sum(s["days"] for s in res["regime_stress_slices"]) == 225

    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    expected = {
        "/api/v2/quant/backtests/{run_id}/barra-attribution",
        "/api/v2/quant/overfit/cpcv",
        "/api/v2/quant/backtests/{run_id}/stress-test",
    }
    assert expected.issubset(paths)
