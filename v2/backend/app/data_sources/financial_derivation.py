"""Derive missing financial indicators from Tushare statement facts."""

from __future__ import annotations

import math
import re
from datetime import date
from typing import Any


DERIVED_FINANCIAL_SOURCE_ID = "tushare/income_balancesheet_derived"
DERIVED_FINANCIAL_DATA_VERSION = "derived-v2"


def _date(value: Any) -> date | None:
    raw = str(value or "").strip()
    digits = re.sub(r"[^0-9]", "", raw)
    if len(digits) >= 8:
        raw = f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _number(record: dict[str, Any], *fields: str) -> float | None:
    for field in fields:
        value = record.get(field)
        if value in (None, ""):
            continue
        try:
            number = float(str(value).replace(",", "").replace("%", "").strip())
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            return number
    return None


def _period(record: dict[str, Any]) -> str | None:
    value = record.get("report_period") or record.get("end_date") or record.get("period")
    parsed = _date(value)
    return parsed.isoformat() if parsed else None


def _announce_date(record: dict[str, Any]) -> str | None:
    parsed = _date(record.get("announce_date") or record.get("ann_date") or record.get("publish_date"))
    return parsed.isoformat() if parsed else None


def _stock_code(*records: dict[str, Any]) -> str | None:
    for record in records:
        value = record.get("stock_code") or record.get("ts_code") or record.get("symbol")
        match = re.search(r"(\d{6})", str(value or ""))
        if match:
            return match.group(1)
    return None


def _stock_name(*records: dict[str, Any]) -> str | None:
    for record in records:
        value = record.get("stock_name") or record.get("name")
        if value not in (None, ""):
            return str(value)
    return None


def _year_ago(period: str) -> str:
    current = _date(period)
    if current is None:
        return ""
    try:
        return current.replace(year=current.year - 1).isoformat()
    except ValueError:
        return current.replace(year=current.year - 1, day=28).isoformat()


def _latest_record(records: list[dict[str, Any]]) -> dict[str, Any]:
    return max(records, key=lambda row: _announce_date(row) or "") if records else {}


def _by_period(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for record in records or []:
        period = _period(record)
        if period:
            grouped.setdefault(period, []).append(record)
    return {period: _latest_record(rows) for period, rows in grouped.items()}


def _growth(current: float | None, previous: float | None) -> float | None:
    if current is None or previous in (None, 0):
        return None
    return round((current / previous - 1) * 100, 6)


def _margin(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return round(numerator / denominator * 100, 6)


def derive_financial_records(
    income_records: list[dict[str, Any]],
    balance_records: list[dict[str, Any]],
    *,
    start_period: str | None = None,
    end_period: str | None = None,
) -> list[dict[str, Any]]:
    """Build normalized-shaped records without pretending they are source indicators.

    Growth fields compare the same reporting period one year earlier. ROE uses
    attributable net income divided by average attributable equity. Every row
    carries the source fields and formulas in ``derivation`` for auditability.
    """

    income_by_period = _by_period(income_records)
    balance_by_period = _by_period(balance_records)
    periods = sorted(set(income_by_period) | set(balance_by_period))
    start = _date(start_period) if start_period else None
    end = _date(end_period) if end_period else None
    output: list[dict[str, Any]] = []

    for period in periods:
        current_period = _date(period)
        if current_period is None or (start and current_period < start) or (end and current_period > end):
            continue
        income = income_by_period.get(period, {})
        balance = balance_by_period.get(period, {})
        previous_period = _year_ago(period)
        previous_income = income_by_period.get(previous_period, {})
        previous_balance = balance_by_period.get(previous_period, {})

        revenue = _number(income, "total_revenue", "revenue", "operate_income")
        previous_revenue = _number(previous_income, "total_revenue", "revenue", "operate_income")
        net_profit = _number(income, "n_income_attr_p", "net_income_attr_p", "netprofit")
        previous_net_profit = _number(previous_income, "n_income_attr_p", "net_income_attr_p", "netprofit")
        # Gross margin requires an operating-cost field. total_cogs may include
        # period expenses, so it is not a semantically safe substitute.
        cost = _number(income, "oper_cost", "operating_cost")
        total_assets = _number(balance, "total_assets", "assets")
        total_liabilities = _number(balance, "total_liab", "total_liabilities", "liabilities")
        equity = _number(balance, "total_hldr_eqy_exc_min_int", "total_hldr_eqy", "total_equity")
        previous_equity = _number(
            previous_balance,
            "total_hldr_eqy_exc_min_int",
            "total_hldr_eqy",
            "total_equity",
        )

        values = {
            "roe": _margin(net_profit, (equity + previous_equity) / 2 if equity is not None and previous_equity is not None else None),
            "grossprofit_margin": _margin(revenue - cost if revenue is not None and cost is not None else None, revenue),
            "netprofit_margin": _margin(net_profit, revenue),
            "debt_to_assets": _margin(total_liabilities, total_assets),
            "revenue_yoy": _growth(revenue, previous_revenue),
            "netprofit_yoy": _growth(net_profit, previous_net_profit),
        }
        if not any(value is not None for value in values.values()):
            continue

        income_ann = _announce_date(income)
        balance_ann = _announce_date(balance)
        announce_dates = [value for value in (income_ann, balance_ann) if value]
        output.append(
            {
                "stock_code": _stock_code(income, balance),
                "stock_name": _stock_name(income, balance),
                "ts_code": income.get("ts_code") or balance.get("ts_code"),
                "report_period": period,
                "announce_date": max(announce_dates) if announce_dates else None,
                **values,
                "data_version": DERIVED_FINANCIAL_DATA_VERSION,
                "derivation": {
                    "source_id": DERIVED_FINANCIAL_SOURCE_ID,
                    "endpoints": ["income", "balancesheet"],
                    "growth_basis": "same_report_period_previous_year",
                    "roe_formula": "n_income_attr_p / average(total_hldr_eqy_exc_min_int_current_previous) * 100",
                    "grossprofit_margin_formula": "(revenue - oper_cost) / revenue * 100",
                    "grossprofit_cost_fields": ["oper_cost", "operating_cost"],
                    "debt_to_assets_formula": "total_liab / total_assets * 100",
                    "revenue_fields": ["total_revenue", "revenue", "operate_income"],
                    "netprofit_fields": ["n_income_attr_p", "net_income_attr_p", "netprofit"],
                    "raw_period_inputs": {
                        "income": income,
                        "balancesheet": balance,
                    },
                },
            }
        )
    return output
