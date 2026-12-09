"""Governed daily capital-flow facts from Tushare Pro."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any

from app.data_history.stock_connect_calendar import (
    classify_stock_connect_date,
    ensure_stock_connect_calendar,
    get_stock_connect_applicable_dates,
)
from app.data_history.trade_calendar import get_open_trade_dates, get_trade_calendar_quality
from app.data_sources.router import normalize_stock_code
from app.data_sources.tushare_client import query_tushare_df, redact_tushare_error
from app.data_sources.tushare_quant import query_quant_df, quant_records
from app.db.connection import get_conn, init_db


STOCK_MONEYFLOW_SOURCE_ID = "tushare_relay/moneyflow"
MARKET_MONEYFLOW_SOURCE_ID = "tushare/moneyflow_hsgt"
CAPITAL_EVENT_SOURCE_ID = "tushare/top_list"
DATA_VERSION = "capital_flow_v1"

STOCK_MONEYFLOW_FIELDS = (
    "ts_code,trade_date,buy_sm_vol,buy_sm_amount,buy_md_vol,buy_md_amount,"
    "buy_lg_vol,buy_lg_amount,buy_elg_vol,buy_elg_amount,net_mf_vol,net_mf_amount"
)
MARKET_MONEYFLOW_FIELDS = "trade_date,ggt_ss,ggt_sz,hgt,sgt,north_money,south_money"
CAPITAL_EVENT_FIELDS = (
    "trade_date,ts_code,name,close,pct_chg,turnover_rate,amount,l_sell,l_buy,"
    "l_amount,net_amount,net_rate,amount_rate,float_values,reason"
)


def _date_text(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade_date: {value!r}") from exc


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


def _stock_name_map() -> dict[str, str]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT stock_code, stock_name
            FROM stock_basic_v2
            WHERE stock_name IS NOT NULL AND stock_name != ''
            ORDER BY fetched_at DESC
            """
        ).fetchall()
    finally:
        conn.close()
    result: dict[str, str] = {}
    for row in rows:
        result.setdefault(str(row["stock_code"]), str(row["stock_name"]))
    return result


def normalize_stock_moneyflow_record(
    record: dict[str, Any],
    *,
    stock_name: str | None = None,
    source_id: str = STOCK_MONEYFLOW_SOURCE_ID,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("stock moneyflow record must be an object")
    trade_date = _date_text(record.get("trade_date"))
    stock_code = normalize_stock_code(record.get("ts_code") or record.get("stock_code"))
    if len(stock_code) != 6 or not stock_code.isdigit():
        raise ValueError(f"Invalid stock_code: {stock_code!r}")
    fields = (
        "buy_sm_vol", "buy_sm_amount", "buy_md_vol", "buy_md_amount",
        "buy_lg_vol", "buy_lg_amount", "buy_elg_vol", "buy_elg_amount",
        "net_mf_vol", "net_mf_amount",
    )
    return {
        "trade_date": trade_date,
        "stock_code": stock_code,
        "stock_name": stock_name or record.get("name"),
        **{field: _number(record.get(field)) for field in fields},
        "amount_unit": "source_native",
        "source_id": source_id,
        "fetched_at": fetched_at or _fetched_at(),
        "data_version": DATA_VERSION,
        "quality_status": "passed",
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }


def normalize_market_moneyflow_record(
    record: dict[str, Any],
    *,
    source_id: str = MARKET_MONEYFLOW_SOURCE_ID,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("market moneyflow record must be an object")
    return {
        "trade_date": _date_text(record.get("trade_date")),
        **{field: _number(record.get(field)) for field in ("ggt_ss", "ggt_sz", "hgt", "sgt", "north_money", "south_money")},
        "value_unit": "source_native",
        "source_id": source_id,
        "fetched_at": fetched_at or _fetched_at(),
        "data_version": DATA_VERSION,
        "quality_status": "passed",
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }


def normalize_capital_event_record(
    record: dict[str, Any],
    *,
    source_id: str = CAPITAL_EVENT_SOURCE_ID,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("capital event record must be an object")
    trade_date = _date_text(record.get("trade_date"))
    stock_code = normalize_stock_code(record.get("ts_code") or record.get("stock_code"))
    reason = str(record.get("reason") or "").strip()
    if len(stock_code) != 6 or not stock_code.isdigit() or not reason:
        raise ValueError("capital event requires stock_code and reason")
    return {
        "trade_date": trade_date,
        "stock_code": stock_code,
        "stock_name": record.get("name"),
        "close": _number(record.get("close")),
        "pct_change": _number(record.get("pct_chg") or record.get("pct_change")),
        "turnover_rate": _number(record.get("turnover_rate")),
        "amount": _number(record.get("amount")),
        "l_sell": _number(record.get("l_sell")),
        "l_buy": _number(record.get("l_buy")),
        "l_amount": _number(record.get("l_amount")),
        "net_amount": _number(record.get("net_amount")),
        "net_rate": _number(record.get("net_rate")),
        "amount_rate": _number(record.get("amount_rate")),
        "float_values": _number(record.get("float_values")),
        "reason": reason,
        "source_id": source_id,
        "fetched_at": fetched_at or _fetched_at(),
        "data_version": DATA_VERSION,
        "quality_status": "passed",
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }


def fetch_stock_moneyflow(trade_date: str, *, names: dict[str, str] | None = None) -> list[dict[str, Any]]:
    day = _date_text(trade_date)
    frame = query_quant_df(
        "moneyflow", params={"trade_date": day.replace("-", "")},
        fields=STOCK_MONEYFLOW_FIELDS, page_size=500,
        identity_fields=("ts_code", "trade_date"),
    )
    rows = [normalize_stock_moneyflow_record(
        row, stock_name=(names or {}).get(normalize_stock_code(row.get("ts_code")))
    ) for row in quant_records(frame)]
    if any(row["trade_date"] != day for row in rows):
        raise ValueError("moneyflow returned a different trade_date")
    if len({row["stock_code"] for row in rows}) != len(rows):
        raise ValueError("moneyflow returned duplicate stock codes")
    return rows


def fetch_capital_flow(start_date: str, end_date: str, *, max_trade_dates: int = 100) -> dict[str, Any]:
    dates = get_open_trade_dates(start_date, end_date, market="CN_A_SHARE")
    if not dates:
        raise ValueError("No open trade dates in requested range")
    if len(dates) > max_trade_dates:
        raise ValueError(f"capital flow backfill supports at most {max_trade_dates} dates")
    ensure_stock_connect_calendar(dates[0], dates[-1])
    stock_connect_by_date = {
        trade_date: classify_stock_connect_date(trade_date)
        for trade_date in dates
    }
    names = _stock_name_map()
    stock_rows: list[dict[str, Any]] = []
    market_rows: list[dict[str, Any]] = []
    event_rows: list[dict[str, Any]] = []
    date_results: list[dict[str, Any]] = []
    market_errors: list[dict[str, str]] = []
    try:
        frame = query_tushare_df(
            "moneyflow_hsgt",
            params={"start_date": dates[0].replace("-", ""), "end_date": dates[-1].replace("-", "")},
            fields=MARKET_MONEYFLOW_FIELDS,
        )
        raw = quant_records(frame) if frame is not None and not frame.empty else []
        market_rows.extend(normalize_market_moneyflow_record(row) for row in raw)
    except Exception as exc:
        market_errors.append({"source_id": MARKET_MONEYFLOW_SOURCE_ID, "error": redact_tushare_error(exc)})
    market_dates = {row["trade_date"] for row in market_rows}
    for trade_date in dates:
        stock_connect = stock_connect_by_date[trade_date]
        stock_connect_closed = stock_connect["status"] == "not_applicable"
        date_result = {
            "trade_date": trade_date,
            "stock_rows": 0,
            "market_rows": 1 if trade_date in market_dates else 0,
            "event_rows": 0,
            "errors": (
                []
                if trade_date in market_dates or stock_connect_closed
                else list(market_errors)
            ),
        }
        params = {"trade_date": trade_date.replace("-", "")}
        try:
            normalized = fetch_stock_moneyflow(trade_date, names=names)
            stock_rows.extend(normalized)
            date_result["stock_rows"] = len(normalized)
        except Exception as exc:
            date_result["errors"].append({"source_id": STOCK_MONEYFLOW_SOURCE_ID, "error": redact_tushare_error(exc)})
        try:
            frame = query_tushare_df("top_list", params=params, fields=CAPITAL_EVENT_FIELDS)
            raw = quant_records(frame) if frame is not None and not frame.empty else []
            normalized = [normalize_capital_event_record(row) for row in raw]
            event_rows.extend(normalized)
            date_result["event_rows"] = len(normalized)
        except Exception as exc:
            date_result["errors"].append({"source_id": CAPITAL_EVENT_SOURCE_ID, "error": redact_tushare_error(exc)})
        errors_by_source = {
            str(item.get("source_id")): str(item.get("error") or "")
            for item in date_result["errors"]
        }
        date_result["source_results"] = {
            STOCK_MONEYFLOW_SOURCE_ID: {
                "status": "failed" if STOCK_MONEYFLOW_SOURCE_ID in errors_by_source else "passed" if date_result["stock_rows"] else "partial",
                "row_count": date_result["stock_rows"],
                "error_message": errors_by_source.get(STOCK_MONEYFLOW_SOURCE_ID),
            },
            MARKET_MONEYFLOW_SOURCE_ID: {
                "status": (
                    "not_applicable"
                    if stock_connect_closed and not date_result["market_rows"]
                    else "failed" if MARKET_MONEYFLOW_SOURCE_ID in errors_by_source
                    else "passed" if date_result["market_rows"]
                    else "partial"
                ),
                "row_count": date_result["market_rows"],
                "error_message": (
                    f"stock_connect_closed:{stock_connect['closure_reason']}"
                    if stock_connect_closed and not date_result["market_rows"]
                    else errors_by_source.get(MARKET_MONEYFLOW_SOURCE_ID)
                ),
            },
            CAPITAL_EVENT_SOURCE_ID: {
                "status": "failed" if CAPITAL_EVENT_SOURCE_ID in errors_by_source else "passed",
                "row_count": date_result["event_rows"],
                "error_message": errors_by_source.get(CAPITAL_EVENT_SOURCE_ID),
            },
        }
        date_result["status"] = "passed" if not date_result["errors"] and date_result["stock_rows"] else "partial"
        date_results.append(date_result)
    # Tushare's top_list can repeat the same stock/reason key in one response.
    # The database key is intentionally unique, so normalize the fetched
    # result to the same grain before reporting row counts.
    event_rows = list({
        (row["trade_date"], row["stock_code"], row["source_id"], row["reason"]): row
        for row in event_rows
    }.values())
    return {
        "start_date": dates[0],
        "end_date": dates[-1],
        "expected_date_count": len(dates),
        "date_results": date_results,
        "stock_rows": stock_rows,
        "market_rows": market_rows,
        "event_rows": event_rows,
        "status": "passed" if all(row["status"] == "passed" for row in date_results) else "partial",
        "writes_performed": False,
    }


def persist_capital_flow(result: dict[str, Any]) -> dict[str, Any]:
    if not result.get("date_results"):
        raise ValueError("capital flow result is required")
    init_db()
    conn = get_conn()
    fetched_at = _fetched_at()
    try:
        conn.executemany(
            """
            INSERT INTO stock_moneyflow_daily_v2
            (trade_date,stock_code,stock_name,buy_sm_vol,buy_sm_amount,buy_md_vol,buy_md_amount,
             buy_lg_vol,buy_lg_amount,buy_elg_vol,buy_elg_amount,net_mf_vol,net_mf_amount,
             amount_unit,source_id,fetched_at,data_version,quality_status,raw_hash,raw_json)
            VALUES (:trade_date,:stock_code,:stock_name,:buy_sm_vol,:buy_sm_amount,:buy_md_vol,:buy_md_amount,
             :buy_lg_vol,:buy_lg_amount,:buy_elg_vol,:buy_elg_amount,:net_mf_vol,:net_mf_amount,
             :amount_unit,:source_id,:fetched_at,:data_version,:quality_status,:raw_hash,:raw_json)
            ON CONFLICT(trade_date,stock_code,source_id) DO UPDATE SET
             stock_name=excluded.stock_name,buy_sm_vol=excluded.buy_sm_vol,buy_sm_amount=excluded.buy_sm_amount,
             buy_md_vol=excluded.buy_md_vol,buy_md_amount=excluded.buy_md_amount,buy_lg_vol=excluded.buy_lg_vol,
             buy_lg_amount=excluded.buy_lg_amount,buy_elg_vol=excluded.buy_elg_vol,buy_elg_amount=excluded.buy_elg_amount,
             net_mf_vol=excluded.net_mf_vol,net_mf_amount=excluded.net_mf_amount,amount_unit=excluded.amount_unit,
             fetched_at=excluded.fetched_at,data_version=excluded.data_version,quality_status=excluded.quality_status,
             raw_hash=excluded.raw_hash,raw_json=excluded.raw_json
            """,
            result.get("stock_rows") or [],
        )
        conn.executemany(
            """
            INSERT INTO market_moneyflow_daily_v2
            (trade_date,ggt_ss,ggt_sz,hgt,sgt,north_money,south_money,value_unit,source_id,fetched_at,data_version,quality_status,raw_hash,raw_json)
            VALUES (:trade_date,:ggt_ss,:ggt_sz,:hgt,:sgt,:north_money,:south_money,:value_unit,:source_id,:fetched_at,:data_version,:quality_status,:raw_hash,:raw_json)
            ON CONFLICT(trade_date,source_id) DO UPDATE SET
             ggt_ss=excluded.ggt_ss,ggt_sz=excluded.ggt_sz,hgt=excluded.hgt,sgt=excluded.sgt,
             north_money=excluded.north_money,south_money=excluded.south_money,value_unit=excluded.value_unit,
             fetched_at=excluded.fetched_at,data_version=excluded.data_version,quality_status=excluded.quality_status,
             raw_hash=excluded.raw_hash,raw_json=excluded.raw_json
            """,
            result.get("market_rows") or [],
        )
        conn.executemany(
            """
            INSERT INTO capital_event_v2
            (trade_date,stock_code,stock_name,close,pct_change,turnover_rate,amount,l_sell,l_buy,l_amount,net_amount,net_rate,amount_rate,float_values,reason,source_id,fetched_at,data_version,quality_status,raw_hash,raw_json)
            VALUES (:trade_date,:stock_code,:stock_name,:close,:pct_change,:turnover_rate,:amount,:l_sell,:l_buy,:l_amount,:net_amount,:net_rate,:amount_rate,:float_values,:reason,:source_id,:fetched_at,:data_version,:quality_status,:raw_hash,:raw_json)
            ON CONFLICT(trade_date,stock_code,source_id,reason) DO UPDATE SET
             stock_name=excluded.stock_name,close=excluded.close,pct_change=excluded.pct_change,turnover_rate=excluded.turnover_rate,
             amount=excluded.amount,l_sell=excluded.l_sell,l_buy=excluded.l_buy,l_amount=excluded.l_amount,net_amount=excluded.net_amount,
             net_rate=excluded.net_rate,amount_rate=excluded.amount_rate,float_values=excluded.float_values,fetched_at=excluded.fetched_at,
             data_version=excluded.data_version,quality_status=excluded.quality_status,raw_hash=excluded.raw_hash,raw_json=excluded.raw_json
            """,
            result.get("event_rows") or [],
        )
        coverage_rows = []
        for item in result.get("date_results") or []:
            for source_id, source_result in (item.get("source_results") or {}).items():
                status = str(source_result.get("status") or "partial")
                coverage_rows.append(
                    {
                        "trade_date": item["trade_date"],
                        "source_id": source_id,
                        "fetch_status": status,
                        "row_count": int(source_result.get("row_count") or 0),
                        "fetched_at": fetched_at,
                        "quality_status": "passed" if status == "passed" else status,
                        "error_message": source_result.get("error_message"),
                    }
                )
        conn.executemany(
            """
            INSERT INTO capital_flow_fact_coverage_v2
            (trade_date, source_id, fetch_status, row_count, fetched_at,
             quality_status, error_message)
            VALUES
            (:trade_date, :source_id, :fetch_status, :row_count, :fetched_at,
             :quality_status, :error_message)
            ON CONFLICT(trade_date, source_id) DO UPDATE SET
                fetch_status=excluded.fetch_status,
                row_count=excluded.row_count,
                fetched_at=excluded.fetched_at,
                quality_status=excluded.quality_status,
                error_message=excluded.error_message
            """,
            coverage_rows,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "stock_rows": len(result.get("stock_rows") or []),
        "market_rows": len(result.get("market_rows") or []),
        "event_rows": len(result.get("event_rows") or []),
        "date_count": len(result.get("date_results") or []),
        "coverage_row_count": len(coverage_rows),
        "status": result.get("status"),
        "writes_performed": True,
    }


def get_capital_flow_coverage(
    start_date: str,
    end_date: str,
    *,
    source_id: str | None = None,
) -> dict[str, Any]:
    """Return auditable date coverage for one or all capital-flow sources."""

    all_open_dates = get_open_trade_dates(start_date, end_date, market="CN_A_SHARE")
    source_ids = [source_id] if source_id else [
        STOCK_MONEYFLOW_SOURCE_ID,
        MARKET_MONEYFLOW_SOURCE_ID,
        CAPITAL_EVENT_SOURCE_ID,
    ]
    init_db()
    conn = get_conn()
    try:
        placeholders = ",".join("?" for _ in source_ids)
        rows = conn.execute(
            f"""
            SELECT trade_date, source_id, fetch_status, row_count, fetched_at,
                   quality_status, error_message
            FROM capital_flow_fact_coverage_v2
            WHERE trade_date>=? AND trade_date<=? AND source_id IN ({placeholders})
            ORDER BY source_id, trade_date
            """,
            [all_open_dates[0], all_open_dates[-1], *source_ids] if all_open_dates else [start_date, end_date, *source_ids],
        ).fetchall()
    finally:
        conn.close()
    by_source: dict[str, dict[str, Any]] = {}
    for item_source in source_ids:
        if item_source == MARKET_MONEYFLOW_SOURCE_ID:
            expected_dates, not_applicable_dates = get_stock_connect_applicable_dates(start_date, end_date)
        else:
            expected_dates, not_applicable_dates = all_open_dates, []
        source_rows = [dict(row) for row in rows if str(row["source_id"]) == item_source]
        indexed = {str(row["trade_date"]): row for row in source_rows}
        covered_dates = [
            trade_date for trade_date in expected_dates
            if indexed.get(trade_date, {}).get("fetch_status") in {"passed", "partial"}
        ]
        failed_dates = [
            trade_date for trade_date in expected_dates
            if indexed.get(trade_date, {}).get("fetch_status") == "failed"
        ]
        partial_dates = [
            trade_date for trade_date in expected_dates
            if indexed.get(trade_date, {}).get("fetch_status") == "partial"
        ]
        missing_dates = [trade_date for trade_date in expected_dates if trade_date not in indexed]
        by_source[item_source] = {
            "source_id": item_source,
            "expected_date_count": len(expected_dates),
            "calendar_expected_date_count": len(all_open_dates),
            "applicable_date_count": len(expected_dates),
            "not_applicable_date_count": len(not_applicable_dates),
            "not_applicable_dates": not_applicable_dates,
            "covered_date_count": len(covered_dates),
            "coverage_pct": round(len(covered_dates) / len(expected_dates) * 100, 2) if expected_dates else 0.0,
            "missing_dates": missing_dates,
            "failed_dates": failed_dates,
            "partial_dates": partial_dates,
            "status": "passed" if expected_dates and len(covered_dates) == len(expected_dates) and not failed_dates and not partial_dates else (
                "partial" if covered_dates else "blocked"
            ),
            "rows": [indexed[trade_date] for trade_date in expected_dates if trade_date in indexed],
        }
    statuses = [item["status"] for item in by_source.values()]
    return {
        "start_date": all_open_dates[0] if all_open_dates else str(start_date),
        "end_date": all_open_dates[-1] if all_open_dates else str(end_date),
        "expected_date_count": len(all_open_dates),
        "source_ids": source_ids,
        "calendar_date_count": len(all_open_dates),
        "status": "passed" if statuses and all(item == "passed" for item in statuses) else (
            "partial" if any(item in {"passed", "partial"} for item in statuses) else "blocked"
        ),
        "by_source": by_source,
    }


def get_market_moneyflow_quality() -> dict[str, Any]:
    """Return the market-moneyflow quality summary using Stock Connect dates."""

    init_db()
    conn = get_conn()
    try:
        summary = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   COUNT(DISTINCT source_id) AS source_count,
                   MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date,
                   MAX(fetched_at) AS latest_fetched_at
            FROM market_moneyflow_daily_v2
            """
        ).fetchone()
    finally:
        conn.close()
    item = dict(summary or {})
    calendar = get_trade_calendar_quality(market="CN_A_SHARE")
    start_date = item.get("min_trade_date") or calendar.get("min_trade_date")
    end_date = item.get("max_trade_date") or calendar.get("max_trade_date")
    coverage = (
        get_capital_flow_coverage(start_date, end_date, source_id=MARKET_MONEYFLOW_SOURCE_ID)
        if start_date and end_date
        else {"status": "blocked", "by_source": {MARKET_MONEYFLOW_SOURCE_ID: {}}}
    )
    source_coverage = (coverage.get("by_source") or {}).get(MARKET_MONEYFLOW_SOURCE_ID) or {}
    return {
        **item,
        "quality_status": coverage.get("status") or "blocked",
        "coverage_status": source_coverage.get("status") or "blocked",
        "coverage_pct": source_coverage.get("coverage_pct"),
        "expected_date_count": source_coverage.get("expected_date_count"),
        "covered_date_count": source_coverage.get("covered_date_count"),
        "missing_date_count": len(source_coverage.get("missing_dates") or []),
        "missing_dates": source_coverage.get("missing_dates") or [],
        "not_applicable_date_count": source_coverage.get("not_applicable_date_count") or 0,
        "not_applicable_dates": source_coverage.get("not_applicable_dates") or [],
        "date_scope_note": "按沪深港通适用日统计；A 股开市但港股/沪深港通关闭日不计入缺口。",
        "source_ids": [MARKET_MONEYFLOW_SOURCE_ID],
    }


__all__ = [
    "fetch_capital_flow",
    "get_capital_flow_coverage",
    "get_market_moneyflow_quality",
    "normalize_capital_event_record",
    "normalize_market_moneyflow_record",
    "normalize_stock_moneyflow_record",
    "persist_capital_flow",
]
