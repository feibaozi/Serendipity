"""Descriptive uncertainty summaries for multi-event research results."""

from __future__ import annotations

import math
from statistics import fmean, median, stdev
from typing import Any, Iterable


RESEARCH_UNCERTAINTY_SUMMARY_VERSION = "research_uncertainty_summary_rule_v1"
MIN_UNCERTAINTY_OBSERVATION_EVENTS = 5
MIN_UNCERTAINTY_REFERENCE_EVENTS = 10
NORMAL_APPROX_Z_95 = 1.96


def _finite_values(values: Iterable[Any]) -> list[float]:
    result: list[float] = []
    for value in values:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(parsed):
            result.append(parsed)
    return result


def _rounded(value: float | None) -> float | None:
    return round(value, 4) if value is not None else None


def build_research_uncertainty_summary(
    values: Iterable[Any],
    *,
    horizon_days: int | None = None,
) -> dict[str, Any]:
    """Describe uncertainty around the mean excess return.

    This is intentionally a descriptive normal-approximation interval. It is
    not a significance test and never changes any research score, settlement,
    or action signal.
    """
    observations = _finite_values(values)
    sample_count = len(observations)
    mean_value = fmean(observations) if observations else None
    median_value = median(observations) if observations else None
    stddev_value = stdev(observations) if sample_count >= 2 else None
    standard_error = (
        stddev_value / math.sqrt(sample_count)
        if stddev_value is not None and sample_count > 0
        else None
    )
    interval_available = (
        sample_count >= MIN_UNCERTAINTY_OBSERVATION_EVENTS
        and mean_value is not None
        and standard_error is not None
    )
    interval_lower = (
        mean_value - NORMAL_APPROX_Z_95 * standard_error
        if interval_available
        else None
    )
    interval_upper = (
        mean_value + NORMAL_APPROX_Z_95 * standard_error
        if interval_available
        else None
    )

    if sample_count >= MIN_UNCERTAINTY_REFERENCE_EVENTS:
        status, label = "reference", "达到参考样本"
    elif sample_count >= MIN_UNCERTAINTY_OBSERVATION_EVENTS:
        status, label = "observation", "初步观察"
    else:
        status, label = "insufficient", "样本不足"

    if mean_value is None:
        direction, direction_label = "insufficient", "暂无方向"
    elif mean_value > 0:
        direction, direction_label = "positive", "平均超额为正"
    elif mean_value < 0:
        direction, direction_label = "negative", "平均超额为负"
    else:
        direction, direction_label = "neutral", "平均超额为零"

    horizon_label = f"T+{horizon_days}" if horizon_days else "当前周期"
    if not observations:
        reason = f"{horizon_label} 没有可比较的已结算超额收益。"
    elif status == "insufficient":
        reason = (
            f"{horizon_label} 只有 {sample_count} 条可比较样本，低于 "
            f"{MIN_UNCERTAINTY_OBSERVATION_EVENTS} 条的初步观察门槛。"
        )
    elif status == "observation":
        reason = (
            f"{horizon_label} 已达到初步观察门槛，但尚未达到 "
            f"{MIN_UNCERTAINTY_REFERENCE_EVENTS} 条参考样本。"
        )
    else:
        reason = f"{horizon_label} 已达到 {MIN_UNCERTAINTY_REFERENCE_EVENTS} 条参考样本门槛。"

    return {
        "version": RESEARCH_UNCERTAINTY_SUMMARY_VERSION,
        "read_only": True,
        "future_data_used": False,
        "metric": "excess_return_pct",
        "horizon_days": horizon_days,
        "sample_count": sample_count,
        "mean_excess_return_pct": _rounded(mean_value),
        "median_excess_return_pct": _rounded(float(median_value) if median_value is not None else None),
        "stddev_excess_return_pct": _rounded(stddev_value),
        "standard_error_pct": _rounded(standard_error),
        "interval_method": "normal_approx_95_ci_v1" if interval_available else None,
        "interval_lower_pct": _rounded(interval_lower),
        "interval_upper_pct": _rounded(interval_upper),
        "interval_crosses_zero": (
            interval_lower <= 0 <= interval_upper
            if interval_lower is not None and interval_upper is not None
            else None
        ),
        "direction": direction,
        "direction_label": direction_label,
        "status": status,
        "label": label,
        "minimum_observation_events": MIN_UNCERTAINTY_OBSERVATION_EVENTS,
        "minimum_reference_events": MIN_UNCERTAINTY_REFERENCE_EVENTS,
        "reason": reason,
        "quality_policy": (
            "区间是已结算超额收益均值的正态近似描述，不是显著性检验；"
            "不改变评分、结算、研究结论或动作信号。"
        ),
    }


__all__ = [
    "RESEARCH_UNCERTAINTY_SUMMARY_VERSION",
    "MIN_UNCERTAINTY_OBSERVATION_EVENTS",
    "MIN_UNCERTAINTY_REFERENCE_EVENTS",
    "build_research_uncertainty_summary",
]
