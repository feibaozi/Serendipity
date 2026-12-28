"""AI Strategy Architect (Package QF3, ADR-20).

Converts a natural-language investment objective + compact factor dossier & correlation
catalog (< 8 KB) into a deterministically validated Tab 3 DeclarativeStrategyConfig draft
(with role-separated `combine_config.factors` + `factor_gates` + `hard_filters` + `timing_overlay`).

Guardrails:
- Strict `confirm_paid_llm=True` gate (raises CopilotPermissionError -> HTTP 403 otherwise).
- Deterministic whitelist validation strips any hallucinated/non-existent `factor_id` and
  clamps all risk/weight parameters into safe ranges via `DeclarativeStrategyConfig.model_validate`.
- NEVER auto-registers a strategy or auto-deploys to paper trading (`requires_human_review=True`).
- Persists audit record to `quant_copilot_run_v1` via zero-migration `sub_task="strategy_architect"`.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Callable, Literal

import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.config import get_quant_config
from app.quant_studio.copilot_gateway import (
    CopilotGateway,
    CopilotPermissionError,
    record_copilot_run,
)
from app.quant_studio.declarative_strategy import (
    DeclarativeStrategyConfig,
    FactorGateConfig,
    HardFilterConfig,
)
from app.quant_studio.factor_combiner import FactorCombineConfig, FactorWeightSpec
from app.quant_studio.factor_registry import list_factors
from app.quant_studio.timing_overlays import TimingOverlayConfig


MAX_ARCHITECT_INPUT_BYTES = 8192

_ALLOWED_UNIVERSES = {"ALL_A", "HS300", "ZZ500", "ZZ1000"}
_ALLOWED_REBALANCE_FREQS = {"daily", "weekly", "biweekly", "monthly"}
_ALLOWED_COMBINE_METHODS = {
    "equal",
    "manual",
    "rolling_ic",
    "rolling_icir",
    "half_life_ic",
    "half_life_icir",
}
_ALLOWED_ORTHO_MODES = {"none", "symmetric", "gram_schmidt"}
_ALLOWED_WEIGHTING_METHODS = {
    "equal",
    "score_linear",
    "softmax",
    "market_cap",
    "inv_volatility",
    "hrp",
    "risk_parity",
}
_ALLOWED_TIMING_MODES = {
    "none",
    "thermometer",
    "causal_hmm",
    "vol_rsrs",
    "market_breadth",
    "macro_erp",
}
_TIMING_MODE_ALIASES: dict[str, str] = {
    "drawdown_guard": "vol_rsrs",
    "index_ma": "vol_rsrs",
    "rsrs": "vol_rsrs",
    "volatility_target": "causal_hmm",
    "hmm": "causal_hmm",
    "breadth": "market_breadth",
    "erp": "macro_erp",
}
_ALLOWED_CASH_PARKING_MODES = {"none", "rf_rate", "etf"}
_CASH_PARKING_ALIASES: dict[str, str] = {
    "money_market": "rf_rate",
    "rf": "rf_rate",
    "gov_bond_etf": "etf",
    "bond_etf": "etf",
}


class CopilotStrategyArchitectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal_text: str = Field(..., min_length=10, max_length=2000)
    universe_hint: str | None = Field(default=None, max_length=64)
    risk_preference: Literal["conservative", "balanced", "aggressive"] = "balanced"
    preferred_factor_ids: list[str] | None = Field(default=None, max_length=20)
    provider: Literal["deepseek", "qwen", "volcengine_ark", "zhipu", "custom"] = "deepseek"
    model: str | None = None
    confirm_paid_llm: bool = False


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _compute_high_corr_pairs_compact(
    factors: list[dict[str, Any]],
    *,
    max_factors: int = 16,
    max_sample_days: int = 20,
    threshold: float = 0.55,
) -> list[dict[str, Any]]:
    """Best-effort compact list of high-correlation factor pairs (|corr| >= threshold)."""
    cfg = get_quant_config()
    frames: dict[str, pl.DataFrame] = {}
    for item in factors[:max_factors]:
        fid = str(item["factor_id"])
        rel = item.get("parquet_rel_path")
        path = (cfg.quant_lake_root / str(rel)) if rel else (cfg.factors_dir / fid / f"{item.get('active_version') or 'v1'}.parquet")
        if not path.is_file():
            continue
        try:
            df = pl.scan_parquet(str(path)).select(["trade_day", "instrument_id", "raw_value"]).collect()
            if not df.is_empty():
                frames[fid] = df
        except Exception:
            continue
    if len(frames) < 2:
        return []

    try:
        from app.quant_studio.factor_diagnostic import _compute_in_memory_correlation_matrix

        corr_data = _compute_in_memory_correlation_matrix(
            frames, list(frames.keys()), max_sample_days=max_sample_days
        )
    except Exception:
        return []

    high_pairs: list[dict[str, Any]] = []
    for p in corr_data.get("pairs") or []:
        rv = p.get("rank_corr")
        if rv is not None and abs(float(rv)) >= threshold:
            high_pairs.append(
                {
                    "a": p["factor_a"],
                    "b": p["factor_b"],
                    "r": round(float(rv), 2),
                }
            )
    high_pairs.sort(key=lambda x: abs(float(x["r"])), reverse=True)
    return high_pairs[:12]


def _assemble_architect_catalog(
    request: CopilotStrategyArchitectRequest,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any], int]:
    """Assemble factor whitelist + strictly < 8 KB compact summary payload."""
    all_factors = list_factors()
    usable = [
        f for f in all_factors if str(f.get("status") or "") in {"validated", "production_paper"}
    ]
    if not usable:
        usable = [f for f in all_factors if str(f.get("status") or "") != "deprecated"]
    if not usable:
        raise ValueError("因子库中暂无可用因子，请先注册或初始化内置 PIT 因子。")

    preferred_set = {str(x).strip() for x in (request.preferred_factor_ids or []) if str(x).strip()}
    # Sort preferred first, then ranking_alpha / screening_filter by |rank_icir| descending
    def _sort_key(f: dict[str, Any]) -> tuple[int, int, float]:
        fid = str(f["factor_id"])
        is_pref = 1 if fid in preferred_set else 0
        role = str(f.get("usage_role") or "ranking_alpha")
        role_prio = 2 if role in {"ranking_alpha", "screening_filter"} else 1
        dossier = f.get("intake_dossier") if isinstance(f.get("intake_dossier"), dict) else {}
        pk = dossier.get("primary_kpis") if isinstance(dossier.get("primary_kpis"), dict) else {}
        icir = pk.get("rank_icir")
        abs_icir = abs(float(icir)) if isinstance(icir, (int, float)) else 0.0
        return (is_pref, role_prio, abs_icir)

    usable.sort(key=_sort_key, reverse=True)
    valid_map: dict[str, dict[str, Any]] = {str(f["factor_id"]): f for f in usable}

    compact_factors: list[dict[str, Any]] = []
    for f in usable[:36]:
        dossier = f.get("intake_dossier") if isinstance(f.get("intake_dossier"), dict) else {}
        pk = dossier.get("primary_kpis") if isinstance(dossier.get("primary_kpis"), dict) else {}
        compact_factors.append(
            {
                "id": str(f["factor_id"]),
                "name": str(f.get("name") or f["factor_id"])[:36],
                "role": str(f.get("usage_role") or "ranking_alpha"),
                "dir": int(dossier.get("empirical_direction") or f.get("direction") or 1),
                "h": dossier.get("best_horizon"),
                "u": dossier.get("best_universe_key"),
                "ic": pk.get("rank_ic_mean"),
                "icir": pk.get("rank_icir"),
                "mono": pk.get("monotonicity_score"),
                "verdict": dossier.get("verdict_level"),
            }
        )

    high_corr_pairs = _compute_high_corr_pairs_compact(usable)
    payload: dict[str, Any] = {
        "goal_text": request.goal_text[:1200],
        "universe_hint": request.universe_hint,
        "risk_preference": request.risk_preference,
        "preferred_factor_ids": sorted(preferred_set) if preferred_set else [],
        "factors": compact_factors,
        "high_corr_pairs": high_corr_pairs,
    }

    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) >= MAX_ARCHITECT_INPUT_BYTES:
        payload["high_corr_pairs"] = high_corr_pairs[:5]
        payload["factors"] = compact_factors[:24]
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) >= MAX_ARCHITECT_INPUT_BYTES:
        for item in payload["factors"]:
            item.pop("name", None)
            item.pop("u", None)
        payload["goal_text"] = request.goal_text[:600]
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    return valid_map, payload, len(encoded)


def _build_architect_system_prompt() -> str:
    return (
        "You are Serendipity Quant Studio's Quantitative Strategy Architect (AI 策略架构师).\n"
        "Design ONE disciplined, strictly causal A-share multi-factor declarative strategy draft "
        "from the user's goal and the provided factor catalog.\n"
        "HARD RULES (ADR-18 / ADR-20):\n"
        "1. Use ONLY factor_id values that appear verbatim in the provided `factors` list.\n"
        "2. Separate factor roles cleanly:\n"
        "   - Put `ranking_alpha` factors into `declarative_config.combine_config.factors` (2-5 low-correlation factors).\n"
        "   - Put `screening_filter` factors (e.g., quality/low-debt) into `declarative_config.factor_gates` to drop worst 15%-30% tails BEFORE scoring.\n"
        "   - Avoid putting `risk_style` factors into alpha scoring unless specifically requested.\n"
        "3. Respect risk_preference:\n"
        "   - conservative: wider top_n (25-40), max_single_weight <= 0.08, enable_guojiutiao_basic=true, timing_overlay thermometer/vol_rsrs/macro_erp.\n"
        "   - balanced: top_n 15-30, max_single_weight <= 0.10, max_industry_weight 0.25-0.30.\n"
        "   - aggressive: top_n 10-20, max_single_weight <= 0.12.\n"
        "4. Return STRICT JSON object:\n"
        "{\n"
        '  "strategy_name_suggestion": "<concise Chinese strategy name>",\n'
        '  "strategy_profile": "index_enhancement" | "absolute_return" | "multi_asset",\n'
        '  "rationale_markdown": "<concise Chinese Markdown rationale>",\n'
        '  "role_assignment_explanation": {\n'
        '    "ranking_factors": "<why these factors rank stocks>",\n'
        '    "gate_factors": "<why these factors screen out tail risk>",\n'
        '    "risk_controls": "<why these hard_filters / caps / timing overlay fit the goal>"\n'
        "  },\n"
        '  "declarative_config": {\n'
        '    "universe_id": "ALL_A" | "HS300" | "ZZ500" | "ZZ1000",\n'
        '    "combine_config": {\n'
        '      "factors": [{"factor_id": "...", "direction": 1, "manual_weight": 0.5}],\n'
        '      "method": "equal" | "manual" | "rolling_icir",\n'
        '      "orthogonalize": "none" | "symmetric"\n'
        "    },\n"
        '    "factor_gates": [{"factor_id": "...", "direction": 1, "drop_bottom_pct": 0.20, "nan_policy": "keep"}],\n'
        '    "rebalance_freq": "weekly" | "biweekly" | "monthly",\n'
        '    "top_n": 20,\n'
        '    "buy_rank_limit": 20,\n'
        '    "hold_rank_limit": 35,\n'
        '    "weighting_method": "equal" | "score_linear" | "inv_volatility",\n'
        '    "max_single_weight": 0.08,\n'
        '    "max_industry_weight": 0.25,\n'
        '    "hard_filters": {"enable_guojiutiao_basic": true, "min_listed_days": 120, "exclude_st": true},\n'
        '    "timing_overlay": {"mode": "thermometer" | "vol_rsrs" | "causal_hmm" | "market_breadth" | "macro_erp" | "none"}\n'
        "  },\n"
        '  "backtest_suggestions": {\n'
        '    "oos_split_date": "2024-01-01",\n'
        '    "stock_stop_loss_pct": 0.12,\n'
        '    "cash_parking_mode": "rf_rate" | "etf" | "none",\n'
        '    "notes": "<concise backtest validation advice>"\n'
        "  }\n"
        "}\n"
    )


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        num = float(val)
        if num != num:  # NaN
            return default
        return max(lo, min(hi, num))
    except (TypeError, ValueError):
        return default


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except (TypeError, ValueError):
        return default


def _validate_and_sanitize_strategy_draft(
    raw_cfg: Any,
    *,
    valid_factor_map: dict[str, dict[str, Any]],
    request: CopilotStrategyArchitectRequest,
) -> tuple[DeclarativeStrategyConfig, list[str]]:
    """Deterministically whitelist-filter factor_ids and clamp parameters into safe ranges."""
    warnings: list[str] = []
    cfg_in = raw_cfg if isinstance(raw_cfg, dict) else {}

    # 1. Universe
    raw_univ = str(cfg_in.get("universe_id") or request.universe_hint or "ALL_A").strip().upper()
    if raw_univ not in _ALLOWED_UNIVERSES:
        warnings.append(f"universe_id '{raw_univ}' 不在内置宽基白名单，已回退为 ALL_A")
        raw_univ = "ALL_A"

    # 2. Combine factors (strict whitelist)
    raw_combine = cfg_in.get("combine_config") if isinstance(cfg_in.get("combine_config"), dict) else {}
    raw_factors = raw_combine.get("factors") if isinstance(raw_combine.get("factors"), list) else []
    clean_factors: list[FactorWeightSpec] = []
    seen_comb: set[str] = set()
    for item in raw_factors:
        if not isinstance(item, dict):
            continue
        fid = str(item.get("factor_id") or "").strip()
        if not fid or fid not in valid_factor_map:
            if fid:
                warnings.append(f"已自动剔除不存在的排座次因子 '{fid}'")
            continue
        if fid in seen_comb:
            continue
        seen_comb.add(fid)
        f_meta = valid_factor_map[fid]
        dossier = f_meta.get("intake_dossier") if isinstance(f_meta.get("intake_dossier"), dict) else {}
        default_dir = int(dossier.get("empirical_direction") or f_meta.get("direction") or 1)
        raw_dir = item.get("direction", default_dir)
        eff_dir = -1 if str(raw_dir).strip() in {"-1", "-1.0"} else 1
        mw = _clamp_float(item.get("manual_weight", 1.0), 0.01, 10.0, 1.0)
        clean_factors.append(
            FactorWeightSpec(
                factor_id=fid,
                factor_version=str(f_meta.get("active_version") or "v1"),
                direction=eff_dir,
                manual_weight=round(mw, 4),
            )
        )
        if len(clean_factors) >= 6:
            break

    if not clean_factors:
        # Deterministic safe fallback: pick top 1-2 ranking_alpha (or any available) factors
        fallback_pool = [
            f for f in valid_factor_map.values() if f.get("usage_role") == "ranking_alpha"
        ] or list(valid_factor_map.values())
        for f_meta in fallback_pool[:2]:
            fid = str(f_meta["factor_id"])
            dossier = f_meta.get("intake_dossier") if isinstance(f_meta.get("intake_dossier"), dict) else {}
            eff_dir = -1 if int(dossier.get("empirical_direction") or f_meta.get("direction") or 1) < 0 else 1
            clean_factors.append(
                FactorWeightSpec(
                    factor_id=fid,
                    factor_version=str(f_meta.get("active_version") or "v1"),
                    direction=eff_dir,
                    manual_weight=1.0,
                )
            )
        warnings.append("LLM 草案未包含合法排座次因子，已按白名单自动补齐高优先有效因子。")

    combine_method = str(raw_combine.get("method") or "equal").strip()
    if combine_method not in _ALLOWED_COMBINE_METHODS:
        combine_method = "equal"
    ortho_mode = str(raw_combine.get("orthogonalize") or "none").strip()
    if ortho_mode not in _ALLOWED_ORTHO_MODES:
        ortho_mode = "none"

    combine_cfg = FactorCombineConfig(
        factors=clean_factors,
        method=combine_method,  # type: ignore[arg-type]
        orthogonalize=ortho_mode,  # type: ignore[arg-type]
    )

    # 3. Factor gates (strict whitelist)
    raw_gates = cfg_in.get("factor_gates") if isinstance(cfg_in.get("factor_gates"), list) else []
    clean_gates: list[FactorGateConfig] = []
    seen_gates: set[str] = set()
    for g in raw_gates:
        if not isinstance(g, dict):
            continue
        fid = str(g.get("factor_id") or "").strip()
        if not fid or fid not in valid_factor_map:
            if fid:
                warnings.append(f"已自动剔除不存在的排雷闸门因子 '{fid}'")
            continue
        if fid in seen_gates:
            continue
        seen_gates.add(fid)
        f_meta = valid_factor_map[fid]
        dossier = f_meta.get("intake_dossier") if isinstance(f_meta.get("intake_dossier"), dict) else {}
        default_dir = int(dossier.get("empirical_direction") or f_meta.get("direction") or 1)
        raw_dir = g.get("direction", default_dir)
        eff_dir: Literal[1, -1] = -1 if str(raw_dir).strip() in {"-1", "-1.0"} else 1
        drop_pct = round(_clamp_float(g.get("drop_bottom_pct", 0.20), 0.05, 0.50, 0.20), 2)
        nan_pol_raw = str(g.get("nan_policy") or "keep").strip().lower()
        nan_pol: Literal["keep", "drop"] = "drop" if nan_pol_raw == "drop" else "keep"
        clean_gates.append(
            FactorGateConfig(
                factor_id=fid,
                factor_version=str(f_meta.get("active_version") or "v1"),
                direction=eff_dir,
                drop_bottom_pct=drop_pct,
                nan_policy=nan_pol,
            )
        )
        if len(clean_gates) >= 4:
            break

    # 4. Portfolio & Risk controls clamped by risk_preference
    default_top_n = {"conservative": 30, "balanced": 20, "aggressive": 15}[request.risk_preference]
    top_n = _clamp_int(cfg_in.get("top_n"), 5, 100, default_top_n)
    buy_limit = _clamp_int(cfg_in.get("buy_rank_limit"), top_n, max(top_n * 2, 100), top_n)
    hold_limit = _clamp_int(cfg_in.get("hold_rank_limit"), buy_limit, max(buy_limit * 3, 200), int(round(top_n * 1.6)))

    min_feasible_single = round(min(0.50, 1.0 / max(1, top_n) + 0.01), 4)
    default_single = max(min_feasible_single, {"conservative": 0.08, "balanced": 0.10, "aggressive": 0.12}[request.risk_preference])
    max_single = round(_clamp_float(cfg_in.get("max_single_weight"), min_feasible_single, 0.35, default_single), 4)

    raw_ind_w = cfg_in.get("max_industry_weight")
    max_ind_w: float | None = (
        round(_clamp_float(raw_ind_w, 0.15, 0.50, 0.30), 4)
        if raw_ind_w is not None
        else (0.25 if request.risk_preference == "conservative" else 0.30)
    )

    rebal = str(cfg_in.get("rebalance_freq") or "weekly").strip().lower()
    if rebal not in _ALLOWED_REBALANCE_FREQS:
        rebal = "weekly"
    w_method = str(cfg_in.get("weighting_method") or "equal").strip().lower()
    if w_method not in _ALLOWED_WEIGHTING_METHODS:
        w_method = "equal"

    raw_hf = cfg_in.get("hard_filters") if isinstance(cfg_in.get("hard_filters"), dict) else {}
    hf_cfg = HardFilterConfig(
        enable_guojiutiao_basic=bool(
            raw_hf.get("enable_guojiutiao_basic", request.risk_preference == "conservative")
        ),
        min_listed_days=_clamp_int(raw_hf.get("min_listed_days"), 0, 1000, 120),
        exclude_star_market=bool(raw_hf.get("exclude_star_market", False)),
        exclude_bj_market=bool(raw_hf.get("exclude_bj_market", True)),
        exclude_chinext=bool(raw_hf.get("exclude_chinext", False)),
        min_pe_ttm=float(raw_hf["min_pe_ttm"]) if isinstance(raw_hf.get("min_pe_ttm"), (int, float)) else None,
        max_pe_ttm=float(raw_hf["max_pe_ttm"]) if isinstance(raw_hf.get("max_pe_ttm"), (int, float)) else None,
    )

    raw_timing = cfg_in.get("timing_overlay") if isinstance(cfg_in.get("timing_overlay"), dict) else {}
    t_mode = str(raw_timing.get("mode") or ("thermometer" if request.risk_preference != "aggressive" else "none")).strip().lower()
    t_mode = _TIMING_MODE_ALIASES.get(t_mode, t_mode)
    if t_mode not in _ALLOWED_TIMING_MODES:
        t_mode = "thermometer"
    timing_cfg = TimingOverlayConfig(mode=t_mode)  # type: ignore[arg-type]

    candidate_dict = {
        "universe_id": raw_univ,
        "combine_config": combine_cfg.model_dump(),
        "factor_gates": [g.model_dump() for g in clean_gates],
        "rebalance_freq": rebal,
        "top_n": top_n,
        "buy_rank_limit": buy_limit,
        "hold_rank_limit": hold_limit,
        "weighting_method": w_method,
        "max_single_weight": max_single,
        "max_industry_weight": max_ind_w,
        "hard_filters": hf_cfg.model_dump(),
        "timing_overlay": timing_cfg.model_dump(),
        "use_regime_scaler": t_mode == "thermometer",
    }
    validated = DeclarativeStrategyConfig.model_validate(candidate_dict)
    return validated, warnings


def architect_strategy_from_goal(
    request: CopilotStrategyArchitectRequest,
    *,
    mock_transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate a deterministically whitelist-validated declarative strategy draft from natural language."""
    if request.confirm_paid_llm is not True:
        raise CopilotPermissionError(
            "AI Strategy Architect requires explicit confirm_paid_llm=true (ADR-20)."
        )

    valid_factor_map, user_payload, payload_bytes = _assemble_architect_catalog(request)

    gateway = CopilotGateway(
        provider=request.provider,
        model=request.model,
        mock_transport=mock_transport,
    )
    call_res = gateway.invoke_json(
        task_type="strategy_architect",
        system_prompt=_build_architect_system_prompt(),
        user_prompt=json.dumps(user_payload, ensure_ascii=False, separators=(",", ":")),
        confirm_paid_llm=request.confirm_paid_llm,
        temperature=0.0,
        max_tokens=2048,
    )

    raw = call_res.parsed_json
    validated_cfg, sanitization_warnings = _validate_and_sanitize_strategy_draft(
        raw.get("declarative_config"),
        valid_factor_map=valid_factor_map,
        request=request,
    )

    profile = str(raw.get("strategy_profile") or "index_enhancement").strip().lower()
    if profile not in {"index_enhancement", "absolute_return", "multi_asset"}:
        profile = "index_enhancement"

    name_sugg = str(raw.get("strategy_name_suggestion") or "").strip()[:100]
    if not name_sugg:
        name_sugg = f"AI 架构 · {validated_cfg.universe_id} 多因子草案"

    rationale_md = str(raw.get("rationale_markdown") or "").strip()
    if not rationale_md:
        rationale_md = (
            f"基于目标构建 `{validated_cfg.universe_id}` 策略草案：主攻排座次因子 "
            f"{len(validated_cfg.combine_config.factors)} 个、排雷闸门 {len(validated_cfg.factor_gates)} 个。"
        )

    role_exp_raw = raw.get("role_assignment_explanation")
    if isinstance(role_exp_raw, dict):
        role_explanation = {
            "ranking_factors": str(role_exp_raw.get("ranking_factors") or "").strip(),
            "gate_factors": str(role_exp_raw.get("gate_factors") or "").strip(),
            "risk_controls": str(role_exp_raw.get("risk_controls") or "").strip(),
        }
    else:
        role_explanation = {
            "ranking_factors": str(role_exp_raw or "").strip(),
            "gate_factors": "",
            "risk_controls": "",
        }

    bt_raw = raw.get("backtest_suggestions") if isinstance(raw.get("backtest_suggestions"), dict) else {}
    stop_loss = bt_raw.get("stock_stop_loss_pct")
    backtest_suggestions = {
        "oos_split_date": str(bt_raw.get("oos_split_date") or "2024-01-01")[:10],
        "stock_stop_loss_pct": (
            round(_clamp_float(stop_loss, 0.03, 0.40, 0.12), 3)
            if stop_loss is not None
            else (0.10 if request.risk_preference == "conservative" else 0.15)
        ),
        "cash_parking_mode": (
            _CASH_PARKING_ALIASES.get(str(bt_raw.get("cash_parking_mode") or "").strip().lower(), str(bt_raw.get("cash_parking_mode") or "").strip().lower())
            if _CASH_PARKING_ALIASES.get(str(bt_raw.get("cash_parking_mode") or "").strip().lower(), str(bt_raw.get("cash_parking_mode") or "").strip().lower()) in _ALLOWED_CASH_PARKING_MODES
            else "rf_rate"
        ),
        "notes": str(bt_raw.get("notes") or "建议先在 Tab 4 执行样本外拆分回测与防过拟合验证。").strip(),
    }

    cfg_dump = validated_cfg.model_dump()
    copilot_run_id = record_copilot_run(
        task_type="strategy_architect",
        sub_task="strategy_architect",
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
            "goal_chars": len(request.goal_text),
            "universe_hint": request.universe_hint,
            "risk_preference": request.risk_preference,
            "input_payload_bytes": payload_bytes,
            "candidate_factor_count": len(valid_factor_map),
        },
        response_summary={
            "strategy_name_suggestion": name_sugg,
            "universe_id": validated_cfg.universe_id,
            "combine_factor_ids": [f.factor_id for f in validated_cfg.combine_config.factors],
            "gate_factor_ids": [g.factor_id for g in validated_cfg.factor_gates],
            "sanitization_warning_count": len(sanitization_warnings),
        },
        attempts=call_res.attempts,
    )

    return {
        "copilot_run_id": copilot_run_id,
        "status": "succeeded",
        "requires_human_review": True,
        "auto_registered": False,
        "auto_deployed": False,
        "input_payload_bytes": payload_bytes,
        "input_budget_bytes": MAX_ARCHITECT_INPUT_BYTES,
        "strategy_name_suggestion": name_sugg,
        "strategy_profile": profile,
        "rationale_markdown": rationale_md,
        "role_assignment_explanation": role_explanation,
        "declarative_config": cfg_dump,
        "backtest_suggestions": backtest_suggestions,
        "sanitization_warnings": sanitization_warnings,
        "execution": {
            "provider": call_res.provider,
            "model": call_res.model,
            "slot_index": call_res.slot_index,
            "is_mock": call_res.is_mock,
            "prompt_tokens": call_res.prompt_tokens,
            "completion_tokens": call_res.completion_tokens,
            "latency_ms": call_res.latency_ms,
        },
        "created_at": _utc_now_iso(),
    }
