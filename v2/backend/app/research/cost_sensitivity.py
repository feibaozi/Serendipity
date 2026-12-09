"""Read-only cost and slippage sensitivity for saved research returns."""

from __future__ import annotations

from statistics import median
from typing import Any


RESEARCH_COST_SENSITIVITY_VERSION = "research_cost_sensitivity_rule_v1"

# This is an explicit research assumption, not a statement of the latest fee schedule.
DEFAULT_COST_POLICY: dict[str, Any] = {
    "commission_bps_per_side": 3.0,
    "stamp_duty_bps_sell": 5.0,
    "transfer_fee_bps_per_side": 0.1,
    "slippage_scenarios_bps_per_side": [0.0, 5.0, 10.0],
    "turnover_model": "one_buy_one_sell",
    "pricing_mode": "saved_raw_price_return",
}


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _round(value: float | None, digits: int = 6) -> float | None:
    return round(value, digits) if value is not None else None


def _policy(policy: dict[str, Any] | None = None) -> dict[str, Any]:
    source = policy or DEFAULT_COST_POLICY
    scenarios = source.get("slippage_scenarios_bps_per_side") or []
    return {
        "commission_bps_per_side": float(source.get("commission_bps_per_side") or 0),
        "stamp_duty_bps_sell": float(source.get("stamp_duty_bps_sell") or 0),
        "transfer_fee_bps_per_side": float(source.get("transfer_fee_bps_per_side") or 0),
        "slippage_scenarios_bps_per_side": [float(value) for value in scenarios],
        "turnover_model": str(source.get("turnover_model") or "one_buy_one_sell"),
        "pricing_mode": str(source.get("pricing_mode") or "saved_raw_price_return"),
    }


def _scenario_id(slippage_bps_per_side: float) -> str:
    normalized = f"{slippage_bps_per_side:g}".replace(".", "_")
    return f"slippage_{normalized}bps"


def _cost_components(policy: dict[str, Any], slippage_bps_per_side: float) -> dict[str, float]:
    commission = 2 * policy["commission_bps_per_side"]
    transfer = 2 * policy["transfer_fee_bps_per_side"]
    stamp_duty = policy["stamp_duty_bps_sell"]
    slippage = 2 * slippage_bps_per_side
    total = commission + transfer + stamp_duty + slippage
    return {
        "commission_bps": commission,
        "stamp_duty_bps": stamp_duty,
        "transfer_fee_bps": transfer,
        "slippage_bps": slippage,
        "total_cost_bps": total,
        "total_cost_pct": total / 100,
    }


def build_cost_sensitivity(
    *,
    gross_return_pct: Any,
    benchmark_return_pct: Any,
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Calculate net-return scenarios without changing saved return facts."""
    gross = _number(gross_return_pct)
    benchmark = _number(benchmark_return_pct)
    resolved_policy = _policy(policy)
    scenarios = []
    for raw_slippage in resolved_policy["slippage_scenarios_bps_per_side"]:
        slippage = float(raw_slippage)
        components = _cost_components(resolved_policy, slippage)
        net_return = _round(gross - components["total_cost_pct"]) if gross is not None else None
        net_excess = (
            _round(net_return - benchmark)
            if net_return is not None and benchmark is not None
            else None
        )
        scenarios.append({
            "scenario_id": _scenario_id(slippage),
            "slippage_bps_per_side": slippage,
            **{key: _round(value, 6) for key, value in components.items()},
            "net_return_pct": net_return,
            "net_excess_return_pct": net_excess,
            "delta_from_gross_pct": _round(-components["total_cost_pct"]),
        })

    return {
        "version": RESEARCH_COST_SENSITIVITY_VERSION,
        "read_only": True,
        "status": "available" if gross is not None else "insufficient_data",
        "reason": "基于已保存毛收益事实派生成本敏感性。" if gross is not None else "缺少已保存的篮子毛收益，无法派生成本敏感性。",
        "gross_return_pct": _round(gross),
        "benchmark_return_pct": _round(benchmark),
        "policy": resolved_policy,
        "formula": {
            "text": "净收益 = 毛收益 - (双边佣金 + 卖出印花税 + 双边过户费 + 双边滑点)",
            "round_trip": True,
            "benchmark_unchanged": True,
            "source": "research_basket_return_v2",
        },
        "scenarios": scenarios,
    }


def _average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 6) if values else None


def build_cost_sensitivity_summary(
    rows: list[dict[str, Any]],
    *,
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate the same cost scenarios across settled event outcomes."""
    resolved_policy = _policy(policy)
    eligible = [
        row for row in rows
        if str(row.get("status") or "") == "settled"
        and _number(row.get("basket_return_pct")) is not None
    ]
    benchmark_available = [row for row in eligible if _number(row.get("benchmark_return_pct")) is not None]
    scenarios = []
    for slippage in resolved_policy["slippage_scenarios_bps_per_side"]:
        sample = [
            build_cost_sensitivity(
                gross_return_pct=row.get("basket_return_pct"),
                benchmark_return_pct=row.get("benchmark_return_pct"),
                policy={**resolved_policy, "slippage_scenarios_bps_per_side": [slippage]},
            )["scenarios"][0]
            for row in eligible
        ]
        net_returns = [float(row["net_return_pct"]) for row in sample if row.get("net_return_pct") is not None]
        net_excess = [float(row["net_excess_return_pct"]) for row in sample if row.get("net_excess_return_pct") is not None]
        scenarios.append({
            "scenario_id": _scenario_id(float(slippage)),
            "slippage_bps_per_side": float(slippage),
            "total_cost_bps": sample[0]["total_cost_bps"] if sample else _cost_components(resolved_policy, float(slippage))["total_cost_bps"],
            "round_trip_cost_pct": sample[0]["total_cost_pct"] if sample else _cost_components(resolved_policy, float(slippage))["total_cost_pct"],
            "average_net_return_pct": _average(net_returns),
            "median_net_return_pct": round(median(net_returns), 6) if net_returns else None,
            "average_net_excess_return_pct": _average(net_excess),
            "median_net_excess_return_pct": round(median(net_excess), 6) if net_excess else None,
            "outperformed_event_count": sum(value > 0 for value in net_excess),
            "benchmark_win_rate_pct": round(sum(value > 0 for value in net_excess) / len(net_excess) * 100, 4) if net_excess else None,
        })

    eligible_count = len(eligible)
    return {
        "version": RESEARCH_COST_SENSITIVITY_VERSION,
        "read_only": True,
        "status": "available" if eligible_count else "insufficient_data",
        "reason": "按已结算事件聚合成本敏感性。" if eligible_count else "当前周期没有可用于成本敏感性分析的已结算事件。",
        "event_count": len(rows),
        "settled_event_count": eligible_count,
        "benchmark_compared_event_count": len(benchmark_available),
        "benchmark_coverage_pct": round(len(benchmark_available) / eligible_count * 100, 4) if eligible_count else 0.0,
        "policy": resolved_policy,
        "formula": {
            "text": "每个事件先扣除同一轮买卖成本，再计算净收益和净超额收益；不改变事件样本门槛。",
            "round_trip": True,
            "benchmark_unchanged": True,
            "source": "research_basket_return_v2",
        },
        "scenarios": scenarios,
    }


__all__ = [
    "DEFAULT_COST_POLICY",
    "RESEARCH_COST_SENSITIVITY_VERSION",
    "build_cost_sensitivity",
    "build_cost_sensitivity_summary",
]
