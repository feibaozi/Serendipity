from __future__ import annotations

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.scope import resolve_universe_scope
from app.themes.configuration import (
    QDC_NATIVE_SCOPE_STATUS,
    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
    resolve_domain_universe_scope,
)
from app.scoring.protocol import ScoreFactor, build_score_result, normalize_weights
from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION


TRADE_SIGNAL_SCORE_VERSION = "trade_signal_rule_v2"
CROWDING_CONTROL_SCORE_VERSION = "crowding_control_rule_v1"
TRADE_SIGNAL_WEIGHTS = normalize_weights(
    {
        "market_adjustment": 0.20,
        "timing": 0.20,
        "liquidity": 0.15,
        "crowding_control": 0.15,
        "risk_reward": 0.15,
        "data_confidence": 0.15,
    }
)

_STAGE_LABEL_SCORES = {
    "启动": 80.0,
    "主线": 75.0,
    "观察": 55.0,
    "高潮": 45.0,
    "分歧": 35.0,
    "退潮": 20.0,
    "鍚姩": 80.0,
    "涓荤嚎": 75.0,
    "瑙傚療": 55.0,
    "楂樻疆": 45.0,
    "鍒嗘": 35.0,
    "閫€娼": 20.0,
}


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _clip(value: float, low: float = 0, high: float = 100) -> float:
    return round(max(low, min(high, float(value))), 4)


def _json_dump(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _json_load(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _component_total(component: dict[str, Any] | None, *keys: str) -> float | None:
    component = component or {}
    for key in keys:
        value = _number(component.get(key))
        if value is not None:
            return _clip(value)
    return None


def _quality_score(component: dict[str, Any] | None) -> float | None:
    component = component or {}
    quality = component.get("quality_status")
    source_quality = component.get("source_quality") or {}
    if quality is None:
        quality = source_quality.get("quality_status")
    normalized = str(quality or "").strip().lower()
    if normalized in {"passed", "succeeded", "resolved"}:
        return 100.0
    if normalized in {"partial", "degraded", "warning"}:
        return 70.0
    if normalized in {"failed", "blocked"}:
        return 0.0
    coverage = _number(source_quality.get("coverage_pct"))
    return _clip(coverage) if coverage is not None else None


def _evidence(source_id: str, source_field: str, component: dict[str, Any] | None) -> list[dict[str, Any]]:
    component = component or {}
    quality = component.get("quality_status") or (component.get("source_quality") or {}).get("quality_status") or "unknown"
    return [{
        "evidence_type": "score_component",
        "source_id": source_id,
        "source_label": source_id,
        "latest_date": component.get("as_of") or component.get("snapshot_date") or component.get("trade_date"),
        "is_fallback": False,
        "detail": {
            "ok": quality not in {"failed", "blocked"},
            "quality_status": quality,
            "source_field": source_field,
        },
    }]


def _alpha_factor(alpha_score: dict[str, Any], factor_id: str) -> dict[str, Any] | None:
    return next(
        (factor for factor in alpha_score.get("factors") or [] if str(factor.get("factor_id")) == factor_id),
        None,
    )


def _individual_boundary_signal(
    alpha_score: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    cells = list(alpha_score.get("boundary_cells") or (alpha_score.get("source_quality") or {}).get("boundary_cells") or [])
    return {
        "score_type": "trade_signal",
        "score_name": "交易可执行性评分",
        "score_version": TRADE_SIGNAL_SCORE_VERSION,
        "score_schema_version": "score_v2_protocol_v1",
        "as_of": alpha_score.get("as_of"),
        "total_score": None,
        "rating": None,
        "formula": None,
        "methodology": "个股财务字段命中已确认边界，本次不生成动作信号。",
        "weights": {},
        "factors": [],
        "quality_status": "individual_boundary",
        "source_quality": {
            "quality_status": "individual_boundary",
            "input_status": "individual_boundary",
            "boundary_cells": cells,
        },
        "missing_items": [],
        "disclaimer": "个股边界不代表交易结论；新数据源接入后按报告期和字段重新核验。",
        "input_status": "individual_boundary",
        "boundary_cells": cells,
        "action_label": "excluded",
        "action_reason": "个股财务字段命中已确认边界，暂不生成动作信号。",
        "action_rules": [],
        "proxy_factor_ids": [],
        "linkage": {"status": "not_applicable"},
        "context": context,
    }


def derive_crowding_control_context(profile: dict[str, Any] | None) -> dict[str, Any]:
    """Derive a reproducible crowding-control score from the bounded daily profile.

    A high one-day return combined with an unusual amount expansion is treated
    as crowded. The result is a research factor, not an execution constraint.
    """
    profile = profile or {}
    daily = profile.get("daily_summary") or {}
    rows = [row for row in daily.get("recent_rows") or [] if isinstance(row, dict)]
    latest = rows[0] if rows else {}
    latest_pct = _number(latest.get("pct_change"))
    latest_amount = _number(latest.get("amount"))
    prior_amounts = [
        value
        for value in (_number(row.get("amount")) for row in rows[1:21])
        if value is not None and value > 0
    ]
    baseline_amount = sum(prior_amounts) / len(prior_amounts) if prior_amounts else None
    amount_ratio = (
        latest_amount / baseline_amount
        if latest_amount is not None and baseline_amount
        else None
    )
    if latest_pct is None and amount_ratio is None:
        return {}

    return_pressure = (
        min(45.0, max(0.0, (latest_pct - 3.0) / 6.0 * 45.0))
        if latest_pct is not None
        else 0.0
    )
    volume_pressure = (
        min(45.0, max(0.0, (amount_ratio - 1.2) / 1.8 * 45.0))
        if amount_ratio is not None
        else 0.0
    )
    score = _clip(100.0 - return_pressure - volume_pressure)
    return {
        "crowding_control_score": score,
        "crowding_control_raw": {
            "latest_pct_change": latest_pct,
            "latest_amount": latest_amount,
            "baseline_amount_20d": round(baseline_amount, 4) if baseline_amount is not None else None,
            "amount_ratio_20d": round(amount_ratio, 4) if amount_ratio is not None else None,
            "return_pressure": round(return_pressure, 4),
            "volume_pressure": round(volume_pressure, 4),
            "sample_size": len(prior_amounts),
        },
        "crowding_control_rule_version": CROWDING_CONTROL_SCORE_VERSION,
        "crowding_control_source_field": "stock_daily_v2.pct_change/amount",
    }


def _stage_score(theme_stage: dict[str, Any] | None) -> tuple[float | None, bool]:
    value = _component_total(theme_stage, "stage_score", "total_score")
    if value is not None:
        return value, False
    label = str((theme_stage or {}).get("stage_label") or "").strip()
    for key, score in _STAGE_LABEL_SCORES.items():
        if key and key in label:
            return score, True
    return None, False


def _action_for_score(
    total_score: float,
    *,
    timing_score: float | None,
    data_confidence: float | None,
) -> tuple[str, str, list[dict[str, Any]]]:
    timing = timing_score if timing_score is not None else 50.0
    confidence = data_confidence if data_confidence is not None else 0.0
    rules = [
        {
            "rule_id": "avoid_weak_timing",
            "label": "弱阶段且综合分不足时回避",
            "threshold": "timing < 35 and total < 65",
            "observed": {"timing": timing, "total": total_score},
            "status": "hit" if timing < 35 and total_score < 65 else "miss",
        },
        {
            "rule_id": "candidate_threshold",
            "label": "高分且数据可用时进入候选",
            "threshold": "total >= 75 and timing >= 65 and confidence >= 70",
            "observed": {"total": total_score, "timing": timing, "confidence": confidence},
            "status": "hit" if total_score >= 75 and timing >= 65 and confidence >= 70 else "miss",
        },
        {
            "rule_id": "research_threshold",
            "label": "综合分达到研究门槛",
            "threshold": "total >= 65",
            "observed": {"total": total_score},
            "status": "hit" if total_score >= 65 else "miss",
        },
    ]
    if rules[0]["status"] == "hit":
        return "avoid", "阶段偏弱且综合分未达到研究门槛", rules
    if rules[1]["status"] == "hit":
        return "candidate", "综合分、时点和数据置信度同时达到候选门槛", rules
    if rules[2]["status"] == "hit":
        return "research", "综合分达到研究门槛，但仍需补充执行层证据", rules
    if total_score >= 55:
        return "track", "综合分进入跟踪区间", rules
    return "observe", "当前仅保留观察，不形成候选结论", rules


def compute_trade_signal_score(
    *,
    alpha_score: dict[str, Any] | None = None,
    market_environment: dict[str, Any] | None = None,
    theme_stage: dict[str, Any] | None = None,
    chain_opportunity: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Combine existing explainable scores into a research-only action label."""
    alpha_score = alpha_score or {}
    market_environment = market_environment or {}
    theme_stage = theme_stage or {}
    chain_opportunity = chain_opportunity or {}
    context = context or {}

    if str(alpha_score.get("input_status") or (alpha_score.get("source_quality") or {}).get("input_status") or "") == "individual_boundary":
        return _individual_boundary_signal(alpha_score, context)

    market_score = _component_total(market_environment, "total_score")
    timing_score, timing_proxy = _stage_score(theme_stage)
    alpha_liquidity = _alpha_factor(alpha_score, "capital_behavior")
    liquidity_score = _number(context.get("liquidity_score"))
    liquidity_proxy = False
    if liquidity_score is None and alpha_liquidity:
        liquidity_score = _number(alpha_liquidity.get("score"))
        liquidity_proxy = liquidity_score is not None
    crowding_score = _number(context.get("crowding_control_score"))
    crowding_raw = context.get("crowding_control_raw") or context.get("crowding_control_score")
    crowding_source_field = str(
        context.get("crowding_control_source_field") or "context.crowding_control_score"
    )
    alpha_total = _component_total(alpha_score, "total_score")
    chain_total = _component_total(chain_opportunity, "total_score")
    risk_reward_score = _number(context.get("risk_reward_score"))
    risk_reward_proxy = False
    if risk_reward_score is None and alpha_total is not None:
        risk_reward_score = (alpha_total + chain_total) / 2 if chain_total is not None else alpha_total
        risk_reward_proxy = True

    confidence_inputs = [
        _quality_score(alpha_score),
        _quality_score(market_environment),
        _quality_score(theme_stage),
        _quality_score(chain_opportunity),
    ]
    confidence_inputs = [value for value in confidence_inputs if value is not None]
    data_confidence = round(sum(confidence_inputs) / len(confidence_inputs), 4) if confidence_inputs else None

    specs = [
        ("market_adjustment", "市场环境调整", market_environment.get("total_score"), market_score if market_score is not None else 50.0, "市场环境评分直接作为交易环境调整项", "market_environment_snapshot_v2.total_score", market_score is None, _evidence("market_environment_snapshot_v2", "total_score", market_environment)),
        ("timing", "题材时点", {"stage_label": theme_stage.get("stage_label"), "stage_score": theme_stage.get("stage_score")}, timing_score or 50.0, "优先使用题材阶段分；只有阶段标签时使用标签映射", "theme_stage_snapshot_v2.stage_score", timing_score is None, _evidence("theme_stage_snapshot_v2", "stage_score", theme_stage)),
        ("liquidity", "流动性", {"alpha_factor": alpha_liquidity}, liquidity_score or 50.0, "优先使用显式流动性分，否则使用 Alpha 资金行为分作为代理", "stock_score_snapshot_v2.factors.capital_behavior", liquidity_score is None, _evidence("stock_score_snapshot_v2", "capital_behavior", alpha_score)),
        ("crowding_control", "拥挤度控制", crowding_raw, crowding_score or 50.0, "拥挤度控制分 = 100 - 单日涨幅压力 - 成交额扩张压力；涨幅和成交额相对近 20 日基线越极端，控制分越低", crowding_source_field, crowding_score is None, _evidence("stock_daily_v2", crowding_source_field, {"as_of": alpha_score.get("as_of"), "quality_status": "passed"})),
        ("risk_reward", "风险收益比", {"alpha_score": alpha_total, "chain_opportunity": chain_total}, risk_reward_score or 50.0, "优先使用显式风险收益分，否则用 Alpha 与产业链机会分的可追溯代理", "context.risk_reward_score / stock_alpha / chain_opportunity", risk_reward_score is None, _evidence("derived_score", "risk_reward_score", {"as_of": alpha_score.get("as_of"), "quality_status": "partial" if risk_reward_proxy else "passed"})),
        ("data_confidence", "数据置信度", {"component_scores": confidence_inputs}, data_confidence or 0.0, "对参与计算的组件质量状态取均值；没有质量证据时不伪造置信度", "component.quality_status", data_confidence is None, _evidence("score_protocol", "quality_status", {"as_of": alpha_score.get("as_of"), "quality_status": "partial" if data_confidence is not None else "failed"})),
    ]
    factors = [
        ScoreFactor(
            factor_id=factor_id,
            label=label,
            raw_value=raw_value,
            score=_clip(score),
            weight=TRADE_SIGNAL_WEIGHTS[factor_id],
            rule=rule,
            evidence=evidence,
            source_field=source_field,
            direction="positive",
            missing=missing,
            source_refs=[str(row.get("source_id")) for row in evidence if row.get("source_id")],
        )
        for factor_id, label, raw_value, score, rule, source_field, missing, evidence in specs
    ]
    result = build_score_result(
        score_type="trade_signal",
        score_name="交易可执行性评分",
        score_version=TRADE_SIGNAL_SCORE_VERSION,
        factors=factors,
        weights=TRADE_SIGNAL_WEIGHTS,
        formula="market_adjustment*0.20 + timing*0.20 + liquidity*0.15 + crowding_control*0.15 + risk_reward*0.15 + data_confidence*0.15",
        methodology="将市场环境、题材时点、流动性、拥挤度、风险收益和数据置信度统一到 0-100；缺失因子保留中性占位但明确标记，结果只用于研究分层。",
        disclaimer="这是研究工作台的可执行性提示，不是买卖指令，也不代表已完成交易约束、滑点或订单验证。",
        as_of=alpha_score.get("as_of") or market_environment.get("as_of") or theme_stage.get("as_of"),
    )
    proxy_factor_ids = []
    if timing_proxy:
        proxy_factor_ids.append("timing")
    if liquidity_proxy:
        proxy_factor_ids.append("liquidity")
    if risk_reward_proxy:
        proxy_factor_ids.append("risk_reward")
    # A deterministic proxy remains visible in source_quality, but it is not
    # a missing input. Only unavailable factors make the signal partial.
    quality_status = "partial" if result["missing_items"] else "passed"
    action_label, action_reason, rules = _action_for_score(
        float(result["total_score"]),
        timing_score=timing_score,
        data_confidence=data_confidence,
    )
    theme_score_version = str(
        theme_stage.get("score_version")
        or context.get("theme_score_version")
        or ""
    ).strip()
    theme_stage_version = str(theme_stage.get("stage_version") or "").strip()
    linkage_status = "aligned" if theme_score_version == THEME_MAINLINE_DYNAMIC_SCORE_VERSION else "missing"
    if linkage_status != "aligned":
        result["missing_items"] = list(dict.fromkeys([*(result.get("missing_items") or []), "theme_score_version"]))
        quality_status = "partial"
    result.update(
        {
            "quality_status": quality_status,
            "source_quality": {
                **(result.get("source_quality") or {}),
                "quality_status": quality_status,
                "proxy_factor_ids": proxy_factor_ids,
                "theme_score_version": theme_score_version or None,
                "theme_stage_version": theme_stage_version or None,
                "linkage_status": linkage_status,
            },
            "action_label": action_label,
            "action_reason": action_reason,
            "action_rules": rules,
            "proxy_factor_ids": proxy_factor_ids,
            "linkage": {
                "theme_score_version": theme_score_version or None,
                "theme_stage_version": theme_stage_version or None,
                "required_theme_score_version": THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
                "status": linkage_status,
            },
            "context": context,
        }
    )
    text_adjustments = {}
    for component_name, component in (
        ("alpha", alpha_score),
        ("chain_opportunity", chain_opportunity),
    ):
        adjustment = component.get("text_adjustment")
        if isinstance(adjustment, dict):
            text_adjustments[component_name] = adjustment
    if text_adjustments:
        result["text_adjustments"] = text_adjustments
        result["source_quality"]["text_adjustments"] = text_adjustments
    return result


def _snapshot_date(as_of: str | None) -> str:
    observed = datetime.fromisoformat(str(as_of or "").replace("Z", "+00:00"))
    if observed.tzinfo is None:
        raise ValueError("signal as_of requires an explicit timezone")
    return observed.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()


def _snapshot_id(stock_code: str, score: dict[str, Any], snapshot_date: str, scope_id: str | None) -> str:
    parts = [
        stock_code,
        str(score.get("context", {}).get("domain_id") or "none"),
        str(score.get("context", {}).get("theme_id") or "none"),
        str(score.get("context", {}).get("chain_node_id") or "none"),
        TRADE_SIGNAL_SCORE_VERSION,
        snapshot_date,
        str(scope_id or QDC_NATIVE_UNIVERSE_SNAPSHOT_ID),
    ]
    return "trade_signal:" + ":".join(parts)


def persist_trade_signal_snapshot(
    stock_code: str,
    score: dict[str, Any],
    *,
    stock_name: str | None = None,
    domain_id: str | None = None,
    theme_id: str | None = None,
    chain_node_id: str | None = None,
    universe_snapshot_id: str | None = None,
) -> dict[str, Any]:
    normalized_code = str(stock_code or "").strip()
    if not normalized_code:
        raise ValueError("stock_code is required")
    if not isinstance(score, dict) or score.get("total_score") is None:
        raise ValueError("trade signal must contain total_score")
    evaluation_context = score.get("evaluation_context")
    if evaluation_context and evaluation_context["trade_date"] != _snapshot_date(score.get("as_of")):
        raise ValueError("daily_signal_snapshot_requires_same_observation_trade_date")
    init_db()
    scope = resolve_domain_universe_scope(universe_snapshot_id)
    scope_id = scope.get("universe_snapshot_id") or QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
    snapshot_date = evaluation_context["trade_date"] if evaluation_context else _snapshot_date(score.get("as_of"))
    snapshot_id = _snapshot_id(normalized_code, {**score, "context": {**(score.get("context") or {}), "domain_id": domain_id or (score.get("context") or {}).get("domain_id"), "theme_id": theme_id or (score.get("context") or {}).get("theme_id"), "chain_node_id": chain_node_id or (score.get("context") or {}).get("chain_node_id")}}, snapshot_date, scope_id)
    context = score.get("context") or {}
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO trade_signal_snapshot_v2
            (snapshot_id, stock_code, stock_name, domain_id, theme_id, chain_node_id,
             score_type, score_version, score_schema_version, universe_snapshot_id,
             scope_status, snapshot_date, as_of, total_score, action_label,
             score_json, source_quality_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_id) DO UPDATE SET
                stock_name=excluded.stock_name,
                domain_id=excluded.domain_id,
                theme_id=excluded.theme_id,
                chain_node_id=excluded.chain_node_id,
                score_schema_version=excluded.score_schema_version,
                universe_snapshot_id=excluded.universe_snapshot_id,
                scope_status=excluded.scope_status,
                as_of=excluded.as_of,
                total_score=excluded.total_score,
                action_label=excluded.action_label,
                score_json=excluded.score_json,
                source_quality_json=excluded.source_quality_json,
                updated_at=excluded.updated_at
            """,
            (
                snapshot_id,
                normalized_code,
                stock_name,
                domain_id or context.get("domain_id"),
                theme_id or context.get("theme_id"),
                chain_node_id or context.get("chain_node_id"),
                "trade_signal",
                TRADE_SIGNAL_SCORE_VERSION,
                str(score.get("score_schema_version") or "score_v2_protocol_v1"),
                scope_id,
                scope.get("status") or QDC_NATIVE_SCOPE_STATUS,
                snapshot_date,
                str(score.get("as_of") or f"{snapshot_date}T00:00:00+08:00"),
                float(score.get("total_score") or 0),
                str(score.get("action_label") or "observe"),
                _json_dump(score),
                _json_dump(score.get("source_quality") or {}),
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM trade_signal_snapshot_v2 WHERE snapshot_id=?", (snapshot_id,)).fetchone()
    finally:
        conn.close()
    result = dict(row)
    result["score"] = _json_load(result.pop("score_json", "{}"), {})
    result["source_quality"] = _json_load(result.pop("source_quality_json", "{}"), {})
    result["universe_scope"] = scope
    return result


def list_trade_signal_snapshots(
    stock_code: str,
    *,
    limit: int = 90,
    as_of: str | None = None,
    domain_id: str | None = None,
    theme_id: str | None = None,
    universe_snapshot_id: str | None = None,
) -> dict[str, Any]:
    scope = resolve_domain_universe_scope(universe_snapshot_id)
    clauses = ["stock_code=?"]
    params: list[Any] = [str(stock_code).strip()]
    if domain_id:
        clauses.append("domain_id=?")
        params.append(domain_id)
    if theme_id:
        clauses.append("theme_id=?")
        params.append(theme_id)
    if scope.get("universe_snapshot_id"):
        clauses.append("universe_snapshot_id=?")
        params.append(scope["universe_snapshot_id"])
    else:
        clauses.append("universe_snapshot_id IS NULL")
    if as_of:
        clauses.append("julianday(as_of)<=julianday(?)")
        params.append(as_of)
    params.append(max(1, min(int(limit), 3650)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM trade_signal_snapshot_v2 WHERE {' AND '.join(clauses)} ORDER BY snapshot_date DESC LIMIT ?",
            params,
        ).fetchall()
    finally:
        conn.close()
    snapshots = []
    for row in rows:
        item = dict(row)
        item["score"] = _json_load(item.pop("score_json", "{}"), {})
        item["source_quality"] = _json_load(item.pop("source_quality_json", "{}"), {})
        snapshots.append(item)
    snapshots.reverse()
    return {
        "stock_code": str(stock_code).strip(),
        "domain_id": domain_id,
        "theme_id": theme_id,
        "score_version": TRADE_SIGNAL_SCORE_VERSION,
        "universe_snapshot_id": scope.get("universe_snapshot_id"),
        "scope_status": scope.get("status"),
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
    }


def get_trade_signal_snapshot_quality() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT snapshot_date) AS date_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   COUNT(DISTINCT domain_id) AS domain_count,
                   MIN(snapshot_date) AS min_snapshot_date,
                   MAX(snapshot_date) AS max_snapshot_date,
                   MAX(updated_at) AS latest_updated_at,
                   SUM(CASE WHEN action_label='candidate' THEN 1 ELSE 0 END) AS candidate_count
            FROM trade_signal_snapshot_v2
            """
        ).fetchone()
    finally:
        conn.close()
    return dict(row)


__all__ = [
    "CROWDING_CONTROL_SCORE_VERSION",
    "TRADE_SIGNAL_SCORE_VERSION",
    "TRADE_SIGNAL_WEIGHTS",
    "compute_trade_signal_score",
    "derive_crowding_control_context",
    "get_trade_signal_snapshot_quality",
    "list_trade_signal_snapshots",
    "persist_trade_signal_snapshot",
]
