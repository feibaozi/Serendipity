"""Auditable historical industry membership intervals.

The interval table is the source of truth for historical attribution.  The
existing date-scoped membership table remains available for current snapshots
and compatibility consumers; this module does not silently materialize a
current snapshot into historical dates.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.data_history.trade_calendar import get_official_history_scope, get_open_trade_dates
from app.data_sources.tushare_client import (
    query_tushare_df_paginated,
    redact_tushare_error,
)
from app.db.connection import get_conn, init_db
from app.market_universe.sector_import import _load_audit, _stock_master_codes
from app.market_universe.sector_source_contract import (
    HISTORICAL_INDUSTRY_SOURCE_IDS,
    SHENWAN_SOURCE_ID,
    SHENWAN_TAXONOMY,
    taxonomy_for_source,
    with_source_contract,
)
from app.market_universe.sectors import _normalize_date, _normalize_stock_code

SOURCE_ID = SHENWAN_SOURCE_ID
DATA_VERSION = "tushare_index_member_all_v2"
SOURCE_PAGE_SIZE_CAP = 3000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pick(record: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = record.get(key)
        if value not in (None, ""):
            return value
    return None


def _membership_level_from_row(row: dict[str, Any]) -> str:
    try:
        raw = json.loads(row.get("raw_json") or "{}")
    except (TypeError, ValueError):
        raw = {}
    return str(raw.get("membership_level") or "").strip().lower()


def _drop_stale_current_rows(
    rows: list[dict[str, Any]],
    *,
    official_start_date: str | None,
    stock_master_codes: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Remove only pre-timeline open rows absent from the current stock master."""

    if not official_start_date or not stock_master_codes:
        return list(rows), []
    filtered: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for row in rows:
        try:
            stock_code = _normalize_stock_code(_pick(row, "ts_code", "stock_code"))
            in_date = _normalize_date(_pick(row, "in_date", "inDate"))
        except ValueError:
            filtered.append(row)
            continue
        if stock_code not in stock_master_codes and in_date < official_start_date:
            skipped.append(
                {
                    "stock_code": stock_code,
                    "in_date": in_date,
                    "name": str(_pick(row, "name", "stock_name") or ""),
                    "reason": "pre_official_open_interval_missing_stock_master",
                }
            )
            continue
        filtered.append(row)
    return filtered, skipped


def _interval_id(
    *,
    sector_id: str,
    stock_code: str,
    in_date: str,
    out_date: str | None,
    source_id: str,
) -> str:
    identity = "|".join((sector_id, stock_code, in_date, out_date or "", source_id))
    return f"smi-{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:32]}"


def normalize_index_member_interval(
    record: dict[str, Any],
    *,
    is_current: bool,
    source_id: str = SOURCE_ID,
    fetched_at: str | None = None,
    source_run_id: str | None = None,
    data_version: str = DATA_VERSION,
    quality_status: str = "verified",
    out_date_is_exclusive: bool = False,
) -> list[dict[str, Any]]:
    """Expand one Tushare row into up to three industry-level intervals."""

    if not isinstance(record, dict):
        raise ValueError("industry membership source record must be an object")
    stock_code = _normalize_stock_code(_pick(record, "ts_code", "stock_code"))
    stock_name = str(_pick(record, "name", "stock_name") or "").strip()
    in_date = _normalize_date(_pick(record, "in_date", "inDate"))
    out_date_raw = _pick(record, "out_date", "outDate")
    # Tushare's index_member_all out_date is the last effective date. The V2
    # interval contract is exclusive, so store the following calendar date.
    out_date = _normalize_date(out_date_raw) if out_date_raw else None
    if out_date and not out_date_is_exclusive:
        out_date = (
            datetime.strptime(out_date, "%Y-%m-%d") + timedelta(days=1)
        ).strftime("%Y-%m-%d")
    if is_current and out_date:
        raise ValueError("current industry membership must not have out_date")
    if not is_current and not out_date:
        raise ValueError("historical industry membership requires out_date")
    if out_date and out_date <= in_date:
        raise ValueError("industry membership interval must end after it starts")

    captured_at = fetched_at or _now()
    rows: list[dict[str, Any]] = []
    for level in ("l1", "l2", "l3"):
        sector_code = str(_pick(record, f"{level}_code") or "").strip()
        sector_name = str(_pick(record, f"{level}_name") or "").strip()
        if not sector_code or not sector_name:
            continue
        sector_id = f"industry:{sector_code}"
        rows.append(
            {
                "interval_id": _interval_id(
                    sector_id=sector_id,
                    stock_code=stock_code,
                    in_date=in_date,
                    out_date=out_date,
                    source_id=source_id,
                ),
                "sector_id": sector_id,
                "sector_type": "industry",
                "sector_code": sector_code,
                "sector_name": sector_name,
                "stock_code": stock_code,
                "stock_name": stock_name,
                "in_date": in_date,
                "out_date": out_date,
                "is_current": int(is_current),
                "source_id": source_id,
                "source_run_id": source_run_id,
                "fetched_at": captured_at,
                "data_version": data_version,
                "quality_status": quality_status,
                "raw_json": json.dumps(
                    {**record, "membership_level": level},
                    ensure_ascii=False,
                    sort_keys=True,
                    default=str,
                ),
            }
        )
    if not rows:
        raise ValueError("industry membership record has no usable hierarchy level")
    return rows


def _fetch_source_rows(*, page_size: int, max_pages: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    # The configured proxy currently truncates index_member_all to 3,000 rows
    # even when a larger limit is requested. Keep the offset step aligned with
    # the provider's actual page size, otherwise the paginator stops after the
    # first page and silently loses the remaining current members.
    effective_page_size = max(1, min(int(page_size), SOURCE_PAGE_SIZE_CAP))
    current = query_tushare_df_paginated(
        "index_member_all",
        params={"is_new": "Y"},
        fields="",
        page_size=effective_page_size,
        max_pages=max_pages,
        dedupe_keys=("ts_code", "in_date", "out_date"),
        strict_complete=True,
    )
    historical = query_tushare_df_paginated(
        "index_member_all",
        params={"is_new": "N"},
        fields="",
        page_size=effective_page_size,
        max_pages=max_pages,
        dedupe_keys=("ts_code", "in_date", "out_date"),
        strict_complete=True,
    )
    current_rows = [dict(row) for row in current.to_dict("records")]
    # The current endpoint can return an old open interval together with a
    # newer open interval for the same stock after an industry reassignment.
    # Keep the newest source record per stock. Invalid identifiers are kept so
    # the refresh quality report can still account for them explicitly.
    latest_in_date_by_stock: dict[str, str] = {}
    for row in current_rows:
        try:
            stock_code = _normalize_stock_code(_pick(row, "ts_code", "stock_code"))
            in_date = _normalize_date(_pick(row, "in_date", "inDate"))
        except ValueError:
            continue
        previous = latest_in_date_by_stock.get(stock_code)
        if previous is None or in_date > previous:
            latest_in_date_by_stock[stock_code] = in_date

    filtered_current_rows: list[dict[str, Any]] = []
    for row in current_rows:
        try:
            stock_code = _normalize_stock_code(_pick(row, "ts_code", "stock_code"))
            in_date = _normalize_date(_pick(row, "in_date", "inDate"))
        except ValueError:
            filtered_current_rows.append(row)
            continue
        if latest_in_date_by_stock.get(stock_code) == in_date:
            filtered_current_rows.append(row)
    return (
        filtered_current_rows,
        [dict(row) for row in historical.to_dict("records")],
    )


def _validate_audit(audit_id: str) -> dict[str, Any]:
    audit = _load_audit(audit_id)
    if not audit:
        raise ValueError("historical industry source audit not found")
    if str(audit.get("source_id") or "") != SOURCE_ID:
        raise ValueError("source audit does not match tushare/index_member_all")
    if str(audit.get("sector_type") or "") != "industry":
        raise ValueError("source audit must be for industry membership")
    if str(audit.get("status") or "") != "passed":
        raise ValueError("historical industry source audit must be passed")
    capabilities = audit.get("capabilities") or {}
    if not capabilities.get("historical_interval_ready"):
        raise ValueError("historical industry source audit is not interval-ready")
    return audit


def upsert_industry_membership_intervals(
    records: list[dict[str, Any]],
    *,
    source_id: str = SOURCE_ID,
    replace_source: bool = False,
) -> dict[str, Any]:
    if source_id not in HISTORICAL_INDUSTRY_SOURCE_IDS:
        raise ValueError(
            "historical industry intervals require a Shenwan source: "
            f"{', '.join(HISTORICAL_INDUSTRY_SOURCE_IDS)}"
        )
    if not records:
        return {
            "source_id": source_id,
            "taxonomy": taxonomy_for_source(source_id),
            "received_count": 0,
            "written_count": 0,
        }
    init_db()
    conn = get_conn()
    try:
        if replace_source:
            conn.execute(
                "DELETE FROM sector_membership_interval_v2 WHERE source_id=?",
                (source_id,),
            )
        conn.executemany(
            """
            INSERT INTO sector_membership_interval_v2
            (interval_id, sector_id, sector_type, sector_code, sector_name,
             stock_code, stock_name, in_date, out_date, is_current, source_id,
             source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (:interval_id, :sector_id, :sector_type, :sector_code, :sector_name,
                    :stock_code, :stock_name, :in_date, :out_date, :is_current, :source_id,
                    :source_run_id, :fetched_at, :data_version, :quality_status, :raw_json)
            ON CONFLICT(interval_id) DO UPDATE SET
                stock_name=excluded.stock_name,
                is_current=excluded.is_current,
                source_run_id=excluded.source_run_id,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            records,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "source_id": source_id,
        "taxonomy": taxonomy_for_source(source_id),
        "received_count": len(records),
        "written_count": len(records),
        "stock_count": len({row["stock_code"] for row in records}),
        "sector_count": len({row["sector_id"] for row in records}),
        "historical_interval_count": sum(not row["is_current"] for row in records),
        "current_interval_count": sum(bool(row["is_current"]) for row in records),
    }


def refresh_industry_membership_intervals(
    *,
    audit_id: str,
    page_size: int = 7000,
    max_pages: int = 100,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Fetch and optionally persist the complete audited industry interval set."""

    _validate_audit(audit_id)
    safe_page_size = max(1, min(int(page_size), 10000))
    safe_max_pages = max(1, min(int(max_pages), 1000))
    source_run_id = f"industry-interval-{uuid.uuid4().hex}"
    fetched_at = _now()
    try:
        raw_current_rows, historical_rows = _fetch_source_rows(
            page_size=safe_page_size,
            max_pages=safe_max_pages,
        )
        official_scope = get_official_history_scope(market="CN_A_SHARE")
        official_start = str(official_scope.get("start_date") or "").strip() or None
        current_codes: set[str] = set()
        for row in raw_current_rows:
            try:
                current_codes.add(_normalize_stock_code(_pick(row, "ts_code", "stock_code")))
            except ValueError:
                continue
        current_master_codes = _stock_master_codes(current_codes)
        current_rows, stale_current_rows = _drop_stale_current_rows(
            raw_current_rows,
            official_start_date=official_start,
            stock_master_codes=current_master_codes,
        )
        normalized: list[dict[str, Any]] = []
        skipped_records: list[dict[str, Any]] = []

        def append_normalized(raw: dict[str, Any], *, is_current: bool) -> None:
            try:
                normalized.extend(
                    normalize_index_member_interval(
                        raw,
                        is_current=is_current,
                        fetched_at=fetched_at,
                        source_run_id=source_run_id,
                    )
                )
            except ValueError as exc:
                # The source may expose retired/non-A-share identifiers such as
                # T00018.SH. Keep them out of the stock interval table while
                # preserving a bounded quality sample for audit/debugging.
                skipped_records.append(
                    {
                        "is_current": is_current,
                        "ts_code": str(raw.get("ts_code") or ""),
                        "name": str(raw.get("name") or ""),
                        "reason": str(exc),
                    }
                )

        for raw in current_rows:
            append_normalized(raw, is_current=True)
        for raw in historical_rows:
            append_normalized(raw, is_current=False)
        result = {
            "ok": True,
            "status": "dry_run" if dry_run else "succeeded",
            "source_id": SOURCE_ID,
            "taxonomy": SHENWAN_TAXONOMY,
            "strict_historical_source": True,
            "source_run_id": source_run_id,
            "audit_id": audit_id,
            "dry_run": bool(dry_run),
            "raw_current_count": len(current_rows),
            "raw_current_source_count": len(raw_current_rows),
            "filtered_stale_current_count": len(stale_current_rows),
            "filtered_stale_current_sample": stale_current_rows[:20],
            "raw_historical_count": len(historical_rows),
            "normalized_interval_count": len(normalized),
            "min_in_date": min((row["in_date"] for row in normalized), default=None),
            "max_out_date": max((row["out_date"] for row in normalized if row["out_date"]), default=None),
            "open_interval_count": sum(bool(row["is_current"]) for row in normalized),
            "closed_interval_count": sum(not bool(row["is_current"]) for row in normalized),
            "skipped_record_count": len(skipped_records),
            "skipped_records_sample": skipped_records[:20],
        }
        if not dry_run:
            result["write_result"] = upsert_industry_membership_intervals(
                normalized,
                replace_source=True,
            )
        return result
    except Exception as exc:
        return {
            "ok": False,
            "status": "failed",
            "source_id": SOURCE_ID,
            "taxonomy": SHENWAN_TAXONOMY,
            "strict_historical_source": True,
            "source_run_id": source_run_id,
            "audit_id": audit_id,
            "dry_run": bool(dry_run),
            "error": redact_tushare_error(exc),
        }


def list_industry_membership_intervals(
    *,
    stock_code: str | None = None,
    sector_code: str | None = None,
    as_of_date: str | None = None,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    init_db()
    clauses = [
        "sector_type='industry'",
        "source_id IN (?, ?)",
    ]
    params: list[Any] = [*HISTORICAL_INDUSTRY_SOURCE_IDS]
    if stock_code:
        clauses.append("stock_code=?")
        params.append(_normalize_stock_code(stock_code))
    if sector_code:
        clauses.append("sector_code=?")
        params.append(str(sector_code).strip())
    if as_of_date:
        date_value = _normalize_date(as_of_date)
        clauses.extend(["in_date<=?", "(out_date IS NULL OR out_date>?)"])
        params.extend([date_value, date_value])
    params.append(max(1, min(int(limit), 10000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM sector_membership_interval_v2 WHERE "
            + " AND ".join(clauses)
            + " ORDER BY stock_code, in_date DESC, sector_code LIMIT ?",
            params,
        ).fetchall()
        return [with_source_contract(dict(row)) for row in rows]
    finally:
        conn.close()


def get_industry_membership_quality() -> dict[str, Any]:
    """Summarize the auditable historical industry interval fact table."""

    init_db()
    conn = get_conn()
    try:
        summary = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   COUNT(DISTINCT sector_code) AS sector_count,
                   COUNT(DISTINCT in_date) AS interval_start_count,
                   MIN(in_date) AS min_in_date,
                   MAX(COALESCE(out_date, in_date)) AS max_out_date,
                   MAX(fetched_at) AS latest_fetched_at,
                   SUM(CASE WHEN LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed', 'reviewed') THEN 1 ELSE 0 END) AS strict_row_count,
                   SUM(CASE WHEN LOWER(COALESCE(quality_status, 'unknown')) NOT IN ('verified', 'passed', 'reviewed') THEN 1 ELSE 0 END) AS non_strict_row_count
            FROM sector_membership_interval_v2
            WHERE sector_type='industry'
              AND source_id IN (?, ?)
            """,
            HISTORICAL_INDUSTRY_SOURCE_IDS,
        ).fetchone()
        source_rows = conn.execute(
            """
            SELECT source_id, COUNT(*) AS row_count,
                   MIN(in_date) AS min_in_date,
                   MAX(COALESCE(out_date, in_date)) AS max_out_date,
                   MAX(fetched_at) AS latest_fetched_at
            FROM sector_membership_interval_v2
            WHERE sector_type='industry'
              AND source_id IN (?, ?)
            GROUP BY source_id ORDER BY source_id
            """,
            HISTORICAL_INDUSTRY_SOURCE_IDS,
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    row_count = int(result.get("row_count") or 0)
    non_strict = int(result.get("non_strict_row_count") or 0)
    result["source_count"] = len(source_rows)
    result["sources"] = [with_source_contract(dict(row)) for row in source_rows]
    result["source_id"] = SOURCE_ID
    result["taxonomy"] = SHENWAN_TAXONOMY
    result["coverage_status"] = "empty" if row_count == 0 else "partial" if non_strict else "verified"
    result["quality_note"] = (
        "暂无历史行业区间事实"
        if row_count == 0
        else "存在未通过严格质量状态的行业区间"
        if non_strict
        else "历史行业区间事实已通过状态校验"
    )
    return result


def audit_industry_membership_intervals(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
    overlap_sample_limit: int = 100,
) -> dict[str, Any]:
    """Audit persisted Shenwan intervals against the official trade timeline.

    This is read-only. It validates the stored interval geometry and source
    identity; it does not infer missing membership or rewrite any fact.
    """

    scope = get_official_history_scope(market=market)
    start = _normalize_date(start_date) if start_date else str(scope.get("start_date") or "")
    end = _normalize_date(end_date) if end_date else str(scope.get("end_date") or "")
    if not start or not end:
        return {
            "status": "blocked",
            "strict_ready": False,
            "reason": "official_history_scope_unavailable",
            "taxonomy": SHENWAN_TAXONOMY,
            "source_ids": list(HISTORICAL_INDUSTRY_SOURCE_IDS),
            "market": market,
            "official_scope": scope,
        }
    if end < start:
        raise ValueError("end_date must be on or after start_date")

    open_dates = get_open_trade_dates(start, end, market=market)
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT interval_id, sector_id, sector_code, sector_name,
                   stock_code, stock_name, in_date, out_date, is_current,
                   source_id, quality_status, raw_json
            FROM sector_membership_interval_v2
            WHERE sector_type='industry'
              AND source_id IN (?, ?)
            ORDER BY stock_code, in_date, out_date, sector_code
            """,
            HISTORICAL_INDUSTRY_SOURCE_IDS,
        ).fetchall()
    finally:
        conn.close()

    interval_rows = [dict(row) for row in rows]
    invalid_boundary_sample: list[dict[str, Any]] = []
    invalid_boundary_count = 0
    out_of_scope_count = 0
    intersecting_count = 0
    all_source_codes: set[str] = set()
    official_codes: set[str] = set()
    intervals_by_level: dict[tuple[str, str], list[dict[str, Any]]] = {}
    covered_dates: set[str] = set()
    strict_statuses = {"verified", "passed", "reviewed"}

    for row in interval_rows:
        stock_code = str(row.get("stock_code") or "").strip()
        in_date = str(row.get("in_date") or "").strip()
        out_date = str(row.get("out_date") or "").strip() or None
        all_source_codes.add(stock_code)
        invalid_reason = None
        if not stock_code or not in_date:
            invalid_reason = "identity_or_in_date_missing"
        elif out_date is not None and out_date <= in_date:
            invalid_reason = "out_date_not_exclusive_after_in_date"
        if invalid_reason:
            invalid_boundary_count += 1
            if len(invalid_boundary_sample) < overlap_sample_limit:
                invalid_boundary_sample.append(
                    {"interval_id": row.get("interval_id"), "reason": invalid_reason}
                )
            continue

        intersects = in_date <= end and (out_date is None or out_date > start)
        if not intersects:
            out_of_scope_count += 1
            continue
        intersecting_count += 1
        official_codes.add(stock_code)
        level = _membership_level_from_row(row)
        if level:
            intervals_by_level.setdefault((stock_code, level), []).append(row)
        for trade_date in open_dates:
            if in_date <= trade_date and (out_date is None or out_date > trade_date):
                covered_dates.add(trade_date)

    overlap_conflicts: list[dict[str, Any]] = []
    overlap_conflict_count = 0
    for (stock_code, level), level_rows in intervals_by_level.items():
        ordered = sorted(level_rows, key=lambda item: (str(item["in_date"]), str(item.get("out_date") or "9999-12-31")))
        previous: dict[str, Any] | None = None
        for current in ordered:
            if previous is not None:
                previous_end = str(previous.get("out_date") or "9999-12-31")
                if str(current["in_date"]) < previous_end:
                    overlap_conflict_count += 1
                    if len(overlap_conflicts) < overlap_sample_limit:
                        overlap_conflicts.append(
                            {
                                "stock_code": stock_code,
                                "level": level,
                                "left_interval_id": previous.get("interval_id"),
                                "right_interval_id": current.get("interval_id"),
                                "left_range": [previous.get("in_date"), previous.get("out_date")],
                                "right_range": [current.get("in_date"), current.get("out_date")],
                            }
                        )
            previous = current

    matched_codes = _stock_master_codes(official_codes)
    missing_stock_codes = sorted(official_codes - matched_codes)
    missing_dates = [date for date in open_dates if date not in covered_dates]
    blockers: list[str] = []
    if not interval_rows:
        blockers.append("historical_intervals_empty")
    if invalid_boundary_count:
        blockers.append("interval_boundary_invalid")
    if overlap_conflict_count:
        blockers.append("interval_overlap_detected")
    if official_codes and len(matched_codes) != len(official_codes):
        blockers.append("stock_master_match_incomplete")
    if missing_dates:
        blockers.append("official_trade_date_coverage_incomplete")
    if any(str(row.get("quality_status") or "").lower() not in strict_statuses for row in interval_rows):
        blockers.append("interval_quality_status_incomplete")

    return {
        "status": "passed" if not blockers else "blocked",
        "strict_ready": not blockers,
        "reason": None if not blockers else ";".join(blockers),
        "taxonomy": SHENWAN_TAXONOMY,
        "strict_historical_source": True,
        "source_ids": list(HISTORICAL_INDUSTRY_SOURCE_IDS),
        "market": market,
        "official_scope": scope,
        "start_date": start,
        "end_date": end,
        "expected_trade_date_count": len(open_dates),
        "covered_trade_date_count": len(covered_dates),
        "missing_trade_dates": missing_dates,
        "interval_row_count": len(interval_rows),
        "intersecting_interval_count": intersecting_count,
        "out_of_scope_interval_count": out_of_scope_count,
        "stock_count": len(official_codes),
        "source_stock_count": len(all_source_codes),
        "stock_master_match_count": len(matched_codes),
        "stock_master_match_rate": round(len(matched_codes) / len(official_codes), 6) if official_codes else 0.0,
        "missing_stock_codes": missing_stock_codes[:overlap_sample_limit],
        "invalid_boundary_count": invalid_boundary_count,
        "invalid_boundary_sample": invalid_boundary_sample,
        "overlap_conflict_count": overlap_conflict_count,
        "overlap_conflict_sample": overlap_conflicts,
    }


def get_industry_membership_evidence(
    *,
    start_date: str,
    end_date: str,
    stock_codes: list[str],
    calendar_market: str = "CN_A_SHARE",
    sample_limit: int = 200,
    target_dates: list[str] | None = None,
) -> dict[str, Any]:
    """Resolve interval facts into daily hierarchy evidence for attribution.

    This endpoint is deliberately evidence-only.  It does not calculate a
    return, choose a winning industry, or fall back to the current master
    label.  A date/member pair is strict only when exactly one complete
    l1/l2/l3 hierarchy is available.
    """

    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    if end < start:
        raise ValueError("end_date must be on or after start_date")
    normalized_codes = sorted(
        {_normalize_stock_code(code) for code in stock_codes if str(code or "").strip()}
    )
    if not normalized_codes:
        return {
            "status": "blocked",
            "strict_ready": False,
            "reason": "stock_codes_required",
            "taxonomy": SHENWAN_TAXONOMY,
            "strict_historical_source": True,
            "start_date": start,
            "end_date": end,
            "stock_count": 0,
            "expected_date_count": 0,
            "expected_pair_count": 0,
            "observed_pair_count": 0,
            "missing_pair_count": 0,
            "ambiguous_pair_count": 0,
            "evidence": [],
            "source_ids": [],
        }

    init_db()
    placeholders = ",".join("?" for _ in normalized_codes)
    conn = get_conn()
    try:
        calendar_rows = conn.execute(
            "SELECT DISTINCT trade_date FROM trade_calendar_v2 "
            "WHERE market=? AND is_open=1 AND trade_date>=? AND trade_date<=? "
            "ORDER BY trade_date",
            (calendar_market, start, end),
        ).fetchall()
        open_dates = [str(row["trade_date"]) for row in calendar_rows]
        if target_dates is None:
            expected_dates = open_dates
        else:
            requested_dates = {
                _normalize_date(value)
                for value in target_dates
                if str(value or "").strip()
            }
            expected_dates = [date for date in open_dates if date in requested_dates]
        interval_rows = conn.execute(
            f"""
            SELECT * FROM sector_membership_interval_v2
            WHERE sector_type='industry'
              AND stock_code IN ({placeholders})
              AND source_id IN (?, ?)
              AND in_date<=?
              AND (out_date IS NULL OR out_date>?)
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed', 'reviewed')
            ORDER BY stock_code, in_date DESC, sector_code
            """,
            [*normalized_codes, *HISTORICAL_INDUSTRY_SOURCE_IDS, end, start],
        ).fetchall()
    finally:
        conn.close()

    def level_for(row: dict[str, Any]) -> str:
        return _membership_level_from_row(row)

    intervals_by_stock: dict[str, list[dict[str, Any]]] = {}
    for row in interval_rows:
        item = dict(row)
        item["membership_level"] = level_for(item)
        intervals_by_stock.setdefault(str(item["stock_code"]), []).append(item)

    evidence_rows: list[dict[str, Any]] = []
    missing_pair_count = 0
    ambiguous_pair_count = 0
    observed_pair_count = 0
    missing_pairs_sample: list[tuple[str, str]] = []
    ambiguous_pairs_sample: list[tuple[str, str]] = []
    missing_by_stock: dict[str, dict[str, Any]] = {}
    ambiguous_by_stock: dict[str, dict[str, Any]] = {}
    safe_sample_limit = max(1, min(int(sample_limit), 100000))
    for stock_code in normalized_codes:
        stock_intervals = intervals_by_stock.get(stock_code, [])
        for trade_date in expected_dates:
            rows = [
                row
                for row in stock_intervals
                if row["in_date"] <= trade_date
                and (row["out_date"] is None or row["out_date"] > trade_date)
            ]
            levels: dict[str, list[dict[str, Any]]] = {"l1": [], "l2": [], "l3": []}
            for row in rows:
                level = row["membership_level"]
                if level in levels:
                    levels[level].append(row)
            complete = all(len(levels[level]) == 1 for level in ("l1", "l2", "l3"))
            ambiguous = any(len(levels[level]) > 1 for level in levels)
            status = "verified" if complete and not ambiguous else ("ambiguous" if ambiguous else "missing")
            if status == "verified":
                observed_pair_count += 1
            elif status == "ambiguous":
                ambiguous_pair_count += 1
                summary = ambiguous_by_stock.setdefault(
                    stock_code,
                    {
                        "stock_code": stock_code,
                        "ambiguous_pair_count": 0,
                        "first_ambiguous_date": trade_date,
                        "last_ambiguous_date": trade_date,
                    },
                )
                summary["ambiguous_pair_count"] += 1
                summary["last_ambiguous_date"] = trade_date
                if len(ambiguous_pairs_sample) < 200:
                    ambiguous_pairs_sample.append((stock_code, trade_date))
            else:
                missing_pair_count += 1
                summary = missing_by_stock.setdefault(
                    stock_code,
                    {
                        "stock_code": stock_code,
                        "missing_pair_count": 0,
                        "first_missing_date": trade_date,
                        "last_missing_date": trade_date,
                    },
                )
                summary["missing_pair_count"] += 1
                summary["last_missing_date"] = trade_date
                if len(missing_pairs_sample) < 200:
                    missing_pairs_sample.append((stock_code, trade_date))
            if len(evidence_rows) < safe_sample_limit:
                evidence_rows.append(
                    {
                        "stock_code": stock_code,
                        "trade_date": trade_date,
                        "status": status,
                        "levels": {
                            level: (
                                {
                                    "sector_code": levels[level][0]["sector_code"],
                                    "sector_name": levels[level][0]["sector_name"],
                                    "in_date": levels[level][0]["in_date"],
                                    "out_date": levels[level][0]["out_date"],
                                    "source_id": levels[level][0]["source_id"],
                                    "taxonomy": taxonomy_for_source(levels[level][0]["source_id"]),
                                }
                                if len(levels[level]) == 1
                                else None
                            )
                            for level in ("l1", "l2", "l3")
                        },
                        "candidate_count": len(rows),
                    }
                )

    expected_count = len(normalized_codes) * len(expected_dates)
    source_ids = sorted({str(row["source_id"]) for row in interval_rows if row["source_id"]})
    strict_ready = expected_count > 0 and missing_pair_count == 0 and ambiguous_pair_count == 0
    return {
        "status": "ready" if strict_ready else "blocked",
        "strict_ready": strict_ready,
        "reason": None if strict_ready else (
            "calendar_has_no_open_dates"
            if not expected_dates
            else "industry_membership_evidence_incomplete"
        ),
        "start_date": start,
        "end_date": end,
        "calendar_market": calendar_market,
        "stock_count": len(normalized_codes),
        "expected_date_count": len(expected_dates),
        "expected_pair_count": expected_count,
        "observed_pair_count": observed_pair_count,
        "missing_pair_count": missing_pair_count,
        "ambiguous_pair_count": ambiguous_pair_count,
        "coverage_pct": round(observed_pair_count / expected_count * 100.0, 4)
        if expected_count
        else None,
        "missing_pairs_sample": [
            {"stock_code": code, "trade_date": trade_date}
            for code, trade_date in missing_pairs_sample
        ],
        "ambiguous_pairs_sample": [
            {"stock_code": code, "trade_date": trade_date}
            for code, trade_date in ambiguous_pairs_sample
        ],
        "missing_stock_summary": sorted(
            missing_by_stock.values(),
            key=lambda item: (-int(item["missing_pair_count"]), str(item["stock_code"])),
        ),
        "ambiguous_stock_summary": sorted(
            ambiguous_by_stock.values(),
            key=lambda item: (-int(item["ambiguous_pair_count"]), str(item["stock_code"])),
        ),
        "evidence": evidence_rows,
        "source_ids": source_ids,
        "taxonomy": SHENWAN_TAXONOMY,
        "strict_historical_source": True,
        "target_dates": expected_dates if target_dates is not None else None,
    }
