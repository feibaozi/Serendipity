"""High-speed read-only query facade for Market Cockpit Terminal (Scheme S1).

Combines:
1. Sub-5ms SQLite `?mode=ro` reads from `market_cockpit.sqlite` (4 pre-aggregated tables).
2. ~11ms zero-copy DuckDB Parquet partition reads from `D:\\数据\\QDCData` for
   multi-timeframe Index/ETF K-lines (`1d`/`1w`/`1M`) and historical 1m/5m intraday replay.

Zero writes (`writes_performed=False`), zero LLM calls (`llm_calls=0`).
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import duckdb

from app.db.connection import get_market_db_path
from app.market_cockpit.store import connect_cockpit_ro, default_cockpit_db_path
from app.platform_data.market_store import connect_ro as connect_market_ro
from app.platform_data.sync_engine import default_qdc_root

SHANGHAI_TZ = timezone(timedelta(hours=8))

CORE_INDICES: tuple[dict[str, str], ...] = (
    {"symbol": "000001.XSHG", "code": "000001", "name": "上证指数", "group": "core_index", "asset_type": "index"},
    {"symbol": "399001.XSHE", "code": "399001", "name": "深证成指", "group": "core_index", "asset_type": "index"},
    {"symbol": "000300.XSHG", "code": "000300", "name": "沪深300", "group": "core_index", "asset_type": "index"},
    {"symbol": "399006.XSHE", "code": "399006", "name": "创业板指", "group": "core_index", "asset_type": "index"},
    {"symbol": "000688.XSHG", "code": "000688", "name": "科创50", "group": "core_index", "asset_type": "index"},
    {"symbol": "000905.XSHG", "code": "000905", "name": "中证500", "group": "core_index", "asset_type": "index"},
    {"symbol": "000852.XSHG", "code": "000852", "name": "中证1000", "group": "core_index", "asset_type": "index"},
    {"symbol": "000016.XSHG", "code": "000016", "name": "上证50", "group": "core_index", "asset_type": "index"},
    {"symbol": "399005.XSHE", "code": "399005", "name": "中小100", "group": "core_index", "asset_type": "index"},
)

FEATURED_ETFS: tuple[dict[str, str], ...] = (
    {"symbol": "510300.XSHG", "code": "510300", "name": "沪深300ETF", "group": "broad_etf", "asset_type": "etf"},
    {"symbol": "510050.XSHG", "code": "510050", "name": "上证50ETF", "group": "broad_etf", "asset_type": "etf"},
    {"symbol": "510500.XSHG", "code": "510500", "name": "中证500ETF", "group": "broad_etf", "asset_type": "etf"},
    {"symbol": "512100.XSHG", "code": "512100", "name": "中证1000ETF", "group": "broad_etf", "asset_type": "etf"},
    {"symbol": "588000.XSHG", "code": "588000", "name": "科创50ETF", "group": "broad_etf", "asset_type": "etf"},
    {"symbol": "159915.XSHE", "code": "159915", "name": "创业板ETF", "group": "broad_etf", "asset_type": "etf"},
    {"symbol": "512480.XSHG", "code": "512480", "name": "半导体ETF", "group": "sector_etf", "asset_type": "etf"},
    {"symbol": "512880.XSHG", "code": "512880", "name": "证券ETF", "group": "sector_etf", "asset_type": "etf"},
    {"symbol": "512010.XSHG", "code": "512010", "name": "医药ETF", "group": "sector_etf", "asset_type": "etf"},
    {"symbol": "512660.XSHG", "code": "512660", "name": "军工ETF", "group": "sector_etf", "asset_type": "etf"},
    {"symbol": "515030.XSHG", "code": "515030", "name": "新能源车ETF", "group": "sector_etf", "asset_type": "etf"},
    {"symbol": "518880.XSHG", "code": "518880", "name": "黄金ETF", "group": "sector_etf", "asset_type": "etf"},
    {"symbol": "513180.XSHG", "code": "513180", "name": "恒生科技ETF", "group": "sector_etf", "asset_type": "etf"},
)

INDEX_SYMBOL_SET = {item["symbol"] for item in CORE_INDICES}
ETF_SYMBOL_SET = {item["symbol"] for item in FEATURED_ETFS}
NAME_BY_SYMBOL = {item["symbol"]: item["name"] for item in (*CORE_INDICES, *FEATURED_ETFS)}

ALLOWED_OVERLAY_FIELDS: dict[str, dict[str, str]] = {
    "total_amount_yuan": {"label": "全市场成交额(元)", "unit": "yuan"},
    "avg_winner_rate": {"label": "全市场筹码获利盘(%)", "unit": "%"},
    "above_ma20_pct": {"label": "站上MA20个股占比(%)", "unit": "%"},
    "above_ma60_pct": {"label": "站上MA60个股占比(%)", "unit": "%"},
    "macd_golden_pct": {"label": "MACD金叉占比(%)", "unit": "%"},
    "main_net_inflow": {"label": "全市场主力净流入(元)", "unit": "yuan"},
    "mega_net_inflow": {"label": "全市场超大单净流入(元)", "unit": "yuan"},
    "margin_net_buy": {"label": "全市场融资净买入(元)", "unit": "yuan"},
    "margin_balance": {"label": "两融余额(元)", "unit": "yuan"},
    "broken_board_rate": {"label": "打板炸板率(%)", "unit": "%"},
    "limit_up_count": {"label": "涨停家数(家)", "unit": "count"},
    "max_streak": {"label": "最高连板高度(板)", "unit": "count"},
    "prev_limit_up_avg_pct": {"label": "昨涨停今日溢价(%)", "unit": "%"},
    "opt_atm_iv_300": {"label": "沪深300期权IV(%)", "unit": "%"},
    "erp_pct": {"label": "沪深300股债ERP(%)", "unit": "%", "table": "market_macro_erp_panel"},
    "cn_10y_yield": {"label": "中债10Y国债收益率(%)", "unit": "%", "table": "market_macro_erp_panel"},
    "cn_us_10y_spread_bp": {"label": "中美10Y国债利差(bp)", "unit": "bp", "table": "market_macro_erp_panel"},
    "us_10y_real_yield": {"label": "美债10Y TIPS实际利率(%)", "unit": "%", "table": "market_macro_erp_panel"},
}


def normalize_qdc_symbol(raw: str, asset_type: str = "auto") -> tuple[str, str]:
    s = str(raw or "").strip().upper()
    if not s:
        raise ValueError("symbol is required")
    if "." in s:
        base, suf = s.split(".", 1)
        if suf in ("SH", "XSHG"):
            sym = f"{base}.XSHG"
        elif suf in ("SZ", "XSHE"):
            sym = f"{base}.XSHE"
        elif suf in ("BJ", "XBSE"):
            sym = f"{base}.XBSE"
        else:
            sym = s
    else:
        code = s.zfill(6)
        if code in {"000001", "000300", "000688", "000905", "000852", "000016"}:
            sym = f"{code}.XSHG"
        elif code.startswith(("5", "6", "9")):
            sym = f"{code}.XSHG"
        elif code.startswith(("399", "15", "16", "00", "30")):
            sym = f"{code}.XSHE"
        else:
            sym = f"{code}.XSHG"

    resolved_type = asset_type
    if resolved_type == "auto":
        code6 = sym.split(".", 1)[0]
        if sym in ETF_SYMBOL_SET or sym.startswith(("51", "56", "58", "159")):
            resolved_type = "etf"
        elif sym in NAME_BY_SYMBOL or sym.startswith("399") or (sym.endswith(".XSHG") and code6.startswith("000")):
            resolved_type = "index"
        elif sym.endswith((".XSHG", ".XSHE", ".XBSE")):
            resolved_type = "stock"
        else:
            resolved_type = "index"
    return sym, resolved_type


def _resolve_intraday_parquet_files(qdc_root: Path, dataset: str, trade_date: str) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    year = trade_date[:4]
    ym = trade_date[:7]
    # 1. Exact daily file (fastest, ~11ms)
    exact = list(ds_dir.rglob(f"{trade_date}.parquet"))
    if exact:
        return [p.as_posix() for p in exact]
    # 2. Monthly file
    monthly = list(ds_dir.rglob(f"{ym}.parquet"))
    if monthly:
        return [p.as_posix() for p in monthly]
    # 3. Yearly file
    yearly = list(ds_dir.rglob(f"{year}.parquet"))
    if yearly:
        return [p.as_posix() for p in yearly]
    # 4. Fallback all.parquet
    all_f = list(ds_dir.rglob("all.parquet"))
    return [p.as_posix() for p in all_f]


BROAD_ETF_TICK_CODES: tuple[str, ...] = ("510300", "510050", "510500", "512100", "588000", "159915")


MAX_BARS_HARD_CAP = 4000
INTRADAY_1M_MAX_DAYS = 20
INTRADAY_HARD_MAX_DAYS = 60
INTRADAY_FLOW_MAX_DAYS = 5

_WARMUP_CALENDAR_DAYS: dict[str, int] = {
    "5m": 15,
    "15m": 35,
    "30m": 65,
    "60m": 120,
    "1d": 150,
    "1w": 550,
    "1M": 2400,
}


def _shift_iso_date(iso_day: str, delta_days: int) -> str:
    dt = datetime.fromisoformat(f"{iso_day[:10]}T00:00:00+08:00") + timedelta(days=delta_days)
    return dt.strftime("%Y-%m-%d")


def _partition_overlaps_window(stem: str, min_day: str | None, max_day: str | None) -> bool:
    if stem == "all":
        return True
    if len(stem) == 10 and stem[4] == "-" and stem[7] == "-":
        p_start, p_end = stem, stem
    elif len(stem) == 7 and stem[4] == "-":
        p_start, p_end = f"{stem}-01", f"{stem}-31"
    elif len(stem) == 4 and stem.isdigit():
        p_start, p_end = f"{stem}-01-01", f"{stem}-12-31"
    else:
        return True
    if max_day and p_start > max_day:
        return False
    if min_day and p_end < min_day:
        return False
    return True


def _resolve_minute_kline_parquet_files(
    qdc_root: Path,
    dataset: str,
    end_date: str | None,
    max_files: int = 35,
    start_date: str | None = None,
) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    files = sorted(ds_dir.rglob("*.parquet"))
    if not files:
        return []
    target_end = end_date[:10] if end_date else None
    target_start = start_date[:10] if start_date else None
    eligible = [
        f for f in files if _partition_overlaps_window(f.stem, target_start, target_end)
    ]
    if not eligible:
        return [f.as_posix() for f in files[-max_files:]]
    return [f.as_posix() for f in eligible[-max_files:]]


def _resolve_series_parquet_files(
    qdc_root: Path,
    dataset: str,
    end_date: str | None,
    lookback_years: int = 15,
    start_date: str | None = None,
) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    files = sorted(ds_dir.rglob("*.parquet"))
    if not files:
        return []
    end_year = int(end_date[:4]) if end_date and len(end_date) >= 4 and end_date[:4].isdigit() else 9999
    if start_date and len(start_date) >= 4 and start_date[:4].isdigit():
        min_year = max(1990, int(start_date[:4]) - 1)
    else:
        min_year = end_year - lookback_years if end_year < 9999 else 2005
    selected: list[str] = []
    for f in files:
        stem = f.stem
        if stem == "all" or not stem[:4].isdigit():
            selected.append(f.as_posix())
            continue
        fy = int(stem[:4])
        if min_year <= fy <= end_year:
            selected.append(f.as_posix())
    return selected or [f.as_posix() for f in files[-12:]]


def _clean_float(val: Any, digits: int = 4) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _compute_technical_indicators(bars: list[dict[str, Any]]) -> None:
    """Enrich OHLCV bars in-place with MA(5/10/20/60), BOLL(20,2), MACD(12,26,9), KDJ(9,3,3), RSI(6,12,24)."""
    closes = [b["close"] for b in bars]
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]
    n = len(bars)

    ema12: float | None = None
    ema26: float | None = None
    dea: float | None = None
    k_val = 50.0
    d_val = 50.0
    rsi_periods = (6, 12, 24)
    rsi_avg_gain: dict[int, float] = {p: 0.0 for p in rsi_periods}
    rsi_avg_loss: dict[int, float] = {p: 0.0 for p in rsi_periods}

    for i in range(n):
        c = closes[i]
        prev_c = closes[i - 1] if i > 0 else None
        bars[i]["pct_chg"] = _clean_float((c - prev_c) / prev_c * 100.0, 2) if prev_c and prev_c > 0 else None

        # Moving averages & Bollinger(20, 2)
        for win, key in ((5, "ma5"), (10, "ma10"), (20, "ma20"), (60, "ma60")):
            if i + 1 >= win:
                slice_c = closes[i + 1 - win : i + 1]
                mean_v = sum(slice_c) / win
                bars[i][key] = _clean_float(mean_v, 3)
                if win == 20:
                    var_v = sum((x - mean_v) ** 2 for x in slice_c) / win
                    std_v = math.sqrt(var_v)
                    bars[i]["boll_mid"] = _clean_float(mean_v, 3)
                    bars[i]["boll_up"] = _clean_float(mean_v + 2.0 * std_v, 3)
                    bars[i]["boll_dn"] = _clean_float(mean_v - 2.0 * std_v, 3)
            else:
                bars[i][key] = None
                if win == 20:
                    bars[i]["boll_mid"] = None
                    bars[i]["boll_up"] = None
                    bars[i]["boll_dn"] = None

        # MACD(12, 26, 9)
        if ema12 is None:
            ema12 = c
            ema26 = c
            dif = 0.0
            dea = 0.0
        else:
            ema12 = ema12 * (11.0 / 13.0) + c * (2.0 / 13.0)
            ema26 = ema26 * (25.0 / 27.0) + c * (2.0 / 27.0)  # type: ignore[operator]
            dif = ema12 - ema26
            dea = (dea or 0.0) * (8.0 / 10.0) + dif * (2.0 / 10.0)
        bars[i]["macd_dif"] = _clean_float(dif, 3)
        bars[i]["macd_dea"] = _clean_float(dea, 3)
        bars[i]["macd_hist"] = _clean_float((dif - dea) * 2.0, 3)

        # KDJ(9, 3, 3)
        lo_win = min(lows[max(0, i - 8) : i + 1])
        hi_win = max(highs[max(0, i - 8) : i + 1])
        rsv = (c - lo_win) / (hi_win - lo_win) * 100.0 if hi_win > lo_win else 50.0
        k_val = (2.0 / 3.0) * k_val + (1.0 / 3.0) * rsv
        d_val = (2.0 / 3.0) * d_val + (1.0 / 3.0) * k_val
        j_val = 3.0 * k_val - 2.0 * d_val
        bars[i]["kdj_k"] = _clean_float(k_val, 2)
        bars[i]["kdj_d"] = _clean_float(d_val, 2)
        bars[i]["kdj_j"] = _clean_float(j_val, 2)

        # RSI(6, 12, 24) - Wilder smoothing
        delta = (c - prev_c) if prev_c is not None else 0.0
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        for p in rsi_periods:
            if i == 0:
                bars[i][f"rsi{p}"] = None
            elif i < p:
                rsi_avg_gain[p] += gain
                rsi_avg_loss[p] += loss
                bars[i][f"rsi{p}"] = None
            elif i == p:
                rsi_avg_gain[p] = (rsi_avg_gain[p] + gain) / p
                rsi_avg_loss[p] = (rsi_avg_loss[p] + loss) / p
                denom = rsi_avg_gain[p] + rsi_avg_loss[p]
                bars[i][f"rsi{p}"] = _clean_float(100.0 * rsi_avg_gain[p] / denom, 2) if denom > 0 else 50.0
            else:
                rsi_avg_gain[p] = (rsi_avg_gain[p] * (p - 1) + gain) / p
                rsi_avg_loss[p] = (rsi_avg_loss[p] * (p - 1) + loss) / p
                denom = rsi_avg_gain[p] + rsi_avg_loss[p]
                bars[i][f"rsi{p}"] = _clean_float(100.0 * rsi_avg_gain[p] / denom, 2) if denom > 0 else 50.0


def get_cockpit_status(db_path: Path | None = None) -> dict[str, Any]:
    path = (db_path or default_cockpit_db_path()).resolve()
    if not path.exists():
        return {
            "ready": False,
            "db_path": str(path),
            "latest_trade_day": None,
            "first_trade_day": None,
            "available_dates_count": 0,
            "recent_dates": [],
            "watermarks": {},
            "writes_performed": False,
            "llm_calls": 0,
        }
    conn = connect_cockpit_ro(path)
    try:
        wm_rows = conn.execute("SELECT * FROM cockpit_sync_watermark ORDER BY dataset").fetchall()
        watermarks = {r["dataset"]: dict(r) for r in wm_rows}
        dates = [
            r["trade_day"]
            for r in conn.execute(
                "SELECT trade_day FROM market_daily_macro_panel "
                "WHERE total_amount_yuan IS NOT NULL OR main_net_inflow IS NOT NULL "
                "ORDER BY trade_day DESC LIMIT 260"
            ).fetchall()
        ]
        bounds = conn.execute(
            "SELECT MIN(trade_day) AS mn, MAX(trade_day) AS mx, COUNT(*) AS cnt "
            "FROM market_daily_macro_panel "
            "WHERE total_amount_yuan IS NOT NULL OR main_net_inflow IS NOT NULL"
        ).fetchone()
        return {
            "ready": bool(dates),
            "db_path": str(path),
            "db_size_mb": round(path.stat().st_size / (1024 * 1024), 2),
            "first_trade_day": bounds["mn"] if bounds else None,
            "latest_trade_day": bounds["mx"] if bounds else None,
            "available_dates_count": int(bounds["cnt"] or 0) if bounds else 0,
            "recent_dates": dates,
            "watermarks": watermarks,
            "overlay_options": [
                {"id": k, **v} for k, v in ALLOWED_OVERLAY_FIELDS.items()
            ],
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()


def get_instrument_catalog(
    *,
    q: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    keyword = str(q or "").strip().upper()
    indices = list(CORE_INDICES)
    etfs = list(FEATURED_ETFS)

    extra_etfs: list[dict[str, Any]] = []
    path = (db_path or default_cockpit_db_path()).resolve()
    if path.exists():
        conn = connect_cockpit_ro(path)
        try:
            latest_row = conn.execute("SELECT MAX(trade_day) AS d FROM etf_daily_flow_panel").fetchone()
            latest_day = latest_row["d"] if latest_row else None
            if latest_day:
                if keyword:
                    rows = conn.execute(
                        """
                        SELECT symbol, code, name, category, close, pct_chg, amount_yuan, est_net_flow_yuan
                        FROM etf_daily_flow_panel
                        WHERE trade_day = ? AND (UPPER(code) LIKE ? OR UPPER(name) LIKE ?)
                        ORDER BY COALESCE(amount_yuan, 0) DESC
                        LIMIT 25
                        """,
                        (latest_day, f"%{keyword}%", f"%{keyword}%"),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT symbol, code, name, category, close, pct_chg, amount_yuan, est_net_flow_yuan
                        FROM etf_daily_flow_panel
                        WHERE trade_day = ?
                        ORDER BY COALESCE(amount_yuan, 0) DESC
                        LIMIT 24
                        """,
                        (latest_day,),
                    ).fetchall()
                seen = {e["symbol"] for e in etfs}
                for r in rows:
                    if r["symbol"] in seen:
                        continue
                    seen.add(r["symbol"])
                    extra_etfs.append({
                        "symbol": r["symbol"],
                        "code": r["code"],
                        "name": r["name"] or r["code"],
                        "group": f"etf_{r['category'] or 'other'}",
                        "asset_type": "etf",
                        "amount_yuan": r["amount_yuan"],
                        "pct_chg": r["pct_chg"],
                    })
        finally:
            conn.close()

    if keyword:
        indices = [x for x in indices if keyword in x["code"].upper() or keyword in x["name"].upper() or keyword in x["symbol"].upper()]
        etfs = [x for x in etfs if keyword in x["code"].upper() or keyword in x["name"].upper() or keyword in x["symbol"].upper()]

    return {
        "indices": indices,
        "featured_etfs": etfs,
        "active_etfs": extra_etfs,
        "overlay_options": [{"id": k, **v} for k, v in ALLOWED_OVERLAY_FIELDS.items()],
        "writes_performed": False,
        "llm_calls": 0,
    }


def get_instrument_bars(
    *,
    symbol: str,
    period: str = "1d",
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 240,
    asset_type: str = "auto",
    overlay: str | None = None,
    adjust: str = "qfq",
    include_flow: bool = False,
    qdc_root: Path | None = None,
    db_path: Path | None = None,
    market_db_path: Path | None = None,
) -> dict[str, Any]:
    if period not in ("1d", "1w", "1M", "5m", "15m", "30m", "60m"):
        raise ValueError("period must be one of 1d, 1w, 1M, 5m, 15m, 30m, 60m")
    adj = str(adjust or "qfq").strip().lower()
    if adj not in ("qfq", "hfq", "raw"):
        raise ValueError("adjust must be one of qfq, hfq, raw")
    clean_start = start_date[:10] if start_date and len(start_date.strip()) >= 10 else None
    clean_end = end_date[:10] if end_date and len(end_date.strip()) >= 10 else None
    if clean_start and clean_end and clean_start > clean_end:
        raise ValueError("start_date must be <= end_date")
    sym, resolved_type = normalize_qdc_symbol(symbol, asset_type=asset_type)
    root = (qdc_root or default_qdc_root()).resolve()
    is_minute_kline = period in ("5m", "15m", "30m", "60m")
    dataset_map = {
        ("index", "1d"): "cn_index_1d",
        ("index", "1w"): "cn_index_weekly",
        ("index", "1M"): "cn_index_monthly",
        ("index", "5m"): "cn_index_5m",
        ("index", "15m"): "cn_index_15m",
        ("index", "30m"): "cn_index_30m",
        ("index", "60m"): "cn_index_60m",
        ("etf", "1d"): "cn_etf_1d",
        ("etf", "1w"): "cn_etf_weekly",
        ("etf", "1M"): "cn_etf_monthly",
        ("etf", "5m"): "cn_etf_5m",
        ("etf", "15m"): "cn_etf_15m",
        ("etf", "30m"): "cn_etf_30m",
        ("etf", "60m"): "cn_etf_60m",
        ("stock", "1d"): "cn_daily_full",
        ("stock", "1w"): "cn_weekly",
        ("stock", "1M"): "cn_monthly",
        ("stock", "5m"): "stocks_5m",
        ("stock", "15m"): "stocks_15m",
        ("stock", "30m"): "stocks_30m",
        ("stock", "60m"): "stocks_60m",
    }
    dataset = dataset_map[(resolved_type, period)]
    warmup_start = (
        _shift_iso_date(clean_start, -_WARMUP_CALENDAR_DAYS.get(period, 150))
        if clean_start
        else None
    )
    effective_limit = min(max(limit, 20), MAX_BARS_HARD_CAP)
    if is_minute_kline:
        max_files = 39 if period == "60m" else 35 if period == "30m" else 31 if period == "15m" else 25
        files = _resolve_minute_kline_parquet_files(
            root, dataset, clean_end, max_files=max_files, start_date=warmup_start
        )
    else:
        lookback_years = 3 if (period == "1d" and not clean_start and effective_limit <= 360) else 15
        files = _resolve_series_parquet_files(
            root, dataset, clean_end, lookback_years=lookback_years, start_date=warmup_start
        )
    if not files:
        return {
            "symbol": sym,
            "name": NAME_BY_SYMBOL.get(sym, sym),
            "asset_type": resolved_type,
            "period": period,
            "start_date": clean_start,
            "end_date": clean_end,
            "truncated": False,
            "max_bars_cap": MAX_BARS_HARD_CAP,
            "bars": [],
            "overlay_series": [],
            "writes_performed": False,
            "llm_calls": 0,
        }

    # Fetch extra 65 bars for warm-up of MA60 / MACD / BOLL / RSI
    fetch_limit = effective_limit + 65
    con = duckdb.connect()
    try:
        if is_minute_kline:
            params: dict[str, Any] = {"files": files, "sym": sym, "lim": fetch_limit}
            clauses: list[str] = []
            if clean_end:
                end_dt = datetime.fromisoformat(f"{clean_end}T00:00:00+08:00") + timedelta(days=1)
                clauses.append("AND ts < $ts_max")
                params["ts_max"] = int(end_dt.timestamp() * 1000)
            if warmup_start:
                start_dt = datetime.fromisoformat(f"{warmup_start}T00:00:00+08:00")
                clauses.append("AND ts >= $ts_min")
                params["ts_min"] = int(start_dt.timestamp() * 1000)
            extra_clause = " ".join(clauses)
            raw_rows = con.execute(
                f"""
                SELECT ts, open, high, low, close, volume, amount
                FROM read_parquet($files, union_by_name=true)
                WHERE symbol = $sym AND close IS NOT NULL {extra_clause}
                ORDER BY ts DESC
                LIMIT $lim
                """,
                params,
            ).fetchall()
            raw_rows.reverse()
            bars = [
                {
                    "trade_day": datetime.fromtimestamp(int(r[0]) / 1000.0, SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M"),
                    "open": _clean_float(r[1], 3),
                    "high": _clean_float(r[2], 3),
                    "low": _clean_float(r[3], 3),
                    "close": _clean_float(r[4], 3),
                    "volume": _clean_float(r[5], 2),
                    "amount": _clean_float(r[6], 2),
                }
                for r in raw_rows
                if r[1] is not None and r[4] is not None
            ]
        else:
            params = {"files": files, "sym": sym, "lim": fetch_limit}
            clauses = []
            if clean_end:
                clauses.append(
                    "AND strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') <= $end_date"
                )
                params["end_date"] = clean_end
            if warmup_start:
                clauses.append(
                    "AND strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') >= $warmup_start"
                )
                params["warmup_start"] = warmup_start
            extra_clause = " ".join(clauses)
            rows = con.execute(
                f"""
                SELECT
                    strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') AS trade_day,
                    LAST(open) AS open,
                    MAX(high) AS high,
                    MIN(low) AS low,
                    LAST(close) AS close,
                    MAX(volume) AS volume,
                    MAX(amount) AS amount
                FROM read_parquet($files, union_by_name=true)
                WHERE symbol = $sym AND close IS NOT NULL {extra_clause}
                GROUP BY 1
                ORDER BY 1 DESC
                LIMIT $lim
                """,
                params,
            ).fetchall()
            rows.reverse()
            bars = [
                {
                    "trade_day": r[0],
                    "open": _clean_float(r[1], 3),
                    "high": _clean_float(r[2], 3),
                    "low": _clean_float(r[3], 3),
                    "close": _clean_float(r[4], 3),
                    "volume": _clean_float(r[5], 2),
                    "amount": _clean_float(r[6], 2),
                }
                for r in rows
                if r[1] is not None and r[4] is not None
            ]
    finally:
        con.close()
    # V1: Price adjustment (qfq / hfq / raw) + optional stock mainflow & turnover enrichment (read-only)
    mpath = Path(market_db_path).resolve() if market_db_path else get_market_db_path(configured_only=False)
    if bars:
        if resolved_type == "stock" and mpath is not None and mpath.exists():
            mconn = connect_market_ro(mpath)
            try:
                last_day = bars[-1]["trade_day"][:10]
                first_day = bars[0]["trade_day"][:10]
                adj_rows = mconn.execute(
                    """
                    SELECT effective_day, hfq_factor
                    FROM stock_adj_factor
                    WHERE instrument_id = ? AND effective_day <= ?
                    ORDER BY effective_day ASC, publication_id ASC
                    """,
                    (sym, last_day),
                ).fetchall()
                adj_pairs: list[tuple[str, float]] = [
                    (str(r[0]), float(r[1]))
                    for r in adj_rows
                    if r[1] is not None and math.isfinite(float(r[1])) and float(r[1]) > 0
                ]

                def _hfq_for_day(tday: str) -> float:
                    if not adj_pairs:
                        return 1.0
                    fac = 1.0
                    for eff, val in adj_pairs:
                        if eff <= tday:
                            fac = val
                        else:
                            break
                    return fac

                bar_hfqs = [_hfq_for_day(b["trade_day"][:10]) for b in bars]
                latest_hfq = bar_hfqs[-1] if bar_hfqs and bar_hfqs[-1] > 0 else 1.0
                for b, hf in zip(bars, bar_hfqs):
                    b["raw_close"] = b["close"]
                    b["hfq_factor"] = _clean_float(hf, 6)
                    mult = (hf / latest_hfq) if adj == "qfq" else (hf if adj == "hfq" else 1.0)
                    if abs(mult - 1.0) > 1e-9:
                        for col in ("open", "high", "low", "close"):
                            if b.get(col) is not None:
                                b[col] = _clean_float(float(b[col]) * mult, 3)

                if include_flow and period in ("1d", "1w", "1M"):
                    mf_by_day: dict[str, tuple[float | None, float | None, float | None]] = {}
                    for r in mconn.execute(
                        """
                        SELECT trade_day, main_net_amount, mega_net_amount, main_net_ratio
                        FROM stock_mainflow_daily
                        WHERE instrument_id = ? AND trade_day >= ? AND trade_day <= ?
                        ORDER BY trade_day ASC, publication_id ASC
                        """,
                        (sym, first_day, last_day),
                    ).fetchall():
                        mf_by_day[str(r[0])] = (
                            _clean_float(r[1], 2),
                            _clean_float(r[2], 2),
                            _clean_float(r[3], 2),
                        )

                    circ_by_day: dict[str, float] = {}
                    for r in mconn.execute(
                        """
                        SELECT trade_day, circulating_shares
                        FROM stock_valuation_daily
                        WHERE instrument_id = ? AND trade_day >= ? AND trade_day <= ?
                        ORDER BY trade_day ASC, publication_id ASC
                        """,
                        (sym, first_day, last_day),
                    ).fetchall():
                        if r[1] is not None and float(r[1]) > 0:
                            circ_by_day[str(r[0])] = float(r[1])

                    if period == "1d":
                        last_circ: float | None = None
                        for b in bars:
                            td = b["trade_day"][:10]
                            mf = mf_by_day.get(td)
                            b["main_net_amount"] = mf[0] if mf else None
                            b["mega_net_amount"] = mf[1] if mf else None
                            b["main_net_ratio"] = mf[2] if mf else None
                            c_sh = circ_by_day.get(td) or last_circ
                            if td in circ_by_day:
                                last_circ = circ_by_day[td]
                            vol = b.get("volume")
                            b["turnover_rate_pct"] = (
                                _clean_float((float(vol) / c_sh) * 100.0, 4)
                                if (vol is not None and c_sh and c_sh > 0)
                                else None
                            )
                    else:
                        # Weekly / Monthly bucket aggregation over daily mainflow & circulating shares
                        prev_bound = ""
                        for b in bars:
                            td = b["trade_day"][:10]
                            bucket_days = [d for d in mf_by_day if prev_bound < d <= td]
                            if bucket_days:
                                m_vals = [mf_by_day[d][0] for d in bucket_days if mf_by_day[d][0] is not None]
                                mg_vals = [mf_by_day[d][1] for d in bucket_days if mf_by_day[d][1] is not None]
                                r_vals = [mf_by_day[d][2] for d in bucket_days if mf_by_day[d][2] is not None]
                                b["main_net_amount"] = _clean_float(sum(m_vals), 2) if m_vals else None
                                b["mega_net_amount"] = _clean_float(sum(mg_vals), 2) if mg_vals else None
                                b["main_net_ratio"] = _clean_float(sum(r_vals) / len(r_vals), 2) if r_vals else None
                            else:
                                b["main_net_amount"] = None
                                b["mega_net_amount"] = None
                                b["main_net_ratio"] = None
                            c_days = [d for d in circ_by_day if prev_bound < d <= td]
                            c_sh = circ_by_day[c_days[-1]] if c_days else None
                            vol = b.get("volume")
                            b["turnover_rate_pct"] = (
                                _clean_float((float(vol) / c_sh) * 100.0, 4)
                                if (vol is not None and c_sh and c_sh > 0)
                                else None
                            )
                            prev_bound = td
            finally:
                mconn.close()
        else:
            for b in bars:
                b["raw_close"] = b["close"]
                b["hfq_factor"] = 1.0
                if include_flow and period in ("1d", "1w", "1M"):
                    b["main_net_amount"] = None
                    b["mega_net_amount"] = None
                    b["main_net_ratio"] = None
                    b["turnover_rate_pct"] = None

    _compute_technical_indicators(bars)
    truncated = False
    if clean_start:
        in_range = [b for b in bars if b["trade_day"][:10] >= clean_start]
        if len(in_range) > effective_limit:
            truncated = True
            trimmed = in_range[-effective_limit:]
        else:
            trimmed = in_range
            if len(bars) >= fetch_limit and bars and bars[0]["trade_day"][:10] > clean_start:
                truncated = True
    else:
        trimmed = bars[-effective_limit:] if len(bars) > effective_limit else bars

    # Optional market-wide overlay curve from market_cockpit.sqlite
    overlay_series: list[dict[str, Any]] = []
    overlay_meta = ALLOWED_OVERLAY_FIELDS.get(overlay or "") if overlay else None
    if overlay_meta and trimmed:
        cpath = (db_path or default_cockpit_db_path()).resolve()
        if cpath.exists():
            conn = connect_cockpit_ro(cpath)
            try:
                overlay_table = overlay_meta.get("table", "market_daily_macro_panel")
                tbl_exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (overlay_table,),
                ).fetchone()
                if tbl_exists is not None:
                    start_d = trimmed[0]["trade_day"][:10]
                    end_d = trimmed[-1]["trade_day"][:10]
                    ov_rows = conn.execute(
                        f"SELECT trade_day, {overlay} AS val FROM {overlay_table} "
                        "WHERE trade_day BETWEEN ? AND ? ORDER BY trade_day ASC",
                        (start_d, end_d),
                    ).fetchall()
                    overlay_series = [
                        {"trade_day": r["trade_day"], "value": _clean_float(r["val"], 4)}
                        for r in ov_rows
                        if r["val"] is not None
                    ]
            finally:
                conn.close()

    # Resolve ETF name from cockpit DB if not in featured map
    display_name = NAME_BY_SYMBOL.get(sym)
    if not display_name and resolved_type == "stock":
        try:
            from app.quant_studio.etf_passive_flow import _load_stock_name_and_industry_map

            nm, _ = _load_stock_name_and_industry_map()
            display_name = nm.get(sym.split(".", 1)[0])
        except Exception:
            display_name = None
    if not display_name and resolved_type == "etf":
        cpath = (db_path or default_cockpit_db_path()).resolve()
        if cpath.exists():
            conn = connect_cockpit_ro(cpath)
            try:
                nr = conn.execute(
                    "SELECT name FROM etf_daily_flow_panel WHERE symbol = ? ORDER BY trade_day DESC LIMIT 1",
                    (sym,),
                ).fetchone()
                if nr and nr["name"]:
                    display_name = str(nr["name"])
            finally:
                conn.close()

    return {
        "symbol": sym,
        "name": display_name or sym,
        "asset_type": resolved_type,
        "period": period,
        "start_date": clean_start,
        "end_date": clean_end,
        "truncated": truncated,
        "max_bars_cap": MAX_BARS_HARD_CAP,
        "adjust": adj,
        "latest_bar": trimmed[-1] if trimmed else None,
        "bars": trimmed,
        "overlay": {"id": overlay, **overlay_meta} if overlay_meta else None,
        "overlay_series": overlay_series,
        "writes_performed": False,
        "llm_calls": 0,
    }


def _compute_intraday_tick_flow(
    con: duckdb.DuckDBPyConnection,
    qdc_root: Path,
    *,
    sym: str,
    resolved_type: str,
    target_day: str,
    point_times: list[str],
) -> dict[str, Any] | None:
    """Aggregate intraday active buy/sell tiered net inflow from QDC tick parquets.

    Verified QDC tick polarity & units:
    - `bs = 0`: active buy (外盘, +)
    - `bs = 1`: active sell (内盘, -)
    - `bs = 2 / 5`: call auction / neutral
    - `cn_tick`: volume in lots (100 shares), amount = price * volume * 100
    - `cn_etf_tick`: volume in shares (1 share), amount = price * volume
    """
    if not point_times:
        return None

    code6 = sym.split(".", 1)[0]
    if resolved_type == "etf":
        tick_files = _resolve_intraday_parquet_files(qdc_root, "cn_etf_tick", target_day)
        if not tick_files:
            return None
        scope = "etf_single"
        scope_label = f"{NAME_BY_SYMBOL.get(sym, sym)} 分笔主动资金流"
        rows = con.execute(
            """
            WITH raw AS (
                SELECT
                    substr(CAST(t AS VARCHAR), 1, 5) AS hhmm,
                    CAST(price AS DOUBLE) * CAST(volume AS DOUBLE) AS amt,
                    CASE WHEN bs = 0 THEN 1 WHEN bs = 1 THEN -1 ELSE 0 END AS sign
                FROM read_parquet($files, union_by_name=true)
                WHERE code = $code AND CAST(trade_date AS VARCHAR) = $td
            )
            SELECT
                hhmm,
                SUM(CASE WHEN amt >= 1000000 THEN amt * sign ELSE 0 END) AS mega_net,
                SUM(CASE WHEN amt >= 200000 AND amt < 1000000 THEN amt * sign ELSE 0 END) AS large_net,
                SUM(CASE WHEN amt >= 40000 AND amt < 200000 THEN amt * sign ELSE 0 END) AS mid_net,
                SUM(CASE WHEN amt < 40000 THEN amt * sign ELSE 0 END) AS small_net,
                SUM(CASE WHEN sign = 1 THEN amt ELSE 0 END) AS buy_amt,
                SUM(CASE WHEN sign = -1 THEN amt ELSE 0 END) AS sell_amt,
                COUNT(*) AS tick_count
            FROM raw
            GROUP BY 1
            ORDER BY 1 ASC
            """,
            {"files": tick_files, "code": code6, "td": target_day},
        ).fetchall()
        broad_etf_rows: list[tuple[Any, ...]] = []
    elif resolved_type == "stock":
        tick_files = _resolve_intraday_parquet_files(qdc_root, "cn_tick", target_day)
        if not tick_files:
            return None
        scope = "stock_single"
        scope_label = f"{sym} 分笔主动资金流"
        rows = con.execute(
            """
            WITH raw AS (
                SELECT
                    substr(CAST(t AS VARCHAR), 1, 5) AS hhmm,
                    CAST(price AS DOUBLE) * CAST(volume AS DOUBLE) * 100.0 AS amt,
                    CASE WHEN bs = 0 THEN 1 WHEN bs = 1 THEN -1 ELSE 0 END AS sign
                FROM read_parquet($files, union_by_name=true)
                WHERE code = $code AND CAST(trade_date AS VARCHAR) = $td AND CAST(bs AS INTEGER) <> 8
            )
            SELECT
                hhmm,
                SUM(CASE WHEN amt >= 1000000 THEN amt * sign ELSE 0 END) AS mega_net,
                SUM(CASE WHEN amt >= 200000 AND amt < 1000000 THEN amt * sign ELSE 0 END) AS large_net,
                SUM(CASE WHEN amt >= 40000 AND amt < 200000 THEN amt * sign ELSE 0 END) AS mid_net,
                SUM(CASE WHEN amt < 40000 THEN amt * sign ELSE 0 END) AS small_net,
                SUM(CASE WHEN sign = 1 THEN amt ELSE 0 END) AS buy_amt,
                SUM(CASE WHEN sign = -1 THEN amt ELSE 0 END) AS sell_amt,
                COUNT(*) AS tick_count
            FROM raw
            GROUP BY 1
            ORDER BY 1 ASC
            """,
            {"files": tick_files, "code": code6, "td": target_day},
        ).fetchall()
        broad_etf_rows = []
    else:
        tick_files = _resolve_intraday_parquet_files(qdc_root, "cn_tick", target_day)
        if not tick_files:
            return None
        scope = "market_all_a"
        scope_label = "全市场A股分笔主动资金流 + 核心宽基ETF护盘流"
        rows = con.execute(
            """
            WITH raw AS (
                SELECT
                    substr(CAST(t AS VARCHAR), 1, 5) AS hhmm,
                    CAST(price AS DOUBLE) * CAST(volume AS DOUBLE) * 100.0 AS amt,
                    CASE WHEN bs = 0 THEN 1 WHEN bs = 1 THEN -1 ELSE 0 END AS sign
                FROM read_parquet($files, union_by_name=true)
                WHERE CAST(trade_date AS VARCHAR) = $td
            )
            SELECT
                hhmm,
                SUM(CASE WHEN amt >= 1000000 THEN amt * sign ELSE 0 END) AS mega_net,
                SUM(CASE WHEN amt >= 200000 AND amt < 1000000 THEN amt * sign ELSE 0 END) AS large_net,
                SUM(CASE WHEN amt >= 40000 AND amt < 200000 THEN amt * sign ELSE 0 END) AS mid_net,
                SUM(CASE WHEN amt < 40000 THEN amt * sign ELSE 0 END) AS small_net,
                SUM(CASE WHEN sign = 1 THEN amt ELSE 0 END) AS buy_amt,
                SUM(CASE WHEN sign = -1 THEN amt ELSE 0 END) AS sell_amt,
                COUNT(*) AS tick_count
            FROM raw
            GROUP BY 1
            ORDER BY 1 ASC
            """,
            {"files": tick_files, "td": target_day},
        ).fetchall()

        etf_tick_files = _resolve_intraday_parquet_files(qdc_root, "cn_etf_tick", target_day)
        if etf_tick_files:
            broad_etf_rows = con.execute(
                """
                SELECT
                    substr(CAST(t AS VARCHAR), 1, 5) AS hhmm,
                    SUM(
                        CASE
                            WHEN bs = 0 THEN CAST(price AS DOUBLE) * CAST(volume AS DOUBLE)
                            WHEN bs = 1 THEN -CAST(price AS DOUBLE) * CAST(volume AS DOUBLE)
                            ELSE 0
                        END
                    ) AS broad_etf_net
                FROM read_parquet($files, union_by_name=true)
                WHERE CAST(trade_date AS VARCHAR) = $td
                  AND code IN ('510300', '510050', '510500', '512100', '588000', '159915')
                GROUP BY 1
                ORDER BY 1 ASC
                """,
                {"files": etf_tick_files, "td": target_day},
            ).fetchall()
        else:
            broad_etf_rows = []

    if not rows:
        return None

    # Two-pointer alignment onto exact intraday `point_times` (works seamlessly for 1m & 5m)
    flow_points: list[dict[str, Any]] = []
    cum_mega = 0.0
    cum_large = 0.0
    cum_mid = 0.0
    cum_small = 0.0
    cum_buy = 0.0
    cum_sell = 0.0
    cum_broad_etf = 0.0
    total_ticks = 0

    r_idx = 0
    r_len = len(rows)
    e_idx = 0
    e_len = len(broad_etf_rows)
    n_pts = len(point_times)

    for p_i, hhmm in enumerate(point_times):
        is_last = p_i == n_pts - 1
        bar_mega = 0.0
        bar_large = 0.0
        bar_mid = 0.0
        bar_small = 0.0
        bar_etf = 0.0
        while r_idx < r_len and (is_last or str(rows[r_idx][0]) <= hhmm):
            r = rows[r_idx]
            bar_mega += float(r[1] or 0.0)
            bar_large += float(r[2] or 0.0)
            bar_mid += float(r[3] or 0.0)
            bar_small += float(r[4] or 0.0)
            cum_buy += float(r[5] or 0.0)
            cum_sell += float(r[6] or 0.0)
            total_ticks += int(r[7] or 0)
            r_idx += 1
        while e_idx < e_len and (is_last or str(broad_etf_rows[e_idx][0]) <= hhmm):
            bar_etf += float(broad_etf_rows[e_idx][1] or 0.0)
            e_idx += 1

        cum_mega += bar_mega
        cum_large += bar_large
        cum_mid += bar_mid
        cum_small += bar_small
        cum_broad_etf += bar_etf
        bar_main = bar_mega + bar_large
        cum_main = cum_mega + cum_large
        cum_total = cum_main + cum_mid + cum_small

        flow_points.append({
            "time": hhmm,
            "bar_main_net": _clean_float(bar_main, 2),
            "cum_main_net": _clean_float(cum_main, 2),
            "cum_mega_net": _clean_float(cum_mega, 2),
            "cum_large_net": _clean_float(cum_large, 2),
            "cum_mid_net": _clean_float(cum_mid, 2),
            "cum_small_net": _clean_float(cum_small, 2),
            "cum_total_net": _clean_float(cum_total, 2),
            "cum_broad_etf_net": _clean_float(cum_broad_etf, 2) if resolved_type == "index" and e_len > 0 else None,
        })

    return {
        "ready": True,
        "scope": scope,
        "scope_label": scope_label,
        "tick_count": total_ticks,
        "summary": {
            "main_net": _clean_float(cum_mega + cum_large, 2),
            "mega_net": _clean_float(cum_mega, 2),
            "large_net": _clean_float(cum_large, 2),
            "mid_net": _clean_float(cum_mid, 2),
            "small_net": _clean_float(cum_small, 2),
            "total_net": _clean_float(cum_mega + cum_large + cum_mid + cum_small, 2),
            "active_buy_amt": _clean_float(cum_buy, 2),
            "active_sell_amt": _clean_float(cum_sell, 2),
            "broad_etf_net": _clean_float(cum_broad_etf, 2) if resolved_type == "index" and e_len > 0 else None,
        },
        "points": flow_points,
        "methodology_note": (
            "基于 QDC 分笔成交（bs=0主动买 / bs=1主动卖）按单笔成交额分层聚合"
            "（超大单≥100万 / 大单20-100万 / 中单4-20万 / 小单<4万），用于观察盘中资金拐点与护盘节奏（非交易所 L2 委托还原口径）。"
        ),
    }


def _resolve_display_names_batch(
    symbols_with_types: list[tuple[str, str]],
    *,
    db_path: Path | None = None,
) -> dict[str, str]:
    """Resolve human-readable display names for a batch of (symbol, asset_type) pairs."""
    names: dict[str, str] = {}
    missing_stocks: list[str] = []
    missing_etfs: list[str] = []
    for sym, atype in symbols_with_types:
        if sym in names:
            continue
        known = NAME_BY_SYMBOL.get(sym)
        if known:
            names[sym] = known
        elif atype == "stock":
            missing_stocks.append(sym)
        elif atype == "etf":
            missing_etfs.append(sym)
        else:
            names[sym] = sym

    if missing_stocks:
        try:
            from app.quant_studio.etf_passive_flow import _load_stock_name_and_industry_map

            nm, _ = _load_stock_name_and_industry_map()
            for sym in missing_stocks:
                names[sym] = nm.get(sym.split(".", 1)[0]) or sym
        except Exception:
            for sym in missing_stocks:
                names[sym] = sym

    if missing_etfs:
        cpath = (db_path or default_cockpit_db_path()).resolve()
        if cpath.exists():
            conn = connect_cockpit_ro(cpath)
            try:
                placeholders = ",".join("?" for _ in missing_etfs)
                rows = conn.execute(
                    f"""
                    SELECT symbol, name
                    FROM etf_daily_flow_panel
                    WHERE symbol IN ({placeholders})
                    ORDER BY trade_day DESC
                    """,
                    tuple(missing_etfs),
                ).fetchall()
                for r in rows:
                    s_key = str(r["symbol"])
                    if s_key not in names and r["name"]:
                        names[s_key] = str(r["name"])
            except Exception:
                pass
            finally:
                conn.close()
        for sym in missing_etfs:
            names.setdefault(sym, sym)

    return names


def _parse_iso_day_or_none(raw: str | None, field_name: str) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip()[:10]
    if not s:
        return None
    try:
        datetime.fromisoformat(f"{s}T00:00:00+08:00")
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}: {raw}") from exc
    return s


def _parse_overlay_symbols(
    overlay_symbols: str | list[str] | None,
    *,
    primary_sym: str,
) -> list[tuple[str, str]]:
    if not overlay_symbols:
        return []
    raw_items = (
        overlay_symbols.split(",")
        if isinstance(overlay_symbols, str)
        else list(overlay_symbols)
    )
    out: list[tuple[str, str]] = []
    seen: set[str] = {primary_sym}
    for tok in raw_items:
        s = str(tok or "").strip()
        if not s:
            continue
        ov_sym, ov_type = normalize_qdc_symbol(s, asset_type="auto")
        if ov_sym in seen:
            continue
        seen.add(ov_sym)
        out.append((ov_sym, ov_type))
    return out


def _compute_overlay_intraday_series(
    con: duckdb.DuckDBPyConnection,
    qdc_root: Path,
    *,
    overlays: list[tuple[str, str]],
    trade_dates: list[str],
    effective_freq: str,
    names_map: dict[str, str],
) -> list[dict[str, Any]]:
    """Batch-load intraday overlay series grouped by asset_type (1 DuckDB query per type, no N+1)."""
    if not overlays or not trade_dates:
        return []

    trade_date_set = set(trade_dates)
    first_day = trade_dates[0]
    last_day = trade_dates[-1]
    win_start = datetime.fromisoformat(f"{first_day}T00:00:00+08:00")
    win_end = datetime.fromisoformat(f"{last_day}T00:00:00+08:00") + timedelta(days=1)
    ts_min = int(win_start.timestamp() * 1000)
    ts_max = int(win_end.timestamp() * 1000)

    by_type: dict[str, list[str]] = {}
    for ov_sym, ov_type in overlays:
        by_type.setdefault(ov_type, []).append(ov_sym)

    daily_pre_by_sym: dict[str, dict[str, float]] = {}
    points_by_sym: dict[str, list[dict[str, Any]]] = {}

    for g_type, g_syms in by_type.items():
        # 1. Batch daily close lookup for base_pre_close & day_pre_closes
        daily_ds = (
            "cn_etf_1d"
            if g_type == "etf"
            else ("cn_daily_full" if g_type == "stock" else "cn_index_1d")
        )
        daily_files = _resolve_series_parquet_files(
            qdc_root,
            daily_ds,
            last_day,
            lookback_years=3,
            start_date=_shift_iso_date(first_day, -30),
        )
        if daily_files:
            d_rows = con.execute(
                """
                SELECT
                    symbol,
                    strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') AS d,
                    LAST(close) AS close
                FROM read_parquet($files, union_by_name=true)
                WHERE symbol = ANY($syms)
                  AND close IS NOT NULL
                  AND strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') <= $end_d
                GROUP BY 1, 2
                ORDER BY 1 ASC, 2 ASC
                """,
                {"files": daily_files, "syms": g_syms, "end_d": last_day},
            ).fetchall()
            series_by_sym: dict[str, list[tuple[str, float]]] = {}
            for r in d_rows:
                c_val = _clean_float(r[2], 4)
                if c_val is not None and c_val > 0:
                    series_by_sym.setdefault(str(r[0]), []).append((str(r[1]), c_val))
            for ov_sym in g_syms:
                hist = series_by_sym.get(ov_sym, [])
                pre_map: dict[str, float] = {}
                h_idx = 0
                h_len = len(hist)
                last_prev_close: float | None = None
                for td in trade_dates:
                    while h_idx < h_len and hist[h_idx][0] < td:
                        last_prev_close = hist[h_idx][1]
                        h_idx += 1
                    if last_prev_close is not None:
                        pre_map[td] = last_prev_close
                daily_pre_by_sym[ov_sym] = pre_map

        # 2. Single batch DuckDB query for minute bars across all symbols of this asset type
        min_ds = f"stocks_{effective_freq}" if g_type == "stock" else f"cn_{g_type}_{effective_freq}"
        if len(trade_dates) == 1:
            min_files = _resolve_intraday_parquet_files(qdc_root, min_ds, first_day)
        else:
            min_files = _resolve_minute_kline_parquet_files(
                qdc_root, min_ds, last_day, max_files=65, start_date=first_day
            )
        if not min_files:
            continue

        m_rows = con.execute(
            """
            SELECT symbol, ts, close
            FROM read_parquet($files, union_by_name=true)
            WHERE symbol = ANY($syms) AND ts >= $t0 AND ts < $t1 AND close IS NOT NULL
            ORDER BY symbol ASC, ts ASC
            """,
            {"files": min_files, "syms": g_syms, "t0": ts_min, "t1": ts_max},
        ).fetchall()

        for r in m_rows:
            ov_sym = str(r[0])
            ts_ms = int(r[1])
            c_val = _clean_float(r[2], 4)
            if c_val is None:
                continue
            dt = datetime.fromtimestamp(ts_ms / 1000.0, SHANGHAI_TZ)
            d_str = dt.strftime("%Y-%m-%d")
            if d_str not in trade_date_set:
                continue
            hhmm = dt.strftime("%H:%M")
            pre_map = daily_pre_by_sym.get(ov_sym, {})
            ov_base = pre_map.get(first_day)
            ov_day_pre = pre_map.get(d_str)
            pct = (
                _clean_float((c_val - ov_base) / ov_base * 100.0, 2)
                if ov_base and ov_base > 0
                else None
            )
            intraday_pct = (
                _clean_float((c_val - ov_day_pre) / ov_day_pre * 100.0, 2)
                if ov_day_pre and ov_day_pre > 0
                else None
            )
            points_by_sym.setdefault(ov_sym, []).append({
                "date": d_str,
                "time": hhmm,
                "close": c_val,
                "pct_chg": pct,
                "intraday_pct_chg": intraday_pct,
            })

    result: list[dict[str, Any]] = []
    for ov_sym, ov_type in overlays:
        pre_map = daily_pre_by_sym.get(ov_sym, {})
        result.append({
            "symbol": ov_sym,
            "name": names_map.get(ov_sym, ov_sym),
            "asset_type": ov_type,
            "base_pre_close": pre_map.get(first_day),
            "points": points_by_sym.get(ov_sym, []),
        })
    return result


def _compute_multi_day_tick_flow(
    con: duckdb.DuckDBPyConnection,
    qdc_root: Path,
    *,
    sym: str,
    resolved_type: str,
    trade_dates: list[str],
    points: list[dict[str, Any]],
    display_name: str,
) -> dict[str, Any] | None:
    """Aggregate tick-level active capital flow for 1..5 trading days; degrade cleanly above 5 days."""
    if len(trade_dates) > INTRADAY_FLOW_MAX_DAYS:
        if resolved_type == "etf":
            scope = "etf_single"
            scope_label = f"{display_name or sym} 分笔主动资金流"
        elif resolved_type == "stock":
            scope = "stock_single"
            scope_label = f"{sym} 分笔主动资金流"
        else:
            scope = "market_all_a"
            scope_label = "全市场A股分笔主动资金流 + 核心宽基ETF护盘流"
        return {
            "ready": False,
            "disabled_reason": "flow_days_limit_exceeded",
            "max_flow_days": INTRADAY_FLOW_MAX_DAYS,
            "scope": scope,
            "scope_label": scope_label,
            "tick_count": 0,
            "summary": None,
            "points": [],
            "methodology_note": "逐笔主动资金流仅支持 ≤5 个交易日，超过 5 日已自动切换为成交额副图以保证响应流畅。",
        }

    if not points or not trade_dates:
        return None

    if len(trade_dates) == 1:
        single = _compute_intraday_tick_flow(
            con,
            qdc_root,
            sym=sym,
            resolved_type=resolved_type,
            target_day=trade_dates[0],
            point_times=[p["time"] for p in points],
        )
        if single is not None:
            single["disabled_reason"] = None
            single["max_flow_days"] = INTRADAY_FLOW_MAX_DAYS
            for fp in single.get("points", []):
                fp["date"] = trade_dates[0]
        return single

    # 2..5 trading days: aggregate per day and stitch into continuous cumulative series
    pts_by_day: dict[str, list[str]] = {}
    for p in points:
        pts_by_day.setdefault(str(p["date"]), []).append(str(p["time"]))

    stitched_points: list[dict[str, Any]] = []
    off_mega = 0.0
    off_large = 0.0
    off_mid = 0.0
    off_small = 0.0
    off_main = 0.0
    off_total = 0.0
    off_broad_etf = 0.0
    total_buy = 0.0
    total_sell = 0.0
    total_ticks = 0
    has_broad_etf = False
    scope = ""
    scope_label = ""
    methodology_note = ""

    for td in trade_dates:
        day_times = pts_by_day.get(td)
        if not day_times:
            continue
        day_flow = _compute_intraday_tick_flow(
            con,
            qdc_root,
            sym=sym,
            resolved_type=resolved_type,
            target_day=td,
            point_times=day_times,
        )
        if not day_flow or not day_flow.get("ready"):
            continue
        scope = str(day_flow["scope"])
        scope_label = str(day_flow["scope_label"])
        methodology_note = str(day_flow["methodology_note"])
        total_ticks += int(day_flow.get("tick_count") or 0)
        summary = day_flow.get("summary") or {}
        total_buy += float(summary.get("active_buy_amt") or 0.0)
        total_sell += float(summary.get("active_sell_amt") or 0.0)
        day_has_etf = summary.get("broad_etf_net") is not None
        if day_has_etf:
            has_broad_etf = True

        for fp in day_flow.get("points", []):
            etf_v = fp.get("cum_broad_etf_net")
            stitched_points.append({
                "date": td,
                "time": fp["time"],
                "bar_main_net": fp["bar_main_net"],
                "cum_main_net": _clean_float(off_main + float(fp["cum_main_net"] or 0.0), 2),
                "cum_mega_net": _clean_float(off_mega + float(fp["cum_mega_net"] or 0.0), 2),
                "cum_large_net": _clean_float(off_large + float(fp["cum_large_net"] or 0.0), 2),
                "cum_mid_net": _clean_float(off_mid + float(fp["cum_mid_net"] or 0.0), 2),
                "cum_small_net": _clean_float(off_small + float(fp["cum_small_net"] or 0.0), 2),
                "cum_total_net": _clean_float(off_total + float(fp["cum_total_net"] or 0.0), 2),
                "cum_broad_etf_net": (
                    _clean_float(off_broad_etf + float(etf_v), 2)
                    if etf_v is not None
                    else (_clean_float(off_broad_etf, 2) if has_broad_etf else None)
                ),
            })

        off_mega += float(summary.get("mega_net") or 0.0)
        off_large += float(summary.get("large_net") or 0.0)
        off_mid += float(summary.get("mid_net") or 0.0)
        off_small += float(summary.get("small_net") or 0.0)
        off_main += float(summary.get("main_net") or 0.0)
        off_total += float(summary.get("total_net") or 0.0)
        if day_has_etf:
            off_broad_etf += float(summary.get("broad_etf_net") or 0.0)

    if not stitched_points:
        return None

    return {
        "ready": True,
        "disabled_reason": None,
        "max_flow_days": INTRADAY_FLOW_MAX_DAYS,
        "scope": scope,
        "scope_label": scope_label,
        "tick_count": total_ticks,
        "summary": {
            "main_net": _clean_float(off_main, 2),
            "mega_net": _clean_float(off_mega, 2),
            "large_net": _clean_float(off_large, 2),
            "mid_net": _clean_float(off_mid, 2),
            "small_net": _clean_float(off_small, 2),
            "total_net": _clean_float(off_total, 2),
            "active_buy_amt": _clean_float(total_buy, 2),
            "active_sell_amt": _clean_float(total_sell, 2),
            "broad_etf_net": _clean_float(off_broad_etf, 2) if has_broad_etf else None,
        },
        "points": stitched_points,
        "methodology_note": methodology_note,
    }


def get_instrument_intraday(
    *,
    symbol: str,
    trade_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    days: int = 1,
    freq: str = "1m",
    asset_type: str = "auto",
    overlay_symbols: str | list[str] | None = None,
    include_flow: bool = False,
    qdc_root: Path | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    if freq not in ("1m", "5m"):
        raise ValueError("freq must be 1m or 5m")
    if days < 1:
        raise ValueError("days must be >= 1")

    clean_trade_date = _parse_iso_day_or_none(trade_date, "trade_date")
    clean_start = _parse_iso_day_or_none(start_date, "start_date")
    clean_end = _parse_iso_day_or_none(end_date, "end_date")
    resolved_end_hint = clean_end or clean_trade_date

    if clean_start and resolved_end_hint and clean_start > resolved_end_hint:
        raise ValueError("start_date must be <= end_date")

    sym, resolved_type = normalize_qdc_symbol(symbol, asset_type=asset_type)
    overlays = _parse_overlay_symbols(overlay_symbols, primary_sym=sym)
    root = (qdc_root or default_qdc_root()).resolve()

    daily_dataset = (
        "cn_etf_1d"
        if resolved_type == "etf"
        else ("cn_daily_full" if resolved_type == "stock" else "cn_index_1d")
    )
    daily_files = _resolve_series_parquet_files(
        root,
        daily_dataset,
        resolved_end_hint,
        lookback_years=3,
        start_date=_shift_iso_date(clean_start, -30) if clean_start else None,
    )

    trade_dates: list[str] = []
    day_pre_closes: dict[str, float] = {}
    base_pre_close: float | None = None
    prev_trade_date: str | None = None
    next_trade_date: str | None = None
    truncated = False
    effective_freq = freq
    auto_downsampled = False
    warmup_rows: list[tuple[Any, ...]] = []
    intraday_flow: dict[str, Any] | None = None
    overlay_series: list[dict[str, Any]] = []

    names_map = _resolve_display_names_batch(
        [(sym, resolved_type), *overlays],
        db_path=db_path,
    )
    display_name = names_map.get(sym, sym)

    con = duckdb.connect()
    try:
        ordered_daily: list[tuple[str, float | None]] = []
        if daily_files:
            if not resolved_end_hint:
                mx = con.execute(
                    "SELECT MAX(strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d')) "
                    "FROM read_parquet($files, union_by_name=true) WHERE symbol = $sym",
                    {"files": daily_files, "sym": sym},
                ).fetchone()
                resolved_end_hint = str(mx[0]) if mx and mx[0] else None

            if resolved_end_hint:
                if clean_start and clean_start > resolved_end_hint:
                    raise ValueError("start_date must be <= end_date")
                d_rows = con.execute(
                    """
                    SELECT
                        strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') AS d,
                        LAST(close) AS close
                    FROM read_parquet($files, union_by_name=true)
                    WHERE symbol = $sym
                      AND strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') <= $end_d
                    GROUP BY 1
                    ORDER BY 1 ASC
                    """,
                    {"files": daily_files, "sym": sym, "end_d": resolved_end_hint},
                ).fetchall()
                ordered_daily = [(str(r[0]), _clean_float(r[1], 4)) for r in d_rows if r[0]]

        if not resolved_end_hint:
            return {
                "symbol": sym,
                "name": display_name,
                "asset_type": resolved_type,
                "trade_date": None,
                "freq": freq,
                "effective_freq": effective_freq,
                "auto_downsampled": False,
                "truncated": False,
                "max_days_cap": INTRADAY_HARD_MAX_DAYS,
                "days_count": 0,
                "trade_dates": [],
                "start_date": clean_start,
                "end_date": None,
                "pre_close": None,
                "base_pre_close": None,
                "day_pre_closes": {},
                "prev_trade_date": None,
                "next_trade_date": None,
                "day_boundaries": [],
                "total_amount_yuan": 0.0,
                "points": [],
                "overlay_series": [],
                "intraday_flow": None,
                "writes_performed": False,
                "llm_calls": 0,
            }

        # Resolve ordered trade_dates window (<= 60 trading days)
        if clean_start:
            in_range = [d for d, _ in ordered_daily if clean_start <= d <= resolved_end_hint]
            if len(in_range) > INTRADAY_HARD_MAX_DAYS:
                truncated = True
                trade_dates = in_range[-INTRADAY_HARD_MAX_DAYS:]
            else:
                trade_dates = in_range
        else:
            if days > INTRADAY_HARD_MAX_DAYS:
                truncated = True
            cap_days = min(days, INTRADAY_HARD_MAX_DAYS)
            if ordered_daily:
                if ordered_daily[-1][0] == resolved_end_hint:
                    trade_dates = [d for d, _ in ordered_daily[-cap_days:]]
                elif cap_days == 1:
                    trade_dates = [resolved_end_hint]
                else:
                    trade_dates = [d for d, _ in ordered_daily[-cap_days:]]
            else:
                trade_dates = [resolved_end_hint]

        target_day = trade_dates[-1] if trade_dates else resolved_end_hint

        # Compute base_pre_close, day_pre_closes, prev_trade_date, next_trade_date
        if trade_dates and ordered_daily:
            h_idx = 0
            h_len = len(ordered_daily)
            last_prev_day: str | None = None
            last_prev_close: float | None = None
            for td in trade_dates:
                while h_idx < h_len and ordered_daily[h_idx][0] < td:
                    last_prev_day = ordered_daily[h_idx][0]
                    if ordered_daily[h_idx][1] is not None and ordered_daily[h_idx][1] > 0:
                        last_prev_close = ordered_daily[h_idx][1]
                    h_idx += 1
                if td == trade_dates[0]:
                    prev_trade_date = last_prev_day
                    base_pre_close = last_prev_close
                if last_prev_close is not None:
                    day_pre_closes[td] = last_prev_close

        if daily_files and target_day:
            next_files = _resolve_series_parquet_files(root, daily_dataset, None, lookback_years=10)
            if next_files:
                next_row = con.execute(
                    """
                    SELECT strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') AS d
                    FROM read_parquet($files, union_by_name=true)
                    WHERE symbol = $sym
                      AND strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') > $td
                    ORDER BY ts ASC LIMIT 1
                    """,
                    {"files": next_files, "sym": sym, "td": target_day},
                ).fetchone()
                if next_row:
                    next_trade_date = str(next_row[0])

        # Smart precision guardrail: 1..20d -> 1m, 21..60d -> auto 5m
        if freq == "1m" and len(trade_dates) > INTRADAY_1M_MAX_DAYS:
            effective_freq = "5m"
            auto_downsampled = True

        if not trade_dates:
            return {
                "symbol": sym,
                "name": display_name,
                "asset_type": resolved_type,
                "trade_date": target_day,
                "freq": freq,
                "effective_freq": effective_freq,
                "auto_downsampled": auto_downsampled,
                "truncated": truncated,
                "max_days_cap": INTRADAY_HARD_MAX_DAYS,
                "days_count": 0,
                "trade_dates": [],
                "start_date": clean_start,
                "end_date": target_day,
                "pre_close": base_pre_close,
                "base_pre_close": base_pre_close,
                "day_pre_closes": day_pre_closes,
                "prev_trade_date": prev_trade_date,
                "next_trade_date": next_trade_date,
                "day_boundaries": [],
                "total_amount_yuan": 0.0,
                "points": [],
                "overlay_series": [],
                "intraday_flow": None,
                "writes_performed": False,
                "llm_calls": 0,
            }

        intraday_dataset = (
            f"stocks_{effective_freq}"
            if resolved_type == "stock"
            else f"cn_{resolved_type}_{effective_freq}"
        )
        if len(trade_dates) == 1:
            files = _resolve_intraday_parquet_files(root, intraday_dataset, trade_dates[0])
        else:
            files = _resolve_minute_kline_parquet_files(
                root, intraday_dataset, trade_dates[-1], max_files=65, start_date=trade_dates[0]
            )

        if not files:
            return {
                "symbol": sym,
                "name": display_name,
                "asset_type": resolved_type,
                "trade_date": target_day,
                "freq": freq,
                "effective_freq": effective_freq,
                "auto_downsampled": auto_downsampled,
                "truncated": truncated,
                "max_days_cap": INTRADAY_HARD_MAX_DAYS,
                "days_count": len(trade_dates),
                "trade_dates": trade_dates,
                "start_date": trade_dates[0],
                "end_date": trade_dates[-1],
                "pre_close": base_pre_close,
                "base_pre_close": base_pre_close,
                "day_pre_closes": day_pre_closes,
                "prev_trade_date": prev_trade_date,
                "next_trade_date": next_trade_date,
                "day_boundaries": [],
                "total_amount_yuan": 0.0,
                "points": [],
                "overlay_series": [],
                "intraday_flow": (
                    _compute_multi_day_tick_flow(
                        con,
                        root,
                        sym=sym,
                        resolved_type=resolved_type,
                        trade_dates=trade_dates,
                        points=[],
                        display_name=display_name,
                    )
                    if include_flow
                    else None
                ),
                "writes_performed": False,
                "llm_calls": 0,
            }

        # Exact Shanghai window in epoch ms for super-fast DuckDB min/max row-group pruning
        win_start = datetime.fromisoformat(f"{trade_dates[0]}T00:00:00+08:00")
        win_end = datetime.fromisoformat(f"{trade_dates[-1]}T00:00:00+08:00") + timedelta(days=1)
        ts_min = int(win_start.timestamp() * 1000)
        ts_max = int(win_end.timestamp() * 1000)

        rows = con.execute(
            """
            SELECT ts, open, high, low, close, volume, amount
            FROM read_parquet($files, union_by_name=true)
            WHERE symbol = $sym AND ts >= $t0 AND ts < $t1
            ORDER BY ts ASC
            """,
            {"files": files, "sym": sym, "t0": ts_min, "t1": ts_max},
        ).fetchall()

        # Fetch up to 65 trailing bars from prev_trade_date for accurate cross-day EMA/MACD/KDJ/RSI warm-up
        if prev_trade_date and rows:
            prev_files = _resolve_intraday_parquet_files(root, intraday_dataset, prev_trade_date)
            if prev_files:
                prev_start = datetime.fromisoformat(f"{prev_trade_date}T00:00:00+08:00")
                prev_end = prev_start + timedelta(days=1)
                raw_prev = con.execute(
                    """
                    SELECT ts, open, high, low, close, volume, amount
                    FROM read_parquet($files, union_by_name=true)
                    WHERE symbol = $sym AND ts >= $t0 AND ts < $t1
                    ORDER BY ts DESC
                    LIMIT 65
                    """,
                    {
                        "files": prev_files,
                        "sym": sym,
                        "t0": int(prev_start.timestamp() * 1000),
                        "t1": int(prev_end.timestamp() * 1000),
                    },
                ).fetchall()
                raw_prev.reverse()
                warmup_rows = raw_prev

        is_multi_day = len(trade_dates) > 1
        trade_date_set = set(trade_dates)
        points: list[dict[str, Any]] = []
        day_boundaries: list[int] = []

        # Continuous multi-day VWAP accumulators
        cum_amt = 0.0
        cum_vol = 0.0
        cum_weighted_price = 0.0
        cum_weight = 0.0

        # Daily-reset VWAP accumulators
        cur_day: str | None = None
        day_cum_amt = 0.0
        day_cum_vol = 0.0
        day_cum_wp = 0.0
        day_cum_w = 0.0

        first_open = _clean_float(rows[0][1], 4) if rows and rows[0][1] is not None else None
        ref_close = base_pre_close if base_pre_close and base_pre_close > 0 else first_open

        for r in rows:
            ts_ms = int(r[0])
            dt = datetime.fromtimestamp(ts_ms / 1000.0, SHANGHAI_TZ)
            d_str = dt.strftime("%Y-%m-%d")
            if d_str not in trade_date_set:
                continue
            hhmm = dt.strftime("%H:%M")
            o = _clean_float(r[1], 4)
            h = _clean_float(r[2], 4)
            lo = _clean_float(r[3], 4)
            c = _clean_float(r[4], 4)
            vol = float(r[5] or 0.0)
            amt = float(r[6] or 0.0)
            if c is None:
                continue

            if d_str != cur_day:
                cur_day = d_str
                day_boundaries.append(len(points))
                day_cum_amt = 0.0
                day_cum_vol = 0.0
                day_cum_wp = 0.0
                day_cum_w = 0.0

            pos_amt = max(0.0, amt)
            pos_vol = max(0.0, vol)
            w = vol if vol > 0 else 1.0

            day_cum_amt += pos_amt
            day_cum_vol += pos_vol
            day_cum_wp += c * w
            day_cum_w += w

            cum_amt += pos_amt
            cum_vol += pos_vol
            cum_weighted_price += c * w
            cum_weight += w

            if resolved_type == "etf" and day_cum_vol > 0 and day_cum_amt > 0:
                day_avg_px = day_cum_amt / day_cum_vol
            else:
                day_avg_px = day_cum_wp / day_cum_w if day_cum_w > 0 else c

            if resolved_type == "etf" and cum_vol > 0 and cum_amt > 0:
                cont_avg_px = cum_amt / cum_vol
            else:
                cont_avg_px = cum_weighted_price / cum_weight if cum_weight > 0 else c

            pct = ((c - ref_close) / ref_close * 100.0) if ref_close and ref_close > 0 else None
            d_pre = day_pre_closes.get(d_str)
            if not is_multi_day and (d_pre is None or d_pre <= 0):
                d_pre = ref_close
            intraday_pct = ((c - d_pre) / d_pre * 100.0) if d_pre and d_pre > 0 else None

            points.append({
                "date": d_str,
                "time": hhmm,
                "slot_label": f"{d_str[5:]} {hhmm}" if is_multi_day else hhmm,
                "ts": ts_ms,
                "open": o if o is not None else c,
                "high": h if h is not None else c,
                "low": lo if lo is not None else c,
                "close": c,
                "avg_price": _clean_float(day_avg_px, 4),
                "cum_avg_price": _clean_float(cont_avg_px, 4),
                "volume": _clean_float(vol, 2),
                "amount": _clean_float(amt, 2),
                "pct_chg": _clean_float(pct, 2),
                "intraday_pct_chg": _clean_float(intraday_pct, 2),
            })

        # Compute intraday MA / BOLL / MACD / KDJ / RSI with cross-day warm-up, preserving pct_chg
        if points:
            saved_pcts = [p["pct_chg"] for p in points]
            warmup_bars = [
                {
                    "open": _clean_float(r[1], 4) or _clean_float(r[4], 4),
                    "high": _clean_float(r[2], 4) or _clean_float(r[4], 4),
                    "low": _clean_float(r[3], 4) or _clean_float(r[4], 4),
                    "close": _clean_float(r[4], 4),
                }
                for r in warmup_rows
                if r[4] is not None
            ]
            combined = warmup_bars + points
            _compute_technical_indicators(combined)
            for p, saved_pct in zip(points, saved_pcts):
                p["pct_chg"] = saved_pct

        # Batch-load optional multi-symbol overlays
        if overlays:
            overlay_series = _compute_overlay_intraday_series(
                con,
                root,
                overlays=overlays,
                trade_dates=trade_dates,
                effective_freq=effective_freq,
                names_map=names_map,
            )

        if include_flow:
            try:
                intraday_flow = _compute_multi_day_tick_flow(
                    con,
                    root,
                    sym=sym,
                    resolved_type=resolved_type,
                    trade_dates=trade_dates,
                    points=points,
                    display_name=display_name,
                )
            except Exception:
                intraday_flow = None
    finally:
        con.close()

    return {
        "symbol": sym,
        "name": display_name,
        "asset_type": resolved_type,
        "trade_date": target_day,
        "freq": freq,
        "effective_freq": effective_freq,
        "auto_downsampled": auto_downsampled,
        "truncated": truncated,
        "max_days_cap": INTRADAY_HARD_MAX_DAYS,
        "days_count": len(trade_dates),
        "trade_dates": trade_dates,
        "start_date": trade_dates[0],
        "end_date": trade_dates[-1],
        "pre_close": ref_close,
        "base_pre_close": base_pre_close if base_pre_close is not None else ref_close,
        "day_pre_closes": day_pre_closes,
        "prev_trade_date": prev_trade_date,
        "next_trade_date": next_trade_date,
        "day_boundaries": day_boundaries,
        "total_amount_yuan": _clean_float(cum_amt, 2),
        "points": points,
        "overlay_series": overlay_series,
        "intraday_flow": intraday_flow,
        "writes_performed": False,
        "llm_calls": 0,
    }


def get_macro_panel_series(
    *,
    end_date: str | None = None,
    limit: int = 120,
    db_path: Path | None = None,
) -> dict[str, Any]:
    path = (db_path or default_cockpit_db_path()).resolve()
    if not path.exists():
        return {
            "ready": False,
            "latest_day": None,
            "items": [],
            "writes_performed": False,
            "llm_calls": 0,
        }
    conn = connect_cockpit_ro(path)
    try:
        if end_date:
            rows = conn.execute(
                "SELECT * FROM market_daily_macro_panel "
                "WHERE trade_day <= ? AND (total_amount_yuan IS NOT NULL OR main_net_inflow IS NOT NULL) "
                "ORDER BY trade_day DESC LIMIT ?",
                (end_date[:10], min(max(limit, 1), 1500)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM market_daily_macro_panel "
                "WHERE total_amount_yuan IS NOT NULL OR main_net_inflow IS NOT NULL "
                "ORDER BY trade_day DESC LIMIT ?",
                (min(max(limit, 1), 1500),),
            ).fetchall()
        items = [dict(r) for r in reversed(rows)]
        return {
            "ready": bool(items),
            "latest_day": items[-1] if items else None,
            "items": items,
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()
