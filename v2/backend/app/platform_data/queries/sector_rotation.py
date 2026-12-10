from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from app.platform_data.market_store import connect_ro
from app.platform_data.queries.common import _dedup_latest_by_first_col, _resolve_store

OBSERVATION_SCOPE_NOTE = (
    "仅基于 QDC 已观测东财板块成分统计，历史完整成分分母未知（expected_member_count=NULL），"
    "member_ranking_ready=False，缺失字段保持 null 不补零。"
)

BENCHMARK_INDEX_CODE = "000300.XSHG"


def _pub_key(value: Any) -> tuple[int, int, str]:
    if value is None:
        return (0, 0, "")
    if isinstance(value, int):
        return (2, value, "")
    text = str(value)
    if text.isdigit():
        return (2, int(text), "")
    return (1, 0, text)


def _round_or_none(value: float | None, digits: int = 2) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def _pct_return(current_close: float | None, base_close: float | None) -> float | None:
    if current_close is None or base_close is None or base_close <= 0:
        return None
    return round(((float(current_close) / float(base_close)) - 1.0) * 100.0, 2)


def _excess(board_ret: float | None, bench_ret: float | None) -> float | None:
    if board_ret is None or bench_ret is None:
        return None
    return round(float(board_ret) - float(bench_ret), 2)


def _matches_sector_type(classification: str | None, sector_type: str) -> bool:
    if sector_type == "all":
        return True
    cls = (classification or "").strip().lower()
    if sector_type == "industry":
        return "industry" in cls or "行业" in cls
    if sector_type == "concept":
        return "concept" in cls or "概念" in cls
    return True


def get_qdc_sector_rotation(
    *,
    trade_date: str | None = None,
    sector_type: str = "all",
    limit: int = 100,
    sort_by: str = "ret_1d",
    system: str = "eastmoney",
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only QDC Eastmoney sector rotation & capital flow radar (0 external requests)."""
    if sector_type not in {"all", "industry", "concept"}:
        raise ValueError(f"Unsupported sector_type: {sector_type}")
    limit = max(1, min(int(limit), 1500))
    if trade_date:
        date.fromisoformat(trade_date)

    conn = connect_ro(_resolve_store(store_path))
    try:
        if trade_date:
            target_day = trade_date
        else:
            row = conn.execute(
                "SELECT MAX(trade_day) FROM board_daily WHERE system=?",
                (system,),
            ).fetchone()
            target_day = str(row[0]) if row and row[0] else None

        if not target_day:
            return {
                "trade_date": trade_date,
                "system": system,
                "sector_type": sector_type,
                "benchmark_code": BENCHMARK_INDEX_CODE,
                "benchmark_returns": {"ret_1d": None, "ret_5d": None, "ret_10d": None, "ret_20d": None},
                "total_boards": 0,
                "returned_count": 0,
                "expected_member_count": None,
                "member_ranking_ready": False,
                "observation_scope_note": OBSERVATION_SCOPE_NOTE,
                "items": [],
            }

        # 1. Resolve recent 21 board trading days (for 1D/5D/10D/20D horizons)
        board_days = [
            str(r[0])
            for r in conn.execute(
                "SELECT DISTINCT trade_day FROM board_daily WHERE system=? AND trade_day<=? ORDER BY trade_day DESC LIMIT 21",
                (system, target_day),
            ).fetchall()
        ]
        if not board_days or board_days[0] != target_day:
            # Check if board_directory has target_day even if board_daily does not
            has_dir = conn.execute(
                "SELECT 1 FROM board_directory WHERE system=? AND trade_day=? LIMIT 1",
                (system, target_day),
            ).fetchone()
            if not has_dir:
                return {
                    "trade_date": target_day,
                    "system": system,
                    "sector_type": sector_type,
                    "benchmark_code": BENCHMARK_INDEX_CODE,
                    "benchmark_returns": {"ret_1d": None, "ret_5d": None, "ret_10d": None, "ret_20d": None},
                    "total_boards": 0,
                    "returned_count": 0,
                    "expected_member_count": None,
                    "member_ranking_ready": False,
                    "observation_scope_note": OBSERVATION_SCOPE_NOTE,
                    "items": [],
                }
            d0 = target_day
            d1 = board_days[0] if len(board_days) > 0 else None
            d5 = board_days[4] if len(board_days) > 4 else None
            d10 = board_days[9] if len(board_days) > 9 else None
            d20 = board_days[19] if len(board_days) > 19 else None
        else:
            d0 = board_days[0]
            d1 = board_days[1] if len(board_days) > 1 else None
            d5 = board_days[5] if len(board_days) > 5 else None
            d10 = board_days[10] if len(board_days) > 10 else None
            d20 = board_days[20] if len(board_days) > 20 else None

        horizon_days = sorted({d for d in (d0, d1, d5, d10, d20) if d})

        # 2. Fetch board_directory + board_member_set for target_day
        dir_rows = conn.execute(
            """
            SELECT board_code, name, classification, directory_pct, publication_id
            FROM board_directory
            WHERE system=? AND trade_day=?
            ORDER BY board_code ASC, publication_id DESC
            """,
            (system, target_day),
        ).fetchall()
        dir_map = _dedup_latest_by_first_col(dir_rows)

        mset_rows = conn.execute(
            """
            SELECT board_code, member_set_hash, observed_member_count, expected_member_count, publication_id
            FROM board_member_set
            WHERE system=? AND trade_day=?
            ORDER BY board_code ASC, publication_id DESC
            """,
            (system, target_day),
        ).fetchall()
        mset_map = _dedup_latest_by_first_col(mset_rows)

        # 3. Bulk fetch board_daily for the horizon anchor days only (<= 5 dates)
        board_daily_by_code: dict[str, dict[str, dict[str, Any]]] = {}
        if horizon_days:
            ph = ",".join("?" for _ in horizon_days)
            for r in conn.execute(
                f"""
                SELECT board_code, trade_day, close, price_pct, volume, amount, publication_id
                FROM board_daily
                WHERE system=? AND trade_day IN ({ph})
                ORDER BY board_code ASC, trade_day ASC, publication_id DESC
                """,
                [system, *horizon_days],
            ).fetchall():
                bcode = str(r["board_code"])
                tday = str(r["trade_day"])
                slot = board_daily_by_code.setdefault(bcode, {})
                if tday not in slot:
                    slot[tday] = {
                        "close": float(r["close"]) if r["close"] is not None else None,
                        "price_pct": float(r["price_pct"]) if r["price_pct"] is not None else None,
                        "volume": float(r["volume"]) if r["volume"] is not None else None,
                        "amount": float(r["amount"]) if r["amount"] is not None else None,
                    }

        # 4. Benchmark 000300.XSHG returns on the same anchor dates
        bench_close: dict[str, float] = {}
        if horizon_days:
            ph = ",".join("?" for _ in horizon_days)
            for r in conn.execute(
                f"""
                SELECT trade_day, close, publication_id
                FROM index_daily
                WHERE index_code=? AND trade_day IN ({ph})
                ORDER BY trade_day ASC, publication_id DESC
                """,
                [BENCHMARK_INDEX_CODE, *horizon_days],
            ).fetchall():
                tday = str(r["trade_day"])
                if tday not in bench_close and r["close"] is not None:
                    bench_close[tday] = float(r["close"])

        bench_d0 = bench_close.get(d0)
        benchmark_returns = {
            "ret_1d": _pct_return(bench_d0, bench_close.get(d1)) if d1 else None,
            "ret_5d": _pct_return(bench_d0, bench_close.get(d5)) if d5 else None,
            "ret_10d": _pct_return(bench_d0, bench_close.get(d10)) if d10 else None,
            "ret_20d": _pct_return(bench_d0, bench_close.get(d20)) if d20 else None,
        }

        # Filter candidate board codes by sector_type
        all_codes = sorted(set(dir_map) | set(board_daily_by_code) | set(mset_map))
        filtered_codes = [
            code
            for code in all_codes
            if _matches_sector_type(
                dir_map[code]["classification"] if code in dir_map else None,
                sector_type,
            )
        ]

        sort_field = sort_by if sort_by in {
            "ret_1d", "ret_5d", "ret_10d", "ret_20d",
            "excess_1d", "excess_5d", "main_net_amount_1d", "main_net_amount_5d", "advance_ratio_pct",
        } else "ret_1d"
        total_boards = len(filtered_codes)

        # Pre-compute price/return metrics for all filtered boards (fast, in-memory)
        base_rows: list[dict[str, Any]] = []
        for code in filtered_codes:
            drow = dir_map.get(code)
            daily_by_day = board_daily_by_code.get(code, {})
            row_d0 = daily_by_day.get(d0)

            close_d0 = row_d0["close"] if row_d0 else None
            ret_1d = row_d0["price_pct"] if row_d0 and row_d0["price_pct"] is not None else None
            if ret_1d is None and drow and drow["directory_pct"] is not None:
                ret_1d = float(drow["directory_pct"])
            if ret_1d is None and d1 and d1 in daily_by_day:
                ret_1d = _pct_return(close_d0, daily_by_day[d1]["close"])
            ret_1d = _round_or_none(ret_1d, 2)

            ret_5d = _pct_return(close_d0, daily_by_day[d5]["close"]) if d5 and d5 in daily_by_day else None
            ret_10d = _pct_return(close_d0, daily_by_day[d10]["close"]) if d10 and d10 in daily_by_day else None
            ret_20d = _pct_return(close_d0, daily_by_day[d20]["close"]) if d20 and d20 in daily_by_day else None

            base_rows.append(
                {
                    "board_code": code,
                    "name": (drow["name"] if drow and drow["name"] else code),
                    "classification": (drow["classification"] if drow else None),
                    "trade_date": target_day,
                    "close": _round_or_none(close_d0, 2),
                    "amount": _round_or_none(row_d0["amount"], 2) if row_d0 else None,
                    "ret_1d": ret_1d,
                    "ret_5d": ret_5d,
                    "ret_10d": ret_10d,
                    "ret_20d": ret_20d,
                    "excess_1d": _excess(ret_1d, benchmark_returns["ret_1d"]),
                    "excess_5d": _excess(ret_5d, benchmark_returns["ret_5d"]),
                    "excess_10d": _excess(ret_10d, benchmark_returns["ret_10d"]),
                    "excess_20d": _excess(ret_20d, benchmark_returns["ret_20d"]),
                }
            )

        # If sorting by price/excess horizon, slice top `limit` BEFORE loading member/mainflow cross-sections
        price_sort_fields = {"ret_1d", "ret_5d", "ret_10d", "ret_20d", "excess_1d", "excess_5d"}
        if sort_field in price_sort_fields:
            base_rows.sort(
                key=lambda row: (
                    row.get(sort_field) is None,
                    -(row.get(sort_field) if row.get(sort_field) is not None else -1e18),
                    row["board_code"],
                )
            )
            target_rows = base_rows[:limit]
        else:
            target_rows = base_rows

        target_codes = [row["board_code"] for row in target_rows]

        # 5. Bulk load board_member for target_codes only
        hashes_needed = sorted(
            {
                str(mset_map[code]["member_set_hash"])
                for code in target_codes
                if code in mset_map and mset_map[code]["member_set_hash"]
            }
        )
        members_by_hash: dict[str, list[str]] = {}
        needed_instruments: set[str] = set()
        for offset in range(0, len(hashes_needed), 400):
            batch = hashes_needed[offset : offset + 400]
            ph = ",".join("?" for _ in batch)
            for r in conn.execute(
                f"SELECT member_set_hash, member_code FROM board_member WHERE member_set_hash IN ({ph})",
                batch,
            ).fetchall():
                iid = str(r[1])
                members_by_hash.setdefault(str(r[0]), []).append(iid)
                needed_instruments.add(iid)

        # 6. Bulk load stock cross-section for target_day + 5D mainflow
        stock_pct_1d: dict[str, float] = {}
        pct_pub: dict[str, tuple[int, int, str]] = {}
        for r in conn.execute(
            "SELECT instrument_id, pct_chg, publication_id FROM stock_limit_status WHERE trade_day=?",
            (target_day,),
        ).fetchall():
            if r[1] is None:
                continue
            iid = str(r[0])
            if iid not in needed_instruments:
                continue
            pub = _pub_key(r[2])
            if iid not in pct_pub or pub >= pct_pub[iid]:
                pct_pub[iid] = pub
                stock_pct_1d[iid] = float(r[1])

        stock_close_1d: dict[str, float] = {}
        stock_amount_1d: dict[str, float] = {}
        daily_pub: dict[str, tuple[int, int, str]] = {}
        for r in conn.execute(
            "SELECT instrument_id, close, amount_yuan, publication_id FROM stock_daily WHERE trade_day=?",
            (target_day,),
        ).fetchall():
            iid = str(r[0])
            if iid not in needed_instruments:
                continue
            pub = _pub_key(r[3])
            if iid not in daily_pub or pub >= daily_pub[iid]:
                daily_pub[iid] = pub
                if r[1] is not None:
                    stock_close_1d[iid] = float(r[1])
                if r[2] is not None:
                    stock_amount_1d[iid] = float(r[2])

        mf_days = board_days[:5] if board_days else [target_day]
        if target_day not in mf_days:
            mf_days = [target_day, *mf_days[:4]]
        mf_1d: dict[str, float] = {}
        mf_5d: dict[str, float] = {}
        mf_ratio_1d: dict[str, float] = {}
        if mf_days and needed_instruments:
            ph = ",".join("?" for _ in mf_days)
            best_mf: dict[tuple[str, str], tuple[tuple[int, int, str], float | None, float | None]] = {}
            for r in conn.execute(
                f"SELECT instrument_id, trade_day, main_net_amount, main_net_ratio, publication_id FROM stock_mainflow_daily WHERE trade_day IN ({ph})",
                mf_days,
            ).fetchall():
                iid = str(r[0])
                if iid not in needed_instruments:
                    continue
                key = (iid, str(r[1]))
                pub = _pub_key(r[4])
                prev = best_mf.get(key)
                if prev is None or pub >= prev[0]:
                    best_mf[key] = (
                        pub,
                        float(r[2]) if r[2] is not None else None,
                        float(r[3]) if r[3] is not None else None,
                    )
            for (iid, tday), (_, amt, ratio) in best_mf.items():
                if amt is not None:
                    mf_5d[iid] = mf_5d.get(iid, 0.0) + amt
                    if tday == target_day:
                        mf_1d[iid] = amt
                if tday == target_day and ratio is not None:
                    mf_ratio_1d[iid] = ratio

        inst_name: dict[str, str] = {}
        inst_pub: dict[str, tuple[int, int, str]] = {}
        for r in conn.execute("SELECT instrument_id, name, publication_id FROM instrument_identity").fetchall():
            if not r[1]:
                continue
            iid = str(r[0])
            if iid not in needed_instruments:
                continue
            pub = _pub_key(r[2])
            if iid not in inst_pub or pub >= inst_pub[iid]:
                inst_pub[iid] = pub
                inst_name[iid] = str(r[1])

        # 7. Enrich target_rows with member diffusion, mainflow, and top leaders
        items: list[dict[str, Any]] = []
        for row in target_rows:
            code = row["board_code"]
            mrow = mset_map.get(code)
            members = members_by_hash.get(str(mrow["member_set_hash"]), []) if mrow else []
            observed_member_count = (
                int(mrow["observed_member_count"])
                if mrow and mrow["observed_member_count"] is not None
                else len(members)
            )

            adv = 0
            dec = 0
            flat = 0
            priced = 0
            mf_1d_sum = 0.0
            mf_1d_count = 0
            mf_5d_sum = 0.0
            mf_5d_count = 0
            member_amt_sum = 0.0
            ratio_sum = 0.0
            ratio_count = 0
            leader_candidates: list[tuple[float, str]] = []

            for iid in members:
                pct = stock_pct_1d.get(iid)
                if pct is not None:
                    priced += 1
                    if pct > 0:
                        adv += 1
                    elif pct < 0:
                        dec += 1
                    else:
                        flat += 1
                    leader_candidates.append((pct, iid))
                if iid in mf_1d:
                    mf_1d_sum += mf_1d[iid]
                    mf_1d_count += 1
                if iid in mf_5d:
                    mf_5d_sum += mf_5d[iid]
                    mf_5d_count += 1
                if iid in stock_amount_1d:
                    member_amt_sum += stock_amount_1d[iid]
                if iid in mf_ratio_1d:
                    ratio_sum += mf_ratio_1d[iid]
                    ratio_count += 1

            advance_ratio_pct = round((adv / priced) * 100.0, 1) if priced > 0 else None
            main_net_amount_1d = round(mf_1d_sum, 2) if mf_1d_count > 0 else None
            main_net_amount_5d = round(mf_5d_sum, 2) if mf_5d_count > 0 else None
            if main_net_amount_1d is not None and member_amt_sum > 0:
                main_net_ratio_1d = round((main_net_amount_1d / member_amt_sum) * 100.0, 2)
            elif ratio_count > 0:
                main_net_ratio_1d = round(ratio_sum / ratio_count, 2)
            else:
                main_net_ratio_1d = None

            leader_candidates.sort(key=lambda pair: pair[0], reverse=True)
            top_leaders = [
                {
                    "symbol": iid,
                    "name": inst_name.get(iid) or iid,
                    "pct_chg": round(pct, 2),
                    "close": _round_or_none(stock_close_1d.get(iid), 2),
                    "main_net_amount": _round_or_none(mf_1d.get(iid), 2),
                }
                for pct, iid in leader_candidates[:3]
            ]

            items.append(
                {
                    **row,
                    "observed_member_count": observed_member_count,
                    "expected_member_count": None,
                    "member_ranking_ready": False,
                    "observed_priced_count": priced,
                    "advance_count": adv,
                    "decline_count": dec,
                    "flat_count": flat,
                    "advance_ratio_pct": advance_ratio_pct,
                    "mainflow_observed_count": mf_1d_count,
                    "main_net_amount_1d": main_net_amount_1d,
                    "main_net_amount_5d": main_net_amount_5d,
                    "main_net_ratio_1d": main_net_ratio_1d,
                    "top_leaders": top_leaders,
                }
            )

        if sort_field not in price_sort_fields:
            items.sort(
                key=lambda row: (
                    row.get(sort_field) is None,
                    -(row.get(sort_field) if row.get(sort_field) is not None else -1e18),
                    row["board_code"],
                )
            )
            items = items[:limit]

        return {
            "trade_date": target_day,
            "system": system,
            "sector_type": sector_type,
            "sort_by": sort_field,
            "benchmark_code": BENCHMARK_INDEX_CODE,
            "benchmark_returns": benchmark_returns,
            "total_boards": total_boards,
            "returned_count": len(items),
            "expected_member_count": None,
            "member_ranking_ready": False,
            "observation_scope_note": OBSERVATION_SCOPE_NOTE,
            "items": items,
        }
    finally:
        conn.close()
