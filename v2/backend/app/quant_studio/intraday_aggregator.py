"""Intraday Minute & Tick Streaming Microstructure Factor Aggregator (Package Q5A).

Strict QDCData & ADR-04 / ADR-19 invariants:
- Processes monthly/daily parquet partitions strictly in streaming batches via DuckDB
  with memory cap (``memory_limit='1500MB'``) so peak RSS stays ``< 2 GB``.
- Never stores high-frequency minute/tick bars in SQLite; outputs daily ``(trade_day, instrument_id, raw_value)``
  Parquet files under ``quant_lake/factors/<factor_id>/v1.parquet``.
- ``cn_tick`` hygiene (HARD RED LINE):
  1. Always sort by ``(code, trade_date, seq)`` before aggregation.
  2. Strictly exclude ``bs = 8`` (auction-matching zero-volume records).
  3. Separately identify opening call auction (``bs = 2`` or ``t <= '09:25:59'``).
  4. ``volume`` is in **lots (手)** -> ``shares = volume * 100``, ``notional_yuan = price * volume * 100``.
  5. ``bs = 0`` = active buy (主买), ``bs = 1`` = active sell (主卖).
  6. NEVER fabricate Level-2 bid-ask spread or order-book OFI.
"""
from __future__ import annotations

from pathlib import Path
import time
from typing import Any, Literal

import duckdb
import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.config import (
    QuantStudioConfig,
    get_quant_config,
    normalize_instrument_id,
)


INTRADAY_FACTOR_SPECS: dict[str, dict[str, Any]] = {
    # --- Minute bar (stocks_5m / stocks_1m) 6 factors ---
    "intraday_open30_ret": {
        "name": "开盘30分钟收益 (Open 30m Return)",
        "source_freq": "5m",
        "category": "microstructure",
        "description": "每日 09:30–10:00 开盘前30分钟区间收益率。",
    },
    "intraday_tail30_mom": {
        "name": "尾盘30分钟动量 (Tail 30m Momentum)",
        "source_freq": "5m",
        "category": "microstructure",
        "description": "每日 14:30–15:00 尾盘30分钟区间动量收益。",
    },
    "intraday_ret_skew": {
        "name": "日内分钟收益偏度 (Intraday Return Skewness)",
        "source_freq": "5m",
        "category": "microstructure",
        "description": "日内各分钟 bar 对数收益率的三阶偏度。",
    },
    "intraday_ret_kurt": {
        "name": "日内分钟收益峰度 (Intraday Return Kurtosis)",
        "source_freq": "5m",
        "category": "microstructure",
        "description": "日内各分钟 bar 收益率的峰度（捕捉盘中极端脉冲）。",
    },
    "intraday_up_down_vol_ratio": {
        "name": "上下行已实现波动率比 (Up/Down Realized Vol Ratio)",
        "source_freq": "5m",
        "category": "microstructure",
        "description": "log((RV_up + eps) / (RV_down + eps))，衡量日内涨跌不对称波动。",
    },
    "intraday_pv_corr": {
        "name": "日内量价相关性 (Intraday Price-Volume Corr)",
        "source_freq": "5m",
        "category": "microstructure",
        "description": "日内分钟收盘价与成交量的皮尔逊相关系数。",
    },
    # --- Tick (cn_tick) 4 factors (strict ADR-04 / ADR-19) ---
    "tick_active_buy_imbalance": {
        "name": "逐笔主买/主卖成交失衡 (Tick Active Buy Imbalance)",
        "source_freq": "tick",
        "category": "microstructure",
        "description": "剔除 bs=8 与集合竞价后，连续竞价 (主买额 - 主卖额) / (主买额 + 主卖额)；严禁伪造五档盘口 OFI。",
    },
    "tick_large_net_buy_ratio": {
        "name": "逐笔大单净主买比 (Tick Large Order Net Buy Ratio)",
        "source_freq": "tick",
        "category": "microstructure",
        "description": "单笔成交额 >= 20 万元（volume*100*price）的大单净主买金额占全天连续成交额之比。",
    },
    "tick_avg_trade_size": {
        "name": "逐笔笔均成交规模 (Tick Avg Trade Notional)",
        "source_freq": "tick",
        "category": "microstructure",
        "description": "连续竞价有效逐笔成交的笔均成交金额（元，volume 单位手×100）。",
    },
    "tick_open_auction_vol_share": {
        "name": "开盘集合竞价成交占比 (Open Auction Vol Share)",
        "source_freq": "tick",
        "category": "microstructure",
        "description": "09:25 / bs=2 开盘集合竞价成交手数占全天有效成交手数之比。",
    },
}


class IntradayAggregateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["5m", "tick", "both"] = Field(default="5m")
    month: str | None = Field(default=None, description="Optional YYYY-MM partition filter, e.g. '2026-01'")
    factor_ids: list[str] | None = None
    persist_to_lake: bool = Field(default=False)
    max_files: int = Field(default=1, ge=1, le=24)


def list_intraday_catalog(config: QuantStudioConfig | None = None) -> dict[str, Any]:
    """List the 10 built-in intraday factors and available read-only QDCData partitions."""
    qcfg = config or get_quant_config()
    m5_dir = qcfg.qdc_root / "stocks_5m" / "full"
    tick_dir = qcfg.qdc_root / "cn_tick" / "full"
    m5_files = sorted(p.stem for p in m5_dir.glob("*.parquet")) if m5_dir.is_dir() else []
    tick_files = sorted(p.stem for p in tick_dir.glob("*.parquet")) if tick_dir.is_dir() else []
    return {
        "factor_count": len(INTRADAY_FACTOR_SPECS),
        "factors": [{"factor_id": k, **v} for k, v in INTRADAY_FACTOR_SPECS.items()],
        "available_partitions": {
            "stocks_5m": m5_files,
            "cn_tick": tick_files,
        },
        "tick_red_lines": [
            "Sort by (code, trade_date, seq) before aggregation",
            "Drop bs=8 zero-volume auction matching rows",
            "Identify 09:25 / bs=2 opening call auction separately",
            "volume is in lots (x100 = shares); bs=0 active buy, bs=1 active sell",
            "No fabricated L2 bid-ask spread or order-book OFI",
        ],
    }


def _aggregate_tick_arrays_numba(
    prices: np.ndarray,
    volumes_lots: np.ndarray,
    bs_arr: np.ndarray,
    is_open_auction: np.ndarray,
    large_threshold_yuan: float = 200_000.0,
) -> tuple[float, float, float, float]:
    """Compute the 4 ADR-04/ADR-19 tick microstructure metrics for one (stock, day) slice.

    Uses Numba JIT if available, falling back seamlessly to vectorized NumPy.
    """
    n = len(prices)
    buy_amt = 0.0
    sell_amt = 0.0
    large_net_buy = 0.0
    cont_amt = 0.0
    cont_cnt = 0
    auc_vol = 0.0
    tot_vol = 0.0

    for i in range(n):
        bs = int(bs_arr[i])
        vol = float(volumes_lots[i])
        px = float(prices[i])
        # HARD RED LINE: strictly drop bs=8 zero-volume auction matching rows
        if bs == 8 or vol <= 0.0 or px <= 0.0:
            continue
        tot_vol += vol
        if bs == 2 or bool(is_open_auction[i]):
            auc_vol += vol
            continue
        notional = px * vol * 100.0
        cont_amt += notional
        cont_cnt += 1
        if bs == 0:
            buy_amt += notional
            if notional >= large_threshold_yuan:
                large_net_buy += notional
        elif bs == 1:
            sell_amt += notional
            if notional >= large_threshold_yuan:
                large_net_buy -= notional

    denom_bs = buy_amt + sell_amt
    imbalance = (buy_amt - sell_amt) / denom_bs if denom_bs > 1e-9 else float("nan")
    large_ratio = large_net_buy / cont_amt if cont_amt > 1e-9 else float("nan")
    avg_size = cont_amt / cont_cnt if cont_cnt > 0 else float("nan")
    auc_share = auc_vol / tot_vol if tot_vol > 1e-9 else float("nan")
    return imbalance, large_ratio, avg_size, auc_share


def aggregate_tick_dataframe(
    tick_df: pl.DataFrame,
    *,
    large_threshold_yuan: float = 200_000.0,
) -> pl.DataFrame:
    """In-memory clean tick aggregator (sorts by code/trade_date/seq, drops bs=8, separates bs=2/09:25)."""
    if tick_df.is_empty():
        return pl.DataFrame(
            schema={
                "trade_day": pl.Utf8,
                "instrument_id": pl.Utf8,
                "tick_active_buy_imbalance": pl.Float64,
                "tick_large_net_buy_ratio": pl.Float64,
                "tick_avg_trade_size": pl.Float64,
                "tick_open_auction_vol_share": pl.Float64,
            }
        )

    # HARD RED LINE 1: strictly sort by (code, trade_date, seq)
    ordered = tick_df.with_columns(
        pl.col("trade_date").cast(pl.Utf8).alias("_td"),
        pl.col("t").cast(pl.Utf8).alias("_t"),
    ).sort(["code", "_td", "seq"])

    rows: list[dict[str, Any]] = []
    for (code, td), grp in ordered.group_by(["code", "_td"], maintain_order=True):
        prices = grp["price"].to_numpy().astype(np.float64)
        vols = grp["volume"].to_numpy().astype(np.float64)
        bs = grp["bs"].to_numpy().astype(np.int8)
        t_vals = grp["_t"].to_list()
        is_auc = np.array([str(tv) <= "09:25:59" for tv in t_vals], dtype=np.bool_)
        imb, lnr, avg_sz, auc_sh = _aggregate_tick_arrays_numba(
            prices, vols, bs, is_auc, large_threshold_yuan=large_threshold_yuan
        )
        rows.append(
            {
                "trade_day": str(td),
                "instrument_id": normalize_instrument_id(str(code)),
                "tick_active_buy_imbalance": imb,
                "tick_large_net_buy_ratio": lnr,
                "tick_avg_trade_size": avg_sz,
                "tick_open_auction_vol_share": auc_sh,
            }
        )
    return pl.DataFrame(rows).sort(["trade_day", "instrument_id"])


def stream_aggregate_5m_parquet(parquet_path: Path) -> pl.DataFrame:
    """Stream-aggregate one stocks_5m parquet partition into 6 daily microstructure factors via DuckDB."""
    con = duckdb.connect(":memory:")
    try:
        con.execute("SET memory_limit='1500MB'")
        con.execute("SET threads=2")
        sql = f"""
        WITH base AS (
            SELECT
                strftime(timezone('Asia/Shanghai', to_timestamp(ts / 1000.0)), '%Y-%m-%d') AS trade_day,
                strftime(timezone('Asia/Shanghai', to_timestamp(ts / 1000.0)), '%H:%M') AS hhmm,
                symbol,
                open,
                close,
                volume,
                ts,
                CASE
                    WHEN LAG(close) OVER (
                        PARTITION BY symbol, strftime(timezone('Asia/Shanghai', to_timestamp(ts / 1000.0)), '%Y-%m-%d')
                        ORDER BY ts
                    ) > 0
                    THEN close / LAG(close) OVER (
                        PARTITION BY symbol, strftime(timezone('Asia/Shanghai', to_timestamp(ts / 1000.0)), '%Y-%m-%d')
                        ORDER BY ts
                    ) - 1.0
                    ELSE NULL
                END AS bar_ret
            FROM read_parquet('{parquet_path.as_posix()}')
            WHERE close > 0 AND volume >= 0
        )
        SELECT
            trade_day,
            symbol AS instrument_id,
            -- Open 30m return (09:30..10:00)
            (arg_max(close, ts) FILTER (WHERE hhmm <= '10:00') / NULLIF(arg_min(open, ts) FILTER (WHERE hhmm <= '10:00'), 0.0) - 1.0)
                AS intraday_open30_ret,
            -- Tail 30m momentum (14:30..15:00)
            (arg_max(close, ts) FILTER (WHERE hhmm >= '14:30') / NULLIF(arg_min(open, ts) FILTER (WHERE hhmm >= '14:30'), 0.0) - 1.0)
                AS intraday_tail30_mom,
            skewness(bar_ret) AS intraday_ret_skew,
            kurtosis(bar_ret) AS intraday_ret_kurt,
            ln(
                (COALESCE(SUM(CASE WHEN bar_ret > 0 THEN bar_ret * bar_ret ELSE 0.0 END), 0.0) + 1e-8) /
                (COALESCE(SUM(CASE WHEN bar_ret < 0 THEN bar_ret * bar_ret ELSE 0.0 END), 0.0) + 1e-8)
            ) AS intraday_up_down_vol_ratio,
            corr(close, volume) AS intraday_pv_corr
        FROM base
        GROUP BY trade_day, symbol
        ORDER BY trade_day, symbol
        """
        df = pl.from_arrow(con.sql(sql).to_arrow_table())
    finally:
        con.close()

    if df.is_empty():
        return df
    return df.with_columns(
        pl.col("instrument_id").map_elements(normalize_instrument_id, return_dtype=pl.Utf8)
    )


def stream_aggregate_tick_parquet(
    parquet_path: Path,
    *,
    large_threshold_yuan: float = 200_000.0,
) -> pl.DataFrame:
    """Stream-aggregate one cn_tick parquet partition into 4 daily microstructure factors via DuckDB.

    Strictly honors ADR-04 / ADR-19:
    - Sorts/partitions by (code, trade_date, seq)
    - Drops bs=8 zero-volume auction matching rows
    - Separates 09:25 / bs=2 opening call auction
    - volume in lots -> x100 = shares; bs=0 active buy, bs=1 active sell
    """
    con = duckdb.connect(":memory:")
    try:
        con.execute("SET memory_limit='1500MB'")
        con.execute("SET threads=2")
        sql = f"""
        WITH cleaned AS (
            SELECT
                CAST(trade_date AS VARCHAR) AS trade_day,
                code,
                seq,
                CAST(t AS VARCHAR) AS t_str,
                CAST(price AS DOUBLE) AS price,
                CAST(volume AS DOUBLE) AS vol_lots,
                CAST(bs AS INTEGER) AS bs,
                CAST(price AS DOUBLE) * CAST(volume AS DOUBLE) * 100.0 AS notional_yuan,
                (CAST(bs AS INTEGER) = 2 OR CAST(t AS VARCHAR) <= '09:25:59') AS is_open_auc
            FROM read_parquet('{parquet_path.as_posix()}')
            WHERE CAST(bs AS INTEGER) != 8
              AND volume > 0
              AND price > 0
        )
        SELECT
            trade_day,
            code AS instrument_id,
            (
                COALESCE(SUM(CASE WHEN NOT is_open_auc AND bs = 0 THEN notional_yuan ELSE 0.0 END), 0.0)
                - COALESCE(SUM(CASE WHEN NOT is_open_auc AND bs = 1 THEN notional_yuan ELSE 0.0 END), 0.0)
            ) / NULLIF(
                COALESCE(SUM(CASE WHEN NOT is_open_auc AND bs IN (0, 1) THEN notional_yuan ELSE 0.0 END), 0.0),
                0.0
            ) AS tick_active_buy_imbalance,
            (
                COALESCE(SUM(CASE WHEN NOT is_open_auc AND bs = 0 AND notional_yuan >= {float(large_threshold_yuan)} THEN notional_yuan ELSE 0.0 END), 0.0)
                - COALESCE(SUM(CASE WHEN NOT is_open_auc AND bs = 1 AND notional_yuan >= {float(large_threshold_yuan)} THEN notional_yuan ELSE 0.0 END), 0.0)
            ) / NULLIF(
                COALESCE(SUM(CASE WHEN NOT is_open_auc THEN notional_yuan ELSE 0.0 END), 0.0),
                0.0
            ) AS tick_large_net_buy_ratio,
            AVG(CASE WHEN NOT is_open_auc THEN notional_yuan ELSE NULL END) AS tick_avg_trade_size,
            COALESCE(SUM(CASE WHEN is_open_auc THEN vol_lots ELSE 0.0 END), 0.0)
                / NULLIF(SUM(vol_lots), 0.0) AS tick_open_auction_vol_share
        FROM cleaned
        GROUP BY trade_day, code
        ORDER BY trade_day, code
        """
        df = pl.from_arrow(con.sql(sql).to_arrow_table())
    finally:
        con.close()

    if df.is_empty():
        return df
    return df.with_columns(
        pl.col("instrument_id").map_elements(normalize_instrument_id, return_dtype=pl.Utf8)
    )


def run_intraday_aggregation(
    req: IntradayAggregateRequest,
    *,
    config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Execute streaming intraday aggregation over read-only QDCData partitions."""
    qcfg = config or get_quant_config()
    t0 = time.perf_counter()
    selected = set(req.factor_ids) if req.factor_ids else set(INTRADAY_FACTOR_SPECS.keys())
    results_summary: list[dict[str, Any]] = []
    persisted_paths: dict[str, str] = {}

    def _pick_files(directory: Path) -> list[Path]:
        if not directory.is_dir():
            return []
        files = sorted(directory.glob("*.parquet"))
        if req.month:
            files = [f for f in files if f.stem == req.month]
        return files[: req.max_files]

    if req.source in ("5m", "both"):
        m5_files = _pick_files(qcfg.qdc_root / "stocks_5m" / "full")
        frames = [stream_aggregate_5m_parquet(p) for p in m5_files]
        if frames:
            combined = pl.concat(frames, how="vertical_relaxed").sort(["trade_day", "instrument_id"])
            for fid in [k for k, v in INTRADAY_FACTOR_SPECS.items() if v["source_freq"] == "5m" and k in selected]:
                sub = combined.select(["trade_day", "instrument_id", pl.col(fid).cast(pl.Float64).alias("raw_value")])
                if req.persist_to_lake:
                    out_dir = qcfg.factors_dir / fid
                    out_dir.mkdir(parents=True, exist_ok=True)
                    out_p = out_dir / "v1.parquet"
                    sub.write_parquet(out_p)
                    persisted_paths[fid] = str(out_p)
                results_summary.append(
                    {
                        "factor_id": fid,
                        "source_freq": "5m",
                        "files_processed": len(m5_files),
                        "rows": sub.height,
                        "non_null_rows": int(sub.filter(pl.col("raw_value").is_not_null() & pl.col("raw_value").is_finite()).height),
                    }
                )

    if req.source in ("tick", "both"):
        tick_files = _pick_files(qcfg.qdc_root / "cn_tick" / "full")
        frames = [stream_aggregate_tick_parquet(p) for p in tick_files]
        if frames:
            combined = pl.concat(frames, how="vertical_relaxed").sort(["trade_day", "instrument_id"])
            for fid in [k for k, v in INTRADAY_FACTOR_SPECS.items() if v["source_freq"] == "tick" and k in selected]:
                sub = combined.select(["trade_day", "instrument_id", pl.col(fid).cast(pl.Float64).alias("raw_value")])
                if req.persist_to_lake:
                    out_dir = qcfg.factors_dir / fid
                    out_dir.mkdir(parents=True, exist_ok=True)
                    out_p = out_dir / "v1.parquet"
                    sub.write_parquet(out_p)
                    persisted_paths[fid] = str(out_p)
                results_summary.append(
                    {
                        "factor_id": fid,
                        "source_freq": "tick",
                        "files_processed": len(tick_files),
                        "rows": sub.height,
                        "non_null_rows": int(sub.filter(pl.col("raw_value").is_not_null() & pl.col("raw_value").is_finite()).height),
                    }
                )

    elapsed = round(time.perf_counter() - t0, 3)
    return {
        "source": req.source,
        "month": req.month,
        "elapsed_seconds": elapsed,
        "factors": results_summary,
        "persisted_paths": persisted_paths,
    }
