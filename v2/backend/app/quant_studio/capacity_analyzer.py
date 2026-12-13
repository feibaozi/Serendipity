"""Strategy Capacity Analyzer across 6 capital tiers (Package Q2C).

Simulates square-root market impact ``impact_coeff * daily_vol * sqrt(Q / ADV)``
and volume participation clipping across 6 canonical capital scales:
    50万 / 200万 / 1000万 / 5000万 / 2亿 / 5亿 RMB.
"""
from __future__ import annotations

import math
from typing import Any, Sequence

import polars as pl

from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.data_provider import QdcDuckDbPanelProvider

DEFAULT_CAPACITY_TIERS_YUAN: list[tuple[str, float]] = [
    ("50万", 500_000.0),
    ("200万", 2_000_000.0),
    ("1000万", 10_000_000.0),
    ("5000万", 50_000_000.0),
    ("2亿", 200_000_000.0),
    ("5亿", 500_000_000.0),
]


def analyze_strategy_capacity(
    positions_df: pl.DataFrame,
    panel_df: pl.DataFrame,
    *,
    gross_annual_return: float,
    benchmark_annual_return: float = 0.0,
    commission_rate: float = 0.00025,
    stamp_duty_rate: float = 0.0005,
    transfer_fee_rate: float = 0.00001,
    impact_coeff: float = 0.10,
    max_participation_rate: float = 0.05,
    tiers: Sequence[tuple[str, float]] = DEFAULT_CAPACITY_TIERS_YUAN,
) -> dict[str, Any]:
    """Compute capacity curve (impact cost & net annualized excess decay) across capital tiers."""
    gross_excess_ann = float(gross_annual_return) - float(benchmark_annual_return)
    if positions_df.is_empty() or panel_df.is_empty():
        return {
            "gross_annual_return": round(gross_annual_return, 6),
            "gross_annual_excess": round(gross_excess_ann, 6),
            "trading_days": 0,
            "breakeven_capacity_yuan": None,
            "tiers": [
                {
                    "label": lbl,
                    "capital_yuan": cap,
                    "annual_fixed_cost_bps": 0.0,
                    "annual_impact_cost_bps": 0.0,
                    "annual_total_cost_bps": 0.0,
                    "avg_participation_pct": 0.0,
                    "clipped_trade_pct": 0.0,
                    "net_annual_return": round(gross_annual_return, 6),
                    "net_annual_excess": round(gross_excess_ann, 6),
                }
                for lbl, cap in tiers
            ],
        }

    # Compute rolling 20d ADV & daily volatility per instrument from panel_df
    held_insts = positions_df["instrument_id"].unique().to_list()
    sub = panel_df.filter(pl.col("instrument_id").is_in(held_insts)).sort(["instrument_id", "trade_day"])
    adv_expr = (
        pl.col("amount_yuan").rolling_mean(window_size=20, min_samples=1).over("instrument_id").alias("adv_yuan")
        if "amount_yuan" in sub.columns
        else pl.lit(5e7).alias("adv_yuan")
    )
    vol_expr = (
        pl.col("ret_1d").rolling_std(window_size=20, min_samples=3).over("instrument_id").fill_null(0.02).alias("daily_vol")
        if "ret_1d" in sub.columns
        else pl.lit(0.02).alias("daily_vol")
    )
    liq_df = sub.with_columns([adv_expr, vol_expr]).select(["trade_day", "instrument_id", "adv_yuan", "daily_vol"])

    # Compute day-over-day weight changes (dw = w_t - w_{t-1}) across all traded (day, inst)
    days = sorted(positions_df["trade_day"].unique().to_list())
    n_days = max(1, len(days))
    years = max(n_days / 252.0, 1.0 / 252.0)

    pos_by_day: dict[str, dict[str, float]] = {}
    for td, inst, w in positions_df.select(["trade_day", "instrument_id", "weight"]).iter_rows():
        pos_by_day.setdefault(str(td), {})[str(inst)] = float(w or 0.0)

    liq_lookup: dict[tuple[str, str], tuple[float, float]] = {}
    for td, inst, adv, dv in liq_df.iter_rows():
        adv_f = float(adv) if adv is not None and math.isfinite(float(adv)) and float(adv) > 1e4 else 5e7
        dv_f = float(dv) if dv is not None and math.isfinite(float(dv)) and float(dv) > 1e-4 else 0.02
        liq_lookup[(str(td), str(inst))] = (adv_f, dv_f)

    # Extract list of (abs_dw, is_sell, adv_yuan, daily_vol)
    trade_events: list[tuple[float, bool, float, float]] = []
    prev_w: dict[str, float] = {}
    for td in days:
        cur_w = pos_by_day.get(td, {})
        for inst in set(prev_w.keys()) | set(cur_w.keys()):
            dw = cur_w.get(inst, 0.0) - prev_w.get(inst, 0.0)
            if abs(dw) > 1e-6:
                adv, dv = liq_lookup.get((td, inst), (5e7, 0.02))
                trade_events.append((abs(dw), dw < 0.0, adv, dv))
        prev_w = cur_w

    tier_rows: list[dict[str, Any]] = []
    breakeven_cap: float | None = None

    for lbl, cap in tiers:
        fixed_drag_tot = 0.0
        impact_drag_tot = 0.0
        part_sum = 0.0
        clipped_cnt = 0

        for abs_dw, is_sell, adv, dv in trade_events:
            notional = cap * abs_dw
            fee_rate = commission_rate + transfer_fee_rate + (stamp_duty_rate if is_sell else 0.0)
            fixed_drag_tot += abs_dw * fee_rate

            part = notional / max(adv, 1e4)
            part_sum += part
            if part > max_participation_rate:
                clipped_cnt += 1
            # Square-root market impact (monotonic in capital; extra liquidity penalty if > max_participation_rate)
            imp_rate = impact_coeff * dv * math.sqrt(max(0.0, part))
            if part > max_participation_rate:
                # Extra multi-day execution slippage penalty when exceeding single-day ADV participation cap
                imp_rate += 0.5 * impact_coeff * dv * (part - max_participation_rate)
            impact_drag_tot += abs_dw * imp_rate

        ann_fixed = fixed_drag_tot / years
        ann_impact = impact_drag_tot / years
        ann_total_cost = ann_fixed + ann_impact
        net_ann_ret = float(gross_annual_return) - ann_total_cost
        net_ann_exc = gross_excess_ann - ann_total_cost
        n_ev = max(1, len(trade_events))

        if breakeven_cap is None and gross_excess_ann > 0 and net_ann_exc <= 0:
            breakeven_cap = cap

        tier_rows.append(
            {
                "label": lbl,
                "capital_yuan": cap,
                "annual_fixed_cost_bps": round(ann_fixed * 10000.0, 2),
                "annual_impact_cost_bps": round(ann_impact * 10000.0, 2),
                "annual_total_cost_bps": round(ann_total_cost * 10000.0, 2),
                "avg_participation_pct": round((part_sum / n_ev) * 100.0, 4),
                "clipped_trade_pct": round((clipped_cnt / n_ev) * 100.0, 2),
                "net_annual_return": round(net_ann_ret, 6),
                "net_annual_excess": round(net_ann_exc, 6),
            }
        )

    return {
        "gross_annual_return": round(float(gross_annual_return), 6),
        "gross_annual_excess": round(gross_excess_ann, 6),
        "trading_days": n_days,
        "trade_event_count": len(trade_events),
        "breakeven_capacity_yuan": breakeven_cap,
        "tiers": tier_rows,
    }


def compute_run_capacity_curve(
    run_id: str,
    *,
    gross_annual_return: float,
    benchmark_annual_return: float = 0.0,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Compute 6-tier capacity curve for a persisted backtest run."""
    qcfg = quant_config or get_quant_config()
    pos_path = qcfg.runs_dir / run_id / "positions.parquet"
    if not pos_path.is_file():
        raise FileNotFoundError(f"Positions artifact not found for run: {run_id}")
    pos_df = pl.read_parquet(pos_path)
    if pos_df.is_empty():
        return analyze_strategy_capacity(
            pos_df,
            pl.DataFrame(),
            gross_annual_return=gross_annual_return,
            benchmark_annual_return=benchmark_annual_return,
        )

    s_d = str(pos_df["trade_day"].min())
    e_d = str(pos_df["trade_day"].max())
    prov = QdcDuckDbPanelProvider(qcfg)
    panel = prov.get_panel(
        start_date=s_d,
        end_date=e_d,
        columns=["trade_day", "instrument_id", "amount_yuan", "ret_1d"],
    )
    res = analyze_strategy_capacity(
        pos_df,
        panel,
        gross_annual_return=gross_annual_return,
        benchmark_annual_return=benchmark_annual_return,
    )
    res["run_id"] = run_id
    return res
