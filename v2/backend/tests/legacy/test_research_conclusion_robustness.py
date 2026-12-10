from app.research.conclusion_robustness import (
    build_conclusion_robustness,
    build_conclusion_robustness_aggregate,
    build_conclusion_robustness_summary,
)
from app.research.cost_sensitivity import build_cost_sensitivity


def test_conclusion_robustness_keeps_positive_direction_after_costs():
    sensitivity = build_cost_sensitivity(gross_return_pct=10, benchmark_return_pct=8)

    result = build_conclusion_robustness(
        gross_excess_return_pct=2,
        cost_sensitivity=sensitivity,
    )

    assert result["status"] == "robust_positive"
    assert result["survives_costs"] is True
    assert result["same_direction_count"] == 3
    assert result["scenario_count"] == 3


def test_conclusion_robustness_marks_small_positive_excess_as_cost_sensitive():
    sensitivity = build_cost_sensitivity(gross_return_pct=0.1, benchmark_return_pct=0)

    result = build_conclusion_robustness(
        gross_excess_return_pct=0.1,
        cost_sensitivity=sensitivity,
    )

    assert result["status"] == "cost_sensitive"
    assert result["survives_costs"] is False
    assert result["negative_scenario_count"] == 3


def test_conclusion_robustness_summary_and_aggregate_filter_unsettled_rows():
    sensitivity = build_cost_sensitivity(gross_return_pct=10, benchmark_return_pct=8)
    horizons = [
        {
            "horizon_days": 5,
            "status": "settled",
            "settlement_date": "2026-08-20",
            "excess_return_pct": 2,
            "cost_sensitivity": sensitivity,
        },
        {"horizon_days": 10, "status": "ongoing"},
    ]
    summary = build_conclusion_robustness_summary(horizons)

    assert summary["status"] == "partial"
    assert summary["available_horizon_count"] == 1
    assert summary["horizons"]["5"]["status"] == "robust_positive"
    assert summary["horizons"]["10"]["status"] == "insufficient_data"

    items = [
        {"horizons": {"5": {"status": "settled", "basket_return_pct": 10, "benchmark_return_pct": 8, "excess_return_pct": 2}}},
        {"horizons": {"5": {"status": "ongoing", "basket_return_pct": 10, "benchmark_return_pct": 8, "excess_return_pct": 2}}},
    ]
    aggregate = build_conclusion_robustness_aggregate(items, 5)

    assert aggregate["available_event_count"] == 1
    assert aggregate["robust_event_count"] == 1
    assert aggregate["sensitive_event_count"] == 0


def test_conclusion_robustness_does_not_treat_missing_benchmark_as_cost_sensitive():
    sensitivity = build_cost_sensitivity(gross_return_pct=10, benchmark_return_pct=None)

    result = build_conclusion_robustness(
        gross_excess_return_pct=2,
        cost_sensitivity=sensitivity,
    )

    assert result["status"] == "insufficient_data"
    assert result["survives_costs"] is None
    assert result["comparable_scenario_count"] == 0
