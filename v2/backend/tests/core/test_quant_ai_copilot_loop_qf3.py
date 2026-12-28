"""Core unit tests for Wave 2 Package QF3 (AI Full-Loop Copilot Backend, 100% mock_transport, llm_calls=0):
- 403 confirm_paid_llm=False hard block on factor-dossier-memo & strategy-architect
- Single & 5-factor batched AI Factor Dossier Archivist persistent caching in audit_report_json["ai_memo"]
- Zero-migration CHECK compatibility in quant_copilot_run_v1 (sub_task -> postmortem / bl_views_draft)
- AI Strategy Architect whitelist sanitization stripping hallucinated factor_ids & clamping parameters
- Investment Committee Postmortem structured suggested_config_patch + backward compatibility
- Paper-to-Factor end-to-end auto_register_and_dossier (strictly 'draft' status, never 'validated') + optional ai_memo
- Active route guard: quant_studio = 98, active /api/v2 = 392, sealed = 0, core tables = 89
"""
from __future__ import annotations

from datetime import date, timedelta
import json
import math
from pathlib import Path
import sqlite3
from typing import Any

from fastapi import HTTPException
import numpy as np
import polars as pl
from pydantic import ValidationError
import pytest

from app.api.quant_studio import (
    api_copilot_factor_dossier_memo,
    api_copilot_strategy_architect,
)
from app.db.connection import get_conn, init_db
from app.main import create_app
from app.quant_studio.config import QuantStudioConfig, utc_now_iso
from app.quant_studio.copilot_factor_dossier import (
    CopilotFactorDossierMemoRequest,
    generate_factor_dossier_memos,
)
from app.quant_studio.copilot_gateway import (
    CopilotPermissionError,
    list_copilot_runs,
)
from app.quant_studio.copilot_postmortem import (
    CopilotPostmortemRequest,
    run_copilot_postmortem,
)
from app.quant_studio.copilot_strategy_architect import (
    CopilotStrategyArchitectRequest,
    architect_strategy_from_goal,
)
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.declarative_strategy import DeclarativeStrategyConfig
from app.quant_studio.factor_combiner import FactorCombineConfig, FactorWeightSpec
from app.quant_studio.factor_registry import get_factor_detail, register_factor
from app.quant_studio.paper_to_factor import (
    PaperToFactorRequest,
    compile_paper_to_factor,
)
from app.quant_studio.strategy_registry import register_declarative_strategy


def _make_weekdays(start: date, count: int) -> list[str]:
    out: list[str] = []
    cur = start
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _setup_isolated_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    n_days: int = 30,
    n_stocks: int = 20,
) -> tuple[Path, QdcDuckDbPanelProvider, pl.DataFrame]:
    db_path = tmp_path / "qf3_isolated_app.sqlite"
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

    rng = np.random.default_rng(20261229)
    days = _make_weekdays(date(2025, 1, 2), n_days)
    insts = [f"{600000 + i:06d}.XSHG" for i in range(n_stocks)]
    ret = rng.normal(0.0005, 0.014, size=(n_days, n_stocks))
    px = 10.0 * np.cumprod(1.0 + ret, axis=0)

    rows: list[dict[str, Any]] = []
    for ti, td in enumerate(days):
        for si, inst in enumerate(insts):
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "open": float(px[ti, si]),
                    "high": float(px[ti, si] * 1.01),
                    "low": float(px[ti, si] * 0.99),
                    "close": float(px[ti, si]),
                    "hfq_close": float(px[ti, si]),
                    "volume": 1e6,
                    "amount": 1e8,
                    "amount_yuan": 1e8,
                    "ret_1d": float(ret[ti, si]),
                    "turnover_free": 0.025 + 0.004 * (si % 5),
                    "market_cap": float(5e9 * (1 + si) * (1.0 + 0.01 * math.sin(ti))),
                    "listed_days": 400,
                    "is_st": False,
                    "is_suspended": False,
                    "is_limit_up": False,
                    "is_limit_down": False,
                    "is_one_word_limit_up": False,
                    "is_one_word_limit_down": False,
                    "is_tradable": True,
                    "sw_l1_code": f"SW{(si % 4) + 1}",
                    "sw_l1_name": f"行业{(si % 4) + 1}",
                    "sw_l2_code": f"SW{(si % 4) + 1}01",
                    "w_000300": 1.0 / 8.0 if si >= n_stocks - 8 else None,
                    "w_000905": 1.0 / 6.0 if 6 <= si < n_stocks - 8 else None,
                    "w_000852": 1.0 / 6.0 if si < 6 else None,
                }
            )
    panel = pl.DataFrame(rows)
    panel.write_parquet(lake_dir / "pit_panels" / "2025.parquet")
    prov = QdcDuckDbPanelProvider(
        QuantStudioConfig(
            quant_lake_root=lake_dir,
            qdc_root=qdc_dir,
            market_db_path=None,
            app_db_path=db_path,
        )
    )
    return db_path, prov, panel


def _seed_five_factors(prov: QdcDuckDbPanelProvider) -> list[str]:
    specs = [
        ("qf3_alpha_rev5", "反转 · 5日超跌", "reversal", "-ts_mean(ret_1d, 5)"),
        ("qf3_alpha_mom10", "动量 · 10日动量", "momentum", "ts_mean(ret_1d, 10)"),
        ("qf3_qual_lowvol", "质量 · 10日低波", "quality", "-ts_std(ret_1d, 10)"),
        ("qf3_flow_turn", "流动性 · 缩量换手", "volume_price", "-turnover_free"),
        ("style_size", "市值 · 总市值规模", "style_barra", "log(market_cap)"),
    ]
    ids: list[str] = []
    for fid, name, cat, expr in specs:
        register_factor(
            factor_id=fid,
            name=name,
            compute_mode="dsl",
            code_or_expr=expr,
            category=cat,
            provider=prov,
            auto_promote_if_passed=True,
            auto_build_dossier=True,
        )
        ids.append(fid)
    return ids


@pytest.mark.core
def test_qf3_confirm_paid_llm_403_hard_gates_and_extra_forbid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_isolated_env(tmp_path, monkeypatch)

    with pytest.raises(CopilotPermissionError):
        generate_factor_dossier_memos(
            CopilotFactorDossierMemoRequest(factor_ids=["f1"], confirm_paid_llm=False)
        )
    with pytest.raises(HTTPException) as exc1:
        api_copilot_factor_dossier_memo(
            CopilotFactorDossierMemoRequest(factor_ids=["f1"], confirm_paid_llm=False)
        )
    assert exc1.value.status_code == 403

    with pytest.raises(CopilotPermissionError):
        architect_strategy_from_goal(
            CopilotStrategyArchitectRequest(
                goal_text="构建沪深300质量稳健低回撤多因子组合",
                confirm_paid_llm=False,
            )
        )
    with pytest.raises(HTTPException) as exc2:
        api_copilot_strategy_architect(
            CopilotStrategyArchitectRequest(
                goal_text="构建沪深300质量稳健低回撤多因子组合",
                confirm_paid_llm=False,
            )
        )
    assert exc2.value.status_code == 403

    with pytest.raises(ValidationError):
        CopilotFactorDossierMemoRequest(factor_ids=["f1"], unknown_key=1)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        CopilotStrategyArchitectRequest(
            goal_text="构建沪深300质量稳健低回撤多因子组合",
            unknown_key=1,  # type: ignore[call-arg]
        )


@pytest.mark.core
def test_qf3_batched_5_factor_dossier_archivist_cache_and_sub_task_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, prov, _ = _setup_isolated_env(tmp_path, monkeypatch)
    factor_ids = _seed_five_factors(prov)

    calls: list[dict[str, Any]] = []

    def _mock_transport(req: dict[str, Any]) -> dict[str, Any]:
        calls.append(req)
        payload = json.loads(req["messages"][1]["content"])
        memos = {}
        for f in payload["factors"]:
            fid = f["factor_id"]
            memos[fid] = {
                "plain_summary": f"{fid} 的白话机理总结：基于固化统计摘要提炼的横截面规律。",
                "recommended_usage_role": "screening_filter" if "qual" in fid else "ranking_alpha",
                "role_rationale": "结合分层单调性与尾部拖累特征判定角色。",
                "best_scenarios": "全 A 与中证 500 周期 T+5 震荡市表现相对稳健。",
                "pairing_suggestions": ["搭配低相关质量排雷闸门", "避免同族动量重复叠加"],
                "pitfalls": ["短样本 < 250 日需防过拟合", "高换手场景需放宽 Rank Buffer"],
            }
        return {
            "json": {"memos": memos},
            "model": "mock-deepseek-chat",
            "usage": {"prompt_tokens": 420, "completion_tokens": 310},
        }

    # 1. Batch 5 factors in a SINGLE prompt (1 mock call)
    res = generate_factor_dossier_memos(
        CopilotFactorDossierMemoRequest(
            factor_ids=factor_ids,
            confirm_paid_llm=True,
            force_regenerate=False,
        ),
        mock_transport=_mock_transport,
        provider=prov,
    )
    assert len(calls) == 1
    assert res["status"] == "succeeded"
    assert res["generated_count"] == 5
    assert res["cached_count"] == 0
    assert res["llm_calls_made"] == 1
    assert res["prompt_bytes"] < 8192
    assert res["copilot_run_id"] is not None

    # Verify permanent persistence in audit_report_json["ai_memo"] while preserving intake_dossier
    detail = get_factor_detail(factor_ids[0], provider=prov)
    assert detail is not None
    assert detail["intake_dossier"] is not None
    assert detail["ai_memo"] is not None
    assert detail["ai_memo"]["model"] == "mock-deepseek-chat"
    assert "白话机理总结" in detail["ai_memo"]["plain_summary"]

    # 2. Second call without force_regenerate hits cache with 0 LLM calls!
    res_cached = generate_factor_dossier_memos(
        CopilotFactorDossierMemoRequest(
            factor_ids=factor_ids,
            confirm_paid_llm=True,
            force_regenerate=False,
        ),
        mock_transport=_mock_transport,
        provider=prov,
    )
    assert len(calls) == 1  # Still 1 total call!
    assert res_cached["status"] == "cached"
    assert res_cached["cached_count"] == 5
    assert res_cached["generated_count"] == 0
    assert res_cached["llm_calls_made"] == 0

    # 3. Verify quant_copilot_run_v1 zero-migration CHECK mapping & display_task_type restoration
    runs = list_copilot_runs(limit=10, task_type="factor_dossier_memo")
    assert len(runs) == 1
    assert runs[0]["task_type"] == "postmortem"  # CHECK-valid DB column
    assert runs[0]["sub_task"] == "factor_dossier_memo"
    assert runs[0]["display_task_type"] == "factor_dossier_memo"


@pytest.mark.core
def test_qf3_strategy_architect_whitelist_sanitization_and_sub_task_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, prov, _ = _setup_isolated_env(tmp_path, monkeypatch)
    _seed_five_factors(prov)

    def _mock_architect(req: dict[str, Any]) -> dict[str, Any]:
        assert req["task_type"] == "strategy_architect"
        return {
            "json": {
                "strategy_name_suggestion": "AI 架构 · 沪深300质量排雷反转增强",
                "strategy_profile": "index_enhancement",
                "rationale_markdown": "先用低波质量排雷闸门剔除尾部 20%，再用反转与缩量因子排座次。",
                "role_assignment_explanation": {
                    "ranking_factors": "qf3_alpha_rev5 与 qf3_flow_turn 负责排座次",
                    "gate_factors": "qf3_qual_lowvol 负责底部 20% 排雷过滤",
                    "risk_controls": "开启新国九条硬过滤与温度计择时",
                },
                "declarative_config": {
                    "universe_id": "HS300",
                    "combine_config": {
                        "factors": [
                            {"factor_id": "qf3_alpha_rev5", "direction": 1, "manual_weight": 0.6},
                            {"factor_id": "hallucinated_fake_factor_999", "direction": 1, "manual_weight": 0.4},
                            {"factor_id": "qf3_flow_turn", "direction": 1, "manual_weight": 0.4},
                        ],
                        "method": "manual",
                        "orthogonalize": "symmetric",
                    },
                    "factor_gates": [
                        {"factor_id": "qf3_qual_lowvol", "direction": 1, "drop_bottom_pct": 0.25, "nan_policy": "keep"},
                        {"factor_id": "nonexistent_gate_factor", "direction": 1, "drop_bottom_pct": 0.99},
                    ],
                    "rebalance_freq": "weekly",
                    "top_n": 25,
                    "max_single_weight": 0.08,
                    "max_industry_weight": 0.25,
                    "hard_filters": {"enable_guojiutiao_basic": True, "min_listed_days": 120},
                    "timing_overlay": {"mode": "drawdown_guard"},
                },
                "backtest_suggestions": {
                    "oos_split_date": "2024-06-01",
                    "stock_stop_loss_pct": 0.12,
                    "cash_parking_mode": "money_market",
                },
            },
            "model": "mock-architect-v1",
            "usage": {"prompt_tokens": 500, "completion_tokens": 350},
        }

    res = architect_strategy_from_goal(
        CopilotStrategyArchitectRequest(
            goal_text="我想在沪深300里构建一个先质量排雷、后低相关反转选股的稳健组合",
            universe_hint="HS300",
            risk_preference="conservative",
            confirm_paid_llm=True,
        ),
        mock_transport=_mock_architect,
    )
    assert res["status"] == "succeeded"
    assert res["requires_human_review"] is True
    assert res["auto_registered"] is False
    assert res["auto_deployed"] is False
    assert res["input_payload_bytes"] < 8192

    # Whitelist sanitization must strip both hallucinated factors and normalize alias enums!
    cfg = DeclarativeStrategyConfig.model_validate(res["declarative_config"])
    comb_ids = [f.factor_id for f in cfg.combine_config.factors]
    gate_ids = [g.factor_id for g in cfg.factor_gates]
    assert comb_ids == ["qf3_alpha_rev5", "qf3_flow_turn"]
    assert gate_ids == ["qf3_qual_lowvol"]
    assert cfg.timing_overlay is not None and cfg.timing_overlay.mode == "vol_rsrs"
    assert res["backtest_suggestions"]["cash_parking_mode"] == "rf_rate"
    assert len(res["sanitization_warnings"]) == 2

    # Verify zero-migration CHECK mapping (`strategy_architect -> 'bl_views_draft'`)
    runs = list_copilot_runs(limit=10, task_type="strategy_architect")
    assert len(runs) == 1
    assert runs[0]["task_type"] == "bl_views_draft"
    assert runs[0]["sub_task"] == "strategy_architect"
    assert runs[0]["display_task_type"] == "strategy_architect"


@pytest.mark.core
def test_qf3_postmortem_suggested_config_patch_and_paper_to_factor_one_stop_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, prov, panel = _setup_isolated_env(tmp_path, monkeypatch)
    _seed_five_factors(prov)

    # 1. Seed a declarative strategy + backtest run row for postmortem
    strat_cfg = DeclarativeStrategyConfig(
        universe_id="HS300",
        combine_config=FactorCombineConfig(
            factors=[FactorWeightSpec(factor_id="qf3_alpha_rev5", direction=1)],
            method="equal",
        ),
        top_n=15,
        rebalance_freq="weekly",
    )
    register_declarative_strategy(
        strategy_id="strat_qf3_pm",
        name="QF3 诊断测试策略",
        config=strat_cfg,
    )
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_backtest_run_v1 (
                run_id, strategy_id, strategy_version, engine_type, universe_id,
                benchmark_code, start_date, end_date, trading_days, sample_adequacy,
                status, kpi_json, created_at
            ) VALUES (?, ?, ?, 'vectorized', 'HS300', '000300.XSHG', '2025-01-02', '2025-02-14',
                      30, 'short_sample_prototype', 'succeeded', ?, ?)
            """,
            (
                "run_qf3_pm_01",
                "strat_qf3_pm",
                "v1",
                json.dumps({"annual_return": -0.05, "sharpe_annual": -0.4, "max_drawdown": -0.18}),
                utc_now_iso(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    def _mock_pm(req: dict[str, Any]) -> dict[str, Any]:
        return {
            "json": {
                "verdict": "tighten_constraints",
                "executive_summary": "回撤偏大且换手偏高，建议增加持股数、改双周调仓并挂入质量排雷闸门。",
                "risk_flags": [
                    {"code": "high_drawdown", "severity": "high", "title": "回撤偏大", "evidence": "MaxDD -18%"}
                ],
                "tuning_recommendations": [
                    {"parameter": "top_n", "current_signal": "15", "suggested_action": "调大至 25", "expected_impact": "降低集中度"}
                ],
                "suggested_config_patch": {
                    "top_n": 25,
                    "rebalance_freq": "biweekly",
                    "max_single_weight": 0.08,
                    "max_industry_weight": 0.25,
                    "enable_guojiutiao_basic": True,
                    "timing_overlay_mode": "drawdown_guard",
                    "factor_adjustments": [
                        {"factor_id": "qf3_alpha_rev5", "action": "flip_direction"},
                        {"factor_id": "qf3_qual_lowvol", "action": "move_to_gate", "value": 0.2},
                    ],
                    "backtest_risk_patch": {"stock_stop_loss_pct": 0.12, "cash_parking_mode": "money_market"},
                },
                "patch_summary": "扩至 25 只、双周调仓、开启新国九条与回撤保护并翻转主因子方向。",
            },
            "model": "mock-pm-v2",
            "usage": {"prompt_tokens": 300, "completion_tokens": 220},
        }

    pm_res = run_copilot_postmortem(
        CopilotPostmortemRequest(run_id="run_qf3_pm_01", confirm_paid_llm=True),
        mock_transport=_mock_pm,
    )
    assert pm_res["strategy_id"] == "strat_qf3_pm"
    assert pm_res["strategy_version"] == "v1"
    assert pm_res["current_strategy_config"] is not None
    patch = pm_res["suggested_config_patch"]
    assert patch["top_n"] == 25
    assert patch["rebalance_freq"] == "biweekly"
    assert patch["timing_overlay_mode"] == "vol_rsrs"
    assert len(patch["factor_adjustments"]) == 2
    assert patch["backtest_risk_patch"]["stock_stop_loss_pct"] == 0.12
    assert patch["backtest_risk_patch"]["cash_parking_mode"] == "rf_rate"
    assert pm_res["patch_summary"]

    # 2. Paper-to-Factor one-stop auto_register_and_dossier + generate_ai_memo (strictly 'draft' status!)
    def _mock_p2f(req: dict[str, Any]) -> dict[str, Any]:
        if req["task_type"] == "paper_to_factor":
            return {
                "json": {
                    "compute_mode": "dsl",
                    "code_or_expr": "-ts_mean(ret_1d, 3)",
                    "name": "论文 · 3日短周期反转",
                    "category": "reversal",
                    "hypothesis": "短期3日超跌存在均值回归。",
                    "direction": 1,
                    "provenance": {"paper_title": "Short-Term Reversal Note", "authors": "Test"},
                },
                "model": "mock-p2f",
            }
        # factor_dossier_memo call triggered by generate_ai_memo=True
        return {
            "json": {
                "memos": {
                    "paper_rev3_demo": {
                        "plain_summary": "3日短期超跌反转，适合高频调仓并注意摩擦控制。",
                        "recommended_usage_role": "ranking_alpha",
                        "role_rationale": "全截面短期反转信号。",
                        "best_scenarios": "震荡市全A",
                        "pairing_suggestions": ["低换手质量闸门"],
                        "pitfalls": ["换手偏高"],
                    }
                }
            },
            "model": "mock-memo",
        }

    p2f_res = compile_paper_to_factor(
        PaperToFactorRequest(
            paper_text="3-day short term reversal factor defined as negative 3-day rolling mean of ret_1d.",
            paper_title="Short-Term Reversal Note",
            preferred_mode="dsl",
            confirm_paid_llm=True,
            auto_register_and_dossier=True,
            generate_ai_memo=True,
            factor_id_hint="paper_rev3_demo",
        ),
        mock_transport=_mock_p2f,
        panel=panel,
        config=prov.config,
    )
    assert p2f_res["status"] == "succeeded"
    assert p2f_res["lookahead_passed"] is True
    reg_f = p2f_res["registered_factor"]
    assert reg_f is not None
    assert reg_f["factor_id"] == "paper_rev3_demo"
    # Strict ADR-20: NEVER auto-marked validated!
    assert reg_f["status"] == "draft"
    assert reg_f["intake_dossier"] is not None
    assert p2f_res["ai_memo"] is not None

    persisted = get_factor_detail("paper_rev3_demo", provider=prov)
    assert persisted is not None
    assert persisted["status"] == "draft"
    assert persisted["intake_dossier"] is not None
    assert persisted["ai_memo"] is not None


@pytest.mark.core
def test_qf3_active_routes_388_quant_94_sealed_zero_and_core_tables_89(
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
    assert len(v2_routes) == 396
    assert "/api/v2/quant/copilot/factor-dossier-memo" in paths
    assert "/api/v2/quant/copilot/strategy-architect" in paths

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
