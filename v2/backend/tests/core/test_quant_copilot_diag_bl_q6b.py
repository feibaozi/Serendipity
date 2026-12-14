"""Core unit tests for SOP 16 Package Q6B: Investment Committee Postmortem & BL Views Draft.

Strictly offline & zero paid LLM calls (llm_calls=0) via injected mock_transport.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from fastapi import HTTPException
import pytest

from app.api.quant_studio import api_copilot_bl_views_draft, api_copilot_postmortem
from app.db.connection import get_conn, init_db
from app.quant_studio.config import utc_now_iso
from app.quant_studio.copilot_bl_views import (
    CopilotBlViewsDraftRequest,
    draft_bl_views_from_frozen_intelligence,
)
from app.quant_studio.copilot_gateway import CopilotPermissionError, list_copilot_runs
from app.quant_studio.copilot_postmortem import (
    MAX_POSTMORTEM_INPUT_BYTES,
    CopilotPostmortemRequest,
    run_copilot_postmortem,
)


pytestmark = pytest.mark.core


def _seed_backtest_and_paper_data() -> tuple[str, str]:
    now_iso = utc_now_iso()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_strategy_v1 (
                strategy_id, name, strategy_kind, status, active_version, created_at, updated_at
            ) VALUES (?, ?, 'declarative', 'validated', 'v1', ?, ?)
            """,
            ("strat_smallcap_q6b", "SmallCap Momentum Prototype", now_iso, now_iso),
        )
        run_id = "run_q6b_test_001"
        kpi = {
            "total_return": 0.145,
            "annual_return": 0.182,
            "sharpe_annual": 1.15,
            "max_drawdown": -0.142,
            "avg_daily_turnover": 0.24,
            "blocked_order_count": 38,
            "blocked_ratio": 0.19,
            "dsr_probability": 0.31,
            # Extra bulky field that must NOT be forwarded in full
            "raw_debug_blob": "x" * 20000,
        }
        conn.execute(
            """
            INSERT INTO quant_backtest_run_v1 (
                run_id, strategy_id, strategy_version, engine_type, universe_id, benchmark_code,
                start_date, end_date, trading_days, sample_adequacy, status, kpi_json, created_at, finished_at
            ) VALUES (?, ?, 'v1', 'event_astock', 'ALL_A', '000300.XSHG',
                      '2026-01-05', '2026-12-08', 225, 'short_sample_prototype', 'succeeded', ?, ?, ?)
            """,
            (run_id, "strat_smallcap_q6b", json.dumps(kpi), now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO quant_trial_ledger_v1 (
                trial_id, strategy_family_id, run_id, trial_kind, params_hash,
                sharpe_annual, trading_days, sample_adequacy, dsr_probability, created_at
            ) VALUES (?, ?, ?, 'backtest', 'hash_q6b_1', 1.15, 225, 'short_sample_prototype', 0.31, ?)
            """,
            ("trial_q6b_1", "strat_smallcap_q6b", run_id, now_iso),
        )

        port_id = "paper_q6b_001"
        conn.execute(
            """
            INSERT INTO quant_paper_portfolio_v1 (
                portfolio_id, name, strategy_id, strategy_version, universe_id,
                initial_capital, cash, latest_equity, latest_nav, latest_trade_day,
                execution_price_mode, status, created_at, updated_at
            ) VALUES (?, 'SmallCap Paper', 'strat_smallcap_q6b', 'v1', 'ALL_A',
                      1000000.0, 120000.0, 1080000.0, 1.08, '2026-12-08',
                      'next_open', 'active', ?, ?)
            """,
            (port_id, now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO quant_paper_nav_v1 (
                portfolio_id, trade_day, equity, cash, nav, daily_return,
                benchmark_nav, theoretical_nav, implementation_shortfall_bps, holding_count, created_at
            ) VALUES (?, '2026-12-08', 1080000.0, 120000.0, 1.08, 0.005, 1.02, 1.11, -34.5, 20, ?)
            """,
            (port_id, now_iso),
        )
        for i in range(12):
            conn.execute(
                """
                INSERT INTO quant_paper_order_v1 (
                    order_id, portfolio_id, signal_day, exec_day, instrument_id, side,
                    requested_qty, filled_qty, status, block_reason, created_at, updated_at
                ) VALUES (?, ?, '2026-12-07', '2026-12-08', ?, 'buy',
                          1000, 0, 'blocked', 'limit_up', ?, ?)
                """,
                (f"ord_blk_{i}", port_id, f"300{100 + i:03d}.XSHE", now_iso, now_iso),
            )
        conn.commit()
        return run_id, port_id
    finally:
        conn.close()


def _seed_frozen_intelligence() -> None:
    now_iso = utc_now_iso()
    now_ts = datetime.now(timezone.utc).timestamp()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2 (
                news_id, published_at, event_date, title, summary, content, source_id, fetched_at
            ) VALUES (?, '2026-12-07T18:00:00Z', '2026-12-07',
                      '液冷服务器出货量同比翻倍，头部厂商订单排至明年Q2',
                      '液冷散热需求爆发', '正文...', 'imai_news', ?)
            """,
            ("cls_q6b_001", now_iso),
        )
        bindings = {
            "O1": {"object_id": "obj_liquid_cooling", "name": "液冷散热"},
            "O2": {"object_id": "obj_ai_server", "name": "AI服务器"},
        }
        raw_answer = {
            "groups": [
                {
                    "direction": "positive",
                    "path": "高功率GPU渗透→液冷机柜订单放量→营收高增",
                    "condition": "算力资本开支持续兑现",
                    "objects": ["O1", "O2"],
                }
            ],
            "excluded": [],
            "unknown": [],
        }
        conn.execute(
            """
            INSERT INTO news_navigation_job_v2 (
                job_id, news_id, run_key, source_hash, packet_json, packet_hash,
                bindings_json, bindings_hash, contract_version, prompt,
                created_at, decided_at, status, raw_answer, answer_hash
            ) VALUES (
                'job_q6b_1', 'cls_q6b_001', 'rk_1', 'sh_1', '{}', 'ph_1',
                ?, 'bh_1', 'article_navigation_v1', 'prompt',
                ?, ?, 'succeeded', ?, 'ah_1'
            )
            """,
            (json.dumps(bindings, ensure_ascii=False), now_ts, now_ts, json.dumps(raw_answer, ensure_ascii=False)),
        )
        conn.execute(
            """
            INSERT INTO theme_stage_snapshot_v2 (
                stage_snapshot_id, domain_id, theme_id, theme_name,
                stage_version, score_version, universe_snapshot_id, scope_status,
                snapshot_date, as_of, stage_label, stage_score, confidence, created_at, updated_at
            ) VALUES (
                'stg_q6b_1', 'ai_server', 'liquid_cooling', 'AI液冷散热',
                'v1', 'v3', 'uni_1', 'ready',
                '2026-12-08', '2026-12-08', 'accelerating', 82.5, 0.85, ?, ?
            )
            """,
            (now_iso, now_iso),
        )
        # Seed a subjective stock score row to verify ADR-05 zero mutation
        conn.execute(
            """
            INSERT INTO stock_score_snapshot_v2 (
                snapshot_id, stock_code, stock_name, score_type, score_version,
                universe_snapshot_id, scope_status, snapshot_date, as_of,
                total_score, rating, created_at, updated_at,
                score_kind, analysis_cutoff, domain_id, chain_node_id, config_hash
            ) VALUES (
                'snap_q6b_1', '600519', '贵州茅台', 'stock_fact', 'stock_fact_rule_v3',
                'uni_1', 'ready', '2026-12-08', '2026-12-08',
                69.13, 'B', ?, ?,
                'fact', '2026-12-08', '', '', ''
            )
            """,
            (now_iso, now_iso),
        )
        conn.commit()
    finally:
        conn.close()


def test_q6b_confirm_paid_llm_403_guard() -> None:
    init_db()
    run_id, _ = _seed_backtest_and_paper_data()

    pm_req = CopilotPostmortemRequest(run_id=run_id, confirm_paid_llm=False)
    with pytest.raises(CopilotPermissionError):
        run_copilot_postmortem(pm_req, mock_transport=lambda r: {"json": {}})
    with pytest.raises(HTTPException) as exc1:
        api_copilot_postmortem(pm_req)
    assert exc1.value.status_code == 403

    bl_req = CopilotBlViewsDraftRequest(lookback_days=14, confirm_paid_llm=False)
    with pytest.raises(CopilotPermissionError):
        draft_bl_views_from_frozen_intelligence(bl_req, mock_transport=lambda r: {"json": {}})
    with pytest.raises(HTTPException) as exc2:
        api_copilot_bl_views_draft(bl_req)
    assert exc2.value.status_code == 403


def test_copilot_postmortem_compact_payload_and_structured_diagnosis() -> None:
    init_db()
    run_id, port_id = _seed_backtest_and_paper_data()

    captured_user_payload: list[str] = []

    def _mock_postmortem(req: dict[str, Any]) -> dict[str, Any]:
        captured_user_payload.append(req["messages"][1]["content"])
        return {
            "json": {
                "verdict": "tighten_constraints",
                "executive_summary": "策略存在显著小盘风格赌博、涨停受阻委托偏高及短样本低 DSR 风险，建议收紧约束后再观察。",
                "risk_flags": [
                    {
                        "code": "excessive_smallcap_exposure",
                        "severity": "high",
                        "title": "小盘市值暴露过高",
                        "evidence": "style_size = -1.42，偏离中性阈值",
                    },
                    {
                        "code": "blocked_order_concentration",
                        "severity": "high",
                        "title": "涨停受阻委托集中且 IS 偏差偏大",
                        "evidence": "12 笔买单因 limit_up 受阻，平均 IS = -34.5 bps",
                    },
                    {
                        "code": "low_dsr_short_sample",
                        "severity": "medium",
                        "title": "DSR 偏低且处于短样本原型期",
                        "evidence": "DSR=0.31，有效交易日 225 日 < 250 日",
                    },
                ],
                "tuning_recommendations": [
                    {
                        "parameter": "style_size_cap",
                        "current_signal": "-1.42",
                        "suggested_action": "将 style_size 暴露上限收紧至 [-0.5, +0.5]",
                        "expected_impact": "降低小盘流动性回撤与冲击成本",
                    },
                    {
                        "parameter": "rank_buffer",
                        "current_signal": "avg_daily_turnover=0.24",
                        "suggested_action": "加宽 Rank Buffer 至 15% 并过滤一字涨停标的",
                        "expected_impact": "压降换手并减少 limit_up 受阻单",
                    },
                ],
                "obsidian_markdown": (
                    "### 投委会 AI 诊断备忘录\n"
                    "- **裁定**：`tighten_constraints`\n"
                    "- **风险**：小盘暴露过高 / 涨停受阻单集中 / DSR=0.31\n"
                    "- **建议**：收紧 `style_size` 暴露上限，加宽 `rank_buffer`"
                ),
            },
            "usage": {"prompt_tokens": 210, "completion_tokens": 180},
        }

    req = CopilotPostmortemRequest(
        run_id=run_id,
        paper_portfolio_id=port_id,
        extra_context={"barra_exposures": {"style_size": -1.42, "style_beta": 1.18}},
        confirm_paid_llm=True,
    )
    res = run_copilot_postmortem(req, mock_transport=_mock_postmortem)

    # Strictly < 4 KB input payload, raw_debug_blob excluded
    assert res["input_payload_bytes"] < MAX_POSTMORTEM_INPUT_BYTES
    assert len(captured_user_payload[0].encode("utf-8")) < MAX_POSTMORTEM_INPUT_BYTES
    assert "raw_debug_blob" not in captured_user_payload[0]

    assert res["verdict"] == "tighten_constraints"
    assert len(res["risk_flags"]) == 3
    assert len(res["tuning_recommendations"]) == 2
    assert "### 投委会 AI 诊断备忘录" in res["obsidian_markdown"]
    assert res["obsidian_export_mode"] == "clipboard_only"
    assert res["execution"]["is_mock"] is True

    runs = list_copilot_runs(limit=5, task_type="postmortem")
    assert len(runs) == 1
    assert runs[0]["run_id"] == res["copilot_run_id"]


def test_copilot_bl_views_draft_evidence_refs_and_adr05_zero_mutation() -> None:
    init_db()
    _seed_frozen_intelligence()

    conn = get_conn()
    try:
        before_scores = conn.execute(
            "SELECT snapshot_id, total_score FROM stock_score_snapshot_v2 ORDER BY snapshot_id"
        ).fetchall()
        before_snapshot = [(r["snapshot_id"], float(r["total_score"])) for r in before_scores]
    finally:
        conn.close()

    def _mock_bl_views(req: dict[str, Any]) -> dict[str, Any]:
        payload = json.loads(req["messages"][1]["content"])
        assert len(payload["frozen_articles"]) == 1
        assert payload["frozen_articles"][0]["news_id"] == "cls_q6b_001"
        return {
            "json": {
                "summary": "AI液冷散热链条获冻结新闻正向催化，景气度处于加速阶段。",
                "views": [
                    {
                        "target_kind": "theme",
                        "target_code": "liquid_cooling",
                        "view_type": "relative",
                        "expected_rel_return": 0.08,
                        "confidence_0_1": 0.72,
                        "rationale": "高功率GPU渗透带动液冷机柜订单放量，需跟踪算力资本开支兑现。",
                        "evidence_refs": [
                            {"news_id": "cls_q6b_001", "title": "液冷服务器出货量同比翻倍"},
                            {"news_id": "fabricated_id_should_be_dropped", "title": "Fake"},
                        ],
                    }
                ],
            },
            "usage": {"prompt_tokens": 160, "completion_tokens": 110},
        }

    req = CopilotBlViewsDraftRequest(
        lookback_days=14,
        domain_ids=["ai_server"],
        max_views=5,
        as_of_date="2026-12-08",
        confirm_paid_llm=True,
    )
    res = draft_bl_views_from_frozen_intelligence(req, mock_transport=_mock_bl_views)

    assert res["status"] == "succeeded"
    assert res["requires_human_approval"] is True
    assert res["subjective_score_mutated"] is False
    assert res["strategy_weights_mutated"] is False
    assert res["frozen_article_count"] == 1
    assert res["domain_snapshot_count"] == 1
    assert len(res["views"]) == 1

    v0 = res["views"][0]
    assert v0["target_kind"] == "theme"
    assert v0["target_code"] == "liquid_cooling"
    assert v0["view_type"] == "relative"
    assert v0["expected_rel_return"] == 0.08
    assert v0["confidence_0_1"] == 0.72
    assert v0["requires_human_approval"] is True
    assert v0["approved"] is False
    # Fabricated news_id must be filtered out, only real frozen news_id retained with real title
    assert len(v0["evidence_refs"]) == 1
    assert v0["evidence_refs"][0]["news_id"] == "cls_q6b_001"
    assert "液冷服务器出货量同比翻倍" in v0["evidence_refs"][0]["title"]

    # ADR-05 hard check: subjective stock_score_snapshot_v2 is 100% untouched
    conn = get_conn()
    try:
        after_scores = conn.execute(
            "SELECT snapshot_id, total_score FROM stock_score_snapshot_v2 ORDER BY snapshot_id"
        ).fetchall()
        after_snapshot = [(r["snapshot_id"], float(r["total_score"])) for r in after_scores]
    finally:
        conn.close()
    assert after_snapshot == before_snapshot
