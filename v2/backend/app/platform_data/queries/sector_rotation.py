from __future__ import annotations

import re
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


def _rank_values(values: list[float]) -> list[float]:
    """Compute average-tie ranks (1-based) for Spearman correlation."""
    n = len(values)
    indexed = sorted(enumerate(values), key=lambda pair: pair[1])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks


def _spearman_corr(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 5 or n != len(ys):
        return None
    rx = _rank_values(xs)
    ry = _rank_values(ys)
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((rx[i] - mx) * (ry[i] - my) for i in range(n))
    den_x = sum((rx[i] - mx) ** 2 for i in range(n))
    den_y = sum((ry[i] - my) ** 2 for i in range(n))
    if den_x <= 0.0 or den_y <= 0.0:
        return None
    return num / ((den_x * den_y) ** 0.5)


def _rrg_quadrant(rs_ratio: float | None, rs_momentum: float | None) -> str:
    if rs_ratio is None or rs_momentum is None:
        return "unknown"
    if rs_ratio >= 100.0 and rs_momentum >= 100.0:
        return "leading"
    if rs_ratio >= 100.0 and rs_momentum < 100.0:
        return "weakening"
    if rs_ratio < 100.0 and rs_momentum < 100.0:
        return "lagging"
    return "improving"


_META_BOARD_NAME_RE = re.compile(
    r"(融资融券|沪股通|深股通|陆股通|北向|MSCI|富时罗素|标准普尔|标普|HS300|沪深300|"
    r"上证\d|深成\d|创业板|科创板|中证\d|大盘股|中盘股|小盘股|微盘股|百元股|低价股|高价股|"
    r"大盘成长|大盘价值|中盘成长|中盘价值|小盘成长|小盘价值|风格$|机构重仓|基金重仓|基金减仓|基金增仓|"
    r"社保|QFII|险资|证金|汇金|养老金|回购|减持|增持|解禁|破净|破发|破增发|股东户数|风险提示|"
    r"昨日|今日|连板|涨停|跌停|打板|ST|退市|次新|新股|AH股|AB股|B股|含可转债|可转债|送转|分红|"
    r"预增|预亏|预盈|季报|年报|中报|业绩|股权转让|股权激励|参股|举牌|壳资源|东方财富热股|东财热股|"
    r"行业龙头|核心资产|茅指数|宁组合|权重|蓝筹|白马|高股息|低市盈|低市净|转融券|超跌|活跃股|人气|板块$)"
)


def _is_meta_board(name: str | None, classification: str | None) -> bool:
    cls = (classification or "").strip().lower()
    if "地域" in cls or "region" in cls:
        return True
    if "行业" in cls or "industry" in cls:
        return False
    return bool(_META_BOARD_NAME_RE.search((name or "").strip()))


def get_qdc_sector_rotation_dynamics(
    *,
    trade_date: str | None = None,
    sector_type: str = "industry",
    window_days: int = 15,
    top_n: int = 15,
    select_by: str = "amount",
    exclude_meta_boards: bool = True,
    system: str = "eastmoney",
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only multi-day sector rotation dynamics (RRG trails, N-day calendar ranks, speed & crowding)."""
    if sector_type not in {"all", "industry", "concept"}:
        raise ValueError(f"Unsupported sector_type: {sector_type}")
    if select_by not in {"amount", "ret_5d", "ret_1d"}:
        raise ValueError(f"Unsupported select_by: {select_by}")
    window_days = max(5, min(int(window_days), 30))
    top_n = max(6, min(int(top_n), 30))
    if trade_date:
        date.fromisoformat(trade_date)

    warmup_days = 26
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

        empty_payload: dict[str, Any] = {
            "trade_date": target_day or trade_date,
            "system": system,
            "sector_type": sector_type,
            "select_by": select_by,
            "exclude_meta_boards": exclude_meta_boards,
            "window_days": window_days,
            "top_n": top_n,
            "benchmark_code": BENCHMARK_INDEX_CODE,
            "total_boards": 0,
            "days": [],
            "boards": [],
            "speed_series": [],
            "regime_summary": {
                "regime_code": "unavailable",
                "regime_label": "暂无轮动节奏数据",
                "latest_speed": None,
                "latest_crowding_pct": None,
                "latest_retention_pct": None,
                "strategy_hint": "当前交易日区间暂无足够的东财板块日线历史。",
            },
            "calendar_summary": {
                "top3_king": None,
                "fastest_riser": None,
                "fastest_fader": None,
            },
            "expected_member_count": None,
            "member_ranking_ready": False,
            "observation_scope_note": OBSERVATION_SCOPE_NOTE,
        }

        if not target_day:
            return empty_payload

        raw_days = [
            str(r[0])
            for r in conn.execute(
                """
                SELECT DISTINCT trade_day
                FROM board_daily
                WHERE system=? AND trade_day<=?
                ORDER BY trade_day DESC
                LIMIT ?
                """,
                (system, target_day, window_days + warmup_days),
            ).fetchall()
        ]
        if not raw_days:
            return empty_payload

        all_days = list(reversed(raw_days))
        effective_target = all_days[-1]
        output_days = all_days[-window_days:]
        output_start_idx = len(all_days) - len(output_days)

        # Fetch board metadata on effective_target (fallback to latest directory day <= effective_target)
        dir_day_row = conn.execute(
            "SELECT MAX(trade_day) FROM board_directory WHERE system=? AND trade_day<=?",
            (system, effective_target),
        ).fetchone()
        dir_day = str(dir_day_row[0]) if dir_day_row and dir_day_row[0] else effective_target

        dir_rows = conn.execute(
            """
            SELECT board_code, name, classification, directory_pct, publication_id
            FROM board_directory
            WHERE system=? AND trade_day=?
            ORDER BY board_code ASC, publication_id DESC
            """,
            (system, dir_day),
        ).fetchall()
        dir_map = _dedup_latest_by_first_col(dir_rows)

        # Bulk load board_daily over all_days
        ph = ",".join("?" for _ in all_days)
        daily_by_code: dict[str, dict[str, dict[str, float | None]]] = {}
        for r in conn.execute(
            f"""
            SELECT board_code, trade_day, close, price_pct, amount, publication_id
            FROM board_daily
            WHERE system=? AND trade_day IN ({ph})
            ORDER BY board_code ASC, trade_day ASC, publication_id DESC
            """,
            [system, *all_days],
        ).fetchall():
            bcode = str(r["board_code"])
            tday = str(r["trade_day"])
            slot = daily_by_code.setdefault(bcode, {})
            if tday not in slot:
                slot[tday] = {
                    "close": float(r["close"]) if r["close"] is not None else None,
                    "price_pct": float(r["price_pct"]) if r["price_pct"] is not None else None,
                    "amount": float(r["amount"]) if r["amount"] is not None else None,
                }

        # Filter codes by sector_type (and optionally exclude broad-market/attribute meta-tags)
        all_codes = sorted(set(daily_by_code) | set(dir_map))
        filtered_codes = [
            code
            for code in all_codes
            if _matches_sector_type(
                dir_map[code]["classification"] if code in dir_map else None,
                sector_type,
            )
            and code in daily_by_code
            and (
                not exclude_meta_boards
                or not _is_meta_board(
                    dir_map[code]["name"] if code in dir_map else code,
                    dir_map[code]["classification"] if code in dir_map else None,
                )
            )
        ]
        if not filtered_codes:
            empty_payload["trade_date"] = effective_target
            return empty_payload

        # Load benchmark index_daily over all_days
        bench_close: dict[str, float] = {}
        for r in conn.execute(
            f"""
            SELECT trade_day, close, publication_id
            FROM index_daily
            WHERE index_code=? AND trade_day IN ({ph})
            ORDER BY trade_day ASC, publication_id DESC
            """,
            [BENCHMARK_INDEX_CODE, *all_days],
        ).fetchall():
            tday = str(r["trade_day"])
            if tday not in bench_close and r["close"] is not None:
                bench_close[tday] = float(r["close"])

        # Precompute per-board daily return series across all_days
        day_rets_by_code: dict[str, list[float | None]] = {}
        day_closes_by_code: dict[str, list[float | None]] = {}
        day_amounts_by_code: dict[str, list[float | None]] = {}

        for code in filtered_codes:
            series = daily_by_code[code]
            rets: list[float | None] = []
            closes: list[float | None] = []
            amounts: list[float | None] = []
            prev_close: float | None = None
            for tday in all_days:
                rec = series.get(tday)
                c = rec["close"] if rec else None
                pct = rec["price_pct"] if rec else None
                amt = rec["amount"] if rec else None
                if pct is None and c is not None and prev_close is not None and prev_close > 0:
                    pct = ((c / prev_close) - 1.0) * 100.0
                rets.append(round(pct, 2) if pct is not None else None)
                closes.append(c)
                amounts.append(amt)
                if c is not None and c > 0:
                    prev_close = c
            day_rets_by_code[code] = rets
            day_closes_by_code[code] = closes
            day_amounts_by_code[code] = amounts

        # 1. Market-wide Rotation Speed & Top-5 Crowding over output_days (uses ALL filtered_codes)
        speed_series: list[dict[str, Any]] = []
        for idx in range(output_start_idx, len(all_days)):
            tday = all_days[idx]
            cur_valid_rets: list[tuple[str, float]] = []
            cur_amounts: list[float] = []
            for code in filtered_codes:
                r_cur = day_rets_by_code[code][idx]
                if r_cur is not None:
                    cur_valid_rets.append((code, r_cur))
                amt = day_amounts_by_code[code][idx]
                if amt is not None and amt > 0:
                    cur_amounts.append(amt)

            cur_valid_rets.sort(key=lambda pair: pair[1], reverse=True)
            top1_code = cur_valid_rets[0][0] if cur_valid_rets else None
            top1_ret = cur_valid_rets[0][1] if cur_valid_rets else None
            top1_name = (
                (dir_map[top1_code]["name"] if top1_code and top1_code in dir_map and dir_map[top1_code]["name"] else top1_code)
                if top1_code
                else None
            )

            rotation_speed: float | None = None
            top5_retention_pct: float | None = None
            if idx > 0:
                xs: list[float] = []
                ys: list[float] = []
                prev_valid_rets: list[tuple[str, float]] = []
                for code in filtered_codes:
                    r_prev = day_rets_by_code[code][idx - 1]
                    r_cur = day_rets_by_code[code][idx]
                    if r_prev is not None:
                        prev_valid_rets.append((code, r_prev))
                    if r_prev is not None and r_cur is not None:
                        xs.append(r_prev)
                        ys.append(r_cur)
                rho = _spearman_corr(xs, ys)
                if rho is not None:
                    rotation_speed = round(max(0.0, min(100.0, 100.0 * (1.0 - rho) / 2.0)), 1)
                if len(cur_valid_rets) >= 5 and len(prev_valid_rets) >= 5:
                    prev_valid_rets.sort(key=lambda pair: pair[1], reverse=True)
                    cur_top5 = {c for c, _ in cur_valid_rets[:5]}
                    prev_top5 = {c for c, _ in prev_valid_rets[:5]}
                    top5_retention_pct = round(len(cur_top5 & prev_top5) / 5.0 * 100.0, 1)

            top5_crowding_pct: float | None = None
            if len(cur_amounts) >= 5:
                total_amt = sum(cur_amounts)
                if total_amt > 0:
                    cur_amounts.sort(reverse=True)
                    top5_crowding_pct = round(sum(cur_amounts[:5]) / total_amt * 100.0, 2)

            speed_series.append(
                {
                    "trade_day": tday,
                    "rotation_speed": rotation_speed,
                    "top5_crowding_pct": top5_crowding_pct,
                    "top5_retention_pct": top5_retention_pct,
                    "valid_board_count": len(cur_valid_rets),
                    "top1_board_code": top1_code,
                    "top1_board_name": top1_name,
                    "top1_ret_1d": top1_ret,
                }
            )

        # Regime summary from latest valid point
        latest_speed = next((p["rotation_speed"] for p in reversed(speed_series) if p["rotation_speed"] is not None), None)
        latest_crowd = next((p["top5_crowding_pct"] for p in reversed(speed_series) if p["top5_crowding_pct"] is not None), None)
        latest_retention = next((p["top5_retention_pct"] for p in reversed(speed_series) if p["top5_retention_pct"] is not None), None)

        if latest_speed is None:
            regime_summary = {
                "regime_code": "unavailable",
                "regime_label": "轮动样本不足",
                "latest_speed": None,
                "latest_crowding_pct": latest_crowd,
                "latest_retention_pct": latest_retention,
                "strategy_hint": "缺少连续两日有效板块涨跌数据，暂无法判定轮动节奏。",
            }
        elif latest_speed >= 62.0:
            regime_summary = {
                "regime_code": "electric_fan",
                "regime_label": "高速电风扇轮动期",
                "latest_speed": latest_speed,
                "latest_crowding_pct": latest_crowd,
                "latest_retention_pct": latest_retention,
                "strategy_hint": "板块排序日间反转显著，慎追当日领涨高位板块，优先低吸潜伏或控制仓位等待主线收敛。",
            }
        elif latest_speed <= 35.0 and (latest_crowd is None or latest_crowd >= 22.0):
            regime_summary = {
                "regime_code": "crowded_mainline",
                "regime_label": "主线持续抱团期",
                "latest_speed": latest_speed,
                "latest_crowding_pct": latest_crowd,
                "latest_retention_pct": latest_retention,
                "strategy_hint": "领涨主线持续性较强，可围绕核心前排顺势跟踪；若 Top 5 拥挤度超过 28% 需警惕放量分歧。",
            }
        else:
            regime_summary = {
                "regime_code": "transition",
                "regime_label": "过渡切变观察期",
                "latest_speed": latest_speed,
                "latest_crowding_pct": latest_crowd,
                "latest_retention_pct": latest_retention,
                "strategy_hint": "老主线分歧与新方向试探并存，重点关注 RRG 从「改善 Improving」向右上方突破的板块。",
            }

        # 2. Select Top-N boards for RRG & Calendar display
        min_obs_needed = max(3, len(output_days) // 2)
        scored_candidates: list[tuple[float, str]] = []
        last_idx = len(all_days) - 1
        idx_5d = max(0, last_idx - 5)

        for code in filtered_codes:
            out_rets = [r for r in day_rets_by_code[code][output_start_idx:] if r is not None]
            if len(out_rets) < min_obs_needed:
                continue
            closes = day_closes_by_code[code]
            amts = [a for a in day_amounts_by_code[code][max(0, last_idx - 4) : last_idx + 1] if a is not None and a > 0]
            ret_1d_last = day_rets_by_code[code][last_idx]
            ret_5d_val = _pct_return(closes[last_idx], closes[idx_5d])
            if select_by == "amount":
                metric = (sum(amts) / len(amts)) if amts else -1.0
            elif select_by == "ret_5d":
                metric = ret_5d_val if ret_5d_val is not None else -1e9
            else:
                metric = ret_1d_last if ret_1d_last is not None else -1e9
            scored_candidates.append((metric, code))

        scored_candidates.sort(key=lambda pair: (-pair[0], pair[1]))
        selected_codes = [code for _, code in scored_candidates[:top_n]]

        # 3. Compute JdK-style RRG trajectories for selected_codes
        boards_payload: list[dict[str, Any]] = []
        for code in selected_codes:
            drow = dir_map.get(code)
            name = str(drow["name"]) if drow and drow["name"] else code
            classification = str(drow["classification"]) if drow and drow["classification"] else None
            closes = day_closes_by_code[code]
            rets = day_rets_by_code[code]
            amounts = day_amounts_by_code[code]

            # Build relative strength raw series vs benchmark
            rs_raw: list[float | None] = []
            for i, tday in enumerate(all_days):
                c = closes[i]
                bc = bench_close.get(tday)
                if c is not None and c > 0 and bc is not None and bc > 0:
                    rs_raw.append(c / bc)
                else:
                    rs_raw.append(None)

            # JdK-style Z-score standardized RS-Ratio (20D baseline -> 5D SMA)
            rs_norm: list[float | None] = []
            for i in range(len(all_days)):
                cur = rs_raw[i]
                if cur is None:
                    rs_norm.append(None)
                    continue
                win = [v for v in rs_raw[max(0, i - 19) : i + 1] if v is not None]
                if len(win) < 3:
                    rs_norm.append(100.0)
                    continue
                mean_w = sum(win) / len(win)
                var_w = sum((v - mean_w) ** 2 for v in win) / len(win)
                std_w = var_w ** 0.5
                if std_w > 1e-12:
                    z = (cur - mean_w) / std_w
                    rs_norm.append(max(88.0, min(112.0, 100.0 + 2.0 * z)))
                else:
                    rs_norm.append(100.0)

            rs_ratio_all: list[float | None] = []
            for i in range(len(all_days)):
                win = [v for v in rs_norm[max(0, i - 4) : i + 1] if v is not None]
                rs_ratio_all.append(sum(win) / len(win) if win else None)

            # JdK-style Z-score standardized RS-Momentum (5D velocity of RS-Ratio -> 3D SMA)
            mom_diff: list[float | None] = []
            for i in range(len(all_days)):
                cur = rs_ratio_all[i]
                prev_idx = max(0, i - 4)
                prev = rs_ratio_all[prev_idx]
                if cur is None or prev is None:
                    mom_diff.append(None)
                else:
                    mom_diff.append(cur - prev)

            rs_mom_raw: list[float | None] = []
            for i in range(len(all_days)):
                cur = mom_diff[i]
                if cur is None:
                    rs_mom_raw.append(None)
                    continue
                win = [v for v in mom_diff[max(0, i - 14) : i + 1] if v is not None]
                if len(win) < 3:
                    rs_mom_raw.append(100.0)
                    continue
                rms = (sum(v * v for v in win) / len(win)) ** 0.5
                if rms > 1e-9:
                    z_mom = cur / rms
                    rs_mom_raw.append(max(88.0, min(112.0, 100.0 + 2.5 * z_mom)))
                else:
                    rs_mom_raw.append(100.0)

            rs_mom_all: list[float | None] = []
            for i in range(len(all_days)):
                win = [v for v in rs_mom_raw[max(0, i - 2) : i + 1] if v is not None]
                rs_mom_all.append(sum(win) / len(win) if win else None)

            points: list[dict[str, Any]] = []
            for i in range(output_start_idx, len(all_days)):
                points.append(
                    {
                        "trade_day": all_days[i],
                        "close": _round_or_none(closes[i], 2),
                        "ret_1d": rets[i],
                        "amount": _round_or_none(amounts[i], 2),
                        "rs_ratio": _round_or_none(rs_ratio_all[i], 2),
                        "rs_momentum": _round_or_none(rs_mom_all[i], 2),
                    }
                )

            latest_pt = points[-1] if points else None
            ret_5d_val = _pct_return(closes[last_idx], closes[idx_5d])
            first_out_close = next((c for c in closes[output_start_idx:] if c is not None and c > 0), None)
            ret_win_val = _pct_return(closes[last_idx], first_out_close)
            latest_amt = next((a for a in reversed(amounts[output_start_idx:]) if a is not None), None)

            boards_payload.append(
                {
                    "board_code": code,
                    "name": name,
                    "classification": classification,
                    "latest_amount": _round_or_none(latest_amt, 2),
                    "ret_1d": latest_pt["ret_1d"] if latest_pt else None,
                    "ret_5d": ret_5d_val,
                    "ret_window": ret_win_val,
                    "latest_rs_ratio": latest_pt["rs_ratio"] if latest_pt else None,
                    "latest_rs_momentum": latest_pt["rs_momentum"] if latest_pt else None,
                    "latest_quadrant": _rrg_quadrant(
                        latest_pt["rs_ratio"] if latest_pt else None,
                        latest_pt["rs_momentum"] if latest_pt else None,
                    ),
                    "points": points,
                }
            )

        # 4. Calendar summaries across selected boards over output_days
        top3_counts: dict[str, int] = {b["board_code"]: 0 for b in boards_payload}
        ranks_by_board: dict[str, list[int]] = {b["board_code"]: [] for b in boards_payload}
        for d_i in range(len(output_days)):
            day_slice = [
                (b["board_code"], b["points"][d_i]["ret_1d"])
                for b in boards_payload
                if d_i < len(b["points"]) and b["points"][d_i]["ret_1d"] is not None
            ]
            day_slice.sort(key=lambda pair: (-float(pair[1]), pair[0]))
            for r_idx, (bcode, _) in enumerate(day_slice):
                rank_num = r_idx + 1
                ranks_by_board[bcode].append(rank_num)
                if rank_num <= 3:
                    top3_counts[bcode] = top3_counts.get(bcode, 0) + 1

        name_by_code = {b["board_code"]: b["name"] for b in boards_payload}
        top3_king = None
        if top3_counts:
            king_code = max(top3_counts.keys(), key=lambda c: (top3_counts[c], c))
            top3_king = {
                "board_code": king_code,
                "name": name_by_code.get(king_code, king_code),
                "top3_days": top3_counts[king_code],
                "total_days": len(output_days),
            }

        rank_shifts: list[tuple[float, str]] = []
        for bcode, rlist in ranks_by_board.items():
            if len(rlist) < 4:
                continue
            half = len(rlist) // 2
            early_avg = sum(rlist[:half]) / half
            late_avg = sum(rlist[-half:]) / half
            rank_shifts.append((round(early_avg - late_avg, 1), bcode))
        rank_shifts.sort(key=lambda pair: (-pair[0], pair[1]))

        fastest_riser = (
            {
                "board_code": rank_shifts[0][1],
                "name": name_by_code.get(rank_shifts[0][1], rank_shifts[0][1]),
                "rank_gain": rank_shifts[0][0],
            }
            if rank_shifts
            else None
        )
        fastest_fader = (
            {
                "board_code": rank_shifts[-1][1],
                "name": name_by_code.get(rank_shifts[-1][1], rank_shifts[-1][1]),
                "rank_gain": rank_shifts[-1][0],
            }
            if rank_shifts
            else None
        )

        return {
            "trade_date": effective_target,
            "system": system,
            "sector_type": sector_type,
            "select_by": select_by,
            "exclude_meta_boards": exclude_meta_boards,
            "window_days": len(output_days),
            "top_n": len(boards_payload),
            "benchmark_code": BENCHMARK_INDEX_CODE,
            "total_boards": len(filtered_codes),
            "days": output_days,
            "boards": boards_payload,
            "speed_series": speed_series,
            "regime_summary": regime_summary,
            "calendar_summary": {
                "top3_king": top3_king,
                "fastest_riser": fastest_riser,
                "fastest_fader": fastest_fader,
            },
            "expected_member_count": None,
            "member_ranking_ready": False,
            "observation_scope_note": OBSERVATION_SCOPE_NOTE,
        }
    finally:
        conn.close()
