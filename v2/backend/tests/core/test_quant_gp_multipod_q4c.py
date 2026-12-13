"""Core unit tests for Package Q4C: Constrained GP Symbolic Miner & Multi-Pod Composer."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from app.db.connection import get_conn, init_db
from app.main import create_app
from app.quant_studio.config import get_quant_config
from app.quant_studio.dsl_engine import parse_dsl
from app.quant_studio.gp_miner import (
    GpMineConfig,
    list_gp_jobs,
    review_gp_candidate,
    run_gp_factor_mining,
)
from app.quant_studio.multi_pod import (
    MultiPodConfig,
    compose_multipod_portfolio,
    list_multipods,
)


def _make_gp_panel(n_days: int = 45, n_stocks: int = 18, seed: int = 9) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    start = date(2026, 1, 2)
    days = [(start + timedelta(days=i)).isoformat() for i in range(n_days)]
    stocks = [f"60{i:04d}.XSHG" for i in range(n_stocks)]
    rows = []
    prices = np.full(n_stocks, 10.0)
    for td in days:
        ret = rng.normal(0.001, 0.02, size=n_stocks)
        prices = prices * (1.0 + ret)
        vol = rng.uniform(1e5, 5e6, size=n_stocks)
        amt = vol * prices
        to = rng.uniform(0.5, 5.0, size=n_stocks)
        mv = rng.uniform(5e9, 5e10, size=n_stocks)
        for i, sym in enumerate(stocks):
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": sym,
                    "hfq_close": float(prices[i]),
                    "ret_1d": float(ret[i]),
                    "volume": float(vol[i]),
                    "amount_yuan": float(amt[i]),
                    "turnover_rate": float(to[i]),
                    "circ_mv": float(mv[i]),
                }
            )
    return pl.DataFrame(rows)


@pytest.mark.core
def test_gp_miner_depth_audit_and_candidate_only_queue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_db = tmp_path / "app.sqlite"
    lake_root = tmp_path / "quant_lake"
    monkeypatch.setenv("SERENDIPITY_APP_DB_PATH", str(app_db))
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_root))
    init_db()
    qcfg = get_quant_config()

    panel = _make_gp_panel()
    existing = {"existing_ret": panel.select(["trade_day", "instrument_id", pl.col("ret_1d").alias("raw_value")])}

    res = run_gp_factor_mining(
        GpMineConfig(
            job_name="Q4C GP Smoke",
            universe_id="ALL_A",
            population_size=8,
            generations=2,
            max_depth=4,
            horizon_days=3,
            top_k_candidates=3,
            seed=123,
        ),
        quant_config=qcfg,
        panel_override=panel,
        existing_factor_overrides=existing,
    )
    assert res["status"] == "completed"
    assert len(res["candidates"]) >= 1
    for c in res["candidates"]:
        assert c["depth"] <= 4
        assert c["audit_passed"] is True
        assert c["review_status"] == "candidate"
        parse_dsl(c["expression"])

    # Verify ZERO auto-promotion into quant_factor_v1
    conn = get_conn()
    try:
        cnt_before = conn.execute("SELECT COUNT(*) FROM quant_factor_v1 WHERE category='gp_mined'").fetchone()[0]
        assert cnt_before == 0
    finally:
        conn.close()

    # Human adopt one candidate -> now registered in quant_factor_v1
    first = res["candidates"][0]
    rev = review_gp_candidate(
        job_id=res["job_id"],
        candidate_id=first["candidate_id"],
        action="adopt",
        factor_name="Adopted GP Alpha",
        quant_config=qcfg,
    )
    assert rev["review_status"] == "adopted"
    assert rev["adopted_factor_id"] is not None

    jobs = list_gp_jobs()
    assert len(jobs) == 1


@pytest.mark.core
def test_multipod_allocation_correlation_and_dd_stepdown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_db = tmp_path / "app.sqlite"
    lake_root = tmp_path / "quant_lake"
    monkeypatch.setenv("SERENDIPITY_APP_DB_PATH", str(app_db))
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_root))
    init_db()
    qcfg = get_quant_config()

    start = date(2026, 1, 2)
    n_days = 40
    days = [(start + timedelta(days=i)).isoformat() for i in range(n_days)]
    # Construct 3 pods with a sharp drawdown window around days 10..18 to trigger DD step-down
    r1 = np.full(n_days, 0.004)
    r1[10:18] = -0.020  # sharp drop
    r2 = np.full(n_days, 0.003)
    r2[10:18] = -0.015
    r3 = np.full(n_days, 0.0015)
    r3[10:18] = -0.005

    def _df_from_rets(rets: np.ndarray) -> pl.DataFrame:
        nav = np.cumprod(1.0 + rets)
        return pl.DataFrame({"trade_day": days, "nav": nav, "ret": rets, "excess_ret": rets})

    overrides = {
        "pod_mom": _df_from_rets(r1),
        "pod_val": _df_from_rets(r2),
        "pod_lowvol": _df_from_rets(r3),
    }

    for method in ("inv_volatility", "risk_parity", "max_diversification"):
        res = compose_multipod_portfolio(
            MultiPodConfig(
                name=f"MultiPod {method}",
                run_ids=["pod_mom", "pod_val", "pod_lowvol"],
                allocation_method=method,
                dd_step1_threshold=-0.05,
                dd_step1_scale=0.70,
                dd_step2_threshold=-0.10,
                dd_step2_scale=0.40,
            ),
            quant_config=qcfg,
            run_curves_override=overrides,
        )
        assert abs(sum(res["weights"].values()) - 1.0) < 1e-4
        assert len(res["correlation"]["matrix"]) == 3
        assert res["kpis"]["dd_scaling_days"] > 0
        # Drawdown-controlled NAV must have shallower max drawdown than unscaled
        unscaled_navs = np.array([row["unscaled_nav"] for row in res["curve"]])
        unscaled_dd = float(np.min(unscaled_navs / np.maximum.accumulate(unscaled_navs) - 1.0))
        assert res["kpis"]["max_drawdown"] >= unscaled_dd - 1e-6

    assert len(list_multipods()) == 3

    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    for p in (
        "/api/v2/quant/gp/mine",
        "/api/v2/quant/gp/jobs",
        "/api/v2/quant/gp/jobs/{job_id}/review",
        "/api/v2/quant/multipod/compose",
        "/api/v2/quant/multipod",
    ):
        assert p in paths
