"""Core unit tests for Package QR5: two-stage industry selection, hetero Multi-Pod, paper exec advice & stop alerts."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from app.db.connection import init_db
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.declarative_strategy import (
    DeclarativeStrategy,
    DeclarativeStrategyConfig,
    TwoStageIndustryConfig,
    compute_causal_industry_rankings,
)
from app.quant_studio.execution_multi_asset import (
    FuturesHedgeRequest,
    MultiAssetBacktestRequest,
    apply_futures_hedge_to_equity_run,
    run_multi_asset_rotation_backtest,
)
from app.quant_studio.factor_combiner import FactorCombineConfig, FactorWeightSpec
from app.quant_studio.multi_pod import MultiPodConfig, compose_multipod_portfolio
from app.quant_studio.paper_trading import (
    enrich_pending_orders_exec_advice,
    enrich_positions_stop_alerts,
)


def _make_weekdays(start: date, count: int) -> list[str]:
    out: list[str] = []
    d = start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


@pytest.mark.core
def test_qr5_two_stage_industry_selection_strictly_causal() -> None:
    days = _make_weekdays(date(2024, 1, 2), 45)
    cutoff = 30
    # 3 industries: IND_STRONG (+0.8%/d), IND_MID (+0.1%/d), IND_WEAK (-0.5%/d)
    rows_orig: list[dict[str, object]] = []
    rows_pert: list[dict[str, object]] = []
    ind_specs = [("IND_STRONG", 0.008), ("IND_MID", 0.001), ("IND_WEAK", -0.005)]

    for ind, drift in ind_specs:
        for k in range(3):
            inst = f"{ind}_{k}"
            px = 10.0
            px_p = 10.0
            for i, td in enumerate(days):
                r = drift + 0.0005 * (k - 1)
                r_p = -0.09 if (i >= cutoff and ind == "IND_STRONG") else (0.09 if (i >= cutoff and ind == "IND_WEAK") else r)
                px *= 1.0 + r
                px_p *= 1.0 + r_p
                rows_orig.append(
                    {
                        "trade_day": td,
                        "instrument_id": inst,
                        "sw_l1_code": ind,
                        "hfq_close": px,
                        "ret_1d": r,
                        "composite_score": float(10 - k),
                    }
                )
                rows_pert.append(
                    {
                        "trade_day": td,
                        "instrument_id": inst,
                        "sw_l1_code": ind,
                        "hfq_close": px_p,
                        "ret_1d": r_p,
                        "composite_score": float(10 - k),
                    }
                )

    p_orig = pl.DataFrame(rows_orig)
    p_pert = pl.DataFrame(rows_pert)

    # Causality check: industry rankings on days[:cutoff] must be identical under future perturbation
    rk_a = compute_causal_industry_rankings(p_orig, metric="sharpe_60d")
    rk_b = compute_causal_industry_rankings(p_pert, metric="sharpe_60d")
    for td in days[:cutoff]:
        assert rk_a[td] == rk_b[td], f"Lookahead leak in two-stage industry rank at {td}"

    # Verify two-stage selection picks top 1 industry (IND_STRONG) and top 2 stocks in it
    cfg = DeclarativeStrategyConfig(
        universe_id="ALL_A",
        combine_config=FactorCombineConfig(
            factors=[FactorWeightSpec(factor_id="f1", direction=1, manual_weight=1.0)],
            method="equal",
        ),
        top_n=10,
        buy_rank_limit=10,
        hold_rank_limit=10,
        max_single_weight=0.60,
        use_regime_scaler=False,
        two_stage_industry=TwoStageIndustryConfig(
            enabled=True,
            top_industries=1,
            stocks_per_industry=2,
            industry_metric="sharpe_60d",
        ),
    )
    strat = DeclarativeStrategy(strategy_id="qr5_twostage", version="v1", config=cfg)
    intents = strat.generate_intents(
        p_orig,
        days[cutoff - 1],
        context={"ranked_industries": rk_a[days[cutoff - 1]]},
    )
    ids = {it.instrument_id for it in intents}
    assert ids == {"IND_STRONG_0", "IND_STRONG_1"}


@pytest.mark.core
def test_qr5_hetero_multi_asset_and_futures_hedge_persist_into_multipod(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "test_qr5_hetero.sqlite"
    lake_root = tmp_path / "lake"
    lake_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SERENDIPITY_DB_PATH", str(db_path))
    init_db()
    qdc_ro = tmp_path / "qdc_ro"
    qdc_ro.mkdir(parents=True, exist_ok=True)
    qcfg = QuantStudioConfig(
        qdc_root=qdc_ro,
        quant_lake_root=lake_root,
        market_db_path=None,
        app_db_path=db_path,
    )

    days = _make_weekdays(date(2024, 1, 2), 45)
    rng = np.random.default_rng(99)

    # 1. Synthetic ETF panel -> run_multi_asset_rotation_backtest(persist_as_pod=True)
    etf_rows = []
    for sym, drift in [("510300.XSHG", 0.0005), ("518880.XSHG", 0.0008), ("511010.XSHG", 0.0001)]:
        px = 4.0
        for td in days:
            px *= 1.0 + drift + float(rng.normal(0.0, 0.008))
            etf_rows.append({"trade_day": td, "instrument_id": sym, "open": px, "close": px, "volume": 1e7})
    ma_res = run_multi_asset_rotation_backtest(
        MultiAssetBacktestRequest(asset_class="cn_etf", top_k=2, lookback_days=5, rebalance_interval=5, persist_as_pod=True),
        quant_config=qcfg,
        panel_override=pl.DataFrame(etf_rows),
    )
    etf_pod_id = ma_res["pod_run_id"]
    assert etf_pod_id is not None
    assert (qcfg.runs_dir / etf_pod_id / "equity.parquet").is_file()

    # 2. Synthetic stock equity + futures bars -> apply_futures_hedge_to_equity_run(persist_as_pod=True)
    s_nav = np.cumprod(1.0 + rng.normal(0.0006, 0.01, size=len(days)))
    b_nav = np.cumprod(1.0 + rng.normal(0.0002, 0.01, size=len(days)))
    eq_df = pl.DataFrame({"trade_day": days, "nav": s_nav.tolist(), "benchmark_nav": b_nav.tolist()})
    fut_df = pl.DataFrame(
        {
            "trade_day": days,
            "contract_code": ["IF2403"] * len(days),
            "settle_price": (3500.0 * b_nav).tolist(),
            "is_main": [True] * len(days),
        }
    )
    fh_res = apply_futures_hedge_to_equity_run(
        FuturesHedgeRequest(run_id="bt_stock_src", variety="IF", hedge_ratio=1.0, persist_as_pod=True),
        quant_config=qcfg,
        equity_curve_override=eq_df,
        futures_bars_override=fut_df,
    )
    fh_pod_id = fh_res["pod_run_id"]
    assert fh_pod_id is not None
    assert (qcfg.runs_dir / fh_pod_id / "equity.parquet").is_file()

    # 3. Compose heterogeneous Multi-Pod directly from persisted ETF + Futures Hedge runs!
    mp = compose_multipod_portfolio(
        MultiPodConfig(
            name="hetero_etf_plus_hedge",
            run_ids=[etf_pod_id, fh_pod_id],
            allocation_method="inv_volatility",
            rebalance_mode="causal_monthly",
            cov_lookback_days=20,
        ),
        quant_config=qcfg,
    )
    assert mp["lookahead_free"] is True
    assert len(mp["curve"]) >= 30


@pytest.mark.core
def test_qr5_paper_trading_twap_vwap_advice_and_stop_alerts() -> None:
    pending = [
        {"order_id": "o1", "instrument_id": "600001.XSHG", "side": "buy", "target_weight": 0.10},  # 100k vs 2M ADV = 5% -> VWAP
        {"order_id": "o2", "instrument_id": "600002.XSHG", "side": "buy", "target_weight": 0.10},  # 100k vs 5M ADV = 2% -> TWAP
        {"order_id": "o3", "instrument_id": "600003.XSHG", "side": "buy", "target_weight": 0.10},  # 100k vs 50M ADV = 0.2% -> Limit
    ]
    enriched_orders = enrich_pending_orders_exec_advice(
        pending,
        latest_equity=1_000_000.0,
        adv_lookup_override={
            "600001.XSHG": 2_000_000.0,
            "600002.XSHG": 5_000_000.0,
            "600003.XSHG": 50_000_000.0,
        },
    )
    by_id = {o["instrument_id"]: o for o in enriched_orders}
    assert "VWAP" in by_id["600001.XSHG"]["suggested_exec_algo"]
    assert "TWAP" in by_id["600002.XSHG"]["suggested_exec_algo"]
    assert "限价" in by_id["600003.XSHG"]["suggested_exec_algo"]
    assert by_id["600001.XSHG"]["estimated_impact_bps"] > by_id["600003.XSHG"]["estimated_impact_bps"]

    positions = [
        {"instrument_id": "600001.XSHG", "avg_cost": 10.0, "last_price": 8.9},   # -11% -> stop_loss_triggered
        {"instrument_id": "600002.XSHG", "avg_cost": 10.0, "last_price": 10.9},  # peak 12.0 (+20%), now 10.9 (-9.1% from peak) -> trailing_stop_triggered
        {"instrument_id": "600003.XSHG", "avg_cost": 10.0, "last_price": 9.2},   # near 9.0 stop (+2.2%) -> near_stop_loss
        {"instrument_id": "600004.XSHG", "avg_cost": 10.0, "last_price": 10.5},  # normal
    ]
    enriched_pos = enrich_positions_stop_alerts(
        positions,
        peak_price_map={"600002.XSHG": 12.0},
        stop_loss_pct=0.10,
        trailing_activate_pct=0.15,
        trailing_drawdown_pct=0.08,
    )
    p_by_id = {p["instrument_id"]: p for p in enriched_pos}
    assert p_by_id["600001.XSHG"]["alert_status"] == "stop_loss_triggered"
    assert p_by_id["600002.XSHG"]["alert_status"] == "trailing_stop_triggered"
    assert p_by_id["600002.XSHG"]["trailing_stop_price"] == 11.04
    assert p_by_id["600003.XSHG"]["alert_status"] == "near_stop_loss"
    assert p_by_id["600004.XSHG"]["alert_status"] == "normal"
