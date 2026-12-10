from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.data_history.sector_daily_canonical import get_system_sector_daily_quality
from app.market_universe.sector_source_contract import (
    CHOICE_SECTOR_SOURCE_ID,
    HISTORICAL_INDUSTRY_SOURCE_IDS,
    with_source_contract,
)

_SECTOR_TYPES = {"industry", "concept", "board"}


def _pick(record: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = record.get(key)
        if value not in (None, ""):
            return value
    return None


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw
    raise ValueError(f"Invalid as_of_date: {value!r}")


def _normalize_stock_code(value: Any) -> str:
    raw = str(value or "").strip().upper()
    match = re.search(r"(\d{6})", raw)
    if not match:
        raise ValueError(f"Invalid stock_code: {value!r}")
    return match.group(1)


def _source_time(value: str | None) -> str:
    return value or datetime.now(timezone.utc).isoformat()


def _raw_json(record: dict[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False, sort_keys=True, default=str)


def _normalize_sector_identity(record: dict[str, Any]) -> dict[str, str]:
    sector_type = str(_pick(record, "sector_type", "type", "category") or "concept").strip().lower()
    if sector_type not in _SECTOR_TYPES:
        raise ValueError(f"Unsupported sector_type: {sector_type}")
    sector_code = str(_pick(record, "sector_code", "board_code", "code", "id") or "").strip()
    sector_name = str(_pick(record, "canonical_name", "sector_name", "board_name", "name") or "").strip()
    if not sector_code and sector_name:
        sector_code = f"name:{sector_name}"
    if not sector_code or not sector_name:
        raise ValueError("Sector record requires sector_code or sector_name")
    return {
        "sector_type": sector_type,
        "sector_code": sector_code,
        "sector_name": sector_name,
        "sector_id": f"{sector_type}:{sector_code}",
    }


def normalize_sector_registry_record(
    record: dict[str, Any],
    *,
    source_id: str,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("sector registry record must be an object")
    identity = _normalize_sector_identity(record)
    aliases = record.get("aliases") or record.get("name_aliases") or []
    if isinstance(aliases, str):
        aliases = [aliases]
    aliases = sorted({str(alias).strip() for alias in aliases if str(alias).strip()})
    captured_at = _source_time(fetched_at)
    return {
        **identity,
        "name_aliases": aliases,
        "market": str(record.get("market") or "CN_A_SHARE").strip(),
        "source_id": source_id,
        "fetched_at": captured_at,
        "data_version": data_version,
        "quality_status": quality_status,
        "raw_json": _raw_json(record),
        "updated_at": captured_at,
    }


def upsert_sector_registry_records(
    records: list[dict[str, Any]],
    *,
    source_id: str,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not source_id:
        raise ValueError("source_id is required")
    normalized: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for index, record in enumerate(records or []):
        try:
            normalized.append(
                normalize_sector_registry_record(
                    record,
                    source_id=source_id,
                    fetched_at=fetched_at,
                    data_version=data_version,
                    quality_status=quality_status,
                )
            )
        except ValueError as exc:
            skipped.append({"index": str(index), "reason": str(exc)})

    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES
            (:sector_id, :sector_type, :sector_code, :sector_name, :name_aliases_json,
             :market, :source_id, :fetched_at, :data_version, :quality_status, :raw_json, :updated_at)
            ON CONFLICT(sector_type, sector_code) DO UPDATE SET
                canonical_name=excluded.canonical_name,
                name_aliases_json=excluded.name_aliases_json,
                market=excluded.market,
                source_id=excluded.source_id,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json,
                updated_at=excluded.updated_at
            """,
            [{**row, "name_aliases_json": json.dumps(row["name_aliases"], ensure_ascii=False)} for row in normalized],
        )
        alias_rows = []
        for row in normalized:
            aliases = set(row["name_aliases"]) | {row["sector_name"]}
            alias_rows.extend(
                {
                    "sector_id": row["sector_id"],
                    "alias": alias,
                    "alias_type": "canonical" if alias == row["sector_name"] else "source_name",
                    "source_id": row["source_id"],
                    "fetched_at": row["fetched_at"],
                    "quality_status": row["quality_status"],
                    "raw_json": row["raw_json"],
                }
                for alias in aliases
                if alias
            )
        conn.executemany(
            """
            INSERT INTO sector_alias_v2
            (sector_id, alias, alias_type, source_id, fetched_at, quality_status, raw_json)
            VALUES (:sector_id, :alias, :alias_type, :source_id, :fetched_at, :quality_status, :raw_json)
            ON CONFLICT(sector_id, alias, source_id) DO UPDATE SET
                alias_type=excluded.alias_type,
                fetched_at=excluded.fetched_at,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            alias_rows,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "source_id": source_id,
        "received_count": len(records or []),
        "written_count": len(normalized),
        "skipped_count": len(skipped),
        "skipped": skipped,
        "sector_count": len({row["sector_id"] for row in normalized}),
    }


def normalize_sector_membership_record(
    record: dict[str, Any],
    *,
    source_id: str,
    fetched_at: str | None = None,
    source_run_id: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("sector membership record must be an object")
    identity = _normalize_sector_identity(record)
    stock_code = _normalize_stock_code(_pick(record, "stock_code", "ts_code", "symbol", "code_stock"))
    as_of_date = _normalize_date(_pick(record, "as_of_date", "trade_date", "date", "date_cn"))
    captured_at = _source_time(fetched_at)
    raw_member = record.get("is_member", True)
    is_member = 0 if str(raw_member).strip().lower() in {"0", "false", "no"} else 1
    return {
        **identity,
        "stock_code": stock_code,
        "as_of_date": as_of_date,
        "is_member": is_member,
        "source_id": source_id,
        "source_run_id": source_run_id,
        "fetched_at": captured_at,
        "data_version": data_version,
        "quality_status": quality_status,
        "raw_json": _raw_json(record),
    }


def upsert_sector_membership_records(
    records: list[dict[str, Any]],
    *,
    source_id: str,
    fetched_at: str | None = None,
    source_run_id: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not source_id:
        raise ValueError("source_id is required")
    normalized: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for index, record in enumerate(records or []):
        try:
            normalized.append(
                normalize_sector_membership_record(
                    record,
                    source_id=source_id,
                    fetched_at=fetched_at,
                    source_run_id=source_run_id,
                    data_version=data_version,
                    quality_status=quality_status,
                )
            )
        except ValueError as exc:
            skipped.append({"index": str(index), "reason": str(exc)})

    if normalized:
        upsert_sector_registry_records(
            [
                {
                    "sector_type": row["sector_type"],
                    "sector_code": row["sector_code"],
                    "sector_name": row["sector_name"],
                }
                for row in normalized
            ],
            source_id=source_id,
            fetched_at=fetched_at,
            data_version=data_version,
            quality_status=quality_status,
        )
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member,
             source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES
            (:sector_id, :sector_type, :sector_code, :stock_code, :as_of_date, :is_member,
             :source_id, :source_run_id, :fetched_at, :data_version, :quality_status, :raw_json)
            ON CONFLICT(sector_id, stock_code, as_of_date, source_id) DO UPDATE SET
                is_member=excluded.is_member,
                source_run_id=excluded.source_run_id,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            normalized,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "source_id": source_id,
        "received_count": len(records or []),
        "written_count": len(normalized),
        "skipped_count": len(skipped),
        "skipped": skipped,
        "sector_count": len({row["sector_id"] for row in normalized}),
        "stock_count": len({row["stock_code"] for row in normalized}),
        "as_of_dates": sorted({row["as_of_date"] for row in normalized}),
    }


def list_sector_registry(
    *,
    sector_type: str | None = None,
    source_id: str | None = None,
    query: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    init_db()
    if source_id == CHOICE_SECTOR_SOURCE_ID:
        clauses: list[str] = []
        params: list[Any] = []
        if sector_type:
            if sector_type not in _SECTOR_TYPES:
                raise ValueError(f"Unsupported sector_type: {sector_type}")
            clauses.append("sector_type=?")
            params.append(sector_type)
        if query:
            pattern = f"%{query.strip()}%"
            clauses.append("(sector_code LIKE ? OR canonical_name LIKE ?)")
            params.extend([pattern, pattern])
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 5000)))
        conn = get_conn()
        try:
            rows = conn.execute(
                f"SELECT * FROM choice_sector_registry_v2{where} "
                "ORDER BY sector_type, canonical_name, sector_code LIMIT ?",
                params,
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["sector_name"] = item.pop("canonical_name")
                item["name_aliases"] = json.loads(item.pop("name_aliases_json") or "[]")
                result.append(with_source_contract(item))
            return result
        finally:
            conn.close()
    clauses: list[str] = []
    params: list[Any] = []
    if sector_type:
        if sector_type not in _SECTOR_TYPES:
            raise ValueError(f"Unsupported sector_type: {sector_type}")
        clauses.append("sector_type=?")
        params.append(sector_type)
    if source_id:
        clauses.append("source_id=?")
        params.append(str(source_id).strip())
    if query:
        clauses.append(
            "(sector_code LIKE ? OR canonical_name LIKE ? "
            "OR sector_id IN (SELECT sector_id FROM sector_alias_v2 WHERE alias LIKE ?))"
        )
        pattern = f"%{query.strip()}%"
        params.extend([pattern, pattern, pattern])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 5000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM sector_registry_v2{where} "
            "ORDER BY sector_type, canonical_name, sector_code LIMIT ?",
            params,
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["name_aliases"] = json.loads(item.pop("name_aliases_json") or "[]")
            result.append(with_source_contract(item))
        return result
    finally:
        conn.close()


def list_sector_memberships(
    *,
    sector_id: str | None = None,
    sector_type: str | None = None,
    sector_code: str | None = None,
    stock_code: str | None = None,
    as_of_date: str | None = None,
    source_id: str | None = None,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    init_db()
    if source_id == CHOICE_SECTOR_SOURCE_ID:
        clauses: list[str] = []
        params: list[Any] = []
        if sector_id:
            clauses.append("sector_id=?")
            params.append(sector_id)
        if sector_type:
            clauses.append("sector_type=?")
            params.append(sector_type)
        if sector_code:
            clauses.append("sector_code=?")
            params.append(sector_code)
        if stock_code:
            clauses.append("stock_code=?")
            params.append(_normalize_stock_code(stock_code))
        if as_of_date:
            clauses.append("as_of_date=?")
            params.append(_normalize_date(as_of_date))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 10000)))
        conn = get_conn()
        try:
            rows = conn.execute(
                f"SELECT * FROM choice_sector_membership_v2{where} "
                "ORDER BY as_of_date DESC, sector_type, sector_code, stock_code LIMIT ?",
                params,
            ).fetchall()
            return [with_source_contract(dict(row)) for row in rows]
        finally:
            conn.close()
    clauses: list[str] = []
    params: list[Any] = []
    if sector_id:
        clauses.append("sector_id=?")
        params.append(sector_id)
    if sector_type:
        clauses.append("sector_type=?")
        params.append(sector_type)
    if sector_code:
        clauses.append("sector_code=?")
        params.append(sector_code)
    if stock_code:
        clauses.append("stock_code=?")
        params.append(_normalize_stock_code(stock_code))
    if as_of_date:
        clauses.append("as_of_date=?")
        params.append(_normalize_date(as_of_date))
    if source_id:
        clauses.append("source_id=?")
        params.append(str(source_id).strip())
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 10000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM sector_membership_v2{where} "
            "ORDER BY as_of_date DESC, sector_type, sector_code, stock_code LIMIT ?",
            params,
        ).fetchall()
        return [with_source_contract(dict(row)) for row in rows]
    finally:
        conn.close()


def get_sector_mapping_quality(*, as_of_date: str | None = None) -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        clauses = ["1=1"]
        params: list[Any] = []
        if as_of_date:
            clauses.append("as_of_date=?")
            params.append(_normalize_date(as_of_date))
        where = " AND ".join(clauses)
        summary = conn.execute(
            f"""
            SELECT COUNT(*) AS membership_row_count,
                   COUNT(DISTINCT sector_id) AS sector_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   COUNT(DISTINCT as_of_date) AS as_of_date_count,
                   MIN(as_of_date) AS min_as_of_date,
                   MAX(as_of_date) AS max_as_of_date,
                   MAX(fetched_at) AS latest_fetched_at,
                   SUM(CASE WHEN quality_status IN ('passed', 'verified') THEN 1 ELSE 0 END) AS passed_row_count,
                   SUM(CASE WHEN quality_status IN ('partial', 'unknown', 'degraded') THEN 1 ELSE 0 END) AS non_strict_row_count
            FROM sector_membership_v2 WHERE {where}
            """,
            params,
        ).fetchone()
        registry_count = conn.execute("SELECT COUNT(*) AS count FROM sector_registry_v2").fetchone()["count"]
        source_rows = conn.execute(
            f"""
            SELECT source_id, COUNT(*) AS membership_row_count,
                   COUNT(DISTINCT sector_id) AS sector_count,
                   COUNT(DISTINCT as_of_date) AS as_of_date_count,
                   MAX(fetched_at) AS latest_fetched_at
            FROM sector_membership_v2 WHERE {where}
            GROUP BY source_id ORDER BY source_id
            """,
            params,
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    result["registry_count"] = registry_count
    result["source_count"] = len(source_rows)
    result["sources"] = [dict(row) for row in source_rows]
    result["coverage_status"] = (
        "verified"
        if result["membership_row_count"] and not result["non_strict_row_count"]
        else ("partial" if result["membership_row_count"] else "empty")
    )
    return result


def get_choice_sector_coverage(*, as_of_date: str | None = None) -> dict[str, Any]:
    """Return fixed-catalog coverage without treating confirmed empty boards as gaps."""

    selected_date = _normalize_date(as_of_date) if as_of_date else None
    init_db()
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='choice_sector_registry_v2'"
        ).fetchone():
            return {
                "source_id": CHOICE_SECTOR_SOURCE_ID,
                "as_of_date": selected_date,
                "registry_by_type": {},
                "observed_by_type": {},
                "total_sectors": 0,
                "observed_sectors": 0,
                "status": "legacy_table_not_loaded",
            }
        registry_rows = conn.execute(
            """
            SELECT sector_type, COUNT(*) AS sector_count
            FROM choice_sector_registry_v2
            WHERE source_id=?
            GROUP BY sector_type
            ORDER BY sector_type
            """,
            (CHOICE_SECTOR_SOURCE_ID,),
        ).fetchall()
        registry_by_type = {str(row["sector_type"]): int(row["sector_count"] or 0) for row in registry_rows}
        if not selected_date:
            selected_date = conn.execute(
                "SELECT MAX(as_of_date) AS value FROM choice_sector_observation_v2"
            ).fetchone()["value"]
        observation_rows = conn.execute(
            """
            SELECT sector_type,
                   COUNT(*) AS observation_count,
                   SUM(CASE WHEN is_accounted=1 THEN 1 ELSE 0 END) AS accounted_sector_count,
                   SUM(CASE WHEN observation_state='members_observed' THEN 1 ELSE 0 END) AS member_observed_count,
                   SUM(CASE
                           WHEN source_status='no_observation' AND verification_state='confirmed' THEN 1
                           WHEN source_status='ok' AND observation_state='members_observed'
                                AND usable_member_count=0 THEN 1
                           ELSE 0
                       END) AS confirmed_empty_count,
                   SUM(CASE WHEN observation_state='members_observed'
                                 AND usable_member_count > 0 THEN 1 ELSE 0 END) AS usable_member_observed_count,
                   SUM(CASE WHEN is_accounted=0 THEN 1 ELSE 0 END) AS unresolved_count
            FROM choice_sector_observation_v2
            WHERE as_of_date=?
            GROUP BY sector_type
            ORDER BY sector_type
            """,
            (selected_date or "",),
        ).fetchall()
        membership_rows = conn.execute(
            """
            SELECT sector_type,
                   COUNT(*) AS membership_row_count,
                   COUNT(DISTINCT sector_code) AS covered_sector_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   SUM(CASE WHEN quality_status IN ('verified','passed') THEN 1 ELSE 0 END) AS strict_row_count,
                   SUM(CASE WHEN quality_status NOT IN ('verified','passed') THEN 1 ELSE 0 END) AS non_strict_row_count
            FROM choice_sector_membership_v2
            WHERE source_id=? AND as_of_date=? AND is_member=1
            GROUP BY sector_type
            ORDER BY sector_type
            """,
            (CHOICE_SECTOR_SOURCE_ID, selected_date or ""),
        ).fetchall()
        covered_codes = {
            str(row["sector_code"])
            for row in conn.execute(
                """
                SELECT DISTINCT sector_code
                FROM choice_sector_observation_v2
                WHERE as_of_date=? AND is_accounted=1
                """,
                (selected_date or "",),
            ).fetchall()
        }
        missing_rows = conn.execute(
            """
            SELECT sector_code, canonical_name, sector_type, quality_status
            FROM choice_sector_registry_v2
            WHERE source_id=?
            ORDER BY sector_type, canonical_name, sector_code
            """,
            (CHOICE_SECTOR_SOURCE_ID,),
        ).fetchall()
    finally:
        conn.close()

    by_type: dict[str, dict[str, Any]] = {}
    observation_by_type = {
        str(row["sector_type"]): dict(row) for row in observation_rows
    }
    for row in membership_rows:
        item = dict(row)
        sector_type = str(item["sector_type"])
        expected = registry_by_type.get(sector_type, 0)
        observation = observation_by_type.get(sector_type, {})
        covered = int(observation.get("accounted_sector_count") or 0)
        item.update(
            {
                "expected_sector_count": expected,
                "coverage_pct": round(covered / expected * 100, 2) if expected else 0.0,
                "accounted_sector_count": covered,
                "member_observed_count": int(observation.get("member_observed_count") or 0),
                "usable_member_observed_count": int(observation.get("usable_member_observed_count") or 0),
                "confirmed_empty_count": int(observation.get("confirmed_empty_count") or 0),
                "unresolved_count": int(observation.get("unresolved_count") or 0),
            }
        )
        by_type[sector_type] = item
    for sector_type, expected in registry_by_type.items():
        by_type.setdefault(
            sector_type,
            {
                "sector_type": sector_type,
                "membership_row_count": 0,
                "covered_sector_count": 0,
                "stock_count": 0,
                "strict_row_count": 0,
                "non_strict_row_count": 0,
                "expected_sector_count": expected,
                "accounted_sector_count": int(observation_by_type.get(sector_type, {}).get("accounted_sector_count") or 0),
                "member_observed_count": int(observation_by_type.get(sector_type, {}).get("member_observed_count") or 0),
                "usable_member_observed_count": int(observation_by_type.get(sector_type, {}).get("usable_member_observed_count") or 0),
                "confirmed_empty_count": int(observation_by_type.get(sector_type, {}).get("confirmed_empty_count") or 0),
                "unresolved_count": int(observation_by_type.get(sector_type, {}).get("unresolved_count") or 0),
                "coverage_pct": 0.0,
            },
        )
        by_type[sector_type]["coverage_pct"] = round(
            by_type[sector_type]["accounted_sector_count"] / expected * 100, 2
        ) if expected else 0.0
    missing = [dict(row) for row in missing_rows if str(row["sector_code"]) not in covered_codes]
    expected_total = sum(registry_by_type.values())
    covered_total = len(covered_codes)
    return {
        "source_id": CHOICE_SECTOR_SOURCE_ID,
        "as_of_date": selected_date,
        "expected_sector_count": expected_total,
        "covered_sector_count": covered_total,
        "coverage_pct": round(covered_total / expected_total * 100, 2) if expected_total else 0.0,
        "status": "verified" if covered_total >= expected_total else ("partial" if covered_total else "blocked"),
        "registry_by_type": by_type,
        "observation_by_type": observation_by_type,
        "missing_sector_count": len(missing),
        "missing_sectors": missing,
    }


def get_full_market_sector_coverage(*, as_of_date: str | None = None) -> dict[str, Any]:
    """Return a read-only coverage overview for the local sector facts.

    The report separates catalog identity, current membership, historical
    industry intervals, and sector daily facts.  It never infers missing
    members from a current snapshot and never writes a quality record.
    """

    selected_date = _normalize_date(as_of_date) if as_of_date else None
    init_db()
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='choice_sector_registry_v2'"
        ).fetchone():
            return {
                "source_id": CHOICE_SECTOR_SOURCE_ID,
                "as_of_date": selected_date,
                "registry_by_type": {},
                "observed_by_type": {},
                "total_sectors": 0,
                "observed_sectors": 0,
                "status": "legacy_table_not_loaded",
            }
        registry_rows = conn.execute(
            """
            SELECT sector_type, COUNT(*) AS sector_count,
                   MIN(updated_at) AS min_updated_at,
                   MAX(updated_at) AS latest_updated_at
            FROM sector_registry_v2
            GROUP BY sector_type
            ORDER BY sector_type
            """
        ).fetchall()
        registry_by_type = {str(row["sector_type"]): dict(row) for row in registry_rows}
        registry_total = sum(int(row["sector_count"] or 0) for row in registry_rows)

        latest_membership = conn.execute(
            "SELECT MAX(as_of_date) AS value FROM sector_membership_v2"
        ).fetchone()["value"]
        latest_daily = conn.execute(
            "SELECT MAX(trade_date) AS value FROM sector_daily_v2"
        ).fetchone()["value"]
        membership_date = selected_date or (str(latest_membership) if latest_membership else None)
        daily_date = selected_date or (str(latest_daily) if latest_daily else None)

        membership_by_type_rows = conn.execute(
            """
            SELECT sector_type,
                   COUNT(*) AS membership_row_count,
                   COUNT(DISTINCT sector_code) AS covered_sector_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   COUNT(DISTINCT source_id) AS source_count,
                   MAX(fetched_at) AS latest_fetched_at
            FROM sector_membership_v2
            WHERE as_of_date=? AND is_member=1
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
              AND EXISTS (
                  SELECT 1
                  FROM sector_registry_v2 r
                  WHERE r.sector_type=sector_membership_v2.sector_type
                    AND r.sector_code=sector_membership_v2.sector_code
                    AND r.market='CN_A_SHARE'
              )
            GROUP BY sector_type
            ORDER BY sector_type
            """,
            (membership_date or "",),
        ).fetchall()
        membership_by_type = {
            str(row["sector_type"]): dict(row) for row in membership_by_type_rows
        }

        daily_row = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT sector_code) AS covered_sector_count,
                   COUNT(DISTINCT source_id) AS source_count,
                   SUM(CASE WHEN pct_change IS NULL THEN 1 ELSE 0 END) AS missing_pct_change_count,
                   SUM(CASE WHEN amount IS NULL THEN 1 ELSE 0 END) AS missing_amount_count,
                   SUM(CASE WHEN volume IS NULL THEN 1 ELSE 0 END) AS missing_volume_count,
                   SUM(CASE WHEN LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed') THEN 1 ELSE 0 END) AS strict_row_count,
                   MAX(fetched_at) AS latest_fetched_at
            FROM sector_daily_v2
            WHERE trade_date=?
              AND EXISTS (
                  SELECT 1
                  FROM sector_registry_v2 r
                  WHERE r.sector_code=sector_daily_v2.sector_code
                    AND r.market='CN_A_SHARE'
              )
            """,
            (daily_date or "",),
        ).fetchone()

        interval_row = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT sector_code) AS covered_sector_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   COUNT(DISTINCT source_id) AS source_count,
                   MIN(in_date) AS min_in_date,
                   MAX(out_date) AS max_out_date,
                   MAX(fetched_at) AS latest_fetched_at
            FROM sector_membership_interval_v2
            WHERE sector_type='industry'
              AND source_id IN (?, ?)
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed', 'reviewed')
            """,
            HISTORICAL_INDUSTRY_SOURCE_IDS,
        ).fetchone()

        # Keep the dashboard actionable: coverage percentages tell whether a
        # layer is incomplete, while this ledger identifies exactly which
        # registered sectors need attention.  Bulk item rows are bounded
        # evidence, so only the newest processed attempt per sector is used.
        latest_task_rows = conn.execute(
            """
            SELECT i.sector_type, i.sector_code, i.status, i.error_type,
                   i.error_message, i.raw_member_count, i.matched_stock_count,
                   i.missing_stock_count, i.processed_at, j.as_of_date AS task_as_of_date,
                   j.status AS task_status
            FROM sector_membership_bulk_item_v2 i
            JOIN sector_membership_bulk_job_v2 j ON j.job_id=i.job_id
            WHERE i.processed_at IS NOT NULL
            ORDER BY i.processed_at DESC
            """
        ).fetchall()
        latest_task_by_sector: dict[tuple[str, str], dict[str, Any]] = {}
        for row in latest_task_rows:
            key = (str(row["sector_type"]), str(row["sector_code"]))
            if key not in latest_task_by_sector:
                latest_task_by_sector[key] = dict(row)

        current_gap_rows = conn.execute(
            """
            SELECT r.sector_type, r.sector_code, r.canonical_name
            FROM sector_registry_v2 r
            WHERE r.market='CN_A_SHARE'
              AND r.sector_type IN ('industry', 'concept')
              AND NOT EXISTS (
                  SELECT 1
                  FROM sector_membership_v2 m
                  WHERE m.sector_type=r.sector_type
                    AND m.sector_code=r.sector_code
                    AND m.as_of_date=?
                    AND m.is_member=1
                    AND LOWER(COALESCE(m.quality_status, 'unknown')) IN ('verified', 'passed')
              )
            ORDER BY r.sector_type, r.canonical_name, r.sector_code
            """,
            (membership_date or "",),
        ).fetchall()
        raw_daily_gap_rows = conn.execute(
            """
            SELECT r.sector_type, r.sector_code, r.canonical_name
            FROM sector_registry_v2 r
            WHERE r.market='CN_A_SHARE'
              AND NOT EXISTS (
                  SELECT 1
                  FROM sector_daily_v2 d
                  WHERE d.sector_code=r.sector_code
                    AND d.trade_date=?
              )
            ORDER BY r.sector_type, r.canonical_name, r.sector_code
            """,
            (daily_date or "",),
        ).fetchall()
    finally:
        conn.close()

    def coverage_status(expected: int, covered: int) -> str:
        if expected <= 0:
            return "empty"
        if covered >= expected:
            return "passed"
        return "partial" if covered > 0 else "blocked"

    def coverage_pct(expected: int, covered: int) -> float:
        return round(covered / expected * 100, 2) if expected else 0.0

    current_supported_types = ("industry", "concept")
    current_membership_by_type: dict[str, dict[str, Any]] = {}
    blockers: list[str] = []
    for sector_type in current_supported_types:
        expected = int((registry_by_type.get(sector_type) or {}).get("sector_count") or 0)
        row = membership_by_type.get(sector_type) or {}
        covered = int(row.get("covered_sector_count") or 0)
        current_membership_by_type[sector_type] = {
            "expected_sector_count": expected,
            "covered_sector_count": covered,
            "coverage_pct": coverage_pct(expected, covered),
            "status": coverage_status(expected, covered),
            "membership_row_count": int(row.get("membership_row_count") or 0),
            "stock_count": int(row.get("stock_count") or 0),
            "source_count": int(row.get("source_count") or 0),
            "latest_fetched_at": row.get("latest_fetched_at"),
        }
        if expected and covered < expected:
            blockers.append(f"{sector_type}_current_membership_coverage_incomplete")

    daily = dict(daily_row)
    daily_row_count = int(daily.get("row_count") or 0)
    daily_covered_count = int(daily.get("covered_sector_count") or 0)
    daily_expected_count = registry_total
    system_daily = get_system_sector_daily_quality(trade_date=daily_date) if daily_date else {
        "trade_date": None,
        "expected_sector_count": registry_total,
        "raw_sector_count": 0,
        "canonical_sector_count": 0,
        "resolved_sector_count": 0,
        "missing_sector_count": registry_total,
        "coverage_pct": 0.0,
        "missing_sectors": [],
    }
    system_missing_count = int(system_daily.get("missing_sector_count") or 0)
    if daily_expected_count and system_missing_count:
        blockers.append("sector_daily_system_coverage_incomplete")

    historical_industry = dict(interval_row)
    historical_expected_count = int((registry_by_type.get("industry") or {}).get("sector_count") or 0)
    historical_covered_count = int(historical_industry.get("covered_sector_count") or 0)

    warnings: list[str] = []
    missing_amount_count = int(daily.get("missing_amount_count") or 0)
    if daily_row_count and missing_amount_count:
        warnings.append("sector_daily_amount_missing")
    raw_daily_gap_count = len(raw_daily_gap_rows)
    if raw_daily_gap_count > system_missing_count:
        warnings.append("sector_daily_raw_gap_recovered")
    if int((registry_by_type.get("board") or {}).get("sector_count") or 0):
        warnings.append("board_current_membership_not_in_scope")

    current_gaps: list[dict[str, Any]] = []
    for row in current_gap_rows:
        sector_type = str(row["sector_type"])
        sector_code = str(row["sector_code"])
        task = latest_task_by_sector.get((sector_type, sector_code))
        reason = "no_membership_fact"
        if task and str(task.get("task_as_of_date") or "") == str(membership_date or ""):
            task_status = str(task.get("status") or "")
            task_error_type = str(task.get("error_type") or "")
            task_error_message = str(task.get("error_message") or "")
            if (
                task_status == "source_no_observation"
                or task_error_type in {"source_no_observation", "TushareNoDataError"}
                or "No rows returned for endpoint=ths_member" in task_error_message
            ):
                reason = "source_no_observation"
            elif task_status == "failed":
                reason = "latest_task_failed"
            elif task_status in {"pending", "partial", "running"}:
                reason = "latest_task_incomplete"
        elif task:
            reason = "no_task_for_selected_date"
        current_gaps.append(
            {
                "sector_type": sector_type,
                "sector_code": sector_code,
                "sector_name": str(row["canonical_name"]),
                "reason": reason,
                "latest_task_status": task.get("status") if task else None,
                "latest_task_as_of_date": task.get("task_as_of_date") if task else None,
                "latest_error_type": task.get("error_type") if task else None,
                "latest_error_message": task.get("error_message") if task else None,
                "latest_raw_member_count": task.get("raw_member_count") if task else None,
                "latest_matched_stock_count": task.get("matched_stock_count") if task else None,
                "latest_missing_stock_count": task.get("missing_stock_count") if task else None,
                "latest_processed_at": task.get("processed_at") if task else None,
            }
        )
    daily_gaps = [
        {
            "sector_type": str(row.get("sector_type") or ""),
            "sector_code": str(row.get("sector_code") or ""),
            "sector_name": str(row.get("sector_name") or row.get("sector_code") or ""),
            "reason": "system_unresolved_sector_daily",
        }
        for row in (system_daily.get("missing_sectors") or [])
    ]
    raw_daily_gaps = [
        {
            "sector_type": str(row["sector_type"]),
            "sector_code": str(row["sector_code"]),
            "sector_name": str(row["canonical_name"]),
            "reason": "source_no_observation",
        }
        for row in raw_daily_gap_rows
    ]
    historical_gaps = [
        {
            "sector_type": "industry",
            "sector_code": "-",
            "sector_name": "当前板块目录与历史成分来源尚无代码对照",
            "reason": "catalog_identity_alignment_required",
            "catalog_sector_count": historical_expected_count,
            "source_sector_count": historical_covered_count,
        }
    ] if historical_expected_count and historical_covered_count < historical_expected_count else []

    has_any_fact = bool(daily_row_count or sum(item["membership_row_count"] for item in current_membership_by_type.values()) or historical_covered_count)
    status = "passed" if not blockers and registry_total else "partial" if has_any_fact else "blocked"
    return {
        "status": status,
        "read_only": True,
        "ready_for_full_market_use": status == "passed",
        "as_of_date": membership_date,
        "daily_trade_date": daily_date,
        "catalog": {
            "status": "passed" if registry_total else "blocked",
            "sector_count": registry_total,
            "by_type": registry_by_type,
        },
        "current_membership": {
            "selected_date": membership_date,
            "supported_types": list(current_supported_types),
            "by_type": current_membership_by_type,
        },
        "historical_industry": {
            **historical_industry,
            "expected_sector_count": historical_expected_count,
            "coverage_pct": coverage_pct(historical_expected_count, historical_covered_count),
            "status": "passed" if historical_covered_count else "blocked",
            "strict_ready": bool(historical_covered_count),
            "coverage_basis": "source_native_sector_count",
            "identity_alignment_status": "unavailable",
            "identity_alignment_note": (
                "历史区间使用 index_member_all 的申万行业代码，当前目录使用 ths_index 的同花顺代码；"
                "当前没有自动代码对照表，覆盖率只代表历史来源自身的行业数量。"
            ),
        },
        "daily": {
            **daily,
            "trade_date": daily_date,
            "expected_sector_count": daily_expected_count,
            "coverage_pct": coverage_pct(daily_expected_count, daily_covered_count),
            "amount_coverage_pct": coverage_pct(daily_row_count, daily_row_count - missing_amount_count),
            "raw_covered_sector_count": daily_covered_count,
            "raw_gap_count": raw_daily_gap_count,
            "system_covered_sector_count": int(system_daily.get("resolved_sector_count") or 0),
            "system_gap_count": system_missing_count,
            "system_coverage_pct": system_daily.get("coverage_pct"),
            "system_status": system_daily.get("status"),
            "status": coverage_status(daily_expected_count, int(system_daily.get("resolved_sector_count") or 0)),
        },
        "system_daily": system_daily,
        "gaps": {
            "summary": {
                "current_membership_count": len(current_gaps),
                "daily_count": len(daily_gaps),
                "raw_daily_count": len(raw_daily_gaps),
                "historical_industry_count": len(historical_gaps),
                "total": len(current_gaps) + len(daily_gaps) + len(historical_gaps),
            },
            "current_membership": current_gaps,
            "daily": daily_gaps,
            "raw_daily": raw_daily_gaps,
            "historical_industry": historical_gaps,
        },
        "blockers": blockers,
        "warnings": warnings,
    }


def get_choice_full_market_sector_coverage(*, as_of_date: str | None = None) -> dict[str, Any]:
    """Return the V2 full-market coverage using Choice as the only live sector source.

    Historical SW/THS facts remain visible only in the historical evidence block;
    they do not participate in current membership, daily metrics, or readiness.
    """

    choice = get_choice_sector_coverage(as_of_date=as_of_date)
    selected_date = choice.get("as_of_date")
    system_daily = get_system_sector_daily_quality(
        trade_date=selected_date,
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    ) if selected_date else {
        "trade_date": None,
        "expected_sector_count": int(choice.get("expected_sector_count") or 0),
        "canonical_sector_count": 0,
        "metric_sector_count": 0,
        "resolved_sector_count": 0,
        "missing_sector_count": int(choice.get("expected_sector_count") or 0),
        "coverage_pct": 0.0,
        "status": "blocked",
        "missing_sectors": [],
    }

    registry_by_type = dict(choice.get("registry_by_type") or {})
    expected_total = int(choice.get("expected_sector_count") or 0)
    current_by_type: dict[str, dict[str, Any]] = {}
    for sector_type, raw in registry_by_type.items():
        item = dict(raw)
        expected = int(item.get("expected_sector_count") or 0)
        accounted = int(item.get("accounted_sector_count") or 0)
        item["sector_count"] = expected
        item["covered_sector_count"] = accounted
        item["status"] = "passed" if accounted >= expected and expected else ("partial" if accounted else "blocked")
        current_by_type[sector_type] = item

    init_db()
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sector_membership_interval_v2'"
        ).fetchone():
            historical_row = {
                "row_count": 0,
                "covered_sector_count": 0,
                "stock_count": 0,
                "min_in_date": None,
                "max_out_date": None,
                "latest_fetched_at": None,
            }
        else:
            historical_row = conn.execute(
                """
                SELECT COUNT(*) AS row_count,
                       COUNT(DISTINCT sector_code) AS covered_sector_count,
                       COUNT(DISTINCT stock_code) AS stock_count,
                       MIN(in_date) AS min_in_date,
                       MAX(out_date) AS max_out_date,
                       MAX(fetched_at) AS latest_fetched_at
                FROM sector_membership_interval_v2
                WHERE sector_type='industry'
                  AND source_id IN (?, ?)
                  AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified','passed','reviewed')
                """,
                HISTORICAL_INDUSTRY_SOURCE_IDS,
            ).fetchone()
    finally:
        conn.close()

    historical_expected = int((registry_by_type.get("industry") or {}).get("expected_sector_count") or 0)
    historical = dict(historical_row or {})
    historical_covered = int(historical.get("covered_sector_count") or 0)
    historical_block = {
        **historical,
        "expected_sector_count": historical_expected,
        "coverage_pct": round(historical_covered / historical_expected * 100, 2) if historical_expected else 0.0,
        "status": "passed" if historical_covered else "blocked",
        "strict_ready": bool(historical_covered),
        "coverage_basis": "source_native_sector_count",
        "identity_alignment_status": "unavailable",
        "identity_alignment_note": "历史行业区间仍保留作来源证据，不参与 Choice 当前目录的业务计算。",
    }

    current_gaps = [
        {
            "sector_type": str(row.get("sector_type") or ""),
            "sector_code": str(row.get("sector_code") or ""),
            "sector_name": str(row.get("canonical_name") or row.get("sector_code") or ""),
            "reason": "choice_observation_incomplete",
        }
        for row in (choice.get("missing_sectors") or [])
    ]
    daily_gaps = [
        {
            "sector_type": str(row.get("sector_type") or ""),
            "sector_code": str(row.get("sector_code") or ""),
            "sector_name": str(row.get("sector_name") or row.get("sector_code") or ""),
            "reason": "choice_canonical_unresolved",
        }
        for row in (system_daily.get("missing_sectors") or [])
    ]
    blockers: list[str] = []
    if current_gaps:
        blockers.append("choice_sector_observation_coverage_incomplete")
    if daily_gaps:
        blockers.append("choice_sector_daily_coverage_incomplete")
    status = "passed" if expected_total and not blockers else "partial" if expected_total else "blocked"
    return {
        "status": status,
        "read_only": True,
        "ready_for_full_market_use": status == "passed",
        "as_of_date": selected_date,
        "daily_trade_date": system_daily.get("trade_date") or selected_date,
        "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
        "catalog": {
            "status": "passed" if expected_total else "blocked",
            "sector_count": expected_total,
            "by_type": registry_by_type,
        },
        "current_membership": {
            "selected_date": selected_date,
            "supported_types": ["industry", "concept"],
            "by_type": current_by_type,
        },
        "historical_industry": historical_block,
        "daily": {
            "trade_date": system_daily.get("trade_date") or selected_date,
            "expected_sector_count": expected_total,
            "covered_sector_count": int(system_daily.get("resolved_sector_count") or 0),
            "coverage_pct": system_daily.get("coverage_pct"),
            "system_covered_sector_count": int(system_daily.get("resolved_sector_count") or 0),
            "system_gap_count": int(system_daily.get("missing_sector_count") or 0),
            "system_coverage_pct": system_daily.get("coverage_pct"),
            "system_status": system_daily.get("status"),
            "status": system_daily.get("status"),
            "missing_amount_count": 0,
            "raw_gap_count": 0,
        },
        "system_daily": system_daily,
        "gaps": {
            "summary": {
                "current_membership_count": len(current_gaps),
                "daily_count": len(daily_gaps),
                "raw_daily_count": 0,
                "historical_industry_count": 0,
                "total": len(current_gaps) + len(daily_gaps),
            },
            "current_membership": current_gaps,
            "daily": daily_gaps,
            "raw_daily": [],
            "historical_industry": [],
        },
        "blockers": blockers,
        "warnings": ["historical_industry_evidence_is_not_a_live_choice_input"],
        "policy": {
            "sector_source_id": CHOICE_SECTOR_SOURCE_ID,
            "membership_table": "choice_sector_membership_v2",
            "daily_table": "sector_daily_canonical_v2",
            "no_ths_sw_business_fallback": True,
        },
    }


def get_sector_mapping_coverage(
    *,
    start_date: str,
    end_date: str,
    stock_codes: list[str],
    sector_type: str = "industry",
    calendar_market: str = "CN_A_SHARE",
) -> dict[str, Any]:
    """Check historical stock-sector mapping coverage for a fixed date range.

    This is intentionally a quality gate for later attribution. It requires an
    exact, strict membership observation for every requested stock and open
    trading date; it never carries a current membership backward.
    """

    if sector_type not in _SECTOR_TYPES:
        raise ValueError(f"Unsupported sector_type: {sector_type}")
    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    if end < start:
        raise ValueError("end_date must be on or after start_date")
    normalized_codes = sorted({_normalize_stock_code(code) for code in stock_codes if str(code or "").strip()})
    if not normalized_codes:
        return {
            "status": "blocked",
            "strict_ready": False,
            "reason": "stock_codes_required",
            "sector_type": sector_type,
            "calendar_market": calendar_market,
            "start_date": start,
            "end_date": end,
            "stock_count": 0,
            "expected_date_count": 0,
            "expected_pair_count": 0,
            "observed_pair_count": 0,
            "missing_pair_count": 0,
            "missing_dates": [],
            "missing_stock_codes": [],
            "source_ids": [],
        }

    init_db()
    placeholders = ",".join("?" for _ in normalized_codes)
    conn = get_conn()
    try:
        calendar_rows = conn.execute(
            "SELECT DISTINCT trade_date FROM trade_calendar_v2 "
            "WHERE market=? AND is_open=1 AND trade_date>=? AND trade_date<=? ORDER BY trade_date",
            (calendar_market, start, end),
        ).fetchall()
        expected_dates = [str(row["trade_date"]) for row in calendar_rows]
        rows = conn.execute(
            f"""
            SELECT stock_code, as_of_date, source_id
            FROM sector_membership_v2
            WHERE sector_type=?
              AND stock_code IN ({placeholders})
            AND as_of_date>=? AND as_of_date<=?
            AND is_member=1
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
            GROUP BY stock_code, as_of_date, source_id
            """,
            [sector_type, *normalized_codes, start, end],
        ).fetchall()
        interval_clauses = [
            "sector_type=?",
            f"stock_code IN ({placeholders})",
            "in_date<=?",
            "(out_date IS NULL OR out_date>?)",
            "LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed', 'reviewed')",
        ]
        interval_params: list[Any] = [sector_type, *normalized_codes, end, start]
        if sector_type == "industry":
            interval_clauses.append("source_id IN (?, ?)")
            interval_params.extend(HISTORICAL_INDUSTRY_SOURCE_IDS)
        interval_rows = conn.execute(
            "SELECT stock_code, in_date, out_date, source_id "
            "FROM sector_membership_interval_v2 WHERE "
            + " AND ".join(interval_clauses),
            interval_params,
        ).fetchall()
    finally:
        conn.close()

    observed_pairs = {(str(row["stock_code"]), str(row["as_of_date"])) for row in rows}
    interval_observed_pairs = {
        (str(row["stock_code"]), trade_date)
        for row in interval_rows
        for trade_date in expected_dates
        if str(row["in_date"]) <= trade_date
        and (row["out_date"] is None or str(row["out_date"]) > trade_date)
    }
    observed_pairs |= interval_observed_pairs
    expected_pairs = {(code, trade_date) for code in normalized_codes for trade_date in expected_dates}
    missing_pairs = expected_pairs - observed_pairs
    missing_dates = sorted({trade_date for _, trade_date in missing_pairs})
    missing_stock_codes = sorted({code for code, _ in missing_pairs})
    expected_pair_count = len(expected_pairs)
    observed_pair_count = expected_pair_count - len(missing_pairs)
    status = "ready" if expected_pair_count > 0 and not missing_pairs else "blocked"
    reason = None
    if not expected_dates:
        reason = "calendar_has_no_open_dates"
    elif missing_pairs:
        reason = "historical_membership_coverage_incomplete"
    source_ids = sorted(
        {
            str(row["source_id"])
            for row in [*rows, *interval_rows]
            if row["source_id"]
        }
    )
    return {
        "status": status,
        "strict_ready": status == "ready",
        "reason": reason,
        "sector_type": sector_type,
        "calendar_market": calendar_market,
        "start_date": start,
        "end_date": end,
        "stock_count": len(normalized_codes),
        "expected_date_count": len(expected_dates),
        "expected_pair_count": expected_pair_count,
        "observed_pair_count": observed_pair_count,
        "date_scoped_observed_pair_count": len(
            {(str(row["stock_code"]), str(row["as_of_date"])) for row in rows}
        ),
        "interval_observed_pair_count": len(interval_observed_pairs),
        "missing_pair_count": len(missing_pairs),
        "coverage_pct": round(observed_pair_count / expected_pair_count * 100.0, 4) if expected_pair_count else None,
        "missing_dates": missing_dates,
        "missing_stock_codes": missing_stock_codes,
        "missing_pairs_sample": [
            {"stock_code": code, "trade_date": trade_date}
            for code, trade_date in sorted(missing_pairs)[:200]
        ],
        "source_ids": source_ids,
    }
