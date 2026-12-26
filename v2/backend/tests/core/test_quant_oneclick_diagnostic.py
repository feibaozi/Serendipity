"""Offline core tests for QD1: one-click 6-group single-factor diagnostic & tournament."""
from __future__ import annotations

from datetime import date, timedelta
import math
from pathlib import Path
import sqlite3
from typing import Any

import numpy as np
import polars as pl
import pytest

from app.main import create_app
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_diagnostic import (
    is_traditional_baseline_factor,
    run_factor_tournament,
    run_single_factor_diagnostic,
)


def _build_synthetic_pit_provider(tmp_path: Path, n_days: int = 45, n_stocks: int = 36) -> tuple[QdcDuckDbPanelProvider, dict[str, pl.DataFrame]]:
    """Build an isolated synthetic PIT panel with HS300/ZZ500/ZZ1000 weights & 4 test factors."""
    rng = np.random.default_rng(20261227)
    lake_root = tmp_path / "quant_lake"
    pit_dir = lake_root / "pit_panels"
    pit_dir.mkdir(parents=True, exist_ok=True)
    factors_dir = lake_root / "factors"
    factors_dir.mkdir(parents=True, exist_ok=True)

    start = date(2025, 1, 2)
    days: list[str] = []
    cur = start
    while len(days) < n_days:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    industries = ["电子", "医药生物", "计算机", "银行"]
    insts = [f"{600000 + i:06d}.XSHG" if i < n_stocks // 2 else f"{1 + i:06d}.XSHE" for i in range(n_stocks)]
    base_mcap = np.exp(np.linspace(np.log(3e9), np.log(2e11), n_stocks))

    # Generate latent predictive signals:
    # - alpha_strong: strongly predicts T+5 return, orthogonal to size/industry
    # - alpha_clone: highly correlated (>0.92) with alpha_strong
    # - alpha_ortho: orthogonal to alpha_strong, predicts T+1 return
    # - alpha_noise: pure noise
    sig_strong = rng.normal(0.0, 1.0, size=(n_days, n_stocks))
    sig_ortho = rng.normal(0.0, 1.0, size=(n_days, n_stocks))
    sig_clone = 0.96 * sig_strong + 0.15 * rng.normal(0.0, 1.0, size=(n_days, n_stocks))
    sig_noise = rng.normal(0.0, 1.0, size=(n_days, n_stocks))

    # Generate daily returns driven by lagged sig_strong (5d drift) and lagged sig_ortho (1d drift)
    daily_ret = rng.normal(0.0005, 0.012, size=(n_days, n_stocks))
    for t in range(1, n_days):
        daily_ret[t] += 0.0045 * sig_ortho[t - 1]
    for t in range(1, n_days):
        look = max(0, t - 5)
        daily_ret[t] += 0.0032 * sig_strong[look]

    prices = 10.0 * np.cumprod(1.0 + daily_ret, axis=0)

    panel_rows: list[dict[str, Any]] = []
    f_rows: dict[str, list[dict[str, Any]]] = {
        "alpha_strong": [],
        "alpha_clone": [],
        "alpha_ortho": [],
        "alpha_noise": [],
        "style_value_bp": [],
    }
    for ti, d in enumerate(days):
        for si, inst in enumerate(insts):
            ind_idx = si % len(industries)
            w300 = 1.0 / 12.0 if si >= n_stocks - 12 else None
            w500 = 1.0 / 12.0 if (n_stocks // 3) <= si < (n_stocks - 12) else None
            w1000 = 1.0 / 12.0 if si < (n_stocks // 3) else None
            panel_rows.append(
                {
                    "trade_day": d,
                    "instrument_id": inst,
                    "hfq_close": float(prices[ti, si]),
                    "ret_1d": float(daily_ret[ti, si]),
                    "market_cap": float(base_mcap[si] * (1.0 + 0.02 * math.sin(ti / 5.0))),
                    "amount_yuan": 1.2e8,
                    "listed_days": 500,
                    "is_st": False,
                    "is_suspended": False,
                    "is_limit_up": False,
                    "is_limit_down": False,
                    "is_one_word_limit_up": False,
                    "is_one_word_limit_down": False,
                    "is_tradable": True,
                    "sw_l1_code": f"SW{ind_idx + 1}",
                    "sw_l1_name": industries[ind_idx],
                    "sw_l2_code": f"SW{ind_idx + 1}01",
                    "w_000300": w300,
                    "w_000905": w500,
                    "w_000852": w1000,
                }
            )
            f_rows["alpha_strong"].append({"trade_day": d, "instrument_id": inst, "raw_value": float(sig_strong[ti, si])})
            f_rows["alpha_clone"].append({"trade_day": d, "instrument_id": inst, "raw_value": float(sig_clone[ti, si])})
            f_rows["alpha_ortho"].append({"trade_day": d, "instrument_id": inst, "raw_value": float(sig_ortho[ti, si])})
            f_rows["alpha_noise"].append({"trade_day": d, "instrument_id": inst, "raw_value": float(sig_noise[ti, si])})
            f_rows["style_value_bp"].append({"trade_day": d, "instrument_id": inst, "raw_value": float(-sig_strong[ti, si])})

    pl.DataFrame(panel_rows).write_parquet(pit_dir / "pit_daily_2025.parquet")

    factor_dfs: dict[str, pl.DataFrame] = {}
    for fid, rows in f_rows.items():
        df = pl.DataFrame(rows)
        factor_dfs[fid] = df
        fdir = factors_dir / fid
        fdir.mkdir(parents=True, exist_ok=True)
        df.write_parquet(fdir / "v1.parquet")

    cfg = QuantStudioConfig(
        quant_lake_root=lake_root,
        qdc_root=tmp_path / "empty_qdc",
        market_db_path=tmp_path / "empty_market.sqlite",
        app_db_path=tmp_path / "empty_app.sqlite",
    )
    prov = QdcDuckDbPanelProvider(config=cfg)
    return prov, factor_dfs


def _seed_isolated_factor_db(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE quant_factor_v1 (
                factor_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                compute_mode TEXT NOT NULL,
                source_kind TEXT NOT NULL,
                status TEXT NOT NULL,
                active_version TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE quant_factor_version_v1 (
                factor_id TEXT NOT NULL,
                version TEXT NOT NULL,
                parquet_rel_path TEXT,
                PRIMARY KEY (factor_id, version)
            )
            """
        )
        entries = [
            ("alpha_strong", "强信号合成因子", "serendipity_alpha", "python_script", "in_house", "validated", "v1"),
            ("alpha_clone", "强信号克隆因子", "serendipity_alpha", "python_script", "in_house", "validated", "v1"),
            ("alpha_ortho", "正交短周期因子", "serendipity_alpha", "python_script", "in_house", "validated", "v1"),
            ("alpha_noise", "纯噪声对照因子", "serendipity_alpha", "python_script", "in_house", "validated", "v1"),
            ("style_value_bp", "Lite-Barra 估值风格", "style_barra", "qdc_native", "qdc_native", "validated", "v1"),
            ("missing_factor", "缺盘测试因子", "serendipity_alpha", "python_script", "in_house", "validated", "v1"),
        ]
        for row in entries:
            conn.execute("INSERT INTO quant_factor_v1 VALUES (?, ?, ?, ?, ?, ?, ?)", row)
            conn.execute(
                "INSERT INTO quant_factor_version_v1 VALUES (?, ?, ?)",
                (row[0], row[6], f"factors/{row[0]}/v1.parquet"),
            )
        conn.commit()
    finally:
        conn.close()


@pytest.mark.core
def test_single_factor_diagnostic_six_groups_auto_peak_and_readonly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "app_ro_test.sqlite"
    _seed_isolated_factor_db(db_path)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(db_path))
    prov, _ = _build_synthetic_pit_provider(tmp_path, n_days=45, n_stocks=36)

    mtime_before = db_path.stat().st_mtime_ns
    res = run_single_factor_diagnostic(
        factor_id="alpha_strong",
        auto_peak_horizon=True,
        horizons=(1, 3, 5, 10, 20),
        include_orthogonality=True,
        provider=prov,
    )
    mtime_after = db_path.stat().st_mtime_ns

    assert mtime_before == mtime_after
    assert res["writes_performed"] is False
    assert res["llm_calls"] == 0
    assert res["factor_id"] == "alpha_strong"
    assert res["factor_meta"]["is_traditional_baseline"] is False
    assert res["sample_adequacy"] == "short_sample_prototype"
    assert res["best_horizon"] in {1, 3, 5, 10, 20}
    assert res["suggested_direction"] in {-1, 1}
    assert len(res["groups"]) == 6
    group_keys = [g["group_key"] for g in res["groups"]]
    assert group_keys == [
        "all_a_neutral",
        "all_a_raw",
        "hs300_neutral",
        "zz500_neutral",
        "zz1000_neutral",
        "all_a_rank",
    ]
    assert res["neutralization_retention"] is not None
    assert res["neutralization_retention"] > 0.0
    assert res["best_universe_key"] in {"all_a_neutral", "hs300_neutral", "zz500_neutral", "zz1000_neutral"}
    assert len(res["primary_detail"]["ic_series"]) > 0
    assert len(res["horizon_decay"]) == 5
    # Empty QDC root -> orthogonality gracefully degrades instead of crashing
    assert res["orthogonality"]["status"] in {"empty", "unavailable"}


@pytest.mark.core
def test_single_factor_diagnostic_traditional_baseline_and_adr02_missing_universe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "app_ro_style.sqlite"
    _seed_isolated_factor_db(db_path)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(db_path))
    prov, factor_dfs = _build_synthetic_pit_provider(tmp_path, n_days=30, n_stocks=30)

    # Drop w_000300 to verify ADR-02 null degradation (no zero-fill)
    pit_file = prov.config.quant_lake_root / "pit_panels" / "pit_daily_2025.parquet"
    pl.read_parquet(pit_file).drop("w_000300").write_parquet(pit_file)

    assert is_traditional_baseline_factor("style_value_bp") is True
    assert is_traditional_baseline_factor("custom_x", compute_mode="qdc_native") is True
    assert is_traditional_baseline_factor("alpha_strong", category="serendipity_alpha") is False

    res = run_single_factor_diagnostic(
        factor_id="style_value_bp",
        factor_df=factor_dfs["style_value_bp"],
        auto_peak_horizon=False,
        primary_horizon=5,
        horizons=(1, 5),
        include_orthogonality=False,
        provider=prov,
    )
    assert res["factor_meta"]["is_traditional_baseline"] is True
    assert res["orthogonality"] is None
    assert res["best_horizon"] == 5
    hs300_row = next(g for g in res["groups"] if g["group_key"] == "hs300_neutral")
    assert hs300_row["valid_days"] == 0
    assert hs300_row["rank_ic_mean"] is None
    assert hs300_row["rank_icir"] is None
    assert hs300_row["cost_20bps_ls_annualized_return"] is None


@pytest.mark.core
def test_factor_tournament_ranking_correlation_and_low_corr_greedy_picks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "app_ro_tourn.sqlite"
    _seed_isolated_factor_db(db_path)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(db_path))
    prov, _ = _build_synthetic_pit_provider(tmp_path, n_days=45, n_stocks=36)

    mtime_before = db_path.stat().st_mtime_ns
    res = run_factor_tournament(
        universe_id="ALL_A",
        neutralize=True,
        auto_peak_horizon=True,
        horizons=(1, 5, 10),
        provider=prov,
    )
    mtime_after = db_path.stat().st_mtime_ns

    assert mtime_before == mtime_after
    assert res["writes_performed"] is False
    assert res["llm_calls"] == 0
    assert res["evaluated_count"] == 5
    assert len(res["skipped_factors"]) == 1
    assert res["skipped_factors"][0]["factor_id"] == "missing_factor"

    # Sorted descending by |RankICIR|
    icirs = [r["abs_rank_icir"] for r in res["rows"] if r["abs_rank_icir"] is not None]
    assert icirs == sorted(icirs, reverse=True)

    # Correlation matrix symmetry & diagonal == 1.0
    corr = res["correlation"]
    n = len(corr["factors"])
    assert n == 5
    mat = corr["matrix"]
    for i in range(n):
        assert mat[i][i] == 1.0
        for j in range(n):
            assert mat[i][j] == mat[j][i]

    # Greedy low-corr recommendation must NEVER pick two factors with |corr| >= 0.45
    picks = res["recommended_low_corr_ids"]
    assert len(picks) >= 1
    assert len(picks) <= 3
    pair_map = {(p["factor_a"], p["factor_b"]): p["rank_corr"] for p in corr["pairs"]}
    for i in range(len(picks)):
        for j in range(i + 1, len(picks)):
            c = pair_map.get((picks[i], picks[j])) or pair_map.get((picks[j], picks[i]))
            if c is not None:
                assert abs(float(c)) < 0.45
    # alpha_strong and alpha_clone are >0.9 correlated so they cannot both be picked
    assert not ("alpha_strong" in picks and "alpha_clone" in picks)


@pytest.mark.core
def test_qd1_active_routes_384_and_sealed_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    app = create_app()
    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2/")]
    sealed_routes = [r for r in v2_routes if getattr(r, "path", "").startswith("/api/v2/research-lab")]
    paths = {getattr(r, "path", "") for r in v2_routes}

    assert len(sealed_routes) == 0
    assert len(v2_routes) == 384
    assert "/api/v2/quant/evaluations/single-factor-diagnostic" in paths
    assert "/api/v2/quant/evaluations/tournament" in paths
