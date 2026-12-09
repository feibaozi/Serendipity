"""Persisted benchmark facts and strict coverage checks for V2 backtests."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from typing import Any

from app.data_sources.tushare_quant import query_quant_df, quant_records
from app.data_sources.tushare_relay_client import TushareRelayError
from app.db.connection import get_conn, get_market_db_path, init_db


STRICT_QUALITY_STATUSES = ("verified", "passed")
DEFAULT_BENCHMARK_CODE = "000300.XSHG"
DEFAULT_BENCHMARK_NAME = "CSI 300"


def default_benchmark_code() -> str:
    return "000300.XSHG" if get_market_db_path(configured_only=True) is not None else "000300.SH"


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
    if len(raw) >= 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", raw):
        return raw[:10]
    raise ValueError(f"Invalid trade_date: {value!r}")


def normalize_benchmark_code(value: Any) -> str:
    raw = str(value or "").strip().upper()
    if re.fullmatch(r"\d{6}\.(XSHG|XSHE|SH|SZ|CSI)", raw):
        return raw
    match = re.search(r"(\d{6})", raw)
    if not match:
        raise ValueError(f"Invalid benchmark_code: {value!r}")
    code = match.group(1)
    if code.startswith("399"):
        return f"{code}.XSHE" if get_market_db_path(configured_only=True) is not None else f"{code}.SZ"
    return f"{code}.XSHG" if get_market_db_path(configured_only=True) is not None else f"{code}.SH"


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _raw_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fetched_at(value: str | None) -> str:
    return value or datetime.now(timezone.utc).isoformat()


def normalize_benchmark_record(
    record: dict[str, Any],
    *,
    benchmark_code: str | None = None,
    source_id: str,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("benchmark daily record must be an object")
    normalized_code = normalize_benchmark_code(
        benchmark_code or _pick(record, "benchmark_code", "ts_code", "index_code", "symbol", "code")
    )
    trade_date = _normalize_date(_pick(record, "trade_date", "date", "日期"))
    normalized: dict[str, Any] = {
        "benchmark_code": normalized_code,
        "trade_date": trade_date,
        "open": _as_float(_pick(record, "open", "开盘")),
        "high": _as_float(_pick(record, "high", "最高")),
        "low": _as_float(_pick(record, "low", "最低")),
        "close": _as_float(_pick(record, "close", "收盘")),
        "pre_close": _as_float(_pick(record, "pre_close", "昨收", "昨收盘")),
        "pct_change": _as_float(_pick(record, "pct_change", "pct_chg", "涨跌幅", "涨幅")),
        "volume": _as_float(_pick(record, "volume", "vol", "成交量")),
        "amount": _as_float(_pick(record, "amount", "成交额")),
        "source_id": source_id,
        "fetched_at": _fetched_at(fetched_at),
        "data_version": data_version,
        "quality_status": quality_status,
        "raw_hash": _raw_hash(record),
    }
    return normalized


def upsert_benchmark_daily_records(
    records: list[dict[str, Any]],
    *,
    benchmark_code: str | None = None,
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
                normalize_benchmark_record(
                    record,
                    benchmark_code=benchmark_code,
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
            INSERT INTO benchmark_daily_v2
            (benchmark_code, trade_date, open, high, low, close, pre_close,
             pct_change, volume, amount, source_id, fetched_at, data_version,
             quality_status, raw_hash)
            VALUES
            (:benchmark_code, :trade_date, :open, :high, :low, :close, :pre_close,
             :pct_change, :volume, :amount, :source_id, :fetched_at, :data_version,
             :quality_status, :raw_hash)
            ON CONFLICT(benchmark_code, trade_date, source_id) DO UPDATE SET
                open=excluded.open,
                high=excluded.high,
                low=excluded.low,
                close=excluded.close,
                pre_close=excluded.pre_close,
                pct_change=excluded.pct_change,
                volume=excluded.volume,
                amount=excluded.amount,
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

    dates = [row["trade_date"] for row in normalized]
    codes = sorted({row["benchmark_code"] for row in normalized})
    return {
        "source_id": source_id,
        "benchmark_codes": codes,
        "received_count": len(records or []),
        "written_count": len(normalized),
        "skipped_count": len(skipped),
        "skipped": skipped,
        "min_trade_date": min(dates) if dates else None,
        "max_trade_date": max(dates) if dates else None,
    }


def list_benchmark_daily_records(
    benchmark_code: str,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    normalized_code = normalize_benchmark_code(benchmark_code)
    if get_market_db_path(configured_only=True) is not None:
        from app.platform_data.query_facade import (
            get_index_daily,
            get_latest_market_trade_day,
            normalize_qdc_index_code,
        )

        qdc_code = normalize_qdc_index_code(normalized_code)
        start_s = _normalize_date(start_date) if start_date else "2000-01-01"
        end_s = _normalize_date(end_date) if end_date else (get_latest_market_trade_day() or "2099-12-31")
        rows = get_index_daily(qdc_code, start_s, end_s)
        formatted = []
        prev_close: float | None = None
        for r in rows:
            c = float(r["close"]) if r.get("close") is not None else None
            pct = round((c - prev_close) / prev_close * 100.0, 4) if (c is not None and prev_close and prev_close > 0) else None
            formatted.append(
                {
                    "benchmark_code": qdc_code,
                    "trade_date": str(r["trade_day"]),
                    "open": r.get("open"),
                    "high": r.get("high"),
                    "low": r.get("low"),
                    "close": c,
                    "pre_close": prev_close,
                    "pct_change": pct,
                    "volume": r.get("volume"),
                    "amount": r.get("amount"),
                    "source_id": "qdc/qdc_market.sqlite",
                    "quality_status": "passed",
                    "publication_id": r.get("publication_id"),
                }
            )
            if c is not None:
                prev_close = c
        return list(reversed(formatted))[: max(1, min(int(limit), 10000))]
    clauses = ["benchmark_code=?"]
    params: list[Any] = [normalized_code]
    if start_date:
        clauses.append("trade_date>=?")
        params.append(_normalize_date(start_date))
    if end_date:
        clauses.append("trade_date<=?")
        params.append(_normalize_date(end_date))
    params.append(max(1, min(int(limit), 10000)))
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM benchmark_daily_v2 WHERE {' AND '.join(clauses)} "
            "ORDER BY trade_date DESC, source_id LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_benchmark_coverage(
    benchmark_code: str = DEFAULT_BENCHMARK_CODE,
    *,
    start_date: str,
    end_date: str,
    calendar_market: str = "CN_A_SHARE",
) -> dict[str, Any]:
    normalized_code = normalize_benchmark_code(benchmark_code)
    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    if end < start:
        raise ValueError("end_date must be on or after start_date")
    if get_market_db_path(configured_only=True) is not None:
        from app.platform_data.query_facade import (
            get_index_daily,
            get_open_trade_days,
            normalize_qdc_index_code,
        )

        qdc_code = normalize_qdc_index_code(normalized_code)
        expected_dates = get_open_trade_days(start, end)
        rows = get_index_daily(qdc_code, start, end)
        strict_dates = {str(r["trade_day"]) for r in rows if r.get("close") is not None}
        missing_dates = [td for td in expected_dates if td not in strict_dates]
        expected_count = len(expected_dates)
        observed_count = expected_count - len(missing_dates)
        status = "ready" if expected_count > 0 and not missing_dates else "blocked"
        return {
            "benchmark_code": qdc_code,
            "benchmark_name": DEFAULT_BENCHMARK_NAME if qdc_code == "000300.XSHG" else qdc_code,
            "calendar_market": calendar_market,
            "start_date": start,
            "end_date": end,
            "expected_date_count": expected_count,
            "observed_date_count": observed_count,
            "raw_observation_count": len(rows),
            "missing_date_count": len(missing_dates),
            "missing_dates": missing_dates,
            "coverage_pct": round(observed_count / expected_count * 100.0, 4) if expected_count else None,
            "strict_quality_statuses": list(STRICT_QUALITY_STATUSES),
            "source_ids": ["qdc/qdc_market.sqlite"] if rows else [],
            "first_observed_date": min(strict_dates) if strict_dates else None,
            "last_observed_date": max(strict_dates) if strict_dates else None,
            "status": status,
            "strict_ready": status == "ready",
            "reason": None if status == "ready" else ("calendar_has_no_open_dates" if not expected_dates else "benchmark_coverage_incomplete"),
        }
    init_db()
    conn = get_conn()
    try:
        expected_rows = conn.execute(
            "SELECT DISTINCT trade_date FROM trade_calendar_v2 "
            "WHERE market=? AND is_open=1 AND trade_date>=? AND trade_date<=? ORDER BY trade_date",
            (calendar_market, start, end),
        ).fetchall()
        expected_dates = [str(row["trade_date"]) for row in expected_rows]
        chosen_rows = conn.execute(
            """
            WITH ranked AS (
                SELECT benchmark_code, trade_date, close, source_id, fetched_at,
                       quality_status,
                       ROW_NUMBER() OVER (
                           PARTITION BY benchmark_code, trade_date
                           ORDER BY CASE LOWER(COALESCE(quality_status, 'unknown'))
                               WHEN 'verified' THEN 0
                               WHEN 'passed' THEN 1
                               WHEN 'ok' THEN 2
                               WHEN 'warning' THEN 3
                               WHEN 'degraded' THEN 4 ELSE 5 END,
                               fetched_at DESC, source_id ASC
                       ) AS row_rank
                FROM benchmark_daily_v2
                WHERE benchmark_code=? AND trade_date>=? AND trade_date<=?
            )
            SELECT benchmark_code, trade_date, close, source_id, fetched_at, quality_status
            FROM ranked WHERE row_rank=1
            ORDER BY trade_date
            """,
            (normalized_code, start, end),
        ).fetchall()
    finally:
        conn.close()

    selected = [dict(row) for row in chosen_rows]
    strict_dates = {
        str(row["trade_date"])
        for row in selected
        if row.get("close") is not None and str(row.get("quality_status", "")).lower() in STRICT_QUALITY_STATUSES
    }
    missing_dates = [trade_date for trade_date in expected_dates if trade_date not in strict_dates]
    expected_count = len(expected_dates)
    observed_count = expected_count - len(missing_dates)
    status = "ready" if expected_count > 0 and not missing_dates else "blocked"
    if not expected_dates:
        status = "blocked"
    source_ids = sorted({str(row.get("source_id") or "") for row in selected if row.get("source_id")})
    return {
        "benchmark_code": normalized_code,
        "benchmark_name": DEFAULT_BENCHMARK_NAME if normalized_code == DEFAULT_BENCHMARK_CODE else normalized_code,
        "calendar_market": calendar_market,
        "start_date": start,
        "end_date": end,
        "expected_date_count": expected_count,
        "observed_date_count": observed_count,
        "raw_observation_count": len(selected),
        "missing_date_count": len(missing_dates),
        "missing_dates": missing_dates,
        "coverage_pct": round(observed_count / expected_count * 100.0, 4) if expected_count else None,
        "strict_quality_statuses": list(STRICT_QUALITY_STATUSES),
        "source_ids": source_ids,
        "first_observed_date": min(strict_dates) if strict_dates else None,
        "last_observed_date": max(strict_dates) if strict_dates else None,
        "status": status,
        "strict_ready": status == "ready",
        "reason": None if status == "ready" else ("calendar_has_no_open_dates" if not expected_dates else "benchmark_coverage_incomplete"),
    }


def refresh_benchmark_daily(
    benchmark_code: str = DEFAULT_BENCHMARK_CODE,
    *,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    normalized_code = normalize_benchmark_code(benchmark_code)
    start, end = _normalize_date(start_date), _normalize_date(end_date)
    if start > end:
        raise ValueError("start_date must not exceed end_date")
    source_id = "tushare_relay/index_daily"
    try:
        frame = query_quant_df(
            'index_daily', params={'ts_code': normalized_code, 'start_date': start.replace('-', ''),
                                   'end_date': end.replace('-', '')},
            fields='ts_code,trade_date,open,high,low,close,pre_close,pct_chg,vol,amount',
            identity_fields=('ts_code', 'trade_date'),
        )
        records = quant_records(frame)
        source_id = frame.attrs.get('source_id', source_id)
        if not records:
            raise ValueError("Benchmark source returned no data")
        for row in records:
            close = _as_float(row.get('close'))
            change = _as_float(row.get('pct_chg'))
            if (row.get('ts_code') != normalized_code
                    or not start <= _normalize_date(row.get('trade_date')) <= end
                    or close is None or not math.isfinite(close) or close <= 0
                    or change is None or not math.isfinite(change)):
                raise ValueError("Benchmark response has wrong identity/date or invalid price")
        source = {'source_id': source_id, **frame.attrs}
    except (TushareRelayError, ValueError) as exc:
        return {
            "ok": False,
            "benchmark_code": normalized_code,
            "source": {'source_id': source_id},
            "error": str(exc),
        }
    write_result = upsert_benchmark_daily_records(
        records,
        benchmark_code=normalized_code,
        source_id=source_id,
        quality_status="passed",
        data_version=frame.attrs.get('transport', 'market_quant_v1'),
    )
    return {
        "ok": True,
        "benchmark_code": normalized_code,
        "source": source,
        "write": write_result,
        "error": None,
    }
