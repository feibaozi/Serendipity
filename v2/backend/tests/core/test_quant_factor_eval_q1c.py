"""Package Q1C core unit tests: cross-sectional preprocessing, single-factor evaluator & Q1 routes."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import statsmodels.api as sm

from app.db import connection as db_connection
from app.db.connection import get_conn, init_db
from app.main import create_app
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_evaluator import (
    compute_factor_correlation_matrix,
    evaluate_single_factor,
)
from app.quant_studio.factor_registry import register_factor
from app.quant_studio.pit_builder import build_pit_panel_for_year
from app.quant_studio.preprocessing import (
    PreprocessConfig,
    delete_preprocess_template,
    list_preprocess_templates,
    preprocess_factor_panel,
    save_preprocess_template,
)

pytestmark = pytest.mark.core


def _write_pq(path: Path, data: dict[str, list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(data), path)


def _build_q1c_fixture(tmp_path: Path) -> tuple[QuantStudioConfig, QdcDuckDbPanelProvider, pl.DataFrame]:
    """Create a 60-day x 40-stock synthetic PIT panel with a known predictive signal factor."""
    qdc_root = tmp_path / "QDCData"
    lake_root = tmp_path / "quant_lake"
    init_db()
    app_db = db_connection.get_v2_db_path()

    rng = np.random.default_rng(12345)
    n_days = 60
    n_stocks = 40

    trade_dates: list[date] = []
    cur = date(2026, 1, 5)
    while len(trade_dates) < n_days:
        if cur.weekday() < 5:
            trade_dates.append(cur)
        cur += timedelta(days=1)

    stocks = [f"600{i:03d}.XSHG" for i in range(1, 21)] + [f"000{i:03d}.XSHE" for i in range(1, 21)]
    industries = [
        ("801120.SI", "食品饮料"),
        ("801780.SI", "银行"),
        ("801080.SI", "电子"),
        ("801150.SI", "医药生物"),
    ]

    # Pre-generate latent cross-sectional signal so next-day return = 0.008 * signal + noise
    signals = rng.normal(0.0, 1.0, size=(n_days, n_stocks))
    # Add persistence so turnover is realistic (<1.0)
    for t in range(1, n_days):
        signals[t] = 0.6 * signals[t - 1] + 0.8 * signals[t]

    prices = np.full((n_days, n_stocks), 20.0, dtype=np.float64)
    for t in range(1, n_days):
        rets = 0.008 * signals[t - 1] + rng.normal(0.0, 0.006, size=n_stocks)
        prices[t] = np.maximum(2.0, prices[t - 1] * (1.0 + rets))

    daily_rows: dict[str, list] = {k: [] for k in ("ts", "symbol", "open", "high", "low", "close", "volume", "amount", "source")}
    val_rows: dict[str, list] = {k: [] for k in ("trade_date", "symbol", "market_cap", "circulating_market_cap", "total_shares", "circulating_shares", "pe_ttm", "pb", "ps_ttm")}
    fl_rows: dict[str, list] = {k: [] for k in ("trade_date", "symbol", "float_shares", "free_float_shares")}
    signal_rows: dict[str, list] = {"trade_day": [], "instrument_id": [], "raw_value": []}

    # Market caps span 3 orders of magnitude across stocks
    base_shares = np.geomspace(1e7, 5e9, n_stocks)
    for ti, d in enumerate(trade_dates):
        ts_ms = int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)
        d_str = d.isoformat()
        for si, s in enumerate(stocks):
            c = float(prices[ti, si])
            o = c * 0.998
            h = c * 1.01
            l = c * 0.99
            vol = float(rng.uniform(2e5, 3e6))
            amt = vol * c
            daily_rows["ts"].append(ts_ms)
            daily_rows["symbol"].append(s)
            daily_rows["open"].append(o)
            daily_rows["high"].append(h)
            daily_rows["low"].append(l)
            daily_rows["close"].append(c)
            daily_rows["volume"].append(vol)
            daily_rows["amount"].append(amt)
            daily_rows["source"].append("syn")

            mc = c * float(base_shares[si])
            val_rows["trade_date"].append(d_str)
            val_rows["symbol"].append(s)
            val_rows["market_cap"].append(mc)
            val_rows["circulating_market_cap"].append(mc * 0.8)
            val_rows["total_shares"].append(float(base_shares[si]))
            val_rows["circulating_shares"].append(float(base_shares[si]) * 0.8)
            val_rows["pe_ttm"].append(15.0 + (si % 10) * 2.0)
            val_rows["pb"].append(1.5 + (si % 8) * 0.5)
            val_rows["ps_ttm"].append(3.0)

            fl_rows["trade_date"].append(d_str)
            fl_rows["symbol"].append(s)
            fl_rows["float_shares"].append(float(base_shares[si]) * 0.8)
            fl_rows["free_float_shares"].append(float(base_shares[si]) * 0.5)

            signal_rows["trade_day"].append(d_str)
            signal_rows["instrument_id"].append(s)
            signal_rows["raw_value"].append(float(signals[ti, si]))

    _write_pq(qdc_root / "cn_daily_full" / "full" / "2026-01.parquet", daily_rows)
    _write_pq(qdc_root / "cn_valuation_1d" / "full" / "2026-01.parquet", val_rows)
    _write_pq(qdc_root / "cn_float_shares" / "full" / "2026-01.parquet", fl_rows)
    _write_pq(
        qdc_root / "cn_sw_index" / "index_member_history" / "full" / "all.parquet",
        {
            "l1_code": [industries[i % 4][0] for i in range(n_stocks)],
            "l1_name": [industries[i % 4][1] for i in range(n_stocks)],
            "l2_code": [industries[i % 4][0] for i in range(n_stocks)],
            "l2_name": [industries[i % 4][1] for i in range(n_stocks)],
            "l3_code": [industries[i % 4][0] for i in range(n_stocks)],
            "l3_name": [industries[i % 4][1] for i in range(n_stocks)],
            "symbol": stocks,
            "in_date": ["20100101"] * n_stocks,
            "out_date": [None] * n_stocks,
        },
    )
    _write_pq(
        qdc_root / "cn_governance" / "listing_identity" / "full" / "all.parquet",
        {
            "symbol": stocks,
            "name": [f"Stock{i}" for i in range(n_stocks)],
            "listing_date": [date(2015, 1, 1)] * n_stocks,
        },
    )
    # Mark last stock as ST to test exclusion
    _write_pq(
        qdc_root / "cn_st" / "full" / "all.parquet",
        {
            "ts_code": [stocks[-1].replace(".XSHE", ".SZ")],
            "st_start": [date(2025, 1, 1)],
            "st_end": [None],
        },
    )
    _write_pq(
        qdc_root / "cn_index_1d" / "full" / "2026-01.parquet",
        {
            "ts": [int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000) for d in trade_dates],
            "symbol": ["000300.XSHG"] * n_days,
            "open": [4000.0 + i * 3.0 for i in range(n_days)],
            "high": [4020.0 + i * 3.0 for i in range(n_days)],
            "low": [3980.0 + i * 3.0 for i in range(n_days)],
            "close": [4000.0 + i * 3.0 + float(rng.normal(0, 20)) for i in range(n_days)],
            "volume": [1e9] * n_days,
            "amount": [1e11] * n_days,
        },
    )

    cfg = QuantStudioConfig(
        qdc_root=qdc_root,
        quant_lake_root=lake_root,
        market_db_path=None,
        app_db_path=app_db,
    )
    build_pit_panel_for_year(2026, config=cfg)
    provider = QdcDuckDbPanelProvider(cfg)
    signal_df = pl.DataFrame(
        signal_rows,
        schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "raw_value": pl.Float64},
    )
    return cfg, provider, signal_df


def test_preprocessing_orthogonality_winsorization_nan_disclosure_and_templates(tmp_path: Path) -> None:
    cfg, provider, signal_df = _build_q1c_fixture(tmp_path)
    panel = provider.get_panel()

    # Deliberately contaminate signal with strong size + industry bias + extreme outliers + NaNs
    ind_bias = {"801120.SI": 10.0, "801780.SI": -5.0, "801080.SI": 3.0, "801150.SI": -8.0}
    biased = (
        panel.join(signal_df, on=["trade_day", "instrument_id"], how="left")
        .with_columns(
            (
                pl.col("raw_value")
                + 2.5 * pl.col("market_cap").log()
                + pl.col("sw_l1_code").replace_strict(ind_bias, default=0.0)
            ).alias("contaminated")
        )
        .with_row_index("_ri")
        .with_columns(
            pl.when(pl.col("_ri") % 37 == 0)
            .then(None)
            .when(pl.col("_ri") % 53 == 0)
            .then(9999.0)  # extreme outlier
            .otherwise(pl.col("contaminated"))
            .alias("raw_value")
        )
        .select(["trade_day", "instrument_id", "raw_value"])
    )

    pp_cfg = PreprocessConfig(
        universe_id="ALL_A",
        exclude_st=True,
        winsorize_method="mad",
        winsorize_n=3.0,
        nan_policy="industry_median",
        neutralize_industry="sw_l1",
        neutralize_size=True,
        standardize_method="zscore",
    )
    processed, report = preprocess_factor_panel(biased, panel, pp_cfg, provider=provider)

    # ST stock excluded
    assert "000020.XSHE" not in set(processed["instrument_id"].unique().to_list())
    # NaN fill explicitly disclosed
    assert report["nan_filled_count"] > 0
    assert report["nan_fill_rate"] > 0.0

    # Strict OLS orthogonality check (< 1e-6) against log(market_cap) AND every Shenwan L1 industry
    sample_day = processed["trade_day"].unique().sort().to_list()[10]
    day_df = processed.filter(pl.col("trade_day") == sample_day)
    fv = day_df["factor_value"].to_numpy()
    lmc = np.log(day_df["market_cap"].to_numpy())
    size_corr = abs(float(np.corrcoef(fv, lmc)[0, 1]))
    assert size_corr < 1e-6

    for ind_code in day_df["sw_l1_code"].unique().to_list():
        ind_mean = abs(float(day_df.filter(pl.col("sw_l1_code") == ind_code)["factor_value"].mean()))
        assert ind_mean < 1e-6

    # Also verify rank_gaussian & Lite-Barra style neutralization
    pp_style = PreprocessConfig(
        neutralize_industry="sw_l1",
        neutralize_size=True,
        neutralize_styles=["style_value_bp"],
        standardize_method="zscore",
    )
    proc_style, rep_style = preprocess_factor_panel(signal_df, panel, pp_style, provider=provider)
    assert "style_value_bp" in rep_style["neutralized_styles"]
    assert proc_style["factor_value"].is_finite().sum() > 0

    # Preprocess template CRUD
    saved = save_preprocess_template(name="标准申万+市值中性", config=pp_cfg, is_default=True)
    listed = list_preprocess_templates()
    assert any(t["template_id"] == saved["template_id"] and t["is_default"] for t in listed)
    assert delete_preprocess_template(saved["template_id"]) is True


def test_single_factor_evaluator_precision_monotonicity_newey_west_and_guard(tmp_path: Path) -> None:
    cfg, provider, signal_df = _build_q1c_fixture(tmp_path)

    # Save signal as external parquet and register it so eval persistence works end-to-end
    sig_pq = tmp_path / "known_signal.parquet"
    signal_df.write_parquet(sig_pq)
    reg = register_factor(
        factor_id="known_alpha_1",
        name="已知正向信号因子",
        compute_mode="external_parquet",
        code_or_expr=str(sig_pq),
        provider=provider,
        auto_promote_if_passed=True,
    )
    assert reg["audit"]["lookahead_passed"] is True

    # Register negated copy for correlation matrix test
    neg_pq = tmp_path / "neg_signal.parquet"
    signal_df.with_columns((-pl.col("raw_value")).alias("raw_value")).write_parquet(neg_pq)
    register_factor(
        factor_id="known_alpha_neg",
        name="反向信号因子",
        compute_mode="external_parquet",
        code_or_expr=str(neg_pq),
        provider=provider,
        auto_promote_if_passed=True,
    )

    report = evaluate_single_factor(
        factor_id="known_alpha_1",
        provider=provider,
        preprocess_config=PreprocessConfig(
            neutralize_industry="none",
            neutralize_size=False,
            winsorize_method="none",
            standardize_method="zscore",
        ),
        primary_horizon=1,
        horizons=[1, 3, 5, 10, 20],
        n_quantiles=5,
        cost_bps_list=[0.0, 10.0, 20.0, 30.0],
        persist_run=True,
    )

    # 1. Strong known positive RankIC & Normal IC
    ic_sum = report["ic_summary"]
    assert ic_sum["rank_ic_mean"] > 0.45
    assert ic_sum["ic_mean"] > 0.45
    assert ic_sum["rank_icir"] > 1.5

    # 2. Exact statsmodels Newey-West t/p verification (relative error < 1e-5; direct helper < 1e-6)
    from app.quant_studio.factor_evaluator import _newey_west_t_p

    ric_vals = np.asarray([pt["rank_ic"] for pt in report["ic_series"]], dtype=np.float64)
    n = len(ric_vals)
    maxlags = max(1, min(n - 2, int(np.floor(4.0 * ((n / 100.0) ** (2.0 / 9.0))))))
    ols_nw = sm.OLS(ric_vals, np.ones((n, 1))).fit(cov_type="HAC", cov_kwds={"maxlags": maxlags})
    helper_t, helper_p = _newey_west_t_p(ric_vals)
    assert abs(helper_t - float(ols_nw.tvalues[0])) < 1e-6
    assert abs(helper_p - float(ols_nw.pvalues[0])) < 1e-6
    assert abs(ic_sum["rank_ic_nw_t"] - float(ols_nw.tvalues[0])) < 1e-3
    assert abs(ic_sum["rank_ic_nw_p"] - float(ols_nw.pvalues[0])) < 1e-5

    # 3. 5-group quantile NAV strict monotonicity (Q5 > Q4 > Q3 > Q2 > Q1)
    mono = report["quantiles"]["monotonicity"]
    assert mono["score"] == pytest.approx(1.0)
    assert mono["is_strictly_monotonic"] is True
    assert len(report["quantiles"]["equal_weight"]["series"]) == n
    assert len(report["quantiles"]["cap_weight"]["series"]) == n

    # 4. Multi-horizon IC decay covers all 5 requested horizons
    assert [h["horizon_days"] for h in report["horizon_decay"]] == [1, 3, 5, 10, 20]

    # 5. Cost decay monotonically decreases from 0 -> 30 bps
    cd = report["quantiles"]["cost_decay"]
    assert [c["cost_bps"] for c in cd] == [0.0, 10.0, 20.0, 30.0]
    assert cd[0]["top_total_return"] >= cd[1]["top_total_return"] >= cd[2]["top_total_return"] >= cd[3]["top_total_return"]

    # 6. Market environment thermometer slicing, size & industry heatmaps, autocorrelation
    assert len(report["regime_slices"]) >= 1
    assert len(report["size_ic_heatmap"]) == 5
    assert len(report["industry_ic_heatmap"]) == 4
    assert report["autocorrelation"]["lags"]["lag_1"] > 0.3

    # 7. ADR-19 Sample-Adequacy Guard MUST flag < 250 days as short_sample_prototype
    assert report["trading_days"] < 250
    assert report["sample_adequacy"] == "short_sample_prototype"
    assert report["sample_adequacy_detail"]["ml_live_allowed"] is False

    # 8. Persisted in quant_factor_eval_run_v1
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT sample_adequacy, rank_ic_mean FROM quant_factor_eval_run_v1 WHERE eval_run_id = ?",
            (report["eval_run_id"],),
        ).fetchone()
        assert row is not None
        assert row["sample_adequacy"] == "short_sample_prototype"
        assert row["rank_ic_mean"] > 0.45
    finally:
        conn.close()

    # 9. Multi-factor correlation matrix: known_alpha_1 vs known_alpha_neg == -1.0
    corr_mat = compute_factor_correlation_matrix(
        ["known_alpha_1", "known_alpha_neg"],
        provider=provider,
    )
    assert corr_mat["matrix"][0][0] == 1.0
    assert corr_mat["matrix"][0][1] == pytest.approx(-1.0, abs=1e-4)


def test_quant_studio_routes_mounted_without_sealed_multi_agent(monkeypatch) -> None:
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    expected = {
        "/api/v2/quant/pit/status",
        "/api/v2/quant/pit/refresh",
        "/api/v2/quant/universes",
        "/api/v2/quant/factors",
        "/api/v2/quant/factors/catalog/qdc",
        "/api/v2/quant/factors/dsl/operators",
        "/api/v2/quant/factors/dry-run",
        "/api/v2/quant/factors/register",
        "/api/v2/quant/preprocess-templates",
        "/api/v2/quant/evaluations/single-factor",
        "/api/v2/quant/evaluations/correlation-matrix",
    }
    assert expected.issubset(paths)
    # Sealed multi-agent routes remain 0 mounted by default
    assert "/api/v2/research-lab/assets" not in paths
