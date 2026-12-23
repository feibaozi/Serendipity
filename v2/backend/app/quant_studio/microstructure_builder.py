"""High-Frequency Microstructure 6-Feature Daily Distillation Engine (Package E7 · Module F).

Distills 6 strictly interpretable, Glass-Box daily microstructure factors from read-only
`D:\\数据\\QDCData` (`cn_tick`, `stocks_1m`, `stocks_5m`) into yearly Parquet partitions
under `quant_lake/microstructure/YYYY.parquet`:

1. `am_pm_ret_spread`      — 早盘 30m 收益 − 尾盘 30m 收益 (`stocks_1m`, UTC+8)
2. `smart_vs_retail_flow`  — 大单(≥20万)净买 − 小单(<4万)净买 / 成交额 (`cn_tick`, bs=0/1, lots×100)
3. `rsj_intraday`          — 5m 上下行跳跃波动不对称偏度 (`stocks_5m`, UTC+8)
4. `corr_ret_vol_1m`       — 1m 收益率与成交量相关系数 (`stocks_1m`, UTC+8)
5. `pm_amount_share`       — 午盘成交额占比 (`stocks_1m`, HH:MM >= 13:00, UTC+8)
6. `avg_tick_amount_ratio` — 当日单笔平均成交额 / 20 日因果滚动均值 (`cn_tick`, ADR-18)

Invariants:
- Strictly read-only on `D:\\数据\\QDCData` and `qdc_market.sqlite`.
- Never writes to formal DBs unless explicitly targeted; persists ONLY to `quant_lake/microstructure/`.
- ADR-02 compliant: missing denominators / insufficient bars stay NULL (never 0-filled).
- Strictly excludes `cn_tick` `bs = 8` (zero-volume auction matching) and separates `bs = 2` / `t <= '09:25:59'`.
- `llm_calls=0`.
"""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
from time import perf_counter
from typing import Any

import duckdb
import polars as pl

from app.platform_data.sync_engine import default_qdc_root
from app.quant_studio.config import get_quant_config, utc_now_iso
from app.quant_studio.data_provider import QdcDuckDbPanelProvider

LARGE_TICK_YUAN = 200_000.0
SMALL_TICK_YUAN = 40_000.0

MICROSTRUCTURE_FEATURE_SPECS: dict[str, dict[str, Any]] = {
    "am_pm_ret_spread": {
        "factor_id": "micro_am_pm_ret_spread",
        "column": "am_pm_ret_spread",
        "name": "早尾盘 30m 收益差 (AM-PM Return Spread)",
        "category": "microstructure",
        "direction": 1,
        "intraday_usable": True,
        "formula": "(close_10:00 / open_09:30 - 1) - (close_15:00 / open_14:30 - 1)",
        "hypothesis": "衡量早盘 30 分钟隔夜信息消化与尾盘 30 分钟资金博弈的强弱差，刻画日内定价节奏与知情交易时段分布。",
        "data_sources": ["QDCData/stocks_1m", "quant_lake/microstructure"],
        "adr_notes": "上海时区 UTC+8 精确对齐；任一时段无有效 K 线时按 ADR-02 保留 NULL 不补零。",
    },
    "smart_vs_retail_flow": {
        "factor_id": "micro_smart_vs_retail_flow",
        "column": "smart_vs_retail_flow",
        "name": "大小单主动净买差占比 (Smart vs Retail Flow)",
        "category": "microstructure",
        "direction": 1,
        "intraday_usable": True,
        "formula": "((主买大单≥20万 - 主卖大单≥20万) - (主买小单<4万 - 主卖小单<4万)) / 连续竞价成交额",
        "hypothesis": "基于 cn_tick 逐笔成交（严格剔除 bs=8 与集合竞价 bs=2，手数×100），度量机构大单与散户小单日内主动方向的净背离强度。",
        "data_sources": ["QDCData/cn_tick", "quant_lake/microstructure"],
        "adr_notes": "bs=0 主动买、bs=1 主动卖、bs=8 硬剔除；连续竞价成交额为 0 时保留 NULL。",
    },
    "rsj_intraday": {
        "factor_id": "micro_rsj_intraday",
        "column": "rsj_intraday",
        "name": "日内 5m 上下行跳跃偏度 (Intraday RSJ)",
        "category": "microstructure",
        "direction": -1,
        "intraday_usable": True,
        "formula": "(Σ r_j²·I(r_j>0) - Σ r_j²·I(r_j<0)) / Σ r_j²，r_j 为 5m 收益率",
        "hypothesis": "Realized Semivariance Jump（Bollerslev et al.）：衡量日内上行波动与下行波动的不对称占比，捕捉脉冲拉升后的反转或恐慌砸盘特征。",
        "data_sources": ["QDCData/stocks_5m", "quant_lake/microstructure"],
        "adr_notes": "上海时区 UTC+8 对齐；日内实现方差为 0 或有效 bar<8 时保留 NULL。",
    },
    "corr_ret_vol_1m": {
        "factor_id": "micro_corr_ret_vol_1m",
        "column": "corr_ret_vol_1m",
        "name": "1m 量价相关性 (1m Return-Volume Corr)",
        "category": "microstructure",
        "direction": -1,
        "intraday_usable": True,
        "formula": "Corr_t(ret_1m, volume_1m)，单日有效分钟样本 ≥ 15",
        "hypothesis": "刻画日内放量上涨（正相关）与缩量上涨/放量滞涨（负相关）的微观量价结构特征。",
        "data_sources": ["QDCData/stocks_1m", "quant_lake/microstructure"],
        "adr_notes": "单日有效分钟数 < 15 或方差为 0 时按 ADR-02 保留 NULL。",
    },
    "pm_amount_share": {
        "factor_id": "micro_pm_amount_share",
        "column": "pm_amount_share",
        "name": "午盘成交额占比 (PM Amount Share)",
        "category": "microstructure",
        "direction": 1,
        "intraday_usable": True,
        "formula": "Σ_{HH:MM≥13:00} amount_1m / Σ_{全天} amount_1m",
        "hypothesis": "度量午后交易时段活跃度占比，捕捉午盘资金突袭、偷袭拉升或全天成交重心后移特征。",
        "data_sources": ["QDCData/stocks_1m", "quant_lake/microstructure"],
        "adr_notes": "上海时区 UTC+8 对齐；全天成交额 ≤ 0 时保留 NULL。",
    },
    "avg_tick_amount_ratio": {
        "factor_id": "micro_avg_tick_amount_ratio",
        "column": "avg_tick_amount_ratio",
        "name": "单笔均额相对 20 日比 (Avg Tick Amount Ratio)",
        "category": "microstructure",
        "direction": 1,
        "intraday_usable": True,
        "formula": "当日单笔平均成交额 / 过去 20 交易日单笔平均成交额因果均值",
        "hypothesis": "剔除 bs=8 后衡量当日平均每笔成交金额相对自身近 20 日常态的放大倍数，反映机构化大额成交集中度变化。",
        "data_sources": ["QDCData/cn_tick", "quant_lake/microstructure"],
        "adr_notes": "ADR-18 严格因果 20 日后视滚动均值；无有效分笔时保留 NULL。",
    },
}

MICRO_FACTOR_ID_TO_COL: dict[str, str] = {
    spec["factor_id"]: col for col, spec in MICROSTRUCTURE_FEATURE_SPECS.items()
}


def _code6_to_instrument_id(code6: str) -> str:
    c6 = str(code6 or "").strip()[:6]
    if c6.startswith(("6", "9")):
        return f"{c6}.XSHG"
    if c6.startswith(("4", "8")):
        return f"{c6}.XBSE"
    return f"{c6}.XSHE"


def _select_dataset_files(
    qdc_root: Path,
    dataset: str,
    year: int,
    dates: list[str] | None = None,
) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    all_pq = sorted(ds_dir.rglob("*.parquet"))
    if not all_pq:
        return []

    year_prefix = f"{year:04d}"
    if dates:
        date_set = {d[:10] for d in dates}
        month_set = {d[:7] for d in date_set}
        exact = [p.as_posix() for p in all_pq if p.stem in date_set]
        if exact:
            # Also include yearly/monthly archives if any date isn't covered by daily files
            covered = {Path(x).stem for x in exact}
            missing = date_set - covered
            if not missing:
                return exact
            extra = [
                p.as_posix()
                for p in all_pq
                if p.stem in {d[:7] for d in missing} or p.stem in {d[:4] for d in missing}
            ]
            return sorted(set(exact + extra))
        matched = [
            p.as_posix()
            for p in all_pq
            if p.stem in month_set or p.stem == year_prefix or p.stem == "all"
        ]
        return matched

    return [
        p.as_posix()
        for p in all_pq
        if p.stem == year_prefix
        or p.stem.startswith(f"{year_prefix}-")
        or p.stem == "all"
    ]


def _compute_1m_features(
    con: duckdb.DuckDBPyConnection,
    files_1m: list[str],
    date_filter_sql: str,
    params: dict[str, Any],
) -> pl.DataFrame:
    schema = {
        "trade_day": pl.Utf8,
        "instrument_id": pl.Utf8,
        "am_pm_ret_spread": pl.Float64,
        "corr_ret_vol_1m": pl.Float64,
        "pm_amount_share": pl.Float64,
    }
    if not files_1m:
        return pl.DataFrame(schema=schema)

    arrow = con.sql(
        f"""
        WITH raw_1m AS (
            SELECT
                strftime(epoch_ms(CAST(ts AS BIGINT)) + INTERVAL 8 HOURS, '%Y-%m-%d') AS trade_day,
                strftime(epoch_ms(CAST(ts AS BIGINT)) + INTERVAL 8 HOURS, '%H:%M') AS hhmm,
                CAST(ts AS BIGINT) AS ts,
                CAST(symbol AS VARCHAR) AS instrument_id,
                CAST(open AS DOUBLE) AS o,
                CAST(close AS DOUBLE) AS c,
                CAST(volume AS DOUBLE) AS v,
                CAST(amount AS DOUBLE) AS amt
            FROM read_parquet($files, union_by_name=true)
            WHERE close IS NOT NULL AND close > 0
        ),
        filtered AS (
            SELECT * FROM raw_1m
            WHERE {date_filter_sql}
        ),
        dedup AS (
            SELECT
                trade_day, hhmm, instrument_id,
                MAX(ts) AS ts,
                AVG(o) AS o,
                AVG(c) AS c,
                AVG(v) AS v,
                AVG(amt) AS amt
            FROM filtered
            GROUP BY 1, 2, 3
        ),
        with_ret AS (
            SELECT
                trade_day,
                hhmm,
                instrument_id,
                o,
                c,
                v,
                amt,
                CASE
                    WHEN LAG(c) OVER (PARTITION BY trade_day, instrument_id ORDER BY hhmm) > 0
                    THEN c / LAG(c) OVER (PARTITION BY trade_day, instrument_id ORDER BY hhmm) - 1.0
                    ELSE NULL
                END AS ret_1m
            FROM dedup
        ),
        agg AS (
            SELECT
                trade_day,
                instrument_id,
                arg_min(o, hhmm) FILTER (WHERE hhmm >= '09:30' AND hhmm <= '10:00' AND o > 0) AS am_open,
                arg_max(c, hhmm) FILTER (WHERE hhmm >= '09:30' AND hhmm <= '10:00' AND c > 0) AS am_close,
                arg_min(o, hhmm) FILTER (WHERE hhmm >= '14:30' AND hhmm <= '15:00' AND o > 0) AS pm_open,
                arg_max(c, hhmm) FILTER (WHERE hhmm >= '14:30' AND hhmm <= '15:00' AND c > 0) AS pm_close,
                COUNT(*) FILTER (WHERE ret_1m IS NOT NULL AND v IS NOT NULL) AS ret_cnt,
                CORR(ret_1m, v) FILTER (WHERE ret_1m IS NOT NULL AND v IS NOT NULL) AS corr_rv,
                SUM(CASE WHEN hhmm >= '13:00' THEN amt ELSE 0.0 END) AS pm_amt,
                SUM(amt) AS tot_amt
            FROM with_ret
            GROUP BY 1, 2
        )
        SELECT
            trade_day,
            instrument_id,
            CASE
                WHEN am_open > 0 AND am_close > 0 AND pm_open > 0 AND pm_close > 0
                THEN (am_close / am_open - 1.0) - (pm_close / pm_open - 1.0)
                ELSE NULL
            END AS am_pm_ret_spread,
            CASE
                WHEN ret_cnt >= 15 AND isfinite(corr_rv) THEN corr_rv
                ELSE NULL
            END AS corr_ret_vol_1m,
            CASE
                WHEN tot_amt > 0 THEN pm_amt / tot_amt
                ELSE NULL
            END AS pm_amount_share
        FROM agg
        ORDER BY 1 ASC, 2 ASC
        """,
        params={"files": files_1m, **params},
    ).to_arrow_table()
    df = pl.from_arrow(arrow)
    if not isinstance(df, pl.DataFrame) or df.is_empty():
        return pl.DataFrame(schema=schema)
    return df.cast(schema)


def _compute_5m_features(
    con: duckdb.DuckDBPyConnection,
    files_5m: list[str],
    date_filter_sql: str,
    params: dict[str, Any],
) -> pl.DataFrame:
    schema = {
        "trade_day": pl.Utf8,
        "instrument_id": pl.Utf8,
        "rsj_intraday": pl.Float64,
    }
    if not files_5m:
        return pl.DataFrame(schema=schema)

    arrow = con.sql(
        f"""
        WITH raw_5m AS (
            SELECT
                strftime(epoch_ms(CAST(ts AS BIGINT)) + INTERVAL 8 HOURS, '%Y-%m-%d') AS trade_day,
                strftime(epoch_ms(CAST(ts AS BIGINT)) + INTERVAL 8 HOURS, '%H:%M') AS hhmm,
                CAST(symbol AS VARCHAR) AS instrument_id,
                AVG(CAST(close AS DOUBLE)) AS c
            FROM read_parquet($files, union_by_name=true)
            WHERE close IS NOT NULL AND close > 0
            GROUP BY 1, 2, 3
        ),
        filtered AS (
            SELECT * FROM raw_5m
            WHERE {date_filter_sql}
        ),
        with_ret AS (
            SELECT
                trade_day,
                instrument_id,
                CASE
                    WHEN LAG(c) OVER (PARTITION BY trade_day, instrument_id ORDER BY hhmm) > 0
                    THEN c / LAG(c) OVER (PARTITION BY trade_day, instrument_id ORDER BY hhmm) - 1.0
                    ELSE NULL
                END AS r5
            FROM filtered
        ),
        agg AS (
            SELECT
                trade_day,
                instrument_id,
                COUNT(r5) AS valid_bars,
                SUM(CASE WHEN r5 > 0 THEN r5 * r5 ELSE 0.0 END) AS rv_up,
                SUM(CASE WHEN r5 < 0 THEN r5 * r5 ELSE 0.0 END) AS rv_dn,
                SUM(r5 * r5) AS rv_tot
            FROM with_ret
            WHERE r5 IS NOT NULL
            GROUP BY 1, 2
        )
        SELECT
            trade_day,
            instrument_id,
            CASE
                WHEN valid_bars >= 8 AND rv_tot > 1e-12
                THEN (rv_up - rv_dn) / rv_tot
                ELSE NULL
            END AS rsj_intraday
        FROM agg
        ORDER BY 1 ASC, 2 ASC
        """,
        params={"files": files_5m, **params},
    ).to_arrow_table()
    df = pl.from_arrow(arrow)
    if not isinstance(df, pl.DataFrame) or df.is_empty():
        return pl.DataFrame(schema=schema)
    return df.cast(schema)


def _compute_tick_features(
    con: duckdb.DuckDBPyConnection,
    files_tick: list[str],
    date_filter_sql: str,
    params: dict[str, Any],
) -> pl.DataFrame:
    schema = {
        "trade_day": pl.Utf8,
        "instrument_id": pl.Utf8,
        "smart_vs_retail_flow": pl.Float64,
        "avg_tick_amount_yuan": pl.Float64,
    }
    if not files_tick:
        return pl.DataFrame(schema=schema)

    arrow = con.sql(
        f"""
        WITH raw_t AS (
            SELECT
                substr(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                substr(CAST(code AS VARCHAR), 1, 6) AS code6,
                CAST(t AS VARCHAR) AS tm,
                CAST(bs AS INTEGER) AS bs,
                CAST(price AS DOUBLE) * CAST(volume AS DOUBLE) * 100.0 AS notional
            FROM read_parquet($files, union_by_name=true)
            WHERE CAST(bs AS INTEGER) <> 8
              AND price > 0 AND volume > 0
        ),
        filtered AS (
            SELECT * FROM raw_t
            WHERE {date_filter_sql}
        ),
        agg AS (
            SELECT
                trade_day,
                code6,
                COUNT(*) AS tick_cnt,
                SUM(notional) AS all_amt,
                SUM(CASE WHEN bs <> 2 AND tm > '09:25:59' THEN notional ELSE 0.0 END) AS cont_amt,
                SUM(CASE WHEN bs = 0 AND tm > '09:25:59' AND notional >= {LARGE_TICK_YUAN} THEN notional ELSE 0.0 END) AS buy_large,
                SUM(CASE WHEN bs = 1 AND tm > '09:25:59' AND notional >= {LARGE_TICK_YUAN} THEN notional ELSE 0.0 END) AS sell_large,
                SUM(CASE WHEN bs = 0 AND tm > '09:25:59' AND notional < {SMALL_TICK_YUAN} THEN notional ELSE 0.0 END) AS buy_small,
                SUM(CASE WHEN bs = 1 AND tm > '09:25:59' AND notional < {SMALL_TICK_YUAN} THEN notional ELSE 0.0 END) AS sell_small
            FROM filtered
            GROUP BY 1, 2
        )
        SELECT
            trade_day,
            CASE
                WHEN substr(code6, 1, 1) IN ('6', '9') THEN code6 || '.XSHG'
                WHEN substr(code6, 1, 1) IN ('4', '8') THEN code6 || '.XBSE'
                ELSE code6 || '.XSHE'
            END AS instrument_id,
            CASE
                WHEN cont_amt > 0
                THEN ((buy_large - sell_large) - (buy_small - sell_small)) / cont_amt
                ELSE NULL
            END AS smart_vs_retail_flow,
            CASE
                WHEN tick_cnt > 0 THEN all_amt / CAST(tick_cnt AS DOUBLE)
                ELSE NULL
            END AS avg_tick_amount_yuan
        FROM agg
        ORDER BY 1 ASC, 2 ASC
        """,
        params={"files": files_tick, **params},
    ).to_arrow_table()
    df = pl.from_arrow(arrow)
    if not isinstance(df, pl.DataFrame) or df.is_empty():
        return pl.DataFrame(schema=schema)
    return df.cast(schema)


def build_microstructure_year(
    year: int,
    *,
    dates: list[str] | None = None,
    qdc_root: str | Path | None = None,
    quant_lake_root: str | Path | None = None,
) -> dict[str, Any]:
    """Build or incrementally merge `quant_lake/microstructure/{year}.parquet` (0 LLM)."""
    t0 = perf_counter()
    qcfg = get_quant_config()
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    lake = Path(quant_lake_root).resolve() if quant_lake_root else qcfg.quant_lake_root

    cleaned_dates = sorted({str(d).strip()[:10] for d in (dates or []) if str(d).strip()})
    if cleaned_dates:
        date_filter_sql = "trade_day = ANY($target_dates)"
        params: dict[str, Any] = {"target_dates": cleaned_dates}
    else:
        date_filter_sql = "trade_day BETWEEN $y0 AND $y1"
        params = {"y0": f"{year:04d}-01-01", "y1": f"{year:04d}-12-31"}

    files_1m = _select_dataset_files(root, "stocks_1m", year, cleaned_dates or None)
    files_5m = _select_dataset_files(root, "stocks_5m", year, cleaned_dates or None)
    files_tick = _select_dataset_files(root, "cn_tick", year, cleaned_dates or None)

    if not files_1m and not files_5m and not files_tick:
        return {
            "year": year,
            "status": "skipped",
            "reason": "missing_intraday_parquets",
            "rows": 0,
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
        }

    con = duckdb.connect()
    try:
        con.execute("PRAGMA threads=4")
        df_1m = _compute_1m_features(con, files_1m, date_filter_sql, params)
        df_5m = _compute_5m_features(con, files_5m, date_filter_sql, params)
        df_tick = _compute_tick_features(con, files_tick, date_filter_sql, params)
    finally:
        con.close()

    frames = [f.select(["trade_day", "instrument_id"]) for f in (df_1m, df_5m, df_tick) if not f.is_empty()]
    if not frames:
        return {
            "year": year,
            "status": "empty",
            "rows": 0,
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "llm_calls": 0,
        }

    keys = pl.concat(frames).unique().sort(["trade_day", "instrument_id"])
    merged = (
        keys.join(df_1m, on=["trade_day", "instrument_id"], how="left")
        .join(df_5m, on=["trade_day", "instrument_id"], how="left")
        .join(df_tick, on=["trade_day", "instrument_id"], how="left")
    )

    out_dir = lake / "microstructure"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{year:04d}.parquet"

    # If incremental dates specified and existing year parquet exists, merge cleanly
    if cleaned_dates and out_path.is_file():
        existing = pl.read_parquet(out_path).filter(~pl.col("trade_day").is_in(cleaned_dates))
        drop_cols = [c for c in ("avg_tick_amount_ratio",) if c in existing.columns]
        if drop_cols:
            existing = existing.drop(drop_cols)
        # Align columns before concat
        for col in merged.columns:
            if col not in existing.columns:
                existing = existing.with_columns(pl.lit(None, dtype=merged.schema[col]).alias(col))
        existing = existing.select(merged.columns)
        merged = pl.concat([existing, merged])

    # Load prior year tail (last 25 days) if present for causal 20-day avg_tick_amount_ratio continuity
    prev_path = out_dir / f"{year - 1:04d}.parquet"
    if prev_path.is_file():
        prev_df = pl.read_parquet(prev_path)
        if "avg_tick_amount_yuan" in prev_df.columns and not prev_df.is_empty():
            prev_days = sorted(prev_df["trade_day"].unique().to_list())[-25:]
            prev_tail = prev_df.filter(pl.col("trade_day").is_in(prev_days)).select(
                ["trade_day", "instrument_id", "avg_tick_amount_yuan"]
            )
            cur_tick = merged.select(["trade_day", "instrument_id", "avg_tick_amount_yuan"])
            combo = (
                pl.concat([prev_tail, cur_tick])
                .sort(["instrument_id", "trade_day"])
                .with_columns(
                    pl.col("avg_tick_amount_yuan")
                    .rolling_mean(window_size=20, min_samples=1)
                    .over("instrument_id")
                    .alias("_avg20")
                )
                .with_columns(
                    pl.when(pl.col("_avg20") > 1e-9)
                    .then(pl.col("avg_tick_amount_yuan") / pl.col("_avg20"))
                    .otherwise(None)
                    .alias("avg_tick_amount_ratio")
                )
                .filter(pl.col("trade_day") >= f"{year:04d}-01-01")
                .select(["trade_day", "instrument_id", "avg_tick_amount_ratio"])
            )
            merged = merged.join(combo, on=["trade_day", "instrument_id"], how="left")
        else:
            merged = merged.sort(["instrument_id", "trade_day"]).with_columns(
                pl.col("avg_tick_amount_yuan")
                .rolling_mean(window_size=20, min_samples=1)
                .over("instrument_id")
                .alias("_avg20")
            ).with_columns(
                pl.when(pl.col("_avg20") > 1e-9)
                .then(pl.col("avg_tick_amount_yuan") / pl.col("_avg20"))
                .otherwise(None)
                .alias("avg_tick_amount_ratio")
            ).drop("_avg20")
    else:
        merged = merged.sort(["instrument_id", "trade_day"]).with_columns(
            pl.col("avg_tick_amount_yuan")
            .rolling_mean(window_size=20, min_samples=1)
            .over("instrument_id")
            .alias("_avg20")
        ).with_columns(
            pl.when(pl.col("_avg20") > 1e-9)
            .then(pl.col("avg_tick_amount_yuan") / pl.col("_avg20"))
            .otherwise(None)
            .alias("avg_tick_amount_ratio")
        ).drop("_avg20")

    merged = merged.sort(["trade_day", "instrument_id"])
    tmp_path = out_dir / f".{year:04d}.parquet.tmp"
    merged.write_parquet(tmp_path, compression="zstd")
    os.replace(tmp_path, out_path)

    return {
        "year": year,
        "status": "succeeded",
        "rows": int(merged.height),
        "trade_days": int(merged["trade_day"].n_unique()),
        "features": list(MICROSTRUCTURE_FEATURE_SPECS.keys()),
        "output_path": str(out_path),
        "size_mb": round(out_path.stat().st_size / (1024 * 1024), 3),
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "llm_calls": 0,
    }


def compute_microstructure_template_factor(
    factor_id: str,
    panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Read a distilled microstructure feature from `quant_lake/microstructure/*.parquet` (strictly PIT)."""
    col = MICRO_FACTOR_ID_TO_COL.get(factor_id)
    if col is None:
        raise ValueError(f"Unknown microstructure factor_id: {factor_id!r}")

    keys = panel.select(["trade_day", "instrument_id"]).unique().sort(["trade_day", "instrument_id"])
    micro_dir = provider.config.quant_lake_root / "microstructure"
    pq_files = sorted(micro_dir.glob("*.parquet")) if micro_dir.is_dir() else []
    if not pq_files:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("raw_value")),
            {
                "template_id": factor_id,
                "column": col,
                "intraday_usable": True,
                "degraded": True,
                "reason": "microstructure_parquet_missing",
            },
        )

    parts: list[pl.DataFrame] = []
    for p in pq_files:
        df_p = pl.read_parquet(p)
        if col in df_p.columns:
            parts.append(
                df_p.select(
                    pl.col("trade_day").cast(pl.Utf8),
                    pl.col("instrument_id").cast(pl.Utf8),
                    pl.col(col).cast(pl.Float64).alias("raw_value"),
                )
            )
    if not parts:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("raw_value")),
            {
                "template_id": factor_id,
                "column": col,
                "intraday_usable": True,
                "degraded": True,
                "reason": "microstructure_column_missing",
            },
        )

    src = pl.concat(parts).unique(subset=["trade_day", "instrument_id"], keep="last")
    out = keys.join(src, on=["trade_day", "instrument_id"], how="left").sort(["trade_day", "instrument_id"])
    return out, {
        "template_id": factor_id,
        "column": col,
        "intraday_usable": True,
        "degraded": False,
        "source_files": len(parts),
    }


def list_microstructure_features(
    *,
    provider: QdcDuckDbPanelProvider | None = None,
) -> dict[str, Any]:
    """Read-only catalog of the 6 E7 microstructure features with lake readiness & registration status."""
    prov = provider or QdcDuckDbPanelProvider()
    micro_dir = prov.config.quant_lake_root / "microstructure"
    pq_files = sorted(micro_dir.glob("*.parquet")) if micro_dir.is_dir() else []
    lake_ready = bool(pq_files)
    row_count = 0
    trade_days = 0
    if lake_ready:
        try:
            con = duckdb.connect()
            try:
                r = con.execute(
                    "SELECT COUNT(*), COUNT(DISTINCT trade_day) FROM read_parquet($f, union_by_name=true)",
                    {"f": [p.as_posix() for p in pq_files]},
                ).fetchone()
                if r:
                    row_count = int(r[0] or 0)
                    trade_days = int(r[1] or 0)
            finally:
                con.close()
        except Exception:
            pass

    reg_map: dict[str, dict[str, Any]] = {}
    app_db = prov.config.app_db_path
    if app_db and app_db.is_file():
        try:
            conn = sqlite3.connect(app_db.resolve().as_uri() + "?mode=ro", uri=True, timeout=15.0)
            conn.row_factory = sqlite3.Row
            try:
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_factor_v1'"
                ).fetchone()
                if has_tbl:
                    fids = [s["factor_id"] for s in MICROSTRUCTURE_FEATURE_SPECS.values()]
                    ph = ",".join("?" for _ in fids)
                    for r in conn.execute(
                        f"SELECT factor_id, status, active_version, updated_at FROM quant_factor_v1 WHERE factor_id IN ({ph})",
                        fids,
                    ).fetchall():
                        reg_map[str(r["factor_id"])] = {
                            "status": str(r["status"]),
                            "active_version": r["active_version"],
                            "updated_at": r["updated_at"],
                        }
            finally:
                conn.close()
        except Exception:
            pass

    items: list[dict[str, Any]] = []
    for col, spec in MICROSTRUCTURE_FEATURE_SPECS.items():
        reg = reg_map.get(spec["factor_id"])
        items.append(
            {
                **spec,
                "lake_ready": lake_ready,
                "registered": reg is not None,
                "registered_status": reg["status"] if reg else None,
                "active_version": reg["active_version"] if reg else None,
                "updated_at": reg["updated_at"] if reg else None,
            }
        )

    return {
        "count": len(items),
        "lake_ready": lake_ready,
        "parquet_files": [p.name for p in pq_files],
        "row_count": row_count,
        "trade_days": trade_days,
        "registered_count": sum(1 for x in items if x["registered"]),
        "items": items,
        "writes_performed": False,
        "llm_calls": 0,
        "as_of": utc_now_iso(),
    }


def register_microstructure_factors(
    *,
    feature_keys: list[str] | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    auto_promote_if_passed: bool = True,
) -> dict[str, Any]:
    """Register selected E7 microstructure features through standard ADR-18 lookahead audit (0 LLM)."""
    from app.quant_studio.factor_registry import register_factor

    prov = provider or QdcDuckDbPanelProvider()
    if feature_keys:
        targets: list[str] = []
        for k in feature_keys:
            ks = str(k).strip()
            if ks in MICROSTRUCTURE_FEATURE_SPECS:
                targets.append(ks)
            elif ks in MICRO_FACTOR_ID_TO_COL:
                targets.append(MICRO_FACTOR_ID_TO_COL[ks])
            else:
                raise ValueError(f"Unknown microstructure feature: {ks!r}")
    else:
        targets = list(MICROSTRUCTURE_FEATURE_SPECS.keys())

    results: list[dict[str, Any]] = []
    registered_count = 0
    for col in targets:
        spec = MICROSTRUCTURE_FEATURE_SPECS[col]
        fid = spec["factor_id"]
        res = register_factor(
            factor_id=fid,
            name=spec["name"],
            compute_mode="serendipity_template",
            code_or_expr=fid,
            category=spec["category"],
            input_freq="1m_tick_to_1d",
            source_kind="in_house",
            source_metadata={
                "microstructure_e7": True,
                "formula": spec["formula"],
                "data_sources": spec["data_sources"],
                "adr_notes": spec["adr_notes"],
            },
            hypothesis=spec["hypothesis"],
            params={"template_id": fid},
            direction=int(spec["direction"]),
            provider=prov,
            start_date=start_date,
            end_date=end_date,
            auto_promote_if_passed=auto_promote_if_passed,
        )
        audit = res.get("audit") or {}
        if audit.get("lookahead_passed"):
            registered_count += 1
        results.append(
            {
                "feature": col,
                "factor_id": fid,
                "name": spec["name"],
                "version": res.get("version"),
                "status": res.get("status"),
                "parquet_rel_path": res.get("parquet_rel_path"),
                "lookahead_passed": bool(audit.get("lookahead_passed")),
                "row_count": res.get("row_count"),
                "valid_rows": res.get("valid_rows"),
            }
        )

    return {
        "requested_count": len(targets),
        "registered_count": registered_count,
        "results": results,
        "llm_calls": 0,
        "as_of": utc_now_iso(),
    }
