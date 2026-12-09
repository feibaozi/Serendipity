"""Auditable adjustment-factor and dividend facts."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.data_sources.tushare_client import TushareNoDataError, query_tushare_df, redact_tushare_error
from app.data_sources.tushare_quant import query_quant_df, quant_records
from app.db.connection import get_conn, init_db
from app.data_sources.router import normalize_stock_code


ADJ_FACTOR_SOURCE_ID = "tushare_relay/adj_factor"
ADJ_FACTOR_DATA_VERSION = "relay_get_v1"
DIVIDEND_SOURCE_ID = "tushare/dividend"
DATA_VERSION = "corporate_actions_v1"
ADJ_FACTOR_FIELDS = "ts_code,trade_date,adj_factor"
DIVIDEND_FIELDS = "ts_code,end_date,ann_date,div_proc,stk_div,stk_bo_rate,stk_co_rate,cash_div,cash_div_tax,record_date,ex_date,pay_date,div_listdate,imp_ann_date"


def _date_text(value: Any) -> str | None:
    if value in (None, "", "-"):
        return None
    raw = str(value).strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    elif len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid date: {value!r}") from exc


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _raw_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fetched_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_adj_factor_record(record: dict[str, Any], *, fetched_at: str | None = None) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("adjustment factor record must be an object")
    stock_code = normalize_stock_code(record.get("ts_code") or record.get("stock_code"))
    if len(stock_code) != 6 or not stock_code.isdigit():
        raise ValueError("adjustment factor requires a six-digit stock code")
    return {
        "trade_date": _date_text(record.get("trade_date")),
        "stock_code": stock_code,
        "adj_factor": _number(record.get("adj_factor")),
        "source_id": ADJ_FACTOR_SOURCE_ID,
        "fetched_at": fetched_at or _fetched_at(),
        "data_version": ADJ_FACTOR_DATA_VERSION,
        "quality_status": "passed",
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }


def normalize_dividend_record(record: dict[str, Any], *, fetched_at: str | None = None) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("dividend record must be an object")
    stock_code = normalize_stock_code(record.get("ts_code") or record.get("stock_code"))
    if len(stock_code) != 6 or not stock_code.isdigit():
        raise ValueError("dividend requires a six-digit stock code")
    end_date = _date_text(record.get("end_date"))
    ann_date = _date_text(record.get("ann_date"))
    identity = "|".join((stock_code, end_date or "", ann_date or "", DIVIDEND_SOURCE_ID))
    action_id = f"div-{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:32]}"
    return {
        "action_id": action_id,
        "stock_code": stock_code,
        "end_date": end_date,
        "ann_date": ann_date,
        "ex_date": _date_text(record.get("ex_date")),
        "pay_date": _date_text(record.get("pay_date")),
        "div_proc": str(record.get("div_proc") or "").strip() or None,
        "stk_div": _number(record.get("stk_div")),
        "stk_bo_rate": _number(record.get("stk_bo_rate")),
        "stk_co_rate": _number(record.get("stk_co_rate")),
        "cash_div": _number(record.get("cash_div")),
        "cash_div_tax": _number(record.get("cash_div_tax")),
        "source_id": DIVIDEND_SOURCE_ID,
        "fetched_at": fetched_at or _fetched_at(),
        "data_version": DATA_VERSION,
        "quality_status": "passed",
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }


def fetch_corporate_actions(start_date: str, end_date: str) -> dict[str, Any]:
    dates = get_open_trade_dates(start_date, end_date, market="CN_A_SHARE")
    if not dates:
        raise ValueError("No open trade dates in requested range")
    adj_rows: list[dict[str, Any]] = []
    dividend_rows: list[dict[str, Any]] = []
    date_results: list[dict[str, Any]] = []
    for trade_date in dates:
        result = {"trade_date": trade_date, "adj_factor_rows": 0, "dividend_rows": 0, "errors": []}
        params = {"trade_date": trade_date.replace("-", "")}
        try:
            frame = query_quant_df(
                "adj_factor", params=params, fields=ADJ_FACTOR_FIELDS,
                page_size=500, identity_fields=("ts_code", "trade_date"),
            )
            raw = quant_records(frame) if frame is not None and not frame.empty else []
            normalized = [normalize_adj_factor_record(row) for row in raw]
            if any(row["trade_date"] != trade_date for row in normalized):
                raise ValueError("Relay adjustment factor returned a different trade date")
            if any(row["adj_factor"] is None or row["adj_factor"] <= 0 for row in normalized):
                raise ValueError("Relay adjustment factor must be positive")
            adj_rows.extend(normalized)
            result["adj_factor_rows"] = len(normalized)
        except TushareNoDataError:
            result["errors"].append({"source_id": ADJ_FACTOR_SOURCE_ID, "error": "source returned no rows"})
        except Exception as exc:
            result["errors"].append({"source_id": ADJ_FACTOR_SOURCE_ID, "error": redact_tushare_error(exc)})
        try:
            frame = query_tushare_df("dividend", params={"ann_date": trade_date.replace("-", "")}, fields=DIVIDEND_FIELDS)
            raw = quant_records(frame) if frame is not None and not frame.empty else []
            normalized = [normalize_dividend_record(row) for row in raw]
            dividend_rows.extend(normalized)
            result["dividend_rows"] = len(normalized)
        except TushareNoDataError:
            # No announcement on a date is a valid empty fact result.
            result["dividend_rows"] = 0
        except Exception as exc:
            result["errors"].append({"source_id": DIVIDEND_SOURCE_ID, "error": redact_tushare_error(exc)})
        result["status"] = "passed" if not result["errors"] and result["adj_factor_rows"] else "partial"
        date_results.append(result)
    adj_rows = list({(row["trade_date"], row["stock_code"], row["source_id"]): row for row in adj_rows}.values())
    dividend_rows = list({row["action_id"]: row for row in dividend_rows}.values())
    return {
        "start_date": dates[0],
        "end_date": dates[-1],
        "expected_dates": dates,
        "date_results": date_results,
        "adj_rows": adj_rows,
        "dividend_rows": dividend_rows,
        "status": "passed" if all(row["status"] == "passed" for row in date_results) else "partial",
        "writes_performed": False,
    }


def persist_corporate_actions(result: dict[str, Any]) -> dict[str, Any]:
    if not result.get("date_results"):
        raise ValueError("corporate action result is required")
    init_db()
    conn = get_conn()
    fetched_at = _fetched_at()
    try:
        conn.executemany(
            """
            INSERT INTO stock_adjustment_factor_daily_v2
            (trade_date,stock_code,adj_factor,source_id,fetched_at,data_version,quality_status,raw_hash,raw_json)
            VALUES (:trade_date,:stock_code,:adj_factor,:source_id,:fetched_at,:data_version,:quality_status,:raw_hash,:raw_json)
            ON CONFLICT(trade_date,stock_code,source_id) DO UPDATE SET
              adj_factor=excluded.adj_factor,fetched_at=excluded.fetched_at,data_version=excluded.data_version,
              quality_status=excluded.quality_status,raw_hash=excluded.raw_hash,raw_json=excluded.raw_json
            """,
            [{**row, "fetched_at": fetched_at} for row in result.get("adj_rows") or []],
        )
        conn.executemany(
            """
            INSERT INTO stock_corporate_action_v2
            (action_id,stock_code,end_date,ann_date,ex_date,pay_date,div_proc,stk_div,stk_bo_rate,stk_co_rate,
             cash_div,cash_div_tax,source_id,fetched_at,data_version,quality_status,raw_hash,raw_json)
            VALUES (:action_id,:stock_code,:end_date,:ann_date,:ex_date,:pay_date,:div_proc,:stk_div,:stk_bo_rate,:stk_co_rate,
                    :cash_div,:cash_div_tax,:source_id,:fetched_at,:data_version,:quality_status,:raw_hash,:raw_json)
            ON CONFLICT(action_id) DO UPDATE SET
              ex_date=excluded.ex_date,pay_date=excluded.pay_date,div_proc=excluded.div_proc,stk_div=excluded.stk_div,
              stk_bo_rate=excluded.stk_bo_rate,stk_co_rate=excluded.stk_co_rate,cash_div=excluded.cash_div,
              cash_div_tax=excluded.cash_div_tax,fetched_at=excluded.fetched_at,data_version=excluded.data_version,
              quality_status=excluded.quality_status,raw_hash=excluded.raw_hash,raw_json=excluded.raw_json
            """,
            [{**row, "fetched_at": fetched_at} for row in result.get("dividend_rows") or []],
        )
        coverage_rows = []
        for item in result.get("date_results") or []:
            errors = {str(error.get("source_id")): str(error.get("error") or "") for error in item.get("errors") or []}
            for fact_type, source_id, count_key in (
                ("adj_factor", ADJ_FACTOR_SOURCE_ID, "adj_factor_rows"),
                ("dividend", DIVIDEND_SOURCE_ID, "dividend_rows"),
            ):
                # An unrequested component is not an observed empty result.
                if count_key not in item:
                    continue
                row_count = int(item[count_key] or 0)
                status = "failed" if source_id in errors else ("passed" if fact_type == "dividend" or row_count else "partial")
                coverage_rows.append({
                    "trade_date": item["trade_date"], "fact_type": fact_type, "source_id": source_id,
                    "fetch_status": status, "row_count": row_count, "fetched_at": fetched_at,
                    "quality_status": status, "error_message": errors.get(source_id),
                })
        conn.executemany(
            """
            INSERT INTO corporate_action_fact_coverage_v2
            (trade_date,fact_type,source_id,fetch_status,row_count,fetched_at,quality_status,error_message)
            VALUES (:trade_date,:fact_type,:source_id,:fetch_status,:row_count,:fetched_at,:quality_status,:error_message)
            ON CONFLICT(trade_date,fact_type,source_id) DO UPDATE SET
              fetch_status=excluded.fetch_status,row_count=excluded.row_count,fetched_at=excluded.fetched_at,
              quality_status=excluded.quality_status,error_message=excluded.error_message
            """,
            coverage_rows,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "adj_rows": len(result.get("adj_rows") or []),
        "dividend_rows": len(result.get("dividend_rows") or []),
        "coverage_rows": len(coverage_rows),
        "status": result.get("status"),
        "writes_performed": True,
    }


__all__ = [
    "fetch_corporate_actions",
    "normalize_adj_factor_record",
    "normalize_dividend_record",
    "persist_corporate_actions",
]
