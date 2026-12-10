"""Canonical sector daily facts derived from dated members and stock daily facts.

The source tables remain the evidence layer.  This module only builds the
system read model when both membership evidence and stock prices are present.
It never carries a current membership backward into history.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any, Iterable

from app.data_history.trade_calendar import get_open_trade_dates, get_trade_calendar_quality
from app.db.connection import get_conn, init_db
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


CANONICAL_SOURCE_ID = "derived/sector_daily_canonical_v1"
CANONICAL_DATA_VERSION = "sector_daily_canonical_v3_state_aware"
STOCK_DAILY_SOURCE_ID = "v2/stock_daily_v2"
STOCK_BASIC_SOURCE_IDS = ("tushare_relay/stock_basic", "tushare/stock_basic")
HISTORY_STATE_SOURCE_ID = "tushare_relay/history-state-materialized"
CHOICE_ZERO_VOLUME_STATE_SOURCE_ID = "choice/excel-zero-volume-state"
HISTORY_STATE_SOURCE_IDS = (HISTORY_STATE_SOURCE_ID, "tushare/history-state-materialized", CHOICE_ZERO_VOLUME_STATE_SOURCE_ID)
STRICT_STATUSES = ("passed", "verified")
INTERVAL_SOURCE_ID = "tushare/index_member_all"


def _normalize_date(value: str) -> str:
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade date: {value!r}") from exc


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _chunks(values: list[str], size: int = 500) -> Iterable[list[str]]:
    for index in range(0, len(values), size):
        yield values[index : index + size]


def _registry(
    conn: Any,
    sector_codes: set[str] | None = None,
    *,
    sector_source_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses = ["market='CN_A_SHARE'"]
    params: list[Any] = []
    if sector_codes:
        codes = sorted(sector_codes)
        parts: list[str] = []
        for batch in _chunks(codes):
            parts.append(f"sector_code IN ({','.join('?' for _ in batch)})")
            params.extend(batch)
        clauses.append("(" + " OR ".join(parts) + ")")
    if sector_source_id == CHOICE_SECTOR_SOURCE_ID:
        clauses.append("source_id=?")
        params.append(CHOICE_SECTOR_SOURCE_ID)
        rows = conn.execute(
            "SELECT sector_id, sector_type, sector_code, canonical_name "
            "FROM choice_sector_registry_v2 WHERE " + " AND ".join(clauses) +
            " ORDER BY sector_type, sector_code",
            params,
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT sector_id, sector_type, sector_code, canonical_name "
            "FROM sector_registry_v2 WHERE " + " AND ".join(clauses) +
            " ORDER BY sector_type, sector_code",
            params,
        ).fetchall()
    return [dict(row) for row in rows]


def _members_for_date(
    conn: Any,
    trade_date: str,
    sector_codes: set[str] | None = None,
    *,
    membership_source_id: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Return one evidence-backed member set per sector.

    Historical Shenwan intervals have priority for industries.  Exact dated
    snapshots are used for all other sectors and for industries without an
    interval.  There is intentionally no latest-prior snapshot fallback.
    """

    if membership_source_id == CHOICE_SECTOR_SOURCE_ID:
        exact_params: list[Any] = [CHOICE_SECTOR_SOURCE_ID, trade_date, *(*STRICT_STATUSES, "partial")]
        exact_clauses = [
            "source_id=?",
            "as_of_date=?",
            "is_member=1",
            "LOWER(COALESCE(quality_status,'unknown')) IN (?,?,?)",
        ]
        if sector_codes:
            codes = sorted(sector_codes)
            exact_clauses.append("sector_code IN (" + ",".join("?" for _ in codes) + ")")
            exact_params.extend(codes)
        exact_rows = conn.execute(
            "SELECT sector_id, sector_type, sector_code, stock_code, source_id, "
            "as_of_date FROM choice_sector_membership_v2 WHERE " + " AND ".join(exact_clauses) +
            " ORDER BY sector_code, stock_code",
            exact_params,
        ).fetchall()
        result: dict[str, dict[str, Any]] = {}
        for row in exact_rows:
            code = str(row["sector_code"])
            item = result.setdefault(
                code,
                {
                    "sector_id": row["sector_id"],
                    "sector_type": row["sector_type"],
                    "sector_code": code,
                    "sector_name": "",
                    "member_source_id": row["source_id"],
                    "membership_as_of_date": row["as_of_date"],
                    "stocks": {},
                },
            )
            item["stocks"][str(row["stock_code"])] = ""
        return result

    params: list[Any] = [trade_date, trade_date, *STRICT_STATUSES]
    clauses = [
        "sector_type='industry'",
        "in_date<=?",
        "(out_date IS NULL OR out_date>?)",
        "LOWER(COALESCE(quality_status,'unknown')) IN (?,?)",
    ]
    if sector_codes:
        codes = sorted(sector_codes)
        clauses.append("sector_code IN (" + ",".join("?" for _ in codes) + ")")
        params.extend(codes)
    interval_rows = conn.execute(
        "SELECT sector_id, sector_type, sector_code, sector_name, stock_code, "
        "stock_name, source_id, in_date AS membership_as_of_date "
        "FROM sector_membership_interval_v2 WHERE " + " AND ".join(clauses) +
        " ORDER BY sector_code, stock_code",
        params,
    ).fetchall()
    result: dict[str, dict[str, Any]] = {}
    for row in interval_rows:
        item = result.setdefault(
            str(row["sector_code"]),
            {
                "sector_id": row["sector_id"],
                "sector_type": row["sector_type"],
                "sector_code": row["sector_code"],
                "sector_name": row["sector_name"],
                "member_source_id": row["source_id"],
                "membership_as_of_date": trade_date,
                "stocks": {},
            },
        )
        item["stocks"][str(row["stock_code"])] = str(row["stock_name"] or "")

    exact_params: list[Any] = [trade_date, *STRICT_STATUSES]
    exact_clauses = [
        "as_of_date=?",
        "is_member=1",
        "LOWER(COALESCE(quality_status,'unknown')) IN (?,?)",
    ]
    if sector_codes:
        codes = sorted(sector_codes)
        exact_clauses.append("sector_code IN (" + ",".join("?" for _ in codes) + ")")
        exact_params.extend(codes)
    exact_rows = conn.execute(
        "SELECT sector_id, sector_type, sector_code, stock_code, source_id, "
        "as_of_date FROM sector_membership_v2 WHERE " + " AND ".join(exact_clauses) +
        " ORDER BY sector_code, stock_code",
        exact_params,
    ).fetchall()
    for row in exact_rows:
        code = str(row["sector_code"])
        if code in result and result[code]["sector_type"] == "industry":
            continue
        item = result.setdefault(
            code,
            {
                "sector_id": row["sector_id"],
                "sector_type": row["sector_type"],
                "sector_code": code,
                "sector_name": "",
                "member_source_id": row["source_id"],
                "membership_as_of_date": row["as_of_date"],
                "stocks": {},
            },
        )
        item["stocks"][str(row["stock_code"])] = ""
    return result


def _stock_daily_for_date(conn: Any, trade_date: str) -> dict[str, dict[str, Any]]:
    from app.data_history.stock_daily import STOCK_DAILY_MARKET_SOURCES, select_stock_daily_facts
    rows = conn.execute(
        "SELECT stock_code, trade_date, stock_name, close, pre_close, pct_change, volume, amount, source_id, fetched_at "
        f"FROM stock_daily_v2 WHERE trade_date=? AND source_id IN ({','.join('?' for _ in STOCK_DAILY_MARKET_SOURCES)}) "
        "AND LOWER(COALESCE(quality_status,'unknown')) IN (?,?)",
        (trade_date, *STOCK_DAILY_MARKET_SOURCES, *STRICT_STATUSES),
    ).fetchall()
    return {str(row["stock_code"]): row for row in select_stock_daily_facts(rows)}


def _parse_basic_date(value: Any) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError:
        return None


def _stock_basic_for_date(conn: Any, trade_date: str) -> dict[str, dict[str, Any]]:
    """Return dated listing status for the requested trade date.

    A current stock master can contain newly listed securities.  Such a code is
    valid for the current catalog but must not enlarge an earlier day's
    constituent denominator.  Unknown listing dates remain eligible because
    the master record is incomplete, not evidence that the security was absent.
    """

    rows = conn.execute(
        """
        SELECT stock_code, stock_name, list_date, delist_date, source_id
        FROM stock_basic_v2
        WHERE source_id IN (?,?)
          AND LOWER(COALESCE(quality_status,'unknown')) IN (?,?)
        ORDER BY fetched_at ASC, source_id ASC
        """,
        (*STOCK_BASIC_SOURCE_IDS, *STRICT_STATUSES),
    ).fetchall()
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        listed_on = _parse_basic_date(row["list_date"])
        delisted_on = _parse_basic_date(row["delist_date"])
        item = dict(row)
        item["is_active_on_date"] = not (
            (listed_on and listed_on > trade_date)
            or (delisted_on and delisted_on <= trade_date)
        )
        result[str(row["stock_code"])] = item
    return result


def _stock_state_for_date(conn: Any, trade_date: str) -> dict[str, dict[str, Any]]:
    """Return strict point-in-time state used to identify full-day suspensions."""

    placeholders = ",".join("?" for _ in HISTORY_STATE_SOURCE_IDS)
    rows = conn.execute(
        """
        SELECT stock_code, is_suspended, quality_status
        FROM stock_master_history_v2
        WHERE as_of_date=? AND source_id IN (""" + placeholders + """)
          AND LOWER(COALESCE(quality_status,'unknown')) IN (?,?)
        ORDER BY fetched_at ASC, source_id ASC
        """,
        (trade_date, *HISTORY_STATE_SOURCE_IDS, *STRICT_STATUSES),
    ).fetchall()
    return {str(row["stock_code"]): dict(row) for row in rows}


def _pct_change(row: dict[str, Any]) -> float | None:
    if row.get("pct_change") is not None:
        try:
            return float(row["pct_change"])
        except (TypeError, ValueError):
            return None
    try:
        close = float(row["close"])
        pre_close = float(row["pre_close"])
        return (close / pre_close - 1) * 100 if pre_close else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _build_rows(
    conn: Any,
    trade_date: str,
    registry: list[dict[str, Any]],
    *,
    membership_source_id: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    members = _members_for_date(
        conn,
        trade_date,
        {str(row["sector_code"]) for row in registry},
        membership_source_id=membership_source_id,
    )
    stocks = _stock_daily_for_date(conn, trade_date)
    stock_basic = _stock_basic_for_date(conn, trade_date)
    stock_state = _stock_state_for_date(conn, trade_date)
    rows: list[dict[str, Any]] = []
    counts = {
        "expected_sector_count": len(registry),
        "member_evidence_sector_count": 0,
        "stock_complete_sector_count": 0,
        "recoverable_sector_count": 0,
        "recoverable_missing_sector_count": 0,
        "missing_membership_sector_count": 0,
        "missing_stock_sector_count": 0,
        "raw_missing_sector_count": 0,
        "non_active_sector_count": 0,
        "excluded_non_active_member_count": 0,
        "excluded_non_active_member_codes": [],
        "suspended_only_sector_count": 0,
        "excluded_suspended_member_count": 0,
        "excluded_suspended_member_codes": [],
        "confirmed_empty_sector_count": 0,
    }
    if membership_source_id == CHOICE_SECTOR_SOURCE_ID:
        raw_present = {
            str(row["sector_code"])
            for row in conn.execute(
                "SELECT DISTINCT sector_code FROM sector_daily_canonical_v2 "
                "WHERE trade_date=? AND member_source_id=?",
                (trade_date, CHOICE_SECTOR_SOURCE_ID),
            ).fetchall()
        }
    else:
        raw_present = {
            str(row["sector_code"])
            for row in conn.execute(
                "SELECT DISTINCT sector_code FROM sector_daily_v2 WHERE trade_date=?",
                (trade_date,),
            ).fetchall()
        }
    confirmed_empty_codes: set[str] = set()
    if membership_source_id == CHOICE_SECTOR_SOURCE_ID:
        confirmed_empty_codes = {
            str(row["sector_code"])
            for row in conn.execute(
                """
                SELECT sector_code
                FROM choice_sector_observation_v2
                WHERE as_of_date=? AND is_accounted=1
                  AND (
                    (source_status='no_observation' AND verification_state='confirmed')
                    OR (source_status='ok' AND observation_state='members_observed'
                        AND usable_member_count=0)
                  )
                """,
                (trade_date,),
            ).fetchall()
        }
    for registered in registry:
        code = str(registered["sector_code"])
        evidence = members.get(code)
        if not evidence or not evidence.get("stocks"):
            if code in confirmed_empty_codes:
                counts["confirmed_empty_sector_count"] += 1
                continue
            counts["missing_membership_sector_count"] += 1
            if code not in raw_present:
                counts["raw_missing_sector_count"] += 1
            continue
        counts["member_evidence_sector_count"] += 1
        raw_member_stocks = evidence["stocks"]
        listed_member_stocks = {
            stock_code: stock_name
            for stock_code, stock_name in raw_member_stocks.items()
            if stock_code not in stock_basic
            or bool(stock_basic[stock_code].get("is_active_on_date"))
        }
        excluded_non_active_codes = sorted(set(raw_member_stocks) - set(listed_member_stocks))
        member_stocks = {
            stock_code: stock_name
            for stock_code, stock_name in listed_member_stocks.items()
            if stock_code not in stock_state
            or stock_state[stock_code].get("is_suspended") != 1
        }
        excluded_suspended_codes = sorted(set(listed_member_stocks) - set(member_stocks))
        if excluded_non_active_codes:
            counts["excluded_non_active_member_count"] += len(excluded_non_active_codes)
            counts["excluded_non_active_member_codes"].extend(excluded_non_active_codes[:50])
        if excluded_suspended_codes:
            counts["excluded_suspended_member_count"] += len(excluded_suspended_codes)
            counts["excluded_suspended_member_codes"].extend(excluded_suspended_codes[:50])
        if not member_stocks:
            if excluded_suspended_codes and not excluded_non_active_codes:
                counts["suspended_only_sector_count"] += 1
            else:
                counts["non_active_sector_count"] += 1
            continue
        if code not in raw_present:
            counts["raw_missing_sector_count"] += 1
        observations: list[tuple[str, dict[str, Any], float]] = []
        for stock_code in member_stocks:
            stock = stocks.get(stock_code)
            pct = _pct_change(stock or {}) if stock else None
            if stock and pct is not None:
                observations.append((stock_code, stock, pct))
        member_count = len(member_stocks)
        observed_count = len(observations)
        coverage_pct = round(observed_count / member_count * 100, 4) if member_count else 0.0
        if observed_count == 0:
            counts["missing_stock_sector_count"] += 1
            continue
        if observed_count != member_count:
            counts["missing_stock_sector_count"] += 1
        else:
            counts["stock_complete_sector_count"] += 1
        if observed_count != member_count:
            continue

        amount_values = [stock.get("amount") for _, stock, _ in observations if stock.get("amount") is not None]
        volume_values = [stock.get("volume") for _, stock, _ in observations if stock.get("volume") is not None]
        leader_code, leader_stock, _ = max(observations, key=lambda item: item[2])
        rows.append(
            {
                "trade_date": trade_date,
                "sector_id": registered["sector_id"],
                "sector_type": registered["sector_type"],
                "sector_code": code,
                "sector_name": registered["canonical_name"],
                "pct_change": round(sum(item[2] for item in observations) / observed_count, 6),
                "amount": sum(float(value) for value in amount_values) if amount_values else None,
                "volume": sum(float(value) for value in volume_values) if volume_values else None,
                "turnover": None,
                "total_market_value": None,
                "up_count": sum(1 for _, _, pct in observations if pct > 0),
                "down_count": sum(1 for _, _, pct in observations if pct < 0),
                "stock_count": member_count,
                "observed_stock_count": observed_count,
                "missing_stock_count": member_count - observed_count,
                "leader_stock_code": leader_code,
                "leader_stock_name": str(leader_stock.get("stock_name") or member_stocks.get(leader_code) or ""),
                "member_source_id": evidence["member_source_id"],
                "membership_as_of_date": evidence["membership_as_of_date"],
                "stock_daily_source_id": STOCK_DAILY_SOURCE_ID,
                "calculation_method": "equal_weight_constituent_return_v3_state_aware",
                "coverage_pct": coverage_pct,
                "quality_status": "passed",
                "data_version": CANONICAL_DATA_VERSION,
                "evidence_json": json.dumps(
                    {
                        "trade_date": trade_date,
                        "member_source_id": evidence["member_source_id"],
                        "membership_as_of_date": evidence["membership_as_of_date"],
                        "stock_daily_source_id": STOCK_DAILY_SOURCE_ID,
                        "stock_daily_source_ids": sorted({stock['source_id'] for _, stock, _ in observations}),
                "member_count": member_count,
                "raw_member_count": len(raw_member_stocks),
                "excluded_non_active_member_count": len(excluded_non_active_codes),
                "excluded_non_active_member_codes": excluded_non_active_codes,
                "excluded_suspended_member_count": len(excluded_suspended_codes),
                "excluded_suspended_member_codes": excluded_suspended_codes,
                "observed_stock_count": observed_count,
                "coverage_pct": coverage_pct,
                "calculation_method": "equal_weight_constituent_return_v3_state_aware",
                "stock_basic_source_ids": sorted({stock_basic[c]["source_id"] for c in raw_member_stocks if c in stock_basic}),
                "history_state_source_id": HISTORY_STATE_SOURCE_ID,
                "history_state_source_ids": list(HISTORY_STATE_SOURCE_IDS),
                "point_in_time_membership_rule": (
                    "list_date <= trade_date and "
                    "(delist_date is null or delist_date > trade_date); "
                    "unknown dates remain eligible"
                ),
                "point_in_time_observability_rule": (
                    "full_day is_suspended=1 members are excluded; "
                    "unknown suspension state remains eligible"
                ),
                        "amount_formula": "sum(stock_daily_v2.amount)",
                        "volume_formula": "sum(stock_daily_v2.volume)",
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                "calculated_at": _now(),
            }
        )
        counts["recoverable_sector_count"] += 1
        if code not in raw_present:
            counts["recoverable_missing_sector_count"] += 1
    counts["excluded_non_active_member_codes"] = sorted(
        set(counts["excluded_non_active_member_codes"])
    )
    counts["excluded_suspended_member_codes"] = sorted(
        set(counts["excluded_suspended_member_codes"])
    )
    counts["raw_present_sector_count"] = len(registry) - counts["raw_missing_sector_count"]
    return rows, counts


def audit_sector_daily_recovery(
    *,
    start_date: str,
    end_date: str,
    sector_codes: list[str] | None = None,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    """Audit whether missing system-sector rows can be rebuilt safely."""

    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    dates = get_open_trade_dates(start, end, market="CN_A_SHARE")
    if not dates:
        return {"status": "blocked", "reason": "no_open_trade_dates", "days": []}
    init_db()
    conn = get_conn()
    try:
        registry = _registry(
            conn,
            {str(code).strip() for code in sector_codes or []} or None,
            sector_source_id=sector_source_id,
        )
        days: list[dict[str, Any]] = []
        for trade_date in dates:
            _, counts = _build_rows(
                conn,
                trade_date,
                registry,
                membership_source_id=sector_source_id,
            )
            days.append({"trade_date": trade_date, **counts})
    finally:
        conn.close()
    raw_missing = sum(int(day["raw_missing_sector_count"] or 0) for day in days)
    recoverable_missing = sum(int(day["recoverable_missing_sector_count"] or 0) for day in days)
    return {
        "status": "passed" if raw_missing == 0 else "partial" if recoverable_missing else "blocked",
        "start_date": dates[0],
        "end_date": dates[-1],
        "trade_date_count": len(dates),
        "sector_count": len(registry),
        "raw_missing_sector_count": raw_missing,
        "recoverable_missing_sector_count": recoverable_missing,
        "days": days,
    }


def materialize_sector_daily_canonical(
    *,
    start_date: str,
    end_date: str,
    sector_codes: list[str] | None = None,
    only_missing_raw: bool = False,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    """Build complete canonical rows; incomplete inputs are reported, not filled."""

    audit = audit_sector_daily_recovery(
        start_date=start_date,
        end_date=end_date,
        sector_codes=sector_codes,
        sector_source_id=sector_source_id,
    )
    init_db()
    conn = get_conn()
    written = 0
    skipped_existing = 0
    replaced_existing = 0
    day_results: list[dict[str, Any]] = []
    registry = _registry(
        conn,
        {str(code).strip() for code in sector_codes or []} or None,
        sector_source_id=sector_source_id,
    )
    try:
        for day in audit["days"]:
            trade_date = str(day["trade_date"])
            rows, counts = _build_rows(
                conn,
                trade_date,
                registry,
                membership_source_id=sector_source_id,
            )
            if only_missing_raw:
                if sector_source_id == CHOICE_SECTOR_SOURCE_ID:
                    raw_codes = {
                        str(row["sector_code"])
                        for row in conn.execute(
                            "SELECT DISTINCT sector_code FROM sector_daily_canonical_v2 "
                            "WHERE trade_date=? AND member_source_id=? AND data_version=?",
                            (trade_date, CHOICE_SECTOR_SOURCE_ID, CANONICAL_DATA_VERSION),
                        ).fetchall()
                    }
                else:
                    raw_codes = {
                        str(row["sector_code"])
                        for row in conn.execute(
                            "SELECT DISTINCT sector_code FROM sector_daily_v2 WHERE trade_date=?",
                            (trade_date,),
                        ).fetchall()
                    }
                rows = [row for row in rows if row["sector_code"] not in raw_codes]
            filtered_rows: list[dict[str, Any]] = []
            for row in rows:
                exists = conn.execute(
                    "SELECT member_source_id, data_version FROM sector_daily_canonical_v2 "
                    "WHERE trade_date=? AND sector_code=?",
                    (row["trade_date"], row["sector_code"]),
                ).fetchone()
                if exists:
                    existing_source_id = str(exists["member_source_id"] or "")
                    if (
                        sector_source_id == CHOICE_SECTOR_SOURCE_ID
                        and (
                            existing_source_id != CHOICE_SECTOR_SOURCE_ID
                            or str(exists["data_version"] or "") != CANONICAL_DATA_VERSION
                        )
                    ):
                        filtered_rows.append(row)
                        replaced_existing += 1
                    else:
                        skipped_existing += 1
                else:
                    filtered_rows.append(row)
            if filtered_rows:
                conn.executemany(
                    """
                    INSERT INTO sector_daily_canonical_v2
                    (trade_date, sector_id, sector_type, sector_code, sector_name,
                     pct_change, amount, volume, turnover, total_market_value,
                     up_count, down_count, stock_count, observed_stock_count,
                     missing_stock_count, leader_stock_code, leader_stock_name,
                     member_source_id, membership_as_of_date, stock_daily_source_id,
                     calculation_method, coverage_pct, quality_status, data_version,
                     evidence_json, calculated_at)
                    VALUES
                    (:trade_date, :sector_id, :sector_type, :sector_code, :sector_name,
                     :pct_change, :amount, :volume, :turnover, :total_market_value,
                     :up_count, :down_count, :stock_count, :observed_stock_count,
                     :missing_stock_count, :leader_stock_code, :leader_stock_name,
                     :member_source_id, :membership_as_of_date, :stock_daily_source_id,
                     :calculation_method, :coverage_pct, :quality_status, :data_version,
                     :evidence_json, :calculated_at)
                    ON CONFLICT(trade_date, sector_code) DO UPDATE SET
                        sector_name=excluded.sector_name,
                        pct_change=excluded.pct_change,
                        amount=excluded.amount,
                        volume=excluded.volume,
                        up_count=excluded.up_count,
                        down_count=excluded.down_count,
                        stock_count=excluded.stock_count,
                        observed_stock_count=excluded.observed_stock_count,
                        missing_stock_count=excluded.missing_stock_count,
                        leader_stock_code=excluded.leader_stock_code,
                        leader_stock_name=excluded.leader_stock_name,
                        member_source_id=excluded.member_source_id,
                        membership_as_of_date=excluded.membership_as_of_date,
                        stock_daily_source_id=excluded.stock_daily_source_id,
                        calculation_method=excluded.calculation_method,
                        coverage_pct=excluded.coverage_pct,
                        quality_status=excluded.quality_status,
                        data_version=excluded.data_version,
                        evidence_json=excluded.evidence_json,
                        calculated_at=excluded.calculated_at
                    """,
                    filtered_rows,
                )
                conn.commit()
                written += len(filtered_rows)
            day_results.append({"trade_date": trade_date, **counts, "written_count": len(filtered_rows)})
    finally:
        conn.close()
    unresolved_raw_missing = max(
        int(audit.get("raw_missing_sector_count") or 0)
        - int(audit.get("recoverable_missing_sector_count") or 0),
        0,
    )
    return {
        "status": (
            "passed"
            if unresolved_raw_missing == 0
            else "partial"
            if written or skipped_existing
            else audit.get("status")
        ),
        "start_date": audit["start_date"],
        "end_date": audit["end_date"],
        "trade_date_count": audit["trade_date_count"],
        "sector_count": audit["sector_count"],
        "written_count": written,
        "skipped_existing_count": skipped_existing,
        "replaced_existing_count": replaced_existing,
        "unresolved_raw_missing_sector_count": unresolved_raw_missing,
        "only_missing_raw": only_missing_raw,
        "days": day_results,
    }


def _list_choice_system_sector_daily_records(
    *,
    trade_date: str | None,
    start_date: str | None,
    end_date: str | None,
    sector_code: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    clauses = ["c.member_source_id=?"]
    params: list[Any] = [CHOICE_SECTOR_SOURCE_ID]
    for column, value in (("c.trade_date", trade_date), ("c.sector_code", sector_code)):
        if value:
            clauses.append(f"{column}=?")
            params.append(_normalize_date(value) if column == "c.trade_date" else str(value).strip())
    if start_date:
        clauses.append("c.trade_date>=?")
        params.append(_normalize_date(start_date))
    if end_date:
        clauses.append("c.trade_date<=?")
        params.append(_normalize_date(end_date))
    params.append(max(1, min(int(limit), 5000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT c.trade_date, c.sector_code, c.sector_name, c.pct_change,
                   c.amount, c.volume, c.turnover, c.total_market_value,
                   c.up_count, c.down_count, c.stock_count,
                   c.leader_stock_code, c.leader_stock_name,
                   'derived/sector_daily_canonical_v1' AS source_id,
                   c.calculated_at AS fetched_at, NULL AS baseline_id,
                   NULL AS source_probe_job_id, c.data_version, c.quality_status,
                   NULL AS raw_hash, c.evidence_json AS raw_json,
                   'canonical' AS record_layer,
                   c.member_source_id, c.membership_as_of_date,
                   c.stock_daily_source_id, c.calculation_method,
                   c.coverage_pct
            FROM sector_daily_canonical_v2 c
            WHERE """ + " AND ".join(clauses) +
            " ORDER BY c.trade_date DESC, c.pct_change DESC, c.sector_code LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def list_system_sector_daily_records(
    *,
    trade_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    sector_code: str | None = None,
    limit: int = 500,
    sector_source_id: str | None = None,
) -> list[dict[str, Any]]:
    init_db()
    if sector_source_id == CHOICE_SECTOR_SOURCE_ID:
        return _list_choice_system_sector_daily_records(
            trade_date=trade_date,
            start_date=start_date,
            end_date=end_date,
            sector_code=sector_code,
            limit=limit,
        )
    if sector_source_id is not None:
        raise ValueError(f"Unsupported sector_source_id: {sector_source_id}")
    clauses: list[str] = []
    params: list[Any] = []
    for column, value in (("trade_date", trade_date), ("sector_code", sector_code)):
        if value:
            clauses.append(f"{column}=?")
            params.append(_normalize_date(value) if column == "trade_date" else str(value).strip())
    if start_date:
        clauses.append("trade_date>=?")
        params.append(_normalize_date(start_date))
    if end_date:
        clauses.append("trade_date<=?")
        params.append(_normalize_date(end_date))
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    params.append(max(1, min(int(limit), 5000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM sector_daily_system_v2" + where +
            " ORDER BY trade_date DESC, pct_change DESC, sector_code LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _get_choice_system_sector_daily_quality(*, trade_date: str | None = None) -> dict[str, Any]:
    init_db()
    selected = _normalize_date(trade_date) if trade_date else None
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='choice_sector_registry_v2'"
        ).fetchone():
            return {
                "source_id": CHOICE_SECTOR_SOURCE_ID,
                "trade_date": selected,
                "expected_sectors": 0,
                "observed_sectors": 0,
                "coverage_pct": 0.0,
                "status": "legacy_table_not_loaded",
            }
        expected = int(
            conn.execute(
                "SELECT COUNT(*) AS value FROM choice_sector_registry_v2 "
                "WHERE market='CN_A_SHARE' AND source_id=?",
                (CHOICE_SECTOR_SOURCE_ID,),
            ).fetchone()["value"]
            or 0
        )
        if selected is None:
            selected_row = conn.execute(
                """
                SELECT MAX(trade_date) AS value
                FROM sector_daily_canonical_v2
                WHERE member_source_id=?
                """,
                (CHOICE_SECTOR_SOURCE_ID,),
            ).fetchone()
            selected = str(selected_row["value"] or "") or None
            if selected is None:
                selected_row = conn.execute(
                    """
                    SELECT MAX(o.as_of_date) AS value
                    FROM choice_sector_observation_v2 o
                    JOIN choice_sector_registry_v2 r
                      ON r.sector_id=o.sector_id
                     AND r.source_id=?
                    """,
                    (CHOICE_SECTOR_SOURCE_ID,),
                ).fetchone()
                selected = str(selected_row["value"] or "") or None
        params = (selected or "",)
        observation = conn.execute(
            """
            SELECT
                COUNT(DISTINCT o.sector_code) AS observation_sector_count,
                COUNT(DISTINCT CASE WHEN o.is_accounted=1 THEN o.sector_code END) AS accounted_sector_count,
                COUNT(DISTINCT CASE WHEN o.is_accounted=1 AND o.observation_state='members_observed'
                                    THEN o.sector_code END) AS member_observed_count,
                COUNT(DISTINCT CASE WHEN o.is_accounted=1 AND o.source_status='no_observation'
                                    AND o.verification_state='confirmed' THEN o.sector_code END)
                + COUNT(DISTINCT CASE WHEN o.is_accounted=1 AND o.source_status='ok'
                                    AND o.observation_state='members_observed'
                                    AND o.usable_member_count=0 THEN o.sector_code END)
                  AS confirmed_empty_count,
                COUNT(DISTINCT CASE WHEN o.is_accounted=0 THEN o.sector_code END) AS unresolved_sector_count
            FROM choice_sector_observation_v2 o
            JOIN choice_sector_registry_v2 r
              ON r.sector_id=o.sector_id
             AND r.source_id=?
            WHERE o.as_of_date=?
            """,
            (CHOICE_SECTOR_SOURCE_ID, *params),
        ).fetchone()
        metric_count = int(
            conn.execute(
                "SELECT COUNT(DISTINCT sector_code) AS value FROM sector_daily_canonical_v2 "
                "WHERE trade_date=? AND member_source_id=?",
                (selected or "", CHOICE_SECTOR_SOURCE_ID),
            ).fetchone()["value"]
            or 0
        )
        registry = _registry(conn, sector_source_id=CHOICE_SECTOR_SOURCE_ID)
        selected_members = _members_for_date(
            conn,
            selected or "",
            {str(row["sector_code"]) for row in registry},
            membership_source_id=CHOICE_SECTOR_SOURCE_ID,
        ) if selected else {}
        stock_basic = _stock_basic_for_date(conn, selected) if selected else {}
        stock_state = _stock_state_for_date(conn, selected) if selected else {}
        non_active_codes = {
            code
            for code, evidence in selected_members.items()
            if evidence.get("stocks")
            and not any(
                stock_code not in stock_basic
                or bool(stock_basic[stock_code].get("is_active_on_date"))
                for stock_code in evidence["stocks"]
            )
        }
        suspended_only_codes = {
            code
            for code, evidence in selected_members.items()
            if evidence.get("stocks")
            and (
                active_listed := [
                    stock_code
                    for stock_code in evidence["stocks"]
                    if stock_code not in stock_basic
                    or bool(stock_basic[stock_code].get("is_active_on_date"))
                ]
            )
            and all(
                stock_code in stock_state
                and stock_state[stock_code].get("is_suspended") == 1
                for stock_code in active_listed
            )
            and code not in non_active_codes
        }
        confirmed_empty_count = int(observation["confirmed_empty_count"] or 0)
        confirmed_empty_codes = {
            str(row["sector_code"])
            for row in conn.execute(
                """
                SELECT sector_code
                FROM choice_sector_observation_v2
                WHERE as_of_date=? AND is_accounted=1
                  AND (
                    (source_status='no_observation' AND verification_state='confirmed')
                    OR (source_status='ok' AND observation_state='members_observed'
                        AND usable_member_count=0)
                  )
                """,
                (selected or "",),
            ).fetchall()
        }
        resolved = (
            metric_count
            + confirmed_empty_count
            + len(non_active_codes)
            + len(suspended_only_codes)
        )
        missing_rows = conn.execute(
            """
            SELECT r.sector_type, r.sector_code, r.canonical_name AS sector_name
            FROM choice_sector_registry_v2 r
            WHERE r.market='CN_A_SHARE' AND r.source_id=?
              AND NOT EXISTS (
                  SELECT 1
                  FROM sector_daily_canonical_v2 c
                  WHERE c.trade_date=?
                    AND c.sector_code=r.sector_code
                    AND c.member_source_id=?
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM choice_sector_observation_v2 o
                  WHERE o.sector_id=r.sector_id
                    AND o.as_of_date=?
                    AND o.is_accounted=1
                    AND o.source_status='no_observation'
                    AND o.verification_state='confirmed'
              )
            ORDER BY r.sector_type, r.canonical_name, r.sector_code
            LIMIT 500
            """,
            (CHOICE_SECTOR_SOURCE_ID, selected or "", CHOICE_SECTOR_SOURCE_ID, selected or ""),
        ).fetchall()
        source_rows = conn.execute(
            """
            SELECT 'derived/sector_daily_canonical_v1' AS source_id,
                   'canonical' AS record_layer,
                   COUNT(*) AS row_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   MAX(calculated_at) AS latest_fetched_at
            FROM sector_daily_canonical_v2
            WHERE trade_date=? AND member_source_id=?
            """,
            (selected or "", CHOICE_SECTOR_SOURCE_ID),
        ).fetchall()
    finally:
        conn.close()
    missing_count = max(expected - resolved, 0)
    missing_sector_records = [
        dict(row) for row in missing_rows
        if str(row["sector_code"]) not in non_active_codes
        and str(row["sector_code"]) not in confirmed_empty_codes
    ]
    status = "blocked" if expected == 0 else (
        "passed" if missing_count == 0 else "partial" if resolved else "blocked"
    )
    return {
        "trade_date": selected,
        "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
        "expected_sector_count": expected,
        "raw_sector_count": 0,
        "canonical_sector_count": metric_count,
        "metric_sector_count": metric_count,
        "confirmed_empty_count": confirmed_empty_count,
        "resolved_sector_count": resolved,
        "missing_sector_count": missing_count,
        "non_active_sector_count": len(non_active_codes),
        "non_active_sector_codes": sorted(non_active_codes),
        "suspended_only_sector_count": len(suspended_only_codes),
        "suspended_only_sector_codes": sorted(suspended_only_codes),
        "missing_sectors": missing_sector_records,
        "missing_sectors_truncated": missing_count > len(missing_sector_records),
        "coverage_pct": round(resolved / expected * 100, 4) if expected else 0.0,
        "status": status,
        "sources": [dict(row) for row in source_rows],
        "observation": dict(observation),
        "policy": {
            "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
            "canonical_source_id": CANONICAL_SOURCE_ID,
            "membership_policy": "choice_exact_snapshot_only",
            "empty_observation_policy": "confirmed_empty_is_accounted_without_metric_row",
            "stock_daily_source_id": STOCK_DAILY_SOURCE_ID,
            "calculation_method": "equal_weight_constituent_return_v3_state_aware",
        },
    }


def get_choice_sector_daily_quality(
    *,
    trade_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Return the formal historical quality view for Choice sector daily data.

    ``sector_daily_v2`` is retained as a raw audit table.  Formal history
    quality is measured from the Choice canonical materialization so a stale
    THS/SW row cannot make the business panel look complete.
    """

    init_db()
    clauses = ["member_source_id=?"]
    params: list[Any] = [CHOICE_SECTOR_SOURCE_ID]
    selected = _normalize_date(trade_date) if trade_date else None
    if selected:
        clauses.append("trade_date=?")
        params.append(selected)
    else:
        if start_date:
            clauses.append("trade_date>=?")
            params.append(_normalize_date(start_date))
        if end_date:
            clauses.append("trade_date<=?")
            params.append(_normalize_date(end_date))
    where = " WHERE " + " AND ".join(clauses)
    conn = get_conn()
    try:
        summary = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT sector_code) AS sector_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date,
                   MAX(calculated_at) AS latest_fetched_at,
                   SUM(CASE WHEN pct_change IS NULL THEN 1 ELSE 0 END) AS missing_pct_change_count,
                   SUM(CASE WHEN amount IS NULL THEN 1 ELSE 0 END) AS missing_amount_count,
                   SUM(CASE WHEN volume IS NULL THEN 1 ELSE 0 END) AS missing_volume_count
            FROM sector_daily_canonical_v2
            """ + where,
            params,
        ).fetchone()
        source_rows = conn.execute(
            """
            SELECT 'derived/sector_daily_canonical_v1' AS source_id,
                   'canonical' AS record_layer,
                   COUNT(*) AS row_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   MAX(calculated_at) AS latest_fetched_at
            FROM sector_daily_canonical_v2
            """ + where,
            params,
        ).fetchall()
    finally:
        conn.close()

    result = dict(summary)
    row_count = int(result.get("row_count") or 0)
    for field in ("pct_change", "amount", "volume"):
        missing_key = f"missing_{field}_count"
        rate_key = f"missing_{field}_rate"
        result[rate_key] = round((int(result.get(missing_key) or 0) / row_count) * 100, 4) if row_count else 0.0
    result["sources"] = [dict(row) for row in source_rows]
    result["source_count"] = len(source_rows) if row_count else 0
    result["source_id"] = CHOICE_SECTOR_SOURCE_ID
    result["sector_source_id"] = CHOICE_SECTOR_SOURCE_ID
    result["record_layer"] = "canonical"
    result["trade_date"] = selected
    result["amount_status"] = "available" if not result.get("missing_amount_count") else "missing"
    result["system"] = _get_choice_system_sector_daily_quality(trade_date=selected or trade_date)
    result["source_policy"] = {
        "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
        "canonical_source_id": CANONICAL_SOURCE_ID,
        "raw_audit_table": "sector_daily_v2",
    }
    return result


def get_choice_sector_daily_coverage(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
    sector_code: str | None = None,
) -> dict[str, Any]:
    """Return date coverage for the formal Choice canonical sector series."""

    init_db()
    start = _normalize_date(start_date) if start_date else None
    end = _normalize_date(end_date) if end_date else None
    clauses = ["member_source_id=?"]
    params: list[Any] = [CHOICE_SECTOR_SOURCE_ID]
    if start:
        clauses.append("trade_date>=?")
        params.append(start)
    if end:
        clauses.append("trade_date<=?")
        params.append(end)
    if sector_code:
        clauses.append("sector_code=?")
        params.append(str(sector_code).strip())
    where = " WHERE " + " AND ".join(clauses)
    conn = get_conn()
    try:
        bounds = conn.execute(
            "SELECT MIN(trade_date) AS min_date, MAX(trade_date) AS max_date "
            "FROM sector_daily_canonical_v2" + where,
            params,
        ).fetchone()
        actual_rows = conn.execute(
            "SELECT DISTINCT trade_date AS business_date FROM sector_daily_canonical_v2" + where + " ORDER BY business_date",
            params,
        ).fetchall()
        latest = conn.execute(
            "SELECT MAX(trade_date) AS latest_business_date, MAX(calculated_at) AS latest_ingested_at "
            "FROM sector_daily_canonical_v2" + where,
            params,
        ).fetchone()
    finally:
        conn.close()
    actual_dates = [str(row["business_date"]) for row in actual_rows if row["business_date"]]
    observed_min = str(bounds["min_date"] or "") or None
    observed_max = str(bounds["max_date"] or "") or None
    effective_start = start or observed_min
    effective_end = end or observed_max
    expected_dates = (
        get_open_trade_dates(effective_start, effective_end, market=market)
        if effective_start and effective_end
        else []
    )
    calendar_quality = get_trade_calendar_quality(market=market)
    actual_set = set(actual_dates)
    expected_set = set(expected_dates)
    missing_dates = sorted(expected_set - actual_set)
    covered_dates = sorted(actual_set & expected_set)
    return {
        "table_key": "sector_daily_v2",
        "coverage_dimension": "trade_date",
        "scope_key": "sector_daily_v2|source=choice/sector" + (f"|sector={sector_code}" if sector_code else ""),
        "market": market,
        "source_id": CHOICE_SECTOR_SOURCE_ID,
        "sector_code": sector_code,
        "start_date": effective_start,
        "end_date": effective_end,
        "min_business_date": observed_min,
        "max_business_date": observed_max,
        "latest_business_date": latest["latest_business_date"] if latest else None,
        "latest_ingested_at": latest["latest_ingested_at"] if latest else None,
        "expected_date_count": len(expected_dates) if expected_dates else None,
        "expected_start_date": expected_dates[0] if expected_dates else None,
        "expected_end_date": expected_dates[-1] if expected_dates else None,
        "covered_date_count": len(covered_dates) if expected_dates else len(actual_dates),
        "missing_date_count": len(missing_dates) if expected_dates else None,
        "missing_dates": missing_dates[:500],
        "missing_dates_truncated": len(missing_dates) > 500,
        "observed_date_count": len(actual_dates),
        "coverage_pct": round(len(covered_dates) / len(expected_dates) * 100, 2) if expected_dates else None,
        "coverage_status": "passed" if expected_dates and not missing_dates else "failed" if expected_dates else "calendar_missing",
        "calendar_available": bool(expected_dates),
        "calendar_status": "ready" if expected_dates else "pending",
        "calendar_source_count": int(calendar_quality.get("source_count") or 0),
        "record_layer": "canonical",
        "canonical_source_id": CANONICAL_SOURCE_ID,
        "raw_audit_table": "sector_daily_v2",
    }


def get_system_sector_daily_quality(
    *,
    trade_date: str | None = None,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    if sector_source_id == CHOICE_SECTOR_SOURCE_ID:
        return _get_choice_system_sector_daily_quality(trade_date=trade_date)
    if sector_source_id is not None:
        raise ValueError(f"Unsupported sector_source_id: {sector_source_id}")
    init_db()
    selected = _normalize_date(trade_date) if trade_date else None
    conn = get_conn()
    try:
        if selected is None:
            latest_row = conn.execute(
                """
                SELECT MAX(trade_date) AS value
                FROM (
                    SELECT trade_date FROM sector_daily_v2
                    UNION ALL
                    SELECT trade_date FROM sector_daily_canonical_v2
                )
                """
            ).fetchone()
            selected = str(latest_row["value"] or "") or None
        expected = conn.execute(
            "SELECT COUNT(*) AS value FROM sector_registry_v2 WHERE market='CN_A_SHARE'"
        ).fetchone()["value"]
        where = " WHERE trade_date=?" if selected else ""
        params = (selected,) if selected else ()
        raw = conn.execute(
            "SELECT COUNT(DISTINCT sector_code) AS value FROM sector_daily_v2" + where,
            params,
        ).fetchone()["value"]
        canonical = conn.execute(
            "SELECT COUNT(DISTINCT sector_code) AS value FROM sector_daily_canonical_v2" + where,
            params,
        ).fetchone()["value"]
        resolved = conn.execute(
            "SELECT COUNT(DISTINCT sector_code) AS value FROM sector_daily_system_v2" + where,
            params,
        ).fetchone()["value"]
        source_rows = conn.execute(
            "SELECT source_id, record_layer, COUNT(*) AS row_count, "
            "COUNT(DISTINCT trade_date) AS date_count, MAX(fetched_at) AS latest_fetched_at "
            "FROM sector_daily_system_v2" + where + " GROUP BY source_id, record_layer ORDER BY source_id",
            params,
        ).fetchall()
        missing_rows = conn.execute(
            """
            SELECT r.sector_type, r.sector_code, r.canonical_name AS sector_name
            FROM sector_registry_v2 r
            WHERE r.market='CN_A_SHARE'
              AND NOT EXISTS (
                  SELECT 1
                  FROM sector_daily_system_v2 d
                  WHERE d.trade_date=? AND d.sector_code=r.sector_code
              )
            ORDER BY r.sector_type, r.canonical_name, r.sector_code
            LIMIT 500
            """,
            (selected or "",),
        ).fetchall()
    finally:
        conn.close()
    missing_sector_count = max(int(expected or 0) - int(resolved or 0), 0)
    return {
        "trade_date": selected,
        "expected_sector_count": int(expected or 0),
        "raw_sector_count": int(raw or 0),
        "canonical_sector_count": int(canonical or 0),
        "resolved_sector_count": int(resolved or 0),
        "missing_sector_count": missing_sector_count,
        "missing_sectors": [dict(row) for row in missing_rows],
        "missing_sectors_truncated": missing_sector_count > len(missing_rows),
        "coverage_pct": round(int(resolved or 0) / int(expected or 0) * 100, 4) if expected else 0.0,
        "status": "passed" if missing_sector_count == 0 else "partial" if resolved else "blocked",
        "sources": [dict(row) for row in source_rows],
        "policy": {
            "canonical_source_id": CANONICAL_SOURCE_ID,
            "membership_policy": "historical_interval_or_exact_snapshot_only",
            "stock_daily_source_id": STOCK_DAILY_SOURCE_ID,
            "calculation_method": "equal_weight_constituent_return_v3_state_aware",
        },
    }
