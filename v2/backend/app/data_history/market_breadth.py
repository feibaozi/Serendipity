from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, get_market_db_path, init_db
from app.data_history.stock_daily import STOCK_DAILY_MARKET_SOURCES, select_stock_daily_facts


_DATE_ALIASES = ("trade_date", "date", "tradeDate", "交易日", "日期")
_FLOAT_ALIASES = {
    "amount": ("amount", "成交额", "总成交额", "f6"),
}
_INT_ALIASES = {
    "up_count": ("up_count", "上涨家数", "上涨数"),
    "down_count": ("down_count", "下跌家数", "下跌数"),
    "limit_up_count": ("limit_up_count", "涨停家数", "涨停数"),
    "limit_down_count": ("limit_down_count", "跌停家数", "跌停数"),
    "broken_board_count": ("broken_board_count", "炸板家数", "炸板数", "炸板"),
    "total_stock_count": ("total_stock_count", "股票总数", "股票家数", "总家数"),
}


def _pick(record: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in record and record.get(key) not in (None, ""):
            return record.get(key)
    return None


def _normalize_date(value: Any, fallback: str | None = None) -> str:
    raw = str(value or fallback or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw
    if len(raw) >= 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", raw):
        return raw[:10]
    raise ValueError(f"Invalid trade date: {value!r}")


def _as_float(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    parsed = _as_float(value)
    return int(parsed) if parsed is not None else None


def _fetched_at(value: str | None) -> str:
    return value or datetime.now(timezone.utc).isoformat()


def _raw_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _json_object(value: Any, default: dict[str, Any]) -> str:
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            if isinstance(parsed, dict):
                return json.dumps(parsed, ensure_ascii=False, sort_keys=True)
        except json.JSONDecodeError:
            pass
    return json.dumps(default, ensure_ascii=False, sort_keys=True)


def derive_market_breadth_history_from_qdc(
    end_trade_date: str,
    *,
    lookback_sessions: int = 25,
    store_path: str | None = None,
) -> list[dict[str, Any]]:
    """Derive market breadth history directly from qdc_market.sqlite via query_facade."""
    from app.platform_data.query_facade import get_market_breadth_series

    normalized_date = _normalize_date(end_trade_date)
    return get_market_breadth_series(
        normalized_date,
        lookback_days=lookback_sessions,
        store_path=store_path,
    )


def derive_market_breadth_from_qdc(
    trade_date: str,
    *,
    store_path: str | None = None,
) -> dict[str, Any] | None:
    """Derive exact-date market breadth directly from qdc_market.sqlite.

    Uses real stock_limit_status limit-up / limit-down / intraday broken-board
    flags and verified yuan-denominated amount_yuan (never falls back to legacy
    stock_daily_v2 or external APIs).
    """
    normalized_date = _normalize_date(trade_date)
    series = derive_market_breadth_history_from_qdc(
        normalized_date,
        lookback_sessions=1,
        store_path=store_path,
    )
    if not series or series[0]["trade_date"] != normalized_date:
        return None
    return series[0]


def derive_market_breadth_from_stock_daily(
    trade_date: str,
    *,
    input_source_id: str | None = None,
) -> dict[str, Any] | None:
    """Derive one market-width row from already stored stock daily facts.

    When SERENDIPITY_MARKET_DB is configured and no legacy input_source_id is
    explicitly pinned, routes directly to qdc_market.sqlite via query_facade
    without touching legacy stock_daily_v2.
    """

    normalized_date = _normalize_date(trade_date)
    normalized_source = str(input_source_id or "").strip()
    if input_source_id is not None and not normalized_source:
        raise ValueError("input_source_id is required")
    if not normalized_source and get_market_db_path(configured_only=True) is not None:
        return derive_market_breadth_from_qdc(normalized_date)
    sources = (normalized_source,) if normalized_source else STOCK_DAILY_MARKET_SOURCES
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT stock_code,trade_date,pct_change,amount,source_id,fetched_at,quality_status FROM stock_daily_v2 "
            f"WHERE trade_date=? AND source_id IN ({','.join('?' for _ in sources)})",
            (normalized_date, *sources),
        ).fetchall()
    finally:
        conn.close()

    records = select_stock_daily_facts(rows)
    if not records:
        return None

    missing_pct_count = sum(1 for row in records if _as_float(row.get("pct_change")) is None)
    missing_amount_count = sum(1 for row in records if _as_float(row.get("amount")) is None)
    pct_values = [_as_float(row.get("pct_change")) for row in records]
    amount_values = [_as_float(row.get("amount")) for row in records]
    valid_pct = [value for value in pct_values if value is not None]
    valid_amount = [value for value in amount_values if value is not None]
    complete_pct = missing_pct_count == 0
    complete_amount = missing_amount_count == 0

    return {
        "trade_date": normalized_date,
        "amount": sum(valid_amount) * 1000 if valid_amount and complete_amount else None,
        "amount_unit": "CNY",
        "up_count": sum(value > 0 for value in valid_pct) if complete_pct else None,
        "down_count": sum(value < 0 for value in valid_pct) if complete_pct else None,
        "limit_up_count": sum(value >= 9.8 for value in valid_pct) if complete_pct else None,
        "limit_down_count": sum(value <= -9.8 for value in valid_pct) if complete_pct else None,
        "broken_board_count": None,
        "total_stock_count": len(records),
        "derivation": {
            "formula_version": "market_breadth_from_stock_daily_v1",
            "source": "stock_daily_v2",
            "input_source_id": normalized_source or (records[0]['source_id'] if len({row['source_id'] for row in records}) == 1 else "v2/stock_daily_v2"),
            "input_source_ids": sorted({row['source_id'] for row in records}),
            "dedupe": "latest fetched_at per stock_code",
            "up_count": "pct_change > 0",
            "down_count": "pct_change < 0",
            "limit_up_count": "pct_change >= 9.8",
            "limit_down_count": "pct_change <= -9.8",
            "broken_board_count": "not_derived_without_intraday_or_provider_history",
            "amount": "sum(stock_daily amount in thousand CNY) * 1000 only when every input amount is present",
            "source_amount_unit": "thousand_CNY",
            "amount_conversion_factor": 1000,
            "input_row_count": len(records),
            "missing_pct_change_count": missing_pct_count,
            "missing_amount_count": missing_amount_count,
        },
        "_derived_quality": {
            "input_row_count": len(records),
            "unverified_input_count": sum(
                str(row.get("quality_status") or "").lower() not in {"passed", "verified", "ready"}
                for row in records
            ),
            "missing_pct_change_count": missing_pct_count,
            "missing_amount_count": missing_amount_count,
            "capability_gaps": ["broken_board_count"],
        },
    }


def normalize_market_breadth_record(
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
        raise ValueError("market breadth record must be an object")
    captured_at = _fetched_at(fetched_at)
    normalized: dict[str, Any] = {
        "trade_date": _normalize_date(_pick(record, *_DATE_ALIASES), captured_at[:10]),
        "amount": _as_float(_pick(record, *_FLOAT_ALIASES["amount"])),
        "amount_unit": str(_pick(record, "amount_unit", "成交额单位", "unit") or "source_native").strip(),
        "source_id": source_id,
        "fetched_at": captured_at,
        "baseline_id": baseline_id,
        "source_probe_job_id": source_probe_job_id,
        "data_version": data_version,
        "quality_status": quality_status,
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }
    for field, aliases in _INT_ALIASES.items():
        normalized[field] = _as_int(_pick(record, *aliases))
    normalized["derivation_json"] = _json_object(
        _pick(record, "derivation_json", "derivation", "formula_json", "计算规则"),
        {
            "formula_version": "market_breadth_v1",
            "up_count": "pct_change > 0",
            "down_count": "pct_change < 0",
            "limit_up_count": "pct_change >= 9.8",
            "limit_down_count": "pct_change <= -9.8",
            "broken_board_count": "provider_reported_only",
            "amount": "sum(provider_amount)",
        },
    )
    return normalized


def upsert_market_breadth_records(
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
    for index, record in enumerate(records or []):
        try:
            normalized.append(
                normalize_market_breadth_record(
                    record,
                    source_id=source_id,
                    fetched_at=fetched_at,
                    data_version=data_version,
                    quality_status=quality_status,
                    baseline_id=baseline_id,
                    source_probe_job_id=source_probe_job_id,
                )
            )
        except ValueError as exc:
            skipped.append({"index": str(index), "reason": str(exc)})

    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO market_breadth_daily_v2
            (trade_date, amount, amount_unit, up_count, down_count, limit_up_count,
             limit_down_count, broken_board_count, total_stock_count, source_id,
             fetched_at, baseline_id, source_probe_job_id, data_version, quality_status,
             raw_hash, raw_json, derivation_json)
            VALUES
            (:trade_date, :amount, :amount_unit, :up_count, :down_count, :limit_up_count,
             :limit_down_count, :broken_board_count, :total_stock_count, :source_id,
             :fetched_at, :baseline_id, :source_probe_job_id, :data_version,
             :quality_status, :raw_hash, :raw_json, :derivation_json)
            ON CONFLICT(trade_date, source_id) DO UPDATE SET
                amount=excluded.amount,
                amount_unit=excluded.amount_unit,
                up_count=excluded.up_count,
                down_count=excluded.down_count,
                limit_up_count=excluded.limit_up_count,
                limit_down_count=excluded.limit_down_count,
                broken_board_count=excluded.broken_board_count,
                total_stock_count=excluded.total_stock_count,
                fetched_at=excluded.fetched_at,
                baseline_id=COALESCE(excluded.baseline_id, market_breadth_daily_v2.baseline_id),
                source_probe_job_id=COALESCE(excluded.source_probe_job_id, market_breadth_daily_v2.source_probe_job_id),
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_hash=excluded.raw_hash,
                raw_json=excluded.raw_json,
                derivation_json=excluded.derivation_json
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
        "min_trade_date": min(dates) if dates else None,
        "max_trade_date": max(dates) if dates else None,
    }


def list_market_breadth_records(
    *,
    trade_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    source_id: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if trade_date:
        clauses.append("trade_date=?")
        params.append(_normalize_date(trade_date))
    if start_date:
        clauses.append("trade_date>=?")
        params.append(_normalize_date(start_date))
    if end_date:
        clauses.append("trade_date<=?")
        params.append(_normalize_date(end_date))
    if source_id:
        clauses.append("source_id=?")
        params.append(source_id)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 5000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM market_breadth_daily_v2{where} "
            "ORDER BY trade_date DESC, source_id LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_market_breadth_quality(*, trade_date: str | None = None) -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if trade_date:
            clauses.append("trade_date=?")
            params.append(_normalize_date(trade_date))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        summary = conn.execute(
            f"""
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   COUNT(DISTINCT source_id) AS source_count,
                   MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date,
                   MAX(fetched_at) AS latest_fetched_at,
                   SUM(CASE WHEN amount IS NULL THEN 1 ELSE 0 END) AS missing_amount_count,
                   SUM(CASE WHEN up_count IS NULL OR down_count IS NULL THEN 1 ELSE 0 END) AS missing_breadth_count,
                   SUM(CASE WHEN limit_up_count IS NULL OR limit_down_count IS NULL THEN 1 ELSE 0 END) AS missing_limit_count,
                   SUM(CASE WHEN broken_board_count IS NULL THEN 1 ELSE 0 END) AS missing_broken_board_count
            FROM market_breadth_daily_v2{where}
            """,
            params,
        ).fetchone()
        source_rows = conn.execute(
            f"""
            SELECT source_id, COUNT(*) AS row_count, MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date, MAX(fetched_at) AS latest_fetched_at
            FROM market_breadth_daily_v2{where}
            GROUP BY source_id ORDER BY source_id
            """,
            params,
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    row_count = result.get("row_count") or 0
    for name in ("amount", "breadth", "limit", "broken_board"):
        count = result.get(f"missing_{name}_count") or 0
        result[f"missing_{name}_rate"] = round(count / row_count * 100, 4) if row_count else 0
    result["sources"] = [dict(row) for row in source_rows]
    result["trade_date"] = trade_date
    return result
