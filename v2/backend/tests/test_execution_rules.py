from __future__ import annotations

from app.backtests.execution_rules import (
    evaluate_hard_block_readiness,
    evaluate_limit_event_rules,
    evaluate_order_execution_replay,
    evaluate_order_observations,
    normalize_board,
)


def _event(code: str, event_type: str, pct: float, *, first_time: str = "100000", open_times: int = 1, trade_date: str = "2026-08-14"):
    return {
        "trade_date": trade_date,
        "stock_code": code,
        "limit_type": event_type,
        "pct_change": pct,
        "first_time": first_time,
        "open_times": open_times,
    }


def test_limit_rule_audit_resolves_board_and_st_rules():
    result = evaluate_limit_event_rules(
        [
            _event("000001", "limit_up", 10.0),
            _event("300001", "limit_up", 20.0),
            _event("688001", "limit_down", -20.0),
            _event("830001", "limit_up", 30.0),
            _event("000002", "limit_down", -5.0, first_time="093000", open_times=0),
        ],
        master_facts={
            "000001": {"board": "MAIN", "is_st": 0, "list_date": "2026-08-01", "available_as_of": "2026-08-14"},
            "300001": {"board": "GEM", "is_st": 0, "list_date": "2026-08-01", "available_as_of": "2026-08-14"},
            "688001": {"board": "STAR", "is_st": 0, "list_date": "2026-08-01", "available_as_of": "2026-08-14"},
            "830001": {"board": "BSE", "is_st": 0, "list_date": "2026-08-01", "available_as_of": "2026-08-14"},
            "000002": {"board": "MAIN", "is_st": 1, "list_date": "2026-08-01", "available_as_of": "2026-08-14"},
        },
        calendar_dates=["2026-08-01", "2026-08-04", "2026-08-05", "2026-08-06", "2026-08-07", "2026-08-10", "2026-08-11", "2026-08-12", "2026-08-13", "2026-08-14"],
    )
    assert result["status"] == "partial"
    assert result["status_counts"] == {"passed": 4, "warning": 0, "blocked": 1, "unknown": 0}
    assert result["rows"][4]["rule_name"] == "st"
    assert result["rows"][4]["hard_block_applied"] is False


def test_limit_rule_audit_marks_new_listing_and_future_master_unknown():
    result = evaluate_limit_event_rules(
        [
            _event("300002", "limit_up", 20.0, trade_date="2026-08-14"),
            _event("300003", "limit_up", 20.0, trade_date="2026-08-14"),
        ],
        master_facts={
            "300002": {"board": "GEM", "is_st": 0, "list_date": "2026-08-10", "available_as_of": "2026-08-14"},
            "300003": {"board": "GEM", "is_st": 0, "list_date": "2020-01-01", "available_as_of": "2026-08-15"},
        },
        calendar_dates=["2026-08-10", "2026-08-11", "2026-08-12", "2026-08-13", "2026-08-14"],
    )
    assert result["status_counts"]["unknown"] == 2
    assert result["rows"][0]["rule_name"] == "new_listing_no_limit"
    assert result["rows"][1]["missing_fields"] == ["board", "is_st"]
    assert normalize_board("创业板") == "gem"


def _coverage(*dates: str, status: str = "passed"):
    return [{"trade_date": trade_date, "fetch_status": status} for trade_date in dates]


def test_order_observations_marks_sealed_entry_and_exit_without_hard_block():
    result = evaluate_order_observations(
        [
            {
                "stock_code": "000001",
                "canonical_name": "Test Stock",
                "actual_entry_date": "2026-08-13",
                "actual_exit_date": "2026-08-14",
            }
        ],
        [
            _event("000001", "limit_up", 10.0, first_time="093000", open_times=0, trade_date="2026-08-13"),
            _event("000001", "limit_down", -10.0, first_time="093000", open_times=0, trade_date="2026-08-14"),
        ],
        coverage=_coverage("2026-08-13", "2026-08-14"),
    )

    assert result["status"] == "partial"
    assert result["status_counts"] == {"passed": 0, "warning": 0, "blocked_observation": 1, "unknown": 0}
    assert result["entry_status_counts"]["blocked_observation"] == 1
    assert result["exit_status_counts"]["blocked_observation"] == 1
    assert result["rows"][0]["hard_block_applied"] is False


def test_order_observations_separates_warning_from_missing_coverage():
    result = evaluate_order_observations(
        [
            {"stock_code": "000002", "actual_entry_date": "2026-08-13", "actual_exit_date": "2026-08-14"},
            {"stock_code": "000003", "actual_entry_date": "2026-08-12", "actual_exit_date": "2026-08-14"},
        ],
        [
            _event("000002", "broken_board", 9.9, first_time="100000", open_times=1, trade_date="2026-08-13"),
        ],
        coverage=_coverage("2026-08-13"),
    )

    assert result["status_counts"]["unknown"] == 2
    assert result["rows"][0]["entry_status"] == "warning"
    assert result["rows"][0]["exit_status"] == "unknown"
    assert result["rows"][1]["entry_status"] == "unknown"
    assert result["rows"][1]["exit_status"] == "unknown"


def test_order_observations_requires_coverage_to_call_no_event_passed():
    position = [{"stock_code": "000004", "actual_entry_date": "2026-08-13", "actual_exit_date": "2026-08-14"}]
    with_coverage = evaluate_order_observations(position, [], coverage=_coverage("2026-08-13", "2026-08-14"))
    without_coverage = evaluate_order_observations(position, [])

    assert with_coverage["status"] == "passed"
    assert with_coverage["rows"][0]["entry_reasons"] == ["entry_no_limit_event_observed"]
    assert without_coverage["status_counts"]["unknown"] == 1


def test_order_execution_replay_preserves_review_and_unknown_boundaries():
    result = evaluate_order_execution_replay(
        {
            "rows": [
                {
                    "stock_code": "000001",
                    "entry_status": "passed",
                    "exit_status": "blocked_observation",
                    "entry_reasons": ["entry_no_limit_event_observed"],
                    "exit_reasons": ["exit_limit_down_sealed_at_open"],
                },
                {
                    "stock_code": "000002",
                    "entry_status": "warning",
                    "exit_status": "unknown",
                    "entry_reasons": ["entry_broken_board_observed"],
                    "exit_reasons": ["exit_limit_fact_coverage_incomplete"],
                },
            ]
        }
    )

    assert result["status"] == "partial"
    assert result["status_counts"] == {"eligible_observed": 0, "review_required": 1, "unknown": 1}
    assert result["entry_order_timing"] == "market_open"
    assert result["exit_order_timing"] == "market_close"
    assert result["queue_model"] == "queue_not_modeled"
    assert result["partial_fill_model"] == "partial_fill_not_modeled"
    assert result["hard_block_applied"] is False
    assert result["rows"][0]["exit_status"] == "review_required"
    assert result["rows"][1]["overall_status"] == "unknown"


def test_hard_block_gate_stays_blocked_until_order_facts_are_complete():
    blocked = evaluate_hard_block_readiness(
        {
            "status": "partial",
            "queue_model": "queue_not_modeled",
            "partial_fill_model": "partial_fill_not_modeled",
        }
    )
    ready_for_review = evaluate_hard_block_readiness(
        {
            "status": "passed",
            "queue_model": "queue_v1",
            "partial_fill_model": "partial_fill_v1",
        },
        available_fact_fields={
            "order_timestamp",
            "order_status",
            "order_quantity",
            "filled_quantity",
            "queue_evidence",
            "partial_fill_rule",
        },
    )

    assert blocked["status"] == "blocked"
    assert "queue_model_not_implemented" in blocked["blocking_reasons"]
    assert "order_fact_fields_incomplete" in blocked["blocking_reasons"]
    assert blocked["hard_block_enabled"] is False
    assert blocked["hard_block_applied"] is False
    assert ready_for_review["status"] == "ready_for_review"
    assert ready_for_review["hard_block_enabled"] is False


def test_hard_block_gate_keeps_source_capability_blocked_in_evidence():
    result = evaluate_hard_block_readiness(
        {
            "status": "passed",
            "queue_model": "queue_v1",
            "partial_fill_model": "partial_fill_v1",
        },
        available_fact_fields={
            "order_timestamp",
            "order_status",
            "order_quantity",
            "filled_quantity",
            "queue_evidence",
            "partial_fill_rule",
        },
        order_source_status="blocked",
    )

    assert result["status"] == "blocked"
    assert result["order_source_status"] == "blocked"
    assert "order_source_capability_blocked" in result["blocking_reasons"]
    assert result["hard_block_enabled"] is False
