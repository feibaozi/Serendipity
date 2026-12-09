from app.signals.cohort_explanation import explain_trade_signal_cohort


def _cohort(**overrides):
    result = {
        "member_count": 3,
        "settled_count": 3,
        "coverage_pct": 100.0,
        "portfolio_return_pct": 6.0,
        "benchmark_return_pct": 2.0,
        "excess_return_pct": 4.0,
        "average_max_drawdown_pct": -4.0,
        "benchmark_status": "observed",
        "top_contributors": [
            {"stock_code": "000001", "contribution_pct_points": 2.0},
            {"stock_code": "000002", "contribution_pct_points": 2.0},
            {"stock_code": "000003", "contribution_pct_points": 2.0},
        ],
    }
    result.update(overrides)
    return result


def _rule(result, rule_id):
    return next(item for item in result["rules"] if item["rule_id"] == rule_id)


def test_explanation_marks_significant_outperformance_when_coverage_is_complete():
    result = explain_trade_signal_cohort(_cohort())

    assert result["explanation_version"] == "trade_signal_cohort_explanation_v1"
    assert result["verdict"]["code"] == "significant_outperformance"
    assert _rule(result, "coverage_complete")["status"] == "hit"
    assert _rule(result, "significant_outperformance")["status"] == "hit"
    assert result["risk_flags"] == []
    assert result["evidence"]["source_table"] == "trade_signal_review_v2"


def test_explanation_blocks_strong_verdict_when_coverage_is_partial():
    result = explain_trade_signal_cohort(
        _cohort(
            member_count=4,
            settled_count=1,
            coverage_pct=25.0,
            portfolio_return_pct=5.0,
            excess_return_pct=5.0,
            average_max_drawdown_pct=-12.0,
            top_contributors=[{"stock_code": "000001", "contribution_pct_points": 1.25}],
        )
    )

    assert result["verdict"]["code"] == "partial_data"
    assert _rule(result, "coverage_complete")["status"] == "not_hit"
    assert _rule(result, "significant_outperformance")["status"] == "not_available"
    assert {item["rule_id"] for item in result["risk_flags"]} == {"coverage_incomplete", "single_stock_driven", "high_drawdown"}


def test_explanation_marks_data_insufficient_without_settled_members():
    result = explain_trade_signal_cohort(
        _cohort(
            member_count=2,
            settled_count=0,
            coverage_pct=0.0,
            portfolio_return_pct=None,
            benchmark_return_pct=None,
            excess_return_pct=None,
            average_max_drawdown_pct=None,
            benchmark_status="unavailable",
            top_contributors=[],
        )
    )

    assert result["verdict"]["code"] == "insufficient_data"
    assert result["verdict"]["severity"] == "warning"
    assert _rule(result, "has_stock_driver")["status"] == "not_available"
