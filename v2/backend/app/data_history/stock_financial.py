from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db

_DATE_ALIASES = (
    "report_period",
    "end_date",
    "report_date",
    "period",
    "date",
    "\u62a5\u544a\u671f",
    "\u62a5\u544a\u65e5\u671f",
)
_FLOAT_ALIASES = {
    "roe": ("roe", "roe_avg", "\u51c0\u8d44\u4ea7\u6536\u76ca\u7387"),
    "grossprofit_margin": ("grossprofit_margin", "gross_margin", "\u6bdb\u5229\u7387"),
    "netprofit_margin": ("netprofit_margin", "net_profit_margin", "\u51c0\u5229\u7387"),
    "debt_to_assets": ("debt_to_assets", "debt_ratio", "\u8d44\u4ea7\u8d1f\u503a\u7387"),
    "revenue_yoy": ("revenue_yoy", "operate_income_yoy", "or_yoy", "\u8425\u4e1a\u6536\u5165\u540c\u6bd4"),
    "netprofit_yoy": ("netprofit_yoy", "net_profit_yoy", "\u51c0\u5229\u6da6\u540c\u6bd4"),
}
_STRING_ALIASES = {
    "stock_code": ("stock_code", "stock_symbol", "ts_code", "symbol", "code", "\u4ee3\u7801"),
    "stock_name": ("stock_name", "name", "\u540d\u79f0", "\u80a1\u7968\u540d\u79f0"),
    "ts_code": ("ts_code",),
    "announce_date": ("announce_date", "ann_date", "publish_date", "\u516c\u544a\u65e5\u671f"),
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
    raise ValueError(f"Invalid report period: {value!r}")


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _fetched_at(value: str | None) -> str:
    return value or datetime.now(timezone.utc).isoformat()


def _raw_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def normalize_stock_financial_record(
    record: dict[str, Any],
    *,
    source_id: str,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("stock financial record must be an object")
    stock_code = _normalize_code(_pick(record, *_STRING_ALIASES["stock_code"]))
    if not stock_code:
        raise ValueError("stock financial record is missing stock_code")
    report_period = _normalize_date(_pick(record, *_DATE_ALIASES))
    normalized: dict[str, Any] = {
        "report_period": report_period,
        "stock_code": stock_code,
        "stock_name": _pick(record, *_STRING_ALIASES["stock_name"]),
        "ts_code": _pick(record, *_STRING_ALIASES["ts_code"]),
        "announce_date": None,
        "source_id": source_id,
        "fetched_at": _fetched_at(fetched_at),
        "data_version": str(record.get("data_version") or data_version),
        "quality_status": quality_status,
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }
    announce_date = _pick(record, *_STRING_ALIASES["announce_date"])
    if announce_date not in (None, ""):
        try:
            normalized["announce_date"] = _normalize_date(announce_date)
        except ValueError:
            normalized["announce_date"] = str(announce_date)[:32]
    for field, aliases in _FLOAT_ALIASES.items():
        normalized[field] = _as_float(_pick(record, *aliases))
    return normalized


def upsert_stock_financial_records(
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
                normalize_stock_financial_record(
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
            INSERT INTO stock_financial_v2
            (report_period, stock_code, stock_name, ts_code, announce_date, roe,
             grossprofit_margin, netprofit_margin, debt_to_assets, revenue_yoy,
             netprofit_yoy, source_id, fetched_at, data_version, quality_status,
             raw_hash, raw_json)
            VALUES
            (:report_period, :stock_code, :stock_name, :ts_code, :announce_date, :roe,
             :grossprofit_margin, :netprofit_margin, :debt_to_assets, :revenue_yoy,
             :netprofit_yoy, :source_id, :fetched_at, :data_version, :quality_status,
             :raw_hash, :raw_json)
            ON CONFLICT(stock_code, report_period, source_id) DO UPDATE SET
                stock_name=excluded.stock_name,
                ts_code=excluded.ts_code,
                announce_date=excluded.announce_date,
                roe=excluded.roe,
                grossprofit_margin=excluded.grossprofit_margin,
                netprofit_margin=excluded.netprofit_margin,
                debt_to_assets=excluded.debt_to_assets,
                revenue_yoy=excluded.revenue_yoy,
                netprofit_yoy=excluded.netprofit_yoy,
                fetched_at=excluded.fetched_at,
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

    periods = [row["report_period"] for row in normalized]
    return {
        "source_id": source_id,
        "received_count": len(records or []),
        "written_count": len(normalized),
        "skipped_count": len(skipped),
        "skipped": skipped,
        "stock_count": len({row["stock_code"] for row in normalized}),
        "min_report_period": min(periods) if periods else None,
        "max_report_period": max(periods) if periods else None,
    }


def list_stock_financial_records(
    stock_code: str,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    source_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    init_db()
    clauses = ["stock_code=?"]
    params: list[Any] = [_normalize_code(stock_code)]
    if start_date:
        clauses.append("report_period>=?")
        params.append(_normalize_date(start_date))
    if end_date:
        clauses.append("report_period<=?")
        params.append(_normalize_date(end_date))
    if source_id:
        clauses.append("source_id=?")
        params.append(source_id)
    params.append(max(1, min(int(limit), 5000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM stock_financial_v2 WHERE {' AND '.join(clauses)} "
            "ORDER BY report_period DESC, source_id LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_stock_financial_quality(*, stock_code: str | None = None) -> dict[str, Any]:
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
                   COUNT(DISTINCT report_period) AS report_count,
                   MIN(report_period) AS min_report_period,
                   MAX(report_period) AS max_report_period,
                   MAX(fetched_at) AS latest_fetched_at,
                   SUM(CASE WHEN roe IS NULL THEN 1 ELSE 0 END) AS missing_roe_count,
                   SUM(CASE WHEN netprofit_yoy IS NULL THEN 1 ELSE 0 END) AS missing_profit_growth_count
            FROM stock_financial_v2{where}
            """,
            params,
        ).fetchone()
        source_rows = conn.execute(
            f"""
            SELECT source_id, COUNT(*) AS row_count, COUNT(DISTINCT stock_code) AS stock_count,
                   MIN(report_period) AS min_report_period, MAX(report_period) AS max_report_period,
                   MAX(fetched_at) AS latest_fetched_at
            FROM stock_financial_v2{where}
            GROUP BY source_id ORDER BY source_id
            """,
            params,
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    row_count = result.get("row_count") or 0
    result["missing_roe_rate"] = round((result.get("missing_roe_count") or 0) / row_count * 100, 4) if row_count else 0
    result["missing_profit_growth_rate"] = round((result.get("missing_profit_growth_count") or 0) / row_count * 100, 4) if row_count else 0
    result["sources"] = [dict(row) for row in source_rows]
    result["stock_code"] = _normalize_code(stock_code) if stock_code else None
    return result
