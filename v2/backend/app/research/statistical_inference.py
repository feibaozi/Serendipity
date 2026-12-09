"""Exploratory significance tests for settled research-event outcomes."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from statistics import fmean, stdev
from typing import Any

from scipy import stats


RESEARCH_STATISTICAL_INFERENCE_VERSION = "research_statistical_inference_rule_v1"
MIN_STATISTICAL_TEST_EVENTS = 10
MIN_STATISTICAL_REFERENCE_EVENTS = 30
SIGNIFICANCE_ALPHA = 0.05
SUPPORTED_STATISTICAL_HORIZONS = (5, 10, 20)


def _finite_samples(values: Iterable[Any]) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for index, value in enumerate(values):
        if isinstance(value, Mapping):
            raw_value = value.get("excess_return_pct", value.get("value"))
            event_id = str(value.get("research_event_id") or "").strip() or None
            origin = str(value.get("sample_origin") or "unknown").strip() or "unknown"
        else:
            raw_value = value
            event_id = None
            origin = "unknown"
        try:
            parsed = float(raw_value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(parsed):
            samples.append({
                "value": parsed,
                "research_event_id": event_id or f"sample-{index + 1}",
                "sample_origin": origin,
            })
    return samples


def _rounded(value: float | None) -> float | None:
    return round(value, 4) if value is not None and math.isfinite(value) else None


def _safe_statistic(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return _rounded(parsed) if math.isfinite(parsed) else None


def _holm_adjust(p_values: Mapping[str, float | None]) -> dict[str, float | None]:
    valid = sorted(
        ((key, value) for key, value in p_values.items() if value is not None and math.isfinite(value)),
        key=lambda item: item[1],
    )
    adjusted: dict[str, float | None] = {key: None for key in p_values}
    previous = 0.0
    family_size = len(valid)
    for index, (key, value) in enumerate(valid):
        corrected = min(1.0, max(previous, (family_size - index) * value))
        adjusted[key] = _rounded(corrected)
        previous = corrected
    return adjusted


def _single_horizon_inference(samples: list[dict[str, Any]], horizon_days: int) -> dict[str, Any]:
    values = [float(sample["value"]) for sample in samples]
    sample_count = len(values)
    source_counts: dict[str, int] = {}
    for sample in samples:
        origin = str(sample.get("sample_origin") or "unknown")
        source_counts[origin] = source_counts.get(origin, 0) + 1
    mean_value = fmean(values) if values else None
    stddev_value = stdev(values) if sample_count >= 2 else None
    standard_error = stddev_value / math.sqrt(sample_count) if stddev_value is not None else None
    t_statistic: float | None = None
    p_value: float | None = None
    interval_lower: float | None = None
    interval_upper: float | None = None
    wilcoxon_p_value: float | None = None
    if sample_count >= MIN_STATISTICAL_TEST_EVENTS and mean_value is not None:
        t_result = stats.ttest_1samp(values, popmean=0.0, alternative="two-sided")
        t_statistic = _safe_statistic(t_result.statistic)
        p_value = _safe_statistic(t_result.pvalue)
        if stddev_value is not None:
            t_critical = float(stats.t.ppf(1 - SIGNIFICANCE_ALPHA / 2, sample_count - 1))
            margin = t_critical * stddev_value / math.sqrt(sample_count)
            interval_lower = mean_value - margin
            interval_upper = mean_value + margin
        nonzero_values = [value for value in values if abs(value) > 1e-12]
        if len(nonzero_values) >= MIN_STATISTICAL_TEST_EVENTS:
            try:
                wilcoxon_result = stats.wilcoxon(
                    nonzero_values,
                    zero_method="wilcox",
                    alternative="two-sided",
                    method="auto",
                )
                wilcoxon_p_value = _safe_statistic(wilcoxon_result.pvalue)
            except ValueError:
                wilcoxon_p_value = None

    if sample_count < MIN_STATISTICAL_TEST_EVENTS:
        status, label = "insufficient", "样本不足"
    elif sample_count < MIN_STATISTICAL_REFERENCE_EVENTS:
        status, label = "exploratory", "探索性检验"
    else:
        status, label = "reference", "参考性检验"

    if not samples:
        significance_status, significance_label = "not_run", "未执行"
    else:
        significance_status, significance_label = "not_significant", "证据不足"

    origin_keys = [key for key, count in source_counts.items() if count > 0]
    source_status = "mixed" if len(origin_keys) > 1 else origin_keys[0] if origin_keys else "unknown"
    return {
        "version": RESEARCH_STATISTICAL_INFERENCE_VERSION,
        "read_only": True,
        "future_data_used": False,
        "horizon_days": horizon_days,
        "hypothesis": "H0：平均超额收益 = 0",
        "alternative": "双侧检验",
        "metric": "excess_return_pct",
        "sample_count": sample_count,
        "sample_event_ids": [str(sample["research_event_id"]) for sample in samples],
        "sample_origin": source_status,
        "sample_origin_counts": source_counts,
        "mean_excess_return_pct": _rounded(mean_value),
        "stddev_excess_return_pct": _rounded(stddev_value),
        "standard_error_pct": _rounded(standard_error),
        "t_statistic": t_statistic,
        "p_value_two_sided": p_value,
        "p_value_holm": None,
        "wilcoxon_p_value_two_sided": wilcoxon_p_value,
        "alpha": SIGNIFICANCE_ALPHA,
        "confidence_interval_lower_pct": _rounded(interval_lower),
        "confidence_interval_upper_pct": _rounded(interval_upper),
        "confidence_interval_crosses_zero": (
            interval_lower <= 0 <= interval_upper
            if interval_lower is not None and interval_upper is not None
            else None
        ),
        "status": status,
        "label": label,
        "significance_status": significance_status,
        "significance_label": significance_label,
        "minimum_test_events": MIN_STATISTICAL_TEST_EVENTS,
        "minimum_reference_events": MIN_STATISTICAL_REFERENCE_EVENTS,
        "reason": (
            f"T+{horizon_days} 可比样本不足 {MIN_STATISTICAL_TEST_EVENTS} 条，暂不执行检验。"
            if sample_count < MIN_STATISTICAL_TEST_EVENTS
            else f"T+{horizon_days} 已执行双侧单样本 t 检验；Holm 校正后再判断是否观察到统计差异。"
        ),
        "quality_policy": (
            "p 值只表示当前历史样本对 H0 的证据强弱；未通过不等于策略无效，"
            "通过也不等于未来有效或可直接交易。来源混合、事件重叠和历史重构样本只允许探索性解释。"
        ),
    }


def build_research_statistical_inference(
    horizon_samples: Mapping[int | str, Iterable[Any]],
    *,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """Build one-sample tests for the three research horizons.

    The input must already be filtered to settled, benchmark-comparable
    outcomes. No facts are written and no result changes a trading decision.
    """
    summaries: dict[str, dict[str, Any]] = {}
    for horizon in SUPPORTED_STATISTICAL_HORIZONS:
        raw_samples = horizon_samples.get(horizon, horizon_samples.get(str(horizon), []))
        samples = _finite_samples(raw_samples)
        summaries[str(horizon)] = _single_horizon_inference(samples, horizon)

    raw_p_values = {
        horizon: summary["p_value_two_sided"]
        for horizon, summary in summaries.items()
    }
    corrected = _holm_adjust(raw_p_values)
    for horizon, summary in summaries.items():
        p_value = corrected[horizon]
        summary["p_value_holm"] = p_value
        interval_crosses_zero = summary["confidence_interval_crosses_zero"]
        if (
            summary["sample_count"] >= MIN_STATISTICAL_TEST_EVENTS
            and p_value is not None
            and p_value < SIGNIFICANCE_ALPHA
            and interval_crosses_zero is False
        ):
            mean_value = float(summary["mean_excess_return_pct"] or 0)
            summary["significance_status"] = "significant_positive" if mean_value > 0 else "significant_negative"
            summary["significance_label"] = "观察到正向统计差异" if mean_value > 0 else "观察到负向统计差异"
        elif summary["sample_count"] >= MIN_STATISTICAL_TEST_EVENTS:
            summary["significance_status"] = "not_significant"
            summary["significance_label"] = "校正后证据不足"

    return {
        "version": RESEARCH_STATISTICAL_INFERENCE_VERSION,
        "read_only": True,
        "future_data_used": False,
        "as_of_date": as_of_date,
        "method": "one_sample_t_test_v1",
        "robustness_method": "wilcoxon_signed_rank_reference_v1",
        "multiple_testing_correction": {
            "method": "holm",
            "alpha": SIGNIFICANCE_ALPHA,
            "family": [str(horizon) for horizon in SUPPORTED_STATISTICAL_HORIZONS],
        },
        "horizons": summaries,
        "quality_policy": (
            "统计检验是查询期描述性研究工具，不改变评分、阶段、动作信号、收益结算或研究结论。"
            "检验分母只包含已结算且有基准超额收益的事件；历史重构样本、重叠事件和来源混合必须在页面明确标注。"
        ),
    }


__all__ = [
    "RESEARCH_STATISTICAL_INFERENCE_VERSION",
    "MIN_STATISTICAL_TEST_EVENTS",
    "MIN_STATISTICAL_REFERENCE_EVENTS",
    "build_research_statistical_inference",
]
