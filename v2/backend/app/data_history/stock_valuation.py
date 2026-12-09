"""Auditable daily valuation and liquidity facts from Tushare daily_basic."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.data_sources.router import normalize_stock_code
from app.data_sources.tushare_quant import query_quant_df, quant_records
from app.db.connection import get_conn, init_db


SOURCE_ID = "tushare_relay/daily_basic"
DATA_VERSION = "relay_get_v1"
FIELDS = (
    "ts_code,trade_date,close,turnover_rate,turnover_rate_f,volume_ratio,pe,pe_ttm,pb,ps,ps_ttm,"
    "dv_ratio,dv_ttm,total_share,float_share,free_share,total_mv,circ_mv"
)
NUMERIC_FIELDS = (
    "close", "turnover_rate", "turnover_rate_f", "volume_ratio", "pe", "pe_ttm", "pb", "ps", "ps_ttm",
    "dv_ratio", "dv_ttm", "total_share", "float_share", "free_share", "total_mv", "circ_mv",
)


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _date_text(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    elif len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade_date: {value!r}") from exc


def _raw_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fetched_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_stock_valuation_record(record: dict[str, Any], *, fetched_at: str | None = None) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("stock valuation record must be an object")
    stock_code = normalize_stock_code(record.get("ts_code") or record.get("stock_code"))
    if len(stock_code) != 6 or not stock_code.isdigit():
        raise ValueError("stock valuation requires a six-digit stock code")
    return {
        "trade_date": _date_text(record.get("trade_date")),
        "stock_code": stock_code,
        **{field: _number(record.get(field)) for field in NUMERIC_FIELDS},
        "value_unit": "source_native",
        "source_id": SOURCE_ID,
        "fetched_at": fetched_at or _fetched_at(),
        "data_version": DATA_VERSION,
        "quality_status": "passed",
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }


def fetch_stock_valuation(start_date: str, end_date: str) -> dict[str, Any]:
    dates = get_open_trade_dates(start_date, end_date, market="CN_A_SHARE")
    if not dates:
        raise ValueError("No open trade dates in requested range")
    rows: list[dict[str, Any]] = []
    date_results: list[dict[str, Any]] = []
    for trade_date in dates:
        result = {"trade_date": trade_date, "row_count": 0, "errors": []}
        try:
            frame = query_quant_df(
                "daily_basic", params={"trade_date": trade_date.replace("-", "")},
                fields=FIELDS, page_size=100, identity_fields=("ts_code", "trade_date"),
            )
            raw = quant_records(frame) if frame is not None and not frame.empty else []
            normalized = [normalize_stock_valuation_record(row) for row in raw]
            if any(row["trade_date"] != trade_date for row in normalized):
                raise ValueError("Relay valuation returned a different trade date")
            rows.extend(normalized)
            result["row_count"] = len(normalized)
        except Exception as exc:
            result["errors"].append({"error": str(exc)[:500]})
        result["status"] = "passed" if not result["errors"] and result["row_count"] else "partial"
        date_results.append(result)
    rows = list({(row["trade_date"], row["stock_code"], row["source_id"]): row for row in rows}.values())
    return {
        "start_date": dates[0],
        "end_date": dates[-1],
        "expected_dates": dates,
        "date_results": date_results,
        "rows": rows,
        "status": "passed" if all(item["status"] == "passed" for item in date_results) else "partial",
        "writes_performed": False,
    }


def persist_stock_valuation(result: dict[str, Any]) -> dict[str, Any]:
    if not result.get("date_results"):
        raise ValueError("stock valuation result is required")
    init_db()
    conn = get_conn()
    fetched_at = _fetched_at()
    try:
        conn.executemany(
            """
            INSERT INTO stock_valuation_daily_v2
            (trade_date,stock_code,close,turnover_rate,turnover_rate_f,volume_ratio,pe,pe_ttm,pb,ps,ps_ttm,
             dv_ratio,dv_ttm,total_share,float_share,free_share,total_mv,circ_mv,value_unit,source_id,fetched_at,
             data_version,quality_status,raw_hash,raw_json)
            VALUES (:trade_date,:stock_code,:close,:turnover_rate,:turnover_rate_f,:volume_ratio,:pe,:pe_ttm,:pb,:ps,:ps_ttm,
                    :dv_ratio,:dv_ttm,:total_share,:float_share,:free_share,:total_mv,:circ_mv,:value_unit,:source_id,
                    :fetched_at,:data_version,:quality_status,:raw_hash,:raw_json)
            ON CONFLICT(trade_date,stock_code,source_id) DO UPDATE SET
              close=excluded.close,turnover_rate=excluded.turnover_rate,turnover_rate_f=excluded.turnover_rate_f,
              volume_ratio=excluded.volume_ratio,pe=excluded.pe,pe_ttm=excluded.pe_ttm,pb=excluded.pb,ps=excluded.ps,
              ps_ttm=excluded.ps_ttm,dv_ratio=excluded.dv_ratio,dv_ttm=excluded.dv_ttm,total_share=excluded.total_share,
              float_share=excluded.float_share,free_share=excluded.free_share,total_mv=excluded.total_mv,circ_mv=excluded.circ_mv,
              value_unit=excluded.value_unit,fetched_at=excluded.fetched_at,data_version=excluded.data_version,
              quality_status=excluded.quality_status,raw_hash=excluded.raw_hash,raw_json=excluded.raw_json
            """,
            [{**row, "fetched_at": fetched_at} for row in result.get("rows") or []],
        )
        coverage_rows = []
        for item in result.get("date_results") or []:
            status = str(item.get("status") or "partial")
            coverage_rows.append({
                "trade_date": item["trade_date"], "source_id": SOURCE_ID, "fetch_status": status,
                "row_count": int(item.get("row_count") or 0), "fetched_at": fetched_at,
                "quality_status": status, "error_message": (item.get("errors") or [{}])[0].get("error"),
            })
        conn.executemany(
            """
            INSERT INTO stock_valuation_fact_coverage_v2
            (trade_date,source_id,fetch_status,row_count,fetched_at,quality_status,error_message)
            VALUES (:trade_date,:source_id,:fetch_status,:row_count,:fetched_at,:quality_status,:error_message)
            ON CONFLICT(trade_date,source_id) DO UPDATE SET
              fetch_status=excluded.fetch_status,row_count=excluded.row_count,fetched_at=excluded.fetched_at,
              quality_status=excluded.quality_status,error_message=excluded.error_message
            """,
            coverage_rows,
        )
        conn.commit()
    finally:
        conn.close()
    return {"row_count": len(result.get("rows") or []), "coverage_rows": len(result.get("date_results") or []), "status": result.get("status"), "writes_performed": True}


__all__ = ["fetch_stock_valuation", "normalize_stock_valuation_record", "persist_stock_valuation"]
