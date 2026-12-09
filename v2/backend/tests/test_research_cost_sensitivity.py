from app.research.cost_sensitivity import (
    RESEARCH_COST_SENSITIVITY_VERSION,
    build_cost_sensitivity,
    build_cost_sensitivity_summary,
)


def test_cost_sensitivity_returns_transparent_round_trip_scenarios():
    result = build_cost_sensitivity(
        gross_return_pct=10.0,
        benchmark_return_pct=4.0,
    )

    assert result["version"] == RESEARCH_COST_SENSITIVITY_VERSION
    assert result["status"] == "available"
    assert result["gross_return_pct"] == 10.0
    assert result["benchmark_return_pct"] == 4.0
    assert result["policy"]["turnover_model"] == "one_buy_one_sell"
    scenarios = {item["slippage_bps_per_side"]: item for item in result["scenarios"]}
    assert scenarios[0.0]["total_cost_bps"] == 11.2
    assert scenarios[0.0]["net_return_pct"] == 9.888
    assert scenarios[0.0]["net_excess_return_pct"] == 5.888
    assert scenarios[10.0]["total_cost_bps"] == 31.2
    assert scenarios[10.0]["net_return_pct"] == 9.688
    assert scenarios[10.0]["delta_from_gross_pct"] == -0.312


def test_cost_sensitivity_keeps_net_return_available_without_benchmark():
    result = build_cost_sensitivity(
        gross_return_pct=2.0,
        benchmark_return_pct=None,
    )

    assert result["status"] == "available"
    assert result["scenarios"][0]["net_return_pct"] == 1.888
    assert result["scenarios"][0]["net_excess_return_pct"] is None


def test_cost_sensitivity_summary_uses_only_settled_rows():
    rows = [
        {"status": "settled", "basket_return_pct": 10.0, "benchmark_return_pct": 4.0},
        {"status": "settled", "basket_return_pct": 2.0, "benchmark_return_pct": 1.0},
        {"status": "ongoing", "basket_return_pct": 99.0, "benchmark_return_pct": 99.0},
    ]

    result = build_cost_sensitivity_summary(rows)

    assert result["status"] == "available"
    assert result["event_count"] == 3
    assert result["settled_event_count"] == 2
    assert result["benchmark_compared_event_count"] == 2
    scenarios = {item["slippage_bps_per_side"]: item for item in result["scenarios"]}
    assert scenarios[0.0]["average_net_return_pct"] == 5.888
    assert scenarios[0.0]["average_net_excess_return_pct"] == 3.388
    assert scenarios[0.0]["benchmark_win_rate_pct"] == 100.0
