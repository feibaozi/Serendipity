from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db


STOCK_DAILY_SOURCE_TUSHARE = "tushare/daily"
STOCK_DAILY_SOURCE_RELAY = "tushare_relay/daily"
STOCK_DAILY_MARKET_SOURCES = (
    "datahubco/daily", STOCK_DAILY_SOURCE_RELAY, "tushare_proxy/daily",
    "tushare_official/daily", STOCK_DAILY_SOURCE_TUSHARE,
)
STOCK_DAILY_SOURCE_SUSPENSION_CARRY_FORWARD = "derived/suspension_carry_forward_v1"
ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES = (
    *STOCK_DAILY_MARKET_SOURCES,
    STOCK_DAILY_SOURCE_SUSPENSION_CARRY_FORWARD,
)


def select_stock_daily_facts(rows: list) -> list[dict[str, Any]]:
    """One observation per stock/day; real quotes precede carry-forward facts."""
    selected = {}
    for raw in rows:
        row = dict(raw)
        key = (row['stock_code'], row['trade_date'])
        rank = (row['source_id'] in STOCK_DAILY_MARKET_SOURCES,
                str(row.get('fetched_at') or ''), str(row['source_id']))
        if key not in selected or rank > selected[key][0]:
            selected[key] = (rank, row)
    return [item[1] for item in selected.values()]


_DATE_FIELDS = ("trade_date", "date", "\u65e5\u671f")
_FLOAT_ALIASES = {
    "open": ("open", "\u5f00\u76d8"),
    "high": ("high", "\u6700\u9ad8"),
    "low": ("low", "\u6700\u4f4e"),
    "close": ("close", "\u6536\u76d8"),
    "pre_close": ("pre_close", "\u6628\u6536", "\u6628\u6536\u76d8"),
    "pct_change": ("pct_change", "pct_chg", "\u6da8\u8dcc\u5e45", "\u6da8\u5e45"),
    "volume": ("volume", "vol", "\u6210\u4ea4\u91cf"),
    "amount": ("amount", "\u6210\u4ea4\u989d"),
}


def _pick(record: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in record and record.get(key) not in (None, ""):
            return record.get(key)
    return None


def _normalize_code(value: Any) -> str:
    raw = str(value or "").strip().upper()
    match = re.search(r"(\d{6})", raw)
    return match.group(1) if match else raw


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw
    if len(raw) >= 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", raw):
        return raw[:10]
    raise ValueError(f"Invalid trade_date: {value!r}")


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _fetched_at(value: str | None) -> str:
    return value or datetime.now(timezone.utc).isoformat()


def _raw_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def normalize_stock_daily_record(
    record: dict[str, Any],
    *,
    source_id: str,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
    baseline_id: str | None = None,
    source_probe_job_id: str | None = None,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("stock daily record must be an object")
    stock_code = _normalize_code(_pick(record, "stock_code", "stock_symbol", "ts_code", "symbol", "code", "\u4ee3\u7801"))
    if not stock_code:
        raise ValueError("stock daily record is missing stock_code")
    trade_date = _normalize_date(_pick(record, *_DATE_FIELDS))
    normalized: dict[str, Any] = {
        "trade_date": trade_date,
        "stock_code": stock_code,
        "stock_name": _pick(record, "stock_name", "name", "\u540d\u79f0", "\u80a1\u7968\u540d\u79f0"),
        "source_id": source_id,
        "fetched_at": _fetched_at(fetched_at),
        "baseline_id": baseline_id,
        "source_probe_job_id": source_probe_job_id,
        "data_version": data_version,
        "quality_status": quality_status,
        "raw_hash": _raw_hash(record),
    }
    for field, aliases in _FLOAT_ALIASES.items():
        normalized[field] = _as_float(_pick(record, *aliases))
    return normalized


def upsert_stock_daily_records(
    records: list[dict[str, Any]],
    *,
    source_id: str,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
    baseline_id: str | None = None,
    source_probe_job_id: str | None = None,
) -> dict[str, Any]:
    if not source_id:
        raise ValueError("source_id is required")
    normalized: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    from app.data_sources.published_daily import daily_scope_checker
    scope = daily_scope_checker()
    for index, record in enumerate(records or []):
        try:
            row = normalize_stock_daily_record(
                    record,
                    source_id=source_id,
                    fetched_at=fetched_at,
                    data_version=data_version,
                    quality_status=quality_status,
                    baseline_id=baseline_id,
                    source_probe_job_id=source_probe_job_id,
                )
            symbol = _pick(record, 'stock_code', 'stock_symbol', 'ts_code', 'symbol', 'code', '\u4ee3\u7801')
            if scope(symbol, row['trade_date'], row['trade_date']) is not None:
                skipped.append({'index': str(index), 'reason': 'old_daily_write_disabled_for_scope'})
            else:
                normalized.append(row)
        except ValueError as exc:
            skipped.append({"index": str(index), "reason": str(exc)})

    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO stock_daily_v2
            (trade_date, stock_code, stock_name, open, high, low, close, pre_close,
             pct_change, volume, amount, source_id, fetched_at, data_version,
             baseline_id, source_probe_job_id, quality_status, raw_hash)
            VALUES
            (:trade_date, :stock_code, :stock_name, :open, :high, :low, :close, :pre_close,
             :pct_change, :volume, :amount, :source_id, :fetched_at, :data_version,
             :baseline_id, :source_probe_job_id, :quality_status, :raw_hash)
            ON CONFLICT(trade_date, stock_code, source_id) DO UPDATE SET
                stock_name=excluded.stock_name,
                open=excluded.open,
                high=excluded.high,
                low=excluded.low,
                close=excluded.close,
                pre_close=excluded.pre_close,
                pct_change=excluded.pct_change,
                volume=excluded.volume,
                amount=excluded.amount,
                fetched_at=excluded.fetched_at,
                baseline_id=COALESCE(excluded.baseline_id, stock_daily_v2.baseline_id),
                source_probe_job_id=COALESCE(excluded.source_probe_job_id, stock_daily_v2.source_probe_job_id),
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_hash=excluded.raw_hash
            """,
            normalized,
        )
        conn.commit()
    finally:
        conn.close()

    dates = [row["trade_date"] for row in normalized]
    return {
        "source_id": source_id,
        "baseline_id": baseline_id,
        "source_probe_job_id": source_probe_job_id,
        "received_count": len(records or []),
        "written_count": len(normalized),
        "skipped_count": len(skipped),
        "skipped": skipped,
        "stock_count": len({row["stock_code"] for row in normalized}),
        "min_trade_date": min(dates) if dates else None,
        "max_trade_date": max(dates) if dates else None,
    }


def list_stock_daily_records(
    stock_code: str,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    source_id: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    init_db()
    clauses = ["stock_code=?"]
    params: list[Any] = [_normalize_code(stock_code)]
    if start_date:
        clauses.append("trade_date>=?")
        params.append(_normalize_date(start_date))
    if end_date:
        clauses.append("trade_date<=?")
        params.append(_normalize_date(end_date))
    if source_id:
        clauses.append("source_id=?")
        params.append(source_id)
    safe_limit = max(1, min(int(limit), 5000))
    params.append(safe_limit)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM stock_daily_v2 WHERE {' AND '.join(clauses)} "
            "ORDER BY trade_date DESC, source_id LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_stock_daily_quality(*, stock_code: str | None = None) -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if stock_code:
            clauses.append("stock_code=?")
            params.append(_normalize_code(stock_code))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        summary = conn.execute(
            f"""
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date,
                   MAX(fetched_at) AS latest_fetched_at,
                   SUM(CASE WHEN close IS NULL THEN 1 ELSE 0 END) AS missing_close_count
            FROM stock_daily_v2{where}
            """,
            params,
        ).fetchone()
        source_rows = conn.execute(
            f"""
            SELECT source_id, COUNT(*) AS row_count, COUNT(DISTINCT stock_code) AS stock_count,
                   MIN(trade_date) AS min_trade_date, MAX(trade_date) AS max_trade_date
            FROM stock_daily_v2{where}
            GROUP BY source_id ORDER BY source_id
            """,
            params,
        ).fetchall()
        status_rows = conn.execute(
            f"""
            SELECT COALESCE(quality_status, 'unknown') AS quality_status,
                   COUNT(*) AS row_count
            FROM stock_daily_v2{where}
            GROUP BY COALESCE(quality_status, 'unknown')
            ORDER BY quality_status
            """,
            params,
        ).fetchall()
        review_rows = conn.execute(
            f"""
            SELECT trade_date, stock_code, stock_name, source_id, quality_status,
                   open, high, low, close, pre_close, pct_change, volume, amount,
                   fetched_at, data_version, baseline_id, source_probe_job_id, raw_hash
            FROM stock_daily_v2{where}
              {'AND' if where else 'WHERE'} quality_status IS NOT NULL
              AND quality_status <> 'passed'
            ORDER BY trade_date DESC, stock_code, source_id
            LIMIT 500
            """,
            params,
        ).fetchall()
        result = dict(summary)
        result["missing_close_rate"] = round(
            (result["missing_close_count"] or 0) / result["row_count"] * 100, 4
        ) if result["row_count"] else 0
        result["sources"] = [dict(row) for row in source_rows]
        result["source_count"] = len(source_rows)
        result["quality_counts"] = {
            str(row["quality_status"]): int(row["row_count"] or 0)
            for row in status_rows
        }
        result["quality_review_rows"] = [dict(row) for row in review_rows]
        result["quality_review_row_count"] = len(result["quality_review_rows"])
        result["quality_review_truncated"] = len(result["quality_review_rows"]) >= 500
        result["stock_code"] = _normalize_code(stock_code) if stock_code else None
        return result
    finally:
        conn.close()
