from __future__ import annotations

import re
from typing import Any


BAOSTOCK_FINANCIAL_SOURCE_ID = "baostock/financial"
BAOSTOCK_FINANCIAL_DATA_VERSION = "baostock-financial-v1"


def _normalize_code(value: Any) -> str:
    match = re.search(r"(\d{6})", str(value or "").strip().upper())
    return match.group(1) if match else ""


def _normalize_period(value: Any) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) < 8:
        return ""
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"


def _period_to_quarter(period: str) -> tuple[int, int]:
    year, month, _day = (int(part) for part in period.split("-"))
    quarter = {3: 1, 6: 2, 9: 3, 12: 4}.get(month)
    if quarter is None:
        raise ValueError(f"Baostock requires a quarter-end report period: {period}")
    return year, quarter


def _baostock_code(stock_code: str) -> str:
    prefix = "sh" if stock_code.startswith(("5", "6", "9")) else "sz"
    return f"{prefix}.{stock_code}"


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _as_percent(value: Any) -> float | None:
    parsed = _as_float(value)
    return parsed * 100 if parsed is not None else None


def _rows(result: Any) -> list[dict[str, Any]]:
    if result is None:
        return []
    try:
        frame = result.get_data()
    except Exception:
        frame = None
    if frame is not None and hasattr(frame, "to_dict"):
        return [dict(row) for row in frame.to_dict("records")]
    if isinstance(frame, list):
        fields = list(getattr(result, "fields", []) or [])
        return [
            dict(zip(fields, row)) if isinstance(row, (list, tuple)) else dict(row)
            for row in frame
        ]
    return []


def _query(bs: Any, method: str, *, code: str, year: int, quarter: int) -> tuple[list[dict[str, Any]], str | None]:
    try:
        result = getattr(bs, method)(code=code, year=year, quarter=quarter)
    except Exception as exc:
        return [], f"{method}: {exc.__class__.__name__}: {exc}"[:500]
    if str(getattr(result, "error_code", "0")) != "0":
        return [], f"{method}: {getattr(result, 'error_msg', 'query failed')}"[:500]
    return _rows(result), None


def _first_row(rows: list[dict[str, Any]], period: str) -> dict[str, Any]:
    for row in rows:
        if _normalize_period(row.get("statDate")) == period:
            return row
    return rows[0] if rows else {}


def _cell_record(
    *,
    stock_code: str,
    report_period: str,
    profit: dict[str, Any],
    growth: dict[str, Any],
    balance: dict[str, Any],
    prior_profit: dict[str, Any],
    source_errors: list[str],
) -> dict[str, Any] | None:
    if not any((profit, growth, balance)):
        return None
    revenue = _as_float(profit.get("MBRevenue"))
    prior_revenue = _as_float(prior_profit.get("MBRevenue"))
    revenue_yoy = (
        ((revenue / prior_revenue) - 1) * 100
        if revenue is not None and prior_revenue not in (None, 0)
        else None
    )
    pub_date = next(
        (str(row.get("pubDate")).strip() for row in (profit, growth, balance) if row.get("pubDate")),
        None,
    )
    return {
        "stock_code": stock_code,
        "report_period": report_period,
        "announce_date": pub_date,
        "ts_code": f"{stock_code}.{('SH' if stock_code.startswith(('5', '6', '9')) else 'SZ')}",
        "roe": _as_percent(profit.get("roeAvg")),
        "grossprofit_margin": _as_percent(profit.get("gpMargin")),
        "netprofit_margin": _as_percent(profit.get("npMargin")),
        "debt_to_assets": _as_percent(balance.get("liabilityToAsset")),
        "revenue_yoy": revenue_yoy,
        "netprofit_yoy": _as_percent(growth.get("YOYPNI")),
        "data_version": BAOSTOCK_FINANCIAL_DATA_VERSION,
        "derivation": {
            "revenue_yoy": {
                "formula": "(MBRevenue_t / MBRevenue_t-4 - 1) * 100",
                "source_fields": ["profit_data.MBRevenue", "prior_year_profit_data.MBRevenue"],
            },
        },
        "source_rows": {
            "profit_data": profit,
            "growth_data": growth,
            "balance_data": balance,
            "prior_year_profit_data": prior_profit,
            "errors": source_errors,
        },
    }


def fetch_baostock_financial_records(
    *,
    report_periods: list[str],
    stock_codes: list[str],
    target_cells: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Fetch exact quarterly gap cells from Baostock."""

    periods = sorted({_normalize_period(value) for value in report_periods if _normalize_period(value)})
    codes = sorted({_normalize_code(value) for value in stock_codes if _normalize_code(value)})
    requested_cells = {
        (_normalize_code(cell.get("stock_code")), _normalize_period(cell.get("report_period")))
        for cell in (target_cells or [])
        if isinstance(cell, dict)
        and _normalize_code(cell.get("stock_code"))
        and _normalize_period(cell.get("report_period"))
    }
    if requested_cells:
        codes = sorted({code for code, _period in requested_cells})
        periods = sorted({period for _code, period in requested_cells})
    expected_cells = requested_cells or {(code, period) for code in codes for period in periods}
    base = {
        "source_id": BAOSTOCK_FINANCIAL_SOURCE_ID,
        "data_version": BAOSTOCK_FINANCIAL_DATA_VERSION,
        "records": [],
        "observed_periods": [],
        "source_no_observation_periods": periods,
        "missing_target_cells": [
            {"stock_code": code, "report_period": period}
            for code, period in sorted(expected_cells)
        ],
        "errors": [],
        "warnings": [],
    }
    try:
        import baostock as bs
    except Exception as exc:
        return {**base, "errors": [{"error": f"{exc.__class__.__name__}: {exc}"[:500]}]}

    login = bs.login()
    if str(getattr(login, "error_code", "0")) != "0":
        return {**base, "errors": [{"error": str(getattr(login, "error_msg", "baostock login failed"))[:500]}]}

    records: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []
    try:
        for stock_code, period in sorted(expected_cells):
            year, quarter = _period_to_quarter(period)
            prior_period = f"{year - 1}-{period[5:]}"
            prior_year, prior_quarter = _period_to_quarter(prior_period)
            provider_code = _baostock_code(stock_code)
            endpoint_errors: list[str] = []
            profit_rows, error = _query(bs, "query_profit_data", code=provider_code, year=year, quarter=quarter)
            if error:
                endpoint_errors.append(error)
            growth_rows, error = _query(bs, "query_growth_data", code=provider_code, year=year, quarter=quarter)
            if error:
                endpoint_errors.append(error)
            balance_rows, error = _query(bs, "query_balance_data", code=provider_code, year=year, quarter=quarter)
            if error:
                endpoint_errors.append(error)
            profit = _first_row(profit_rows, period)
            growth = _first_row(growth_rows, period)
            balance = _first_row(balance_rows, period)
            prior_profit: dict[str, Any] = {}
            if _as_float(profit.get("MBRevenue")) is not None:
                prior_rows, error = _query(
                    bs,
                    "query_profit_data",
                    code=provider_code,
                    year=prior_year,
                    quarter=prior_quarter,
                )
                if error:
                    endpoint_errors.append(error)
                prior_profit = _first_row(prior_rows, prior_period)
            record = _cell_record(
                stock_code=stock_code,
                report_period=period,
                profit=profit,
                growth=growth,
                balance=balance,
                prior_profit=prior_profit,
                source_errors=endpoint_errors,
            )
            if record is not None:
                records.append(record)
            if endpoint_errors:
                warnings.append({
                    "stock_code": stock_code,
                    "report_period": period,
                    "errors": "; ".join(endpoint_errors)[:1000],
                })
    except Exception as exc:
        errors.append({"error": f"{exc.__class__.__name__}: {exc}"[:500]})
    finally:
        try:
            bs.logout()
        except Exception:
            pass

    observed_keys = {(row["stock_code"], row["report_period"]) for row in records}
    observed_periods = sorted({period for _code, period in observed_keys})
    return {
        **base,
        "records": records,
        "observed_periods": observed_periods,
        "source_no_observation_periods": [period for period in periods if period not in observed_periods],
        "missing_target_cells": [
            {"stock_code": code, "report_period": period}
            for code, period in sorted(expected_cells - observed_keys)
        ],
        "errors": errors,
        "warnings": warnings,
    }
