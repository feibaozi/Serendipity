from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db

_DATE_ALIASES = ("trade_date", "date", "\u4ea4\u6613\u65e5", "\u65e5\u671f")
_FLOAT_ALIASES = {
    "pct_change": ("pct_change", "pct_chg", "\u6da8\u8dcc\u5e45", "\u6da8\u5e45", "f3"),
    "amount": ("amount", "\u6210\u4ea4\u989d", "f6"),
    "volume": ("volume", "vol", "\u6210\u4ea4\u91cf"),
    "turnover": ("turnover", "\u6362\u624b\u7387"),
    "total_market_value": ("total_market_value", "market_value", "\u603b\u5e02\u503c"),
}
_INT_ALIASES = {
    "up_count": ("up_count", "\u4e0a\u6da8\u5bb6\u6570"),
    "down_count": ("down_count", "\u4e0b\u8dcc\u5bb6\u6570"),
    "stock_count": ("stock_count", "\u6210\u5206\u80a1\u6570"),
}
_STRING_ALIASES = {
    "sector_code": ("sector_code", "board_code", "code", "f12", "\u677f\u5757\u4ee3\u7801"),
    "sector_name": ("sector_name", "board_name", "name", "f14", "\u677f\u5757", "\u677f\u5757\u540d\u79f0"),
    "leader_stock_code": ("leader_stock_code", "leader_code", "\u9f99\u5934\u80a1\u4ee3\u7801"),
    "leader_stock_name": ("leader_stock_name", "leader_name", "\u9f99\u5934\u80a1\u540d\u79f0"),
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
    if value in (None, ""):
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


def normalize_sector_daily_record(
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
        raise ValueError("sector daily record must be an object")
    captured_at = _fetched_at(fetched_at)
    sector_name = str(_pick(record, *_STRING_ALIASES["sector_name"]) or "").strip()
    sector_code = str(_pick(record, *_STRING_ALIASES["sector_code"]) or "").strip()
    if not sector_name and not sector_code:
        raise ValueError("sector daily record is missing sector identity")
    if not sector_code:
        sector_code = f"name:{sector_name}"
    normalized: dict[str, Any] = {
        "trade_date": _normalize_date(_pick(record, *_DATE_ALIASES), captured_at[:10]),
        "sector_code": sector_code,
        "sector_name": sector_name or sector_code,
        "leader_stock_code": _pick(record, *_STRING_ALIASES["leader_stock_code"]),
        "leader_stock_name": _pick(record, *_STRING_ALIASES["leader_stock_name"]),
        "source_id": source_id,
        "fetched_at": captured_at,
        "baseline_id": baseline_id,
        "source_probe_job_id": source_probe_job_id,
        "data_version": data_version,
        "quality_status": quality_status,
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }
    for field, aliases in _FLOAT_ALIASES.items():
        normalized[field] = _as_float(_pick(record, *aliases))
    for field, aliases in _INT_ALIASES.items():
        normalized[field] = _as_int(_pick(record, *aliases))
    return normalized


def upsert_sector_daily_records(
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
                normalize_sector_daily_record(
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
            INSERT INTO sector_daily_v2
            (trade_date, sector_code, sector_name, pct_change, amount, volume, turnover,
             total_market_value, up_count, down_count, stock_count,
             leader_stock_code, leader_stock_name, source_id, fetched_at,
             baseline_id, source_probe_job_id, data_version, quality_status, raw_hash, raw_json)
            VALUES
            (:trade_date, :sector_code, :sector_name, :pct_change, :amount, :volume, :turnover,
             :total_market_value, :up_count, :down_count, :stock_count,
             :leader_stock_code, :leader_stock_name, :source_id, :fetched_at,
             :baseline_id, :source_probe_job_id, :data_version, :quality_status, :raw_hash, :raw_json)
            ON CONFLICT(trade_date, sector_code, source_id) DO UPDATE SET
                sector_name=excluded.sector_name,
                pct_change=excluded.pct_change,
                amount=excluded.amount,
                volume=excluded.volume,
                turnover=excluded.turnover,
                total_market_value=excluded.total_market_value,
                up_count=excluded.up_count,
                down_count=excluded.down_count,
                stock_count=excluded.stock_count,
                leader_stock_code=excluded.leader_stock_code,
                leader_stock_name=excluded.leader_stock_name,
                fetched_at=excluded.fetched_at,
                baseline_id=COALESCE(excluded.baseline_id, sector_daily_v2.baseline_id),
                source_probe_job_id=COALESCE(excluded.source_probe_job_id, sector_daily_v2.source_probe_job_id),
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_hash=excluded.raw_hash,
                raw_json=excluded.raw_json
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
        "sector_count": len({row["sector_code"] for row in normalized}),
        "min_trade_date": min(dates) if dates else None,
        "max_trade_date": max(dates) if dates else None,
    }


def list_sector_daily_records(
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
            f"SELECT * FROM sector_daily_v2{where} "
            "ORDER BY trade_date DESC, pct_change DESC, sector_code LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_sector_daily_quality(*, trade_date: str | None = None) -> dict[str, Any]:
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
                   COUNT(DISTINCT sector_code) AS sector_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date,
                   MAX(fetched_at) AS latest_fetched_at,
                   SUM(CASE WHEN pct_change IS NULL THEN 1 ELSE 0 END) AS missing_pct_change_count,
                   SUM(CASE WHEN amount IS NULL THEN 1 ELSE 0 END) AS missing_amount_count,
                   SUM(CASE WHEN volume IS NULL THEN 1 ELSE 0 END) AS missing_volume_count
            FROM sector_daily_v2{where}
            """,
            params,
        ).fetchone()
        source_rows = conn.execute(
            f"""
            SELECT source_id, COUNT(*) AS row_count, COUNT(DISTINCT sector_code) AS sector_count,
                   MIN(trade_date) AS min_trade_date, MAX(trade_date) AS max_trade_date,
                   MAX(fetched_at) AS latest_fetched_at
            FROM sector_daily_v2{where}
            GROUP BY source_id ORDER BY source_id
            """,
            params,
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    row_count = result.get("row_count") or 0
    result["missing_pct_change_rate"] = round((result.get("missing_pct_change_count") or 0) / row_count * 100, 4) if row_count else 0
    result["missing_amount_rate"] = round((result.get("missing_amount_count") or 0) / row_count * 100, 4) if row_count else 0
    result["missing_volume_rate"] = round((result.get("missing_volume_count") or 0) / row_count * 100, 4) if row_count else 0
    result["sources"] = [dict(row) for row in source_rows]
    result["source_count"] = len(source_rows)
    result["trade_date"] = trade_date
    source_ids = {str(row.get("source_id") or "") for row in result["sources"]}
    if source_ids == {"tushare/ths_daily"}:
        result["amount_status"] = "not_provided_by_source"
        result["amount_note"] = "tushare/ths_daily does not provide sector amount; volume and turnover are stored separately"
    else:
        result["amount_status"] = "available" if not result.get("missing_amount_count") else "missing"
    from app.data_history.sector_daily_canonical import get_system_sector_daily_quality

    result["system"] = get_system_sector_daily_quality(trade_date=trade_date)
    return result
