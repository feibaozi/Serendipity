from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sqlite3
from typing import Any

from app.platform_data.market_store import DOMAINS, connect_ro
from app.platform_data.queries.common import (
    DOMAIN_LABELS,
    _dedup_latest_by_first_col,
    _effective_factors_for_instrument,
    _latest_pub_id,
    _lookup_factor,
    _resolve_instrument_conn,
    _resolve_store,
    normalize_qdc_index_code,
    resolve_instrument,
    search_instruments,
)


def get_financial_current(
    symbol: str,
    *,
    report_period: str | None = None,
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> list[dict[str, Any]]:
    if report_period:
        date.fromisoformat(report_period)
    conn = connect_ro(_resolve_store(store_path))
    try:
        try:
            inst = _resolve_instrument_conn(conn, symbol)
            instrument_id = inst["instrument_id"]
        except ValueError:
            instrument_id = symbol.strip().upper()

        pub_cap = _latest_pub_id(conn, "financial_current", publication_id)
        if pub_cap is None:
            return []

        where = ["instrument_id=?", "publication_id<=?"]
        params: list[Any] = [instrument_id, pub_cap]
        if report_period:
            where.append("report_period=?")
            params.append(report_period)
        rows = conn.execute(
            f"""
            SELECT instrument_id, report_period, publication_id, report_type, notice_date,
                   update_date, currency, listed_at_report_date, sales_gross_margin_pct,
                   sales_net_margin_pct, debt_to_assets_pct, total_operating_revenue_yoy_pct,
                   parent_netprofit_yoy_pct, weighted_roe_pct
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, report_period ORDER BY publication_id DESC
                ) AS rn
                FROM stock_financial_current
                WHERE {' AND '.join(where)}
            ) WHERE rn = 1
            ORDER BY report_period ASC
            """,
            params,
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["time_mode"] = "current_revision"
            out.append(item)
        return out
    finally:
        conn.close()



def get_overseas_daily(
    *,
    category: str | None = None,
    symbol: str | None = None,
    start: str | None = None,
    end: str | None = None,
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> list[dict[str, Any]]:
    if start:
        date.fromisoformat(start)
    if end:
        date.fromisoformat(end)
    conn = connect_ro(_resolve_store(store_path))
    try:
        pub_cap = _latest_pub_id(conn, "overseas_macro", publication_id)
        if pub_cap is None:
            return []
        where = ["publication_id<=?"]
        params: list[Any] = [pub_cap]
        if category:
            where.append("category=?")
            params.append(category)
        if symbol:
            where.append("symbol=?")
            params.append(symbol)
        if start:
            where.append("trade_day>=?")
            params.append(start)
        if end:
            where.append("trade_day<=?")
            params.append(end)
        rows = conn.execute(
            f"""
            SELECT category, symbol, trade_day, publication_id, name, close, value, unit
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY category, symbol, trade_day ORDER BY publication_id DESC
                ) AS rn
                FROM overseas_market_daily
                WHERE {' AND '.join(where)}
            ) WHERE rn = 1
            ORDER BY category, symbol, trade_day ASC
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

