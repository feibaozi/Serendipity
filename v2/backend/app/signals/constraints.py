from __future__ import annotations

from typing import Any


TRADE_CONSTRAINT_VERSION = "trade_constraint_rule_v1"
DEFAULT_TRADE_CONSTRAINT_POLICY = {
    "allow_limit_up": False,
    "allow_limit_down": False,
    "reserve_cash_ratio": 0.10,
    "lot_size": 100,
    "pricing_mode": "raw",
    "slippage_bps": 0,
    "capacity_warning_share": 0.05,
    "capacity_block_share": 0.10,
    "slippage_proxy_max_bps": 100,
}


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _flag(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "y", "是", "停牌", "涨停", "跌停"}:
        return True
    if normalized in {"0", "false", "no", "n", "否", "正常", "未停牌"}:
        return False
    return None


def _first_value(*sources: dict[str, Any] | None, keys: tuple[str, ...]) -> tuple[Any, str | None]:
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in keys:
            value = source.get(key)
            if value not in (None, ""):
                return value, key
    return None, None


def _check(
    check_id: str,
    label: str,
    status: str,
    observed: Any,
    expected: Any,
    rule: str,
    source_field: str | None,
) -> dict[str, Any]:
    return {
        "check_id": check_id,
        "label": label,
        "status": status,
        "observed": observed,
        "expected": expected,
        "rule": rule,
        "source_field": source_field,
        "source_refs": [source_field] if source_field else [],
    }


def evaluate_trade_constraints(
    profile: dict[str, Any] | None,
    *,
    context: dict[str, Any] | None = None,
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate research-only trade constraints without placing or simulating orders.

    Explicit facts can block a candidate. Missing facts remain partial/unknown so
    the UI never presents an unverified stock as executable.
    """
    profile = profile or {}
    context = context or {}
    configured_policy = {**DEFAULT_TRADE_CONSTRAINT_POLICY, **(policy or {})}
    quote = profile.get("quote") if isinstance(profile.get("quote"), dict) else {}
    daily = profile.get("daily_summary") if isinstance(profile.get("daily_summary"), dict) else {}
    latest_daily = (daily.get("recent_rows") or [{}])[0]
    if not isinstance(latest_daily, dict):
        latest_daily = {}

    checks: list[dict[str, Any]] = []
    blocking_reasons: list[str] = []
    warning_reasons: list[str] = []
    missing_items: list[str] = []
    not_checked_items: list[str] = []

    quote_price, quote_price_field = _first_value(
        context,
        quote,
        keys=("requested_price", "price", "last", "latest_price"),
    )
    daily_close, daily_close_field = _first_value(daily, latest_daily, keys=("latest_close", "close"))
    price = _number(quote_price if quote_price not in (None, "") else daily_close)
    price_source = (
        f"context.{quote_price_field}" if quote_price not in (None, "") and quote_price_field else
        f"profile.quote.{quote_price_field}" if quote_price not in (None, "") and quote_price_field else
        f"profile.daily_summary.{daily_close_field}" if daily_close_field else None
    )
    price_status = "passed" if price is not None and price > 0 else "blocked"
    checks.append(
        _check(
            "price_available",
            "价格可用",
            price_status,
            price,
            "> 0",
            "必须存在正数的原始价格或最近收盘价",
            price_source,
        )
    )

    if price_status == "blocked":
        blocking_reasons.append("price_unavailable")

    quote_date, quote_date_field = _first_value(
        context,
        quote,
        daily,
        latest_daily,
        keys=("trade_date", "date", "latest_date", "as_of"),
    )
    date_status = "passed" if quote_date else "warning"
    checks.append(
        _check(
            "price_date",
            "价格日期",
            date_status,
            quote_date,
            "需要可追溯的交易日",
            "价格必须能关联到交易日，避免把无日期报价当成历史事实",
            f"context.{quote_date_field}" if quote_date_field and context.get(quote_date_field) else (
                f"profile.quote.{quote_date_field}" if quote_date_field and quote.get(quote_date_field) else
                f"profile.daily_summary.{quote_date_field}" if quote_date_field else None
            ),
        )
    )
    if not quote_date:
        warning_reasons.append("price_date_missing")
        missing_items.append("price_date")

    suspended_raw, suspended_field = _first_value(
        context,
        quote,
        keys=("is_suspended", "suspended", "suspend_flag", "suspend_status"),
    )
    suspended = _flag(suspended_raw)
    if suspended is True:
        suspension_status = "blocked"
        blocking_reasons.append("suspended")
    elif suspended is False:
        suspension_status = "passed"
    else:
        suspension_status = "warning"
        warning_reasons.append("suspension_status_unknown")
        missing_items.append("suspension_status")
    checks.append(
        _check(
            "suspension",
            "停牌状态",
            suspension_status,
            suspended,
            "明确为未停牌",
            "有明确停牌事实时阻断；没有事实时待核验，不做猜测",
            f"context.{suspended_field}" if suspended_field and context.get(suspended_field) is not None else (
                f"profile.quote.{suspended_field}" if suspended_field else None
            ),
        )
    )

    limit_up_raw, limit_up_field = _first_value(context, quote, keys=("is_limit_up", "limit_up"))
    limit_down_raw, limit_down_field = _first_value(context, quote, keys=("is_limit_down", "limit_down"))
    limit_up = _flag(limit_up_raw)
    limit_down = _flag(limit_down_raw)
    pct_change = _number(quote.get("pct_change") if quote.get("pct_change") not in (None, "") else daily.get("latest_pct_change"))

    if limit_up is None and pct_change is not None and pct_change >= 9.8:
        limit_up_status = "warning"
        limit_up_observed = {"derived_from_pct_change": pct_change}
        warning_reasons.append("possible_limit_up_requires_confirmation")
        missing_items.append("limit_up_confirmation")
    elif limit_up is True and not bool(configured_policy["allow_limit_up"]):
        limit_up_status = "blocked"
        limit_up_observed = True
        blocking_reasons.append("limit_up")
    elif limit_up is False or bool(configured_policy["allow_limit_up"]):
        limit_up_status = "passed"
        limit_up_observed = limit_up
    else:
        limit_up_status = "warning"
        limit_up_observed = None
        warning_reasons.append("limit_up_status_unknown")
        missing_items.append("limit_up_status")
    checks.append(
        _check(
            "limit_up",
            "涨停限制",
            limit_up_status,
            limit_up_observed,
            "未涨停，或策略明确允许涨停成交",
            "明确涨停且策略不允许时阻断；仅凭涨跌幅只能提示待核验",
            f"context.{limit_up_field}" if limit_up_field and context.get(limit_up_field) is not None else (
                f"profile.quote.{limit_up_field}" if limit_up_field else "profile.quote.pct_change"
            ),
        )
    )

    if limit_down is True and not bool(configured_policy["allow_limit_down"]):
        limit_down_status = "blocked"
        blocking_reasons.append("limit_down")
    elif limit_down is False or bool(configured_policy["allow_limit_down"]):
        limit_down_status = "passed"
    else:
        limit_down_status = "warning"
        warning_reasons.append("limit_down_status_unknown")
        missing_items.append("limit_down_status")
    checks.append(
        _check(
            "limit_down",
            "跌停限制",
            limit_down_status,
            limit_down,
            "未跌停，或策略明确允许跌停成交",
            "明确跌停且策略不允许时阻断；没有事实时待核验",
            f"context.{limit_down_field}" if limit_down_field and context.get(limit_down_field) is not None else (
                f"profile.quote.{limit_down_field}" if limit_down_field else None
            ),
        )
    )

    requested_quantity = _number(context.get("requested_quantity"))
    lot_size = max(1, int(_number(configured_policy.get("lot_size")) or 100))
    if requested_quantity is None:
        lot_status = "not_checked"
        not_checked_items.append("lot_size")
    elif requested_quantity <= 0 or requested_quantity % lot_size != 0:
        lot_status = "blocked"
        blocking_reasons.append("lot_size")
    else:
        lot_status = "passed"
    checks.append(
        _check(
            "lot_size",
            "交易数量",
            lot_status,
            requested_quantity,
            f"正数且为 {lot_size} 股的整数倍",
            "只有提供下单数量时检查 A 股整手规则",
            "context.requested_quantity" if requested_quantity is not None else None,
        )
    )

    cash_available = _number(context.get("cash_available"))
    order_value = _number(context.get("order_value"))
    if order_value is None and requested_quantity is not None and price is not None:
        order_value = requested_quantity * price
    if cash_available is None or order_value is None:
        cash_status = "not_checked"
        not_checked_items.append("cash")
    else:
        reserve_ratio = max(0.0, min(1.0, float(configured_policy["reserve_cash_ratio"])))
        spendable_cash = cash_available * (1 - reserve_ratio)
        cash_status = "passed" if order_value <= spendable_cash else "blocked"
        if cash_status == "blocked":
            blocking_reasons.append("cash_reserve")
    checks.append(
        _check(
            "cash_reserve",
            "现金保留",
            cash_status,
            {"cash_available": cash_available, "order_value": order_value},
            f"订单金额不超过可用现金的 {1 - float(configured_policy['reserve_cash_ratio']):.0%}",
            "保留默认现金比例，只有提供资金与订单金额时检查",
            "context.cash_available/context.order_value" if cash_available is not None or order_value is not None else None,
        )
    )

    turnover_amount, turnover_field = _first_value(
        context,
        quote,
        latest_daily,
        keys=("turnover_amount", "amount"),
    )
    turnover_amount_value = _number(turnover_amount)
    turnover_unit, turnover_unit_field = _first_value(
        context,
        quote,
        latest_daily,
        keys=("amount_unit", "turnover_unit", "value_unit"),
    )
    order_value_unit = context.get("order_value_unit") or turnover_unit
    capacity_observed = {
        "order_value": order_value,
        "order_value_unit": order_value_unit,
        "turnover_amount": turnover_amount_value,
        "turnover_unit": turnover_unit,
    }
    turnover_share: float | None = None
    estimated_slippage_bps: float | None = None
    capacity_source = f"profile.quote.{turnover_field}" if turnover_field else None
    unit_is_known = str(order_value_unit or "").upper() in {"CNY", "RMB", "YUAN"} and str(turnover_unit or "").upper() in {"CNY", "RMB", "YUAN"}
    if order_value is None:
        capacity_status = "not_checked"
        not_checked_items.extend(["liquidity_capacity", "slippage_estimate"])
    elif turnover_amount_value is None or turnover_amount_value <= 0:
        capacity_status = "warning"
        warning_reasons.append("turnover_amount_missing")
        missing_items.append("turnover_amount")
    elif not unit_is_known:
        capacity_status = "warning"
        warning_reasons.append("turnover_amount_unit_unknown")
        missing_items.append("turnover_amount_unit")
    else:
        turnover_share = order_value / turnover_amount_value
        warning_share = max(0.0, float(configured_policy["capacity_warning_share"]))
        block_share = max(warning_share, float(configured_policy["capacity_block_share"]))
        if turnover_share > block_share:
            capacity_status = "blocked"
            blocking_reasons.append("liquidity_capacity")
        elif turnover_share > warning_share:
            capacity_status = "warning"
            warning_reasons.append("liquidity_capacity_high")
        else:
            capacity_status = "passed"
        estimated_slippage_bps = round(
            min(
                float(configured_policy["slippage_proxy_max_bps"]),
                max(0.0, turnover_share / block_share) * float(configured_policy["slippage_proxy_max_bps"]),
            ),
            2,
        )
    checks.append(
        _check(
            "liquidity_capacity",
            "成交容量",
            capacity_status,
            {**capacity_observed, "turnover_share": turnover_share},
            f"订单金额不超过成交额的 {float(configured_policy['capacity_block_share']):.0%}",
            "使用订单金额/最近成交额作为容量代理；金额单位未知时不计算比例",
            f"context.{turnover_field}" if turnover_field and context.get(turnover_field) is not None else capacity_source,
        )
    )
    if estimated_slippage_bps is not None:
        slippage_status = "passed"
        slippage_observed = {
            "estimated_slippage_bps": estimated_slippage_bps,
            "method": "turnover_share_proxy",
        }
        slippage_source = "derived:order_value/turnover_amount"
    else:
        slippage_status = "not_checked" if order_value is None else "warning"
        slippage_observed = {"estimated_slippage_bps": None, "method": "turnover_share_proxy"}
        slippage_source = None
        if order_value is not None:
            warning_reasons.append("slippage_estimate_unavailable")
            missing_items.append("slippage_estimate")
    checks.append(
        _check(
            "slippage_estimate",
            "滑点估算",
            slippage_status,
            slippage_observed,
            f"仅作容量代理，最高 {float(configured_policy['slippage_proxy_max_bps']):.0f} bps",
            "按订单金额占成交额比例生成估算，不修改原始价格，也不代表盘口成交",
            slippage_source or (f"context.{turnover_unit_field}" if turnover_unit_field else None),
        )
    )

    if any(check["status"] == "blocked" for check in checks):
        status = "blocked"
        is_executable: bool | None = False
    elif any(check["status"] in {"warning", "not_checked"} for check in checks):
        status = "partial"
        is_executable = None
    else:
        status = "passed"
        is_executable = True

    return {
        "constraint_version": TRADE_CONSTRAINT_VERSION,
        "status": status,
        "is_executable": is_executable,
        "blocking_reasons": list(dict.fromkeys(blocking_reasons)),
        "warning_reasons": list(dict.fromkeys(warning_reasons)),
        "missing_items": list(dict.fromkeys(missing_items)),
        "not_checked_items": list(dict.fromkeys(not_checked_items)),
        "checks": checks,
        "policy": configured_policy,
        "price_reference": {
            "value": price,
            "source_field": price_source,
            "pricing_mode": configured_policy["pricing_mode"],
            "slippage_bps": configured_policy["slippage_bps"],
            "estimated_slippage_bps": estimated_slippage_bps,
            "slippage_method": "turnover_share_proxy" if estimated_slippage_bps is not None else None,
        },
        "capacity": {
            "order_value": order_value,
            "order_value_unit": order_value_unit,
            "turnover_amount": turnover_amount_value,
            "turnover_unit": turnover_unit,
            "turnover_share": turnover_share,
            "source_field": capacity_source,
        },
        "disclaimer": "这是研究层交易约束预检，不是下单指令；缺失事实不会被默认为可交易。",
    }
