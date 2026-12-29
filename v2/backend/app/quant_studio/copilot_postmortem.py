"""Direction 2: Investment Committee AI Postmortem Doctor (SOP 16 Package Q6B, ADR-20).

Design & Guardrails:
1. Extracts ONLY compact structured KPI / attribution / execution summaries (< 4 KB JSON)
   for a given ``run_id`` or ``paper_portfolio_id`` — NEVER sends raw trade-by-trade tables.
2. Enforces ``confirm_paid_llm=True`` via ``CopilotGateway`` (403 otherwise).
3. Outputs an Investment Committee-style structured memo:
   - ``verdict`` & ``executive_summary``
   - ``risk_flags`` (style bets, concentration, blocked orders, DSR / sample adequacy, turnover)
   - ``tuning_recommendations`` (actionable parameter adjustments)
   - ``obsidian_markdown`` (clipboard-only Markdown diagnostic section, ADR-10 zero disk write)
4. Persists sanitized audit metadata into ``quant_copilot_run_v1``.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.db.connection import get_conn
from app.quant_studio.config import utc_now_iso
from app.quant_studio.copilot_gateway import (
    CopilotGateway,
    CopilotPermissionError,
    record_copilot_run,
)


MAX_POSTMORTEM_INPUT_BYTES = 4096


class CopilotPostmortemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str | None = Field(default=None, max_length=128)
    paper_portfolio_id: str | None = Field(default=None, max_length=128)
    extra_context: dict[str, Any] = Field(default_factory=dict)
    provider: Literal["deepseek", "qwen", "volcengine_ark", "zhipu", "custom"] = "deepseek"
    model: str | None = None
    confirm_paid_llm: bool = False

    @model_validator(mode="after")
    def _require_target(self) -> "CopilotPostmortemRequest":
        if not (self.run_id and self.run_id.strip()) and not (
            self.paper_portfolio_id and self.paper_portfolio_id.strip()
        ):
            raise ValueError("Either run_id or paper_portfolio_id must be provided.")
        return self


def _round_num(val: Any, digits: int = 4) -> Any:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return round(float(val), digits)
    return val


def _pick_compact_dict(d: dict[str, Any], allowed_keys: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in allowed_keys:
        if k in d and d[k] is not None:
            out[k] = _round_num(d[k])
    return out


def extract_compact_postmortem_payload(
    *,
    run_id: str | None = None,
    paper_portfolio_id: str | None = None,
    extra_context: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], int]:
    """Extract a strictly < 4 KB structured summary JSON for backtest or paper portfolio diagnosis."""
    conn = get_conn()
    payload: dict[str, Any] = {}
    try:
        if run_id:
            row = conn.execute(
                "SELECT * FROM quant_backtest_run_v1 WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if row is None:
                raise FileNotFoundError(f"Backtest run '{run_id}' not found")
            kpi = json.loads(row["kpi_json"] or "{}")
            compact_kpi = _pick_compact_dict(
                kpi,
                (
                    "total_return",
                    "annual_return",
                    "annual_volatility",
                    "sharpe",
                    "sharpe_annual",
                    "sortino",
                    "calmar",
                    "max_drawdown",
                    "win_rate",
                    "avg_daily_turnover",
                    "annual_turnover",
                    "total_commission",
                    "total_stamp_duty",
                    "total_slippage",
                    "blocked_order_count",
                    "blocked_ratio",
                    "alpha_annual",
                    "beta",
                    "information_ratio",
                    "dsr_probability",
                    "pbo_probability",
                    "pod_track_type",
                    "allocation_method",
                    "rebalance_mode",
                    "dd_step1_threshold",
                    "dd_step2_threshold",
                    "avg_exposure",
                    "dd_scaling_days",
                ),
            )
            if kpi.get("pod_track_type") == "multi_pod" and isinstance(kpi.get("weights"), dict):
                compact_kpi["pod_weights"] = {str(k): _round_num(v, 4) for k, v in kpi["weights"].items()}
            # Latest trial ledger / DSR info for this run or strategy family
            trial_row = conn.execute(
                """
                SELECT strategy_family_id, dsr_probability, sharpe_annual,
                       (SELECT COUNT(*) FROM quant_trial_ledger_v1 t2
                        WHERE t2.strategy_family_id = t1.strategy_family_id) AS family_trials
                FROM quant_trial_ledger_v1 t1
                WHERE run_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (run_id,),
            ).fetchone()
            trial_summary = (
                {
                    "strategy_family_id": trial_row["strategy_family_id"],
                    "family_trials": int(trial_row["family_trials"] or 0),
                    "dsr_probability": _round_num(trial_row["dsr_probability"]),
                }
                if trial_row
                else None
            )

            payload["backtest_run"] = {
                "run_id": row["run_id"],
                "strategy_id": row["strategy_id"],
                "strategy_version": row["strategy_version"],
                "engine_type": row["engine_type"],
                "universe_id": row["universe_id"],
                "benchmark_code": row["benchmark_code"],
                "start_date": row["start_date"],
                "end_date": row["end_date"],
                "trading_days": int(row["trading_days"] or 0),
                "sample_adequacy": row["sample_adequacy"],
                "status": row["status"],
                "kpi": compact_kpi,
                "trial_ledger": trial_summary,
            }

        if paper_portfolio_id:
            prow = conn.execute(
                "SELECT * FROM quant_paper_portfolio_v1 WHERE portfolio_id = ?",
                (paper_portfolio_id,),
            ).fetchone()
            if prow is None:
                raise FileNotFoundError(f"Paper portfolio '{paper_portfolio_id}' not found")

            nav_stats = conn.execute(
                """
                SELECT COUNT(*) AS nav_days,
                       AVG(implementation_shortfall_bps) AS avg_is_bps,
                       MAX(ABS(implementation_shortfall_bps)) AS max_abs_is_bps,
                       MIN(nav) AS min_nav,
                       MAX(nav) AS max_nav,
                       AVG(holding_count) AS avg_holdings
                FROM quant_paper_nav_v1
                WHERE portfolio_id = ?
                """,
                (paper_portfolio_id,),
            ).fetchone()

            order_stats = conn.execute(
                """
                SELECT status, COALESCE(block_reason, '') AS block_reason, COUNT(*) AS cnt
                FROM quant_paper_order_v1
                WHERE portfolio_id = ?
                GROUP BY status, COALESCE(block_reason, '')
                ORDER BY cnt DESC
                LIMIT 10
                """,
                (paper_portfolio_id,),
            ).fetchall()

            top_pos = conn.execute(
                """
                SELECT instrument_id, weight
                FROM quant_paper_position_v1
                WHERE portfolio_id = ? AND trade_day = ?
                ORDER BY weight DESC
                LIMIT 5
                """,
                (paper_portfolio_id, prow["latest_trade_day"] or ""),
            ).fetchall()

            p_cfg = json.loads(prow["config_json"] or "{}") if prow["config_json"] else {}
            payload["paper_portfolio"] = {
                "portfolio_id": prow["portfolio_id"],
                "name": prow["name"],
                "strategy_id": prow["strategy_id"],
                "strategy_version": prow["strategy_version"],
                "strategy_kind": str(p_cfg.get("strategy_kind") or ("multi_pod" if str(prow["universe_id"] or "") == "MULTI_POD" else "declarative")),
                "universe_id": prow["universe_id"],
                "execution_price_mode": prow["execution_price_mode"],
                "latest_trade_day": prow["latest_trade_day"],
                "latest_nav": _round_num(prow["latest_nav"]),
                "last_pod_allocation": p_cfg.get("last_pod_allocation"),
                "cash_ratio": _round_num(
                    float(prow["cash"] or 0.0) / max(float(prow["latest_equity"] or 1.0), 1.0)
                ),
                "nav_summary": {
                    "nav_days": int(nav_stats["nav_days"] or 0) if nav_stats else 0,
                    "avg_is_bps": _round_num(nav_stats["avg_is_bps"]) if nav_stats else 0.0,
                    "max_abs_is_bps": _round_num(nav_stats["max_abs_is_bps"]) if nav_stats else 0.0,
                    "min_nav": _round_num(nav_stats["min_nav"]) if nav_stats else None,
                    "max_nav": _round_num(nav_stats["max_nav"]) if nav_stats else None,
                    "avg_holdings": _round_num(nav_stats["avg_holdings"], 1) if nav_stats else 0.0,
                },
                "order_breakdown": [
                    {
                        "status": r["status"],
                        "block_reason": r["block_reason"],
                        "count": int(r["cnt"]),
                    }
                    for r in order_stats
                ],
                "top5_positions": [
                    {"instrument_id": r["instrument_id"], "weight": _round_num(r["weight"])}
                    for r in top_pos
                ],
            }
    finally:
        conn.close()

    # Optional compact attribution / overfit context (strictly capped)
    if extra_context:
        compact_extra: dict[str, Any] = {}
        for key in ("barra_exposures", "brinson_summary", "capacity_summary", "cpcv_summary", "notes"):
            if key in extra_context:
                compact_extra[key] = extra_context[key]
        if compact_extra:
            payload["attribution_and_diagnostics"] = compact_extra

    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) >= MAX_POSTMORTEM_INPUT_BYTES:
        # Trim attribution_and_diagnostics first to strictly enforce < 4 KB budget
        payload.pop("attribution_and_diagnostics", None)
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) >= MAX_POSTMORTEM_INPUT_BYTES:
        # Final defensive truncation of optional lists
        if "paper_portfolio" in payload:
            payload["paper_portfolio"]["order_breakdown"] = payload["paper_portfolio"]["order_breakdown"][:5]
            payload["paper_portfolio"]["top5_positions"] = payload["paper_portfolio"]["top5_positions"][:3]
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    return payload, len(encoded)


def _load_strategy_snapshot_for_postmortem(
    compact_payload: dict[str, Any],
) -> tuple[str | None, str | None, dict[str, Any] | None]:
    """Read associated declarative strategy config snapshot (if any) without breaking <4KB payload."""
    bt = compact_payload.get("backtest_run") if isinstance(compact_payload.get("backtest_run"), dict) else None
    pp = compact_payload.get("paper_portfolio") if isinstance(compact_payload.get("paper_portfolio"), dict) else None
    strategy_id = (bt or pp or {}).get("strategy_id")
    strategy_version = (bt or pp or {}).get("strategy_version")
    if not strategy_id:
        return None, None, None

    conn = get_conn()
    try:
        if strategy_version:
            row = conn.execute(
                "SELECT version, config_json FROM quant_strategy_version_v1 WHERE strategy_id = ? AND version = ?",
                (str(strategy_id), str(strategy_version)),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT v.version, v.config_json
                FROM quant_strategy_v1 s
                JOIN quant_strategy_version_v1 v
                  ON s.strategy_id = v.strategy_id AND s.active_version = v.version
                WHERE s.strategy_id = ?
                """,
                (str(strategy_id),),
            ).fetchone()
        if row is None:
            return str(strategy_id), str(strategy_version) if strategy_version else None, None
        cfg = json.loads(row["config_json"] or "{}")
        return (
            str(strategy_id),
            str(row["version"]),
            cfg if isinstance(cfg, dict) else None,
        )
    except Exception:
        return str(strategy_id), str(strategy_version) if strategy_version else None, None
    finally:
        conn.close()


def _sanitize_suggested_config_patch(raw_patch: Any) -> dict[str, Any]:
    """Validate and clamp LLM suggested_config_patch fields for safe Tab 3 one-click tuning."""
    if not isinstance(raw_patch, dict):
        return {}
    out: dict[str, Any] = {}
    if "top_n" in raw_patch and raw_patch["top_n"] is not None:
        try:
            out["top_n"] = max(5, min(200, int(round(float(raw_patch["top_n"])))))
        except (TypeError, ValueError):
            pass
    if raw_patch.get("rebalance_freq") in {"daily", "weekly", "biweekly", "monthly"}:
        out["rebalance_freq"] = str(raw_patch["rebalance_freq"])
    if "max_single_weight" in raw_patch and raw_patch["max_single_weight"] is not None:
        try:
            v = float(raw_patch["max_single_weight"])
            if 0.01 <= v <= 1.0:
                out["max_single_weight"] = round(v, 4)
        except (TypeError, ValueError):
            pass
    if "max_industry_weight" in raw_patch and raw_patch["max_industry_weight"] is not None:
        try:
            v = float(raw_patch["max_industry_weight"])
            if 0.05 <= v <= 1.0:
                out["max_industry_weight"] = round(v, 4)
        except (TypeError, ValueError):
            pass
    if isinstance(raw_patch.get("enable_guojiutiao_basic"), bool):
        out["enable_guojiutiao_basic"] = raw_patch["enable_guojiutiao_basic"]
    raw_tm = str(raw_patch.get("timing_overlay_mode") or "").strip().lower()
    tm_aliases = {
        "drawdown_guard": "vol_rsrs",
        "index_ma": "vol_rsrs",
        "rsrs": "vol_rsrs",
        "volatility_target": "causal_hmm",
        "hmm": "causal_hmm",
        "breadth": "market_breadth",
        "erp": "macro_erp",
    }
    norm_tm = tm_aliases.get(raw_tm, raw_tm)
    if norm_tm in {
        "none",
        "thermometer",
        "causal_hmm",
        "vol_rsrs",
        "market_breadth",
        "macro_erp",
    }:
        out["timing_overlay_mode"] = norm_tm

    raw_adjs = raw_patch.get("factor_adjustments")
    if isinstance(raw_adjs, list):
        clean_adjs: list[dict[str, Any]] = []
        for adj in raw_adjs[:10]:
            if not isinstance(adj, dict):
                continue
            fid = str(adj.get("factor_id") or "").strip()
            act = str(adj.get("action") or "").strip()
            if not fid or act not in {"flip_direction", "remove", "move_to_gate", "adjust_weight"}:
                continue
            entry: dict[str, Any] = {"factor_id": fid, "action": act}
            if "value" in adj and adj["value"] is not None:
                try:
                    entry["value"] = round(float(adj["value"]), 4)
                except (TypeError, ValueError):
                    pass
            clean_adjs.append(entry)
        if clean_adjs:
            out["factor_adjustments"] = clean_adjs

    raw_bt_risk = raw_patch.get("backtest_risk_patch")
    if isinstance(raw_bt_risk, dict):
        bt_patch: dict[str, Any] = {}
        if raw_bt_risk.get("stock_stop_loss_pct") is not None:
            try:
                sl = float(raw_bt_risk["stock_stop_loss_pct"])
                if 0.02 <= sl <= 0.50:
                    bt_patch["stock_stop_loss_pct"] = round(sl, 4)
            except (TypeError, ValueError):
                pass
        raw_cp = str(raw_bt_risk.get("cash_parking_mode") or "").strip().lower()
        cp_aliases = {"money_market": "rf_rate", "rf": "rf_rate", "gov_bond_etf": "etf", "bond_etf": "etf"}
        norm_cp = cp_aliases.get(raw_cp, raw_cp)
        if norm_cp in {"none", "rf_rate", "etf"}:
            bt_patch["cash_parking_mode"] = norm_cp
        if bt_patch:
            out["backtest_risk_patch"] = bt_patch

    return out


def _build_postmortem_system_prompt() -> str:
    return (
        "You are an institutional Investment Committee (投委会) Quantitative Risk & Attribution Doctor.\n"
        "Analyze ONLY the compact structured JSON metrics provided. Do NOT predict stock prices or recommend buying specific tickers.\n"
        "Focus on:\n"
        "1. Style bets (e.g., excessive small-cap style_size exposure, beta tilt).\n"
        "2. Execution & liquidity friction (blocked orders, limit-up/down, Implementation Shortfall bps, turnover).\n"
        "3. Overfitting & sample adequacy (low DSR, high trial count, short_sample_prototype < 250 days).\n"
        "4. Concrete, actionable parameter tuning recommendations AND an optional structured `suggested_config_patch` for one-click Tab 3 revision.\n"
        "Return STRICT JSON object:\n"
        "{\n"
        '  "verdict": "approve_prototype" | "tighten_constraints" | "hold_for_more_data" | "reject",\n'
        '  "executive_summary": "<2-4 sentence IC conclusion>",\n'
        '  "risk_flags": [\n'
        '    {"code": "<snake_case>", "severity": "high" | "medium" | "low", "title": "...", "evidence": "..."}\n'
        "  ],\n"
        '  "tuning_recommendations": [\n'
        '    {"parameter": "...", "current_signal": "...", "suggested_action": "...", "expected_impact": "..."}\n'
        "  ],\n"
        '  "suggested_config_patch": {\n'
        '    "top_n": 25,\n'
        '    "rebalance_freq": "weekly" | "biweekly" | "monthly",\n'
        '    "max_single_weight": 0.08,\n'
        '    "max_industry_weight": 0.25,\n'
        '    "enable_guojiutiao_basic": true,\n'
        '    "timing_overlay_mode": "none" | "thermometer" | "causal_hmm" | "vol_rsrs" | "market_breadth" | "macro_erp",\n'
        '    "factor_adjustments": [{"factor_id": "...", "action": "flip_direction"|"remove"|"move_to_gate"|"adjust_weight", "value": 0.2}],\n'
        '    "backtest_risk_patch": {"stock_stop_loss_pct": 0.12, "cash_parking_mode": "rf_rate" | "etf" | "none"}\n'
        "  },\n"
        '  "patch_summary": "<1 concise Chinese sentence summarizing the config revision>",\n'
        '  "obsidian_markdown": "<concise Markdown section starting with ### 投委会 AI 诊断备忘录>"\n'
        "}\n"
    )


def _fallback_obsidian_markdown(
    *,
    target_label: str,
    verdict: str,
    executive_summary: str,
    risk_flags: list[dict[str, Any]],
    tuning_recommendations: list[dict[str, Any]],
) -> str:
    lines = [
        f"### 投委会 AI 诊断备忘录（{target_label}）",
        f"- **综合裁定**：`{verdict}`",
        f"- **核心结论**：{executive_summary}",
    ]
    if risk_flags:
        lines.append("- **关键风险点**：")
        for rf in risk_flags:
            lines.append(f"  - [{rf.get('severity', 'medium')}] **{rf.get('title', '')}**：{rf.get('evidence', '')}")
    if tuning_recommendations:
        lines.append("- **可执行调参建议**：")
        for rec in tuning_recommendations:
            lines.append(
                f"  - `{rec.get('parameter', '')}`：{rec.get('suggested_action', '')}（预期影响：{rec.get('expected_impact', '')}）"
            )
    return "\n".join(lines)


def run_copilot_postmortem(
    request: CopilotPostmortemRequest,
    *,
    mock_transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run Investment Committee AI postmortem diagnosis over compact < 4 KB summary JSON."""
    if request.confirm_paid_llm is not True:
        raise CopilotPermissionError(
            "Investment Committee Postmortem requires explicit confirm_paid_llm=true (ADR-20)."
        )

    compact_payload, payload_bytes = extract_compact_postmortem_payload(
        run_id=request.run_id,
        paper_portfolio_id=request.paper_portfolio_id,
        extra_context=request.extra_context,
    )
    strategy_id, strategy_version, current_strategy_config = _load_strategy_snapshot_for_postmortem(
        compact_payload
    )

    # Inject compact current strategy parameters into LLM prompt if budget permits (< 4 KB)
    prompt_payload = dict(compact_payload)
    if isinstance(current_strategy_config, dict) and current_strategy_config.get("combine_config"):
        cc = current_strategy_config.get("combine_config") or {}
        strat_brief = {
            "top_n": current_strategy_config.get("top_n"),
            "rebalance_freq": current_strategy_config.get("rebalance_freq"),
            "max_single_weight": current_strategy_config.get("max_single_weight"),
            "max_industry_weight": current_strategy_config.get("max_industry_weight"),
            "factors": [
                {"id": f.get("factor_id"), "dir": f.get("direction", 1)}
                for f in (cc.get("factors") or [])[:8]
                if isinstance(f, dict)
            ],
            "gates": [
                {"id": g.get("factor_id"), "drop": g.get("drop_bottom_pct", 0.2)}
                for g in (current_strategy_config.get("factor_gates") or [])[:4]
                if isinstance(g, dict)
            ],
        }
        cand = dict(prompt_payload)
        cand["strategy_config_brief"] = strat_brief
        cand_bytes = len(json.dumps(cand, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        if cand_bytes < MAX_POSTMORTEM_INPUT_BYTES:
            prompt_payload = cand
            payload_bytes = cand_bytes

    gateway = CopilotGateway(
        provider=request.provider,
        model=request.model,
        mock_transport=mock_transport,
    )
    call_res = gateway.invoke_json(
        task_type="postmortem",
        system_prompt=_build_postmortem_system_prompt(),
        user_prompt=json.dumps(prompt_payload, ensure_ascii=False, separators=(",", ":")),
        confirm_paid_llm=request.confirm_paid_llm,
        temperature=0.0,
        max_tokens=2048,
    )

    raw = call_res.parsed_json
    verdict = str(raw.get("verdict") or "tighten_constraints").strip()
    if verdict not in {"approve_prototype", "tighten_constraints", "hold_for_more_data", "reject"}:
        verdict = "tighten_constraints"
    executive_summary = str(raw.get("executive_summary") or "").strip()

    risk_flags: list[dict[str, Any]] = []
    for item in raw.get("risk_flags") or []:
        if isinstance(item, dict):
            sev = str(item.get("severity") or "medium").lower()
            if sev not in {"high", "medium", "low"}:
                sev = "medium"
            risk_flags.append(
                {
                    "code": str(item.get("code") or "risk_item").strip(),
                    "severity": sev,
                    "title": str(item.get("title") or "").strip(),
                    "evidence": str(item.get("evidence") or "").strip(),
                }
            )

    tuning_recs: list[dict[str, Any]] = []
    for item in raw.get("tuning_recommendations") or []:
        if isinstance(item, dict):
            tuning_recs.append(
                {
                    "parameter": str(item.get("parameter") or "").strip(),
                    "current_signal": str(item.get("current_signal") or "").strip(),
                    "suggested_action": str(item.get("suggested_action") or "").strip(),
                    "expected_impact": str(item.get("expected_impact") or "").strip(),
                }
            )

    suggested_config_patch = _sanitize_suggested_config_patch(raw.get("suggested_config_patch"))
    patch_summary = str(raw.get("patch_summary") or "").strip()
    if not patch_summary and suggested_config_patch:
        patch_summary = f"建议调整 {len(suggested_config_patch)} 项策略参数以降低风险并改善费后表现。"

    target_label = request.run_id or request.paper_portfolio_id or "quant_target"
    obsidian_md = str(raw.get("obsidian_markdown") or "").strip()
    if not obsidian_md:
        obsidian_md = _fallback_obsidian_markdown(
            target_label=target_label,
            verdict=verdict,
            executive_summary=executive_summary,
            risk_flags=risk_flags,
            tuning_recommendations=tuning_recs,
        )

    copilot_run_id = record_copilot_run(
        task_type="postmortem",
        provider=call_res.provider,
        model=call_res.model,
        slot_index=call_res.slot_index,
        confirm_paid_llm=True,
        is_mock=call_res.is_mock,
        status="succeeded",
        prompt_tokens=call_res.prompt_tokens,
        completion_tokens=call_res.completion_tokens,
        latency_ms=call_res.latency_ms,
        request_summary={
            "run_id": request.run_id,
            "paper_portfolio_id": request.paper_portfolio_id,
            "strategy_id": strategy_id,
            "input_payload_bytes": payload_bytes,
        },
        response_summary={
            "verdict": verdict,
            "risk_flag_count": len(risk_flags),
            "recommendation_count": len(tuning_recs),
            "has_config_patch": bool(suggested_config_patch),
        },
        attempts=call_res.attempts,
    )

    return {
        "copilot_run_id": copilot_run_id,
        "run_id": request.run_id,
        "paper_portfolio_id": request.paper_portfolio_id,
        "strategy_id": strategy_id,
        "strategy_version": strategy_version,
        "current_strategy_config": current_strategy_config,
        "input_payload_bytes": payload_bytes,
        "input_budget_bytes": MAX_POSTMORTEM_INPUT_BYTES,
        "verdict": verdict,
        "executive_summary": executive_summary,
        "risk_flags": risk_flags,
        "tuning_recommendations": tuning_recs,
        "suggested_config_patch": suggested_config_patch,
        "patch_summary": patch_summary,
        "obsidian_markdown": obsidian_md,
        "obsidian_export_mode": "clipboard_only",
        "execution": {
            "provider": call_res.provider,
            "model": call_res.model,
            "slot_index": call_res.slot_index,
            "is_mock": call_res.is_mock,
            "prompt_tokens": call_res.prompt_tokens,
            "completion_tokens": call_res.completion_tokens,
            "latency_ms": call_res.latency_ms,
        },
        "created_at": utc_now_iso(),
    }
