from __future__ import annotations

import copy
from datetime import date
import json
from pathlib import Path
import sqlite3
from threading import Lock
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
from app.platform_data.queries.watermarks import get_latest_open_trade_day, get_open_trade_days, get_trading_calendar


def get_tradable_universe(
    trade_day: str,
    *,
    exchange: str = "SSE",
    exclude_suspended: bool = True,
    exclude_st: bool = False,
    a_share_only: bool = True,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    date.fromisoformat(trade_day)
    conn = connect_ro(_resolve_store(store_path))
    try:
        cal = conn.execute(
            """
            SELECT is_open, confirmed FROM trade_calendar
            WHERE exchange=? AND trade_day=?
            ORDER BY publication_id DESC LIMIT 1
            """,
            (exchange.upper(), trade_day),
        ).fetchone()
        cal_open = bool(cal["is_open"]) if cal and cal["is_open"] is not None else None
        cal_confirmed = bool(cal["confirmed"]) if cal and cal["confirmed"] is not None else None

        # Latest instrument_identity rows
        inst_rows = conn.execute(
            """
            SELECT instrument_id, code6, market, name, listing_date, status, is_a_share
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                FROM instrument_identity
            ) WHERE rn = 1
            ORDER BY instrument_id
            """
        ).fetchall()

        # Active suspensions on trade_day (half-open [start_day, resume_day))
        susp_rows = conn.execute(
            """
            SELECT instrument_id, start_day, resume_day
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                ) AS rn
                FROM stock_suspend
                WHERE start_day <= ?
            ) WHERE rn = 1 AND (resume_day IS NULL OR resume_day > ?)
            """,
            (trade_day, trade_day),
        ).fetchall()
        suspended_ids = {r["instrument_id"] for r in susp_rows}

        # Active ST intervals on trade_day (half-open [start_day, end_day))
        st_rows = conn.execute(
            """
            SELECT instrument_id, start_day, end_day
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                ) AS rn
                FROM stock_st
                WHERE start_day <= ?
            ) WHERE rn = 1 AND (end_day IS NULL OR end_day > ?)
            """,
            (trade_day, trade_day),
        ).fetchall()
        st_ids = {r["instrument_id"] for r in st_rows}

        instruments: list[dict[str, Any]] = []
        suspended_filtered = 0
        st_filtered = 0
        for r in inst_rows:
            if a_share_only and not r["is_a_share"]:
                continue
            listing = r["listing_date"]
            if listing and listing > trade_day:
                continue
            iid = r["instrument_id"]
            is_susp = iid in suspended_ids
            is_st = iid in st_ids
            if exclude_suspended and is_susp:
                suspended_filtered += 1
                continue
            if exclude_st and is_st:
                st_filtered += 1
                continue
            instruments.append(
                {
                    "instrument_id": iid,
                    "code6": r["code6"],
                    "market": r["market"],
                    "name": r["name"],
                    "listing_date": listing,
                    "is_suspended": is_susp,
                    "is_st": is_st,
                }
            )
        return {
            "trade_day": trade_day,
            "exchange": exchange.upper(),
            "calendar_open": cal_open,
            "calendar_confirmed": cal_confirmed,
            "count": len(instruments),
            "suspended_count": len(suspended_ids),
            "suspended_filtered": suspended_filtered,
            "st_count": len(st_ids),
            "st_filtered": st_filtered,
            "instruments": instruments,
        }
    finally:
        conn.close()



def get_market_cross_section(
    trade_day: str,
    *,
    store_path: str | Path | None = None,
    include_valuation: bool = True,
    include_mainflow: bool = True,
) -> list[dict[str, Any]]:
    date.fromisoformat(trade_day)
    conn = connect_ro(_resolve_store(store_path))
    try:
        daily_rows = conn.execute(
            """
            SELECT instrument_id, trade_day, publication_id, open, high, low, close,
                   volume_shares, amount_yuan
            FROM stock_daily
            WHERE trade_day=?
            ORDER BY instrument_id ASC, publication_id DESC
            """,
            (trade_day,),
        ).fetchall()
        daily_map = _dedup_latest_by_first_col(daily_rows)

        limit_rows = conn.execute(
            """
            SELECT instrument_id, trading_state, close_limit_up, close_limit_down,
                   touched_up, touched_down, pct_chg, limit_up_time, board_start_time,
                   limit_up_streak, tag, sector
            FROM stock_limit_status
            WHERE trade_day=?
            ORDER BY instrument_id ASC, publication_id DESC
            """,
            (trade_day,),
        ).fetchall()
        limit_map = _dedup_latest_by_first_col(limit_rows)

        val_map: dict[str, dict[str, Any]] = {}
        if include_valuation:
            val_rows = conn.execute(
                """
                SELECT instrument_id, pe_ttm, pb, ps_ttm, market_cap,
                       circulating_market_cap, total_shares, circulating_shares
                FROM stock_valuation_daily
                WHERE trade_day=?
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                (trade_day,),
            ).fetchall()
            val_map = _dedup_latest_by_first_col(val_rows)

        mf_map: dict[str, dict[str, Any]] = {}
        if include_mainflow:
            mf_rows = conn.execute(
                """
                SELECT instrument_id, main_net_amount, main_net_ratio,
                       mega_net_amount, mega_net_ratio, large_net_amount, large_net_ratio
                FROM stock_mainflow_daily
                WHERE trade_day=?
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                (trade_day,),
            ).fetchall()
            mf_map = _dedup_latest_by_first_col(mf_rows)

        all_ids = sorted(daily_map.keys())
        result: list[dict[str, Any]] = []
        for iid in all_ids:
            row = dict(daily_map[iid])
            lim = limit_map.get(iid)
            if lim:
                for k, v in lim.items():
                    if k != "instrument_id":
                        row[k] = v
            if include_valuation:
                val = val_map.get(iid)
                if val:
                    for k, v in val.items():
                        if k != "instrument_id":
                            row[k] = v
            if include_mainflow:
                mf = mf_map.get(iid)
                if mf:
                    for k, v in mf.items():
                        if k != "instrument_id":
                            row[k] = v
            result.append(row)
        return result
    finally:
        conn.close()



_breadth_cache_lock = Lock()
_breadth_series_cache: dict[tuple[Any, ...], list[dict[str, Any]]] = {}


def _db_file_sig(db_path: Path) -> tuple[str, int, int, int, int]:
    """Cheap mtime+size signature covering main SQLite file and optional WAL file."""
    resolved = db_path.resolve()
    try:
        st = resolved.stat()
        m1, s1 = st.st_mtime_ns, st.st_size
    except OSError:
        m1, s1 = 0, 0
    wal = Path(f"{resolved}-wal")
    try:
        wst = wal.stat()
        m2, s2 = wst.st_mtime_ns, wst.st_size
    except OSError:
        m2, s2 = 0, 0
    return (str(resolved), m1, s1, m2, s2)


def get_market_breadth_series(
    end_date: str,
    *,
    lookback_days: int = 25,
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Compute real market breadth (up/down, real limit up/down, real broken board, yuan amount)
    directly from qdc_market.sqlite for up to ``lookback_days`` trading days <= ``end_date``.

    Returns rows sorted descending by ``trade_date``.
    """
    date.fromisoformat(end_date)
    limit = max(1, min(int(lookback_days), 500))
    resolved_store = _resolve_store(store_path)
    cache_key = (_db_file_sig(resolved_store), end_date, limit)
    with _breadth_cache_lock:
        cached = _breadth_series_cache.get(cache_key)
        if cached is not None:
            return copy.deepcopy(cached)
    conn = connect_ro(resolved_store)
    try:
        day_rows = conn.execute(
            """
            SELECT DISTINCT trade_day
            FROM stock_daily
            WHERE trade_day <= ?
            ORDER BY trade_day DESC
            LIMIT ?
            """,
            (end_date, limit),
        ).fetchall()
        days = [str(r[0]) for r in day_rows]
        if not days:
            return []
        min_day = days[-1]
        max_day = days[0]

        pub_row = conn.execute(
            "SELECT id, published_at FROM dataset_publication WHERE domain='stock_daily' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        lim_pub_row = conn.execute(
            "SELECT id, published_at FROM dataset_publication WHERE domain='limit_status' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        daily_pub_id = int(pub_row["id"]) if pub_row else None
        limit_pub_id = int(lim_pub_row["id"]) if lim_pub_row else None
        platform_updated_at = str(pub_row["published_at"]) if pub_row else None

        # Aggregate stock_daily latest revisions per (trade_day, instrument_id)
        daily_agg: dict[str, dict[str, Any]] = {}
        for r in conn.execute(
            """
            WITH latest AS (
                SELECT trade_day, instrument_id, amount_yuan,
                       ROW_NUMBER() OVER (PARTITION BY trade_day, instrument_id ORDER BY publication_id DESC) AS rn
                FROM stock_daily
                WHERE trade_day BETWEEN ? AND ?
            )
            SELECT trade_day,
                   COUNT(*) AS total_stock_count,
                   SUM(CASE WHEN amount_yuan IS NOT NULL THEN amount_yuan ELSE 0.0 END) AS amount_sum,
                   SUM(CASE WHEN amount_yuan IS NULL THEN 1 ELSE 0 END) AS missing_amount_count
            FROM latest
            WHERE rn = 1
            GROUP BY trade_day
            """,
            (min_day, max_day),
        ).fetchall():
            daily_agg[str(r["trade_day"])] = dict(r)

        # Aggregate stock_limit_status latest revisions per (trade_day, instrument_id)
        limit_agg: dict[str, dict[str, Any]] = {}
        for r in conn.execute(
            """
            WITH latest AS (
                SELECT trade_day, instrument_id, pct_chg, close_limit_up, close_limit_down,
                       touched_up, touched_down,
                       ROW_NUMBER() OVER (PARTITION BY trade_day, instrument_id ORDER BY publication_id DESC) AS rn
                FROM stock_limit_status
                WHERE trade_day BETWEEN ? AND ?
            )
            SELECT trade_day,
                   COUNT(*) AS limit_row_count,
                   SUM(CASE WHEN pct_chg > 0 THEN 1 ELSE 0 END) AS up_count,
                   SUM(CASE WHEN pct_chg < 0 THEN 1 ELSE 0 END) AS down_count,
                   SUM(CASE WHEN pct_chg = 0 THEN 1 ELSE 0 END) AS flat_count,
                   SUM(CASE WHEN pct_chg IS NULL THEN 1 ELSE 0 END) AS missing_pct_count,
                   SUM(CASE WHEN close_limit_up = 1 THEN 1 ELSE 0 END) AS limit_up_count,
                   SUM(CASE WHEN close_limit_down = 1 THEN 1 ELSE 0 END) AS limit_down_count,
                   SUM(CASE WHEN touched_up = 1 AND COALESCE(close_limit_up, 0) = 0 THEN 1 ELSE 0 END) AS broken_board_count
            FROM latest
            WHERE rn = 1
            GROUP BY trade_day
            """,
            (min_day, max_day),
        ).fetchall():
            limit_agg[str(r["trade_day"])] = dict(r)

        result: list[dict[str, Any]] = []
        for day in days:
            d = daily_agg.get(day)
            if not d:
                continue
            lim = limit_agg.get(day)
            total_stocks = int(d["total_stock_count"] or 0)
            missing_amount = int(d["missing_amount_count"] or 0)
            has_amount = total_stocks > 0 and missing_amount < total_stocks
            amount_val = round(float(d["amount_sum"]), 2) if has_amount else None

            if lim is not None:
                up_count = int(lim["up_count"] or 0)
                down_count = int(lim["down_count"] or 0)
                flat_count = int(lim["flat_count"] or 0)
                limit_up = int(lim["limit_up_count"] or 0)
                limit_down = int(lim["limit_down_count"] or 0)
                broken_board = int(lim["broken_board_count"] or 0)
                missing_pct = int(lim["missing_pct_count"] or 0)
            else:
                up_count = down_count = flat_count = limit_up = limit_down = broken_board = None
                missing_pct = total_stocks

            quality_status = (
                "passed"
                if (lim is not None and missing_amount == 0 and missing_pct == 0)
                else "partial"
            )
            result.append(
                {
                    "trade_date": day,
                    "amount": amount_val,
                    "amount_unit": "CNY",
                    "up_count": up_count,
                    "down_count": down_count,
                    "flat_count": flat_count,
                    "limit_up_count": limit_up,
                    "limit_down_count": limit_down,
                    "broken_board_count": broken_board,
                    "total_stock_count": total_stocks,
                    "source_id": "qdc/qdc_market.sqlite",
                    "fetched_at": platform_updated_at,
                    "quality_status": quality_status,
                    "derivation": {
                        "formula_version": "market_breadth_qdc_v1",
                        "source": "qdc_market.sqlite",
                        "daily_publication_id": daily_pub_id,
                        "limit_publication_id": limit_pub_id,
                        "platform_updated_at": platform_updated_at,
                        "up_count": "stock_limit_status.pct_chg > 0",
                        "down_count": "stock_limit_status.pct_chg < 0",
                        "limit_up_count": "stock_limit_status.close_limit_up = 1",
                        "limit_down_count": "stock_limit_status.close_limit_down = 1",
                        "broken_board_count": "stock_limit_status.touched_up = 1 AND close_limit_up = 0",
                        "amount": "sum(stock_daily.amount_yuan) in CNY (verified 15/15 yuan)",
                        "missing_amount_count": missing_amount,
                        "missing_pct_count": missing_pct,
                    },
                }
            )
        with _breadth_cache_lock:
            if len(_breadth_series_cache) > 64:
                _breadth_series_cache.clear()
            _breadth_series_cache[cache_key] = result
        return copy.deepcopy(result)
    finally:
        conn.close()



def get_index_daily(
    index_code: str,
    start: str,
    end: str,
    *,
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> list[dict[str, Any]]:
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end:
        raise ValueError("start must be <= end")
    conn = connect_ro(_resolve_store(store_path))
    try:
        pub_cap = _latest_pub_id(conn, "index_daily", publication_id)
        if pub_cap is None:
            return []
        rows = conn.execute(
            """
            SELECT index_code, trade_day, publication_id, open, high, low, close, volume, amount
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY index_code, trade_day ORDER BY publication_id DESC
                ) AS rn
                FROM index_daily
                WHERE index_code=? AND trade_day BETWEEN ? AND ? AND publication_id<=?
            ) WHERE rn = 1
            ORDER BY trade_day ASC
            """,
            (index_code.strip().upper(), start, end, pub_cap),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

