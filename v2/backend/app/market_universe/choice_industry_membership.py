"""Audit and materialize Choice historical industry membership.

Choice stores date-scoped membership observations.  Backtests need a strict
point-in-time hierarchy, so this module validates the daily facts first and
only then compresses consecutive observations into exclusive intervals.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Iterable

from app.data_history.trade_calendar import get_open_trade_dates
from app.data_history.exceptions import list_exception_cases
from app.db.connection import get_conn, init_db
from app.market_universe.code_continuity import (
    build_choice_continuity_memberships,
    list_stock_code_changes,
)
from app.market_universe.choice_sector_import import load_choice_sector_catalog
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


CHOICE_INDUSTRY_INTERVAL_VERSION = "choice-industry-interval-v1"
STRICT_QUALITY_STATUSES = frozenset({"verified", "passed"})
INDUSTRY_LEVELS = ("l1", "l2", "l3")


def _normalise_date(value: Any) -> str:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"invalid date: {value!r}") from exc


def _catalog_metadata(
    catalog_records: Iterable[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    by_code: dict[str, dict[str, Any]] = {}
    for raw in catalog_records:
        code = str(raw.get("board_code") or "").strip()
        kind = str(raw.get("kind") or "").strip()
        if not kind.startswith("industry_") or not code:
            continue
        level = {
            "industry_l1": "l1",
            "industry_l2": "l2",
            "industry_l3": "l3",
        }.get(kind)
        if level is None:
            continue
        by_code[code] = {
            "sector_code": code,
            "sector_name": str(raw.get("board_name") or "").strip(),
            "level": level,
            "parent_code": str(raw.get("parent_code") or "").strip() or None,
            "kind": kind,
        }
    return by_code, sorted(by_code)


def _stock_code(value: Any) -> str:
    raw = str(value or "").strip().upper()
    if "." in raw:
        raw = raw.split(".", 1)[0]
    return raw


def _strict_membership_row(row: dict[str, Any]) -> bool:
    return (
        str(row.get("source_id") or "").strip() == CHOICE_SECTOR_SOURCE_ID
        and str(row.get("sector_type") or "").strip() == "industry"
        and int(row.get("is_member") or 0) == 1
        and str(row.get("quality_status") or "").strip().lower() in STRICT_QUALITY_STATUSES
    )


def _strict_observation_row(row: dict[str, Any]) -> bool:
    return (
        str(row.get("sector_type") or "").strip() == "industry"
        and int(row.get("is_accounted") or 0) == 1
        and str(row.get("source_status") or "").strip()
        in {"ok", "no_observation"}
        and (
            str(row.get("source_status") or "").strip() == "ok"
            or str(row.get("verification_state") or "").strip() == "confirmed"
        )
    )


def _next_exclusive_date(trade_date: str) -> str:
    return (date.fromisoformat(trade_date) + timedelta(days=1)).isoformat()


def _interval_id(
    *,
    sector_code: str,
    stock_code: str,
    in_date: str,
    out_date: str | None,
) -> str:
    identity = "|".join(
        (CHOICE_SECTOR_SOURCE_ID, sector_code, stock_code, in_date, out_date or "")
    )
    return f"choice-smi-{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:32]}"


def audit_choice_daily_membership(
    *,
    open_dates: list[str],
    catalog_records: list[dict[str, Any]],
    observation_rows: list[dict[str, Any]],
    membership_rows: list[dict[str, Any]],
    active_stock_dates: dict[str, set[str]],
    stock_names: dict[str, str] | None = None,
    sample_limit: int = 100,
) -> dict[str, Any]:
    """Validate Choice daily facts and return a strict interval preview.

    ``active_stock_dates`` is supplied by the point-in-time stock state layer;
    it prevents IPO/delist dates from being misread as missing industry data.
    """

    dates = [_normalise_date(value) for value in open_dates]
    date_index = {trade_date: index for index, trade_date in enumerate(dates)}
    if not dates:
        return {
            "status": "blocked",
            "strict_ready": False,
            "reason": "official_trade_calendar_empty",
            "intervals": [],
        }
    catalog_by_code, industry_codes = _catalog_metadata(catalog_records)
    expected_observations = len(dates) * len(industry_codes)
    observed_observations: set[tuple[str, str]] = set()
    invalid_observation_count = 0
    for row in observation_rows:
        code = str(row.get("sector_code") or "").strip()
        trade_date = str(row.get("as_of_date") or "").strip()
        if code not in catalog_by_code or trade_date not in dates:
            continue
        if _strict_observation_row(row):
            observed_observations.add((trade_date, code))
        elif int(row.get("is_accounted") or 0) == 1:
            invalid_observation_count += 1

    missing_observations = sorted(
        (trade_date, code)
        for trade_date in dates
        for code in industry_codes
        if (trade_date, code) not in observed_observations
    )

    members_by_key: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    invalid_membership_count = 0
    for raw_row in membership_rows:
        row = dict(raw_row)
        code = str(row.get("sector_code") or "").strip()
        trade_date = str(row.get("as_of_date") or "").strip()
        stock_code = _stock_code(row.get("stock_code"))
        if code not in catalog_by_code or trade_date not in dates or not stock_code:
            continue
        # The importer persists both positive and negative membership facts.
        # ``is_member=0`` is a valid negative fact and must not be treated as
        # a malformed positive mapping.
        if int(row.get("is_member") or 0) != 1:
            continue
        if not _strict_membership_row(row):
            invalid_membership_count += 1
            continue
        level = str(catalog_by_code[code]["level"])
        if trade_date in active_stock_dates.get(stock_code, set()):
            members_by_key[(trade_date, stock_code, level)].append(
                {
                    "stock_code": stock_code,
                    "trade_date": trade_date,
                    "sector_code": code,
                    "sector_name": catalog_by_code[code]["sector_name"],
                    "level": level,
                    "parent_code": catalog_by_code[code]["parent_code"],
                    "stock_name": (stock_names or {}).get(stock_code, ""),
                    "source_id": CHOICE_SECTOR_SOURCE_ID,
                    "quality_status": str(row.get("quality_status") or "verified"),
                    "raw_json": str(row.get("raw_json") or "{}"),
                }
            )

    missing_pairs: list[dict[str, str]] = []
    missing_stock_codes: set[str] = set()
    ambiguous_pairs: list[dict[str, str]] = []
    parent_conflicts: list[dict[str, Any]] = []
    verified_daily: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    expected_stock_date_count = 0
    observed_hierarchy_count = 0
    multi_membership_count = 0

    for stock_code in sorted(active_stock_dates):
        for trade_date in dates:
            if trade_date not in active_stock_dates.get(stock_code, set()):
                continue
            expected_stock_date_count += 1
            levels: dict[str, list[dict[str, Any]]] = {
                level: members_by_key.get((trade_date, stock_code, level), [])
                for level in INDUSTRY_LEVELS
            }
            paths = [
                (l1, l2, l3)
                for l1 in levels["l1"]
                for l2 in levels["l2"]
                for l3 in levels["l3"]
                if l2["parent_code"] == l1["sector_code"]
                and l3["parent_code"] == l2["sector_code"]
            ]
            used_codes = {
                item["sector_code"]
                for path in paths
                for item in path
            }
            all_codes = {
                item["sector_code"]
                for level_rows in levels.values()
                for item in level_rows
            }
            if any(not levels[level] for level in INDUSTRY_LEVELS):
                missing_stock_codes.add(stock_code)
                if len(missing_pairs) < sample_limit:
                    missing_pairs.append(
                        {"stock_code": stock_code, "trade_date": trade_date}
                    )
                continue
            if not paths:
                missing_stock_codes.add(stock_code)
                if len(parent_conflicts) < sample_limit:
                    parent_conflicts.append(
                        {
                            "stock_code": stock_code,
                            "trade_date": trade_date,
                            "levels": {
                                level: [item["sector_code"] for item in levels[level]]
                                for level in INDUSTRY_LEVELS
                            },
                        }
                    )
                continue
            if used_codes != all_codes:
                if len(parent_conflicts) < sample_limit:
                    parent_conflicts.append(
                        {
                            "stock_code": stock_code,
                            "trade_date": trade_date,
                            "orphan_codes": sorted(all_codes - used_codes),
                        }
                    )
                continue
            observed_hierarchy_count += 1
            if len(paths) > 1:
                multi_membership_count += len(paths) - 1
                if len(ambiguous_pairs) < sample_limit:
                    ambiguous_pairs.append(
                        {
                            "stock_code": stock_code,
                            "trade_date": trade_date,
                            "path_count": len(paths),
                        }
                    )
            for level in INDUSTRY_LEVELS:
                level_rows = []
                seen_codes: set[str] = set()
                for path in paths:
                    item = path[INDUSTRY_LEVELS.index(level)]
                    if item["sector_code"] in seen_codes:
                        continue
                    seen_codes.add(item["sector_code"])
                    level_rows.append(item)
                verified_daily[(stock_code, trade_date, level)] = level_rows

    intervals: list[dict[str, Any]] = []
    for stock_code in sorted(active_stock_dates):
        active_dates = [
            trade_date
            for trade_date in dates
            if trade_date in active_stock_dates.get(stock_code, set())
        ]
        for level in INDUSTRY_LEVELS:
            by_code: dict[str, list[tuple[str, str, dict[str, Any]]]] = defaultdict(list)
            active_codes = {
                item["sector_code"]
                for trade_date in active_dates
                for item in verified_daily.get((stock_code, trade_date, level), [])
            }
            for sector_code in sorted(active_codes):
                current: dict[str, Any] | None = None
                run_start: str | None = None
                previous_date: str | None = None
                for trade_date in active_dates:
                    daily_items = {
                        item["sector_code"]: item
                        for item in verified_daily.get((stock_code, trade_date, level), [])
                    }
                    item = daily_items.get(sector_code)
                    same_run = bool(
                        current
                        and item
                        and previous_date is not None
                        and date_index[trade_date] == date_index[previous_date] + 1
                    )
                    if item and (current is None or not same_run):
                        if current is not None and run_start is not None and previous_date is not None:
                            by_code[sector_code].append((run_start, previous_date, current))
                        run_start = trade_date
                        current = item
                    elif not item:
                        if current is not None and run_start is not None and previous_date is not None:
                            by_code[sector_code].append((run_start, previous_date, current))
                        run_start = None
                        current = None
                    previous_date = trade_date
                if current is not None and run_start is not None and previous_date is not None:
                    by_code[sector_code].append((run_start, previous_date, current))
            runs = [run for sector_runs in by_code.values() for run in sector_runs]
            for in_date, last_date, item in runs:
                out_date = _next_exclusive_date(last_date)
                intervals.append(
                    {
                        "interval_id": _interval_id(
                            sector_code=item["sector_code"],
                            stock_code=stock_code,
                            in_date=in_date,
                            out_date=out_date,
                        ),
                        "sector_id": f"industry:{item['sector_code']}",
                        "sector_type": "industry",
                        "sector_code": item["sector_code"],
                        "sector_name": item["sector_name"],
                        "stock_code": stock_code,
                        "stock_name": item["stock_name"],
                        "in_date": in_date,
                        "out_date": out_date,
                        "is_current": 0,
                        "source_id": CHOICE_SECTOR_SOURCE_ID,
                        "source_run_id": None,
                        "fetched_at": None,
                        "data_version": CHOICE_INDUSTRY_INTERVAL_VERSION,
                        "quality_status": "verified",
                        "raw_json": json.dumps(
                            {
                                "provider": "choice",
                                "membership_level": level,
                                "parent_code": item["parent_code"],
                                "source_member_raw_json": item["raw_json"],
                            },
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    }
                )

    blockers: list[str] = []
    if not industry_codes:
        blockers.append("choice_industry_catalog_empty")
    if missing_observations:
        blockers.append("choice_industry_observation_coverage_incomplete")
    if invalid_observation_count:
        blockers.append("choice_industry_observation_quality_incomplete")
    if expected_stock_date_count == 0:
        blockers.append("choice_industry_active_stock_scope_empty")
    if expected_stock_date_count != observed_hierarchy_count:
        blockers.append("choice_industry_hierarchy_coverage_incomplete")
    if parent_conflicts:
        blockers.append("choice_industry_parent_chain_invalid")
    if invalid_membership_count:
        blockers.append("choice_industry_membership_quality_incomplete")

    return {
        "status": "passed" if not blockers else "blocked",
        "strict_ready": not blockers,
        "reason": None if not blockers else ";".join(blockers),
        "taxonomy": "choice",
        "source_id": CHOICE_SECTOR_SOURCE_ID,
        "start_date": dates[0],
        "end_date": dates[-1],
        "expected_trade_date_count": len(dates),
        "industry_sector_count": len(industry_codes),
        "expected_observation_count": expected_observations,
        "observed_observation_count": len(observed_observations),
        "missing_observation_count": len(missing_observations),
        "missing_observation_sample": [
            {"trade_date": trade_date, "sector_code": code}
            for trade_date, code in missing_observations[:sample_limit]
        ],
        "invalid_observation_count": invalid_observation_count,
        "active_stock_count": len(active_stock_dates),
        "expected_stock_date_count": expected_stock_date_count,
        "observed_hierarchy_count": observed_hierarchy_count,
        "missing_hierarchy_count": max(expected_stock_date_count - observed_hierarchy_count, 0),
        "missing_hierarchy_stock_count": len(missing_stock_codes),
        "missing_hierarchy_stock_codes": sorted(missing_stock_codes),
        "missing_hierarchy_sample": missing_pairs,
        "ambiguous_hierarchy_count": multi_membership_count,
        "ambiguous_hierarchy_sample": ambiguous_pairs,
        "multi_membership_count": multi_membership_count,
        "parent_conflict_count": len(parent_conflicts),
        "parent_conflict_sample": parent_conflicts,
        "invalid_membership_count": invalid_membership_count,
        "interval_count": len(intervals),
        "intervals": intervals,
    }


def _load_active_stock_dates(
    *,
    open_dates: list[str],
    stock_codes: list[str] | None,
    excluded_stock_codes: list[str] | None = None,
) -> dict[str, set[str]]:
    """Load the point-in-time listed population; no current-state inference."""

    if stock_codes:
        excluded = {_stock_code(code) for code in excluded_stock_codes or [] if _stock_code(code)}
        selected = {
            _stock_code(code)
            for code in stock_codes
            if _stock_code(code) and _stock_code(code) not in excluded
        }
        return {code: set(open_dates) for code in sorted(selected)}
    excluded = {_stock_code(code) for code in excluded_stock_codes or [] if _stock_code(code)}
    placeholders = ",".join("?" for _ in open_dates)
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT DISTINCT stock_code, as_of_date
            FROM stock_master_history_v2
            WHERE as_of_date IN ({placeholders})
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
              AND COALESCE(list_status, '') NOT IN ('D', 'd', 'delisted', 'delist')
              AND list_date IS NOT NULL
              AND list_date <= as_of_date
              AND (delist_date IS NULL OR delist_date > as_of_date)
            """,
            open_dates,
        ).fetchall()
    finally:
        conn.close()
    active: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        stock_code = _stock_code(row["stock_code"])
        if stock_code not in excluded:
            active[stock_code].add(str(row["as_of_date"]))
    return dict(active)


def _load_choice_source_boundaries(
    *,
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    """Load confirmed Choice industry source boundaries overlapping a range."""

    start = _normalise_date(start_date)
    end = _normalise_date(end_date)
    boundaries: list[dict[str, Any]] = []
    for case in list_exception_cases(
        status="confirmed",
        object_type="stock_choice_industry",
        limit=500,
    ):
        scope = case.get("scope") or {}
        try:
            boundary_start = _normalise_date(scope.get("boundary_start"))
            boundary_end = _normalise_date(scope.get("boundary_end"))
        except ValueError:
            continue
        if boundary_end < start or boundary_start > end:
            continue
        boundaries.append(
            {
                "case_id": str(case.get("case_id") or ""),
                "stock_code": _stock_code(case.get("object_key")),
                "boundary_start": boundary_start,
                "boundary_end": boundary_end,
                "observed_available_start": str(scope.get("observed_available_start") or "") or None,
                "observed_available_end": str(scope.get("observed_available_end") or "") or None,
                "resolution_state": str(case.get("resolution_state") or "confirmed"),
                "blocking": bool(case.get("blocking")),
                "reason": str(case.get("resolution_note") or "Choice source boundary"),
                "source_ids": list(scope.get("source_ids") or []),
            }
        )
    return [item for item in boundaries if item["stock_code"]]


def list_choice_source_boundaries() -> list[dict[str, Any]]:
    """List all confirmed Choice historical source boundaries."""

    return _load_choice_source_boundaries(
        start_date="1900-01-01",
        end_date="2999-12-31",
    )


def _apply_choice_source_boundaries(
    active_stock_dates: dict[str, set[str]],
    *,
    open_dates: list[str],
    boundaries: list[dict[str, Any]],
) -> int:
    """Remove only unavailable source-boundary stock/date pairs."""

    removed_pair_count = 0
    for boundary in boundaries:
        stock_code = _stock_code(boundary.get("stock_code"))
        if stock_code not in active_stock_dates:
            continue
        boundary_start = str(boundary.get("boundary_start") or "")
        boundary_end = str(boundary.get("boundary_end") or "")
        unavailable_dates = {
            trade_date
            for trade_date in open_dates
            if boundary_start <= trade_date <= boundary_end
        }
        before = len(active_stock_dates[stock_code])
        active_stock_dates[stock_code].difference_update(unavailable_dates)
        removed_pair_count += before - len(active_stock_dates[stock_code])
    return removed_pair_count


def _load_choice_rows(
    *,
    start_date: str,
    end_date: str,
    stock_codes: list[str] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    clauses = [
        "source_id=?",
        "as_of_date>=?",
        "as_of_date<=?",
        "sector_type='industry'",
    ]
    params: list[Any] = [CHOICE_SECTOR_SOURCE_ID, start_date, end_date]
    normalized_codes = sorted({_stock_code(code) for code in stock_codes or [] if _stock_code(code)})
    if normalized_codes:
        placeholders = ",".join("?" for _ in normalized_codes)
        clauses.append(f"stock_code IN ({placeholders})")
        params.extend(normalized_codes)
    where = " AND ".join(clauses)
    init_db()
    conn = get_conn()
    try:
        observations = [
            dict(row)
            for row in conn.execute(
                "SELECT sector_type, sector_code, as_of_date, source_status, "
                "verification_state, is_accounted, unmatched_codes_json "
                "FROM choice_sector_observation_v2 "
                "WHERE as_of_date>=? AND as_of_date<=? AND sector_type='industry' "
                "ORDER BY as_of_date, sector_code",
                (start_date, end_date),
            ).fetchall()
        ]
        memberships = [
            dict(row)
            for row in conn.execute(
                "SELECT sector_type, sector_code, stock_code, as_of_date, is_member, source_id, "
                "quality_status, raw_json FROM choice_sector_membership_v2 WHERE " + where +
                " ORDER BY as_of_date, stock_code, sector_code",
                params,
            ).fetchall()
        ]
        codes = sorted({_stock_code(row.get("stock_code")) for row in memberships if _stock_code(row.get("stock_code"))})
        stock_names: dict[str, str] = {}
        if codes:
            code_placeholders = ",".join("?" for _ in codes)
            stock_names = {
                _stock_code(row["stock_code"]): str(row["canonical_name"] or "")
                for row in conn.execute(
                    f"SELECT stock_code, canonical_name FROM stock_master_v2 WHERE stock_code IN ({code_placeholders})",
                    codes,
                ).fetchall()
            }
    finally:
        conn.close()
    continuity_rows = build_choice_continuity_memberships(
        observation_rows=observations,
        code_changes=list_stock_code_changes(new_stock_codes=normalized_codes),
        requested_start=start_date,
        requested_end=end_date,
    )
    if continuity_rows:
        memberships.extend(continuity_rows)
    return observations, memberships, stock_names


def audit_choice_historical_industry(
    *,
    start_date: str,
    end_date: str,
    stock_codes: list[str] | None = None,
    excluded_stock_codes: list[str] | None = None,
    sample_limit: int = 100,
) -> dict[str, Any]:
    """Audit the Choice source for an official date range without writing."""

    start = _normalise_date(start_date)
    end = _normalise_date(end_date)
    if start > end:
        raise ValueError("start_date must not be after end_date")
    open_dates = get_open_trade_dates(start, end, market="CN_A_SHARE")
    observations, memberships, stock_names = _load_choice_rows(
        start_date=start,
        end_date=end,
        stock_codes=stock_codes,
    )
    active_stock_dates = _load_active_stock_dates(
        open_dates=open_dates,
        stock_codes=stock_codes,
        excluded_stock_codes=excluded_stock_codes,
    )
    source_boundaries = _load_choice_source_boundaries(start_date=start, end_date=end)
    source_boundary_exclusions = source_boundaries if not stock_codes else []
    source_boundary_pair_count = _apply_choice_source_boundaries(
        active_stock_dates,
        open_dates=open_dates,
        boundaries=source_boundary_exclusions,
    )
    report = audit_choice_daily_membership(
        open_dates=open_dates,
        catalog_records=load_choice_sector_catalog(),
        observation_rows=observations,
        membership_rows=memberships,
        active_stock_dates=active_stock_dates,
        stock_names=stock_names,
        sample_limit=sample_limit,
    )
    populated_dates = {day for days in active_stock_dates.values() for day in days}
    missing_population_dates = sorted(set(open_dates) - populated_dates)
    report["missing_population_dates"] = missing_population_dates
    if missing_population_dates:
        report["status"] = "blocked"
        report["strict_ready"] = False
        report["reason"] = ";".join(filter(None, [report.get("reason"), "choice_industry_population_dates_incomplete"]))
    report.update(
        {
            "requested_start_date": start,
            "requested_end_date": end,
            "excluded_stock_codes": sorted(
                {_stock_code(code) for code in excluded_stock_codes or [] if _stock_code(code)}
            ),
            "population_policy": "stock_master_history_v2" if not stock_codes else "explicit_stock_codes",
            "source_boundary_population_policy": (
                "confirmed_choice_source_boundaries_applied"
                if source_boundary_exclusions
                else "reported_only_for_explicit_stock_scope"
                if source_boundaries
                else "none"
            ),
            "source_boundary_status": "confirmed" if source_boundaries else "none",
            "source_boundary_notices": source_boundaries,
            "source_boundary_exclusions": source_boundary_exclusions,
            "source_boundary_pair_count": source_boundary_pair_count,
            "observation_table": "choice_sector_observation_v2",
            "membership_table": "choice_sector_membership_v2",
        }
    )
    return report


def get_choice_industry_membership_evidence(
    *,
    start_date: str,
    end_date: str,
    stock_codes: list[str],
    calendar_market: str = "CN_A_SHARE",
    sample_limit: int = 200,
    target_dates: list[str] | None = None,
) -> dict[str, Any]:
    """Resolve Choice intervals into strict point-in-time hierarchy evidence.

    A stock may legitimately belong to more than one complete Choice industry
    path.  Such paths remain valid evidence; consumers decide how to allocate
    a position across them instead of silently selecting one label.
    """

    start = _normalise_date(start_date)
    end = _normalise_date(end_date)
    if end < start:
        raise ValueError("end_date must not be before start_date")
    normalized_codes = sorted(
        {_stock_code(code) for code in stock_codes if _stock_code(code)}
    )
    if not normalized_codes:
        return {
            "status": "blocked",
            "strict_ready": False,
            "reason": "stock_codes_required",
            "taxonomy": "choice",
            "strict_historical_source": True,
            "source_ids": [],
            "evidence": [],
            "expected_pair_count": 0,
            "observed_pair_count": 0,
            "missing_pair_count": 0,
            "ambiguous_pair_count": 0,
        }

    open_dates = get_open_trade_dates(start, end, market=calendar_market)
    if target_dates is None:
        expected_dates = open_dates
    else:
        requested = {
            _normalise_date(value)
            for value in target_dates
            if str(value or "").strip()
        }
        expected_dates = [trade_date for trade_date in open_dates if trade_date in requested]

    placeholders = ",".join("?" for _ in normalized_codes)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT stock_code, sector_code, sector_name, in_date, out_date,
                   source_id, quality_status, raw_json
            FROM sector_membership_interval_v2
            WHERE sector_type='industry'
              AND source_id=?
              AND stock_code IN ({placeholders})
              AND in_date<=?
              AND (out_date IS NULL OR out_date>?)
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
            ORDER BY stock_code, in_date, sector_code
            """,
            [CHOICE_SECTOR_SOURCE_ID, *normalized_codes, end, start],
        ).fetchall()
    finally:
        conn.close()

    intervals_by_stock: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for raw_row in rows:
        row = dict(raw_row)
        try:
            raw = json.loads(row.get("raw_json") or "{}")
        except (TypeError, ValueError):
            raw = {}
        row["membership_level"] = str(raw.get("membership_level") or "").lower()
        row["parent_code"] = str(raw.get("parent_code") or "").strip() or None
        intervals_by_stock[_stock_code(row.get("stock_code"))].append(row)

    def compact(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "sector_code": str(row.get("sector_code") or ""),
            "sector_name": str(row.get("sector_name") or ""),
            "in_date": row.get("in_date"),
            "out_date": row.get("out_date"),
            "source_id": CHOICE_SECTOR_SOURCE_ID,
            "taxonomy": "choice",
        }

    safe_sample_limit = max(1, min(int(sample_limit), 100000))
    evidence_rows: list[dict[str, Any]] = []
    missing_pairs: list[dict[str, str]] = []
    ambiguous_pairs: list[dict[str, Any]] = []
    missing_by_stock: dict[str, dict[str, Any]] = {}
    observed_pair_count = 0
    missing_pair_count = 0
    ambiguous_pair_count = 0

    for stock_code in normalized_codes:
        stock_intervals = intervals_by_stock.get(stock_code, [])
        for trade_date in expected_dates:
            active_rows = [
                row
                for row in stock_intervals
                if str(row.get("in_date") or "") <= trade_date
                and (row.get("out_date") is None or str(row["out_date"]) > trade_date)
            ]
            levels: dict[str, list[dict[str, Any]]] = {level: [] for level in INDUSTRY_LEVELS}
            for row in active_rows:
                if row.get("membership_level") in levels:
                    levels[row["membership_level"]].append(row)
            paths: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
            seen_paths: set[tuple[str, str, str]] = set()
            for l1 in levels["l1"]:
                for l2 in levels["l2"]:
                    for l3 in levels["l3"]:
                        if l2.get("parent_code") != l1.get("sector_code"):
                            continue
                        if l3.get("parent_code") != l2.get("sector_code"):
                            continue
                        path_key = (
                            str(l1.get("sector_code")),
                            str(l2.get("sector_code")),
                            str(l3.get("sector_code")),
                        )
                        if path_key not in seen_paths:
                            seen_paths.add(path_key)
                            paths.append((l1, l2, l3))

            if paths:
                observed_pair_count += 1
                if len(paths) > 1:
                    ambiguous_pair_count += 1
                    if len(ambiguous_pairs) < safe_sample_limit:
                        ambiguous_pairs.append(
                            {
                                "stock_code": stock_code,
                                "trade_date": trade_date,
                                "path_count": len(paths),
                                "policy": "equal_weight_across_complete_paths",
                            }
                        )
                levels_for_evidence: dict[str, list[dict[str, Any]]] = {}
                for index, level in enumerate(INDUSTRY_LEVELS):
                    unique: dict[str, dict[str, Any]] = {}
                    for path in paths:
                        item = compact(path[index])
                        unique[item["sector_code"]] = item
                    levels_for_evidence[level] = list(unique.values())
                status = "verified"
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
                if len(missing_pairs) < safe_sample_limit:
                    missing_pairs.append({"stock_code": stock_code, "trade_date": trade_date})
                levels_for_evidence = {level: [] for level in INDUSTRY_LEVELS}
                status = "missing"

            if len(evidence_rows) < safe_sample_limit:
                evidence_rows.append(
                    {
                        "stock_code": stock_code,
                        "trade_date": trade_date,
                        "status": status,
                        "levels": levels_for_evidence,
                        "paths": [
                            {level: compact(path[index]) for index, level in enumerate(INDUSTRY_LEVELS)}
                            for path in paths
                        ],
                        "candidate_count": len(active_rows),
                        "allocation_policy": "equal_weight_across_complete_paths",
                    }
                )

    expected_pair_count = len(normalized_codes) * len(expected_dates)
    strict_ready = expected_pair_count > 0 and missing_pair_count == 0
    return {
        "status": "ready" if strict_ready else "blocked",
        "strict_ready": strict_ready,
        "reason": None if strict_ready else (
            "calendar_has_no_open_dates" if not expected_dates else "industry_membership_evidence_incomplete"
        ),
        "start_date": start,
        "end_date": end,
        "calendar_market": calendar_market,
        "stock_count": len(normalized_codes),
        "expected_date_count": len(expected_dates),
        "expected_pair_count": expected_pair_count,
        "observed_pair_count": observed_pair_count,
        "missing_pair_count": missing_pair_count,
        "ambiguous_pair_count": ambiguous_pair_count,
        "coverage_pct": round(observed_pair_count / expected_pair_count * 100.0, 4)
        if expected_pair_count else None,
        "missing_pairs_sample": missing_pairs,
        "ambiguous_pairs_sample": ambiguous_pairs,
        "missing_stock_summary": sorted(
            missing_by_stock.values(),
            key=lambda item: (-int(item["missing_pair_count"]), str(item["stock_code"])),
        ),
        "evidence": evidence_rows,
        "source_ids": [CHOICE_SECTOR_SOURCE_ID] if rows else [],
        "taxonomy": "choice",
        "strict_historical_source": True,
        "target_dates": expected_dates if target_dates is not None else None,
        "multi_membership_policy": "equal_weight_across_complete_paths",
    }


def list_choice_industry_membership_intervals(
    *,
    stock_code: str | None = None,
    sector_code: str | None = None,
    as_of_date: str | None = None,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    """List persisted Choice industry intervals for the formal API path."""

    init_db()
    clauses = ["sector_type='industry'", "source_id=?"]
    params: list[Any] = [CHOICE_SECTOR_SOURCE_ID]
    if stock_code:
        clauses.append("stock_code=?")
        params.append(_stock_code(stock_code))
    if sector_code:
        clauses.append("sector_code=?")
        params.append(str(sector_code).strip())
    if as_of_date:
        date_value = _normalise_date(as_of_date)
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
    finally:
        conn.close()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["taxonomy"] = "choice"
        item["strict_historical_source"] = True
        result.append(item)
    return result


def materialize_choice_historical_industry(
    *,
    start_date: str,
    end_date: str,
    stock_codes: list[str] | None = None,
    excluded_stock_codes: list[str] | None = None,
    write: bool = False,
    source_run_id: str | None = None,
) -> dict[str, Any]:
    """Replace only the validated date window, preserving history outside it."""

    report = audit_choice_historical_industry(
        start_date=start_date,
        end_date=end_date,
        stock_codes=stock_codes,
        excluded_stock_codes=excluded_stock_codes,
    )
    report["write_requested"] = bool(write)
    report["writes_performed"] = False
    if not report["strict_ready"] or not write:
        report["status"] = "dry_run" if not write and report["strict_ready"] else report["status"]
        report.pop("intervals", None)
        return report

    intervals = report.get("intervals") or []
    window_start = _normalise_date(report.get("start_date") or start_date)
    window_end = _next_exclusive_date(_normalise_date(report.get("end_date") or end_date))
    normalized_codes = sorted({_stock_code(code) for code in stock_codes or [] if _stock_code(code)})
    excluded_codes = sorted({_stock_code(code) for code in excluded_stock_codes or [] if _stock_code(code)})
    for row in intervals:
        if (row["in_date"] < window_start or not row.get("out_date")
                or row["out_date"] > window_end or row["in_date"] >= row["out_date"]
                or row["source_id"] != CHOICE_SECTOR_SOURCE_ID or row["sector_type"] != "industry"
                or (normalized_codes and row["stock_code"] not in normalized_codes)
                or row["stock_code"] in excluded_codes):
            raise ValueError("interval_outside_materialization_window")
    run_id = source_run_id or f"choice-industry-interval-{start_date}-{end_date}"
    from datetime import datetime, timezone

    captured_at = datetime.now(timezone.utc).isoformat()
    for row in intervals:
        row["source_run_id"] = run_id
        row["fetched_at"] = captured_at
        row["is_current"] = int(not row.get("out_date"))
    init_db()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        clauses = ["source_id=?", "sector_type='industry'", "in_date<?", "(out_date IS NULL OR out_date>?)"]
        params = [CHOICE_SECTOR_SOURCE_ID, window_end, window_start]
        for codes, operator in ((normalized_codes, "IN"), (excluded_codes, "NOT IN")):
            if codes:
                clauses.append(f"stock_code {operator} ({','.join('?' for _ in codes)})")
                params.extend(codes)
        where = " AND ".join(clauses)
        overlapping = conn.execute("SELECT * FROM sector_membership_interval_v2 WHERE " + where, params).fetchall()
        fragments = []
        for old in overlapping:
            old = dict(old)
            bounds = []
            if old["in_date"] < window_start:
                bounds.append((old["in_date"], window_start))
            if old["out_date"] is None or old["out_date"] > window_end:
                bounds.append((window_end, old["out_date"]))
            for start, end in bounds:
                fragments.append({**old, "in_date": start, "out_date": end, "is_current": int(end is None),
                    "interval_id": _interval_id(sector_code=old["sector_code"], stock_code=old["stock_code"], in_date=start, out_date=end)})
        conn.execute("DELETE FROM sector_membership_interval_v2 WHERE " + where, params)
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
                sector_name=excluded.sector_name,
                stock_name=excluded.stock_name,
                is_current=excluded.is_current,
                source_run_id=excluded.source_run_id,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            [*fragments, *intervals],
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    report.update(
        {
            "status": "succeeded",
            "writes_performed": True,
            "source_run_id": run_id,
            "written_interval_count": len(intervals),
            "replaced_interval_count": len(overlapping),
            "preserved_fragment_count": len(fragments),
            "replacement_window": {"start_date": window_start, "end_date_exclusive": window_end},
        }
    )
    report.pop("intervals", None)
    return report


def get_choice_industry_membership_quality() -> dict[str, Any]:
    """Summarize the persisted Choice historical industry intervals."""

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
                   SUM(CASE WHEN LOWER(COALESCE(quality_status, 'unknown'))
                                 IN ('verified', 'passed', 'reviewed')
                            THEN 1 ELSE 0 END) AS strict_row_count,
                   SUM(CASE WHEN LOWER(COALESCE(quality_status, 'unknown'))
                                 NOT IN ('verified', 'passed', 'reviewed')
                            THEN 1 ELSE 0 END) AS non_strict_row_count
            FROM sector_membership_interval_v2
            WHERE sector_type='industry' AND source_id=?
            """,
            (CHOICE_SECTOR_SOURCE_ID,),
        ).fetchone()
        source_rows = conn.execute(
            """
            SELECT source_id, COUNT(*) AS row_count,
                   MIN(in_date) AS min_in_date,
                   MAX(COALESCE(out_date, in_date)) AS max_out_date,
                   MAX(fetched_at) AS latest_fetched_at
            FROM sector_membership_interval_v2
            WHERE sector_type='industry' AND source_id=?
            GROUP BY source_id ORDER BY source_id
            """,
            (CHOICE_SECTOR_SOURCE_ID,),
        ).fetchall()
    finally:
        conn.close()

    result = dict(summary)
    row_count = int(result.get("row_count") or 0)
    non_strict = int(result.get("non_strict_row_count") or 0)
    result.update(
        {
            "source_count": len(source_rows),
            "sources": [
                {
                    **dict(row),
                    "taxonomy": "choice",
                    "strict_historical_source": True,
                }
                for row in source_rows
            ],
            "source_id": CHOICE_SECTOR_SOURCE_ID,
            "taxonomy": "choice",
            "strict_historical_source": True,
            "coverage_status": "empty" if row_count == 0 else "partial" if non_strict else "verified",
            "quality_note": (
                "暂无 Choice 历史行业区间事实"
                if row_count == 0
                else "存在未通过严格质量状态的 Choice 历史行业区间"
                if non_strict
                else "Choice 历史行业区间事实已通过状态校验"
            ),
        }
    )
    return result


__all__ = [
    "audit_choice_daily_membership",
    "audit_choice_historical_industry",
    "list_choice_source_boundaries",
    "get_choice_industry_membership_quality",
    "get_choice_industry_membership_evidence",
    "list_choice_industry_membership_intervals",
    "materialize_choice_historical_industry",
]
