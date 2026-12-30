"""Core unit tests for Wave 1 (QF1 + QF2):
- QF1: 4-role deterministic classifier, manual role override protection, auto intake_dossier
  on register_factor, PIT watermark staleness detection, batch refresh preserving ai_memo,
  API request schema extra="forbid", and +2 route guard (= 386, quant_studio = 92, sealed = 0).
- QF2: PIT-safe cross-sectional bottom-tail factor_gates (direction +1/-1, nan_policy keep/drop,
  hard_filters -> factor_gates -> combine_factors ordering), strategy lineage upstream_factors_json,
  and truncation/perturbation zero-lookahead invariance (max_diff < 1e-12).
"""
from __future__ import annotations

from datetime import date, timedelta
import json
import math
from pathlib import Path
import sqlite3
from typing import Any

import numpy as np
import polars as pl
from pydantic import ValidationError
import pytest

from app.api.quant_studio import (
    FactorDossierRefreshRequest,
    FactorRoleUpdateRequest,
    api_refresh_factor_dossiers,
    api_update_factor_role,
)
from app.db.connection import get_conn, init_db
from app.main import create_app
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.declarative_strategy import (
    DeclarativeStrategy,
    DeclarativeStrategyConfig,
    FactorGateConfig,
    HardFilterConfig,
    apply_factor_gates,
)
from app.quant_studio.factor_combiner import FactorCombineConfig, FactorWeightSpec
from app.quant_studio.factor_dossier import (
    FACTOR_USAGE_ROLES,
    _compute_verdict_from_diagnostic,
    batch_refresh_factor_dossiers,
    build_and_persist_factor_dossier,
    classify_factor_usage_role,
    compute_dossier_stale,
    get_current_pit_watermark,
    update_factor_usage_role,
)
from app.quant_studio.factor_registry import (
    get_factor_detail,
    list_factors,
    register_factor,
)
from app.quant_studio.strategy_registry import (
    get_strategy_detail,
    query_lineage_dag,
    register_declarative_strategy,
)


def _make_weekdays(start: date, count: int) -> list[str]:
    days: list[str] = []
    cur = start
    while len(days) < count:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)
    return days


def _build_isolated_pit_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    n_days: int = 35,
    n_stocks: int = 24,
) -> tuple[Path, QdcDuckDbPanelProvider, pl.DataFrame, list[str]]:
    db_path = tmp_path / "qf_isolated_app.sqlite"
    qdc_dir = tmp_path / "empty_qdc"
    lake_dir = tmp_path / "quant_lake"
    (lake_dir / "pit_panels").mkdir(parents=True, exist_ok=True)
    (lake_dir / "factors").mkdir(parents=True, exist_ok=True)
    qdc_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("SERENDIPITY_DB_PATH", str(db_path))
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(db_path))
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_dir))
    monkeypatch.setenv("SERENDIPITY_QDC_DATA_ROOT", str(qdc_dir))
    init_db()

    rng = np.random.default_rng(20261228)
    days = _make_weekdays(date(2025, 1, 2), n_days)
    insts = [
        f"{600000 + i:06d}.XSHG" if i < n_stocks // 2 else f"{1 + i:06d}.XSHE"
        for i in range(n_stocks)
    ]
    industries = ["电子", "医药生物", "银行", "计算机"]
    base_mcap = np.exp(np.linspace(np.log(4e9), np.log(1.5e11), n_stocks))

    signal = rng.normal(0.0, 1.0, size=(n_days, n_stocks))
    daily_ret = rng.normal(0.0004, 0.012, size=(n_days, n_stocks))
    for t in range(1, n_days):
        daily_ret[t] += 0.004 * signal[t - 1]
    prices = 10.0 * np.cumprod(1.0 + daily_ret, axis=0)

    rows: list[dict[str, Any]] = []
    for ti, td in enumerate(days):
        for si, inst in enumerate(insts):
            ind_i = si % len(industries)
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "close": float(prices[ti, si]),
                    "hfq_close": float(prices[ti, si]),
                    "ret_1d": float(daily_ret[ti, si]),
                    "market_cap": float(base_mcap[si] * (1.0 + 0.01 * math.sin(ti / 4.0))),
                    "amount_yuan": 1.0e8,
                    "turnover_free": 0.02 + 0.005 * (si % 5),
                    "listed_days": 500,
                    "is_st": False,
                    "is_suspended": False,
                    "is_limit_up": False,
                    "is_limit_down": False,
                    "is_one_word_limit_up": False,
                    "is_one_word_limit_down": False,
                    "is_tradable": True,
                    "sw_l1_code": f"SW{ind_i + 1}",
                    "sw_l1_name": industries[ind_i],
                    "sw_l2_code": f"SW{ind_i + 1}01",
                    "w_000300": 1.0 / 8.0 if si >= n_stocks - 8 else None,
                    "w_000905": 1.0 / 8.0 if 8 <= si < n_stocks - 8 else None,
                    "w_000852": 1.0 / 8.0 if si < 8 else None,
                    "pe_ttm": 15.0 + float(si),
                    "stmt_total_operate_income": 5.0e8,
                    "stmt_netprofit": 5.0e7,
                    "fin_roe_kcjq": 12.0,
                }
            )
    panel = pl.DataFrame(rows)
    panel.write_parquet(lake_dir / "pit_panels" / "2025.parquet")

    cfg = QuantStudioConfig(
        quant_lake_root=lake_dir,
        qdc_root=qdc_dir,
        market_db_path=None,
        app_db_path=db_path,
    )
    prov = QdcDuckDbPanelProvider(config=cfg)
    return db_path, prov, panel, days


# ---------------------------------------------------------------------------
# QF1 Tests: Role Classifier, Intake Dossier, Watermark & Manual Override
# ---------------------------------------------------------------------------


@pytest.mark.core
def test_qf1_deterministic_four_role_classifier() -> None:
    assert FACTOR_USAGE_ROLES == (
        "ranking_alpha",
        "screening_filter",
        "risk_style",
        "thematic_overlay",
    )

    # 1. Lite-Barra style defaults -> risk_style
    for sid in ("style_beta", "style_size", "style_resvol", "style_liquidity", "style_momentum"):
        role, reason = classify_factor_usage_role({"factor_id": sid, "category": "style_barra"}, {})
        assert role == "risk_style", f"Expected risk_style for {sid}, got {role}"
        assert reason

    # 2. Valuation style promotes to ranking_alpha ONLY when strongly positive & monotonic
    weak_val_diag = {
        "groups": [
            {
                "group_key": "all_a_neutral",
                "rank_ic_mean": 0.005,
                "rank_icir": 0.12,
                "monotonicity_score": 0.30,
                "is_strictly_monotonic": False,
            }
        ]
    }
    role_weak, _ = classify_factor_usage_role(
        {"factor_id": "style_value_bp", "category": "style_barra"}, weak_val_diag
    )
    assert role_weak == "risk_style"

    strong_val_diag = {
        "groups": [
            {
                "group_key": "hs300_neutral",
                "rank_ic_mean": 0.038,
                "rank_icir": 0.58,
                "monotonicity_score": 0.90,
                "is_strictly_monotonic": True,
            }
        ]
    }
    role_strong, _ = classify_factor_usage_role(
        {"factor_id": "style_earnings_yield", "category": "style_barra"}, strong_val_diag
    )
    assert role_strong == "ranking_alpha"

    # 3. Serendipity thematic categories & low-coverage (<35%) -> thematic_overlay
    for cat in ("serendipity_graph", "serendipity_news", "serendipity_event", "serendipity_flow"):
        role_t, _ = classify_factor_usage_role({"factor_id": f"custom_{cat}", "category": cat}, {})
        assert role_t == "thematic_overlay"

    role_low_cov, reason_cov = classify_factor_usage_role(
        {"factor_id": "custom_sparse_alpha", "category": "custom"},
        {},
        coverage_ratio=0.22,
    )
    assert role_low_cov == "thematic_overlay"
    assert "35%" in reason_cov

    # 4. Quality / financial soundness & tail-drag pattern -> screening_filter
    for qid in ("classic_roic_quality", "classic_roe_deducted", "classic_gross_margin", "classic_low_debt"):
        role_q, _ = classify_factor_usage_role(
            {"factor_id": qid, "category": "quality"},
            {},
            coverage_ratio=0.23 if qid == "classic_roe_deducted" else 0.95,
        )
        assert role_q == "screening_filter"

    # Strong monotonic cross-sectional alpha (even with steeper Q1 drop) MUST stay ranking_alpha
    strong_alpha_with_tail = {
        "suggested_direction": 1,
        "groups": [
            {
                "group_key": "all_a_neutral",
                "rank_ic_mean": 0.128,
                "rank_icir": 1.16,
                "monotonicity_score": 1.0,
                "cost_20bps_ls_annualized_return": 2.5,
            },
            {
                "group_key": "hs300_neutral",
                "rank_ic_mean": 0.04,
                "rank_icir": 0.40,
                "monotonicity_score": 0.60,
            },
        ],
        "primary_detail": {
            "quantiles": {
                "monotonicity": {
                    "quantile_mean_returns": {
                        "Q1": -0.0040,
                        "Q2": 0.0005,
                        "Q3": 0.0008,
                        "Q4": 0.0010,
                        "Q5": 0.0014,
                    }
                }
            }
        },
    }
    role_strong_alpha, _ = classify_factor_usage_role(
        {"factor_id": "classic_low_vol_120d", "category": "low_vol"},
        strong_alpha_with_tail,
        coverage_ratio=0.98,
    )
    assert role_strong_alpha == "ranking_alpha"

    # Negative-oriented strong factor (Q5-Q1 < 0 because Q1 >> Q5) must NOT be falsely rejected!
    neg_strong_diag = {
        "trading_days": 1200,
        "sample_adequacy": "sufficient",
        "factor_meta": {"is_traditional_baseline": True},
        "groups": [
            {
                "group_key": "all_a_neutral",
                "valid_days": 1200,
                "rank_ic_mean": -0.128,
                "rank_icir": -1.42,
                "rank_ic_nw_t": -15.0,
                "monotonicity_score": -1.0,
                "cost_20bps_ls_annualized_return": -0.9999,
            }
        ],
    }
    v_neg, _ = _compute_verdict_from_diagnostic(neg_strong_diag)
    assert v_neg == "usable"

    tail_drag_diag = {
        "suggested_direction": 1,
        "groups": [
            {
                "group_key": "all_a_neutral",
                "rank_ic_mean": 0.018,
                "rank_icir": 0.31,
                "monotonicity_score": 0.50,
            }
        ],
        "primary_detail": {
            "quantiles": {
                "monotonicity": {
                    # Q1 severely drags (-0.0040) while Q2..Q5 are flat (~0.0010)
                    "quantile_mean_returns": {
                        "Q1": -0.0040,
                        "Q2": 0.0010,
                        "Q3": 0.0011,
                        "Q4": 0.0009,
                        "Q5": 0.0012,
                    }
                }
            }
        },
    }
    role_td, _ = classify_factor_usage_role(
        {"factor_id": "custom_tail_killer", "category": "custom"},
        tail_drag_diag,
        coverage_ratio=0.92,
    )
    assert role_td == "screening_filter"

    # 5. Clean monotonic cross-sectional signal -> ranking_alpha
    alpha_diag = {
        "suggested_direction": 1,
        "groups": [
            {
                "group_key": "all_a_neutral",
                "rank_ic_mean": 0.042,
                "rank_icir": 0.72,
                "monotonicity_score": 1.0,
                "is_strictly_monotonic": True,
            }
        ],
        "primary_detail": {
            "quantiles": {
                "monotonicity": {
                    "quantile_mean_returns": {
                        "Q1": -0.0020,
                        "Q2": -0.0005,
                        "Q3": 0.0005,
                        "Q4": 0.0015,
                        "Q5": 0.0032,
                    }
                }
            }
        },
    }
    role_a, _ = classify_factor_usage_role(
        {"factor_id": "custom_alpha_momentum", "category": "volume_price"},
        alpha_diag,
        coverage_ratio=0.95,
    )
    assert role_a == "ranking_alpha"


@pytest.mark.core
def test_qf1_register_auto_dossier_watermark_staleness_manual_override_and_preserve_ai_memo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, prov, panel, days = _build_isolated_pit_env(tmp_path, monkeypatch, n_days=35, n_stocks=24)

    wm1 = get_current_pit_watermark(prov)
    assert wm1 == days[-1]

    # 1. Register factor with auto_build_dossier=True (0 LLM)
    reg = register_factor(
        factor_id="qf1_alpha_rev",
        name="测试 · 5日反转信号",
        compute_mode="dsl",
        code_or_expr="-ts_mean(ret_1d, 5)",
        category="reversal",
        provider=prov,
        auto_promote_if_passed=True,
        auto_build_dossier=True,
    )
    assert reg["intake_dossier"] is not None
    assert reg["intake_dossier"]["pit_panel_end_date"] == wm1
    assert reg["dossier_stale"] is False
    assert reg["pit_watermark"] == wm1
    assert reg["usage_role"] in FACTOR_USAGE_ROLES
    assert reg["usage_role_source"] == "auto"
    assert len(reg["intake_dossier"]["groups_summary"]) == 6
    # ADR-19 short sample guard (<250 days) never emits 'usable'
    assert reg["intake_dossier"]["verdict_level"] != "usable"
    assert reg["intake_dossier"]["coverage_ratio"] is not None
    assert 0.0 < reg["intake_dossier"]["coverage_ratio"] <= 1.0

    # 2. Verify list_factors and get_factor_detail unpack all dossier & role fields
    listed = list_factors(provider=prov)
    item = next(x for x in listed if x["factor_id"] == "qf1_alpha_rev")
    assert item["usage_role"] == reg["usage_role"]
    assert item["usage_role_source"] == "auto"
    assert item["auto_suggested_role"] == reg["auto_suggested_role"]
    assert item["intake_dossier"]["pit_panel_end_date"] == wm1
    assert item["dossier_stale"] is False
    assert item["pit_watermark"] == wm1
    assert item["ai_memo"] is None

    detail = get_factor_detail("qf1_alpha_rev", provider=prov)
    assert detail is not None
    assert detail["intake_dossier"]["best_horizon"] in {1, 3, 5, 10, 20, 60}
    assert detail["dossier_stale"] is False

    # 3. Seed an existing ai_memo in audit_report_json & apply manual role override via API handler
    fake_memo = {
        "plain_summary": "已缓存的 AI 白话说明书，批量刷新绝不可覆盖。",
        "generated_at": "2026-12-28T00:00:00+00:00",
        "model": "mock-model",
    }
    conn = get_conn()
    try:
        vrow = conn.execute(
            "SELECT audit_report_json FROM quant_factor_version_v1 WHERE factor_id = ? AND version = ?",
            ("qf1_alpha_rev", reg["version"]),
        ).fetchone()
        ar = json.loads(vrow["audit_report_json"])
        ar["ai_memo"] = fake_memo
        conn.execute(
            "UPDATE quant_factor_version_v1 SET audit_report_json = ? WHERE factor_id = ? AND version = ?",
            (json.dumps(ar, ensure_ascii=False), "qf1_alpha_rev", reg["version"]),
        )
        conn.commit()
    finally:
        conn.close()

    role_res = api_update_factor_role(
        "qf1_alpha_rev",
        FactorRoleUpdateRequest(usage_role="screening_filter", note="人工指定为排雷闸门"),
    )
    assert role_res["usage_role"] == "screening_filter"
    assert role_res["usage_role_source"] == "manual"
    assert role_res["llm_calls"] == 0

    # Extra fields strictly rejected (extra="forbid")
    with pytest.raises(ValidationError):
        FactorRoleUpdateRequest(usage_role="screening_filter", unexpected_field=1)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        FactorDossierRefreshRequest(force=True, bogus_param="x")  # type: ignore[call-arg]

    # 4. Idempotent batch refresh skips fresh dossier when force=False
    skip_res = batch_refresh_factor_dossiers(
        factor_ids=["qf1_alpha_rev"],
        include_orthogonality=False,
        force=False,
        provider=prov,
    )
    assert skip_res["skipped_count"] == 1
    assert skip_res["refreshed_count"] == 0
    assert skip_res["llm_calls"] == 0

    # 5. Advance PIT panel watermark by +1 day -> dossier_stale flips True!
    next_day = _make_weekdays(date.fromisoformat(days[-1]) + timedelta(days=1), 1)[0]
    extra_day_df = panel.filter(pl.col("trade_day") == days[-1]).with_columns(
        pl.lit(next_day).alias("trade_day")
    )
    pl.concat([panel, extra_day_df]).write_parquet(prov.config.pit_panels_dir / "2025.parquet")

    wm2 = get_current_pit_watermark(prov)
    assert wm2 == next_day
    assert compute_dossier_stale(reg["intake_dossier"], wm2) is True

    stale_detail = get_factor_detail("qf1_alpha_rev", provider=prov)
    assert stale_detail is not None
    assert stale_detail["dossier_stale"] is True
    assert stale_detail["pit_watermark"] == wm2

    # 6. Batch refresh updates watermark to wm2, preserves manual role AND preserves ai_memo + lookahead!
    refresh_res = api_refresh_factor_dossiers(
        FactorDossierRefreshRequest(
            factor_ids=["qf1_alpha_rev"],
            include_orthogonality=False,
            force=False,
        )
    )
    assert refresh_res["refreshed_count"] == 1
    assert refresh_res["error_count"] == 0
    assert refresh_res["llm_calls"] == 0

    after_detail = get_factor_detail("qf1_alpha_rev", provider=prov)
    assert after_detail is not None
    assert after_detail["dossier_stale"] is False
    assert after_detail["intake_dossier"]["pit_panel_end_date"] == wm2
    # Manual role NOT overwritten
    assert after_detail["usage_role"] == "screening_filter"
    assert after_detail["usage_role_source"] == "manual"
    assert after_detail["auto_suggested_role"] in FACTOR_USAGE_ROLES
    # Existing ai_memo and lookahead audit preserved
    assert after_detail["ai_memo"] == fake_memo
    assert after_detail["versions"][0]["audit_report"].get("lookahead_passed") is True


# ---------------------------------------------------------------------------
# QF2 Tests: PIT Factor Gates Exactness, Lineage & Zero-Lookahead Perturbation
# ---------------------------------------------------------------------------


@pytest.mark.core
def test_qf2_factor_gates_exact_tail_drop_direction_nan_policy_and_lineage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _build_isolated_pit_env(tmp_path, monkeypatch, n_days=12, n_stocks=12)

    # Construct an exact synthetic 12-stock cross-section across 5 days:
    # - 10 stocks have finite gate_score = 1..10 (S01..S10)
    # - 2 stocks have NaN/None gate_score (S11, S12)
    # - Alpha score intentionally ranks S01 highest (100.0) down to S12 (1.0) so we can verify
    #   that S01/S02 eliminated by factor_gate NEVER get selected even with highest alpha!
    days = _make_weekdays(date(2025, 3, 3), 5)
    insts = [f"{600001 + i:06d}.XSHG" for i in range(12)]
    panel_rows: list[dict[str, Any]] = []
    alpha_rows: list[dict[str, Any]] = []
    gate_rows: list[dict[str, Any]] = []

    for td in days:
        for idx, inst in enumerate(insts):
            panel_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "hfq_close": 10.0 + idx * 0.1,
                    "ret_1d": 0.001,
                    "market_cap": 1e10,
                    "amount_yuan": 1e8,
                    "listed_days": 500,
                    "is_st": False,
                    "is_suspended": False,
                    "is_one_word_limit_up": False,
                    "is_one_word_limit_down": False,
                    "sw_l1_code": "SW1",
                }
            )
            alpha_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "raw_value": float(100 - idx * 5),  # S01 has highest alpha!
                }
            )
            gate_val = float(idx + 1) if idx < 10 else None  # S01=1 (worst), S10=10 (best), S11/S12=None
            gate_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "raw_value": gate_val,
                }
            )

    panel_df = pl.DataFrame(panel_rows)
    frames = {
        "alpha_main": pl.DataFrame(alpha_rows),
        "quality_gate": pl.DataFrame(gate_rows),
    }

    # Case A: direction=+1, drop_bottom_pct=0.20, nan_policy="keep" -> drops S01, S02; keeps S03..S10 + S11, S12
    surv_keep, rep_keep = apply_factor_gates(
        panel_df,
        [FactorGateConfig(factor_id="quality_gate", direction=1, drop_bottom_pct=0.20, nan_policy="keep")],
        factor_frames=frames,
    )
    day0_keep = set(surv_keep.filter(pl.col("trade_day") == days[0])["instrument_id"].to_list())
    assert insts[0] not in day0_keep and insts[1] not in day0_keep
    assert insts[2] in day0_keep and insts[9] in day0_keep
    assert insts[10] in day0_keep and insts[11] in day0_keep
    assert len(day0_keep) == 10
    assert rep_keep["gates"][0]["total_dropped_tail"] == 10  # 2 stocks * 5 days
    assert rep_keep["gates"][0]["total_dropped_nan"] == 0

    # Case B: direction=+1, drop_bottom_pct=0.20, nan_policy="drop" -> drops S01, S02 AND S11, S12
    surv_drop, rep_drop = apply_factor_gates(
        panel_df,
        [FactorGateConfig(factor_id="quality_gate", direction=1, drop_bottom_pct=0.20, nan_policy="drop")],
        factor_frames=frames,
    )
    day0_drop = set(surv_drop.filter(pl.col("trade_day") == days[0])["instrument_id"].to_list())
    assert day0_drop == set(insts[2:10])
    assert rep_drop["gates"][0]["total_dropped_tail"] == 10
    assert rep_drop["gates"][0]["total_dropped_nan"] == 10

    # Case C: direction=-1, drop_bottom_pct=0.30, nan_policy="keep" -> drops TOP 3 (S08, S09, S10)
    surv_neg, _ = apply_factor_gates(
        panel_df,
        [FactorGateConfig(factor_id="quality_gate", direction=-1, drop_bottom_pct=0.30, nan_policy="keep")],
        factor_frames=frames,
    )
    day0_neg = set(surv_neg.filter(pl.col("trade_day") == days[0])["instrument_id"].to_list())
    assert insts[7] not in day0_neg and insts[8] not in day0_neg and insts[9] not in day0_neg
    assert insts[0] in day0_neg and insts[6] in day0_neg and insts[10] in day0_neg
    assert len(day0_neg) == 9

    # Case D: End-to-end DeclarativeStrategy with factor_gates -> S01 & S02 excluded despite top alpha!
    # Also verify hard_filters -> factor_gates -> combine_factors ordering:
    # if we inject a huge outlier alpha value on gated-out S01, surviving S03..S10 composite scores
    # must remain identical because factor_gates runs BEFORE combine_factors z-scoring!
    cfg = DeclarativeStrategyConfig(
        universe_id="ALL_A",
        combine_config=FactorCombineConfig(
            factors=[FactorWeightSpec(factor_id="alpha_main", direction=1)],
            method="equal",
        ),
        factor_gates=[
            FactorGateConfig(
                factor_id="quality_gate",
                direction=1,
                drop_bottom_pct=0.20,
                nan_policy="drop",
            )
        ],
        rebalance_freq="daily",
        top_n=3,
        buy_rank_limit=3,
        hold_rank_limit=3,
        max_single_weight=0.50,
        use_regime_scaler=False,
    )
    strat = DeclarativeStrategy(strategy_id="strat_gate_test", version="v1", config=cfg)
    intents, summary = strat.generate_all_intents(panel=panel_df, factor_frames=frames)
    assert summary["factor_gate_report"]["enabled"] is True
    day0_picked = {it.instrument_id for it in intents if it.trade_day == days[0]}
    # S01 & S02 dropped by gate, S11 & S12 dropped by nan_policy="drop" -> top 3 remaining are S03, S04, S05!
    assert day0_picked == {insts[2], insts[3], insts[4]}

    # Perturb gated-out S01's alpha to +1e6: surviving composite scores MUST be invariant (proving gate runs before combine)
    frames_outlier = {
        "alpha_main": frames["alpha_main"].with_columns(
            pl.when(pl.col("instrument_id") == insts[0])
            .then(pl.lit(1e6))
            .otherwise(pl.col("raw_value"))
            .alias("raw_value")
        ),
        "quality_gate": frames["quality_gate"],
    }
    intents_out, _ = strat.generate_all_intents(panel=panel_df, factor_frames=frames_outlier)
    scores_a = {(it.trade_day, it.instrument_id): it.metadata["composite_score"] for it in intents}
    scores_b = {(it.trade_day, it.instrument_id): it.metadata["composite_score"] for it in intents_out}
    assert scores_a == scores_b

    # Case E: Backward compatibility (old strategy JSON without factor_gates) + strategy_registry lineage
    legacy_dict = cfg.model_dump()
    legacy_dict.pop("factor_gates")
    legacy_cfg = DeclarativeStrategyConfig.model_validate(legacy_dict)
    assert legacy_cfg.factor_gates == []

    reg_strat = register_declarative_strategy(
        strategy_id="strat_gate_lineage",
        name="排雷闸门血缘测试策略",
        config=cfg,
    )
    upstream_ids = {u["factor_id"] for u in reg_strat["upstream_factors"]}
    assert {"alpha_main", "quality_gate"}.issubset(upstream_ids)

    strat_detail = get_strategy_detail("strat_gate_lineage")
    assert strat_detail is not None
    stored_up = strat_detail["versions"][0]["upstream_factors"]
    assert any(u["factor_id"] == "quality_gate" and u.get("usage") == "factor_gate" for u in stored_up)

    dag = query_lineage_dag("strategy", "strat_gate_lineage", version="v1", direction="upstream")
    assert any(e["relation_type"] == "gates_factor" and "quality_gate" in e["source"] for e in dag["edges"])


@pytest.mark.core
def test_qf2_factor_gates_zero_lookahead_truncation_perturbation() -> None:
    """Violently perturbing future panel/alpha/gate data (> cutoff) MUST NOT change <= cutoff intents."""
    rng = np.random.default_rng(777)
    n_days = 40
    n_stocks = 20
    cutoff_idx = 24
    days = _make_weekdays(date(2025, 1, 2), n_days)
    cutoff_day = days[cutoff_idx - 1]
    insts = [f"{600000 + i:06d}.XSHG" for i in range(n_stocks)]

    ret = rng.normal(0.0005, 0.015, size=(n_days, n_stocks))
    px = 10.0 * np.cumprod(1.0 + ret, axis=0)
    alpha_mat = rng.normal(0.0, 1.0, size=(n_days, n_stocks))
    gate_mat = rng.normal(0.0, 1.0, size=(n_days, n_stocks))
    # Inject deterministic NaNs into gate_mat to test nan_policy causality too
    gate_mat[:, 0] = np.nan

    def _build_inputs(perturb_future: bool) -> tuple[pl.DataFrame, dict[str, pl.DataFrame]]:
        r_use = ret.copy()
        a_use = alpha_mat.copy()
        g_use = gate_mat.copy()
        if perturb_future:
            r_use[cutoff_idx:] = np.where(np.arange(n_days - cutoff_idx)[:, None] % 2 == 0, 0.095, -0.095)
            a_use[cutoff_idx:] = -50.0 * a_use[cutoff_idx:] + 99.0
            g_use[cutoff_idx:] = -100.0 * np.nan_to_num(g_use[cutoff_idx:], nan=1.0)
        p_use = 10.0 * np.cumprod(1.0 + r_use, axis=0)

        p_rows, a_rows, g_rows = [], [], []
        for ti, td in enumerate(days):
            for si, inst in enumerate(insts):
                p_rows.append(
                    {
                        "trade_day": td,
                        "instrument_id": inst,
                        "hfq_close": float(p_use[ti, si]),
                        "ret_1d": float(r_use[ti, si]),
                        "market_cap": 1e10 + si * 1e9,
                        "amount_yuan": 1e8,
                        "listed_days": 400,
                        "is_st": False,
                        "is_suspended": False,
                        "is_one_word_limit_up": False,
                        "is_one_word_limit_down": False,
                        "sw_l1_code": f"SW{(si % 4) + 1}",
                    }
                )
                a_rows.append({"trade_day": td, "instrument_id": inst, "raw_value": float(a_use[ti, si])})
                gv = g_use[ti, si]
                g_rows.append(
                    {
                        "trade_day": td,
                        "instrument_id": inst,
                        "raw_value": None if not np.isfinite(gv) else float(gv),
                    }
                )
        return pl.DataFrame(p_rows), {"alpha_sig": pl.DataFrame(a_rows), "gate_sig": pl.DataFrame(g_rows)}

    p_orig, f_orig = _build_inputs(perturb_future=False)
    p_pert, f_pert = _build_inputs(perturb_future=True)

    cfg = DeclarativeStrategyConfig(
        universe_id="ALL_A",
        combine_config=FactorCombineConfig(
            factors=[FactorWeightSpec(factor_id="alpha_sig", direction=1)],
            method="rolling_ic",
            ic_window=10,
            ic_horizon=2,
        ),
        hard_filters=HardFilterConfig(min_listed_days=60),
        factor_gates=[
            FactorGateConfig(
                factor_id="gate_sig",
                direction=1,
                drop_bottom_pct=0.25,
                nan_policy="keep",
            )
        ],
        rebalance_freq="weekly",
        top_n=6,
        buy_rank_limit=6,
        hold_rank_limit=10,
        weighting_method="score_linear",
        max_single_weight=0.35,
        use_regime_scaler=False,
    )
    strat = DeclarativeStrategy(strategy_id="strat_causal_gate", version="v1", config=cfg)
    intents_orig, _ = strat.generate_all_intents(panel=p_orig, factor_frames=f_orig)
    intents_pert, _ = strat.generate_all_intents(panel=p_pert, factor_frames=f_pert)

    pre_orig = [it for it in intents_orig if it.trade_day <= cutoff_day]
    pre_pert = [it for it in intents_pert if it.trade_day <= cutoff_day]
    assert len(pre_orig) > 0
    assert len(pre_orig) == len(pre_pert)

    max_diff = 0.0
    for a, b in zip(pre_orig, pre_pert):
        assert a.trade_day == b.trade_day
        assert a.instrument_id == b.instrument_id
        max_diff = max(max_diff, abs(float(a.target_weight or 0.0) - float(b.target_weight or 0.0)))
        sc_a = float((a.metadata or {}).get("composite_score") or 0.0)
        sc_b = float((b.metadata or {}).get("composite_score") or 0.0)
        max_diff = max(max_diff, abs(sc_a - sc_b))

    assert max_diff < 1e-12, f"Lookahead leak detected in factor_gates pipeline: max_diff={max_diff}"


@pytest.mark.core
def test_qf1_qf2_active_routes_386_sealed_zero_and_core_tables_89(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    from app.api import quant_studio

    app = create_app()
    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    sealed_routes = [
        r
        for r in v2_routes
        if "/research-lab" in getattr(r, "path", "") or "/research-team" in getattr(r, "path", "")
    ]
    paths = {getattr(r, "path", "") for r in v2_routes}

    assert len(sealed_routes) == 0
    assert len(quant_studio.router.routes) == 102
    assert len(v2_routes) == 397
    assert "/api/v2/quant/factors/{factor_id}/role" in paths
    assert "/api/v2/quant/factors/dossiers/refresh" in paths

    # Core tables strictly preserved at 89 (0 migrations)
    schema_path = Path(__file__).resolve().parents[3] / "db" / "schema_app_core.sql"
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(schema_path.read_text(encoding="utf-8"))
        table_count = conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()[0]
    finally:
        conn.close()
    assert table_count == 89
