from app.signals.constraints import TRADE_CONSTRAINT_VERSION, evaluate_trade_constraints


def _profile(**quote_overrides):
    quote = {
        "price": 10,
        "pct_change": 2,
        "trade_date": "2026-08-15",
        "amount": 1_000_000,
        "amount_unit": "CNY",
        **quote_overrides,
    }
    return {
        "profile_at": "2026-08-15T15:00:00+08:00",
        "quote": quote,
        "daily_summary": {"latest_close": 10, "latest_date": "2026-08-15"},
    }


def test_trade_constraints_pass_with_explicit_facts_and_order_context():
    result = evaluate_trade_constraints(
        _profile(is_suspended=False, is_limit_up=False, is_limit_down=False),
        context={"requested_quantity": 100, "cash_available": 5000, "order_value": 1000},
    )

    assert result["constraint_version"] == TRADE_CONSTRAINT_VERSION
    assert result["status"] == "passed"
    assert result["is_executable"] is True
    assert result["blocking_reasons"] == []
    assert all(row["status"] in {"passed", "not_checked"} for row in result["checks"])


def test_trade_constraints_do_not_treat_missing_facts_as_executable():
    result = evaluate_trade_constraints(_profile())

    assert result["status"] == "partial"
    assert result["is_executable"] is None
    assert "suspension_status" in result["missing_items"]
    assert "limit_up_status" in result["missing_items"]
    assert "limit_down_status" in result["missing_items"]


def test_trade_constraints_block_explicit_execution_risks():
    result = evaluate_trade_constraints(
        _profile(is_suspended=True, is_limit_up=True),
        context={"requested_quantity": 50, "cash_available": 1000, "order_value": 950},
    )

    assert result["status"] == "blocked"
    assert result["is_executable"] is False
    assert {"suspended", "limit_up", "lot_size", "cash_reserve"}.issubset(set(result["blocking_reasons"]))


def test_trade_constraints_block_without_price():
    result = evaluate_trade_constraints(
        {"quote": {}, "daily_summary": {}},
        context={"is_suspended": False, "is_limit_up": False, "is_limit_down": False},
    )

    assert result["status"] == "blocked"
    assert result["is_executable"] is False
    assert "price_unavailable" in result["blocking_reasons"]


def test_trade_constraints_estimate_capacity_and_slippage():
    result = evaluate_trade_constraints(
        _profile(is_suspended=False, is_limit_up=False, is_limit_down=False),
        context={
            "requested_quantity": 100,
            "cash_available": 5000,
            "order_value": 1000,
            "order_value_unit": "CNY",
        },
    )

    assert result["status"] == "passed"
    assert result["capacity"]["turnover_share"] == 0.001
    assert result["price_reference"]["estimated_slippage_bps"] == 1.0


def test_trade_constraints_block_order_that_consumes_too_much_turnover():
    result = evaluate_trade_constraints(
        _profile(is_suspended=False, is_limit_up=False, is_limit_down=False, amount=10_000),
        context={
            "requested_quantity": 100,
            "cash_available": 5000,
            "order_value": 2000,
            "order_value_unit": "CNY",
        },
    )

    assert result["status"] == "blocked"
    assert result["is_executable"] is False
    assert "liquidity_capacity" in result["blocking_reasons"]
