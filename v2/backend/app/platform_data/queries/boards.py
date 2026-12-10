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


def get_board_observations(
    trade_day: str,
    *,
    system: str = "eastmoney",
    board_code: str | None = None,
    include_members: bool = False,
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    date.fromisoformat(trade_day)
    conn = connect_ro(_resolve_store(store_path))
    try:
        params_dir: list[Any] = [system, trade_day]
        board_filter = ""
        if board_code:
            board_filter = " AND board_code=?"
            params_dir.append(board_code.strip().upper())

        dir_rows = conn.execute(
            f"""
            SELECT board_code, name, classification, directory_pct, publication_id
            FROM board_directory
            WHERE system=? AND trade_day=? {board_filter}
            ORDER BY board_code ASC, publication_id DESC
            """,
            params_dir,
        ).fetchall()
        dir_map = _dedup_latest_by_first_col(dir_rows)

        daily_rows = conn.execute(
            f"""
            SELECT board_code, open, high, low, close, price_pct, volume, amount, publication_id
            FROM board_daily
            WHERE system=? AND trade_day=? {board_filter}
            ORDER BY board_code ASC, publication_id DESC
            """,
            params_dir,
        ).fetchall()
        daily_map = _dedup_latest_by_first_col(daily_rows)

        mset_rows = conn.execute(
            f"""
            SELECT board_code, member_set_hash, observed_member_count, expected_member_count, publication_id
            FROM board_member_set
            WHERE system=? AND trade_day=? {board_filter}
            ORDER BY board_code ASC, publication_id DESC
            """,
            params_dir,
        ).fetchall()
        mset_map = _dedup_latest_by_first_col(mset_rows)

        recent_days = [
            str(r[0])
            for r in conn.execute(
                "SELECT DISTINCT trade_day FROM board_daily WHERE system=? AND trade_day<=? ORDER BY trade_day DESC LIMIT 5",
                (system, trade_day),
            ).fetchall()
        ]
        spark_map: dict[str, list[float]] = {}
        if recent_days:
            placeholders = ",".join("?" for _ in recent_days)
            spark_params: list[Any] = [system, *recent_days]
            if board_code:
                spark_params.append(board_code.strip().upper())
            spark_rows = conn.execute(
                f"""
                SELECT board_code, trade_day, close, publication_id
                FROM board_daily
                WHERE system=? AND trade_day IN ({placeholders}) {board_filter}
                ORDER BY board_code ASC, trade_day ASC, publication_id DESC
                """,
                spark_params,
            ).fetchall()
            seen_pair: set[tuple[str, str]] = set()
            for r in spark_rows:
                bcode = str(r["board_code"])
                tday = str(r["trade_day"])
                if (bcode, tday) in seen_pair:
                    continue
                seen_pair.add((bcode, tday))
                if r["close"] is not None:
                    spark_map.setdefault(bcode, []).append(float(r["close"]))

        all_codes = sorted(set(dir_map) | set(daily_map) | set(mset_map))
        result: list[dict[str, Any]] = []
        for code in all_codes:
            drow = dir_map.get(code)
            prow = daily_map.get(code)
            mrow = mset_map.get(code)
            entry: dict[str, Any] = {
                "system": system,
                "board_code": code,
                "trade_day": trade_day,
                "name": drow["name"] if drow else None,
                "classification": drow["classification"] if drow else None,
                "directory_pct": drow["directory_pct"] if drow else None,
                "open": prow["open"] if prow else None,
                "high": prow["high"] if prow else None,
                "low": prow["low"] if prow else None,
                "close": prow["close"] if prow else None,
                "price_pct": prow["price_pct"] if prow else None,
                "volume": prow["volume"] if prow else None,
                "amount": prow["amount"] if prow else None,
                "recent_5d_closes": spark_map.get(code, []),
                "observed_member_count": mrow["observed_member_count"] if mrow else None,
                "expected_member_count": mrow["expected_member_count"] if mrow else None,
                "member_status": "observed_incomplete" if mrow else "unknown",
            }
            if include_members:
                if mrow:
                    members = [
                        r[0]
                        for r in conn.execute(
                            "SELECT member_code FROM board_member WHERE member_set_hash=? ORDER BY member_code",
                            (mrow["member_set_hash"],),
                        ).fetchall()
                    ]
                    entry["members"] = members
                else:
                    entry["members"] = []
            result.append(entry)
        return result
    finally:
        conn.close()



def get_board_date_range(
    *,
    system: str = "eastmoney",
    store_path: str | Path | None = None,
) -> tuple[str | None, str | None]:
    conn = connect_ro(_resolve_store(store_path))
    try:
        row = conn.execute(
            "SELECT MIN(trade_day), MAX(trade_day) FROM board_daily WHERE system=?",
            (system,),
        ).fetchone()
        if not row or not row[0]:
            return None, None
        return str(row[0]), str(row[1])
    finally:
        conn.close()



def get_board_daily_history(
    board_code: str,
    end_date: str,
    *,
    lookback_days: int = 25,
    system: str = "eastmoney",
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    date.fromisoformat(end_date)
    limit = max(1, min(int(lookback_days), 500))
    conn = connect_ro(_resolve_store(store_path))
    try:
        rows = conn.execute(
            """
            SELECT system, board_code, trade_day, open, high, low, close, price_pct, volume, amount, publication_id
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY system, board_code, trade_day ORDER BY publication_id DESC) AS rn
                FROM board_daily
                WHERE system=? AND board_code=? AND trade_day<=?
            ) WHERE rn = 1
            ORDER BY trade_day DESC
            LIMIT ?
            """,
            (system, board_code.strip().upper(), end_date, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]
    finally:
        conn.close()



def get_board_member_observations(
    trade_day: str,
    board_code: str,
    *,
    system: str = "eastmoney",
    store_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return one board's day observation joined with its observed members' stock_daily + mainflow."""
    date.fromisoformat(trade_day)
    boards = get_board_observations(
        trade_day,
        system=system,
        board_code=board_code,
        include_members=True,
        store_path=store_path,
    )
    if not boards:
        return None
    board = boards[0]
    members = list(board.get("members") or [])
    conn = connect_ro(_resolve_store(store_path))
    try:
        daily_by_id: dict[str, dict[str, Any]] = {}
        limit_by_id: dict[str, dict[str, Any]] = {}
        mf_by_id: dict[str, dict[str, Any]] = {}
        name_by_id: dict[str, str | None] = {}
        for offset in range(0, len(members), 400):
            batch = members[offset : offset + 400]
            if not batch:
                continue
            placeholders = ",".join("?" for _ in batch)
            for r in conn.execute(
                f"""
                SELECT instrument_id, open, high, low, close, volume_shares, amount_yuan, publication_id
                FROM stock_daily
                WHERE trade_day=? AND instrument_id IN ({placeholders})
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                [trade_day, *batch],
            ).fetchall():
                iid = str(r["instrument_id"])
                if iid not in daily_by_id:
                    daily_by_id[iid] = dict(r)
            for r in conn.execute(
                f"""
                SELECT instrument_id, pct_chg, trading_state, close_limit_up, close_limit_down, publication_id
                FROM stock_limit_status
                WHERE trade_day=? AND instrument_id IN ({placeholders})
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                [trade_day, *batch],
            ).fetchall():
                iid = str(r["instrument_id"])
                if iid not in limit_by_id:
                    limit_by_id[iid] = dict(r)
            for r in conn.execute(
                f"""
                SELECT instrument_id, main_net_amount, main_net_ratio, mega_net_amount, large_net_amount, publication_id
                FROM stock_mainflow_daily
                WHERE trade_day=? AND instrument_id IN ({placeholders})
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                [trade_day, *batch],
            ).fetchall():
                iid = str(r["instrument_id"])
                if iid not in mf_by_id:
                    mf_by_id[iid] = dict(r)
            for r in conn.execute(
                f"""
                SELECT instrument_id, name, publication_id
                FROM instrument_identity
                WHERE instrument_id IN ({placeholders})
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                batch,
            ).fetchall():
                iid = str(r["instrument_id"])
                if iid not in name_by_id:
                    name_by_id[iid] = r["name"]
    finally:
        conn.close()

    member_observations: list[dict[str, Any]] = []
    matched = 0
    mainflow_matched = 0
    mainflow_sum = 0.0
    for symbol in members:
        d = daily_by_id.get(symbol)
        lim = limit_by_id.get(symbol)
        mf = mf_by_id.get(symbol)
        if d is not None:
            matched += 1
        if mf is not None and mf.get("main_net_amount") is not None:
            mainflow_matched += 1
            mainflow_sum += float(mf["main_net_amount"])
        missing_fields = (
            ["daily_record"]
            if d is None
            else [
                field
                for field, col in (
                    ("open", "open"),
                    ("high", "high"),
                    ("low", "low"),
                    ("close", "close"),
                    ("volume", "volume_shares"),
                    ("amount", "amount_yuan"),
                )
                if d.get(col) is None
            ]
        )
        member_observations.append(
            {
                "symbol": symbol,
                "name": name_by_id.get(symbol),
                "trade_date": trade_day,
                "status": "observed" if d is not None else "unmatched",
                "missing_fields": missing_fields,
                "daily": (
                    {
                        "open": d.get("open"),
                        "high": d.get("high"),
                        "low": d.get("low"),
                        "close": d.get("close"),
                        "volume": d.get("volume_shares"),
                        "amount": d.get("amount_yuan"),
                        "pct_chg": lim.get("pct_chg") if lim else None,
                    }
                    if d is not None
                    else None
                ),
                "mainflow": (
                    {
                        "main_net_amount": mf.get("main_net_amount"),
                        "main_net_ratio": mf.get("main_net_ratio"),
                        "mega_net_amount": mf.get("mega_net_amount"),
                        "large_net_amount": mf.get("large_net_amount"),
                    }
                    if mf is not None
                    else None
                ),
            }
        )
    board["matched_member_count"] = matched
    board["unmatched_member_count"] = len(members) - matched
    board["mainflow_observed_count"] = mainflow_matched
    board["mainflow_net_amount_sum"] = round(mainflow_sum, 2) if mainflow_matched > 0 else None
    board["member_observations"] = member_observations
    return board

