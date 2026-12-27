"""Core unit tests for 12 positive-oriented classic prebuilt PIT factors & unified naming/exemption."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from app.db.connection import get_conn, init_db
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_catalog_qdc import (
    CLASSIC_PREBUILT_FACTOR_IDS,
    CLASSIC_PREBUILT_FACTOR_SPECS,
    compute_classic_prebuilt_factors,
)
from app.quant_studio.factor_diagnostic import is_traditional_baseline_factor
from app.quant_studio.factor_registry import seed_classic_prebuilt_factors


def _make_weekdays(start: date, count: int) -> list[str]:
    out: list[str] = []
    d = start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _make_panel(days: list[str], *, perturb_after: int | None = None) -> pl.DataFrame:
    rng = np.random.default_rng(2026)
    rows: list[dict[str, object]] = []
    specs = [
        # High quality, low debt, cheap PS, low vol, shrinking turnover, oversold 20d
        ("600001.XSHG", 0.005, 18.0, 45.0, 20.0, 25.0, 4.5, 1.5, 0.02, 0.15, 0.22, 9.0),
        # Low quality, high debt, expensive PS, high vol, surging turnover, overbought 20d
        ("600002.XSHG", 0.030, 3.0, 12.0, 2.0, 78.0, 0.5, 12.0, 0.08, -0.05, 0.03, 12.0),
        # Missing fundamentals row to check ADR-02 NULL preservation
        ("600003.XSHG", 0.015, None, None, None, None, None, -5.0, 0.03, None, None, 0.0),
    ]
    for inst, vol, roic, gm, roe, debt, divy, ps, turn, rev3m, gr, chip50 in specs:
        px = 10.0
        for i, td in enumerate(days):
            r = float(rng.normal(0.0005 if inst == "600002.XSHG" else -0.0005, vol))
            if perturb_after is not None and i >= perturb_after:
                r = 0.095 if (i % 2 == 0) else -0.095
            px *= 1.0 + r
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "close": px,
                    "hfq_close": px,
                    "ret_1d": r,
                    "turnover_free": turn * (0.5 if inst == "600001.XSHG" and i == len(days) - 1 else 1.0),
                    "ps_ttm": ps,
                    "dividend_yield_ttm": divy,
                    "fin_roic": roic,
                    "fin_gross_margin": gm,
                    "fin_roe_kcjq": roe,
                    "fin_debt_to_assets": debt,
                    "eps_fy1_rev_3m": rev3m,
                    "eps_fy1_growth": gr,
                    "chip_cost_50pct": chip50,
                }
            )
    return pl.DataFrame(rows)


@pytest.mark.core
def test_classic_prebuilt_12_factors_positive_orientation_adr02_and_zero_lookahead(tmp_path: Path) -> None:
    qdc_ro = tmp_path / "qdc"
    lake = tmp_path / "lake"
    qdc_ro.mkdir()
    lake.mkdir()
    prov = QdcDuckDbPanelProvider(
        QuantStudioConfig(qdc_root=qdc_ro, quant_lake_root=lake, market_db_path=None, app_db_path=None)
    )

    days = _make_weekdays(date(2024, 1, 2), 90)
    cutoff = 60
    p_orig = _make_panel(days)
    p_pert = _make_panel(days, perturb_after=cutoff)

    f_orig = compute_classic_prebuilt_factors(prov, panel=p_orig)
    f_pert = compute_classic_prebuilt_factors(prov, panel=p_pert)

    assert len(CLASSIC_PREBUILT_FACTOR_IDS) == 12
    assert all(spec["direction"] == 1 for spec in CLASSIC_PREBUILT_FACTOR_SPECS)

    # 1. Strict zero-lookahead invariance on prefix [0:cutoff]
    cut_day = days[cutoff - 1]
    pre_a = f_orig.filter(pl.col("trade_day") <= cut_day).sort(["trade_day", "instrument_id"])
    pre_b = f_pert.filter(pl.col("trade_day") <= cut_day).sort(["trade_day", "instrument_id"])
    for fid in CLASSIC_PREBUILT_FACTOR_IDS:
        va = pre_a[fid].to_numpy()
        vb = pre_b[fid].to_numpy()
        mask = np.isfinite(va) & np.isfinite(vb)
        assert np.array_equal(np.isfinite(va), np.isfinite(vb)), f"Null mask mismatch for {fid}"
        if np.any(mask):
            assert float(np.max(np.abs(va[mask] - vb[mask]))) < 1e-12, f"Lookahead leak in {fid}"

    # 2. Positive-oriented semantics check on last day
    last_day = days[-1]
    last_rows = {
        str(r["instrument_id"]): r
        for r in f_orig.filter(pl.col("trade_day") == last_day).to_dicts()
    }
    good = last_rows["600001.XSHG"]
    bad = last_rows["600002.XSHG"]
    miss = last_rows["600003.XSHG"]

    assert good["classic_roic_quality"] > bad["classic_roic_quality"]
    assert good["classic_gross_margin"] > bad["classic_gross_margin"]
    assert good["classic_roe_deducted"] > bad["classic_roe_deducted"]
    assert good["classic_low_debt"] > bad["classic_low_debt"]
    assert good["classic_dividend_yield"] > bad["classic_dividend_yield"]
    assert good["classic_low_ps"] > bad["classic_low_ps"]
    assert good["classic_low_vol_120d"] > bad["classic_low_vol_120d"]
    assert good["classic_turnover_shrink_20d"] > bad["classic_turnover_shrink_20d"]
    assert good["classic_analyst_rev_3m"] > bad["classic_analyst_rev_3m"]
    assert good["classic_analyst_growth"] > bad["classic_analyst_growth"]

    # 3. ADR-02 NULL preservation (never zero-fill missing/invalid ps<=0 or chip50<=0)
    assert miss["classic_roic_quality"] is None
    assert miss["classic_low_ps"] is None
    assert miss["classic_chip_overhang_cgo"] is None


@pytest.mark.core
def test_seed_classic_prebuilt_factors_idempotent_and_baseline_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "classic_seed.sqlite"
    qdc_ro = tmp_path / "qdc"
    lake = tmp_path / "lake"
    qdc_ro.mkdir()
    (lake / "pit_panels").mkdir(parents=True)
    monkeypatch.setenv("SERENDIPITY_DB_PATH", str(db_path))
    init_db()

    days = _make_weekdays(date(2024, 1, 2), 35)
    panel = _make_panel(days)
    panel.write_parquet(lake / "pit_panels" / "2024.parquet")

    qcfg = QuantStudioConfig(qdc_root=qdc_ro, quant_lake_root=lake, market_db_path=None, app_db_path=db_path)
    prov = QdcDuckDbPanelProvider(qcfg)

    res1 = seed_classic_prebuilt_factors(prov, register_in_db=True)
    res2 = seed_classic_prebuilt_factors(prov, register_in_db=True)  # idempotent 2nd run
    assert res1["count"] == 12
    assert res2["count"] == 12

    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT factor_id, name, direction, status FROM quant_factor_v1 WHERE factor_id LIKE 'classic_%'"
        ).fetchall()
    finally:
        conn.close()

    assert len(rows) == 12
    for r in rows:
        fid = str(r["factor_id"])
        assert int(r["direction"]) == 1
        assert str(r["status"]) == "validated"
        assert " · " in str(r["name"])
        assert (lake / "factors" / fid / "v1.parquet").is_file()
        assert is_traditional_baseline_factor(fid) is True
