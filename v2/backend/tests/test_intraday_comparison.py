import pytest

from app.research_lab.intraday_comparison import describe_window


def test_same_window_keeps_coverage_and_exclusions_explicit():
    closes = {"base": [100, 101, 102, 104], "down": [100, 102, 98, 96],
              "up": [100, 100, 100, 101], "gap": [100, None, None, 80],
              "late": [None, 100, 99, 98]}
    rows = [dict(symbol=s, ts=i*60_000, close=p) for s, series in closes.items() for i,p in enumerate(series)]
    result = describe_window(rows, anchor="base", peers=["down","up","gap","late"],
                             start_ms=0, end_ms=180_000, minimum_coverage=.75)
    assert result["anchor"]["return_pct"] == pytest.approx(4)
    assert result["falling_share"] == .5 and result["valid_pairs"] == 2 and result["requested_pairs"] == 4
    assert result["peer_median_return_pct"] == pytest.approx(-1.5)
    assert [r["reason"] for r in result["peers"]] == [
        None, None, "insufficient_common_coverage", "missing_common_endpoint"]


def test_empty_comparison_is_not_zero_and_duplicate_rows_are_rejected():
    args = dict(anchor="base", peers=["other"], start_ms=0, end_ms=60_000, minimum_coverage=.9)
    result = describe_window([], **args)
    assert result["valid_pairs"] == 0 and result["falling_share"] is None
    row = dict(symbol="base", ts=0, close=10)
    with pytest.raises(ValueError, match="duplicate"):
        describe_window([row, row], **args)
