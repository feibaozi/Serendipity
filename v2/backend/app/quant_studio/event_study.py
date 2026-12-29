"""Event Study / Cumulative Abnormal Return (CAR) Workbench (Package Q5B).

Reads event streams strictly by ``available_date`` / ``disclosure_date`` (zero intraday lookahead)
from read-only QDCData (``cn_lhb``, ``cn_earnings/preann``, ``cn_equity_events``, ``imai_events``)
and ``serendipity_app.sqlite`` frozen news. Computes ``[-pre_days, +post_days]`` AAR, CAR,
cross-sectional t-stat, 95% confidence band, and Serendipity market-regime subgroup slices.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Literal

import duckdb
import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import t as student_t

from app.quant_studio.backtest_vectorized import load_benchmark_returns
from app.quant_studio.config import (
    QuantStudioConfig,
    get_quant_config,
    normalize_instrument_id,
)
from app.quant_studio.data_provider import QdcDuckDbPanelProvider


class EventStudyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_source: Literal[
        "cn_lhb",
        "cn_earnings_preann",
        "cn_equity_holdertrade",
        "imai_revision",
        "serendipity_news",
        "custom",
    ] = Field(default="cn_lhb")
    sub_type: str | None = None
    model: Literal["market_adjusted", "capm"] = Field(default="market_adjusted")
    benchmark_code: str = Field(default="000300.XSHG")
    pre_days: int = Field(default=10, ge=1, le=30)
    post_days: int = Field(default=20, ge=1, le=60)
    start_date: str | None = None
    end_date: str | None = None
    max_events: int = Field(default=300, ge=5, le=2000)
    group_by_regime: bool = Field(default=True)
    custom_events: list[dict[str, str]] | None = None


def _select_event_parquets(
    directory: Path,
    start_date: str | None,
    end_date: str | None,
    *,
    default_recent: int = 3,
) -> list[Path]:
    all_files = sorted(directory.glob("*.parquet"))
    if not all_files:
        return []
    if start_date or end_date:
        y0 = int(start_date[:4]) if start_date and len(start_date) >= 4 and start_date[:4].isdigit() else 1990
        y1 = int(end_date[:4]) if end_date and len(end_date) >= 4 and end_date[:4].isdigit() else 2100
        selected = [
            p for p in all_files
            if len(p.stem) >= 4 and p.stem[:4].isdigit() and y0 <= int(p.stem[:4]) <= y1
        ]
        if selected:
            return selected
    return all_files[-default_recent:]


def load_events_from_qdc(
    event_source: str,
    *,
    qcfg: QuantStudioConfig,
    sub_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    max_events: int = 300,
    custom_events: list[dict[str, str]] | None = None,
) -> pl.DataFrame:
    """Load standardized (event_date, instrument_id, sub_type) events strictly keyed by disclosure/available date."""
    schema = {"event_date": pl.Utf8, "instrument_id": pl.Utf8, "sub_type": pl.Utf8}
    if event_source == "custom" and custom_events:
        rows = [
            {
                "event_date": str(e["event_date"])[:10],
                "instrument_id": normalize_instrument_id(str(e["instrument_id"])),
                "sub_type": str(e.get("sub_type") or "custom"),
            }
            for e in custom_events
            if e.get("event_date") and e.get("instrument_id")
        ]
        return pl.DataFrame(rows, schema=schema) if rows else pl.DataFrame(schema=schema)

    con = duckdb.connect(":memory:")
    try:
        df = pl.DataFrame(schema=schema)
        if event_source == "cn_lhb":
            d = qcfg.qdc_root / "cn_lhb" / "seat_detail" / "full"
            files = _select_event_parquets(d, start_date, end_date, default_recent=3)
            if files:
                glob_list = "[" + ",".join(f"'{p.as_posix()}'" for p in files) + "]"
                sql = f"""
                SELECT
                    CAST(rank_date AS VARCHAR) AS event_date,
                    symbol AS instrument_id,
                    CASE WHEN SUM(net_amount) > 0 THEN 'lhb_net_buy' ELSE 'lhb_net_sell' END AS sub_type
                FROM read_parquet({glob_list})
                WHERE rank_date IS NOT NULL AND symbol IS NOT NULL
                GROUP BY rank_date, symbol
                ORDER BY rank_date DESC
                LIMIT {int(max_events) * 3}
                """
                df = pl.from_arrow(con.sql(sql).to_arrow_table())
        elif event_source == "cn_earnings_preann":
            d = qcfg.qdc_root / "cn_earnings" / "preann" / "full"
            files = _select_event_parquets(d, start_date, end_date, default_recent=2)
            if files:
                glob_list = "[" + ",".join(f"'{p.as_posix()}'" for p in files) + "]"
                sql = f"""
                SELECT DISTINCT
                    CAST(announce_date AS VARCHAR) AS event_date,
                    symbol AS instrument_id,
                    COALESCE(CAST(forecast_type AS VARCHAR), 'preann') AS sub_type
                FROM read_parquet({glob_list})
                WHERE announce_date IS NOT NULL AND symbol IS NOT NULL
                ORDER BY event_date DESC
                LIMIT {int(max_events) * 3}
                """
                df = pl.from_arrow(con.sql(sql).to_arrow_table())
        elif event_source == "cn_equity_holdertrade":
            p = qcfg.qdc_root / "cn_equity_events" / "stk_holdertrade" / "full" / "all.parquet"
            if p.exists():
                sql = f"""
                SELECT DISTINCT
                    CAST(ann_date AS VARCHAR) AS event_date,
                    ts_code AS instrument_id,
                    COALESCE(CAST(in_de AS VARCHAR), 'trade') AS sub_type
                FROM read_parquet('{p.as_posix()}')
                WHERE ann_date IS NOT NULL AND ts_code IS NOT NULL
                ORDER BY event_date DESC
                LIMIT {int(max_events) * 3}
                """
                df = pl.from_arrow(con.sql(sql).to_arrow_table())
        elif event_source == "imai_revision":
            p = qcfg.qdc_root / "imai_events" / "revision" / "full" / "all.parquet"
            if p.exists():
                sql = f"""
                SELECT DISTINCT
                    SUBSTR(CAST(revision_available_time AS VARCHAR), 1, 10) AS event_date,
                    security_id AS instrument_id,
                    COALESCE(CAST(link_status AS VARCHAR), 'revision') AS sub_type
                FROM read_parquet('{p.as_posix()}')
                WHERE revision_available_time IS NOT NULL AND security_id IS NOT NULL
                ORDER BY event_date DESC
                LIMIT {int(max_events) * 3}
                """
                df = pl.from_arrow(con.sql(sql).to_arrow_table())
        elif event_source == "serendipity_news":
            prov = QdcDuckDbPanelProvider(qcfg)
            ndf = prov.get_frozen_news_signals(start_date=start_date, end_date=end_date, intraday_strict=False)
            if not ndf.is_empty():
                df = ndf.select(
                    pl.col("available_date").cast(pl.Utf8).alias("event_date"),
                    pl.col("instrument_id").cast(pl.Utf8),
                    pl.when(pl.col("sentiment_score") > 0).then(pl.lit("news_positive")).otherwise(pl.lit("news_negative")).alias("sub_type"),
                ).unique()
    finally:
        con.close()

    if df.is_empty():
        return pl.DataFrame(schema=schema)

    df = df.with_columns(
        pl.col("event_date").cast(pl.Utf8).str.slice(0, 10),
        pl.col("instrument_id").map_elements(normalize_instrument_id, return_dtype=pl.Utf8),
        pl.col("sub_type").cast(pl.Utf8),
    )
    if start_date:
        df = df.filter(pl.col("event_date") >= start_date)
    if end_date:
        df = df.filter(pl.col("event_date") <= end_date)
    if sub_type:
        df = df.filter(pl.col("sub_type") == sub_type)
    return df.unique(subset=["event_date", "instrument_id"]).sort("event_date").head(max_events)


def _compute_car_curve(
    ar_matrix: np.ndarray,
    taus: list[int],
) -> list[dict[str, Any]]:
    """Compute AAR, CAR, cross-sectional t-stat, p-value, and 95% CI across tau."""
    # ar_matrix shape: (n_events, len(taus))
    n_ev, W = ar_matrix.shape
    car_mat = np.nancumsum(np.where(np.isfinite(ar_matrix), ar_matrix, 0.0), axis=1)
    rows: list[dict[str, Any]] = []
    for j, tau in enumerate(taus):
        ar_col = ar_matrix[:, j]
        valid = np.isfinite(ar_col)
        n_valid = int(valid.sum())
        aar = float(np.mean(ar_col[valid])) if n_valid > 0 else 0.0
        car_col = car_mat[:, j]
        car_mean = float(np.mean(car_col)) if n_ev > 0 else 0.0
        car_std = float(np.std(car_col, ddof=1)) if n_ev >= 2 else 0.0
        se = car_std / math.sqrt(n_ev) if n_ev >= 2 else 0.0
        t_stat = (car_mean / se) if se > 1e-12 else 0.0
        p_val = float(2.0 * (1.0 - student_t.cdf(abs(t_stat), df=max(1, n_ev - 1)))) if n_ev >= 2 else 1.0
        crit = float(student_t.ppf(0.975, df=max(1, n_ev - 1))) if n_ev >= 2 else 1.96
        rows.append(
            {
                "tau": int(tau),
                "n_valid": n_valid,
                "aar": round(aar, 6),
                "car": round(car_mean, 6),
                "t_stat": round(t_stat, 4),
                "p_value": round(p_val, 6),
                "ci95_low": round(car_mean - crit * se, 6),
                "ci95_high": round(car_mean + crit * se, 6),
            }
        )
    return rows


def run_event_study(
    cfg: EventStudyConfig,
    *,
    quant_config: QuantStudioConfig | None = None,
    panel_override: pl.DataFrame | None = None,
    bench_override: pl.DataFrame | None = None,
    events_override: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """Run Event Study [-pre_days, +post_days] AAR / CAR with t-stats and regime slices."""
    qcfg = quant_config or get_quant_config()
    provider = QdcDuckDbPanelProvider(qcfg)

    panel = (
        panel_override.clone()
        if panel_override is not None
        else provider.get_panel(
            start_date=cfg.start_date,
            end_date=cfg.end_date,
            columns=["trade_day", "instrument_id", "ret_1d"],
        )
    )
    if panel.is_empty():
        raise ValueError("Empty PIT panel for Event Study")

    all_days = sorted(panel["trade_day"].unique().to_list())
    day_to_idx = {d: i for i, d in enumerate(all_days)}

    if bench_override is not None:
        bdf = bench_override.sort("trade_day")
    else:
        bdf = provider.get_index_returns(
            cfg.benchmark_code,
            start_date=all_days[0],
            end_date=all_days[-1],
        )
    bench_map: dict[str, float] = {}
    if not bdf.is_empty():
        ret_col = "bench_ret" if "bench_ret" in bdf.columns else ("ret_1d" if "ret_1d" in bdf.columns else bdf.columns[-1])
        for r in bdf.iter_rows(named=True):
            v = r.get(ret_col)
            bench_map[str(r["trade_day"])] = float(v) if v is not None and math.isfinite(float(v)) else 0.0

    events_df = (
        events_override.clone()
        if events_override is not None
        else load_events_from_qdc(
            cfg.event_source,
            qcfg=qcfg,
            sub_type=cfg.sub_type,
            start_date=cfg.start_date or all_days[0],
            end_date=cfg.end_date or all_days[-1],
            max_events=cfg.max_events,
            custom_events=cfg.custom_events,
        )
    )
    if events_df.is_empty():
        return {
            "event_source": cfg.event_source,
            "model": cfg.model,
            "matched_events": 0,
            "curve": [],
            "regime_slices": {},
            "sub_type_slices": {},
        }

    # Index stock returns in fast dict: (instrument_id, trade_day) -> ret_1d
    ev_insts = set(events_df["instrument_id"].to_list())
    sub_panel = panel.filter(pl.col("instrument_id").is_in(list(ev_insts)))
    ret_map: dict[tuple[str, str], float] = {}
    for r in sub_panel.iter_rows(named=True):
        val = r.get("ret_1d")
        if val is not None and math.isfinite(float(val)):
            ret_map[(str(r["instrument_id"]), str(r["trade_day"]))] = float(val)

    # Optional market regime map
    regime_map: dict[str, str] = {}
    if cfg.group_by_regime:
        try:
            reg_df = provider.get_market_regime(start_date=all_days[0], end_date=all_days[-1])
            if not reg_df.is_empty() and "regime_label" in reg_df.columns:
                for r in reg_df.iter_rows(named=True):
                    regime_map[str(r["trade_day"])] = str(r["regime_label"] or "unknown")
        except Exception:
            pass

    taus = list(range(-cfg.pre_days, cfg.post_days + 1))
    W = len(taus)
    ar_rows: list[np.ndarray] = []
    ev_regimes: list[str] = []
    ev_subtypes: list[str] = []

    for row in events_df.iter_rows(named=True):
        ed = str(row["event_date"])[:10]
        inst = str(row["instrument_id"])
        st = str(row.get("sub_type") or "default")
        # Map event_date to first trading day >= event_date (strictly causal)
        t0_idx = day_to_idx.get(ed)
        if t0_idx is None:
            # Find first trading day strictly >= ed
            t0_idx = next((i for i, d in enumerate(all_days) if d >= ed), None)
        if t0_idx is None or t0_idx < cfg.pre_days or t0_idx + cfg.post_days >= len(all_days):
            continue

        # Estimate CAPM (alpha, beta) strictly on pre-event window if model == 'capm'
        alpha_i, beta_i = 0.0, 1.0
        if cfg.model == "capm":
            est_start = max(0, t0_idx - cfg.pre_days - 40)
            est_end = t0_idx - cfg.pre_days
            if est_end - est_start < 10:
                est_start = max(0, t0_idx - cfg.pre_days)
                est_end = t0_idx
            xs, ys = [], []
            for k in range(est_start, est_end):
                td = all_days[k]
                ri = ret_map.get((inst, td))
                rm = bench_map.get(td, 0.0)
                if ri is not None:
                    xs.append(rm)
                    ys.append(ri)
            if len(xs) >= 8:
                x_arr = np.asarray(xs, dtype=np.float64)
                y_arr = np.asarray(ys, dtype=np.float64)
                vx = float(np.var(x_arr))
                if vx > 1e-12:
                    beta_i = float(np.cov(x_arr, y_arr, ddof=0)[0, 1] / vx)
                    alpha_i = float(np.mean(y_arr) - beta_i * np.mean(x_arr))

        vec = np.full(W, np.nan, dtype=np.float64)
        valid_cnt = 0
        for j, tau in enumerate(taus):
            td = all_days[t0_idx + tau]
            ri = ret_map.get((inst, td))
            if ri is None:
                continue
            rm = bench_map.get(td, 0.0)
            vec[j] = ri - (alpha_i + beta_i * rm) if cfg.model == "capm" else (ri - rm)
            valid_cnt += 1
        if valid_cnt < max(3, W // 3):
            continue
        ar_rows.append(vec)
        ev_regimes.append(regime_map.get(all_days[t0_idx], "unknown"))
        ev_subtypes.append(st)

    if not ar_rows:
        return {
            "event_source": cfg.event_source,
            "model": cfg.model,
            "matched_events": 0,
            "curve": [],
            "regime_slices": {},
            "sub_type_slices": {},
        }

    mat = np.vstack(ar_rows)
    overall_curve = _compute_car_curve(mat, taus)

    regime_slices: dict[str, Any] = {}
    if cfg.group_by_regime:
        for reg in sorted(set(ev_regimes)):
            idxs = [i for i, r in enumerate(ev_regimes) if r == reg]
            if len(idxs) >= 3:
                c = _compute_car_curve(mat[idxs], taus)
                regime_slices[reg] = {
                    "n_events": len(idxs),
                    "final_car": c[-1]["car"],
                    "t_stat": c[-1]["t_stat"],
                }

    sub_type_slices: dict[str, Any] = {}
    for st in sorted(set(ev_subtypes)):
        idxs = [i for i, s in enumerate(ev_subtypes) if s == st]
        if len(idxs) >= 3:
            c = _compute_car_curve(mat[idxs], taus)
            sub_type_slices[st] = {
                "n_events": len(idxs),
                "final_car": c[-1]["car"],
                "t_stat": c[-1]["t_stat"],
            }

    return {
        "event_source": cfg.event_source,
        "model": cfg.model,
        "benchmark_code": cfg.benchmark_code,
        "pre_days": cfg.pre_days,
        "post_days": cfg.post_days,
        "matched_events": int(mat.shape[0]),
        "final_car": overall_curve[-1]["car"],
        "final_t_stat": overall_curve[-1]["t_stat"],
        "final_p_value": overall_curve[-1]["p_value"],
        "curve": overall_curve,
        "regime_slices": regime_slices,
        "sub_type_slices": sub_type_slices,
    }
