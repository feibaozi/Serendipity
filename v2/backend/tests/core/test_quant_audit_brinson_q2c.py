"""Core unit tests for Quant Studio Package Q2C:
Immutable Trial Counter & Deflated Sharpe Ratio (DSR),
Brinson-Fachler attribution exact identity (error < 1e-6),
and 6-tier Capital Capacity Curve monotonicity.
"""
from __future__ import annotations

import sqlite3

import polars as pl
import pytest

from app.db.connection import get_conn, init_db
from app.main import create_app
from app.quant_studio.attribution_brinson import compute_brinson_attribution
from app.quant_studio.capacity_analyzer import DEFAULT_CAPACITY_TIERS_YUAN, analyze_strategy_capacity
from app.quant_studio.overfit_basic import (
    compute_deflated_sharpe_ratio,
    get_trial_ledger_summary,
    record_backtest_trial,
)

pytestmark = pytest.mark.core


def test_trial_counter_10_trials_dsr_decays_and_ledger_immutable() -> None:
    """10 consecutive parameter trials must yield N_trials=10, strictly lower DSR for the same
    observed Sharpe, and enforce immutability (DELETE rejected by SQLite trigger)."""
    init_db()
    family = "fam_dsr_test_q2c"
    dsr_values: list[float] = []
    for i in range(10):
        rec = record_backtest_trial(
            strategy_family_id=family,
            run_id=f"run_{i}",
            params={"top_n": 20 + i},
            sharpe_annual=1.60,
            returns_skew=-0.1,
            returns_kurtosis=3.2,
            trading_days=225,
        )
        assert rec["n_trials"] == i + 1
        assert rec["sample_adequacy"]["level"] == "short_sample_prototype"
        dsr_values.append(float(rec["dsr_probability"]))

    # DSR must strictly decrease from trial 1 to trial 10 for the same observed Sharpe
    assert dsr_values[0] > dsr_values[-1]
    assert dsr_values[0] > dsr_values[4] > dsr_values[9]

    summary = get_trial_ledger_summary(family)
    assert summary["n_trials"] == 10
    assert summary["ledger_immutable"] is True

    # Verify BEFORE DELETE trigger blocks deletion
    conn = get_conn()
    try:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("DELETE FROM quant_trial_ledger_v1 WHERE strategy_family_id = ?", (family,))
    finally:
        conn.close()

    # Pure function check for sufficient sample (>=750d)
    suff = compute_deflated_sharpe_ratio(sharpe_annual=2.0, trading_days=800, n_trials=5)
    assert suff["sample_adequacy"]["level"] == "sufficient"

    # Empirical dispersion check: a flat 16-cell 2D parameter plateau (std=0.069) on a 10Y strategy
    # (Sharpe 0.49, 2424d) must NOT be falsely nuked to < 35%, whereas a high-variance overfit search
    # (std=0.65) with the same Sharpe & N=16 MUST be heavily penalized (< 35%).
    flat_plateau = compute_deflated_sharpe_ratio(
        sharpe_annual=0.49,
        trading_days=2424,
        n_trials=16,
        trial_sharpe_std_annual=0.069,
    )
    noisy_overfit = compute_deflated_sharpe_ratio(
        sharpe_annual=0.49,
        trading_days=2424,
        n_trials=16,
        trial_sharpe_std_annual=0.65,
    )
    assert flat_plateau["dsr_probability"] >= 0.80
    assert noisy_overfit["dsr_probability"] < 0.35

    # Ledger summary ignores param_sweep corner cells in favor of the actual backtest trial
    fam2 = "fam_dsr_sweep_plateau_q2c"
    record_backtest_trial(
        strategy_family_id=fam2,
        run_id="bt_main_01",
        trial_kind="backtest",
        sharpe_annual=0.49,
        trading_days=2424,
    )
    for idx, sr in enumerate([0.48, 0.47, 0.46, 0.45, 0.44, 0.43, 0.42, 0.38]):
        record_backtest_trial(
            strategy_family_id=fam2,
            run_id=f"sweep_{idx}",
            trial_kind="param_sweep",
            sharpe_annual=sr,
            trading_days=2424,
        )
    s2 = get_trial_ledger_summary(fam2)
    assert s2["n_trials"] == 9
    assert s2["latest_sharpe_annual"] == pytest.approx(0.49, abs=1e-4)
    assert s2["latest_dsr_probability"] >= 0.80


def test_brinson_fachler_three_effects_equal_total_excess_within_1e6() -> None:
    """Brinson-Fachler allocation + selection + interaction must equal total excess return
    with identity error < 1e-6 across multi-day Shenwan L1 sectors."""
    # 4 trading days, 4 stocks across 2 Shenwan L1 sectors
    panel = pl.DataFrame(
        [
            # Day 1 (initial holdings formed at end of day 1)
            {"trade_day": "2026-01-05", "instrument_id": "A1", "ret_1d": 0.00, "sw_l1_code": "801010", "sw_l1_name": "电子", "w_000300": 0.30},
            {"trade_day": "2026-01-05", "instrument_id": "A2", "ret_1d": 0.00, "sw_l1_code": "801010", "sw_l1_name": "电子", "w_000300": 0.20},
            {"trade_day": "2026-01-05", "instrument_id": "B1", "ret_1d": 0.00, "sw_l1_code": "801080", "sw_l1_name": "银行", "w_000300": 0.30},
            {"trade_day": "2026-01-05", "instrument_id": "B2", "ret_1d": 0.00, "sw_l1_code": "801080", "sw_l1_name": "银行", "w_000300": 0.20},
            # Day 2
            {"trade_day": "2026-01-06", "instrument_id": "A1", "ret_1d": 0.04, "sw_l1_code": "801010", "sw_l1_name": "电子", "w_000300": 0.30},
            {"trade_day": "2026-01-06", "instrument_id": "A2", "ret_1d": 0.01, "sw_l1_code": "801010", "sw_l1_name": "电子", "w_000300": 0.20},
            {"trade_day": "2026-01-06", "instrument_id": "B1", "ret_1d": -0.01, "sw_l1_code": "801080", "sw_l1_name": "银行", "w_000300": 0.30},
            {"trade_day": "2026-01-06", "instrument_id": "B2", "ret_1d": 0.005, "sw_l1_code": "801080", "sw_l1_name": "银行", "w_000300": 0.20},
            # Day 3
            {"trade_day": "2026-01-07", "instrument_id": "A1", "ret_1d": 0.02, "sw_l1_code": "801010", "sw_l1_name": "电子", "w_000300": 0.30},
            {"trade_day": "2026-01-07", "instrument_id": "A2", "ret_1d": -0.01, "sw_l1_code": "801010", "sw_l1_name": "电子", "w_000300": 0.20},
            {"trade_day": "2026-01-07", "instrument_id": "B1", "ret_1d": 0.015, "sw_l1_code": "801080", "sw_l1_name": "银行", "w_000300": 0.30},
            {"trade_day": "2026-01-07", "instrument_id": "B2", "ret_1d": 0.00, "sw_l1_code": "801080", "sw_l1_name": "银行", "w_000300": 0.20},
            # Day 4
            {"trade_day": "2026-01-08", "instrument_id": "A1", "ret_1d": 0.03, "sw_l1_code": "801010", "sw_l1_name": "电子", "w_000300": 0.30},
            {"trade_day": "2026-01-08", "instrument_id": "A2", "ret_1d": 0.00, "sw_l1_code": "801010", "sw_l1_name": "电子", "w_000300": 0.20},
            {"trade_day": "2026-01-08", "instrument_id": "B1", "ret_1d": -0.005, "sw_l1_code": "801080", "sw_l1_name": "银行", "w_000300": 0.30},
            {"trade_day": "2026-01-08", "instrument_id": "B2", "ret_1d": 0.01, "sw_l1_code": "801080", "sw_l1_name": "银行", "w_000300": 0.20},
        ]
    )
    # Portfolio overweights A1 (70%) and holds 20% B1 + 10% cash
    positions = pl.DataFrame(
        [
            {"trade_day": d, "instrument_id": "A1", "weight": 0.70}
            for d in ("2026-01-05", "2026-01-06", "2026-01-07")
        ]
        + [
            {"trade_day": d, "instrument_id": "B1", "weight": 0.20}
            for d in ("2026-01-05", "2026-01-06", "2026-01-07")
        ]
    )

    res = compute_brinson_attribution(positions, panel, benchmark_weight_col="w_000300")
    assert res["trading_days"] == 3
    assert res["index_cons_mode"] == "month_end_ffill"
    assert res["identity_error"] < 1e-6
    reconstructed = res["allocation_effect"] + res["selection_effect"] + res["interaction_effect"]
    assert reconstructed == pytest.approx(res["total_excess_return"], abs=1e-5)
    assert res["total_excess_return"] > 0.0


def test_capacity_curve_6_tiers_monotonic_cost_and_excess_decay() -> None:
    """Across 50万 -> 5亿 tiers, impact cost must strictly increase and net annual excess must strictly decrease."""
    days = [f"2026-01-{5 + i:02d}" for i in range(10)]
    panel_rows = []
    pos_rows = []
    for idx, td in enumerate(days):
        for s_i, inst in enumerate(("600000.XSHG", "600001.XSHG", "600002.XSHG")):
            panel_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "amount_yuan": 20_000_000.0,  # 20M ADV
                    "ret_1d": 0.015 if (idx + s_i) % 2 == 0 else -0.01,
                }
            )
        # Rotate weights every day so turnover is positive
        w_a = 0.6 if idx % 2 == 0 else 0.2
        w_b = 0.2 if idx % 2 == 0 else 0.6
        pos_rows.append({"trade_day": td, "instrument_id": "600000.XSHG", "weight": w_a})
        pos_rows.append({"trade_day": td, "instrument_id": "600001.XSHG", "weight": w_b})
        pos_rows.append({"trade_day": td, "instrument_id": "600002.XSHG", "weight": 0.2})

    res = analyze_strategy_capacity(
        pl.DataFrame(pos_rows),
        pl.DataFrame(panel_rows),
        gross_annual_return=0.25,
        benchmark_annual_return=0.05,
    )
    tiers = res["tiers"]
    assert len(tiers) == len(DEFAULT_CAPACITY_TIERS_YUAN) == 6

    costs = [t["annual_impact_cost_bps"] for t in tiers]
    excesses = [t["net_annual_excess"] for t in tiers]
    for i in range(len(tiers) - 1):
        assert costs[i] < costs[i + 1], f"Impact cost not strictly increasing: {costs}"
        assert excesses[i] > excesses[i + 1], f"Net excess not strictly decreasing: {excesses}"


def test_q2c_routes_mounted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    expected = {
        "/api/v2/quant/trials/{strategy_family_id}",
        "/api/v2/quant/backtests/{run_id}/brinson",
        "/api/v2/quant/backtests/{run_id}/capacity",
    }
    assert expected.issubset(paths)
