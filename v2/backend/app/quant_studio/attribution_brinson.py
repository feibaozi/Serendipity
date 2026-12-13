"""Brinson-Fachler sector attribution engine (Package Q2C).

Decomposes active excess return (``R_p - R_b``) across Shenwan L1 historical industries
into Allocation + Selection + Interaction with Carino multi-period geometric linking so that:
    sum(allocation) + sum(selection) + sum(interaction) == total_excess_return (error < 1e-6).
"""
from __future__ import annotations

import math
from typing import Any

import polars as pl

from app.quant_studio.config import ALIAS_TO_INDEX_CODE, BROAD_INDEX_SPECS, QuantStudioConfig, get_quant_config
from app.quant_studio.data_provider import QdcDuckDbPanelProvider


def _carino_k(r_p: float, r_b: float) -> float:
    """Single-period Carino logarithmic linking factor."""
    diff = r_p - r_b
    if abs(diff) < 1e-12:
        return 1.0 / max(1e-12, 1.0 + r_p)
    return (math.log(max(1e-12, 1.0 + r_p)) - math.log(max(1e-12, 1.0 + r_b))) / diff


def compute_brinson_attribution(
    positions_df: pl.DataFrame,
    panel_df: pl.DataFrame,
    *,
    benchmark_weight_col: str = "w_000300",
) -> dict[str, Any]:
    """Compute multi-period Carino-linked Brinson-Fachler attribution by Shenwan L1 sector.

    ``positions_df``: columns ``trade_day, instrument_id, weight`` (end-of-day weights;
    weights from day ``t-1`` earn returns on day ``t`` to align with zero-lookahead portfolio returns).
    ``panel_df``: columns ``trade_day, instrument_id, ret_1d, sw_l1_code, sw_l1_name, <benchmark_weight_col>``.
    """
    if positions_df.is_empty() or panel_df.is_empty():
        return {
            "benchmark_weight_col": benchmark_weight_col,
            "index_cons_mode": "month_end_ffill",
            "trading_days": 0,
            "portfolio_return": 0.0,
            "benchmark_return": 0.0,
            "total_excess_return": 0.0,
            "allocation_effect": 0.0,
            "selection_effect": 0.0,
            "interaction_effect": 0.0,
            "identity_error": 0.0,
            "sectors": [],
        }

    # Shift portfolio weights forward by 1 trade_day so day-(t-1) holdings earn day-t return
    trade_days = sorted(panel_df["trade_day"].unique().to_list())
    if len(trade_days) < 2:
        return {
            "benchmark_weight_col": benchmark_weight_col,
            "index_cons_mode": "month_end_ffill",
            "trading_days": len(trade_days),
            "portfolio_return": 0.0,
            "benchmark_return": 0.0,
            "total_excess_return": 0.0,
            "allocation_effect": 0.0,
            "selection_effect": 0.0,
            "interaction_effect": 0.0,
            "identity_error": 0.0,
            "sectors": [],
        }

    next_day_map = {trade_days[i]: trade_days[i + 1] for i in range(len(trade_days) - 1)}
    lag_pos = (
        positions_df.select(["trade_day", "instrument_id", "weight"])
        .with_columns(
            pl.col("trade_day").replace_strict(next_day_map, default=None).alias("earn_day")
        )
        .filter(pl.col("earn_day").is_not_null())
        .select(
            pl.col("earn_day").alias("trade_day"),
            "instrument_id",
            pl.col("weight").cast(pl.Float64).alias("p_w"),
        )
    )

    earn_days = sorted(lag_pos["trade_day"].unique().to_list())
    if not earn_days:
        return {
            "benchmark_weight_col": benchmark_weight_col,
            "index_cons_mode": "month_end_ffill",
            "trading_days": 0,
            "portfolio_return": 0.0,
            "benchmark_return": 0.0,
            "total_excess_return": 0.0,
            "allocation_effect": 0.0,
            "selection_effect": 0.0,
            "interaction_effect": 0.0,
            "identity_error": 0.0,
            "sectors": [],
        }

    has_bw = benchmark_weight_col in panel_df.columns
    has_l1_name = "sw_l1_name" in panel_df.columns

    base = (
        panel_df.filter(pl.col("trade_day").is_in(earn_days))
        .select(
        [
            "trade_day",
            "instrument_id",
            pl.col("ret_1d").cast(pl.Float64).fill_null(0.0).alias("ret"),
            pl.col("sw_l1_code").fill_null("UNCLASSIFIED").cast(pl.Utf8).alias("sector_code"),
            (
                pl.col("sw_l1_name").fill_null("未分类").cast(pl.Utf8).alias("sector_name")
                if has_l1_name
                else pl.col("sw_l1_code").fill_null("未分类").cast(pl.Utf8).alias("sector_name")
            ),
            (
                pl.col(benchmark_weight_col).cast(pl.Float64).fill_null(0.0).alias("b_w_raw")
                if has_bw
                else pl.lit(1.0).alias("b_w_raw")
            ),
        ]
        )
        .join(lag_pos, on=["trade_day", "instrument_id"], how="left")
        .with_columns(pl.col("p_w").fill_null(0.0))
    )

    # Filter to days that have non-zero portfolio or benchmark weights
    sector_names: dict[str, str] = {}
    for code, name in (
        base.select(["sector_code", "sector_name"]).unique(subset=["sector_code"]).iter_rows()
    ):
        sector_names[str(code)] = str(name)

    # Aggregate daily per (trade_day, sector_code)
    daily_sec = (
        base.group_by(["trade_day", "sector_code"])
        .agg(
            pl.col("p_w").sum().alias("wp"),
            (pl.col("p_w") * pl.col("ret")).sum().alias("wp_r"),
            pl.col("b_w_raw").sum().alias("wb_raw"),
            (pl.col("b_w_raw") * pl.col("ret")).sum().alias("wb_r_raw"),
        )
        .sort(["trade_day", "sector_code"])
    )

    # Group rows by trade_day
    by_day: dict[str, list[tuple[str, float, float, float, float]]] = {}
    for td, sc, wp, wp_r, wb_raw, wb_r_raw in daily_sec.iter_rows():
        by_day.setdefault(str(td), []).append(
            (str(sc), float(wp), float(wp_r), float(wb_raw), float(wb_r_raw))
        )

    daily_records: list[dict[str, Any]] = []
    cum_p = 1.0
    cum_b = 1.0

    for td in sorted(by_day.keys()):
        rows = by_day[td]
        tot_wb = sum(r[3] for r in rows)
        tot_wp = sum(r[1] for r in rows)
        if tot_wb <= 1e-12:
            continue

        # Normalize benchmark weights to sum to 1.0; include CASH sector if portfolio gross < 1.0
        sec_stats: dict[str, dict[str, float]] = {}
        r_b_total = 0.0
        r_p_total = 0.0
        for sc, wp, wp_r, wb_raw, wb_r_raw in rows:
            wb = wb_raw / tot_wb
            rb = (wb_r_raw / wb_raw) if wb_raw > 1e-12 else 0.0
            rp = (wp_r / wp) if wp > 1e-12 else rb  # if unheld, selection=0 cleanly
            sec_stats[sc] = {"wp": wp, "wb": wb, "rp": rp, "rb": rb}
            r_b_total += wb * rb
            r_p_total += wp * rp

        cash_w = max(0.0, 1.0 - tot_wp)
        if cash_w > 1e-9:
            sec_stats["CASH"] = {"wp": cash_w, "wb": 0.0, "rp": 0.0, "rb": 0.0}
            sector_names.setdefault("CASH", "现金仓位")

        sec_effects: dict[str, tuple[float, float, float, float, float]] = {}
        for sc, st in sec_stats.items():
            wp, wb, rp, rb = st["wp"], st["wb"], st["rp"], st["rb"]
            alloc = (wp - wb) * (rb - r_b_total)
            select = wb * (rp - rb)
            inter = (wp - wb) * (rp - rb)
            sec_effects[sc] = (alloc, select, inter, wp, wb)

        cum_p *= 1.0 + r_p_total
        cum_b *= 1.0 + r_b_total
        daily_records.append(
            {
                "trade_day": td,
                "r_p": r_p_total,
                "r_b": r_b_total,
                "k_t": _carino_k(r_p_total, r_b_total),
                "effects": sec_effects,
            }
        )

    if not daily_records:
        return {
            "benchmark_weight_col": benchmark_weight_col,
            "index_cons_mode": "month_end_ffill",
            "trading_days": 0,
            "portfolio_return": 0.0,
            "benchmark_return": 0.0,
            "total_excess_return": 0.0,
            "allocation_effect": 0.0,
            "selection_effect": 0.0,
            "interaction_effect": 0.0,
            "identity_error": 0.0,
            "sectors": [],
        }

    total_rp = cum_p - 1.0
    total_rb = cum_b - 1.0
    total_excess = total_rp - total_rb
    k_total = _carino_k(total_rp, total_rb)
    n_days = len(daily_records)

    agg: dict[str, dict[str, float]] = {}
    for rec in daily_records:
        scale = rec["k_t"] / max(k_total, 1e-12)
        for sc, (alloc, select, inter, wp, wb) in rec["effects"].items():
            b = agg.setdefault(
                sc,
                {"alloc": 0.0, "select": 0.0, "inter": 0.0, "wp_sum": 0.0, "wb_sum": 0.0},
            )
            b["alloc"] += alloc * scale
            b["select"] += select * scale
            b["inter"] += inter * scale
            b["wp_sum"] += wp
            b["wb_sum"] += wb

    tot_alloc = sum(v["alloc"] for v in agg.values())
    tot_select = sum(v["select"] for v in agg.values())
    tot_inter = sum(v["inter"] for v in agg.values())
    identity_err = abs((tot_alloc + tot_select + tot_inter) - total_excess)

    sectors = []
    for sc, v in agg.items():
        tot_eff = v["alloc"] + v["select"] + v["inter"]
        sectors.append(
            {
                "sector_code": sc,
                "sector_name": sector_names.get(sc, sc),
                "avg_portfolio_weight": round(v["wp_sum"] / n_days, 6),
                "avg_benchmark_weight": round(v["wb_sum"] / n_days, 6),
                "avg_active_weight": round((v["wp_sum"] - v["wb_sum"]) / n_days, 6),
                "allocation_effect": round(v["alloc"], 6),
                "selection_effect": round(v["select"], 6),
                "interaction_effect": round(v["inter"], 6),
                "total_effect": round(tot_eff, 6),
            }
        )
    sectors.sort(key=lambda x: abs(x["total_effect"]), reverse=True)

    return {
        "benchmark_weight_col": benchmark_weight_col,
        "index_cons_mode": "month_end_ffill",
        "trading_days": n_days,
        "portfolio_return": round(total_rp, 6),
        "benchmark_return": round(total_rb, 6),
        "total_excess_return": round(total_excess, 6),
        "allocation_effect": round(tot_alloc, 6),
        "selection_effect": round(tot_select, 6),
        "interaction_effect": round(tot_inter, 6),
        "identity_error": float(identity_err),
        "sectors": sectors,
    }


def resolve_benchmark_weight_col(benchmark_code: str) -> str:
    code6 = benchmark_code.strip().upper().split(".")[0]
    mapped = ALIAS_TO_INDEX_CODE.get(benchmark_code.strip().upper(), code6)
    spec = BROAD_INDEX_SPECS.get(mapped)
    return spec[2] if spec is not None else "w_000300"


def compute_run_brinson_attribution(
    run_id: str,
    *,
    benchmark_code: str = "000300.XSHG",
    start_date: str | None = None,
    end_date: str | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Compute Brinson-Fachler attribution for a persisted backtest run."""
    qcfg = quant_config or get_quant_config()
    pos_path = qcfg.runs_dir / run_id / "positions.parquet"
    if not pos_path.is_file():
        raise FileNotFoundError(f"Positions artifact not found for run: {run_id}")
    pos_df = pl.read_parquet(pos_path)
    if pos_df.is_empty():
        return compute_brinson_attribution(pos_df, pl.DataFrame())

    s_d = start_date or str(pos_df["trade_day"].min())
    e_d = end_date or str(pos_df["trade_day"].max())
    bw_col = resolve_benchmark_weight_col(benchmark_code)

    prov = QdcDuckDbPanelProvider(qcfg)
    panel = prov.get_panel(
        start_date=s_d,
        end_date=e_d,
        columns=["trade_day", "instrument_id", "ret_1d", "sw_l1_code", "sw_l1_name", bw_col],
    )
    res = compute_brinson_attribution(pos_df, panel, benchmark_weight_col=bw_col)
    res["run_id"] = run_id
    res["benchmark_code"] = benchmark_code
    return res
