"""DuckDB-powered incremental sync engine for `market_cockpit.sqlite` (Scheme S1).

Reads strictly read-only from `D:\\数据\\QDCData` Parquet partitions and populates
4 compact derived tables in `market_cockpit.sqlite`:
1. `market_daily_macro_panel`
2. `etf_daily_flow_panel`
3. `limit_ladder_daily`
4. `lhb_daily_detail`

Design guarantees:
- Zero writes to `D:\\数据\\QDCData`, `qdc_market.sqlite`, or `serendipity_app.sqlite`.
- Zero LLM calls (`llm_calls=0`).
- Incremental mode automatically rolls back 7 calendar days from the watermark so
  cross-day ratios (promotion rate, prev_limit_up_avg_pct, ETF shares_change) stay exact.
- Gracefully degrades if an individual QDC dataset is missing in an isolated test root.
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

import duckdb

from app.market_cockpit.macro_erp import sync_macro_erp_panel
from app.market_cockpit.store import (
    connect_cockpit_rw,
    default_cockpit_db_path,
    ensure_cockpit_schema,
)
from app.platform_data.sync_engine import default_qdc_root

DEFAULT_BACKFILL_START = "2018-01-01"
INCREMENTAL_OVERLAP_DAYS = 10


def _parquet_files(source_root: Path, dataset: str, since_date: str | None = None) -> list[str]:
    ds_dir = source_root / dataset
    if not ds_dir.exists():
        return []
    files = sorted(ds_dir.rglob("*.parquet"))
    if not files:
        return []
    if not since_date:
        return [f.as_posix() for f in files]

    since_year = int(since_date[:4])
    since_ym = since_date[:7]
    selected: list[str] = []
    for f in files:
        stem = f.stem
        # Always include monolithic files like all.parquet
        if stem == "all" or not re.match(r"^\d{4}", stem):
            selected.append(f.as_posix())
            continue
        if len(stem) == 4 and stem.isdigit():
            if int(stem) >= since_year:
                selected.append(f.as_posix())
        elif len(stem) == 7 and stem[4] == "-":
            if stem >= since_ym:
                selected.append(f.as_posix())
        elif len(stem) >= 10:
            if stem[:10] >= since_date:
                selected.append(f.as_posix())
        else:
            selected.append(f.as_posix())
    return selected


def _fingerprint_files(paths: list[str]) -> str:
    h = hashlib.sha256()
    for p in paths:
        st = Path(p).stat()
        h.update(f"{Path(p).name}:{st.st_size}:{int(st.st_mtime)}|".encode("utf-8"))
    return h.hexdigest()[:16]


def _classify_etf_category(name: str | None) -> str:
    n = str(name or "")
    if any(k in n for k in ("沪深300", "上证50", "中证500", "中证1000", "中证2000", "科创50", "科创100", "创业板", "A500", "A50", "深证100", "上证180", "双创50", "中证A500", "北证")):
        return "broad"
    if any(k in n for k in ("恒生", "纳斯达克", "标普", "日经", "港股", "德国", "法国", "沙特", "东南亚", "中概", "海外", "美国")):
        return "cross_border"
    if any(k in n for k in ("黄金", "国债", "政金债", "城投债", "可转债", "短融", "货币", "豆粕", "有色期货", "能源化工", "现金流")):
        return "bond_gold"
    if any(k in n for k in ("半导体", "芯片", "证券", "券商", "银行", "医药", "医疗", "创新药", "军工", "新能源", "光伏", "电池", "消费", "酒", "红利", "煤炭", "有色", "钢铁", "地产", "传媒", "游戏", "通信", "人工智能", "AI", "计算机", "软件", "机器人", "算力", "电力", "化工", "汽车", "稀土", "黄金股")):
        return "sector"
    return "theme"


def _parse_streak(raw: Any, status: str) -> int:
    if raw is None:
        return 1 if status == "limit_up" else 0
    if isinstance(raw, (int, float)):
        v = int(raw)
        return v if v > 0 else (1 if status == "limit_up" else 0)
    s = str(raw).strip()
    if not s:
        return 1 if status == "limit_up" else 0
    if s.isdigit():
        v = int(s)
        return v if v > 0 else (1 if status == "limit_up" else 0)
    if "首板" in s:
        return 1
    m_lian = re.search(r"(\d+)\s*连板", s)
    if m_lian:
        return int(m_lian.group(1))
    m_tb = re.search(r"\d+\s*天\s*(\d+)\s*板", s)
    if m_tb:
        return int(m_tb.group(1))
    m_num = re.search(r"(\d+)", s)
    if m_num:
        return int(m_num.group(1))
    return 1 if status == "limit_up" else 0


def _normalize_code6(symbol: str | None) -> str:
    s = str(symbol or "").strip().upper()
    if "." in s:
        s = s.split(".", 1)[0]
    digits = "".join(ch for ch in s if ch.isdigit())
    return digits[-6:].zfill(6) if digits else s[:6]


def _normalize_exchange_symbol(code6: str, exchange: str | None = None, raw_symbol: str | None = None) -> str:
    if raw_symbol and "." in raw_symbol:
        base, suf = raw_symbol.strip().upper().split(".", 1)
        if suf in ("SH", "XSHG"):
            return f"{base}.XSHG"
        if suf in ("SZ", "XSHE"):
            return f"{base}.XSHE"
        if suf in ("BJ", "XBSE"):
            return f"{base}.XBSE"
    ex = str(exchange or "").strip().upper()
    if ex in ("SSE", "SH", "XSHG"):
        return f"{code6}.XSHG"
    if ex in ("SZSE", "SZ", "XSHE"):
        return f"{code6}.XSHE"
    if ex in ("BSE", "BJ", "XBSE"):
        return f"{code6}.XBSE"
    if code6.startswith(("6", "5", "9")):
        return f"{code6}.XSHG"
    if code6.startswith(("8", "4")):
        return f"{code6}.XBSE"
    return f"{code6}.XSHE"


def _effective_since_date(conn, dataset: str, explicit_since: str | None, full: bool) -> str:
    if full:
        return explicit_since or DEFAULT_BACKFILL_START
    if explicit_since:
        return explicit_since
    row = conn.execute(
        "SELECT last_trade_day FROM cockpit_sync_watermark WHERE dataset = ?",
        (dataset,),
    ).fetchone()
    if row and row["last_trade_day"]:
        try:
            d = date.fromisoformat(str(row["last_trade_day"])[:10])
            return (d - timedelta(days=INCREMENTAL_OVERLAP_DAYS)).isoformat()
        except ValueError:
            pass
    return DEFAULT_BACKFILL_START


def _upsert_watermark(conn, dataset: str, table: str, fp: str) -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    row = conn.execute(
        f"SELECT MIN(trade_day) AS mn, MAX(trade_day) AS mx, COUNT(*) AS cnt FROM {table}"
    ).fetchone()
    first_d = row["mn"] if row else None
    last_d = row["mx"] if row else None
    cnt = int(row["cnt"] or 0) if row else 0
    conn.execute(
        """
        INSERT INTO cockpit_sync_watermark (dataset, first_trade_day, last_trade_day, row_count, source_fingerprint, synced_at_utc)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(dataset) DO UPDATE SET
            first_trade_day = excluded.first_trade_day,
            last_trade_day = excluded.last_trade_day,
            row_count = excluded.row_count,
            source_fingerprint = excluded.source_fingerprint,
            synced_at_utc = excluded.synced_at_utc
        """,
        (dataset, first_d, last_d, cnt, fp, now_utc),
    )
    return {"first_trade_day": first_d, "last_trade_day": last_d, "row_count": cnt}


def _merge_macro_rows(conn, rows_by_day: dict[str, dict[str, Any]]) -> int:
    if not rows_by_day:
        return 0
    # Ensure trade_day exists first, then update supplied columns cleanly without wiping other dataset columns.
    all_cols = [
        "total_amount_yuan", "up_count", "down_count", "flat_count",
        "main_net_inflow", "mega_net_inflow", "large_net_inflow", "mid_net_inflow", "small_net_inflow", "mainflow_stock_count",
        "margin_balance", "margin_buy_amount", "margin_repay_amount", "margin_net_buy", "short_sell_balance", "margin_total_balance",
        "north_value", "north_metric", "north_unit", "south_net_buy_hkd", "south_cumulative_net_buy_hkd",
        "avg_winner_rate", "chips_low_pct", "chips_high_pct", "chips_stock_count",
        "above_ma20_pct", "above_ma60_pct", "macd_golden_pct", "kdj_oversold_pct", "kdj_overbought_pct", "tech_stock_count",
        "limit_up_count", "limit_down_count", "touched_up_count", "broken_board_count", "broken_board_rate",
        "max_streak", "streak_2_plus_count", "promotion_1_to_2_rate", "promotion_2_to_3_rate",
        "prev_limit_up_avg_pct", "limit_order_total_yuan",
        "auction_total_amount", "auction_surge_count", "auction_plunge_count",
        "opt_atm_iv_300", "opt_atm_iv_50", "opt_atm_iv_1000",
    ]
    conn.executemany(
        "INSERT OR IGNORE INTO market_daily_macro_panel (trade_day) VALUES (?)",
        [(d,) for d in rows_by_day.keys()],
    )
    # Group updates by column signature for fast executemany
    by_sig: dict[tuple[str, ...], list[tuple[Any, ...]]] = {}
    for day, vals in rows_by_day.items():
        present = tuple(c for c in all_cols if c in vals)
        if not present:
            continue
        by_sig.setdefault(present, []).append(tuple(vals[c] for c in present) + (day,))
    for cols, params in by_sig.items():
        set_clause = ", ".join(f"{c} = ?" for c in cols)
        conn.executemany(
            f"UPDATE market_daily_macro_panel SET {set_clause} WHERE trade_day = ?",
            params,
        )
    return len(rows_by_day)


def _sync_macro_panel(con: duckdb.DuckDBPyConnection, conn, source_root: Path, since_date: str) -> dict[str, Any]:
    t0 = perf_counter()
    merged: dict[str, dict[str, Any]] = {}
    fingerprints: list[str] = []
    sources_synced: list[str] = []

    def put(day: str, **kwargs: Any) -> None:
        if not day or len(day) < 10:
            return
        d = day[:10]
        if d < since_date:
            return
        bucket = merged.setdefault(d, {})
        bucket.update(kwargs)

    # 1. cn_daily_full -> total_amount_yuan, up/down/flat counts
    daily_files = _parquet_files(source_root, "cn_daily_full", since_date)
    if daily_files:
        fingerprints.append(_fingerprint_files(daily_files))
        sources_synced.append("cn_daily_full")
        q = """
            WITH raw AS (
                SELECT
                    strftime(to_timestamp(ts / 1000.0) + INTERVAL 8 HOUR, '%Y-%m-%d') AS trade_day,
                    symbol, close, amount
                FROM read_parquet($files, union_by_name=true)
                WHERE close IS NOT NULL AND ts IS NOT NULL
            ),
            lagged AS (
                SELECT trade_day, symbol, close, amount,
                       LAG(close) OVER (PARTITION BY symbol ORDER BY trade_day) AS prev_close
                FROM raw
            )
            SELECT
                trade_day,
                SUM(amount) AS total_amount_yuan,
                SUM(CASE WHEN prev_close > 0 AND close > prev_close THEN 1 ELSE 0 END) AS up_count,
                SUM(CASE WHEN prev_close > 0 AND close < prev_close THEN 1 ELSE 0 END) AS down_count,
                SUM(CASE WHEN prev_close > 0 AND close = prev_close THEN 1 ELSE 0 END) AS flat_count
            FROM lagged
            WHERE trade_day >= $since
            GROUP BY trade_day
        """
        for r in con.execute(q, {"files": daily_files, "since": since_date}).fetchall():
            put(r[0], total_amount_yuan=r[1], up_count=r[2], down_count=r[3], flat_count=r[4])

    # 2. cn_mainflow_1d -> main/mega/large/mid/small net inflow (source unit: 万元 -> convert to 元)
    mf_files = _parquet_files(source_root, "cn_mainflow_1d", since_date)
    if mf_files:
        fingerprints.append(_fingerprint_files(mf_files))
        sources_synced.append("cn_mainflow_1d")
        q = """
            SELECT
                SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                SUM(today_main_net_inflow) * 10000.0 AS main_net,
                SUM(today_mega_order_net_inflow) * 10000.0 AS mega_net,
                SUM(today_large_order_net_inflow) * 10000.0 AS large_net,
                SUM(today_mid_order_net_inflow) * 10000.0 AS mid_net,
                SUM(today_small_order_net_inflow) * 10000.0 AS small_net,
                COUNT(*) AS cnt
            FROM read_parquet($files, union_by_name=true)
            WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) >= $since
            GROUP BY 1
        """
        for r in con.execute(q, {"files": mf_files, "since": since_date}).fetchall():
            put(
                r[0],
                main_net_inflow=r[1],
                mega_net_inflow=r[2],
                large_net_inflow=r[3],
                mid_net_inflow=r[4],
                small_net_inflow=r[5],
                mainflow_stock_count=int(r[6] or 0),
            )

    # 3. cn_margin -> margin balance & net buy
    margin_files = _parquet_files(source_root, "cn_margin", since_date)
    if margin_files:
        fingerprints.append(_fingerprint_files(margin_files))
        sources_synced.append("cn_margin")
        q = """
            WITH dedup AS (
                SELECT
                    SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                    symbol,
                    MAX(margin_balance) AS margin_balance,
                    MAX(margin_buy_amount) AS margin_buy_amount,
                    MAX(margin_repay_amount) AS margin_repay_amount,
                    MAX(short_sell_balance) AS short_sell_balance,
                    MAX(margin_total_balance) AS margin_total_balance
                FROM read_parquet($files, union_by_name=true)
                WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) >= $since
                GROUP BY 1, 2
            )
            SELECT
                trade_day,
                SUM(margin_balance),
                SUM(margin_buy_amount),
                SUM(margin_repay_amount),
                SUM(COALESCE(margin_buy_amount, 0) - COALESCE(margin_repay_amount, 0)),
                SUM(short_sell_balance),
                SUM(margin_total_balance)
            FROM dedup
            GROUP BY 1
        """
        for r in con.execute(q, {"files": margin_files, "since": since_date}).fetchall():
            put(
                r[0],
                margin_balance=r[1],
                margin_buy_amount=r[2],
                margin_repay_amount=r[3],
                margin_net_buy=r[4],
                short_sell_balance=r[5],
                margin_total_balance=r[6],
            )

    # 4. cn_hsgt -> ADR-04 honest north/south split
    hsgt_files = _parquet_files(source_root, "cn_hsgt", None)
    if hsgt_files:
        fingerprints.append(_fingerprint_files(hsgt_files))
        sources_synced.append("cn_hsgt")
        # Prefer all.parquet if present to avoid duplicate rows across yearly + all
        hsgt_target = [f for f in hsgt_files if Path(f).name == "all.parquet"] or hsgt_files
        q = """
            SELECT
                SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                LAST(CASE WHEN north_metric = 'turnover' THEN north_turnover_cny
                          WHEN north_net_buy_cny IS NOT NULL THEN north_net_buy_cny
                          ELSE north_money END) AS north_val,
                LAST(COALESCE(north_metric, 'net_buy')) AS north_metric,
                LAST(COALESCE(north_unit, 'CNY_100million')) AS north_unit,
                LAST(COALESCE(south_net_buy_hkd, south_money)) AS south_net,
                LAST(south_cumulative_net_buy_hkd) AS south_cum
            FROM read_parquet($files, union_by_name=true)
            WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) >= $since
            GROUP BY 1
        """
        for r in con.execute(q, {"files": hsgt_target, "since": since_date}).fetchall():
            put(
                r[0],
                north_value=r[1],
                north_metric=r[2],
                north_unit=r[3],
                south_net_buy_hkd=r[4],
                south_cumulative_net_buy_hkd=r[5],
            )

    # 5. cn_chips -> market-wide avg winner_rate & low/high bands
    chips_files = _parquet_files(source_root, "cn_chips", since_date)
    if chips_files:
        fingerprints.append(_fingerprint_files(chips_files))
        sources_synced.append("cn_chips")
        q = """
            SELECT
                SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                AVG(winner_rate) AS avg_wr,
                100.0 * AVG(CASE WHEN winner_rate < 10.0 THEN 1.0 ELSE 0.0 END) AS low_pct,
                100.0 * AVG(CASE WHEN winner_rate > 90.0 THEN 1.0 ELSE 0.0 END) AS high_pct,
                COUNT(*) AS cnt
            FROM read_parquet($files, union_by_name=true)
            WHERE winner_rate IS NOT NULL
              AND SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) >= $since
            GROUP BY 1
        """
        for r in con.execute(q, {"files": chips_files, "since": since_date}).fetchall():
            # winner_rate in QDC cn_chips can be 0..100 or 0..1; normalize to 0..100 cleanly
            avg_wr = float(r[1]) if r[1] is not None else None
            low_p = float(r[2]) if r[2] is not None else None
            high_p = float(r[3]) if r[3] is not None else None
            if avg_wr is not None and avg_wr <= 1.0:
                avg_wr *= 100.0
            put(
                r[0],
                avg_winner_rate=round(avg_wr, 2) if avg_wr is not None else None,
                chips_low_pct=round(low_p, 2) if low_p is not None else None,
                chips_high_pct=round(high_p, 2) if high_p is not None else None,
                chips_stock_count=int(r[4] or 0),
            )

    # 6. cn_tech_calc -> MA20/MA60 breadth, MACD golden, KDJ oversold/overbought
    tech_files = _parquet_files(source_root, "cn_tech_calc", since_date)
    if tech_files:
        fingerprints.append(_fingerprint_files(tech_files))
        sources_synced.append("cn_tech_calc")
        q = """
            SELECT
                SUBSTR(CAST(d AS VARCHAR), 1, 10) AS trade_day,
                100.0 * AVG(CASE WHEN close IS NOT NULL AND MA_20 IS NOT NULL AND close > MA_20 THEN 1.0 WHEN MA_20 IS NOT NULL THEN 0.0 ELSE NULL END) AS above_ma20,
                100.0 * AVG(CASE WHEN close IS NOT NULL AND MA_60 IS NOT NULL AND close > MA_60 THEN 1.0 WHEN MA_60 IS NOT NULL THEN 0.0 ELSE NULL END) AS above_ma60,
                100.0 * AVG(CASE WHEN MACD_DIF IS NOT NULL AND MACD_DEA IS NOT NULL AND MACD_DIF > MACD_DEA THEN 1.0 WHEN MACD_DIF IS NOT NULL AND MACD_DEA IS NOT NULL THEN 0.0 ELSE NULL END) AS macd_golden,
                100.0 * AVG(CASE WHEN KDJ_J IS NOT NULL AND KDJ_J < 20.0 THEN 1.0 WHEN KDJ_J IS NOT NULL THEN 0.0 ELSE NULL END) AS kdj_low,
                100.0 * AVG(CASE WHEN KDJ_J IS NOT NULL AND KDJ_J > 80.0 THEN 1.0 WHEN KDJ_J IS NOT NULL THEN 0.0 ELSE NULL END) AS kdj_high,
                COUNT(*) AS cnt
            FROM read_parquet($files, union_by_name=true)
            WHERE SUBSTR(CAST(d AS VARCHAR), 1, 10) >= $since
            GROUP BY 1
        """
        for r in con.execute(q, {"files": tech_files, "since": since_date}).fetchall():
            put(
                r[0],
                above_ma20_pct=round(float(r[1]), 2) if r[1] is not None else None,
                above_ma60_pct=round(float(r[2]), 2) if r[2] is not None else None,
                macd_golden_pct=round(float(r[3]), 2) if r[3] is not None else None,
                kdj_oversold_pct=round(float(r[4]), 2) if r[4] is not None else None,
                kdj_overbought_pct=round(float(r[5]), 2) if r[5] is not None else None,
                tech_stock_count=int(r[6] or 0),
            )

    # 7. cn_limit_flag -> exact limit up / down / touched / broken / prev_limit_up_avg_pct
    lf_files = _parquet_files(source_root, "cn_limit_flag", since_date)
    if lf_files:
        fingerprints.append(_fingerprint_files(lf_files))
        sources_synced.append("cn_limit_flag")
        q = """
            WITH base AS (
                SELECT
                    SUBSTR(CAST(date AS VARCHAR), 1, 10) AS trade_day,
                    symbol,
                    COALESCE(close_limit_up, false) AS lu,
                    COALESCE(close_limit_down, false) AS ld,
                    COALESCE(touched_up, false) AS tu,
                    pct_chg
                FROM read_parquet($files, union_by_name=true)
            ),
            lagged AS (
                SELECT
                    trade_day, symbol, lu, ld, tu, pct_chg,
                    LAG(lu) OVER (PARTITION BY symbol ORDER BY trade_day) AS prev_lu
                FROM base
            )
            SELECT
                trade_day,
                SUM(CASE WHEN lu THEN 1 ELSE 0 END) AS lu_cnt,
                SUM(CASE WHEN ld THEN 1 ELSE 0 END) AS ld_cnt,
                SUM(CASE WHEN tu THEN 1 ELSE 0 END) AS tu_cnt,
                SUM(CASE WHEN tu AND NOT lu THEN 1 ELSE 0 END) AS broken_cnt,
                AVG(CASE WHEN prev_lu AND pct_chg IS NOT NULL THEN pct_chg ELSE NULL END) AS prev_lu_avg_pct
            FROM lagged
            WHERE trade_day >= $since
            GROUP BY 1
        """
        for r in con.execute(q, {"files": lf_files, "since": since_date}).fetchall():
            lu_cnt = int(r[1] or 0)
            ld_cnt = int(r[2] or 0)
            tu_cnt = int(r[3] or 0)
            broken_cnt = int(r[4] or 0)
            denom = lu_cnt + broken_cnt
            broken_rate = round(broken_cnt / denom * 100.0, 2) if denom > 0 else 0.0
            prev_avg = float(r[5]) if r[5] is not None else None
            # pct_chg in cn_limit_flag is ratio (e.g. 0.035) or pct (3.5) -> normalize cleanly
            if prev_avg is not None and abs(prev_avg) < 0.35:
                prev_avg *= 100.0
            put(
                r[0],
                limit_up_count=lu_cnt,
                limit_down_count=ld_cnt,
                touched_up_count=tu_cnt,
                broken_board_count=broken_cnt,
                broken_board_rate=broken_rate,
                prev_limit_up_avg_pct=round(prev_avg, 2) if prev_avg is not None else None,
            )

    # 8. cn_auction_1d -> 9:25 call auction total amount & surge/plunge counts
    auc_files = _parquet_files(source_root, "cn_auction_1d", since_date)
    if auc_files:
        fingerprints.append(_fingerprint_files(auc_files))
        sources_synced.append("cn_auction_1d")
        q = """
            SELECT
                SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                SUM(auction_amount) AS total_auc,
                SUM(CASE WHEN auction_change >= 3.0 THEN 1 ELSE 0 END) AS surge_cnt,
                SUM(CASE WHEN auction_change <= -3.0 THEN 1 ELSE 0 END) AS plunge_cnt
            FROM read_parquet($files, union_by_name=true)
            WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) >= $since
            GROUP BY 1
        """
        for r in con.execute(q, {"files": auc_files, "since": since_date}).fetchall():
            put(
                r[0],
                auction_total_amount=r[1],
                auction_surge_count=int(r[2] or 0),
                auction_plunge_count=int(r[3] or 0),
            )

    # 9. cn_opt_index_1d -> median IV for 300 (IO), 50 (HO), 1000 (MO)
    opt_files = _parquet_files(source_root, "cn_opt_index_1d", since_date)
    if opt_files:
        fingerprints.append(_fingerprint_files(opt_files))
        sources_synced.append("cn_opt_index_1d")
        q = """
            SELECT
                SUBSTR(CAST(date AS VARCHAR), 1, 10) AS trade_day,
                MEDIAN(CASE WHEN variety = 'IO' AND iv > 0 AND iv < 2.0 THEN iv ELSE NULL END) AS iv300,
                MEDIAN(CASE WHEN variety = 'HO' AND iv > 0 AND iv < 2.0 THEN iv ELSE NULL END) AS iv50,
                MEDIAN(CASE WHEN variety = 'MO' AND iv > 0 AND iv < 2.0 THEN iv ELSE NULL END) AS iv1000
            FROM read_parquet($files, union_by_name=true)
            WHERE SUBSTR(CAST(date AS VARCHAR), 1, 10) >= $since
            GROUP BY 1
        """
        for r in con.execute(q, {"files": opt_files, "since": since_date}).fetchall():
            put(
                r[0],
                opt_atm_iv_300=round(float(r[1]) * 100.0, 2) if r[1] is not None else None,
                opt_atm_iv_50=round(float(r[2]) * 100.0, 2) if r[2] is not None else None,
                opt_atm_iv_1000=round(float(r[3]) * 100.0, 2) if r[3] is not None else None,
            )

    updated = _merge_macro_rows(conn, merged)
    conn.commit()
    wm = _upsert_watermark(conn, "market_daily_macro_panel", "market_daily_macro_panel", "|".join(fingerprints)[:64])
    conn.commit()
    return {
        "status": "succeeded" if sources_synced else "empty",
        "sources": sources_synced,
        "days_updated": updated,
        "elapsed_seconds": round(perf_counter() - t0, 3),
        **wm,
    }


def _sync_etf_flow_panel(con: duckdb.DuckDBPyConnection, conn, source_root: Path, since_date: str) -> dict[str, Any]:
    t0 = perf_counter()
    # Include extra lookback days so LAG(shares) works on boundary
    lookback_date = (date.fromisoformat(since_date) - timedelta(days=15)).isoformat()
    etf_1d_files = _parquet_files(source_root, "cn_etf_1d", lookback_date)
    imai_etf_files = _parquet_files(source_root, "imai_etf", lookback_date)
    nav_files = _parquet_files(source_root, "cn_etf_nav", lookback_date)
    if not etf_1d_files:
        return {"status": "empty", "rows_updated": 0, "elapsed_seconds": round(perf_counter() - t0, 3)}

    fp = _fingerprint_files(etf_1d_files + imai_etf_files + nav_files)
    ctes = [
        """
        v_etf_px AS (
            SELECT
                strftime(to_timestamp(ts / 1000.0) + INTERVAL 8 HOUR, '%Y-%m-%d') AS trade_day,
                SPLIT_PART(symbol, '.', 1) AS code,
                symbol,
                close,
                amount,
                LAG(close) OVER (PARTITION BY symbol ORDER BY ts) AS prev_close
            FROM read_parquet($px_files, union_by_name=true)
            WHERE close IS NOT NULL AND ts IS NOT NULL
        )
        """
    ]
    params: dict[str, Any] = {"px_files": etf_1d_files, "since": since_date}
    if imai_etf_files:
        ctes.append(
            """
            v_etf_sh AS (
                SELECT
                    SUBSTR(CAST(date AS VARCHAR), 1, 10) AS trade_day,
                    CAST(code AS VARCHAR) AS code,
                    LAST(name) AS name,
                    LAST(exchange) AS exchange,
                    LAST(etf_type) AS etf_type,
                    MAX(shares) AS shares
                FROM read_parquet($sh_files, union_by_name=true)
                GROUP BY 1, 2
            ),
            v_etf_sh_lag AS (
                SELECT
                    trade_day, code, name, exchange, etf_type, shares,
                    shares - LAG(shares) OVER (PARTITION BY code ORDER BY trade_day) AS shares_change
                FROM v_etf_sh
            )
            """
        )
        params["sh_files"] = imai_etf_files
    else:
        ctes.append(
            """
            v_etf_sh_lag AS (
                SELECT NULL::VARCHAR AS trade_day, NULL::VARCHAR AS code, NULL::VARCHAR AS name,
                       NULL::VARCHAR AS exchange, NULL::VARCHAR AS etf_type,
                       NULL::DOUBLE AS shares, NULL::DOUBLE AS shares_change
                WHERE 1=0
            )
            """
        )

    if nav_files:
        ctes.append(
            """
            v_etf_nav AS (
                SELECT
                    SUBSTR(CAST(date AS VARCHAR), 1, 10) AS trade_day,
                    CAST(code AS VARCHAR) AS code,
                    LAST(fund_name) AS fund_name,
                    AVG(unit_nav) AS unit_nav
                FROM read_parquet($nav_files, union_by_name=true)
                GROUP BY 1, 2
            )
            """
        )
        params["nav_files"] = nav_files
    else:
        ctes.append(
            """
            v_etf_nav AS (
                SELECT NULL::VARCHAR AS trade_day, NULL::VARCHAR AS code,
                       NULL::VARCHAR AS fund_name, NULL::DOUBLE AS unit_nav
                WHERE 1=0
            )
            """
        )

    sql = (
        "WITH " + ",\n".join(ctes) + """
        SELECT
            p.trade_day,
            p.code,
            p.symbol,
            COALESCE(s.name, n.fund_name, p.code) AS name,
            s.exchange,
            s.etf_type,
            p.close,
            CASE WHEN p.prev_close > 0 THEN (p.close - p.prev_close) / p.prev_close * 100.0 ELSE NULL END AS pct_chg,
            p.amount,
            s.shares,
            s.shares_change,
            CASE WHEN s.shares_change IS NOT NULL AND p.close IS NOT NULL THEN s.shares_change * p.close ELSE NULL END AS est_net_flow,
            n.unit_nav,
            CASE WHEN n.unit_nav > 0 AND p.close IS NOT NULL THEN (p.close - n.unit_nav) / n.unit_nav * 100.0 ELSE NULL END AS prem_pct
        FROM v_etf_px p
        LEFT JOIN v_etf_sh_lag s ON p.trade_day = s.trade_day AND p.code = s.code
        LEFT JOIN v_etf_nav n ON p.trade_day = n.trade_day AND p.code = n.code
        WHERE p.trade_day >= $since
        """
    )
    rows = con.execute(sql, params).fetchall()

    payload = [
        (
            r[0], r[1], r[2], r[3], r[4], r[5], _classify_etf_category(r[3]),
            r[6], round(float(r[7]), 2) if r[7] is not None else None,
            r[8], r[9], r[10], r[11], r[12],
            round(float(r[13]), 3) if r[13] is not None else None,
        )
        for r in rows
    ]
    conn.executemany(
        """
        INSERT INTO etf_daily_flow_panel (
            trade_day, code, symbol, name, exchange, etf_type, category,
            close, pct_chg, amount_yuan, shares, shares_change, est_net_flow_yuan,
            unit_nav, premium_rate_pct
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(trade_day, code) DO UPDATE SET
            symbol = excluded.symbol,
            name = excluded.name,
            exchange = excluded.exchange,
            etf_type = excluded.etf_type,
            category = excluded.category,
            close = excluded.close,
            pct_chg = excluded.pct_chg,
            amount_yuan = excluded.amount_yuan,
            shares = excluded.shares,
            shares_change = excluded.shares_change,
            est_net_flow_yuan = excluded.est_net_flow_yuan,
            unit_nav = excluded.unit_nav,
            premium_rate_pct = excluded.premium_rate_pct
        """,
        payload,
    )
    conn.commit()
    wm = _upsert_watermark(conn, "etf_daily_flow_panel", "etf_daily_flow_panel", fp)
    conn.commit()
    return {
        "status": "succeeded",
        "rows_updated": len(payload),
        "elapsed_seconds": round(perf_counter() - t0, 3),
        **wm,
    }


def _sync_limit_ladder(con: duckdb.DuckDBPyConnection, conn, source_root: Path, since_date: str) -> dict[str, Any]:
    t0 = perf_counter()
    lud_files = _parquet_files(source_root, "cn_limitupdown_1d", since_date)
    ls_files = _parquet_files(source_root, "cn_limit_sentiment", None)
    if not lud_files and not ls_files:
        return {"status": "empty", "rows_updated": 0, "elapsed_seconds": round(perf_counter() - t0, 3)}

    fp = _fingerprint_files(lud_files + ls_files)
    # 1. Load cn_limitupdown_1d
    ladder_map: dict[tuple[str, str], dict[str, Any]] = {}
    if lud_files:
        q = """
            SELECT
                SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                symbol, name, tag, limit_up_streak, limit_up_time, last_limit_up_time,
                open_times, order_block, amount, turnover_rate, pct_chg,
                auction_chg, auction_amount, main_net_amount, sector
            FROM read_parquet($files, union_by_name=true)
            WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) >= $since
        """
        for r in con.execute(q, {"files": lud_files, "since": since_date}).fetchall():
            day = r[0]
            code6 = _normalize_code6(r[1])
            sym = _normalize_exchange_symbol(code6, raw_symbol=r[1])
            tag = str(r[3] or "")
            if "跌停" in tag:
                st = "limit_down"
            elif "炸板" in tag or "曾涨停" in tag or "撬板" in tag:
                st = "broken"
            else:
                st = "limit_up"
            streak = _parse_streak(r[4], st)
            ladder_map[(day, sym)] = {
                "trade_day": day,
                "symbol": sym,
                "code6": code6,
                "name": str(r[2] or "").strip(),
                "status": st,
                "streak": streak,
                "first_limit_time": r[5],
                "last_limit_time": r[6],
                "open_times": int(r[7]) if r[7] is not None else None,
                "limit_order_yuan": float(r[8]) if r[8] is not None else None,
                "amount_yuan": float(r[9]) if r[9] is not None else None,
                "turnover_rate": float(r[10]) if r[10] is not None else None,
                "pct_chg": float(r[11]) if r[11] is not None else None,
                "auction_chg": float(r[12]) if r[12] is not None else None,
                "auction_amount_yuan": float(r[13]) if r[13] is not None else None,
                "main_net_amount_yuan": float(r[14]) if r[14] is not None else None,
                "sector": r[15],
                "theme": None,
                "reason": None,
            }

    # 2. Enrich with cn_limit_sentiment (reason / theme / limit_order / broken boards)
    if ls_files:
        ls_target = [f for f in ls_files if Path(f).name == "all.parquet"] or ls_files
        q = """
            SELECT
                SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                ts_code, name, tag, status, lu_time, last_time,
                lu_desc, theme, limit_order, amount, turnover_rate, net_change
            FROM read_parquet($files, union_by_name=true)
            WHERE SUBSTR(CAST(trade_date AS VARCHAR), 1, 10) >= $since
        """
        for r in con.execute(q, {"files": ls_target, "since": since_date}).fetchall():
            day = r[0]
            code6 = _normalize_code6(r[1])
            sym = _normalize_exchange_symbol(code6, raw_symbol=r[1])
            tag = str(r[3] or "")
            st_text = str(r[4] or "")
            existing = ladder_map.get((day, sym))
            if existing:
                if not existing["reason"] and r[7]:
                    existing["reason"] = str(r[7])
                if not existing["theme"] and r[8]:
                    existing["theme"] = str(r[8])
                if existing["limit_order_yuan"] is None and r[9] is not None:
                    existing["limit_order_yuan"] = float(r[9])
                if not existing["first_limit_time"] and r[5]:
                    existing["first_limit_time"] = str(r[5])
                if not existing["last_limit_time"] and r[6]:
                    existing["last_limit_time"] = str(r[6])
            else:
                nm = str(r[2] or "").strip()
                if not nm:
                    continue
                if "跌停" in tag or "跌停" in st_text:
                    st = "limit_down"
                elif "炸板" in tag or "炸板" in st_text:
                    st = "broken"
                elif "涨停" in tag or "连板" in st_text or "首板" in st_text:
                    st = "limit_up"
                else:
                    continue
                m = re.search(r"(\d+)\s*连板", st_text)
                streak = int(m.group(1)) if m else (1 if st == "limit_up" else 0)
                ladder_map[(day, sym)] = {
                    "trade_day": day,
                    "symbol": sym,
                    "code6": code6,
                    "name": nm,
                    "status": st,
                    "streak": streak,
                    "first_limit_time": r[5],
                    "last_limit_time": r[6],
                    "open_times": None,
                    "limit_order_yuan": float(r[9]) if r[9] is not None else None,
                    "amount_yuan": float(r[10]) if r[10] is not None else None,
                    "turnover_rate": float(r[11]) if r[11] is not None else None,
                    "pct_chg": None,
                    "auction_chg": None,
                    "auction_amount_yuan": None,
                    "main_net_amount_yuan": float(r[12]) if r[12] is not None else None,
                    "sector": r[7],
                    "theme": r[8],
                    "reason": r[7],
                }

    payload = [
        (
            v["trade_day"], v["symbol"], v["code6"], v["name"], v["status"], v["streak"],
            v["first_limit_time"], v["last_limit_time"], v["open_times"],
            v["limit_order_yuan"], v["amount_yuan"], v["turnover_rate"], v["pct_chg"],
            v["auction_chg"], v["auction_amount_yuan"], v["main_net_amount_yuan"],
            v["sector"], v["theme"], v["reason"],
        )
        for v in ladder_map.values()
    ]
    conn.executemany(
        """
        INSERT INTO limit_ladder_daily (
            trade_day, symbol, code6, name, status, streak,
            first_limit_time, last_limit_time, open_times,
            limit_order_yuan, amount_yuan, turnover_rate, pct_chg,
            auction_chg, auction_amount_yuan, main_net_amount_yuan,
            sector, theme, reason
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(trade_day, symbol) DO UPDATE SET
            name = excluded.name,
            status = excluded.status,
            streak = excluded.streak,
            first_limit_time = COALESCE(excluded.first_limit_time, limit_ladder_daily.first_limit_time),
            last_limit_time = COALESCE(excluded.last_limit_time, limit_ladder_daily.last_limit_time),
            open_times = COALESCE(excluded.open_times, limit_ladder_daily.open_times),
            limit_order_yuan = COALESCE(excluded.limit_order_yuan, limit_ladder_daily.limit_order_yuan),
            amount_yuan = COALESCE(excluded.amount_yuan, limit_ladder_daily.amount_yuan),
            turnover_rate = COALESCE(excluded.turnover_rate, limit_ladder_daily.turnover_rate),
            pct_chg = COALESCE(excluded.pct_chg, limit_ladder_daily.pct_chg),
            auction_chg = COALESCE(excluded.auction_chg, limit_ladder_daily.auction_chg),
            auction_amount_yuan = COALESCE(excluded.auction_amount_yuan, limit_ladder_daily.auction_amount_yuan),
            main_net_amount_yuan = COALESCE(excluded.main_net_amount_yuan, limit_ladder_daily.main_net_amount_yuan),
            sector = COALESCE(excluded.sector, limit_ladder_daily.sector),
            theme = COALESCE(excluded.theme, limit_ladder_daily.theme),
            reason = COALESCE(excluded.reason, limit_ladder_daily.reason)
        """,
        payload,
    )
    conn.commit()

    # Roll up streak metrics & promotion rates back into market_daily_macro_panel
    agg_rows = conn.execute(
        """
        SELECT
            trade_day,
            MAX(CASE WHEN status = 'limit_up' THEN streak ELSE 0 END) AS max_streak,
            SUM(CASE WHEN status = 'limit_up' AND streak >= 2 THEN 1 ELSE 0 END) AS s2_plus,
            SUM(CASE WHEN status = 'limit_up' AND streak = 1 THEN 1 ELSE 0 END) AS s1_cnt,
            SUM(CASE WHEN status = 'limit_up' AND streak = 2 THEN 1 ELSE 0 END) AS s2_cnt,
            SUM(CASE WHEN status = 'limit_up' AND streak = 3 THEN 1 ELSE 0 END) AS s3_cnt,
            SUM(CASE WHEN status = 'limit_up' THEN COALESCE(limit_order_yuan, 0) ELSE 0 END) AS lo_total
        FROM limit_ladder_daily
        WHERE trade_day >= ?
        GROUP BY trade_day
        ORDER BY trade_day ASC
        """,
        (since_date,),
    ).fetchall()
    macro_updates: dict[str, dict[str, Any]] = {}
    prev_s1 = 0
    prev_s2 = 0
    for r in agg_rows:
        day = r["trade_day"]
        s1 = int(r["s1_cnt"] or 0)
        s2 = int(r["s2_cnt"] or 0)
        s3 = int(r["s3_cnt"] or 0)
        p12 = round(min(100.0, s2 / prev_s1 * 100.0), 1) if prev_s1 > 0 else None
        p23 = round(min(100.0, s3 / prev_s2 * 100.0), 1) if prev_s2 > 0 else None
        macro_updates[day] = {
            "max_streak": int(r["max_streak"] or 0),
            "streak_2_plus_count": int(r["s2_plus"] or 0),
            "promotion_1_to_2_rate": p12,
            "promotion_2_to_3_rate": p23,
            "limit_order_total_yuan": float(r["lo_total"] or 0.0),
        }
        prev_s1 = s1
        prev_s2 = s2
    # Only update days that already have core market data in market_daily_macro_panel
    # so partial/future stray rows in limit_ladder never create empty stub trade_days.
    existing_days = {
        r["trade_day"]
        for r in conn.execute(
            "SELECT trade_day FROM market_daily_macro_panel WHERE total_amount_yuan IS NOT NULL OR main_net_inflow IS NOT NULL"
        ).fetchall()
    }
    filtered_updates = {d: v for d, v in macro_updates.items() if (not existing_days or d in existing_days)}
    _merge_macro_rows(conn, filtered_updates)
    conn.commit()
    wm = _upsert_watermark(conn, "limit_ladder_daily", "limit_ladder_daily", fp)
    conn.commit()
    return {
        "status": "succeeded",
        "rows_updated": len(payload),
        "elapsed_seconds": round(perf_counter() - t0, 3),
        **wm,
    }


def _sync_lhb_detail(con: duckdb.DuckDBPyConnection, conn, source_root: Path, since_date: str) -> dict[str, Any]:
    t0 = perf_counter()
    lhb_files = _parquet_files(source_root, "cn_lhb", since_date)
    if not lhb_files:
        return {"status": "empty", "rows_updated": 0, "elapsed_seconds": round(perf_counter() - t0, 3)}
    fp = _fingerprint_files(lhb_files)
    q = """
        SELECT
            SUBSTR(CAST(rank_date AS VARCHAR), 1, 10) AS trade_day,
            symbol, name, direction, seq_no, broker_branch_name,
            buy_amount, sell_amount, net_amount, type
        FROM read_parquet($files, union_by_name=true)
        WHERE SUBSTR(CAST(rank_date AS VARCHAR), 1, 10) >= $since
          AND broker_branch_name IS NOT NULL
    """
    rows = con.execute(q, {"files": lhb_files, "since": since_date}).fetchall()
    # Replace rows in [since_date, +inf) atomically so reruns are 100% idempotent
    conn.execute("DELETE FROM lhb_daily_detail WHERE trade_day >= ?", (since_date,))
    payload = []
    for r in rows:
        code6 = _normalize_code6(r[1])
        sym = _normalize_exchange_symbol(code6, raw_symbol=r[1])
        branch = str(r[5] or "").strip()
        is_inst = 1 if ("机构专用" in branch or "深股通专用" in branch or "沪股通专用" in branch) else 0
        payload.append((
            r[0], sym, code6, str(r[2] or "").strip(), r[3],
            int(r[4]) if r[4] is not None else None,
            branch, is_inst,
            float(r[6]) if r[6] is not None else None,
            float(r[7]) if r[7] is not None else None,
            float(r[8]) if r[8] is not None else None,
            r[9],
        ))
    conn.executemany(
        """
        INSERT INTO lhb_daily_detail (
            trade_day, symbol, code6, name, direction, seq_no,
            branch_name, is_institution, buy_amount_yuan, sell_amount_yuan,
            net_amount_yuan, lhb_type
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        payload,
    )
    conn.commit()
    wm = _upsert_watermark(conn, "lhb_daily_detail", "lhb_daily_detail", fp)
    conn.commit()
    return {
        "status": "succeeded",
        "rows_updated": len(payload),
        "elapsed_seconds": round(perf_counter() - t0, 3),
        **wm,
    }


def sync_market_cockpit(
    *,
    source_root: Path | None = None,
    db_path: Path | None = None,
    since_date: str | None = None,
    full: bool = False,
) -> dict[str, Any]:
    """Build or incrementally refresh `market_cockpit.sqlite` from read-only QDCData."""
    t0 = perf_counter()
    qdc_root = (source_root or default_qdc_root()).resolve()
    target_db = (db_path or default_cockpit_db_path()).resolve()
    if not qdc_root.exists():
        return {
            "status": "skipped",
            "reason": "qdc_source_root_missing",
            "db_path": str(target_db),
            "llm_calls": 0,
        }

    conn = connect_cockpit_rw(target_db)
    con = duckdb.connect()
    try:
        ensure_cockpit_schema(conn)
        con.execute("PRAGMA threads=4")

        since_macro = _effective_since_date(conn, "market_daily_macro_panel", since_date, full)
        since_etf = _effective_since_date(conn, "etf_daily_flow_panel", since_date, full)
        since_ladder = _effective_since_date(conn, "limit_ladder_daily", since_date, full)
        since_lhb = _effective_since_date(conn, "lhb_daily_detail", since_date, full)
        since_erp = _effective_since_date(conn, "market_macro_erp_panel", since_date, full)

        macro_res = _sync_macro_panel(con, conn, qdc_root, since_macro)
        etf_res = _sync_etf_flow_panel(con, conn, qdc_root, since_etf)
        ladder_res = _sync_limit_ladder(con, conn, qdc_root, since_ladder)
        lhb_res = _sync_lhb_detail(con, conn, qdc_root, since_lhb)
        erp_res = sync_macro_erp_panel(con, conn, qdc_root, since_erp)

        statuses = [
            macro_res["status"],
            etf_res["status"],
            ladder_res["status"],
            lhb_res["status"],
            erp_res["status"],
        ]
        overall = "succeeded" if any(s == "succeeded" for s in statuses) else "empty"
        size_mb = round(target_db.stat().st_size / (1024 * 1024), 2) if target_db.exists() else 0.0
        return {
            "status": overall,
            "db_path": str(target_db),
            "db_size_mb": size_mb,
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
            "tables": {
                "market_daily_macro_panel": macro_res,
                "etf_daily_flow_panel": etf_res,
                "limit_ladder_daily": ladder_res,
                "lhb_daily_detail": lhb_res,
                "market_macro_erp_panel": erp_res,
            },
        }
    finally:
        con.close()
        conn.close()
