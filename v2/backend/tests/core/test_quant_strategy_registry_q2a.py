"""Core unit tests for Quant Studio Package Q2A:
Multi-factor combiner (zero lookahead + orthogonalization),
DeclarativeStrategy (Rank Buffer turnover suppression + 5 weighting rules + Market Regime scaler),
Strategy Registry & Lineage DAG, and Q2A REST route mounting.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from app.db.connection import init_db
from app.main import create_app
from app.quant_studio.contracts import StrategyContract
from app.quant_studio.declarative_strategy import (
    DeclarativeStrategy,
    DeclarativeStrategyConfig,
    select_rebalance_days,
)
from app.quant_studio.factor_combiner import (
    FactorCombineConfig,
    FactorWeightSpec,
    _orthogonalize_matrix,
    combine_factors,
)
from app.quant_studio.strategy_registry import (
    get_strategy_detail,
    list_strategies,
    load_declarative_strategy,
    query_lineage_dag,
    record_lineage_edge,
    register_declarative_strategy,
)

pytestmark = pytest.mark.core


def _build_synthetic_panel_and_factors(
    n_days: int = 45,
    n_stocks: int = 40,
    seed: int = 202604,
) -> tuple[pl.DataFrame, dict[str, pl.DataFrame]]:
    """Build deterministic multi-day PIT-like panel with 2 factors (1 predictive, 1 noisy)."""
    rng = np.random.default_rng(seed)
    start = date(2026, 1, 5)
    trade_days: list[str] = []
    cur = start
    while len(trade_days) < n_days:
        if cur.weekday() < 5:
            trade_days.append(cur.isoformat())
        cur += timedelta(days=1)

    stocks = [f"{600000 + i:06d}.SH" for i in range(n_stocks)]
    base_alpha = rng.normal(0.0, 1.0, size=n_stocks)
    base_mcap = np.exp(rng.normal(22.5, 0.8, size=n_stocks))
    base_vol = rng.uniform(0.01, 0.04, size=n_stocks)

    rows = []
    f_good_rows = []
    f_bad_rows = []

    prices = np.full(n_stocks, 10.0, dtype=np.float64)
    for di, td in enumerate(trade_days):
        # Slowly evolving alpha + cross-sectional noise so ranks shift gently across days
        day_alpha = 0.75 * base_alpha + 0.25 * rng.normal(0.0, 1.0, size=n_stocks)
        day_bad = -0.35 * day_alpha + rng.normal(0.0, 1.0, size=n_stocks)
        # Forward-like return driven by day_alpha so f_good has positive IC
        day_ret = 0.008 * day_alpha + rng.normal(0.0, base_vol)
        prices = prices * (1.0 + np.clip(day_ret, -0.095, 0.095))

        for si, inst in enumerate(stocks):
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "hfq_close": float(prices[si]),
                    "ret_1d": float(day_ret[si]),
                    "market_cap": float(base_mcap[si]),
                    "is_st": False,
                    "is_suspended": False,
                    "is_one_word_limit_up": False,
                    "is_one_word_limit_down": False,
                    "is_tradable": True,
                }
            )
            f_good_rows.append({"trade_day": td, "instrument_id": inst, "raw_value": float(day_alpha[si])})
            f_bad_rows.append({"trade_day": td, "instrument_id": inst, "raw_value": float(day_bad[si])})

    panel = pl.DataFrame(rows)
    factors = {
        "f_good": pl.DataFrame(f_good_rows),
        "f_bad": pl.DataFrame(f_bad_rows),
    }
    return panel, factors


def test_factor_combiner_strict_zero_lookahead_truncation() -> None:
    """Truncating the panel at day T_k must produce identical weights and composite scores on T_k
    for dynamic rolling_icir and half_life_icir weighting (proving zero future IC leakage)."""
    panel, factors = _build_synthetic_panel_and_factors(n_days=45, n_stocks=40, seed=101)
    days = sorted(panel["trade_day"].unique().to_list())
    cutoff_day = days[30]

    for method in ("rolling_icir", "half_life_icir"):
        cfg = FactorCombineConfig(
            factors=[
                FactorWeightSpec(factor_id="f_good", direction=1),
                FactorWeightSpec(factor_id="f_bad", direction=1),
            ],
            method=method,
            ic_window=15,
            ic_horizon=2,
            half_life_days=7.0,
        )
        full_df, full_rep = combine_factors(cfg, panel=panel, factor_frames=factors)

        trunc_panel = panel.filter(pl.col("trade_day") <= cutoff_day)
        trunc_factors = {
            k: v.filter(pl.col("trade_day") <= cutoff_day) for k, v in factors.items()
        }
        trunc_df, trunc_rep = combine_factors(cfg, panel=trunc_panel, factor_frames=trunc_factors)

        # Weights on cutoff_day must match identically
        full_w = next(w for w in full_rep["weights_history"] if w["trade_day"] == cutoff_day)
        trunc_w = next(w for w in trunc_rep["weights_history"] if w["trade_day"] == cutoff_day)
        assert full_w["weights"] == trunc_w["weights"], f"Lookahead detected in {method} weights!"

        # Composite scores up to cutoff_day must match within 1e-9
        joined = (
            full_df.filter(pl.col("trade_day") <= cutoff_day)
            .join(trunc_df, on=["trade_day", "instrument_id"], suffix="_trunc")
            .with_columns(
                (pl.col("composite_score") - pl.col("composite_score_trunc")).abs().alias("diff")
            )
        )
        max_diff = float(joined["diff"].max())
        assert max_diff < 1e-9, f"Lookahead detected in {method} composite scores: max_diff={max_diff}"
        assert full_rep["causal_ic_lag_days"] == 2


def test_factor_combiner_orthogonalization_and_invalid_drop() -> None:
    """Verify symmetric & Gram-Schmidt orthogonalization zero out cross-factor correlation,
    and drop_invalid_ic_threshold eliminates negative-IC factors."""
    rng = np.random.default_rng(77)
    x1 = rng.normal(0, 1, size=200)
    x2 = 0.85 * x1 + 0.5 * rng.normal(0, 1, size=200)
    x3 = -0.6 * x1 + 0.5 * x2 + 0.4 * rng.normal(0, 1, size=200)
    raw = np.column_stack([x1, x2, x3])

    for mode in ("symmetric", "gram_schmidt"):
        orth = _orthogonalize_matrix(raw, mode)
        corr = np.corrcoef(orth, rowvar=False)
        off_diag = corr - np.eye(3)
        assert float(np.max(np.abs(off_diag))) < 1e-6, f"{mode} failed orthogonality: {corr}"

    # Verify invalid IC drop on rolling_ic
    panel, factors = _build_synthetic_panel_and_factors(n_days=40, n_stocks=40, seed=202)
    cfg = FactorCombineConfig(
        factors=[
            FactorWeightSpec(factor_id="f_good", direction=1),
            FactorWeightSpec(factor_id="f_bad", direction=1),
        ],
        method="rolling_ic",
        ic_window=15,
        ic_horizon=1,
        drop_invalid_ic_threshold=0.02,
    )
    _, rep = combine_factors(cfg, panel=panel, factor_frames=factors)
    last_w = rep["weights_history"][-1]
    assert "f_bad" in last_w["dropped_factors"]
    assert last_w["weights"]["f_good"] == pytest.approx(1.0, abs=1e-6)
    assert last_w["weights"]["f_bad"] == pytest.approx(0.0, abs=1e-6)


def test_declarative_strategy_rank_buffer_reduces_turnover() -> None:
    """Buy/Sell Rank Buffer (hold_rank_limit > buy_rank_limit) must reduce two-sided turnover
    compared to no-buffer (hold_rank_limit == buy_rank_limit)."""
    panel, factors = _build_synthetic_panel_and_factors(n_days=35, n_stocks=40, seed=303)
    combine_cfg = FactorCombineConfig(
        factors=[FactorWeightSpec(factor_id="f_good", direction=1)],
        method="equal",
    )

    cfg_no_buf = DeclarativeStrategyConfig(
        universe_id="ALL_A",
        combine_config=combine_cfg,
        rebalance_freq="daily",
        top_n=10,
        buy_rank_limit=10,
        hold_rank_limit=10,
        weighting_method="equal",
        max_single_weight=0.20,
        use_regime_scaler=False,
    )
    cfg_with_buf = cfg_no_buf.model_copy(update={"hold_rank_limit": 20})

    strat_no_buf = DeclarativeStrategy(strategy_id="strat_nobuf", version="v1", config=cfg_no_buf)
    strat_with_buf = DeclarativeStrategy(strategy_id="strat_buf", version="v1", config=cfg_with_buf)
    assert isinstance(strat_with_buf, StrategyContract)

    _, sum_no_buf = strat_no_buf.generate_all_intents(panel=panel, factor_frames=factors)
    _, sum_with_buf = strat_with_buf.generate_all_intents(panel=panel, factor_frames=factors)

    assert sum_no_buf["mean_two_sided_turnover"] > 0.0
    assert sum_with_buf["mean_two_sided_turnover"] < sum_no_buf["mean_two_sided_turnover"]


def test_declarative_strategy_weighting_rules_and_regime_scaler() -> None:
    """Verify all 5 weighting methods respect max_single_weight and Market Environment Thermometer
    position scaler scales gross exposure by regime_label."""
    panel, factors = _build_synthetic_panel_and_factors(n_days=25, n_stocks=35, seed=404)
    days = sorted(panel["trade_day"].unique().to_list())
    regime_df = pl.DataFrame(
        {
            "trade_day": days,
            "regime_label": [
                "主升环境" if i < 8 else ("弱势环境" if i < 16 else "退潮环境")
                for i in range(len(days))
            ],
            "regime_score": [80.0 if i < 8 else (35.0 if i < 16 else 15.0) for i in range(len(days))],
        }
    )

    combine_cfg = FactorCombineConfig(
        factors=[FactorWeightSpec(factor_id="f_good", direction=1)],
        method="equal",
    )

    for w_method in ("equal", "score_linear", "softmax", "market_cap", "inv_volatility"):
        cfg = DeclarativeStrategyConfig(
            universe_id="ALL_A",
            combine_config=combine_cfg,
            rebalance_freq="weekly",
            top_n=10,
            buy_rank_limit=10,
            hold_rank_limit=15,
            weighting_method=w_method,
            max_single_weight=0.15,
            use_regime_scaler=True,
        )
        strat = DeclarativeStrategy(strategy_id=f"strat_{w_method}", version="v1", config=cfg)
        intents, summary = strat.generate_all_intents(
            panel=panel,
            factor_frames=factors,
            regime_series=regime_df,
        )
        assert len(intents) > 0
        # Max single weight cap respected
        for it in intents:
            assert (it.target_weight or 0.0) <= 0.15 + 1e-6

        # Exposure log matches regime scaler
        by_regime = {row["regime_label"]: row["gross_exposure"] for row in summary["exposure_log"]}
        assert by_regime["主升环境"] == pytest.approx(1.0, abs=1e-4)
        assert by_regime["弱势环境"] == pytest.approx(0.4, abs=1e-4)
        assert by_regime["退潮环境"] == pytest.approx(0.2, abs=1e-4)

    # Rebalance day selection sanity
    d_days = select_rebalance_days(days, "daily")
    w_days = select_rebalance_days(days, "weekly")
    bw_days = select_rebalance_days(days, "biweekly")
    m_days = select_rebalance_days(days, "monthly")
    assert len(d_days) > len(w_days) >= len(bw_days) >= len(m_days) >= 1


def test_strategy_registry_and_lineage_dag_bidirectional() -> None:
    """Verify strategy CRUD, immutable SHA-256 versioning, provenance card,
    and forward/backward lineage DAG traversal across data_panel -> factor -> strategy."""
    init_db()
    # Seed upstream data_panel -> factor lineage edges
    record_lineage_edge(
        upstream_kind="data_panel",
        upstream_id="pit_panels/2026.parquet",
        upstream_version="2026",
        downstream_kind="factor",
        downstream_id="style_value_bp",
        downstream_version="v1",
        relation_type="computed_from",
    )
    record_lineage_edge(
        upstream_kind="data_panel",
        upstream_id="pit_panels/2026.parquet",
        upstream_version="2026",
        downstream_kind="factor",
        downstream_id="style_momentum",
        downstream_version="v1",
        relation_type="computed_from",
    )

    cfg_v1 = DeclarativeStrategyConfig(
        universe_id="HS300",
        combine_config=FactorCombineConfig(
            factors=[
                FactorWeightSpec(factor_id="style_value_bp", factor_version="v1", direction=1),
                FactorWeightSpec(factor_id="style_momentum", factor_version="v1", direction=1),
            ],
            method="rolling_icir",
            orthogonalize="symmetric",
        ),
        rebalance_freq="weekly",
        top_n=25,
        buy_rank_limit=25,
        hold_rank_limit=40,
        weighting_method="inv_volatility",
        use_regime_scaler=True,
    )
    res_v1 = register_declarative_strategy(
        strategy_id="demo_val_mom_q2a",
        name="价值动量双因子策略",
        config=cfg_v1,
        description="Value + Momentum symmetric orth with rank buffer",
        source_kind="academic_paper",
        source_metadata={"paper": "Asness et al. 2013 Value and Momentum Everywhere"},
    )
    assert res_v1["version"] == "v1"
    assert len(res_v1["config_sha256"]) == 64

    # Register immutable v2
    cfg_v2 = cfg_v1.model_copy(update={"top_n": 30, "buy_rank_limit": 30})
    res_v2 = register_declarative_strategy(
        strategy_id="demo_val_mom_q2a",
        name="价值动量双因子策略",
        config=cfg_v2,
        source_kind="academic_paper",
        source_metadata={"paper": "Asness et al. 2013 Value and Momentum Everywhere"},
    )
    assert res_v2["version"] == "v2"
    assert res_v2["config_sha256"] != res_v1["config_sha256"]

    # List, detail, and load_declarative_strategy
    listed = list_strategies(strategy_kind="declarative")
    assert any(s["strategy_id"] == "demo_val_mom_q2a" and s["active_version"] == "v2" for s in listed)

    detail = get_strategy_detail("demo_val_mom_q2a")
    assert detail is not None
    assert len(detail["versions"]) == 2
    assert detail["source_kind"] == "academic_paper"

    loaded_v1 = load_declarative_strategy("demo_val_mom_q2a", version="v1")
    assert loaded_v1.config.top_n == 25
    loaded_v2 = load_declarative_strategy("demo_val_mom_q2a")
    assert loaded_v2.config.top_n == 30

    # Backward lineage from strategy v1 -> factors + universe + data_panel
    up_dag = query_lineage_dag("strategy", "demo_val_mom_q2a", version="v1", direction="upstream")
    up_keys = {n["node_key"] for n in up_dag["nodes"]}
    assert "factor:style_value_bp@v1" in up_keys
    assert "factor:style_momentum@v1" in up_keys
    assert "universe:HS300" in up_keys
    assert "data_panel:pit_panels/2026.parquet@2026" in up_keys
    assert up_dag["upstream_count"] >= 4

    # Forward lineage from factor -> strategy v1 & v2
    down_dag = query_lineage_dag("factor", "style_value_bp", version="v1", direction="downstream")
    down_keys = {n["node_key"] for n in down_dag["nodes"]}
    assert "strategy:demo_val_mom_q2a@v1" in down_keys
    assert "strategy:demo_val_mom_q2a@v2" in down_keys


def test_q2a_routes_mounted_and_sealed_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify all 6 Q2A REST routes are mounted under /api/v2/quant/* and sealed routes stay disabled."""
    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    app = create_app()
    paths = {getattr(r, "path", "") for r in app.routes}
    expected = {
        "/api/v2/quant/factors/combine/preview",
        "/api/v2/quant/strategies",
        "/api/v2/quant/strategies/{strategy_id}",
        "/api/v2/quant/strategies/{strategy_id}/preview-intents",
        "/api/v2/quant/lineage/{kind}/{entity_id}",
    }
    assert expected.issubset(paths)
    # Single-agent lab routes are active; sealed multi-agent routes must stay absent by default
    sealed_prefixes = ("/api/v2/research/cases", "/api/v2/research/runs", "/api/v2/research/lab")
    assert not any(p.startswith(sealed_prefixes) for p in paths)
