"""Options ATM Implied Volatility (IV) Term-Structure & Macro Timing Plugin (Package Q5C).

Reads ``cn_opt_index_1d`` or ``cn_opt_etf_1d`` from read-only ``D:\\数据\\QDCData``,
extracts daily ATM implied volatility (``|delta| ~ 0.5``), computes rolling historical
percentile rank, and produces a causal exposure timing scaler for strategy position scaling.
"""
from __future__ import annotations

import math
from typing import Any

import duckdb
import numpy as np
import polars as pl

from app.quant_studio.config import QuantStudioConfig, get_quant_config


def compute_options_iv_timing(
    *,
    source: str = "index",
    variety: str | None = None,
    lookback_days: int = 60,
    quant_config: QuantStudioConfig | None = None,
    opt_df_override: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """Compute daily ATM IV series, historical percentile rank, and macro exposure timing scaler."""
    qcfg = quant_config or get_quant_config()

    if opt_df_override is not None:
        df = opt_df_override.clone()
    else:
        sub_dir = (
            qcfg.qdc_root / "cn_opt_index_1d" / "full"
            if source == "index"
            else qcfg.qdc_root / "cn_opt_etf_1d" / "bars" / "full"
        )
        files = sorted(sub_dir.glob("2026*.parquet")) or sorted(sub_dir.glob("*.parquet"))[-2:]
        if not files:
            raise FileNotFoundError(f"No options parquet files under {sub_dir}")
        glob_list = "[" + ",".join(f"'{p.as_posix()}'" for p in files) + "]"
        con = duckdb.connect(":memory:")
        try:
            where_v = f"AND UPPER(variety) = '{variety.upper()}'" if (variety and source == "index") else ""
            sql = f"""
            SELECT
                CAST(date AS VARCHAR) AS trade_day,
                AVG(iv) AS atm_iv,
                COUNT(*) AS atm_contracts
            FROM read_parquet({glob_list})
            WHERE iv IS NOT NULL AND iv > 0.01 AND iv < 3.0
              AND ABS(ABS(COALESCE(delta, 0.5)) - 0.5) <= 0.15
              {where_v}
            GROUP BY date
            ORDER BY date
            """
            df = pl.from_arrow(con.sql(sql).to_arrow_table())
        finally:
            con.close()

    if df.is_empty():
        return {"source": source, "variety": variety, "count": 0, "latest": None, "series": []}

    df = df.sort("trade_day")
    days = df["trade_day"].to_list()
    ivs = df["atm_iv"].to_numpy().astype(np.float64)

    series: list[dict[str, Any]] = []
    for i, (td, iv) in enumerate(zip(days, ivs.tolist())):
        win = ivs[max(0, i - lookback_days + 1) : i + 1]
        pct_rank = float(np.mean(win <= iv)) if len(win) > 0 else 0.5
        # Causal timing scaler: elevated IV (> 85th pct) trims exposure to 0.70; extreme (> 95th) to 0.50
        if pct_rank >= 0.95:
            scaler = 0.50
            regime = "iv_extreme_fear"
        elif pct_rank >= 0.85:
            scaler = 0.70
            regime = "iv_elevated"
        elif pct_rank <= 0.20:
            scaler = 1.05
            regime = "iv_calm"
        else:
            scaler = 1.00
            regime = "iv_normal"
        series.append(
            {
                "trade_day": str(td),
                "atm_iv": round(float(iv), 4),
                "iv_percentile": round(pct_rank, 4),
                "timing_scaler": scaler,
                "iv_regime": regime,
            }
        )

    return {
        "source": source,
        "variety": variety,
        "count": len(series),
        "latest": series[-1] if series else None,
        "series": series,
    }
