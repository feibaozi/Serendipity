"""Read-only sentiment cycle, limit-up streak ladder, and LHB seat queries (M1-P3).

Reads strictly `?mode=ro` from `market_cockpit.sqlite` (`market_daily_macro_panel`,
`limit_ladder_daily`, `lhb_daily_detail`). Sub-10ms latency, zero writes, zero LLM calls.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from app.market_cockpit.store import connect_cockpit_ro, default_cockpit_db_path


def get_sentiment_and_ladder(
    *,
    trade_date: str | None = None,
    limit: int = 45,
    db_path: Path | None = None,
) -> dict[str, Any]:
    path = (db_path or default_cockpit_db_path()).resolve()
    if not path.exists():
        return {
            "ready": False,
            "trade_date": trade_date,
            "latest": None,
            "series": [],
            "ladder_groups": [],
            "broken_pool": [],
            "limit_down_pool": [],
            "sector_counts": [],
            "writes_performed": False,
            "llm_calls": 0,
        }

    lim = min(max(limit, 10), 250)
    conn = connect_cockpit_ro(path)
    try:
        if trade_date:
            rows = conn.execute(
                """
                SELECT trade_day, limit_up_count, limit_down_count, touched_up_count,
                       broken_board_count, broken_board_rate, max_streak, streak_2_plus_count,
                       promotion_1_to_2_rate, promotion_2_to_3_rate, prev_limit_up_avg_pct,
                       limit_order_total_yuan, avg_winner_rate, total_amount_yuan
                FROM market_daily_macro_panel
                WHERE trade_day <= ? AND (total_amount_yuan IS NOT NULL OR limit_up_count IS NOT NULL)
                ORDER BY trade_day DESC LIMIT ?
                """,
                (trade_date[:10], lim),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT trade_day, limit_up_count, limit_down_count, touched_up_count,
                       broken_board_count, broken_board_rate, max_streak, streak_2_plus_count,
                       promotion_1_to_2_rate, promotion_2_to_3_rate, prev_limit_up_avg_pct,
                       limit_order_total_yuan, avg_winner_rate, total_amount_yuan
                FROM market_daily_macro_panel
                WHERE total_amount_yuan IS NOT NULL OR limit_up_count IS NOT NULL
                ORDER BY trade_day DESC LIMIT ?
                """,
                (lim,),
            ).fetchall()

        series = [dict(r) for r in reversed(rows)]
        latest = series[-1] if series else None
        effective_day = latest["trade_day"] if latest else (trade_date[:10] if trade_date else None)

        # Resolve ladder day <= effective_day
        ladder_day = effective_day
        if effective_day:
            ld_row = conn.execute(
                "SELECT MAX(trade_day) AS d FROM limit_ladder_daily WHERE trade_day <= ?",
                (effective_day,),
            ).fetchone()
            if ld_row and ld_row["d"]:
                ladder_day = ld_row["d"]

        ladder_rows: list[dict[str, Any]] = []
        if ladder_day:
            raw_ladder = conn.execute(
                """
                SELECT trade_day, symbol, code6, name, status, streak,
                       first_limit_time, last_limit_time, open_times,
                       limit_order_yuan, amount_yuan, turnover_rate, pct_chg,
                       auction_chg, auction_amount_yuan, main_net_amount_yuan,
                       sector, theme, reason
                FROM limit_ladder_daily
                WHERE trade_day = ? AND COALESCE(name, '') != ''
                ORDER BY streak DESC, COALESCE(first_limit_time, '99:99:99') ASC, COALESCE(limit_order_yuan, 0) DESC
                """,
                (ladder_day,),
            ).fetchall()
            ladder_rows = [dict(r) for r in raw_ladder]

        limit_up_items = [r for r in ladder_rows if r["status"] == "limit_up"]
        broken_pool = sorted(
            [r for r in ladder_rows if r["status"] == "broken"],
            key=lambda x: float(x.get("amount_yuan") or 0),
            reverse=True,
        )[:60]
        limit_down_pool = sorted(
            [r for r in ladder_rows if r["status"] == "limit_down"],
            key=lambda x: float(x.get("amount_yuan") or 0),
            reverse=True,
        )[:60]

        # Group limit-up stocks by streak descending (exact heights: N板, ..., 2板, 首板)
        grouped: dict[int, list[dict[str, Any]]] = {}
        sector_counter: Counter[str] = Counter()
        for item in limit_up_items:
            st = max(1, int(item.get("streak") or 1))
            grouped.setdefault(st, []).append(item)
            sec = str(item.get("sector") or item.get("reason") or "").strip()
            if sec:
                sector_counter[sec] += 1

        ladder_groups = [
            {
                "streak": st,
                "label": "首板" if st == 1 else f"{st}连板",
                "count": len(items),
                "items": items,
            }
            for st, items in sorted(grouped.items(), key=lambda kv: kv[0], reverse=True)
        ]

        sector_counts = [
            {"sector": sec, "count": cnt}
            for sec, cnt in sector_counter.most_common(12)
        ]

        return {
            "ready": bool(series or ladder_rows),
            "trade_date": effective_day,
            "ladder_trade_day": ladder_day,
            "latest": latest,
            "series": series,
            "ladder_groups": ladder_groups,
            "broken_pool": broken_pool,
            "limit_down_pool": limit_down_pool,
            "sector_counts": sector_counts,
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()


def get_lhb_overview(
    *,
    trade_date: str | None = None,
    limit: int = 30,
    branch_q: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    path = (db_path or default_cockpit_db_path()).resolve()
    if not path.exists():
        return {
            "ready": False,
            "trade_date": trade_date,
            "institution_stocks": [],
            "hot_branches": [],
            "stock_list": [],
            "writes_performed": False,
            "llm_calls": 0,
        }

    lim = min(max(limit, 5), 100)
    kw = str(branch_q or "").strip()
    conn = connect_cockpit_ro(path)
    try:
        if trade_date:
            d_row = conn.execute(
                "SELECT MAX(trade_day) AS d FROM lhb_daily_detail WHERE trade_day <= ?",
                (trade_date[:10],),
            ).fetchone()
        else:
            d_row = conn.execute("SELECT MAX(trade_day) AS d FROM lhb_daily_detail").fetchone()
        eff_day = d_row["d"] if d_row and d_row["d"] else None
        if not eff_day:
            return {
                "ready": False,
                "trade_date": trade_date,
                "institution_stocks": [],
                "hot_branches": [],
                "stock_list": [],
                "writes_performed": False,
                "llm_calls": 0,
            }

        # 1. Institution net buy/sell per stock
        inst_rows = conn.execute(
            """
            SELECT
                code6, symbol, MAX(name) AS name, MAX(lhb_type) AS lhb_type,
                COUNT(*) AS seat_count,
                SUM(COALESCE(buy_amount_yuan, 0)) AS buy_yuan,
                SUM(COALESCE(sell_amount_yuan, 0)) AS sell_yuan,
                SUM(COALESCE(net_amount_yuan, COALESCE(buy_amount_yuan, 0) - COALESCE(sell_amount_yuan, 0))) AS net_yuan
            FROM lhb_daily_detail
            WHERE trade_day = ? AND is_institution = 1
            GROUP BY code6, symbol
            ORDER BY ABS(net_yuan) DESC
            LIMIT ?
            """,
            (eff_day, lim),
        ).fetchall()
        institution_stocks = [dict(r) for r in inst_rows]

        # 2. Hot brokerage branches (non-institution, sorted by abs net flow)
        branch_rows = conn.execute(
            """
            SELECT
                branch_name,
                COUNT(DISTINCT code6) AS stock_count,
                SUM(COALESCE(buy_amount_yuan, 0)) AS buy_yuan,
                SUM(COALESCE(sell_amount_yuan, 0)) AS sell_yuan,
                SUM(COALESCE(net_amount_yuan, COALESCE(buy_amount_yuan, 0) - COALESCE(sell_amount_yuan, 0))) AS net_yuan,
                GROUP_CONCAT(DISTINCT name) AS stock_names
            FROM lhb_daily_detail
            WHERE trade_day = ? AND is_institution = 0
            GROUP BY branch_name
            ORDER BY ABS(net_yuan) DESC
            LIMIT ?
            """,
            (eff_day, min(lim, 25)),
        ).fetchall()
        hot_branches = [
            {
                "branch_name": r["branch_name"],
                "stock_count": int(r["stock_count"] or 0),
                "buy_yuan": float(r["buy_yuan"] or 0),
                "sell_yuan": float(r["sell_yuan"] or 0),
                "net_yuan": float(r["net_yuan"] or 0),
                "stock_names": [s for s in str(r["stock_names"] or "").split(",") if s][:6],
            }
            for r in branch_rows
        ]

        # 3. Stock-level LHB summary + seat details (optionally filtered by branch_q / stock name/code)
        where_sql = "trade_day = ?"
        params: list[Any] = [eff_day]
        if kw:
            where_sql += " AND (branch_name LIKE ? OR name LIKE ? OR code6 LIKE ?)"
            like_kw = f"%{kw}%"
            params.extend([like_kw, like_kw, like_kw])

        raw_seats = conn.execute(
            f"""
            SELECT code6, symbol, name, direction, seq_no, branch_name, is_institution,
                   buy_amount_yuan, sell_amount_yuan, net_amount_yuan, lhb_type
            FROM lhb_daily_detail
            WHERE {where_sql}
            ORDER BY code6, direction, COALESCE(seq_no, 99)
            """,
            params,
        ).fetchall()

        by_stock: dict[str, dict[str, Any]] = {}
        for r in raw_seats:
            c6 = r["code6"]
            bucket = by_stock.setdefault(
                c6,
                {
                    "code6": c6,
                    "symbol": r["symbol"],
                    "name": r["name"],
                    "lhb_type": r["lhb_type"],
                    "buy_yuan": 0.0,
                    "sell_yuan": 0.0,
                    "net_yuan": 0.0,
                    "inst_net_yuan": 0.0,
                    "seats": [],
                },
            )
            b = float(r["buy_amount_yuan"] or 0)
            s = float(r["sell_amount_yuan"] or 0)
            n = float(r["net_amount_yuan"]) if r["net_amount_yuan"] is not None else (b - s)
            bucket["buy_yuan"] += b
            bucket["sell_yuan"] += s
            bucket["net_yuan"] += n
            if r["is_institution"]:
                bucket["inst_net_yuan"] += n
            bucket["seats"].append({
                "direction": r["direction"],
                "seq_no": r["seq_no"],
                "branch_name": r["branch_name"],
                "is_institution": bool(r["is_institution"]),
                "buy_amount_yuan": b,
                "sell_amount_yuan": s,
                "net_amount_yuan": n,
            })

        stock_list = sorted(
            by_stock.values(),
            key=lambda x: abs(float(x["net_yuan"])),
            reverse=True,
        )[:lim]

        return {
            "ready": True,
            "trade_date": eff_day,
            "total_stocks": len(by_stock),
            "institution_stocks": institution_stocks,
            "hot_branches": hot_branches,
            "stock_list": stock_list,
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()
