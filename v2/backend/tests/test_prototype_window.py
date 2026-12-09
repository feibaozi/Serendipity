"""Ordering, grouping, and explicit missing policies for synthetic windows."""
import pytest
from pydantic import ValidationError

from app.research_lab.prototype import PrototypeError, Table
from app.research_lab.prototype_window import GroupTrailingWindow, grouped_trailing_window


def table(rows, *, order_dtype="number"):
    return Table.model_validate(dict(
        columns=[
            dict(name="group", dtype="label", meaning="Synthetic group"),
            dict(name="order", dtype=order_dtype, meaning="Order within group"),
            dict(name="value", dtype="number", meaning="Value to summarize"),
        ],
        rows=[dict(group=group, order=order, value=value) for group, order, value in rows],
    ))


def params(**overrides):
    return GroupTrailingWindow.model_validate(dict(by=["group"], order_by="order", column="value", stat="mean",
        window=2, min_periods=2, include_current=False, missing="error", output_column="baseline") | overrides)


def test_reduces_only_previous_rows_in_each_group_and_retains_arrival_order():
    source = table([
        ("B", 3, 1000),
        ("A", 3, 99),
        ("B", 1, 40),
        ("A", 2, 30),
        ("A", 1, 10),
        ("B", 2, 60),
        ("A", 4, 7),
    ])
    actual = grouped_trailing_window(source, params())
    assert actual.rows == [dict(row, baseline=baseline)
        for row, baseline in zip(source.rows, [50, 20, None, None, None, None, 64.5], strict=True)]
    assert [c.name for c in actual.columns] == ["group", "order", "value", "baseline"]


def test_ungrouped_window_includes_current_and_does_not_extend_past_null():
    source = table([("A", "day-03", 15), ("B", "day-01", 9), ("B", "day-02", None)], order_dtype="label")
    optional = dict(by=[], include_current=True, stat="sum", missing="drop")
    actual = grouped_trailing_window(source, params(**optional, min_periods=1))
    assert [row["baseline"] for row in actual.rows] == [15, 9, 9]
    strict = grouped_trailing_window(source, params(**optional))
    assert [row["baseline"] for row in strict.rows] == [None, None, None]
    assert grouped_trailing_window(table([]), params()).rows == []


@pytest.mark.parametrize(("stat", "expected"), [("min", 4), ("max", 12)])
def test_bounded_extrema_use_explicit_row_window(stat, expected):
    source = table([("A", 1, 99), ("A", 2, 4), ("A", 3, 12)])
    out = grouped_trailing_window(source, params(stat=stat, include_current=True))
    assert out.rows[-1]["baseline"] == expected


def test_quantile_has_no_default_probability_or_interpolation():
    source = table([("A", 1, 4), ("A", 2, 12), ("A", 3, 100)])
    with pytest.raises(ValidationError, match="explicit probability and interpolation"):
        params(stat="quantile", probability=0.25)
    with pytest.raises(ValidationError, match="only apply to quantile"):
        params(probability=0.25, interpolation="linear")
    linear = grouped_trailing_window(source, params(stat="quantile", probability=0.25, interpolation="linear"))
    higher = grouped_trailing_window(source, params(stat="quantile", probability=0.25, interpolation="higher"))
    assert linear.rows[-1]["baseline"] == 6
    assert higher.rows[-1]["baseline"] == 12


def test_nonfinite_reduction_is_not_expected_window_missingness():
    source = table([("A", 1, 1e308), ("A", 2, 1e308)])
    with pytest.raises(PrototypeError, match="non_finite_result"):
        grouped_trailing_window(source, params(stat="sum", include_current=True))


@pytest.mark.parametrize(("rows", "code"), [
    ([("A", 1, 3), ("A", 1, 4)], "duplicate_window_order"),
    ([("A", None, 3)], "null_order_key"),
    ([(None, 1, 3)], "null_group_key"),
    ([("A", 1, None)], "missing_value"),
])
def test_ambiguous_or_disallowed_values_fail_closed(rows, code):
    with pytest.raises(PrototypeError, match=code):
        grouped_trailing_window(table(rows), params())
