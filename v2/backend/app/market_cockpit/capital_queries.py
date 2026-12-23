"""Read-only capital flow, ETF creation/redemption, margin & call-auction queries (M1-P2).

Combines:
1. Sub-5ms `?mode=ro` reads from `market_cockpit.sqlite` (`market_daily_macro_panel`,
   `etf_daily_flow_panel`).
2. ~15ms zero-copy DuckDB Parquet reads from `D:\\数据\\QDCData` for single-day
   margin top buyers/sellers (`cn_margin`) and 9:25 call-auction leaders (`cn_auction_1d`).

Guarantees: `writes_performed=False`, `llm_calls=0`, ADR-01/02/04 compliant.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import duckdb

from app.market_cockpit.store import connect_cockpit_ro, default_cockpit_db_path
from app.platform_data.sync_engine import default_qdc_root


def _clean_float(val: Any, digits: int = 2) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _parquet_candidates_for_date(qdc_root: Path, dataset: str, target_day: str | None) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    files = sorted(ds_dir.rglob("*.parquet"))
    if not files:
        return []
    if not target_day:
        return [f.as_posix() for f in files[-2:]]
    ym = target_day[:7]
    year = target_day[:4]
    matched = [f.as_posix() for f in files if f.stem == ym or f.stem == year or f.stem == "all"]
    if matched:
        # Also include previous month in case target_day is the 1st of a month and margin lags T-1
        idx_candidates = [i for i, f in enumerate(files) if f.stem == ym]
        if idx_candidates and idx_candidates[0] > 0:
            prev_f = files[idx_candidates[0] - 1].as_posix()
            if prev_f not in matched:
                matched.insert(0, prev_f)
        return matched
    return [f.as_posix() for f in files[-2:]]


def get_capital_overview(
    *,
    trade_date: str | None = None,
    limit: int = 60,
    db_path: Path | None = None,
) -> dict[str, Any]:
    path = (db_path or default_cockpit_db_path()).resolve()
    if not path.exists():
        return {
            "ready": False,
            "trade_date": trade_date,
            "series": [],
            "latest": None,
            "etf_category_summary": [],
            "writes_performed": False,
            "llm_calls": 0,
        }

    lim = min(max(limit, 5), 500)
    conn = connect_cockpit_ro(path)
    try:
        if trade_date:
            rows = conn.execute(
                "SELECT * FROM market_daily_macro_panel "
                "WHERE trade_day <= ? AND (total_amount_yuan IS NOT NULL OR main_net_inflow IS NOT NULL) "
                "ORDER BY trade_day DESC LIMIT ?",
                (trade_date[:10], lim),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM market_daily_macro_panel "
                "WHERE total_amount_yuan IS NOT NULL OR main_net_inflow IS NOT NULL "
                "ORDER BY trade_day DESC LIMIT ?",
                (lim,),
            ).fetchall()

        series = [dict(r) for r in reversed(rows)]
        latest = series[-1] if series else None
        effective_day = latest["trade_day"] if latest else (trade_date[:10] if trade_date else None)

        # Resolve latest non-null T-1 disclosure dates transparently (ADR-01/02)
        latest_margin = next((d for d in reversed(series) if d.get("margin_balance") is not None), None)
        latest_chips = next((d for d in reversed(series) if d.get("avg_winner_rate") is not None), None)
        latest_hsgt = next((d for d in reversed(series) if d.get("north_value") is not None or d.get("south_net_buy_hkd") is not None), None)

        # ETF category net creation/redemption summary on latest available flow day <= effective_day
        etf_day: str | None = None
        etf_cat_summary: list[dict[str, Any]] = []
        if effective_day:
            etf_day_row = conn.execute(
                "SELECT MAX(trade_day) AS d FROM etf_daily_flow_panel "
                "WHERE trade_day <= ? AND est_net_flow_yuan IS NOT NULL",
                (effective_day,),
            ).fetchone()
            etf_day = etf_day_row["d"] if etf_day_row and etf_day_row["d"] else None
            if etf_day:
                cat_rows = conn.execute(
                    """
                    SELECT
                        category,
                        COUNT(*) AS etf_count,
                        SUM(COALESCE(est_net_flow_yuan, 0)) AS net_flow_yuan,
                        SUM(CASE WHEN est_net_flow_yuan > 0 THEN est_net_flow_yuan ELSE 0 END) AS inflow_yuan,
                        SUM(CASE WHEN est_net_flow_yuan < 0 THEN est_net_flow_yuan ELSE 0 END) AS outflow_yuan,
                        SUM(COALESCE(amount_yuan, 0)) AS amount_yuan
                    FROM etf_daily_flow_panel
                    WHERE trade_day = ? AND est_net_flow_yuan IS NOT NULL
                    GROUP BY category
                    ORDER BY net_flow_yuan DESC
                    """,
                    (etf_day,),
                ).fetchall()
                etf_cat_summary = [dict(r) for r in cat_rows]

        return {
            "ready": bool(series),
            "trade_date": effective_day,
            "margin_trade_day": latest_margin["trade_day"] if latest_margin else None,
            "chips_trade_day": latest_chips["trade_day"] if latest_chips else None,
            "hsgt_trade_day": latest_hsgt["trade_day"] if latest_hsgt else None,
            "etf_flow_trade_day": etf_day,
            "latest": latest,
            "latest_margin": latest_margin,
            "latest_chips": latest_chips,
            "latest_hsgt": latest_hsgt,
            "series": series,
            "etf_category_summary": etf_cat_summary,
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()


def get_etf_flows(
    *,
    trade_date: str | None = None,
    category: str = "all",
    sort: str = "inflow",
    limit: int = 25,
    db_path: Path | None = None,
) -> dict[str, Any]:
    if sort not in ("inflow", "outflow", "amount", "premium"):
        raise ValueError("sort must be one of inflow, outflow, amount, premium")
    if category not in ("all", "broad", "sector", "theme", "cross_border", "bond_gold", "other"):
        raise ValueError("invalid ETF category")

    path = (db_path or default_cockpit_db_path()).resolve()
    if not path.exists():
        return {
            "ready": False,
            "trade_date": trade_date,
            "category": category,
            "sort": sort,
            "items": [],
            "writes_performed": False,
            "llm_calls": 0,
        }

    lim = min(max(limit, 5), 100)
    conn = connect_cockpit_ro(path)
    try:
        # Resolve exact available day <= trade_date that has ETF flow (or price if amount/premium)
        flow_filter = "AND est_net_flow_yuan IS NOT NULL" if sort in ("inflow", "outflow") else ""
        if trade_date:
            d_row = conn.execute(
                f"SELECT MAX(trade_day) AS d FROM etf_daily_flow_panel WHERE trade_day <= ? {flow_filter}",
                (trade_date[:10],),
            ).fetchone()
        else:
            d_row = conn.execute(
                f"SELECT MAX(trade_day) AS d FROM etf_daily_flow_panel WHERE 1=1 {flow_filter}"
            ).fetchone()
        eff_day = d_row["d"] if d_row and d_row["d"] else None
        if not eff_day:
            return {
                "ready": False,
                "trade_date": trade_date,
                "category": category,
                "sort": sort,
                "items": [],
                "writes_performed": False,
                "llm_calls": 0,
            }

        where_parts = ["trade_day = ?"]
        params: list[Any] = [eff_day]
        if category != "all":
            where_parts.append("category = ?")
            params.append(category)
        if sort in ("inflow", "outflow"):
            where_parts.append("est_net_flow_yuan IS NOT NULL")
        elif sort == "premium":
            where_parts.append("premium_rate_pct IS NOT NULL AND COALESCE(amount_yuan, 0) >= 5000000")

        order_map = {
            "inflow": "est_net_flow_yuan DESC",
            "outflow": "est_net_flow_yuan ASC",
            "amount": "COALESCE(amount_yuan, 0) DESC",
            "premium": "ABS(premium_rate_pct) DESC",
        }
        params.append(lim)
        rows = conn.execute(
            f"""
            SELECT trade_day, code, symbol, name, category, close, pct_chg,
                   amount_yuan, shares, shares_change, est_net_flow_yuan,
                   unit_nav, premium_rate_pct
            FROM etf_daily_flow_panel
            WHERE {' AND '.join(where_parts)}
            ORDER BY {order_map[sort]}
            LIMIT ?
            """,
            params,
        ).fetchall()

        return {
            "ready": True,
            "trade_date": eff_day,
            "category": category,
            "sort": sort,
            "items": [dict(r) for r in rows],
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()


def get_capital_leaders(
    *,
    trade_date: str | None = None,
    limit: int = 15,
    qdc_root: Path | None = None,
) -> dict[str, Any]:
    """Zero-copy DuckDB read of single-day margin top buyers/sellers & 9:25 call auction leaders."""
    root = (qdc_root or default_qdc_root()).resolve()
    lim = min(max(limit, 5), 50)
    td = trade_date[:10] if trade_date else None

    margin_day: str | None = None
    margin_top_buy: list[dict[str, Any]] = []
    margin_top_sell: list[dict[str, Any]] = []
    auction_day: str | None = None
    auction_surge: list[dict[str, Any]] = []
    auction_plunge: list[dict[str, Any]] = []

    con = duckdb.connect()
    try:
        # 1. Margin top net buy / net repay
        mg_files = _parquet_candidates_for_date(root, "cn_margin", td)
        if mg_files:
            if td:
                d_row = con.execute(
                    "SELECT MAX(SUBSTR(CAST(trade_date AS VARCHAR), 1, 10)) FROM read_parquet($files, union_by_name=true) "
                    "WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) <= $td",
                    {"files": mg_files, "td": td},
                ).fetchone()
            else:
                d_row = con.execute(
                    "SELECT MAX(SUBSTR(CAST(trade_date AS VARCHAR), 1, 10)) FROM read_parquet($files, union_by_name=true)",
                    {"files": mg_files},
                ).fetchone()
            margin_day = d_row[0] if d_row and d_row[0] else None
            if margin_day:
                base_q = """
                    WITH dedup AS (
                        SELECT
                            CAST(symbol AS VARCHAR) AS code,
                            LAST(name) AS name,
                            MAX(margin_balance) AS margin_balance,
                            MAX(margin_buy_amount) AS margin_buy_amount,
                            MAX(margin_repay_amount) AS margin_repay_amount,
                            MAX(COALESCE(margin_buy_amount, 0) - COALESCE(margin_repay_amount, 0)) AS margin_net_buy
                        FROM read_parquet($files, union_by_name=true)
                        WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) = $day
                        GROUP BY 1
                    )
                    SELECT code, name, margin_balance, margin_buy_amount, margin_repay_amount, margin_net_buy
                    FROM dedup
                    WHERE margin_net_buy IS NOT NULL
                    ORDER BY margin_net_buy {direction}
                    LIMIT $lim
                """
                for direction, target_list in (("DESC", margin_top_buy), ("ASC", margin_top_sell)):
                    rows = con.execute(
                        base_q.format(direction=direction),
                        {"files": mg_files, "day": margin_day, "lim": lim},
                    ).fetchall()
                    for r in rows:
                        target_list.append({
                            "code": str(r[0]).zfill(6),
                            "name": str(r[1] or "").strip(),
                            "margin_balance": _clean_float(r[2], 2),
                            "margin_buy_amount": _clean_float(r[3], 2),
                            "margin_repay_amount": _clean_float(r[4], 2),
                            "margin_net_buy": _clean_float(r[5], 2),
                        })

        # 2. 9:25 Call auction surge (抢筹) & plunge (核按钮)
        auc_files = _parquet_candidates_for_date(root, "cn_auction_1d", td)
        if auc_files:
            if td:
                d_row = con.execute(
                    "SELECT MAX(SUBSTR(CAST(trade_date AS VARCHAR), 1, 10)) FROM read_parquet($files, union_by_name=true) "
                    "WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) <= $td",
                    {"files": auc_files, "td": td},
                ).fetchone()
            else:
                d_row = con.execute(
                    "SELECT MAX(SUBSTR(CAST(trade_date AS VARCHAR), 1, 10)) FROM read_parquet($files, union_by_name=true)",
                    {"files": auc_files},
                ).fetchone()
            auction_day = d_row[0] if d_row and d_row[0] else None
            if auction_day:
                for cond, target_list in (
                    ("auction_change >= 2.0", auction_surge),
                    ("auction_change <= -2.0", auction_plunge),
                ):
                    rows = con.execute(
                        f"""
                        SELECT
                            SPLIT_PART(CAST(symbol AS VARCHAR), '.', 1) AS code,
                            name, auction_price, auction_change, auction_amount,
                            auction_turnover_rate, call_auction_vol_ratio
                        FROM read_parquet($files, union_by_name=true)
                        WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) = $day
                          AND {cond}
                          AND COALESCE(auction_amount, 0) >= 5000000
                        ORDER BY auction_amount DESC
                        LIMIT $lim
                        """,
                        {"files": auc_files, "day": auction_day, "lim": lim},
                    ).fetchall()
                    for r in rows:
                        target_list.append({
                            "code": str(r[0]).zfill(6),
                            "name": str(r[1] or "").strip(),
                            "auction_price": _clean_float(r[2], 2),
                            "auction_change": _clean_float(r[3], 2),
                            "auction_amount": _clean_float(r[4], 2),
                            "auction_turnover_rate": _clean_float(r[5], 2),
                            "vol_ratio": _clean_float(r[6], 2),
                        })
    finally:
        con.close()

    return {
        "margin_trade_day": margin_day,
        "margin_top_buy": margin_top_buy,
        "margin_top_sell": margin_top_sell,
        "auction_trade_day": auction_day,
        "auction_surge": auction_surge,
        "auction_plunge": auction_plunge,
        "writes_performed": False,
        "llm_calls": 0,
    }
