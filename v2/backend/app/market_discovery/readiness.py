from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.sector_source_contract import (
    CHOICE_SECTOR_SOURCE_ID,
    EASTMONEY_QDC_SOURCE_ID,
    default_business_sector_source,
    resolve_business_sector_source,
)


CONTRACT_VERSION = "market_discovery_input_contract_v1"
STRICT_QUALITY = {"passed", "verified"}
ALLOWED_SECTOR_TYPES = ("industry", "concept")
ANOMALY_STATUSES = ("passed", "partial", "blocked")
CANDIDATE_TYPES = ("theme", "chain", "domain")
CANDIDATE_STATUSES = ("draft", "in_review", "approved", "rejected", "merged")
CAPITAL_DATA_MODES = ("direct", "proxy", "missing", "not_applicable")
SECTOR_DAILY_REQUIRED_FIELDS = ("pct_change", "amount", "volume")
STOCK_DAILY_REQUIRED_FIELDS = ("close", "pct_change", "amount", "volume")


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade_date: {value!r}") from exc


def _strict(value: Any) -> bool:
    return str(value or "").strip().lower() in STRICT_QUALITY


def _status(expected: int, complete: int, *, blocked_when_empty: bool = True) -> str:
    if expected <= 0:
        return "blocked" if blocked_when_empty else "empty"
    if complete >= expected:
        return "passed"
    return "partial" if complete > 0 else "blocked"


def _missing_fields(row: dict[str, Any] | None, fields: tuple[str, ...]) -> list[str]:
    if not row:
        return list(fields)
    return [field for field in fields if row.get(field) is None]


def _ranked_sector_daily(
    conn,
    trade_date: str,
    sector_codes: list[str],
    sector_source_id: str | None = None,
) -> dict[str, dict[str, Any]]:
    if not sector_codes:
        return {}
    placeholders = ",".join("?" for _ in sector_codes)
    rows = conn.execute(
        f"""
        SELECT sector_code, sector_name, pct_change, amount, volume, turnover,
               member_source_id AS source_id, calculated_at AS fetched_at,
               quality_status
        FROM sector_daily_canonical_v2
        WHERE trade_date=? AND sector_code IN ({placeholders})
          AND member_source_id=?
        """,
        [trade_date, *sector_codes, CHOICE_SECTOR_SOURCE_ID],
    ).fetchall()
    return {str(row["sector_code"]): dict(row) for row in rows}


def _strict_membership(
    conn,
    trade_date: str,
    registry: list[dict[str, Any]],
    sector_source_id: str | None = None,
) -> dict[tuple[str, str], set[str]]:
    if not registry:
        return {}
    rows = conn.execute(
        """
        SELECT DISTINCT m.sector_type, m.sector_code, m.stock_code
        FROM choice_sector_membership_v2 m
        JOIN choice_sector_registry_v2 r
          ON r.sector_type=m.sector_type AND r.sector_code=m.sector_code
        WHERE r.market='CN_A_SHARE' AND m.source_id=?
          AND m.as_of_date=? AND m.is_member=1
          AND LOWER(COALESCE(m.quality_status, 'unknown')) IN ('passed', 'verified')
        """,
        (CHOICE_SECTOR_SOURCE_ID, trade_date),
    ).fetchall()
    allowed = {(str(row["sector_type"]), str(row["sector_code"])) for row in registry}
    result: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        key = (str(row["sector_type"]), str(row["sector_code"]))
        if key in allowed:
            result.setdefault(key, set()).add(str(row["stock_code"]))
    return result


def _non_strict_membership_counts(
    conn,
    trade_date: str,
    registry: list[dict[str, Any]],
    sector_source_id: str | None = None,
) -> dict[tuple[str, str], int]:
    if not registry:
        return {}
    rows = conn.execute(
        """
        SELECT m.sector_type, m.sector_code, COUNT(DISTINCT m.stock_code) AS count
        FROM choice_sector_membership_v2 m
        JOIN choice_sector_registry_v2 r
          ON r.sector_type=m.sector_type AND r.sector_code=m.sector_code
        WHERE r.market='CN_A_SHARE' AND m.source_id=?
          AND m.as_of_date=? AND m.is_member=1
          AND LOWER(COALESCE(m.quality_status, 'unknown')) NOT IN ('passed', 'verified')
        GROUP BY m.sector_type, m.sector_code
        """,
        (CHOICE_SECTOR_SOURCE_ID, trade_date),
    ).fetchall()
    return {(str(row["sector_type"]), str(row["sector_code"])): int(row["count"] or 0) for row in rows}


def _stock_daily_rows(conn, trade_date: str, members: dict[tuple[str, str], set[str]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    codes = sorted({code for sector_codes in members.values() for code in sector_codes})
    if not codes:
        return {}
    placeholders = ",".join("?" for _ in codes)
    rows = conn.execute(
        f"""
        WITH ranked AS (
            SELECT stock_code, close, pct_change, amount, volume,
                   source_id, fetched_at, quality_status,
                   ROW_NUMBER() OVER (
                       PARTITION BY stock_code
                       ORDER BY CASE LOWER(COALESCE(quality_status, 'unknown'))
                           WHEN 'passed' THEN 0 WHEN 'verified' THEN 0 ELSE 1 END,
                           fetched_at DESC, source_id ASC
                   ) AS row_rank
            FROM stock_daily_v2
            WHERE trade_date=? AND stock_code IN ({placeholders})
        )
        SELECT stock_code, close, pct_change, amount, volume,
               source_id, fetched_at, quality_status
        FROM ranked
        WHERE row_rank=1
        """,
        [trade_date, *codes],
    ).fetchall()
    by_code = {str(row["stock_code"]): dict(row) for row in rows}
    return {
        key: [by_code.get(code, {"stock_code": code}) for code in sorted(stock_codes)]
        for key, stock_codes in members.items()
    }


def _moneyflow_rows(conn, trade_date: str, members: dict[tuple[str, str], set[str]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    codes = sorted({code for sector_codes in members.values() for code in sector_codes})
    if not codes:
        return {}
    placeholders = ",".join("?" for _ in codes)
    rows = conn.execute(
        f"""
        WITH ranked AS (
            SELECT stock_code, net_mf_amount, source_id, fetched_at, quality_status,
                   ROW_NUMBER() OVER (
                       PARTITION BY stock_code
                       ORDER BY CASE LOWER(COALESCE(quality_status, 'unknown'))
                           WHEN 'passed' THEN 0 WHEN 'verified' THEN 0 ELSE 1 END,
                           fetched_at DESC, source_id ASC
                   ) AS row_rank
            FROM stock_moneyflow_daily_v2
            WHERE trade_date=? AND stock_code IN ({placeholders})
        )
        SELECT stock_code, net_mf_amount, source_id, fetched_at, quality_status
        FROM ranked
        WHERE row_rank=1
        """,
        [trade_date, *codes],
    ).fetchall()
    by_code = {str(row["stock_code"]): dict(row) for row in rows}
    return {
        key: [by_code.get(code, {"stock_code": code}) for code in sorted(stock_codes)]
        for key, stock_codes in members.items()
    }


def _choice_confirmed_empty_observations(
    conn,
    trade_date: str,
    registry: list[dict[str, Any]],
) -> set[tuple[str, str]]:
    """Return Choice sectors whose empty response was explicitly verified."""

    if not registry:
        return set()
    rows = conn.execute(
        """
        SELECT DISTINCT o.sector_type, o.sector_code
        FROM choice_sector_observation_v2 o
        JOIN choice_sector_registry_v2 r
          ON r.sector_type=o.sector_type AND r.sector_code=o.sector_code
        WHERE r.market='CN_A_SHARE'
          AND o.as_of_date=?
          AND o.observation_state LIKE 'empty%'
          AND LOWER(COALESCE(o.verification_state, 'unknown'))='confirmed'
          AND o.is_accounted=1
          AND o.retryable=0
          AND COALESCE(o.usable_member_count, 0)=0
        """,
        (trade_date,),
    ).fetchall()
    allowed = {(str(row["sector_type"]), str(row["sector_code"])) for row in registry}
    return {
        (str(row["sector_type"]), str(row["sector_code"]))
        for row in rows
        if (str(row["sector_type"]), str(row["sector_code"])) in allowed
    }


def _verified_suspended_codes(
    conn,
    trade_date: str,
    members: dict[tuple[str, str], set[str]],
) -> set[str]:
    """Return strictly verified suspended members excluded from live coverage."""

    codes = sorted({code for sector_codes in members.values() for code in sector_codes})
    if not codes:
        return set()
    placeholders = ",".join("?" for _ in codes)
    rows = conn.execute(
        f"""
        SELECT DISTINCT stock_code
        FROM stock_master_history_v2
        WHERE as_of_date=?
          AND stock_code IN ({placeholders})
          AND is_suspended=1
          AND LOWER(COALESCE(quality_status, 'unknown')) IN ('passed', 'verified')
        """,
        [trade_date, *codes],
    ).fetchall()
    return {str(row["stock_code"]) for row in rows}


def get_market_discovery_readiness(
    trade_date: str,
    *,
    sector_type: str = "all",
    sector_code: str | None = None,
    sector_source_id: str | None = None,
    published_reader=None,
) -> dict[str, Any]:
    """Check point-in-time inputs for the reverse-discovery calculator.

    This function is deliberately read-only. It checks exact-date facts and
    never carries current membership or later observations backward.
    """

    selected_date = _normalize_date(trade_date)
    effective_source = sector_source_id or (
        EASTMONEY_QDC_SOURCE_ID
        if published_reader is not None and default_business_sector_source() == EASTMONEY_QDC_SOURCE_ID
        else None
    )
    if published_reader is not None and effective_source == EASTMONEY_QDC_SOURCE_ID:
        return published_reader(selected_date, sector_type=sector_type,
                                sector_code=sector_code, sector_source_id=effective_source)
    normalized_type = str(sector_type or "all").strip().lower()
    if normalized_type not in ("all", *ALLOWED_SECTOR_TYPES):
        raise ValueError("sector_type must be all, industry, or concept")
    normalized_code = str(sector_code or "").strip() or None
    if normalized_code and normalized_type == "all":
        raise ValueError("sector_code requires sector_type=industry or concept")
    sector_source_id = resolve_business_sector_source(sector_source_id)

    init_db()
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='choice_sector_registry_v2'"
        ).fetchone():
            return {
                "trade_date": selected_date,
                "sector_type": normalized_type,
                "sector_source_id": sector_source_id,
                "ready": False,
                "status": "missing",
                "summary": {"total_sectors": 0, "ready_sectors": 0},
                "sectors": [],
                "reason": "legacy_choice_sector_tables_not_loaded",
            }
        registry_rows = conn.execute(
            f"""
            SELECT sector_type, sector_code, canonical_name, quality_status, source_id, updated_at
            FROM choice_sector_registry_v2
            WHERE source_id=? AND market='CN_A_SHARE'
              AND sector_type IN ('industry', 'concept')
              {' AND sector_type=?' if normalized_type != 'all' else ''}
              {' AND sector_code=?' if normalized_code else ''}
            ORDER BY sector_type, canonical_name, sector_code
            """,
            [CHOICE_SECTOR_SOURCE_ID]
            + ([normalized_type] if normalized_type != "all" else [])
            + ([normalized_code] if normalized_code else []),
        ).fetchall()
        registry = [dict(row) for row in registry_rows]
        confirmed_empty_keys = _choice_confirmed_empty_observations(conn, selected_date, registry)
        members = _strict_membership(conn, selected_date, registry, sector_source_id)
        non_strict_members = _non_strict_membership_counts(conn, selected_date, registry, sector_source_id)
        suspended_codes = _verified_suspended_codes(conn, selected_date, members)
        active_members = {key: codes - suspended_codes for key, codes in members.items()}
        sector_daily = _ranked_sector_daily(
            conn,
            selected_date,
            sorted({str(row["sector_code"]) for row in registry}),
            sector_source_id,
        )
        stock_daily = _stock_daily_rows(conn, selected_date, active_members)
        moneyflow = _moneyflow_rows(conn, selected_date, active_members)

        calendar_rows = conn.execute(
            """
            SELECT is_open, quality_status, source_id, fetched_at
            FROM trade_calendar_v2
            WHERE market='CN_A_SHARE' AND trade_date=?
            ORDER BY CASE LOWER(COALESCE(quality_status, 'unknown'))
                WHEN 'passed' THEN 0 WHEN 'verified' THEN 0 ELSE 1 END,
                fetched_at DESC, source_id ASC
            """,
            (selected_date,),
        ).fetchall()
        snapshot_rows = conn.execute(
            """
            SELECT snapshot_type, market_status, snapshot_at, created_at
            FROM market_snapshot_daily_v2
            WHERE trade_date=?
            ORDER BY created_at DESC
            """,
            (selected_date,),
        ).fetchall()
        environment_rows = conn.execute(
            """
            SELECT score_version, quality_status, updated_at
            FROM market_environment_snapshot_v2
            WHERE trade_date=?
            ORDER BY updated_at DESC
            """,
            (selected_date,),
        ).fetchall()
    finally:
        conn.close()

    registry_count = len(registry)
    registry_status = "blocked" if not registry else (
        "passed"
        if all(
            _strict(row.get("quality_status"))
            or str(row.get("quality_status") or "") == "catalog_only"
            for row in registry
        )
        else "partial"
    )
    registry_by_key = {(str(row["sector_type"]), str(row["sector_code"])): row for row in registry}
    sector_results: list[dict[str, Any]] = []
    for key, registry_row in registry_by_key.items():
        member_codes = members.get(key, set())
        member_count = len(member_codes)
        active_member_codes = active_members.get(key, set())
        active_member_count = len(active_member_codes)
        empty_observation_confirmed = key in confirmed_empty_keys and member_count == 0
        member_status = "passed" if empty_observation_confirmed else _status(member_count, member_count if member_count else 0)
        daily_row = sector_daily.get(key[1])
        daily_missing = _missing_fields(daily_row, SECTOR_DAILY_REQUIRED_FIELDS)
        daily_complete = bool(daily_row) and not daily_missing and _strict((daily_row or {}).get("quality_status"))
        daily_status = "empty" if empty_observation_confirmed else (
            "blocked" if not daily_row or "pct_change" in daily_missing else (
                "passed" if daily_complete else "partial"
            )
        )
        stock_rows = stock_daily.get(key, [])
        stock_complete_count = sum(
            1 for row in stock_rows
            if _strict(row.get("quality_status")) and not _missing_fields(row, STOCK_DAILY_REQUIRED_FIELDS)
        )
        stock_observed_count = sum(1 for row in stock_rows if row.get("quality_status") or any(row.get(field) is not None for field in STOCK_DAILY_REQUIRED_FIELDS))
        stock_status = "empty" if empty_observation_confirmed else _status(active_member_count, stock_complete_count)
        capital_rows = moneyflow.get(key, [])
        direct_capital_count = sum(
            1 for row in capital_rows
            if _strict(row.get("quality_status")) and row.get("net_mf_amount") is not None
        )
        capital_status = "empty" if empty_observation_confirmed else _status(active_member_count, direct_capital_count)
        missing_items: list[str] = []
        if not member_count and not empty_observation_confirmed:
            missing_items.append("strict_membership")
        if daily_status == "blocked":
            missing_items.extend(f"sector_daily.{field}" for field in daily_missing or SECTOR_DAILY_REQUIRED_FIELDS)
        elif daily_missing:
            missing_items.extend(f"sector_daily.{field}" for field in daily_missing)
        if active_member_count and stock_complete_count < active_member_count:
            missing_items.append(f"stock_daily.coverage:{active_member_count - stock_complete_count}")
        if active_member_count and direct_capital_count < active_member_count:
            missing_items.append(f"capital_flow.net_mf_amount:{active_member_count - direct_capital_count}")
        sector_results.append(
            {
                "sector_type": key[0],
                "sector_code": key[1],
                "sector_name": registry_row.get("canonical_name"),
                "member_count": member_count,
                "active_member_count": active_member_count,
                "suspended_member_count": member_count - active_member_count,
                "empty_observation_confirmed": empty_observation_confirmed,
                "membership_status": member_status,
                "non_strict_member_count": non_strict_members.get(key, 0),
                "sector_daily": {
                    "status": daily_status,
                    "quality_status": (daily_row or {}).get("quality_status"),
                    "source_id": (daily_row or {}).get("source_id"),
                    "missing_fields": daily_missing,
                },
                "stock_daily": {
                    "status": stock_status,
                    "observed_count": stock_observed_count,
                    "complete_count": stock_complete_count,
                    "coverage_pct": round(stock_complete_count / active_member_count * 100, 2) if active_member_count else 0.0,
                    "required_fields": list(STOCK_DAILY_REQUIRED_FIELDS),
                },
                "capital_flow": {
                    "status": capital_status,
                    "data_mode": "direct" if direct_capital_count else "missing",
                    "complete_count": direct_capital_count,
                    "coverage_pct": round(direct_capital_count / member_count * 100, 2) if member_count else 0.0,
                    "required_fields": ["net_mf_amount"],
                },
                "can_compute_base_anomaly": active_member_count > 0 and daily_status == "passed" and stock_status == "passed" and member_status == "passed",
                "can_compute_capital_score": active_member_count > 0 and capital_status == "passed",
                "missing_items": missing_items,
            }
        )

    membership_covered = sum(1 for row in sector_results if row["membership_status"] == "passed")
    active_sector_count = sum(1 for row in sector_results if row["active_member_count"] > 0)
    empty_sector_count = sum(1 for row in sector_results if row["empty_observation_confirmed"])
    daily_usable = sum(
        1
        for row in sector_results
        if row["active_member_count"] > 0 and row["sector_daily"]["status"] == "passed"
    )
    stock_complete = sum(1 for row in sector_results if row["stock_daily"]["status"] == "passed")
    membership_status = _status(registry_count, membership_covered)
    sector_daily_status = _status(active_sector_count, daily_usable, blocked_when_empty=empty_sector_count == 0)
    active_member_total = sum(row["active_member_count"] for row in sector_results)
    stock_daily_status = _status(
        active_member_total,
        sum(row["stock_daily"]["complete_count"] for row in sector_results),
        blocked_when_empty=empty_sector_count == 0,
    )

    calendar = dict(calendar_rows[0]) if calendar_rows else None
    calendar_status = "blocked" if not calendar_rows or not bool(calendar and calendar.get("is_open")) else ("passed" if _strict(calendar.get("quality_status")) else "partial")
    snapshot = dict(snapshot_rows[0]) if snapshot_rows else None
    snapshot_status = "blocked" if not snapshot else ("passed" if str(snapshot.get("market_status") or "").lower() == "passed" else "partial")
    environment = dict(environment_rows[0]) if environment_rows else None
    environment_status = "blocked" if not environment else ("passed" if _strict(environment.get("quality_status")) else "partial")

    blocking_reasons: list[str] = []
    if registry_status == "blocked":
        blocking_reasons.append("sector_catalog_missing")
    if membership_status == "blocked":
        blocking_reasons.append("point_in_time_membership_missing")
    if sector_daily_status == "blocked":
        blocking_reasons.append("sector_daily_missing")
    if stock_daily_status == "blocked":
        blocking_reasons.append("stock_daily_core_coverage_missing")
    if calendar_status == "blocked":
        blocking_reasons.append("trade_calendar_missing_or_closed")
    if snapshot_status == "blocked":
        blocking_reasons.append("market_baseline_missing")

    warnings: list[str] = []
    if registry_status == "partial":
        warnings.append("sector_catalog_quality_partial")
    if membership_status == "partial":
        warnings.append("point_in_time_membership_incomplete")
    if sector_daily_status == "partial":
        warnings.append("sector_daily_required_fields_incomplete")
    if stock_daily_status == "partial":
        warnings.append("stock_daily_required_fields_or_coverage_incomplete")
    if calendar_status == "partial":
        warnings.append("trade_calendar_quality_partial")
    if snapshot_status == "partial":
        warnings.append("market_baseline_quality_partial")
    if environment_status != "passed":
        warnings.append("market_environment_unavailable_or_partial")

    core_status = "blocked" if blocking_reasons else (
        "passed"
        if all(item in {"passed", "empty"} for item in (registry_status, membership_status, sector_daily_status, stock_daily_status, calendar_status, snapshot_status))
        else "partial"
    )
    capital_complete = sum(row["capital_flow"]["complete_count"] for row in sector_results)
    capital_expected = active_member_total
    capital_status = "empty" if capital_expected == 0 else ("passed" if capital_complete >= capital_expected else ("partial" if capital_complete else "missing"))
    if capital_status not in {"passed", "empty"}:
        warnings.append("capital_flow_direct_coverage_incomplete")
    overall_status = "blocked" if core_status == "blocked" else ("passed" if core_status == "passed" and capital_status in {"passed", "empty"} else "partial")
    sector_scope = {
        "sector_type": normalized_type,
        "sector_code": normalized_code,
        "sector_count": registry_count,
    }
    sector_scope["sector_source_id"] = sector_source_id
    return {
        "contract_version": CONTRACT_VERSION,
        "trade_date": selected_date,
        "sector_scope": sector_scope,
        "status": overall_status,
        "core_status": core_status,
        "read_only": True,
        "writes_performed": False,
        "future_data_used": False,
        "can_compute_base_anomaly": core_status != "blocked" and daily_usable > 0,
        "can_compute_capital_score": capital_status == "passed",
        "capital_data_mode": "direct" if capital_status == "passed" else ("not_applicable" if capital_status == "empty" else "missing"),
        "layers": {
            "sector_catalog": {"status": registry_status, "sector_count": registry_count},
            "point_in_time_membership": {"status": membership_status, "covered_sector_count": membership_covered, "expected_sector_count": registry_count, "confirmed_empty_sector_count": empty_sector_count},
            "sector_daily": {"status": sector_daily_status, "usable_sector_count": daily_usable, "expected_sector_count": active_sector_count, "confirmed_empty_sector_count": empty_sector_count, "required_fields": list(SECTOR_DAILY_REQUIRED_FIELDS)},
            "stock_daily": {"status": stock_daily_status, "complete_sector_count": stock_complete, "complete_member_count": sum(row["stock_daily"]["complete_count"] for row in sector_results), "expected_member_count": active_member_total, "suspended_member_count": sum(row["suspended_member_count"] for row in sector_results), "required_fields": list(STOCK_DAILY_REQUIRED_FIELDS)},
            "capital_flow": {"status": capital_status, "complete_member_count": capital_complete, "expected_member_count": capital_expected, "data_mode": "direct" if capital_status == "passed" else ("not_applicable" if capital_status == "empty" else "missing"), "required_fields": ["net_mf_amount"]},
            "trade_calendar": {"status": calendar_status, "source_id": (calendar or {}).get("source_id"), "quality_status": (calendar or {}).get("quality_status")},
            "market_baseline": {"status": snapshot_status, "snapshot_type": (snapshot or {}).get("snapshot_type"), "market_status": (snapshot or {}).get("market_status")},
            "market_environment": {"status": environment_status, "score_version": (environment or {}).get("score_version"), "quality_status": (environment or {}).get("quality_status")},
        },
        "blocking_reasons": blocking_reasons,
        "warnings": sorted(set(warnings)),
        "rules": {
            "allowed_sector_types": list(ALLOWED_SECTOR_TYPES),
            "anomaly_statuses": list(ANOMALY_STATUSES),
            "candidate_types": list(CANDIDATE_TYPES),
            "candidate_statuses": list(CANDIDATE_STATUSES),
            "capital_data_modes": list(CAPITAL_DATA_MODES),
            "strict_quality_statuses": sorted(STRICT_QUALITY),
            "membership_rule": "exact target trade_date; no current-membership carry-back",
            "daily_rule": "exact target trade_date; latest quality-ranked source only",
            "sector_source_rule": (
                "Choice fixed catalog + Choice dated membership + Choice canonical metrics only"
                "Choice fixed catalog + Choice dated membership + Choice canonical metrics only"
            ),
            "future_data_rule": "trade_date and point-in-time membership are exact; later observations are excluded",
            "capital_rule": "net_mf_amount is direct only; missing capital is not imputed",
        },
        "sectors": sector_results,
    }
