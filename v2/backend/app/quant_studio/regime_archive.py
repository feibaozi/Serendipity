"""Canonical A-Share Historical Regime Archive & Reverse Strategy Leaderboard (SOP AE1).

Design & Red-Line Invariants:
- Zero DB schema migrations (89 core tables unchanged):
  * 9 continuous authoritative main-cycle regimes (R01-R09, 2017-01-03 ~ 2026-12-25)
    and 3 extreme stress/surge windows (S01-S03) are defined canonically in code.
  * User custom regimes and per-regime study notes are persisted atomically to
    ``quant_lake_root / "regime_archive_user.json"`` (automatically isolated via
    ``SERENDIPITY_QUANT_LAKE_ROOT`` in tests/E2E).
- Strictly read-only against QDCData / qdc_market.sqlite / serendipity_app.sqlite
  for all fingerprints & leaderboard queries (writes_performed=False, llm_calls=0).
- ADR-01 (causal / zero lookahead), ADR-02 (missing -> None, never zero-fill),
  and timezone-aware UTC timestamps (datetime.now(timezone.utc)).
"""
from __future__ import annotations

from datetime import date
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
from typing import Any

import duckdb
import numpy as np
import polars as pl

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso


# ---------------------------------------------------------------------------
# 1. Canonical Built-In A-Share 10-Year Historical Regime Baseline
# ---------------------------------------------------------------------------

CANONICAL_INDICES: tuple[tuple[str, str, str], ...] = (
    ("000300", "000300.XSHG", "沪深300"),
    ("000905", "000905.XSHG", "中证500"),
    ("000852", "000852.XSHG", "中证1000"),
    ("399006", "399006.XSHE", "创业板指"),
)

BUILTIN_REGIMES: tuple[dict[str, Any], ...] = (
    # --- 9 continuous non-overlapping main-cycle regimes (2017-01-03 ~ 2026-12-25) ---
    {
        "regime_id": "R01_2017_bluechip_deleveraging",
        "name": "2017 蓝筹白马·去杠杆一九分化",
        "short_label": "17蓝筹一九",
        "kind": "main_cycle",
        "start_date": "2017-01-03",
        "end_date": "2018-01-26",
        "era_group": "pre_2019",
        "market_tone": "sideways",
        "macro_policy_summary": (
            "核准制末期与金融去杠杆并行，外资北向持续流入大盘白马龙头，"
            "沪深300大涨+31.1%而中证1000下跌-17.6%，呈现极致大盘一九分化与小盘杀估值。"
        ),
        "style_tags": ["核准制末期", "大盘白马极致占优", "小盘杀估值", "金融去杠杆"],
        "built_in": True,
    },
    {
        "regime_id": "R02_2018_tradewar_bear",
        "name": "2018 贸易战+去杠杆全面熊市",
        "short_label": "18贸易战熊市",
        "kind": "main_cycle",
        "start_date": "2018-01-29",
        "end_date": "2019-01-03",
        "era_group": "pre_2019",
        "market_tone": "bear",
        "macro_policy_summary": (
            "中美贸易摩擦叠加资管新规去杠杆与股权质押风险暴露，"
            "全市场单边普跌31%~37%，是检验策略熊市抗跌与防盾能力的终极考场。"
        ),
        "style_tags": ["全面单边熊市", "信用收缩", "防盾大考场", "全线普跌"],
        "built_in": True,
    },
    {
        "regime_id": "R03_2019_2021_core_asset_bull",
        "name": "2019–2021.02 核心资产·茅指数牛市",
        "short_label": "19-21核心资产牛",
        "kind": "main_cycle",
        "start_date": "2019-01-04",
        "end_date": "2021-02-18",
        "era_group": "modern_2019_2023",
        "market_tone": "bull",
        "macro_policy_summary": (
            "科创板开板开启注册制时代，公募基金爆款发行驱动核心资产与赛道龙头机构抱团，"
            "沪深300涨+90.0%、创业板指大涨+166.6%，成长质量风格极致占优。"
        ),
        "style_tags": ["注册制启幕", "机构抱团成长", "公募大年", "核心资产牛"],
        "built_in": True,
    },
    {
        "regime_id": "R04_2021_cycle_smallcap_rot",
        "name": "2021 抱团瓦解·周期与中小盘轮动",
        "short_label": "21中小盘轮动",
        "kind": "main_cycle",
        "start_date": "2021-02-19",
        "end_date": "2021-12-31",
        "era_group": "modern_2019_2023",
        "market_tone": "sideways",
        "macro_policy_summary": (
            "春节后核心资产高估值抱团瓦解，沪深300回落-14.5%，"
            "上游周期资源与专精特新中小盘全面活跃（中证1000 +22.7%），量化指增崛起。"
        ),
        "style_tags": ["风格大切换", "小盘/周期占优", "量化崛起", "抱团瓦解"],
        "built_in": True,
    },
    {
        "regime_id": "R05_2022_fed_hike_bear",
        "name": "2022 俄乌+美联储加息熊市",
        "short_label": "22加息熊市",
        "kind": "main_cycle",
        "start_date": "2022-01-04",
        "end_date": "2022-10-31",
        "era_group": "modern_2019_2023",
        "market_tone": "bear",
        "macro_policy_summary": (
            "美联储激进加息、俄乌冲突与疫情封控三重外生冲击，"
            "成长板块大幅杀估值（创业板 -30.3%、沪深300 -28.7%），考验宏观避险与择时纪律。"
        ),
        "style_tags": ["外围紧缩熊市", "成长杀估值", "宏观避险考场", "流动性收紧"],
        "built_in": True,
    },
    {
        "regime_id": "R06_2022_2023_reopen_ai_microcap",
        "name": "2022.11–2023 弱复苏·AI/红利/微盘分化",
        "short_label": "23红利AI分化",
        "kind": "main_cycle",
        "start_date": "2022-11-01",
        "end_date": "2023-12-29",
        "era_group": "modern_2019_2023",
        "market_tone": "sideways",
        "macro_policy_summary": (
            "疫后经济弱复苏下宽基指数阴跌震荡（300 -5.6%、创 -19.1%），"
            "资金哑铃型配置高股息红利、TMT/AI 主题与小微盘，结构性独立超额显著。"
        ),
        "style_tags": ["宽基阴跌震荡", "红利+小微盘独立超额", "哑铃结构", "AI主题"],
        "built_in": True,
    },
    {
        "regime_id": "R07_2024_guojiutiao_shakeout",
        "name": "2024.01–09 新国九条·微盘出清磨底",
        "short_label": "24国九条出清",
        "kind": "main_cycle",
        "start_date": "2024-01-02",
        "end_date": "2024-09-23",
        "era_group": "guojiutiao_2024_plus",
        "market_tone": "bear",
        "macro_policy_summary": (
            "年初微盘流动性踩踏与4月新国九条严监管落地，绩差壳股加速出清，"
            "中证1000下挫-23.7%，红利银行高股息成为核心避险港湾。"
        ),
        "style_tags": ["新国九条落地", "高股息避险", "绩差出清", "严监管磨底"],
        "built_in": True,
    },
    {
        "regime_id": "R08_2024_2025_policy_reversal_bull",
        "name": "2024.09–2025 924政策反转+ETF成长牛",
        "short_label": "24-25政策反转牛",
        "kind": "main_cycle",
        "start_date": "2024-09-24",
        "end_date": "2025-12-31",
        "era_group": "guojiutiao_2024_plus",
        "market_tone": "bull",
        "macro_policy_summary": (
            "924一揽子货币与资本市场组合拳引爆全面政策反转牛，宽基与行业ETF资金主导定价，"
            "中证1000涨+63.6%、创业板大涨+98.3%，高弹性进攻与跟涨能力大考。"
        ),
        "style_tags": ["全面政策反转牛", "宽基ETF主导", "高弹性行情", "成交放量"],
        "built_in": True,
    },
    {
        "regime_id": "R09_2026_consolidation_pullback",
        "name": "2026 高位退潮与成长深回调",
        "short_label": "26高位深回调",
        "kind": "main_cycle",
        "start_date": "2026-01-01",
        "end_date": "2026-12-25",
        "era_group": "guojiutiao_2024_plus",
        "market_tone": "bear",
        "macro_policy_summary": (
            "牛市高位后估值消化与风险偏好回落，成长板块深度回调（创业板 -33.5%、最大回撤约-50%），"
            "防御风格回归，作为最新样本外真实防守检验窗口。"
        ),
        "style_tags": ["高位估值消化", "防御回归", "最新样本外", "成长深回调"],
        "built_in": True,
    },
    # --- 3 overlapping extreme stress / surge windows ---
    {
        "regime_id": "S01_2020_covid_shock",
        "name": "2020 疫情流动性休克",
        "short_label": "20疫情休克",
        "kind": "stress_window",
        "start_date": "2020-01-20",
        "end_date": "2020-03-23",
        "era_group": "stress_window",
        "market_tone": "stress",
        "macro_policy_summary": (
            "新冠疫情突发叠加全球美元流动性枯竭，节后千股跌停与3月外资急撤，"
            "专测突发性黑天鹅冲击下的策略回撤与风控响应。"
        ),
        "style_tags": ["突发黑天鹅", "全球流动性休克", "极端压力窗"],
        "built_in": True,
    },
    {
        "regime_id": "S02_2024_microcap_stampede",
        "name": "2024 初微盘流动性踩踏",
        "short_label": "24微盘踩踏",
        "kind": "stress_window",
        "start_date": "2024-01-02",
        "end_date": "2024-02-05",
        "era_group": "stress_window",
        "market_tone": "stress",
        "macro_policy_summary": (
            "DMA/量化微盘集中降杠杆引发流动性螺旋挤兑，沪深300仅跌-5.5%而中证1000暴跌-26.7%，"
            "专测策略是否暗含微盘/低流动性踩踏暴露。"
        ),
        "style_tags": ["微盘踩踏", "流动性挤兑", "大小盘极度撕裂", "极端压力窗"],
        "built_in": True,
    },
    {
        "regime_id": "S03_2024_924_surge",
        "name": "2024.924 史诗级踏空脉冲",
        "short_label": "924踏空脉冲",
        "kind": "stress_window",
        "start_date": "2024-09-24",
        "end_date": "2024-10-08",
        "era_group": "stress_window",
        "market_tone": "bull",
        "macro_policy_summary": (
            "短短6个交易日内沪深300暴涨+27.0%、创业板暴涨+57.9%，"
            "专测择时/减仓或防守策略在暴力反转时的踏空成本。"
        ),
        "style_tags": ["政策暴力反转", "踏空测试窗", "脉冲行情"],
        "built_in": True,
    },
)

BUILTIN_REGIME_MAP: dict[str, dict[str, Any]] = {
    r["regime_id"]: dict(r) for r in BUILTIN_REGIMES
}

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REGIME_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{2,64}$")

_INDEX_SERIES_CACHE_LOCK = threading.Lock()
_INDEX_SERIES_CACHE: dict[tuple[str, str], tuple[str, dict[str, pl.DataFrame]]] = {}
_FINGERPRINT_CACHE: dict[tuple[str, str, str, str], dict[str, Any]] = {}


def clear_regime_archive_caches() -> None:
    """Clear process-level index & fingerprint caches (useful in unit tests)."""
    with _INDEX_SERIES_CACHE_LOCK:
        _INDEX_SERIES_CACHE.clear()
        _FINGERPRINT_CACHE.clear()


# ---------------------------------------------------------------------------
# 2. Read-Only Index Bar Loader & Market Fingerprint Engine
# ---------------------------------------------------------------------------

def _load_canonical_index_frames(
    cfg: QuantStudioConfig,
) -> tuple[str, dict[str, pl.DataFrame]]:
    """Load daily (trade_day, close, amount) for the 4 canonical broad indices strictly read-only."""
    cache_key = (str(cfg.qdc_root), str(cfg.market_db_path or ""))
    with _INDEX_SERIES_CACHE_LOCK:
        cached = _INDEX_SERIES_CACHE.get(cache_key)
        if cached is not None:
            return cached

    frames: dict[str, pl.DataFrame] = {}
    source = "unavailable"
    sym_to_code = {sym: code for code, sym, _ in CANONICAL_INDICES}
    all_symbols = sorted(sym_to_code.keys())

    # 1. Primary: read-only QDCData/cn_index_1d/full/*.parquet (full 2017-2026 coverage)
    idx_dir = cfg.qdc_root / "cn_index_1d" / "full"
    if idx_dir.is_dir() and any(idx_dir.glob("*.parquet")):
        glob_pat = str(idx_dir / "*.parquet").replace("\\", "/")
        con = None
        try:
            con = duckdb.connect()
            ph = ",".join(f"'{s}'" for s in all_symbols)
            rows = con.sql(
                f"""
                SELECT
                    symbol,
                    strftime(to_timestamp(ts / 1000) + INTERVAL 8 HOURS, '%Y-%m-%d') AS trade_day,
                    CAST(close AS DOUBLE) AS close,
                    CAST(amount AS DOUBLE) AS amount
                FROM read_parquet('{glob_pat}')
                WHERE symbol IN ({ph}) AND close IS NOT NULL AND close > 0
                ORDER BY symbol ASC, trade_day ASC
                """
            ).fetchall()
            if rows:
                source = "qdc_parquet"
                by_code: dict[str, dict[str, tuple[float, float | None]]] = {}
                for sym, td, close_v, amt_v in rows:
                    code = sym_to_code.get(str(sym))
                    if not code:
                        continue
                    amt_clean = float(amt_v) if (amt_v is not None and math.isfinite(float(amt_v)) and float(amt_v) > 0) else None
                    by_code.setdefault(code, {})[str(td)] = (float(close_v), amt_clean)
                for code, day_map in by_code.items():
                    sorted_items = sorted(day_map.items())
                    frames[code] = pl.DataFrame(
                        {
                            "trade_day": [k for k, _ in sorted_items],
                            "close": [v[0] for _, v in sorted_items],
                            "amount": [v[1] for _, v in sorted_items],
                        },
                        schema={"trade_day": pl.Utf8, "close": pl.Float64, "amount": pl.Float64},
                    )
        except Exception:
            frames = {}
            source = "unavailable"
        finally:
            if con is not None:
                con.close()

    # 2. Fallback: read-only qdc_market.sqlite (index_daily)
    if not frames and cfg.market_db_path is not None and cfg.market_db_path.is_file():
        conn = None
        try:
            conn = sqlite3.connect(
                cfg.market_db_path.resolve().as_uri() + "?mode=ro",
                uri=True,
                timeout=15.0,
            )
            conn.execute("PRAGMA query_only=ON")
            cols = {r[1] for r in conn.execute("PRAGMA table_info(index_daily)").fetchall()}
            code_col = "index_code" if "index_code" in cols else ("symbol" if "symbol" in cols else None)
            day_col = "trade_day" if "trade_day" in cols else ("trade_date" if "trade_date" in cols else None)
            amt_col = "amount_yuan" if "amount_yuan" in cols else ("amount" if "amount" in cols else None)
            if code_col and day_col and "close" in cols:
                cands = sorted(set(all_symbols) | {code for code, _, _ in CANONICAL_INDICES})
                ph = ",".join("?" for _ in cands)
                amt_expr = amt_col if amt_col else "NULL"
                rows = conn.execute(
                    f"""
                    SELECT {code_col}, {day_col}, close, {amt_expr}
                    FROM index_daily
                    WHERE {code_col} IN ({ph}) AND close IS NOT NULL AND close > 0
                    ORDER BY {day_col} ASC
                    """,
                    cands,
                ).fetchall()
                if rows:
                    source = "qdc_market_sqlite"
                    by_code = {}
                    for raw_code, td, close_v, amt_v in rows:
                        code6 = str(raw_code).split(".")[0]
                        if code6 not in {c for c, _, _ in CANONICAL_INDICES}:
                            continue
                        amt_clean = float(amt_v) if (amt_v is not None and math.isfinite(float(amt_v)) and float(amt_v) > 0) else None
                        by_code.setdefault(code6, {})[str(td)] = (float(close_v), amt_clean)
                    for code, day_map in by_code.items():
                        sorted_items = sorted(day_map.items())
                        frames[code] = pl.DataFrame(
                            {
                                "trade_day": [k for k, _ in sorted_items],
                                "close": [v[0] for _, v in sorted_items],
                                "amount": [v[1] for _, v in sorted_items],
                            },
                            schema={"trade_day": pl.Utf8, "close": pl.Float64, "amount": pl.Float64},
                        )
        except Exception:
            frames = {}
            source = "unavailable"
        finally:
            if conn is not None:
                conn.close()

    result = (source, frames)
    with _INDEX_SERIES_CACHE_LOCK:
        _INDEX_SERIES_CACHE[cache_key] = result
    return result


def load_benchmark_returns_readonly(
    benchmark_code: str,
    trade_days: list[str],
    *,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, float] | None:
    """Load daily simple returns for a benchmark index strictly read-only.

    Returns ``None`` if insufficient real bars exist (ADR-02: never fabricate 0.0 series).
    """
    if not trade_days:
        return None
    cfg = quant_config or get_quant_config()
    code6 = str(benchmark_code or "000300.XSHG").strip().upper().split(".")[0]
    day_set = set(trade_days)

    # Fast path from cached canonical frames
    _, frames = _load_canonical_index_frames(cfg)
    df = frames.get(code6)
    closes: list[tuple[str, float]] = []
    if df is not None and df.height >= 2:
        closes = list(zip(df["trade_day"].to_list(), df["close"].to_list()))
    else:
        # Fallback for non-canonical index codes (e.g., 000906, 000016, etc.)
        candidates = sorted({code6, f"{code6}.XSHG", f"{code6}.XSHE", f"{code6}.SH", f"{code6}.SZ"})
        idx_dir = cfg.qdc_root / "cn_index_1d" / "full"
        if idx_dir.is_dir() and any(idx_dir.glob("*.parquet")):
            glob_pat = str(idx_dir / "*.parquet").replace("\\", "/")
            con = None
            try:
                con = duckdb.connect()
                ph = ",".join(f"'{c}'" for c in candidates)
                rows = con.sql(
                    f"""
                    SELECT
                        strftime(to_timestamp(ts / 1000) + INTERVAL 8 HOURS, '%Y-%m-%d') AS td,
                        CAST(close AS DOUBLE) AS close
                    FROM read_parquet('{glob_pat}')
                    WHERE symbol IN ({ph}) AND close IS NOT NULL AND close > 0
                    ORDER BY td ASC
                    """
                ).fetchall()
                seen = {str(td): float(c) for td, c in rows}
                closes = sorted(seen.items())
            except Exception:
                closes = []
            finally:
                if con is not None:
                    con.close()
        if not closes and cfg.market_db_path is not None and cfg.market_db_path.is_file():
            conn = None
            try:
                conn = sqlite3.connect(
                    cfg.market_db_path.resolve().as_uri() + "?mode=ro",
                    uri=True,
                    timeout=15.0,
                )
                conn.execute("PRAGMA query_only=ON")
                cols = {r[1] for r in conn.execute("PRAGMA table_info(index_daily)").fetchall()}
                code_col = "index_code" if "index_code" in cols else ("symbol" if "symbol" in cols else None)
                day_col = "trade_day" if "trade_day" in cols else ("trade_date" if "trade_date" in cols else None)
                if code_col and day_col and "close" in cols:
                    ph = ",".join("?" for _ in candidates)
                    rows = conn.execute(
                        f"SELECT {day_col}, close FROM index_daily WHERE {code_col} IN ({ph}) AND close > 0 ORDER BY {day_col} ASC",
                        candidates,
                    ).fetchall()
                    seen = {str(td): float(c) for td, c in rows}
                    closes = sorted(seen.items())
            except Exception:
                closes = []
            finally:
                if conn is not None:
                    conn.close()

    if len(closes) < 2:
        return None

    ret_map: dict[str, float] = {}
    prev_c: float | None = None
    for td, c in closes:
        if prev_c is not None and prev_c > 0:
            ret_map[td] = (c / prev_c) - 1.0
        else:
            ret_map[td] = 0.0
        prev_c = c

    matched = {td: ret_map[td] for td in trade_days if td in ret_map and td in day_set}
    if len(matched) < 2:
        return None
    return matched


def _compute_close_stats(
    df: pl.DataFrame | None,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    if df is None or df.is_empty():
        return {
            "trading_days": 0,
            "return": None,
            "max_drawdown": None,
            "volatility_annual": None,
            "avg_daily_amount_yuan": None,
        }
    sub = df.filter((pl.col("trade_day") >= start_date) & (pl.col("trade_day") <= end_date))
    n = sub.height
    if n < 2:
        return {
            "trading_days": n,
            "return": None,
            "max_drawdown": None,
            "volatility_annual": None,
            "avg_daily_amount_yuan": None,
        }

    # Include immediately preceding close when available so 1st day return is accurate
    prev_rows = df.filter(pl.col("trade_day") < start_date).tail(1)
    closes = sub["close"].to_numpy().astype(np.float64)
    base_close = float(prev_rows["close"][0]) if prev_rows.height == 1 else float(closes[0])
    total_ret = float(closes[-1] / max(base_close, 1e-12) - 1.0)

    # Max drawdown within [start_date, end_date] anchored at base_close
    path = np.concatenate([[base_close], closes]) if prev_rows.height == 1 else closes
    peaks = np.maximum.accumulate(path)
    dds = np.where(peaks > 0, (path / peaks) - 1.0, 0.0)
    max_dd = float(np.min(dds))

    rets = np.diff(path) / np.maximum(path[:-1], 1e-12)
    fin_rets = rets[np.isfinite(rets)]
    vol_ann = float(np.std(fin_rets, ddof=1) * math.sqrt(252.0)) if len(fin_rets) >= 2 else None

    avg_amt: float | None = None
    if "amount" in sub.columns:
        amts = sub["amount"].drop_nulls().to_numpy().astype(np.float64)
        pos_amts = amts[np.isfinite(amts) & (amts > 0)]
        if len(pos_amts) > 0:
            avg_amt = float(np.mean(pos_amts))

    return {
        "trading_days": int(n),
        "return": round(total_ret, 6),
        "max_drawdown": round(max_dd, 6),
        "volatility_annual": round(vol_ann, 6) if vol_ann is not None else None,
        "avg_daily_amount_yuan": round(avg_amt, 2) if avg_amt is not None else None,
    }


def compute_regime_fingerprint(
    start_date: str,
    end_date: str,
    *,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Compute objective QDC market fingerprint for [start_date, end_date] strictly read-only."""
    cfg = quant_config or get_quant_config()
    sd = str(start_date).strip()[:10]
    ed = str(end_date).strip()[:10]
    cache_key = (str(cfg.qdc_root), str(cfg.market_db_path or ""), sd, ed)
    with _INDEX_SERIES_CACHE_LOCK:
        cached = _FINGERPRINT_CACHE.get(cache_key)
        if cached is not None:
            return json.loads(json.dumps(cached))

    source, frames = _load_canonical_index_frames(cfg)
    indices: dict[str, dict[str, Any]] = {}
    for code, sym, zh_name in CANONICAL_INDICES:
        st = _compute_close_stats(frames.get(code), sd, ed)
        indices[code] = {
            "code": code,
            "symbol": sym,
            "name": zh_name,
            "trading_days": st["trading_days"],
            "return": st["return"],
            "max_drawdown": st["max_drawdown"],
        }

    hs300_st = _compute_close_stats(frames.get("000300"), sd, ed)
    ret_300 = indices["000300"]["return"]
    ret_500 = indices["000905"]["return"]
    ret_1000 = indices["000852"]["return"]
    ret_cyb = indices["399006"]["return"]
    small_minus_large = (
        round(float(ret_1000) - float(ret_300), 6)
        if (ret_1000 is not None and ret_300 is not None)
        else None
    )

    trading_days_vals = [v["trading_days"] for v in indices.values() if v["trading_days"] > 0]
    trading_days = max(trading_days_vals) if trading_days_vals else None

    result: dict[str, Any] = {
        "start_date": sd,
        "end_date": ed,
        "trading_days": trading_days,
        "data_source": source,
        "indices": indices,
        "ret_300": ret_300,
        "ret_500": ret_500,
        "ret_1000": ret_1000,
        "ret_cyb": ret_cyb,
        "dd_300": indices["000300"]["max_drawdown"],
        "dd_500": indices["000905"]["max_drawdown"],
        "dd_1000": indices["000852"]["max_drawdown"],
        "dd_cyb": indices["399006"]["max_drawdown"],
        "small_minus_large": small_minus_large,
        "hs300_volatility_annual": hs300_st["volatility_annual"],
        "hs300_avg_daily_amount_yuan": hs300_st["avg_daily_amount_yuan"],
    }

    with _INDEX_SERIES_CACHE_LOCK:
        _FINGERPRINT_CACHE[cache_key] = json.loads(json.dumps(result))
    return result


# ---------------------------------------------------------------------------
# 3. User Custom Regimes & Notes JSON Persistence (Zero DDL)
# ---------------------------------------------------------------------------

def _user_archive_path(cfg: QuantStudioConfig) -> Path:
    return cfg.quant_lake_root / "regime_archive_user.json"


def _read_user_archive(cfg: QuantStudioConfig) -> dict[str, Any]:
    path = _user_archive_path(cfg)
    if not path.is_file():
        return {"notes": {}, "custom_regimes": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {"notes": {}, "custom_regimes": {}}
        notes = raw.get("notes") if isinstance(raw.get("notes"), dict) else {}
        custom = raw.get("custom_regimes") if isinstance(raw.get("custom_regimes"), dict) else {}
        return {"notes": dict(notes), "custom_regimes": dict(custom)}
    except Exception:
        return {"notes": {}, "custom_regimes": {}}


def _atomic_write_user_archive(cfg: QuantStudioConfig, payload: dict[str, Any]) -> Path:
    path = _user_archive_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(payload, ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=".regime_user_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        raise
    return path


def _validate_iso_date(val: str, field_name: str) -> str:
    s = str(val or "").strip()[:10]
    if not _DATE_RE.match(s):
        raise ValueError(f"{field_name} must be YYYY-MM-DD, got: {val!r}")
    date.fromisoformat(s)
    return s


def _slugify_custom_id(name: str, start_date: str, end_date: str) -> str:
    ascii_part = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()[:24]
    sd_tag = start_date.replace("-", "")
    ed_tag = end_date.replace("-", "")
    if ascii_part:
        return f"C_{sd_tag}_{ascii_part}"[:60]
    return f"C_{sd_tag}_{ed_tag}"[:60]


def list_regime_archive(
    *,
    quant_config: QuantStudioConfig | None = None,
    include_fingerprints: bool = True,
) -> dict[str, Any]:
    """Return merged authoritative built-in regimes (with user notes) + user custom regimes."""
    cfg = quant_config or get_quant_config()
    user_data = _read_user_archive(cfg)
    notes_map: dict[str, Any] = user_data.get("notes", {})
    custom_map: dict[str, Any] = user_data.get("custom_regimes", {})

    items: list[dict[str, Any]] = []
    for base in BUILTIN_REGIMES:
        item = dict(base)
        note_rec = notes_map.get(item["regime_id"])
        if isinstance(note_rec, dict):
            item["user_note"] = str(note_rec.get("user_note") or "")
            item["note_updated_at"] = note_rec.get("updated_at")
        elif isinstance(note_rec, str):
            item["user_note"] = note_rec
            item["note_updated_at"] = None
        else:
            item["user_note"] = ""
            item["note_updated_at"] = None
        if include_fingerprints:
            item["fingerprint"] = compute_regime_fingerprint(
                item["start_date"], item["end_date"], quant_config=cfg
            )
        items.append(item)

    custom_items: list[dict[str, Any]] = []
    for rid, rec in sorted(custom_map.items(), key=lambda kv: (str(kv[1].get("start_date", "")), kv[0])):
        if not isinstance(rec, dict) or rid in BUILTIN_REGIME_MAP:
            continue
        item = {
            "regime_id": rid,
            "name": str(rec.get("name") or rid),
            "short_label": str(rec.get("short_label") or rec.get("name") or rid)[:14],
            "kind": "custom",
            "start_date": str(rec.get("start_date") or ""),
            "end_date": str(rec.get("end_date") or ""),
            "era_group": str(rec.get("era_group") or "custom"),
            "market_tone": str(rec.get("market_tone") or "sideways"),
            "macro_policy_summary": str(rec.get("macro_policy_summary") or ""),
            "style_tags": list(rec.get("style_tags") or []),
            "built_in": False,
            "user_note": str(rec.get("user_note") or ""),
            "note_updated_at": rec.get("updated_at"),
            "created_at": rec.get("created_at"),
            "updated_at": rec.get("updated_at"),
        }
        if include_fingerprints and item["start_date"] and item["end_date"]:
            item["fingerprint"] = compute_regime_fingerprint(
                item["start_date"], item["end_date"], quant_config=cfg
            )
        custom_items.append(item)

    all_items = items + custom_items
    return {
        "count": len(all_items),
        "built_in_count": len(items),
        "main_cycle_count": sum(1 for x in items if x["kind"] == "main_cycle"),
        "stress_window_count": sum(1 for x in items if x["kind"] == "stress_window"),
        "custom_count": len(custom_items),
        "writes_performed": False,
        "llm_calls": 0,
        "items": all_items,
    }


def upsert_custom_regime_or_note(
    *,
    regime_id: str | None = None,
    name: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    macro_policy_summary: str | None = None,
    style_tags: list[str] | None = None,
    user_note: str | None = None,
    market_tone: str | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Save a study note on a built-in regime, or create/update a user custom regime."""
    cfg = quant_config or get_quant_config()
    user_data = _read_user_archive(cfg)
    now = utc_now_iso()
    rid = str(regime_id).strip() if regime_id else ""

    # Case A: updating note on an authoritative built-in regime
    if rid and rid in BUILTIN_REGIME_MAP:
        built_in = BUILTIN_REGIME_MAP[rid]
        if start_date is not None:
            sd = _validate_iso_date(start_date, "start_date")
            if sd != built_in["start_date"]:
                raise ValueError(
                    f"Built-in regime {rid} start_date cannot be modified "
                    f"(expected {built_in['start_date']}, got {sd})"
                )
        if end_date is not None:
            ed = _validate_iso_date(end_date, "end_date")
            if ed != built_in["end_date"]:
                raise ValueError(
                    f"Built-in regime {rid} end_date cannot be modified "
                    f"(expected {built_in['end_date']}, got {ed})"
                )
        note_clean = str(user_note or "").strip()[:2000]
        user_data.setdefault("notes", {})[rid] = {
            "user_note": note_clean,
            "updated_at": now,
        }
        _atomic_write_user_archive(cfg, user_data)
        out = dict(built_in)
        out["user_note"] = note_clean
        out["note_updated_at"] = now
        out["fingerprint"] = compute_regime_fingerprint(
            out["start_date"], out["end_date"], quant_config=cfg
        )
        return {"action": "note_updated", "regime": out, "llm_calls": 0}

    # Case B: create or update a user custom regime
    existing = user_data.get("custom_regimes", {}).get(rid) if rid else None
    eff_name = str(name if name is not None else (existing or {}).get("name") or "").strip()[:80]
    if not eff_name:
        raise ValueError("Custom regime requires a non-empty name")

    eff_sd = _validate_iso_date(
        start_date if start_date is not None else (existing or {}).get("start_date", ""),
        "start_date",
    )
    eff_ed = _validate_iso_date(
        end_date if end_date is not None else (existing or {}).get("end_date", ""),
        "end_date",
    )
    if eff_sd >= eff_ed:
        raise ValueError(f"start_date ({eff_sd}) must be strictly earlier than end_date ({eff_ed})")

    if not rid:
        base_id = _slugify_custom_id(eff_name, eff_sd, eff_ed)
        rid = base_id
        suffix = 2
        while rid in BUILTIN_REGIME_MAP or rid in user_data.get("custom_regimes", {}):
            rid = f"{base_id[:55]}_{suffix}"
            suffix += 1
    else:
        if not _REGIME_ID_RE.match(rid):
            raise ValueError(f"Invalid custom regime_id format: {rid!r}")

    eff_summary = (
        str(macro_policy_summary).strip()[:600]
        if macro_policy_summary is not None
        else str((existing or {}).get("macro_policy_summary") or "")
    )
    eff_tags = (
        [str(t).strip()[:32] for t in style_tags if str(t).strip()][:8]
        if style_tags is not None
        else list((existing or {}).get("style_tags") or [])
    )
    eff_note = (
        str(user_note).strip()[:2000]
        if user_note is not None
        else str((existing or {}).get("user_note") or "")
    )
    allowed_tones = {"bull", "bear", "sideways", "stress"}
    eff_tone = (
        str(market_tone).strip().lower()
        if market_tone is not None and str(market_tone).strip().lower() in allowed_tones
        else str((existing or {}).get("market_tone") or "sideways")
    )

    rec = {
        "regime_id": rid,
        "name": eff_name,
        "short_label": eff_name[:14],
        "kind": "custom",
        "start_date": eff_sd,
        "end_date": eff_ed,
        "era_group": "custom",
        "market_tone": eff_tone,
        "macro_policy_summary": eff_summary,
        "style_tags": eff_tags,
        "built_in": False,
        "user_note": eff_note,
        "created_at": (existing or {}).get("created_at") or now,
        "updated_at": now,
    }
    user_data.setdefault("custom_regimes", {})[rid] = rec
    _atomic_write_user_archive(cfg, user_data)

    out = dict(rec)
    out["note_updated_at"] = now
    out["fingerprint"] = compute_regime_fingerprint(eff_sd, eff_ed, quant_config=cfg)
    return {
        "action": "custom_updated" if existing else "custom_created",
        "regime": out,
        "llm_calls": 0,
    }


def delete_custom_regime(
    regime_id: str,
    *,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Delete a user custom regime; built-in regimes raise ValueError (mapped to HTTP 409)."""
    rid = str(regime_id or "").strip()
    if rid in BUILTIN_REGIME_MAP:
        raise ValueError(f"Built-in canonical regime cannot be deleted: {rid}")
    cfg = quant_config or get_quant_config()
    user_data = _read_user_archive(cfg)
    custom_map = user_data.get("custom_regimes", {})
    if rid not in custom_map:
        raise KeyError(f"Custom regime not found: {rid}")
    deleted = custom_map.pop(rid)
    _atomic_write_user_archive(cfg, user_data)
    return {
        "deleted": True,
        "regime_id": rid,
        "name": deleted.get("name"),
        "llm_calls": 0,
    }


# ---------------------------------------------------------------------------
# 4. Shared Objective Regime Slice Grading & Reverse Strategy Leaderboard
# ---------------------------------------------------------------------------

def grade_regime_performance(
    *,
    strategy_return: float,
    benchmark_return: float | None,
    excess_return: float | None,
    sharpe: float | None,
    max_drawdown: float,
    benchmark_max_drawdown: float | None,
    drawdown_ratio: float | None,
    market_tone: str = "sideways",
    kind: str = "main_cycle",
) -> str:
    """Objective 4-tier regime grade: 'excel' | 'pass' | 'weak' | 'fail' (SOP §3.2)."""
    is_bear_or_stress = (
        kind == "stress_window"
        or market_tone in ("bear", "stress")
        or (benchmark_return is not None and benchmark_return <= -0.10)
    )
    ex = excess_return if excess_return is not None else 0.0
    sh = sharpe if sharpe is not None else 0.0
    dd_abs = abs(max_drawdown)
    b_dd_abs = abs(benchmark_max_drawdown) if benchmark_max_drawdown is not None else None
    dd_better_than_bench = (
        (b_dd_abs is not None and dd_abs <= b_dd_abs + 1e-9)
        or (drawdown_ratio is not None and drawdown_ratio <= 1.0)
    )

    # Check fail first (severe underperformance or deep worse-than-benchmark drawdown)
    if (benchmark_return is not None and ex < -0.10) or (
        max_drawdown < -0.25 and b_dd_abs is not None and dd_abs > b_dd_abs
    ):
        return "fail"

    # Excel
    if is_bear_or_stress:
        if strategy_return > 0.0 or (
            benchmark_return is not None
            and ex >= 0.10
            and (drawdown_ratio is None or drawdown_ratio <= 0.70)
        ):
            return "excel"
    else:
        if (benchmark_return is not None and ex >= 0.08) or sh >= 1.0:
            return "excel"

    # Pass
    if (benchmark_return is not None and ex > 0.0) or (
        strategy_return > 0.0 and dd_better_than_bench
    ):
        return "pass"

    return "weak"


def compute_equity_slice_on_window(
    equity_df: pl.DataFrame,
    start_date: str,
    end_date: str,
    *,
    risk_free_rate: float = 0.02,
    market_tone: str = "sideways",
    kind: str = "main_cycle",
    min_days: int = 5,
    benchmark_code: str = "000300.XSHG",
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any] | None:
    """Slice an equity_df onto [start_date, end_date] and compute standardized regime metrics."""
    if equity_df.is_empty() or "trade_day" not in equity_df.columns or "nav" not in equity_df.columns:
        return None
    sub = equity_df.filter(
        (pl.col("trade_day") >= start_date) & (pl.col("trade_day") <= end_date)
    ).sort("trade_day")
    n = sub.height
    if n < min_days:
        return None

    nav = sub["nav"].to_numpy().astype(np.float64)
    if "daily_return" in sub.columns:
        daily_ret = sub["daily_return"].to_numpy().astype(np.float64)
    else:
        daily_ret = np.concatenate([[0.0], np.diff(nav) / np.maximum(nav[:-1], 1e-12)])

    # Anchor start NAV at immediately preceding day if available in full equity_df
    prev_sub = equity_df.filter(pl.col("trade_day") < start_date).sort("trade_day").tail(1)
    start_nav = float(prev_sub["nav"][0]) if prev_sub.height == 1 else float(nav[0])
    strat_ret = float(nav[-1] / max(start_nav, 1e-12) - 1.0)

    years = max(n / 252.0, 1.0 / 252.0)
    ann_ret = float((1.0 + strat_ret) ** (1.0 / years) - 1.0) if (1.0 + strat_ret) > 0 else -1.0

    fin_r = daily_ret[np.isfinite(daily_ret)]
    rf_daily = float(risk_free_rate) / 252.0
    if len(fin_r) >= 2 and float(np.std(fin_r, ddof=1)) > 1e-12:
        sharpe: float | None = float(((np.mean(fin_r) - rf_daily) / np.std(fin_r, ddof=1)) * math.sqrt(252.0))
    else:
        sharpe = None

    nav_path = np.concatenate([[start_nav], nav]) if prev_sub.height == 1 else nav
    peaks = np.maximum.accumulate(nav_path)
    dds = np.where(peaks > 0, (nav_path / peaks) - 1.0, 0.0)
    max_dd = float(np.min(dds))
    calmar: float | None = float(ann_ret / abs(max_dd)) if abs(max_dd) > 1e-9 else None

    # Benchmark series (detect flat 1.0 benchmark_nav and backfill read-only if needed)
    has_real_bench = False
    bench_nav = (
        sub["benchmark_nav"].to_numpy().astype(np.float64)
        if "benchmark_nav" in sub.columns
        else None
    )
    if bench_nav is not None and len(bench_nav) == n:
        if float(np.nanmax(bench_nav) - np.nanmin(bench_nav)) > 1e-6:
            has_real_bench = True

    bench_ret_total: float | None = None
    bench_max_dd: float | None = None
    if has_real_bench and bench_nav is not None:
        start_bnav = (
            float(prev_sub["benchmark_nav"][0])
            if (prev_sub.height == 1 and "benchmark_nav" in prev_sub.columns)
            else float(bench_nav[0])
        )
        bench_ret_total = float(bench_nav[-1] / max(start_bnav, 1e-12) - 1.0)
        b_path = np.concatenate([[start_bnav], bench_nav]) if prev_sub.height == 1 else bench_nav
        b_peaks = np.maximum.accumulate(b_path)
        b_dds = np.where(b_peaks > 0, (b_path / b_peaks) - 1.0, 0.0)
        bench_max_dd = float(np.min(b_dds))
    else:
        td_list = [str(d) for d in sub["trade_day"].to_list()]
        ret_map = load_benchmark_returns_readonly(
            benchmark_code, td_list, quant_config=quant_config
        )
        if ret_map is not None:
            b_daily = np.array([ret_map.get(td, 0.0) for td in td_list], dtype=np.float64)
            b_curve = np.cumprod(1.0 + b_daily)
            bench_ret_total = float(b_curve[-1] - 1.0)
            b_path = np.concatenate([[1.0], b_curve])
            b_peaks = np.maximum.accumulate(b_path)
            b_dds = np.where(b_peaks > 0, (b_path / b_peaks) - 1.0, 0.0)
            bench_max_dd = float(np.min(b_dds))

    excess_ret = (
        float(strat_ret - bench_ret_total) if bench_ret_total is not None else None
    )
    if bench_max_dd is not None and abs(bench_max_dd) > 1e-9:
        dd_ratio: float | None = float(abs(max_dd) / max(abs(bench_max_dd), 0.01))
    else:
        dd_ratio = None

    grade = grade_regime_performance(
        strategy_return=strat_ret,
        benchmark_return=bench_ret_total,
        excess_return=excess_ret,
        sharpe=sharpe,
        max_drawdown=max_dd,
        benchmark_max_drawdown=bench_max_dd,
        drawdown_ratio=dd_ratio,
        market_tone=market_tone,
        kind=kind,
    )

    return {
        "trading_days": int(n),
        "strategy_return": round(strat_ret, 6),
        "benchmark_return": round(bench_ret_total, 6) if bench_ret_total is not None else None,
        "excess_return": round(excess_ret, 6) if excess_ret is not None else None,
        "annual_return": round(ann_ret, 6),
        "sharpe": round(sharpe, 4) if sharpe is not None else None,
        "max_drawdown": round(max_dd, 6),
        "benchmark_max_drawdown": round(bench_max_dd, 6) if bench_max_dd is not None else None,
        "drawdown_ratio": round(dd_ratio, 4) if dd_ratio is not None else None,
        "calmar": round(calmar, 4) if calmar is not None else None,
        "grade": grade,
    }


ALLOWED_LEADERBOARD_SORT_KEYS = frozenset(
    {
        "sharpe",
        "strategy_return",
        "excess_return",
        "annual_return",
        "max_drawdown",
        "drawdown_ratio",
        "calmar",
    }
)


def rank_strategies_on_regime(
    regime_id: str,
    *,
    sort_by: str = "sharpe",
    limit: int = 50,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Read-only reverse leaderboard: rank all tested strategies on a chosen historical regime."""
    if sort_by not in ALLOWED_LEADERBOARD_SORT_KEYS:
        raise ValueError(
            f"Unsupported sort_by={sort_by!r}; allowed: {sorted(ALLOWED_LEADERBOARD_SORT_KEYS)}"
        )
    cfg = quant_config or get_quant_config()
    archive = list_regime_archive(quant_config=cfg, include_fingerprints=True)
    target = next((r for r in archive["items"] if r["regime_id"] == regime_id), None)
    if target is None:
        raise KeyError(f"Regime not found: {regime_id}")

    sd = str(target["start_date"])
    ed = str(target["end_date"])
    kind = str(target.get("kind") or "main_cycle")
    tone = str(target.get("market_tone") or "sideways")
    cal_days = (date.fromisoformat(ed) - date.fromisoformat(sd)).days
    min_days = 5 if (kind == "stress_window" or cal_days < 40) else 20

    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT
                r.run_id,
                r.strategy_id,
                r.strategy_version,
                r.engine_type,
                r.universe_id,
                r.benchmark_code,
                r.start_date,
                r.end_date,
                r.trading_days,
                r.lake_run_rel_dir,
                r.created_at,
                s.name AS strategy_name,
                s.strategy_kind,
                s.status AS strategy_status,
                s.source_metadata_json
            FROM quant_backtest_run_v1 r
            LEFT JOIN quant_strategy_v1 s ON s.strategy_id = r.strategy_id
            WHERE r.status IN ('succeeded', 'completed')
              AND r.start_date <= ?
              AND r.end_date >= ?
            ORDER BY
                CASE WHEN r.engine_type = 'event_astock' THEN 0 ELSE 1 END ASC,
                r.created_at DESC
            """,
            (ed, sd),
        ).fetchall()
    finally:
        conn.close()

    # Deduplicate per strategy_id: keep first (prefers event_astock & most recent) that has valid slice
    entries: list[dict[str, Any]] = []
    seen_strategies: set[str] = set()
    for row in rows:
        sid = str(row["strategy_id"])
        if sid in seen_strategies:
            continue
        rel = row["lake_run_rel_dir"] or f"runs/{row['run_id']}"
        eq_path = cfg.quant_lake_root / rel / "equity.parquet"
        if not eq_path.is_file():
            continue
        try:
            eq_df = pl.read_parquet(eq_path)
        except Exception:
            continue
        metrics = compute_equity_slice_on_window(
            eq_df,
            sd,
            ed,
            market_tone=tone,
            kind=kind,
            min_days=min_days,
            benchmark_code=str(row["benchmark_code"] or "000300.XSHG"),
            quant_config=cfg,
        )
        if metrics is None:
            continue
        seen_strategies.add(sid)

        meta: dict[str, Any] = {}
        try:
            parsed = json.loads(row["source_metadata_json"] or "{}")
            if isinstance(parsed, dict):
                meta = parsed
        except Exception:
            meta = {}

        entries.append(
            {
                "strategy_id": sid,
                "strategy_name": str(row["strategy_name"] or sid),
                "strategy_kind": str(row["strategy_kind"] or "declarative"),
                "status": str(row["strategy_status"] or "draft"),
                "strategy_role": meta.get("strategy_role"),
                "study_note": meta.get("study_note"),
                "run_id": str(row["run_id"]),
                "strategy_version": str(row["strategy_version"] or ""),
                "engine_type": str(row["engine_type"] or ""),
                "universe_id": str(row["universe_id"] or ""),
                "benchmark_code": str(row["benchmark_code"] or ""),
                **metrics,
            }
        )

    # Sort with None always last
    ascending = sort_by == "drawdown_ratio"

    def _sort_key(item: dict[str, Any]) -> tuple[int, float]:
        val = item.get(sort_by)
        if val is None or not math.isfinite(float(val)):
            return (1, 0.0)
        return (0, float(val) if ascending else -float(val))

    entries.sort(key=_sort_key)
    limited = entries[: max(1, min(int(limit), 200))]
    for idx, item in enumerate(limited, start=1):
        item["rank"] = idx

    return {
        "regime": target,
        "sort_by": sort_by,
        "total_matched": len(entries),
        "count": len(limited),
        "writes_performed": False,
        "llm_calls": 0,
        "items": limited,
    }
