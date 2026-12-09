"""Read-only conclusion direction robustness derived from saved returns."""

from __future__ import annotations

from typing import Any

from app.research.cost_sensitivity import build_cost_sensitivity


RESEARCH_CONCLUSION_ROBUSTNESS_VERSION = "research_conclusion_robustness_rule_v1"
EPSILON = 1e-9


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _round(value: float | None, digits: int = 6) -> float | None:
    return round(value, digits) if value is not None else None


def _direction(value: Any) -> str:
    number = _number(value)
    if number is None:
        return "not_available"
    if number > EPSILON:
        return "positive"
    if number < -EPSILON:
        return "negative"
    return "neutral"


def _direction_label(value: str) -> str:
    return {
        "positive": "正向",
        "negative": "负向",
        "neutral": "中性",
        "not_available": "不可用",
    }.get(value, value)


def build_conclusion_robustness(
    *,
    gross_excess_return_pct: Any,
    cost_sensitivity: dict[str, Any] | None,
) -> dict[str, Any]:
    """Judge whether the gross excess-return direction survives all cost scenarios."""
    gross = _number(gross_excess_return_pct)
    sensitivity = cost_sensitivity if isinstance(cost_sensitivity, dict) else {}
    scenarios = sensitivity.get("scenarios") if isinstance(sensitivity.get("scenarios"), list) else []
    gross_direction = _direction(gross)
    scenario_rows: list[dict[str, Any]] = []
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            continue
        net_excess = _number(scenario.get("net_excess_return_pct"))
        net_direction = _direction(net_excess)
        scenario_rows.append({
            "scenario_id": scenario.get("scenario_id"),
            "slippage_bps_per_side": _round(_number(scenario.get("slippage_bps_per_side")), 3),
            "total_cost_bps": _round(_number(scenario.get("total_cost_bps")), 3),
            "net_excess_return_pct": _round(net_excess),
            "direction": net_direction,
            "direction_label": _direction_label(net_direction),
            "same_as_gross": (
                gross_direction != "not_available"
                and gross_direction != "neutral"
                and net_direction == gross_direction
            ),
        })

    scenario_count = len(scenario_rows)
    comparable_scenario_count = sum(
        1 for row in scenario_rows
        if row["direction"] in {"positive", "negative", "neutral"}
    )
    same_direction_count = sum(1 for row in scenario_rows if row["same_as_gross"])
    positive_count = sum(1 for row in scenario_rows if row["direction"] == "positive")
    negative_count = sum(1 for row in scenario_rows if row["direction"] == "negative")
    neutral_count = sum(1 for row in scenario_rows if row["direction"] == "neutral")
    if gross is None or scenario_count == 0 or comparable_scenario_count < scenario_count:
        status = "insufficient_data"
        label = "成本稳健性暂不可判定"
        reason = "缺少可比毛超额收益或净超额成本场景，暂不能判断方向是否稳健。"
        survives_costs: bool | None = None
    elif gross_direction == "neutral":
        status = "neutral"
        label = "毛超额接近持平"
        reason = f"毛超额接近持平，{scenario_count} 个成本场景不用于形成正负方向结论。"
        survives_costs = None
    elif same_direction_count == scenario_count:
        status = f"robust_{gross_direction}"
        label = f"成本后仍为{_direction_label(gross_direction)}"
        reason = f"毛超额为{_direction_label(gross_direction)}，{same_direction_count}/{scenario_count} 个成本场景仍保持同方向。"
        survives_costs = True
    else:
        status = "cost_sensitive"
        label = "对交易摩擦敏感"
        reason = f"毛超额为{_direction_label(gross_direction)}，仅 {same_direction_count}/{scenario_count} 个成本场景保持同方向，结论受交易摩擦影响。"
        survives_costs = False

    return {
        "version": RESEARCH_CONCLUSION_ROBUSTNESS_VERSION,
        "read_only": True,
        "status": status,
        "label": label,
        "reason": reason,
        "gross_excess_return_pct": _round(gross),
        "gross_direction": gross_direction,
        "gross_direction_label": _direction_label(gross_direction),
        "scenario_count": scenario_count,
        "same_direction_count": same_direction_count,
        "comparable_scenario_count": comparable_scenario_count,
        "same_direction_rate_pct": round(same_direction_count / scenario_count * 100, 4) if scenario_count and comparable_scenario_count == scenario_count else None,
        "positive_scenario_count": positive_count,
        "negative_scenario_count": negative_count,
        "neutral_scenario_count": neutral_count,
        "survives_costs": survives_costs,
        "policy": sensitivity.get("policy") or {},
        "formula": sensitivity.get("formula") or {},
        "scenarios": scenario_rows,
    }


def build_conclusion_robustness_summary(horizons: list[dict[str, Any]]) -> dict[str, Any]:
    """Build the event-level robustness summary for standard settlement horizons."""
    horizon_map: dict[str, dict[str, Any]] = {}
    available_count = 0
    settled_count = 0
    robust_count = 0
    sensitive_count = 0
    first_policy: dict[str, Any] = {}
    first_formula: dict[str, Any] = {}

    for row in horizons:
        if not isinstance(row, dict) or row.get("horizon_days") is None:
            continue
        horizon_days = int(row["horizon_days"])
        status = str(row.get("status") or "missing")
        if status == "settled":
            settled_count += 1
        if status != "settled":
            result = build_conclusion_robustness(
                gross_excess_return_pct=None,
                cost_sensitivity=None,
            )
            result.update({
                "horizon_days": horizon_days,
                "settlement_status": status,
                "settlement_date": row.get("settlement_date"),
                "reason": f"T+{horizon_days} 尚未完成可比结算，暂不判断成本后的方向稳健性。",
            })
        else:
            result = build_conclusion_robustness(
                gross_excess_return_pct=row.get("excess_return_pct"),
                cost_sensitivity=row.get("cost_sensitivity"),
            )
            result.update({
                "horizon_days": horizon_days,
                "settlement_status": status,
                "settlement_date": row.get("settlement_date"),
            })
        if result["status"] != "insufficient_data":
            available_count += 1
            first_policy = first_policy or result.get("policy") or {}
            first_formula = first_formula or result.get("formula") or {}
        if str(result["status"]).startswith("robust_"):
            robust_count += 1
        if result["status"] == "cost_sensitive":
            sensitive_count += 1
        horizon_map[str(horizon_days)] = result

    total_horizons = len(horizon_map)
    if available_count == 0:
        status = "insufficient_data"
        reason = "暂无已结算且具备成本场景的标准周期。"
    elif available_count < total_horizons:
        status = "partial"
        reason = f"已覆盖 {available_count}/{total_horizons} 个标准周期，未结算周期不参与方向判断。"
    else:
        status = "complete"
        reason = f"已覆盖全部 {total_horizons} 个标准周期，逐一检查成本场景下的方向是否保持。"

    return {
        "version": RESEARCH_CONCLUSION_ROBUSTNESS_VERSION,
        "read_only": True,
        "status": status,
        "label": {
            "complete": "全部周期已判定",
            "partial": "部分周期已判定",
            "insufficient_data": "暂无足够数据",
        }[status],
        "reason": reason,
        "horizons": horizon_map,
        "settled_horizon_count": settled_count,
        "available_horizon_count": available_count,
        "robust_horizon_count": robust_count,
        "sensitive_horizon_count": sensitive_count,
        "policy": first_policy,
        "formula": first_formula,
        "quality_policy": "只判断已保存毛超额收益在固定成本/滑点场景下是否保持方向，不代表统计显著性，不改变原始收益、结论可用性或交易建议。",
    }


def build_conclusion_robustness_aggregate(items: list[dict[str, Any]], horizon: int) -> dict[str, Any]:
    """Aggregate event-level direction robustness for one stability horizon."""
    eligible: list[dict[str, Any]] = []
    for item in items:
        outcome = (item.get("horizons") or {}).get(str(horizon))
        if not isinstance(outcome, dict) or outcome.get("status") != "settled":
            continue
        gross = _number(outcome.get("excess_return_pct"))
        if gross is None:
            continue
        sensitivity = outcome.get("cost_sensitivity")
        if not isinstance(sensitivity, dict):
            sensitivity = build_cost_sensitivity(
                gross_return_pct=outcome.get("basket_return_pct"),
                benchmark_return_pct=outcome.get("benchmark_return_pct"),
            )
        result = build_conclusion_robustness(
            gross_excess_return_pct=gross,
            cost_sensitivity=sensitivity,
        )
        eligible.append(result)

    available = [row for row in eligible if row["status"] != "insufficient_data"]
    robust = [row for row in available if str(row["status"]).startswith("robust_")]
    sensitive = [row for row in available if row["status"] == "cost_sensitive"]
    neutral = [row for row in available if row["status"] == "neutral"]
    scenario_map: dict[str, dict[str, Any]] = {}
    for row in available:
        for scenario in row.get("scenarios") or []:
            key = str(scenario.get("scenario_id") or "")
            if not key:
                continue
            bucket = scenario_map.setdefault(key, {
                "scenario_id": scenario.get("scenario_id"),
                "slippage_bps_per_side": scenario.get("slippage_bps_per_side"),
                "total_cost_bps": scenario.get("total_cost_bps"),
                "positive_net_excess_event_count": 0,
                "negative_net_excess_event_count": 0,
                "neutral_net_excess_event_count": 0,
                "unavailable_net_excess_event_count": 0,
                "comparable_event_count": 0,
                "event_count": 0,
            })
            bucket["event_count"] += 1
            direction = str(scenario.get("direction") or "")
            if direction in {"positive", "negative", "neutral"}:
                bucket["comparable_event_count"] += 1
                bucket[f"{direction}_net_excess_event_count"] += 1
            else:
                bucket["unavailable_net_excess_event_count"] += 1
    for bucket in scenario_map.values():
        count = int(bucket["comparable_event_count"] or 0)
        bucket["positive_net_excess_rate_pct"] = round(bucket["positive_net_excess_event_count"] / count * 100, 4) if count else None
        bucket["negative_net_excess_rate_pct"] = round(bucket["negative_net_excess_event_count"] / count * 100, 4) if count else None

    if not available:
        status = "insufficient_data"
        reason = f"T+{horizon} 暂无同时具备毛超额和成本场景的已结算事件。"
    elif len(available) < len(eligible):
        status = "partial"
        reason = f"T+{horizon} 有 {len(available)}/{len(eligible)} 个已结算事件完成成本方向判定。"
    else:
        status = "available"
        reason = f"T+{horizon} 已对 {len(available)} 个已结算事件完成成本方向判定。"

    return {
        "version": RESEARCH_CONCLUSION_ROBUSTNESS_VERSION,
        "read_only": True,
        "status": status,
        "label": "可用" if status == "available" else "部分可用" if status == "partial" else "暂无数据",
        "reason": reason,
        "horizon_days": horizon,
        "event_count": len(items),
        "settled_event_count": len(eligible),
        "available_event_count": len(available),
        "robust_event_count": len(robust),
        "sensitive_event_count": len(sensitive),
        "neutral_event_count": len(neutral),
        "robust_rate_pct": round(len(robust) / len(available) * 100, 4) if available else None,
        "cost_sensitive_rate_pct": round(len(sensitive) / len(available) * 100, 4) if available else None,
        "scenarios": list(scenario_map.values()),
        "quality_policy": "只统计方向在固定成本/滑点场景下保持的事件占比，不替代稳定性样本门槛、收益统计或显著性检验。",
    }


__all__ = [
    "RESEARCH_CONCLUSION_ROBUSTNESS_VERSION",
    "build_conclusion_robustness",
    "build_conclusion_robustness_summary",
    "build_conclusion_robustness_aggregate",
]
