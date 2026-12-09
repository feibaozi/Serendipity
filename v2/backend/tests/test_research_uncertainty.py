from app.research.uncertainty import build_research_uncertainty_summary


def test_uncertainty_summary_keeps_small_samples_insufficient():
    result = build_research_uncertainty_summary([2.0, -1.0, 3.0, None], horizon_days=5)

    assert result["sample_count"] == 3
    assert result["status"] == "insufficient"
    assert result["interval_lower_pct"] is None
    assert result["interval_upper_pct"] is None
    assert result["interval_crosses_zero"] is None
    assert result["future_data_used"] is False


def test_uncertainty_summary_exposes_observation_interval():
    result = build_research_uncertainty_summary([1, 2, 3, 4, 5], horizon_days=10)

    assert result["sample_count"] == 5
    assert result["status"] == "observation"
    assert result["interval_method"] == "normal_approx_95_ci_v1"
    assert result["interval_lower_pct"] < result["mean_excess_return_pct"]
    assert result["mean_excess_return_pct"] < result["interval_upper_pct"]
    assert result["interval_crosses_zero"] is False


def test_uncertainty_summary_reaches_reference_threshold_at_ten_samples():
    result = build_research_uncertainty_summary([1] * 10)

    assert result["status"] == "reference"
    assert result["stddev_excess_return_pct"] == 0.0
    assert result["interval_lower_pct"] == 1.0
    assert result["interval_upper_pct"] == 1.0


def test_uncertainty_summary_does_not_treat_missing_values_as_zero():
    result = build_research_uncertainty_summary([None, "", "bad"])

    assert result["sample_count"] == 0
    assert result["direction"] == "insufficient"
    assert result["mean_excess_return_pct"] is None
