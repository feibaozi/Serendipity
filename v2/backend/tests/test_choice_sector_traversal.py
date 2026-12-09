import time

from app.market_universe.choice_sector_traversal import run_choice_sector_traversal


def _records():
    return [
        {"board_code": "004001", "board_name": "行业一", "kind": "industry_l1"},
        {"board_code": "004001001", "board_name": "行业二", "kind": "industry_l2"},
        {"board_code": "004001001001", "board_name": "行业三", "kind": "industry_l3"},
        {"board_code": "007001", "board_name": "概念一", "kind": "concept_or_style"},
    ]


def test_traversal_accepts_confirmed_empty_without_blocking_other_boards():
    def fetch(record, _trade_date):
        if record["board_code"] == "004001001":
            return [], 10000009, "No data"
        return ["000001", "平安银行"], 0, "Success"

    facts, overrides, summary = run_choice_sector_traversal(
        _records(),
        ["2026-09-09"],
        fetch=fetch,
        stock_master={"000001": {"canonical_name": "平安银行"}},
    )
    assert len(facts) == 4
    assert overrides == {("004001001", "2026-09-09"): "confirmed"}
    assert summary["confirmed_empty_count"] == 1
    assert summary["unresolved_empty_count"] == 0
    assert summary["overall_status"] == "passed"


def test_traversal_retries_transient_board_failure_and_continues():
    attempts = {}

    def fetch(record, _trade_date):
        code = record["board_code"]
        attempts[code] = attempts.get(code, 0) + 1
        if code == "004001001" and attempts[code] == 1:
            return [], 500, "Gateway timeout"
        return ["000001", "平安银行"], 0, "Success"

    facts, _overrides, summary = run_choice_sector_traversal(
        _records(),
        ["2026-09-09"],
        fetch=fetch,
        stock_master={"000001": {"canonical_name": "平安银行"}},
    )
    retried = next(fact for fact in facts if fact["sector_code"] == "004001001")
    assert attempts["004001001"] == 2
    assert retried["source_status"] == "ok"
    assert retried["attempt_count"] == 2
    assert summary["overall_status"] == "passed"


def test_traversal_bounds_retry_count_and_reports_timeout():
    attempts = 0

    def fetch(_record, _trade_date):
        nonlocal attempts
        attempts += 1
        return [], 500, "network connection timeout"

    _facts, _overrides, summary = run_choice_sector_traversal(
        _records()[:1],
        ["2026-09-09"],
        fetch=fetch,
        stock_master={},
        max_retries=3,
    )

    assert attempts == 4
    assert summary["timeout_count"] == 1
    assert summary["max_attempts_per_request"] == 4
    assert summary["overall_status"] == "blocked"


def test_non_control_success_keeps_date_available_when_control_is_empty():
    records = [
        {"board_code": "004001", "board_name": "行业一", "kind": "industry_l1"},
        {"board_code": "004002", "board_name": "行业二", "kind": "industry_l1"},
        {"board_code": "004001001", "board_name": "行业三", "kind": "industry_l2"},
    ]

    def fetch(record, _trade_date):
        if record["board_code"] == "004002":
            return ["000001", "平安银行"], 0, "Success"
        return [], 10000009, "No data"

    _facts, overrides, summary = run_choice_sector_traversal(
        records,
        ["2026-09-09"],
        fetch=fetch,
        stock_master={"000001": {"canonical_name": "平安银行"}},
    )
    assert overrides == {
        ("004001", "2026-09-09"): "confirmed",
        ("004001001", "2026-09-09"): "confirmed",
    }
    assert summary["control_health_by_date"] == {"2026-09-09": False}
    assert summary["overall_status"] == "passed"


def test_traversal_does_not_confirm_empty_when_control_source_is_unavailable():
    def fetch(_record, _trade_date):
        return [], 10000009, "No data"

    _facts, overrides, summary = run_choice_sector_traversal(
        _records(),
        ["2026-09-09"],
        fetch=fetch,
        stock_master={},
    )
    assert overrides == {}
    assert summary["unresolved_empty_count"] == 4
    assert summary["overall_status"] == "blocked"


def test_two_request_workers_preserve_catalog_order():
    def fetch(record, _trade_date):
        time.sleep(0.005)
        return ["000001", "平安银行"], 0, "Success"

    facts, _overrides, summary = run_choice_sector_traversal(
        _records(),
        ["2026-09-09"],
        fetch=fetch,
        stock_master={"000001": {"canonical_name": "平安银行"}},
        request_workers=2,
    )

    assert [fact["sector_code"] for fact in facts] == [
        "004001",
        "004001001",
        "004001001001",
        "007001",
    ]
    assert summary["request_count"] == 4
    assert summary["overall_status"] == "passed"
