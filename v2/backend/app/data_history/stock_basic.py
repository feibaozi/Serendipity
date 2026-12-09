from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db


def _pick(record: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in record and record.get(key) not in (None, ""):
            return record.get(key)
    return None


def _normalize_code(value: Any) -> str:
    raw = str(value or "").strip().upper()
    match = re.search(r"(\d{6})", raw)
    return match.group(1) if match else raw


def _raw_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fetched_at(value: str | None) -> str:
    return value or datetime.now(timezone.utc).isoformat()


def normalize_stock_basic_record(
    record: dict[str, Any],
    *,
    source_id: str,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("stock basic record must be an object")
    stock_code = _normalize_code(_pick(record, "stock_code", "stock_symbol", "ts_code", "symbol", "code"))
    if not stock_code:
        raise ValueError("stock basic record is missing stock_code")
    return {
        "stock_code": stock_code,
        "stock_name": _pick(record, "stock_name", "name"),
        "ts_code": _pick(record, "ts_code"),
        "area": _pick(record, "area"),
        "industry": _pick(record, "industry"),
        "market": _pick(record, "market"),
        "exchange": _pick(record, "exchange"),
        "list_status": _pick(record, "list_status"),
        "list_date": _pick(record, "list_date"),
        "delist_date": _pick(record, "delist_date"),
        "source_id": source_id,
        "fetched_at": _fetched_at(fetched_at),
        "data_version": data_version,
        "quality_status": quality_status,
        "raw_hash": _raw_hash(record),
    }


def upsert_stock_basic_records(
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
                normalize_stock_basic_record(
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
            INSERT INTO stock_basic_v2
            (stock_code, stock_name, ts_code, area, industry, market, exchange,
             list_status, list_date, delist_date, source_id, fetched_at, data_version,
             quality_status, raw_hash)
            VALUES
            (:stock_code, :stock_name, :ts_code, :area, :industry, :market, :exchange,
             :list_status, :list_date, :delist_date, :source_id, :fetched_at, :data_version,
             :quality_status, :raw_hash)
            ON CONFLICT(stock_code, source_id) DO UPDATE SET
                stock_name=excluded.stock_name,
                ts_code=excluded.ts_code,
                area=excluded.area,
                industry=excluded.industry,
                market=excluded.market,
                exchange=excluded.exchange,
                list_status=excluded.list_status,
                list_date=excluded.list_date,
                delist_date=excluded.delist_date,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_hash=excluded.raw_hash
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
        "stock_count": len({row["stock_code"] for row in normalized}),
    }


def list_stock_basic_records(*, source_id: str | None = None, limit: int = 5000) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if source_id:
        clauses.append("source_id=?")
        params.append(source_id)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 10000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM stock_basic_v2{where} ORDER BY stock_code, source_id LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_stock_basic_records(query: str, *, limit: int = 20) -> list[dict[str, Any]]:
    """Search the local stock master for selectable code/name candidates."""

    raw_query = str(query or "").strip()
    if not raw_query:
        return []
    normalized_query = _normalize_code(raw_query)
    search_query = normalized_query if re.fullmatch(r"\d{6}", normalized_query) else raw_query
    escaped_query = _escape_like(search_query)
    limit_value = max(1, min(int(limit), 50))
    pattern = f"%{escaped_query}%"
    prefix_pattern = f"{escaped_query}%"

    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT stock_code, stock_name, ts_code, industry, market, exchange, list_date
            FROM stock_basic_v2
            WHERE stock_code LIKE ? ESCAPE '\\'
               OR COALESCE(stock_name, '') LIKE ? ESCAPE '\\'
            ORDER BY
              CASE
                WHEN stock_code = ? THEN 0
                WHEN stock_name = ? THEN 1
                WHEN stock_code LIKE ? ESCAPE '\\' THEN 2
                WHEN COALESCE(stock_name, '') LIKE ? ESCAPE '\\' THEN 3
                ELSE 4
              END,
              stock_code,
              fetched_at DESC
            LIMIT ?
            """,
            (pattern, pattern, normalized_query, raw_query, prefix_pattern, prefix_pattern, limit_value * 3),
        ).fetchall()
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for row in rows:
        item = dict(row)
        code = str(item.get("stock_code") or "").strip()
        if not code or code in seen_codes:
            continue
        seen_codes.add(code)
        results.append(item)
        if len(results) >= limit_value:
            break
    return results


def get_stock_basic_quality() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        summary = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   COUNT(DISTINCT source_id) AS source_count,
                   MIN(list_date) AS min_list_date,
                   MAX(list_date) AS max_list_date,
                   MAX(fetched_at) AS latest_fetched_at,
                   SUM(CASE WHEN stock_name IS NULL OR stock_name='' THEN 1 ELSE 0 END) AS missing_name_count
            FROM stock_basic_v2
            """
        ).fetchone()
        source_rows = conn.execute(
            """
            SELECT source_id, COUNT(*) AS row_count, COUNT(DISTINCT stock_code) AS stock_count,
                   MAX(fetched_at) AS latest_fetched_at
            FROM stock_basic_v2 GROUP BY source_id ORDER BY source_id
            """
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    result["missing_name_rate"] = round(
        (result["missing_name_count"] or 0) / result["row_count"] * 100, 4
    ) if result["row_count"] else 0
    result["sources"] = [dict(row) for row in source_rows]
    return result
