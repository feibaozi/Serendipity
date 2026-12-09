from __future__ import annotations

from app.research.statistical_inference import build_research_statistical_inference


def _samples(values: list[float], origin: str = "live_observed") -> list[dict[str, object]]:
    return [
        {
            "research_event_id": f"event-{index}",
            "excess_return_pct": value,
            "sample_origin": origin,
        }
        for index, value in enumerate(values, start=1)
    ]


def test_statistical_inference_keeps_small_samples_untested() -> None:
    result = build_research_statistical_inference({5: _samples([1.0, -0.5, 0.8])}, as_of_date="2026-08-29")

    horizon = result["horizons"]["5"]
    assert result["method"] == "one_sample_t_test_v1"
    assert result["future_data_used"] is False
    assert result["as_of_date"] == "2026-08-29"
    assert horizon["sample_count"] == 3
    assert horizon["status"] == "insufficient"
    assert horizon["p_value_two_sided"] is None
    assert horizon["confidence_interval_lower_pct"] is None
    assert horizon["significance_status"] == "not_significant"


def test_statistical_inference_reports_test_and_interval_after_minimum() -> None:
    result = build_research_statistical_inference(
        {5: _samples([2.0] * 10), 10: _samples([0.5] * 10), 20: _samples([-1.0] * 10)},
        as_of_date="2026-08-29",
    )

    t5 = result["horizons"]["5"]
    assert t5["status"] == "exploratory"
    assert t5["p_value_two_sided"] == 0.0
    assert t5["p_value_holm"] == 0.0
    assert t5["confidence_interval_crosses_zero"] is False
    assert t5["significance_status"] == "significant_positive"
    assert t5["wilcoxon_p_value_two_sided"] is not None


def test_statistical_inference_marks_thirty_samples_as_reference_and_mixed_origin() -> None:
    result = build_research_statistical_inference(
        {5: _samples([0.2] * 15, "historical_reconstructed") + _samples([0.3] * 15, "live_observed")},
        as_of_date="2026-08-29",
    )

    horizon = result["horizons"]["5"]
    assert horizon["sample_count"] == 30
    assert horizon["status"] == "reference"
    assert horizon["sample_origin"] == "mixed"
    assert horizon["sample_origin_counts"] == {"historical_reconstructed": 15, "live_observed": 15}
    assert result["multiple_testing_correction"]["family"] == ["5", "10", "20"]
    assert result["horizons"]["10"]["sample_count"] == 0

