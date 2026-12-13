"""Read-Only Quant -> Subjective Reference Bridge (Package Q3D · ADR-05).

Strictly read-only:
- Exposes a stock's latest 8 Lite-Barra style factor percentiles & active paper portfolio
  holdings to the subjective Stock Research & Workspace views.
- NEVER writes to or modifies ``stock_fact_rule_v3`` or any subjective scoring table.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import polars as pl

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, normalize_instrument_id
from app.quant_studio.factor_catalog_qdc import LITE_BARRA_STYLE_SPECS


def get_stock_quant_reference(
    symbol: str,
    *,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Read-only lookup of a stock's latest Lite-Barra 8-style percentiles & paper holdings."""
    qcfg = quant_config or get_quant_config()
    norm = normalize_instrument_id(symbol) or symbol.strip().upper()
    style_exposures: list[dict[str, Any]] = []
    latest_day: str | None = None

    for spec in LITE_BARRA_STYLE_SPECS:
        fid = spec["factor_id"]
        p = qcfg.factors_dir / fid / "v1.parquet"
        if not p.is_file():
            continue
        try:
            df = pl.read_parquet(p)
            if df.is_empty():
                continue
            max_d = str(df["trade_day"].max())
            if latest_day is None or max_d > latest_day:
                latest_day = max_d
            day_df = df.filter((pl.col("trade_day") == max_d) & pl.col("raw_value").is_not_null() & pl.col("raw_value").is_finite())
            if day_df.is_empty():
                continue
            target_row = day_df.filter(pl.col("instrument_id") == norm)
            if target_row.is_empty():
                continue
            val = float(target_row["raw_value"][0])
            all_vals = day_df["raw_value"].to_numpy().astype(np.float64)
            pct = float(np.mean(all_vals <= val)) * 100.0
            mu = float(np.mean(all_vals))
            sd = float(np.std(all_vals))
            z = (val - mu) / sd if sd > 1e-12 else 0.0
            style_exposures.append(
                {
                    "factor_id": fid,
                    "name": spec["name"],
                    "category": spec["category"],
                    "trade_day": max_d,
                    "raw_value": round(val, 6),
                    "z_score": round(float(z), 3),
                    "percentile": round(pct, 1),
                    "cross_section_count": int(len(all_vals)),
                }
            )
        except Exception:
            continue

    # Read-only lookup of active paper portfolios holding this stock
    paper_holdings: list[dict[str, Any]] = []
    conn = get_conn()
    try:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_paper_portfolio_v1'"
        ).fetchone()
        if has_tbl:
            rows = conn.execute(
                """
                SELECT p.portfolio_id, p.name, p.strategy_id, p.latest_trade_day,
                       pos.total_shares, pos.weight, pos.market_value
                FROM quant_paper_portfolio_v1 p
                JOIN quant_paper_position_v1 pos
                  ON p.portfolio_id = pos.portfolio_id AND p.latest_trade_day = pos.trade_day
                WHERE p.status = 'active' AND pos.instrument_id = ?
                """,
                (norm,),
            ).fetchall()
            paper_holdings = [dict(r) for r in rows]
    finally:
        conn.close()

    return {
        "instrument_id": norm,
        "as_of_day": latest_day,
        "style_exposures": style_exposures,
        "paper_holdings": paper_holdings,
        "adr_05_read_only": True,
        "adr_05_notice": "只读量化风格分位与模拟持仓参考（ADR-05：绝不加减或覆盖主观研究总分）。",
    }


def get_workspace_quant_summary() -> dict[str, Any]:
    """Read-only summary of active paper portfolios for the Workspace view."""
    conn = get_conn()
    try:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_paper_portfolio_v1'"
        ).fetchone()
        if not has_tbl:
            return {"active_portfolios": 0, "items": [], "adr_05_read_only": True}
        rows = conn.execute(
            """
            SELECT portfolio_id, name, strategy_id, strategy_version, latest_trade_day,
                   latest_nav, latest_equity, status
            FROM quant_paper_portfolio_v1
            WHERE status = 'active'
            ORDER BY updated_at DESC
            LIMIT 10
            """
        ).fetchall()
        items = [dict(r) for r in rows]
        return {
            "active_portfolios": len(items),
            "items": items,
            "adr_05_read_only": True,
        }
    finally:
        conn.close()
