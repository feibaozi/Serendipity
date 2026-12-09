from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.data_history.exceptions import list_confirmed_financial_exemption_cells
from app.data_history.trade_calendar import OFFICIAL_HISTORY_START_DATE

FINANCIAL_PERIOD_RULE_SOURCE = "system/financial_period_rule"
FINANCIAL_RULE_VERSION = "v1.1"
FINANCIAL_CORE_FIELDS = (
    "roe",
    "revenue_yoy",
    "netprofit_yoy",
    "grossprofit_margin",
    "debt_to_assets",
)
_FAILED_QUALITY_STATUSES = {"fail", "failed", "invalid", "rejected"}
_SOURCE_PRIORITY = {
    "tushare/fina_indicator_vip": 400,
    "tushare/fina_indicator": 350,
    "baostock/financial": 250,
    "tushare/income_balancesheet_derived": 100,
    "router/financial_merged": 50,
}
_FINANCIAL_INSTITUTION_TOKENS = (
    "银行",
    "证券",
    "保险",
    "多元金融",
    "bank",
    "broker",
    "insurance",
)


def _as_date(value: str | date | None, *, field_name: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}: {value!r}") from exc


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _official_financial_start_period() -> date:
    """Return the first quarter-end inside the official two-year timeline."""

    configured_start = _as_date(OFFICIAL_HISTORY_START_DATE, field_name="official_history_start")
    for year in range(configured_start.year, configured_start.year + 2):
        for month, day in ((3, 31), (6, 30), (9, 30), (12, 31)):
            period = date(year, month, day)
            if period >= configured_start:
                return period
    raise ValueError("official history start has no financial quarter-end")


def _period_definitions(start_year: int, end_year: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for year in range(start_year, end_year + 1):
        rows.extend(
            [
                {"report_period": date(year, 3, 31).isoformat(), "period_type": "q1", "expected_due_date": date(year, 4, 30).isoformat()},
                {"report_period": date(year, 6, 30).isoformat(), "period_type": "h1", "expected_due_date": date(year, 8, 31).isoformat()},
                {"report_period": date(year, 9, 30).isoformat(), "period_type": "q3", "expected_due_date": date(year, 10, 31).isoformat()},
                {"report_period": date(year, 12, 31).isoformat(), "period_type": "fy", "expected_due_date": date(year + 1, 4, 30).isoformat()},
            ]
        )
    return rows


def ensure_default_financial_periods(
    *,
    as_of: str | date | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> dict[str, int]:
    effective_as_of = _as_date(as_of, field_name="as_of") or _today()
    init_db()
    conn = get_conn()
    try:
        bounds = conn.execute(
            "SELECT MIN(report_period) AS min_period, MAX(report_period) AS max_period "
            "FROM stock_financial_v2"
        ).fetchone()
        calendar_bounds = conn.execute(
            "SELECT MIN(report_period) AS min_period, MAX(report_period) AS max_period "
            "FROM financial_period_calendar_v2"
        ).fetchone()
    finally:
        conn.close()
    min_year = int(str(bounds["min_period"])[:4]) if bounds and bounds["min_period"] else None
    max_year = int(str(bounds["max_period"])[:4]) if bounds and bounds["max_period"] else None
    calendar_min_year = (
        int(str(calendar_bounds["min_period"])[:4])
        if calendar_bounds and calendar_bounds["min_period"]
        else None
    )
    first_year = start_year or calendar_min_year or min_year or effective_as_of.year - 5
    last_year = end_year or max(effective_as_of.year + 1, max_year + 1 if max_year else effective_as_of.year + 1)
    if first_year > last_year:
        raise ValueError("financial calendar start_year must be <= end_year")

    now = datetime.now(timezone.utc).isoformat()
    payload: list[dict[str, Any]] = []
    for row in _period_definitions(first_year, last_year):
        raw_json = json.dumps(row, ensure_ascii=False, sort_keys=True)
        payload.append(
            {
                **row,
                "is_required": 1,
                "rule_version": FINANCIAL_RULE_VERSION,
                "source_id": FINANCIAL_PERIOD_RULE_SOURCE,
                "fetched_at": now,
                "data_version": "v0",
                "quality_status": "passed",
                "raw_hash": hashlib.sha256(raw_json.encode("utf-8")).hexdigest(),
                "raw_json": raw_json,
            }
        )

    conn = get_conn()
    try:
        before = conn.execute(
            "SELECT COUNT(*) AS count FROM financial_period_calendar_v2"
        ).fetchone()["count"]
        conn.executemany(
            """
            INSERT INTO financial_period_calendar_v2
            (report_period, period_type, expected_due_date, is_required, rule_version,
             source_id, fetched_at, data_version, quality_status, raw_hash, raw_json)
            VALUES
            (:report_period, :period_type, :expected_due_date, :is_required, :rule_version,
             :source_id, :fetched_at, :data_version, :quality_status, :raw_hash, :raw_json)
            ON CONFLICT(report_period, period_type, source_id) DO UPDATE SET
                expected_due_date=excluded.expected_due_date,
                is_required=excluded.is_required,
                rule_version=excluded.rule_version,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_hash=excluded.raw_hash,
                raw_json=excluded.raw_json
            """,
            payload,
        )
        conn.commit()
        after = conn.execute(
            "SELECT COUNT(*) AS count FROM financial_period_calendar_v2"
        ).fetchone()["count"]
    finally:
        conn.close()
    return {"inserted_count": max(0, after - before), "period_count": len(payload)}


def list_financial_period_calendar(
    *,
    as_of: str | date | None = None,
    start_period: str | date | None = None,
    end_period: str | date | None = None,
    limit: int = 100,
    ensure_period_calendar: bool = True,
) -> list[dict[str, Any]]:
    effective_as_of = _as_date(as_of, field_name="as_of") or _today()
    if ensure_period_calendar:
        ensure_default_financial_periods(as_of=effective_as_of)
    clauses = ["is_required=1", "expected_due_date<=?"]
    params: list[Any] = [effective_as_of.isoformat()]
    start = _as_date(start_period, field_name="start_period") or _official_financial_start_period()
    end = _as_date(end_period, field_name="end_period")
    if start:
        clauses.append("report_period>=?")
        params.append(start.isoformat())
    if end:
        clauses.append("report_period<=?")
        params.append(end.isoformat())
    params.append(max(1, min(int(limit), 1000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT report_period, period_type, expected_due_date, is_required, rule_version, "
            "source_id, fetched_at, data_version, quality_status "
            "FROM financial_period_calendar_v2 "
            f"WHERE {' AND '.join(clauses)} ORDER BY report_period DESC LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _eligible_stocks(*, as_of: date, stock_code: str | None = None) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT stock_code, stock_name, industry, list_status, list_date, source_id "
            "FROM stock_basic_v2 ORDER BY stock_code, source_id"
        ).fetchall()
    finally:
        conn.close()

    selected: dict[str, dict[str, Any]] = {}
    excluded_statuses = {"d", "delisted", "退市", "终止上市"}
    requested = str(stock_code or "").strip()
    for row in rows:
        code = str(row["stock_code"] or "").strip()
        status = str(row["list_status"] or "").strip().lower()
        if not code or (requested and code != requested) or status in excluded_statuses:
            continue
        list_date = None
        if row["list_date"]:
            try:
                list_date = _as_date(row["list_date"], field_name="list_date")
            except ValueError:
                pass
        if list_date and list_date > as_of:
            continue
        current = selected.get(code)
        if current is None or (not current.get("stock_name") and row["stock_name"]):
            selected[code] = {
                "stock_code": code,
                "stock_name": row["stock_name"],
                "industry": row["industry"],
                "list_date": list_date.isoformat() if list_date else None,
                "source_id": row["source_id"],
            }
    return list(selected.values())


def _required_fields_for_stock(stock: dict[str, Any]) -> tuple[str, ...]:
    identity = " ".join(
        str(stock.get(key) or "").strip().lower()
        for key in ("industry", "stock_name")
    )
    if any(token in identity for token in _FINANCIAL_INSTITUTION_TOKENS):
        return tuple(field for field in FINANCIAL_CORE_FIELDS if field != "grossprofit_margin")
    return FINANCIAL_CORE_FIELDS


def _financial_period_applies_to_stock(
    stock: dict[str, Any],
    period: dict[str, Any],
) -> bool:
    """Exclude report periods whose disclosure deadline predates listing.

    A newly listed stock cannot be held responsible for a report that was
    already due before it entered the public market. Periods whose deadline
    falls on or after the listing date remain in scope because the company
    should then be observable through the listed-company reporting channel.
    """
    list_date = _as_date(stock.get("list_date"), field_name="list_date")
    due_date = _as_date(period.get("expected_due_date"), field_name="expected_due_date")
    return not list_date or not due_date or due_date >= list_date


def _record_score(
    row: dict[str, Any],
    *,
    as_of: date,
    required_fields: tuple[str, ...],
) -> tuple[int, int, int, int, str]:
    try:
        announce_date = _as_date(row.get("announce_date"), field_name="announce_date")
    except ValueError:
        announce_date = None
    announced = int(bool(announce_date and announce_date <= as_of))
    field_count = sum(row.get(field) is not None for field in required_fields)
    quality_ok = int(str(row.get("quality_status") or "").lower() not in _FAILED_QUALITY_STATUSES)
    source_id = str(row.get("source_id") or "")
    source_priority = _SOURCE_PRIORITY.get(source_id, 200)
    return announced, field_count, quality_ok, source_priority, str(row.get("fetched_at") or "")


def _cell_status(
    rows: list[dict[str, Any]],
    *,
    as_of: date,
    required_fields: tuple[str, ...],
) -> tuple[str, dict[str, Any] | None, list[str], str]:
    if not rows:
        return "missing_overdue", None, list(required_fields), "no_record"

    selected = max(rows, key=lambda row: _record_score(row, as_of=as_of, required_fields=required_fields))
    eligible_rows: list[dict[str, Any]] = []
    for row in rows:
        try:
            announce_date = _as_date(row.get("announce_date"), field_name="announce_date")
        except ValueError:
            announce_date = None
        quality = str(row.get("quality_status") or "").lower()
        if announce_date and announce_date <= as_of and quality not in _FAILED_QUALITY_STATUSES:
            eligible_rows.append(row)

    # A coverage cell can be assembled from multiple accepted providers. A
    # whole-row winner would hide fields supplied by a supplemental source.
    merged = dict(selected)
    field_sources: dict[str, str] = {}
    for field in required_fields:
        candidates = [row for row in eligible_rows if row.get(field) is not None]
        if not candidates:
            continue
        provider = max(candidates, key=lambda row: _record_score(row, as_of=as_of, required_fields=(field,)))
        merged[field] = provider.get(field)
        field_sources[field] = str(provider.get("source_id") or "")
    if field_sources:
        sources = sorted({value for value in field_sources.values() if value})
        merged["source_id"] = "+".join(sources)
        merged["source_ids"] = sources
        merged["field_sources"] = field_sources
    dated_rows = []
    for row in eligible_rows:
        try:
            row_date = _as_date(row.get("announce_date"), field_name="announce_date")
        except ValueError:
            row_date = None
        if row_date:
            dated_rows.append((row_date, row))
    if dated_rows:
        merged["announce_date"] = max(dated_rows, key=lambda item: item[0])[1].get("announce_date")

    missing_fields = [field for field in required_fields if merged.get(field) is None]
    try:
        announce_date = _as_date(merged.get("announce_date"), field_name="announce_date")
    except ValueError:
        announce_date = None
    quality = str(merged.get("quality_status") or "").lower()
    if announce_date and announce_date <= as_of and not missing_fields and quality not in _FAILED_QUALITY_STATUSES:
        return "reported_usable", merged, [], "usable"
    reasons: list[str] = []
    if not announce_date:
        reasons.append("announce_date_missing")
    elif announce_date > as_of:
        reasons.append("announce_date_after_as_of")
    if missing_fields:
        reasons.append("required_fields_missing")
    if quality in _FAILED_QUALITY_STATUSES:
        reasons.append("quality_status_failed")
    return "reported_incomplete", merged, missing_fields, ",".join(reasons) or "record_not_usable"

def get_financial_coverage(
    *,
    as_of: str | date | None = None,
    start_period: str | date | None = None,
    end_period: str | date | None = None,
    stock_code: str | None = None,
    detail_limit: int = 100,
    ensure_period_calendar: bool = True,
) -> dict[str, Any]:
    effective_as_of = _as_date(as_of, field_name="as_of") or _today()
    start = _as_date(start_period, field_name="start_period")
    end = _as_date(end_period, field_name="end_period")
    if start and end and start > end:
        raise ValueError("start_period must be <= end_period")
    if ensure_period_calendar:
        ensure_default_financial_periods(as_of=effective_as_of)
    periods = list_financial_period_calendar(
        as_of=effective_as_of,
        start_period=start,
        end_period=end,
        limit=1000,
        ensure_period_calendar=False,
    )
    stocks = _eligible_stocks(as_of=effective_as_of, stock_code=stock_code)
    base = {
        "as_of": effective_as_of.isoformat(),
        "rule_version": FINANCIAL_RULE_VERSION,
        "required_fields": list(FINANCIAL_CORE_FIELDS),
        "field_rules": {
            "grossprofit_margin": {
                "default": "required",
                "financial_institution": "optional",
                "reason": "gross margin is not a universal applicable metric for banks, securities firms, and insurers",
            },
        },
        "universe_source": "stock_basic_v2",
        "due_report_period_count": len(periods),
        "report_periods": periods,
    }
    if not stocks:
        return {
            **base,
            "universe_ready": False,
            "universe_status": "stock_universe_missing",
            "eligible_stock_count": 0,
            "expected_cell_count": 0,
            "usable_cell_count": 0,
            "reported_incomplete_count": 0,
            "missing_overdue_count": 0,
            "source_failed_count": 0,
            "coverage_pct": None,
            "effective_coverage_pct": None,
            "raw_coverage_pct": None,
            "field_completeness_pct": None,
            "raw_field_completeness_pct": None,
            "raw_expected_cell_count": 0,
            "raw_usable_cell_count": 0,
            "confirmed_exception_field_count": 0,
            "confirmed_exception_cell_count": 0,
            "confirmed_exception_stock_codes": [],
            "latest_announce_date": None,
            "latest_fetched_at": None,
            "detail_count": 0,
            "unresolved_gap_count": 0,
            "raw_unresolved_gap_count": 0,
            "gap_stock_count": 0,
            "gap_stock_codes": [],
            "missing_overdue_stock_codes": [],
            "missing_field_counts": {},
            "details": [],
            "details_truncated": False,
            "coverage_status": "stock_universe_missing",
            "quality_note": "stock_basic_v2 has no usable stock universe; coverage is not calculated.",
        }

    period_ids = [str(row["report_period"]) for row in periods]
    rows_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
    if period_ids:
        init_db()
        conn = get_conn()
        try:
            placeholders = ",".join("?" for _ in period_ids)
            rows = conn.execute(
                "SELECT * FROM stock_financial_v2 "
                f"WHERE report_period IN ({placeholders})",
                period_ids,
            ).fetchall()
            for row in rows:
                item = dict(row)
                rows_by_key.setdefault((str(item["stock_code"]), str(item["report_period"])), []).append(item)
        finally:
            conn.close()

    period_meta = {str(row["report_period"]): row for row in periods}
    confirmed_exemption_cells = {
        (
            str(item.get("stock_code") or "").strip(),
            str(item.get("report_period") or "").strip(),
            str(item.get("field") or "").strip(),
        ): item
        for item in list_confirmed_financial_exemption_cells()
        if item.get("stock_code") and item.get("report_period") and item.get("field")
    }
    statuses = {"reported_usable": 0, "reported_incomplete": 0, "missing_overdue": 0, "source_failed": 0, "not_due": 0}
    raw_statuses = dict(statuses)
    details: list[dict[str, Any]] = []
    raw_field_total = 0
    raw_field_present = 0
    field_total = 0
    field_present = 0
    applicable_stock_count = 0
    not_applicable_cell_count = 0
    fully_excluded_stock_codes: list[str] = []
    gap_stock_codes: set[str] = set()
    missing_overdue_stock_codes: set[str] = set()
    missing_field_counts: dict[str, int] = {}
    raw_missing_field_counts: dict[str, int] = {}
    confirmed_exception_field_count = 0
    confirmed_exception_cells: set[tuple[str, str]] = set()
    confirmed_exception_stock_codes: set[str] = set()
    raw_expected_count = 0
    expected_count = 0
    latest_announce: date | None = None
    latest_fetched_at: str | None = None

    for stock in stocks:
        applicable_periods = [
            period for period in periods
            if _financial_period_applies_to_stock(stock, period)
        ]
        not_applicable_cell_count += len(periods) - len(applicable_periods)
        if applicable_periods:
            applicable_stock_count += 1
        else:
            fully_excluded_stock_codes.append(str(stock.get("stock_code") or ""))
        for period in applicable_periods:
            report_period = str(period["report_period"])
            required_fields = _required_fields_for_stock(stock)
            stock_code = str(stock["stock_code"])
            exception_fields = {
                field
                for field in required_fields
                if (stock_code, report_period, field) in confirmed_exemption_cells
            }
            confirmed_exception_field_count += len(exception_fields)
            if exception_fields:
                confirmed_exception_cells.add((stock_code, report_period))
                confirmed_exception_stock_codes.add(stock_code)

            raw_expected_count += 1
            raw_status, raw_selected, raw_missing_fields, _ = _cell_status(
                rows_by_key.get((stock["stock_code"], report_period), []),
                as_of=effective_as_of,
                required_fields=required_fields,
            )
            raw_statuses[raw_status] += 1
            raw_expected_fields = required_fields
            raw_field_total += len(raw_expected_fields)
            raw_field_present += len(raw_expected_fields) - len(raw_missing_fields)
            for field in raw_missing_fields:
                raw_missing_field_counts[field] = raw_missing_field_counts.get(field, 0) + 1

            effective_fields = tuple(field for field in required_fields if field not in exception_fields)
            if not effective_fields:
                continue
            expected_count += 1
            field_total += len(effective_fields)
            status, selected, missing_fields, reason = _cell_status(
                rows_by_key.get((stock["stock_code"], report_period), []),
                as_of=effective_as_of,
                required_fields=effective_fields,
            )
            statuses[status] += 1
            if status != "reported_usable":
                gap_stock_codes.add(str(stock["stock_code"]))
            if status == "missing_overdue":
                missing_overdue_stock_codes.add(str(stock["stock_code"]))
            for field in missing_fields:
                missing_field_counts[field] = missing_field_counts.get(field, 0) + 1
            if selected:
                field_present += len(effective_fields) - len(missing_fields)
                try:
                    announce_date = _as_date(selected.get("announce_date"), field_name="announce_date")
                except ValueError:
                    announce_date = None
                if announce_date and announce_date <= effective_as_of:
                    latest_announce = max(latest_announce or announce_date, announce_date)
                fetched_at = str(selected.get("fetched_at") or "")
                if fetched_at and (latest_fetched_at is None or fetched_at > latest_fetched_at):
                    latest_fetched_at = fetched_at
            if status != "reported_usable" and len(details) < max(1, min(int(detail_limit), 500)):
                details.append(
                    {
                        "stock_code": stock["stock_code"],
                        "stock_name": stock.get("stock_name"),
                        "industry": stock.get("industry"),
                        "required_fields": list(effective_fields),
                        "confirmed_exception_fields": sorted(exception_fields),
                        "report_period": report_period,
                        "period_type": period_meta[report_period]["period_type"],
                        "expected_due_date": period_meta[report_period]["expected_due_date"],
                        "announce_date": selected.get("announce_date") if selected else None,
                        "source_id": selected.get("source_id") if selected else None,
                        "status": status,
                        "missing_fields": missing_fields,
                        "reason": reason,
                        "quality_status": selected.get("quality_status") if selected else None,
                    }
                )

    defect_count = statuses["reported_incomplete"] + statuses["missing_overdue"]
    raw_defect_count = raw_statuses["reported_incomplete"] + raw_statuses["missing_overdue"]
    raw_field_completeness = round(raw_field_present / raw_field_total * 100, 2) if raw_field_total else None
    field_completeness = round(field_present / field_total * 100, 2) if field_total else None
    coverage_status = (
        "no_due_period"
        if not periods
        else "passed"
        if defect_count == 0
        else "failed"
        if statuses["reported_usable"] == 0
        else "warning"
    )
    return {
        **base,
        "universe_ready": True,
        "universe_status": "ready",
        "eligible_stock_count": len(stocks),
        "applicable_stock_count": applicable_stock_count,
        "expected_cell_count": expected_count,
        "raw_expected_cell_count": raw_expected_count,
        "not_applicable_cell_count": not_applicable_cell_count,
        "fully_excluded_stock_count": len(fully_excluded_stock_codes),
        "fully_excluded_stock_codes": fully_excluded_stock_codes[:500],
        "usable_cell_count": statuses["reported_usable"],
        "raw_usable_cell_count": raw_statuses["reported_usable"],
        "reported_incomplete_count": statuses["reported_incomplete"],
        "missing_overdue_count": statuses["missing_overdue"],
        "raw_reported_incomplete_count": raw_statuses["reported_incomplete"],
        "raw_missing_overdue_count": raw_statuses["missing_overdue"],
        "source_failed_count": statuses["source_failed"],
        "coverage_pct": round(statuses["reported_usable"] / expected_count * 100, 2) if expected_count else None,
        "effective_coverage_pct": round(statuses["reported_usable"] / expected_count * 100, 2) if expected_count else None,
        "raw_coverage_pct": round(raw_statuses["reported_usable"] / raw_expected_count * 100, 2) if raw_expected_count else None,
        "field_completeness_pct": field_completeness,
        "raw_field_completeness_pct": raw_field_completeness,
        "latest_announce_date": latest_announce.isoformat() if latest_announce else None,
        "latest_fetched_at": latest_fetched_at,
        "detail_count": defect_count,
        "gap_stock_count": len(gap_stock_codes),
        "gap_stock_codes": sorted(gap_stock_codes),
        "missing_overdue_stock_codes": sorted(missing_overdue_stock_codes),
        "missing_field_counts": missing_field_counts,
        "raw_missing_field_counts": raw_missing_field_counts,
        "confirmed_exception_field_count": confirmed_exception_field_count,
        "confirmed_exception_cell_count": len(confirmed_exception_cells),
        "confirmed_exception_stock_codes": sorted(confirmed_exception_stock_codes),
        "unresolved_gap_count": defect_count,
        "raw_unresolved_gap_count": raw_defect_count,
        "details": details,
        "details_truncated": defect_count > len(details),
        "coverage_status": coverage_status,
        "quality_note": (
            f"usable={statuses['reported_usable']}/{expected_count}; "
            f"reported_incomplete={statuses['reported_incomplete']}; "
            f"missing_overdue={statuses['missing_overdue']} "
            f"(source records absent for {', '.join(sorted(missing_overdue_stock_codes)[:20]) or 'none'}). "
            f"confirmed_exception_cells={len(confirmed_exception_cells)}; "
            "announce_date must be <= as_of; replay never uses a future financial announcement. "
            "Report periods whose disclosure deadline predates a stock's listing date are excluded."
        ),
    }
