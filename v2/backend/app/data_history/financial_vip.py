from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.data_sources.financial_derivation import DERIVED_FINANCIAL_DATA_VERSION, derive_financial_records
from app.data_sources.tushare_client import query_tushare_df, query_tushare_df_paginated


TUSHARE_FINANCIAL_VIP_SOURCE_ID = "tushare/fina_indicator_vip"
TUSHARE_FINANCIAL_VIP_DATA_VERSION = "fina-indicator-vip-v1"
TUSHARE_FINANCIAL_DERIVED_SOURCE_ID = "tushare/income_balancesheet_derived"
TUSHARE_FINANCIAL_DERIVED_DATA_VERSION = DERIVED_FINANCIAL_DATA_VERSION
_VIP_FIELDS = (
    "ts_code",
    "end_date",
    "ann_date",
    "roe",
    "grossprofit_margin",
    "netprofit_margin",
    "debt_to_assets",
    "or_yoy",
    "netprofit_yoy",
)


def _normalize_code(value: Any) -> str:
    match = re.search(r"(\d{6})", str(value or "").strip().upper())
    return match.group(1) if match else ""


def _normalize_period(value: Any) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) < 8:
        return ""
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"


def _ts_code(stock_code: str) -> str:
    if stock_code.startswith("920") or stock_code.startswith(("4", "8")):
        suffix = "BJ"
    elif stock_code.startswith(("5", "6", "9")):
        suffix = "SH"
    else:
        suffix = "SZ"
    return f"{stock_code}.{suffix}"


def _as_period_set(values: list[str] | tuple[str, ...] | set[str]) -> set[str]:
    return {_normalize_period(value) for value in values if _normalize_period(value)}


def fetch_tushare_financial_vip_records(
    *,
    report_periods: list[str],
    stock_codes: list[str],
    target_cells: list[dict[str, Any]] | None = None,
    max_retries: int = 1,
) -> dict[str, Any]:
    """Fetch exact financial indicators once per report period.

    The VIP endpoint is period-oriented. The task filters its complete period
    result to the stocks that actually have a coverage gap before writing it.
    No values are derived or filled here; the response is the exact source
    fact returned by Tushare.
    """

    periods = sorted(_as_period_set(report_periods))
    targets = {_normalize_code(code) for code in stock_codes if _normalize_code(code)}
    requested_cells = {
        (_normalize_code(cell.get("stock_code")), _normalize_period(cell.get("report_period")))
        for cell in (target_cells or [])
        if isinstance(cell, dict)
        and _normalize_code(cell.get("stock_code"))
        and _normalize_period(cell.get("report_period"))
    }
    if requested_cells:
        targets = {code for code, _period in requested_cells}
    safe_retries = max(0, min(int(max_retries), 3))
    records: list[dict[str, Any]] = []
    observed_periods: set[str] = set()
    errors: list[dict[str, str]] = []
    empty_periods: list[str] = []

    for period in periods:
        frame = None
        last_error: Exception | None = None
        for _attempt in range(safe_retries + 1):
            try:
                frame = query_tushare_df_paginated(
                    "fina_indicator_vip",
                    params={"period": period.replace("-", "")},
                    fields=",".join(_VIP_FIELDS),
                    page_size=7000,
                    max_pages=10,
                    dedupe_keys=("ts_code", "end_date"),
                    strict_complete=True,
                )
                last_error = None
                break
            except Exception as exc:
                last_error = exc
        if last_error is not None:
            errors.append(
                {
                    "period": period,
                    "error": f"{last_error.__class__.__name__}: {last_error}"[:500],
                }
            )
            continue
        if frame is None or frame.empty:
            empty_periods.append(period)
            continue

        period_rows = 0
        for raw in frame.to_dict("records"):
            code = _normalize_code(raw.get("ts_code"))
            row_period = _normalize_period(raw.get("end_date"))
            pair = (code, row_period)
            if not code or code not in targets or row_period != period:
                continue
            if requested_cells and pair not in requested_cells:
                continue
            row = dict(raw)
            row.update(
                {
                    "stock_code": code,
                    "report_period": period,
                    "data_version": TUSHARE_FINANCIAL_VIP_DATA_VERSION,
                }
            )
            records.append(row)
            period_rows += 1
        if period_rows:
            observed_periods.add(period)
        else:
            empty_periods.append(period)

    deduped: dict[tuple[str, str], dict[str, Any]] = {}
    for record in records:
        deduped[(str(record["stock_code"]), str(record["report_period"]))] = record
    observed_keys = set(deduped)
    expected_cells = requested_cells or {
        (code, period)
        for period in periods
        for code in sorted(targets)
    }
    missing_target_cells = [
        {"stock_code": code, "report_period": period}
        for code, period in sorted(expected_cells)
        if (code, period) not in observed_keys
    ]
    return {
        "source_id": TUSHARE_FINANCIAL_VIP_SOURCE_ID,
        "data_version": TUSHARE_FINANCIAL_VIP_DATA_VERSION,
        "records": list(deduped.values()),
        "requested_periods": periods,
        "observed_periods": sorted(observed_periods),
        "source_no_observation_periods": sorted(set(empty_periods)),
        "missing_target_cells": missing_target_cells,
        "errors": errors,
        "target_stock_count": len(targets),
    }


def fetch_tushare_financial_statement_derived_records(
    *,
    report_periods: list[str],
    stock_codes: list[str],
    target_cells: list[dict[str, Any]] | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Derive missing indicators from exact Tushare statement facts.

    Statement routes may filter by announcement date. Query through the
    effective as-of date and filter the returned facts back to the requested
    report periods so quarter-end is not mistaken for announcement-end.
    """

    periods = sorted(_as_period_set(report_periods))
    requested_cells = {
        (_normalize_code(cell.get("stock_code")), _normalize_period(cell.get("report_period")))
        for cell in (target_cells or [])
        if isinstance(cell, dict)
        and _normalize_code(cell.get("stock_code"))
        and _normalize_period(cell.get("report_period"))
    }
    targets = requested_cells or {
        (_normalize_code(code), period)
        for code in stock_codes
        if _normalize_code(code)
        for period in periods
    }
    effective_as_of = _normalize_period(as_of) or date.today().isoformat()
    income_fields = "ts_code,ann_date,end_date,total_revenue,revenue,operate_income,total_cogs,oper_cost,n_income_attr_p"
    balance_fields = "ts_code,ann_date,end_date,total_assets,total_liab,total_hldr_eqy_exc_min_int"
    records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    observed_periods: set[str] = set()

    for code in sorted({stock_code for stock_code, _period in targets}):
        code_periods = sorted({period for stock_code, period in targets if stock_code == code})
        if not code_periods:
            continue
        start_period = min(code_periods)
        end_period = max(code_periods)
        statement_start = f"{int(start_period[:4]) - 1}{start_period[4:]}"
        statement_end = effective_as_of.replace("-", "")
        ts_code = _ts_code(code)
        income: list[dict[str, Any]] = []
        balance: list[dict[str, Any]] = []
        for endpoint, fields, target in (
            ("income", income_fields, income),
            ("balancesheet", balance_fields, balance),
        ):
            try:
                frame = query_tushare_df(
                    endpoint,
                    params={
                        "ts_code": ts_code,
                        "start_date": statement_start,
                        "end_date": statement_end,
                    },
                    fields=fields,
                )
                target.extend(frame.to_dict("records"))
            except Exception as exc:
                errors.append(
                    {
                        "stock_code": code,
                        "endpoint": endpoint,
                        "error": f"{exc.__class__.__name__}: {exc}"[:500],
                    }
                )

        derived = derive_financial_records(
            income,
            balance,
            start_period=start_period,
            end_period=end_period,
        )
        for record in derived:
            pair = (str(record.get("stock_code") or code), str(record.get("report_period") or ""))
            if pair not in targets:
                continue
            announce_date = str(record.get("announce_date") or "")[:10]
            if announce_date and announce_date > effective_as_of:
                continue
            record["source_id"] = TUSHARE_FINANCIAL_DERIVED_SOURCE_ID
            record["data_version"] = TUSHARE_FINANCIAL_DERIVED_DATA_VERSION
            records.append(record)
            observed_periods.add(pair[1])

    deduped = {
        (str(record.get("stock_code")), str(record.get("report_period"))): record
        for record in records
    }
    observed_keys = set(deduped)
    missing_target_cells = [
        {"stock_code": code, "report_period": period}
        for code, period in sorted(targets)
        if (code, period) not in observed_keys
    ]
    return {
        "source_id": TUSHARE_FINANCIAL_DERIVED_SOURCE_ID,
        "data_version": TUSHARE_FINANCIAL_DERIVED_DATA_VERSION,
        "records": list(deduped.values()),
        "requested_periods": periods,
        "observed_periods": sorted(observed_periods),
        "source_no_observation_periods": sorted(set(periods) - observed_periods),
        "missing_target_cells": missing_target_cells,
        "errors": errors,
        "warnings": [],
    }
