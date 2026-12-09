from __future__ import annotations

from typing import Any


COHORT_EXPLANATION_VERSION = "trade_signal_cohort_explanation_v1"
_COVERAGE_THRESHOLD = 80.0
_OUTPERFORMANCE_THRESHOLD = 3.0
_DRAWDOWN_THRESHOLD = -10.0
_CONCENTRATION_THRESHOLD = 45.0


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _rule(
    rule_id: str,
    label: str,
    threshold: str,
    observed: Any,
    status: str,
    rationale: str,
) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "label": label,
        "threshold": threshold,
        "observed": observed,
        "status": status,
        "rationale": rationale,
    }


def _format_pct(value: float | None) -> str:
    return "暂无" if value is None else f"{value:.2f}%"


def _concentration(cohort: dict[str, Any]) -> float | None:
    contributors = cohort.get("top_contributors") or []
    values = [
        abs(value)
        for item in contributors
        if (value := _number(item.get("contribution_pct_points"))) is not None
    ]
    if not values:
        return None
    total = sum(values)
    return max(values) / total * 100 if total else None


def explain_trade_signal_cohort(cohort: dict[str, Any]) -> dict[str, Any]:
    """Build deterministic, auditable conclusions for one signal-date cohort."""
    coverage = _number(cohort.get("coverage_pct"))
    portfolio_return = _number(cohort.get("portfolio_return_pct"))
    excess_return = _number(cohort.get("excess_return_pct"))
    drawdown = _number(cohort.get("average_max_drawdown_pct"))
    member_count = int(cohort.get("member_count") or 0)
    settled_count = int(cohort.get("settled_count") or 0)
    concentration = _concentration(cohort)

    coverage_status = (
        "not_available"
        if coverage is None
        else "hit"
        if coverage >= _COVERAGE_THRESHOLD
        else "not_hit"
    )
    rules = [
        _rule(
            "coverage_complete",
            "样本覆盖充分",
            f"coverage_pct >= {_COVERAGE_THRESHOLD:.0f}%",
            coverage,
            coverage_status,
            "已结算成员占目标成员的比例达到结论门槛" if coverage_status == "hit" else "结算覆盖不足，不能形成强收益结论",
        )
    ]

    if coverage is None or coverage < _COVERAGE_THRESHOLD:
        verdict_code = "insufficient_data" if settled_count == 0 else "partial_data"
        verdict_label = "数据不足" if settled_count == 0 else "部分结算"
        severity = "warning"
        verdict_summary = f"已结算 {settled_count}/{member_count}，暂不形成收益判断"
        outperformance_status = "not_available"
    elif excess_return is None:
        verdict_code = "benchmark_unavailable"
        verdict_label = "基准不可比"
        severity = "neutral"
        verdict_summary = f"组合收益 {_format_pct(portfolio_return)}，但缺少可比基准"
        outperformance_status = "not_available"
    elif excess_return > _OUTPERFORMANCE_THRESHOLD:
        verdict_code = "significant_outperformance"
        verdict_label = "明显跑赢基准"
        severity = "positive"
        verdict_summary = f"组合收益 {_format_pct(portfolio_return)}，超额 {_format_pct(excess_return)}"
        outperformance_status = "hit"
    elif excess_return < -_OUTPERFORMANCE_THRESHOLD:
        verdict_code = "significant_underperformance"
        verdict_label = "明显跑输基准"
        severity = "negative"
        verdict_summary = f"组合收益 {_format_pct(portfolio_return)}，超额 {_format_pct(excess_return)}"
        outperformance_status = "hit"
    else:
        verdict_code = "matched"
        verdict_label = "表现接近基准"
        severity = "neutral"
        verdict_summary = f"组合收益 {_format_pct(portfolio_return)}，超额 {_format_pct(excess_return)}"
        outperformance_status = "not_hit"

    rules.append(
        _rule(
            "significant_outperformance",
            "显著跑赢基准",
            f"excess_return_pct > {_OUTPERFORMANCE_THRESHOLD:.0f}% 且覆盖充分",
            excess_return,
            outperformance_status,
            "超额收益超过正向阈值" if outperformance_status == "hit" and excess_return is not None and excess_return > 0 else "基准超额不足或当前样本不可用",
        )
    )
    rules.append(
        _rule(
            "significant_underperformance",
            "显著跑输基准",
            f"excess_return_pct < -{_OUTPERFORMANCE_THRESHOLD:.0f}% 且覆盖充分",
            excess_return,
            "hit" if outperformance_status == "hit" and excess_return is not None and excess_return < -_OUTPERFORMANCE_THRESHOLD else ("not_available" if excess_return is None or coverage is None or coverage < _COVERAGE_THRESHOLD else "not_hit"),
            "超额收益低于负向阈值" if excess_return is not None and excess_return < -_OUTPERFORMANCE_THRESHOLD and coverage is not None and coverage >= _COVERAGE_THRESHOLD else "未达到负向阈值或当前样本不可用",
        )
    )

    risk_flags: list[dict[str, Any]] = []
    if coverage is not None and coverage < _COVERAGE_THRESHOLD:
        risk_flags.append({
            "rule_id": "coverage_incomplete",
            "label": "结算覆盖不足",
            "observed": coverage,
            "rationale": "未结算成员按保留现金处理，组合收益不能代表完整持仓结果",
        })
    if concentration is not None:
        rules.append(
            _rule(
                "single_stock_driven",
                "单一个股驱动",
                f"最大绝对贡献占比 >= {_CONCENTRATION_THRESHOLD:.0f}%",
                concentration,
                "hit" if concentration >= _CONCENTRATION_THRESHOLD else "not_hit",
                "最大贡献个股占已结算贡献过高" if concentration >= _CONCENTRATION_THRESHOLD else "贡献来源未明显集中于单一个股",
            )
        )
        if concentration >= _CONCENTRATION_THRESHOLD:
            risk_flags.append({
                "rule_id": "single_stock_driven",
                "label": "收益可能由单一个股驱动",
                "observed": concentration,
                "rationale": "需要结合龙头持续性和其余成员表现判断组合是否可复制",
            })
    else:
        rules.append(_rule("single_stock_driven", "单一个股驱动", f"最大绝对贡献占比 >= {_CONCENTRATION_THRESHOLD:.0f}%", None, "not_available", "暂无可用个股贡献数据"))

    rules.append(
        _rule(
            "high_drawdown",
            "回撤压力较高",
            f"average_max_drawdown_pct <= {_DRAWDOWN_THRESHOLD:.0f}%",
            drawdown,
            "hit" if drawdown is not None and drawdown <= _DRAWDOWN_THRESHOLD else ("not_available" if drawdown is None else "not_hit"),
            "平均最大回撤达到风险阈值" if drawdown is not None and drawdown <= _DRAWDOWN_THRESHOLD else "回撤未达到风险阈值或当前数据不可用",
        )
    )
    if drawdown is not None and drawdown <= _DRAWDOWN_THRESHOLD:
        risk_flags.append({
            "rule_id": "high_drawdown",
            "label": "回撤压力较高",
            "observed": drawdown,
            "rationale": "组合收益需要结合持有过程中的最大回撤评估，而不能只看终点收益",
        })
    if not (cohort.get("top_contributors") or []):
        rules.append(_rule("has_stock_driver", "存在个股收益来源", "至少 1 个有效贡献", 0, "not_available", "暂无已结算个股贡献"))
    else:
        rules.append(_rule("has_stock_driver", "存在个股收益来源", "至少 1 个有效贡献", len(cohort["top_contributors"]), "hit", "已发现可解释的个股收益贡献"))

    evidence = {
        "source_table": "trade_signal_review_v2",
        "member_count": member_count,
        "settled_count": settled_count,
        "coverage_pct": coverage,
        "portfolio_return_pct": portfolio_return,
        "benchmark_return_pct": _number(cohort.get("benchmark_return_pct")),
        "excess_return_pct": excess_return,
        "average_max_drawdown_pct": drawdown,
        "benchmark_status": cohort.get("benchmark_status") or "unavailable",
    }
    return {
        "explanation_version": COHORT_EXPLANATION_VERSION,
        "verdict": {
            "code": verdict_code,
            "label": verdict_label,
            "severity": severity,
            "summary": verdict_summary,
        },
        "rules": rules,
        "risk_flags": risk_flags,
        "evidence": evidence,
    }


__all__ = ["COHORT_EXPLANATION_VERSION", "explain_trade_signal_cohort"]
