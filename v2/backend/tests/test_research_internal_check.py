import pytest

from app.api.research_internal_check import decode_response, response_schema


@pytest.mark.parametrize(("raw", "code"), [
    ({"intent": {"op": "lookup_industry_index", "query": "Example"}}, "response_format"),
    ({"op": "lookup_industry_index"}, "response_format"),
    ({"op": "lookup_industry_index", "query": "Example", "path": "not allowed"}, "response_format"),
    ({"op": "members", "day": "2026-01-05", "industry": "801001.SI"}, "operation_out_of_scope"),
])
def test_internal_wire_distinguishes_format_from_operation_authority(raw, code):
    intent, error = decode_response(raw, "lookup_industry_index")
    assert intent is None and error["code"] == code


def test_internal_wire_accepts_one_flat_operation_or_explicit_deferral():
    raw = {"op": "lookup_industry_index", "query": "Example"}
    assert decode_response(raw, raw["op"]) == (raw, None)
    intent, result = decode_response({"op": "defer"}, raw["op"])
    assert intent is None and result["status"] == "deferred"
    choices = response_schema(raw["op"])["anyOf"]
    assert [choice["properties"]["op"]["const"] for choice in choices] == [raw["op"], "defer"]


def test_trade_counts_are_a_distinct_targetable_operation_without_notional_controls():
    raw = dict(op="trade_window", day="2026-01-05", start="09:30", end="10:00", codes=["600000"])
    assert decode_response(raw, "trade_window") == (raw, None)
    assert decode_response(raw, "minute_window")[1]["code"] == "operation_out_of_scope"
    assert decode_response(raw | {"minimum_notional": 50}, "trade_window")[1]["code"] == "response_format"
