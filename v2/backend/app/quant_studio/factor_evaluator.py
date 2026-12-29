"""Alphalens-grade single-factor evaluator & multi-factor correlation matrix (ADR-19 compliant).

Computes:
- Normal IC & Rank IC daily series, mean, std, ICIR, win rate
- statsmodels Newey-West HAC autocorrelation-adjusted t-stat & p-value
- Multi-horizon IC decay (1 / 3 / 5 / 10 / 20 / 60 trading days)
- 5-group or 10-group equal-weighted & market-cap-weighted stratified NAV + Monotonicity MR test
- Factor autocorrelation & decay half-life
- Top-group two-sided turnover & 0 / 10 / 20 / 30 bps cost decay curve
- Serendipity market environment thermometer regime slicing
- Size-quintile & Shenwan L1 industry IC heatmap
- Sample-Adequacy Guard (< 250 trading days -> short_sample_prototype)
"""
from __future__ import annotations

import json
import math
from time import perf_counter
from typing import Any, Sequence
import uuid

import numpy as np
import polars as pl
from scipy import stats as sp_stats

from app.db.connection import get_conn
from app.quant_studio.config import utc_now_iso
from app.quant_studio.contracts import classify_sample_adequacy
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_registry import load_factor_values
from app.quant_studio.preprocessing import PreprocessConfig, preprocess_factor_panel


DEFAULT_HORIZONS: tuple[int, ...] = (1, 3, 5, 10, 20, 60)
DEFAULT_COST_BPS: tuple[float, ...] = (0.0, 10.0, 20.0, 30.0)


def _newey_west_t_p(series: np.ndarray, maxlags: int | None = None) -> tuple[float | None, float | None]:
    """Compute exact Newey-West HAC t-statistic and two-sided p-value via statsmodels."""
    clean = series[np.isfinite(series)]
    n = len(clean)
    if n < 5:
        return None, None
    if float(np.std(clean)) < 1e-12:
        return None, None
    if maxlags is None:
        # Standard Andrews / Newey-West rule of thumb: floor(4 * (n / 100)^(2/9))
        maxlags = max(1, min(n - 2, int(math.floor(4.0 * ((n / 100.0) ** (2.0 / 9.0))))))
    else:
        maxlags = max(0, min(n - 2, int(maxlags)))
    import statsmodels.api as sm

    X = np.ones((n, 1), dtype=np.float64)
    model = sm.OLS(clean, X).fit(cov_type="HAC", cov_kwds={"maxlags": maxlags})
    t_val = float(model.tvalues[0])
    p_val = float(model.pvalues[0])
    return (
        round(t_val, 6) if np.isfinite(t_val) else None,
        round(p_val, 6) if np.isfinite(p_val) else None,
    )


def _safe_float(v: Any, digits: int = 6) -> float | None:
    if v is None:
        return None
    fv = float(v)
    return round(fv, digits) if np.isfinite(fv) else None


def _compute_forward_returns(panel: pl.DataFrame, horizons: Sequence[int]) -> pl.DataFrame:
    """Attach strictly future forward returns ``fwd_ret_{h}`` from ``hfq_close`` for evaluation only."""
    sorted_p = panel.select(["trade_day", "instrument_id", "hfq_close"]).sort(
        ["instrument_id", "trade_day"]
    )
    exprs = [
        pl.when(
            pl.col("hfq_close").is_finite()
            & (pl.col("hfq_close") > 0)
            & pl.col("hfq_close").shift(-h).over("instrument_id").is_finite()
        )
        .then(pl.col("hfq_close").shift(-h).over("instrument_id") / pl.col("hfq_close") - 1.0)
        .otherwise(None)
        .alias(f"fwd_ret_{h}")
        for h in horizons
    ]
    return sorted_p.with_columns(exprs).drop("hfq_close")


def _daily_ic_stats(
    df: pl.DataFrame,
    factor_col: str,
    ret_col: str,
    *,
    min_stocks: int = 5,
) -> pl.DataFrame:
    """Compute per-day Normal IC (Pearson) and Rank IC (Spearman) via vectorized Polars."""
    sub = df.select(
        "trade_day",
        pl.col(factor_col).cast(pl.Float64).alias("_f"),
        pl.col(ret_col).cast(pl.Float64).alias("_r"),
    ).filter(pl.col("_f").is_finite() & pl.col("_r").is_finite())
    if sub.is_empty():
        return pl.DataFrame(
            schema={"trade_day": pl.Utf8, "ic": pl.Float64, "rank_ic": pl.Float64, "n_stocks": pl.UInt32}
        )
    return (
        sub.with_columns(
            pl.col("_f").rank(method="average").over("trade_day").alias("_fr"),
            pl.col("_r").rank(method="average").over("trade_day").alias("_rr"),
        )
        .group_by("trade_day")
        .agg(
            pl.corr("_f", "_r").alias("ic"),
            pl.corr("_fr", "_rr").alias("rank_ic"),
            pl.len().alias("n_stocks"),
        )
        .filter(pl.col("n_stocks") >= min_stocks)
        .sort("trade_day")
    )


def _summarize_ic_df(ic_df: pl.DataFrame, nw_lags: int | None = None) -> dict[str, Any]:
    if ic_df.is_empty():
        return {
            "valid_days": 0,
            "ic_mean": None,
            "ic_std": None,
            "icir": None,
            "ic_win_rate": None,
            "ic_nw_t": None,
            "ic_nw_p": None,
            "rank_ic_mean": None,
            "rank_ic_std": None,
            "rank_icir": None,
            "rank_ic_win_rate": None,
            "rank_ic_nw_t": None,
            "rank_ic_nw_p": None,
        }
    ic_arr = ic_df["ic"].to_numpy().astype(np.float64, copy=False)
    ric_arr = ic_df["rank_ic"].to_numpy().astype(np.float64, copy=False)
    ic_fin = ic_arr[np.isfinite(ic_arr)]
    ric_fin = ric_arr[np.isfinite(ric_arr)]

    ic_mean = float(np.mean(ic_fin)) if len(ic_fin) else None
    ic_std = float(np.std(ic_fin, ddof=1)) if len(ic_fin) > 1 else None
    icir = (ic_mean / ic_std) if (ic_mean is not None and ic_std and ic_std > 1e-12) else None
    ic_wr = float(np.mean(ic_fin > 0)) if len(ic_fin) else None
    ic_t, ic_p = _newey_west_t_p(ic_fin, maxlags=nw_lags)

    ric_mean = float(np.mean(ric_fin)) if len(ric_fin) else None
    ric_std = float(np.std(ric_fin, ddof=1)) if len(ric_fin) > 1 else None
    ricir = (ric_mean / ric_std) if (ric_mean is not None and ric_std and ric_std > 1e-12) else None
    ric_wr = float(np.mean(ric_fin > 0)) if len(ric_fin) else None
    ric_t, ric_p = _newey_west_t_p(ric_fin, maxlags=nw_lags)

    return {
        "valid_days": int(len(ric_fin)),
        "ic_mean": _safe_float(ic_mean),
        "ic_std": _safe_float(ic_std),
        "icir": _safe_float(icir),
        "ic_win_rate": _safe_float(ic_wr),
        "ic_nw_t": ic_t,
        "ic_nw_p": ic_p,
        "rank_ic_mean": _safe_float(ric_mean),
        "rank_ic_std": _safe_float(ric_std),
        "rank_icir": _safe_float(ricir),
        "rank_ic_win_rate": _safe_float(ric_wr),
        "rank_ic_nw_t": ric_t,
        "rank_ic_nw_p": ric_p,
    }


def _compute_quantile_nav_and_turnover(
    eval_df: pl.DataFrame,
    *,
    ret_col: str,
    n_quantiles: int = 5,
    cost_bps_list: Sequence[float] = DEFAULT_COST_BPS,
) -> dict[str, Any]:
    """Compute EW & VW stratified quantile NAV curves, monotonicity MR test, turnover & cost decay."""
    sub = eval_df.select(
        "trade_day",
        "instrument_id",
        pl.col("factor_value").cast(pl.Float64),
        pl.col(ret_col).cast(pl.Float64).alias("_ret"),
        (
            pl.col("market_cap").cast(pl.Float64)
            if "market_cap" in eval_df.columns
            else pl.lit(1.0, dtype=pl.Float64).alias("market_cap")
        ),
    ).filter(pl.col("factor_value").is_finite() & pl.col("_ret").is_finite())

    if sub.is_empty():
        return {
            "n_quantiles": n_quantiles,
            "equal_weight": {"series": [], "summary": {}},
            "cap_weight": {"series": [], "summary": {}},
            "monotonicity": {"score": None, "is_strictly_monotonic": False, "step_diffs": []},
            "turnover": {"top_mean": None, "bottom_mean": None, "series": []},
            "cost_decay": [],
        }

    # Assign 1..n_quantiles per trade_day using percentile rank (fast & deterministic)
    assigned = (
        sub.with_columns(
            pl.col("factor_value").rank(method="ordinal").over("trade_day").alias("_rk"),
            pl.len().over("trade_day").alias("_cnt"),
        )
        .filter(pl.col("_cnt") >= n_quantiles)
        .with_columns(
            ((((pl.col("_rk") - 1) * n_quantiles) // pl.col("_cnt")) + 1)
            .clip(1, n_quantiles)
            .cast(pl.Int32)
            .alias("q_group"),
            pl.when(pl.col("market_cap").is_finite() & (pl.col("market_cap") > 0))
            .then(pl.col("market_cap"))
            .otherwise(1.0)
            .alias("_mc"),
        )
    )
    if assigned.is_empty():
        return {
            "n_quantiles": n_quantiles,
            "equal_weight": {"series": [], "summary": {}},
            "cap_weight": {"series": [], "summary": {}},
            "monotonicity": {"score": None, "is_strictly_monotonic": False, "step_diffs": []},
            "turnover": {"top_mean": None, "bottom_mean": None, "series": []},
            "cost_decay": [],
        }

    # Daily equal-weight & cap-weight group returns
    grp_daily = (
        assigned.with_columns((pl.col("_ret") * pl.col("_mc")).alias("_wret"))
        .group_by(["trade_day", "q_group"])
        .agg(
            pl.col("_ret").mean().alias("ew_ret"),
            (pl.col("_wret").sum() / pl.col("_mc").sum()).alias("vw_ret"),
        )
        .sort(["trade_day", "q_group"])
    )
    univ_daily = (
        assigned.group_by("trade_day")
        .agg(pl.col("_ret").mean().alias("univ_ew_ret"))
        .sort("trade_day")
    )

    days = univ_daily["trade_day"].to_list()
    day_idx = {d: i for i, d in enumerate(days)}
    n_days = len(days)
    ew_mat = np.full((n_days, n_quantiles), np.nan, dtype=np.float64)
    vw_mat = np.full((n_days, n_quantiles), np.nan, dtype=np.float64)
    for row in grp_daily.iter_rows(named=True):
        di = day_idx.get(row["trade_day"])
        qi = int(row["q_group"]) - 1
        if di is not None and 0 <= qi < n_quantiles:
            ew_mat[di, qi] = float(row["ew_ret"])
            vw_mat[di, qi] = float(row["vw_ret"])
    univ_ret = univ_daily["univ_ew_ret"].to_numpy().astype(np.float64, copy=False)

    def _build_nav_pack(mat: np.ndarray) -> dict[str, Any]:
        clean = np.nan_to_num(mat, nan=0.0)
        navs = np.cumprod(1.0 + clean, axis=0)
        ls_ret = clean[:, -1] - clean[:, 0]
        ls_nav = np.cumprod(1.0 + ls_ret)
        top_ex = clean[:, -1] - np.nan_to_num(univ_ret, nan=0.0)
        top_ex_nav = np.cumprod(1.0 + top_ex)

        series: list[dict[str, Any]] = []
        for i, d in enumerate(days):
            pt: dict[str, Any] = {
                "trade_day": d,
                "long_short_nav": round(float(ls_nav[i]), 6),
                "top_excess_nav": round(float(top_ex_nav[i]), 6),
            }
            for q in range(n_quantiles):
                pt[f"Q{q + 1}"] = round(float(navs[i, q]), 6)
            series.append(pt)

        summary: dict[str, Any] = {}
        for q in range(n_quantiles):
            r = clean[:, q]
            ann_ret = float((navs[-1, q] ** (252.0 / max(1, n_days))) - 1.0) if navs[-1, q] > 0 else -1.0
            sd = float(np.std(r, ddof=1)) if n_days > 1 else 0.0
            sharpe = float((np.mean(r) / sd) * math.sqrt(252.0)) if sd > 1e-12 else None
            summary[f"Q{q + 1}"] = {
                "mean_daily_ret": _safe_float(np.mean(r)),
                "total_return": _safe_float(navs[-1, q] - 1.0),
                "annualized_return": _safe_float(ann_ret),
                "sharpe": _safe_float(sharpe),
            }
        ls_sd = float(np.std(ls_ret, ddof=1)) if n_days > 1 else 0.0
        ls_sharpe = float((np.mean(ls_ret) / ls_sd) * math.sqrt(252.0)) if ls_sd > 1e-12 else None
        ls_ann = float((ls_nav[-1] ** (252.0 / max(1, n_days))) - 1.0) if ls_nav[-1] > 0 else -1.0
        summary["long_short"] = {
            "mean_daily_ret": _safe_float(np.mean(ls_ret)),
            "total_return": _safe_float(ls_nav[-1] - 1.0),
            "annualized_return": _safe_float(ls_ann),
            "sharpe": _safe_float(ls_sharpe),
        }
        return {"series": series, "summary": summary, "_ls_ret": ls_ret, "_top_ret": clean[:, -1]}

    ew_pack = _build_nav_pack(ew_mat)
    vw_pack = _build_nav_pack(vw_mat)

    # Monotonicity MR test on EW mean returns across Q1..Qn
    q_means = np.nanmean(ew_mat, axis=0)
    step_diffs = [round(float(q_means[i + 1] - q_means[i]), 6) for i in range(n_quantiles - 1)]
    if np.all(np.isfinite(q_means)) and float(np.std(q_means)) > 1e-12:
        mono_corr, mono_p = sp_stats.spearmanr(np.arange(1, n_quantiles + 1), q_means)
        mono_score = _safe_float(mono_corr)
        mono_p_val = _safe_float(mono_p)
    else:
        mono_score, mono_p_val = None, None
    is_strict_mono = all(d > 0 for d in step_diffs) or all(d < 0 for d in step_diffs)

    # Top & Bottom group two-sided daily turnover (sum |w_t - w_{t-1}|)
    top_df = assigned.filter(pl.col("q_group") == n_quantiles).select(["trade_day", "instrument_id"])
    bot_df = assigned.filter(pl.col("q_group") == 1).select(["trade_day", "instrument_id"])

    def _calc_turnover(group_df: pl.DataFrame) -> tuple[list[float], float | None]:
        by_day: dict[str, set[str]] = {}
        for d, inst in zip(group_df["trade_day"].to_list(), group_df["instrument_id"].to_list()):
            by_day.setdefault(str(d), set()).add(str(inst))
        series_t: list[float] = []
        prev: set[str] | None = None
        for d in days:
            cur = by_day.get(d, set())
            if prev is None:
                series_t.append(0.0)
            elif not cur and not prev:
                series_t.append(0.0)
            else:
                # Equal-weight portfolio two-sided turnover = sum |w_t - w_{t-1}|
                w_cur = 1.0 / len(cur) if cur else 0.0
                w_prev = 1.0 / len(prev) if prev else 0.0
                inter = len(cur & prev)
                only_cur = len(cur) - inter
                only_prev = len(prev) - inter
                to = only_cur * w_cur + only_prev * w_prev + inter * abs(w_cur - w_prev)
                series_t.append(float(to))
            prev = cur
        mean_to = float(np.mean(series_t[1:])) if len(series_t) > 1 else None
        return series_t, mean_to

    top_to_series, top_to_mean = _calc_turnover(top_df)
    bot_to_series, bot_to_mean = _calc_turnover(bot_df)
    top_to_arr = np.asarray(top_to_series, dtype=np.float64)
    bot_to_arr = np.asarray(bot_to_series, dtype=np.float64)

    # Cost decay curve across 0 / 10 / 20 / 30 bps (one-way cost rate * two-sided turnover)
    top_gross = ew_pack.pop("_top_ret")
    ls_gross = ew_pack.pop("_ls_ret")
    vw_pack.pop("_top_ret", None)
    vw_pack.pop("_ls_ret", None)
    cost_decay: list[dict[str, Any]] = []
    for bps in cost_bps_list:
        rate = float(bps) / 10000.0
        # Top portfolio net return after two-sided turnover * one-way cost
        top_net = top_gross - top_to_arr * rate
        top_net_nav = np.cumprod(1.0 + top_net)
        top_ann = float((top_net_nav[-1] ** (252.0 / max(1, n_days))) - 1.0) if top_net_nav[-1] > 0 else -1.0
        top_sd = float(np.std(top_net, ddof=1)) if n_days > 1 else 0.0
        top_sharpe = float((np.mean(top_net) / top_sd) * math.sqrt(252.0)) if top_sd > 1e-12 else None

        ls_net = ls_gross - (top_to_arr + bot_to_arr) * rate
        ls_net_nav = np.cumprod(1.0 + ls_net)
        ls_ann = float((ls_net_nav[-1] ** (252.0 / max(1, n_days))) - 1.0) if ls_net_nav[-1] > 0 else -1.0
        ls_sd = float(np.std(ls_net, ddof=1)) if n_days > 1 else 0.0
        ls_sharpe = float((np.mean(ls_net) / ls_sd) * math.sqrt(252.0)) if ls_sd > 1e-12 else None

        cost_decay.append(
            {
                "cost_bps": float(bps),
                "top_total_return": _safe_float(top_net_nav[-1] - 1.0),
                "top_annualized_return": _safe_float(top_ann),
                "top_sharpe": _safe_float(top_sharpe),
                "ls_total_return": _safe_float(ls_net_nav[-1] - 1.0),
                "ls_annualized_return": _safe_float(ls_ann),
                "ls_sharpe": _safe_float(ls_sharpe),
            }
        )

    return {
        "n_quantiles": n_quantiles,
        "equal_weight": ew_pack,
        "cap_weight": vw_pack,
        "monotonicity": {
            "score": mono_score,
            "p_value": mono_p_val,
            "is_strictly_monotonic": is_strict_mono,
            "step_diffs": step_diffs,
            "quantile_mean_returns": {f"Q{q + 1}": _safe_float(q_means[q]) for q in range(n_quantiles)},
        },
        "turnover": {
            "top_mean": _safe_float(top_to_mean),
            "bottom_mean": _safe_float(bot_to_mean),
            "series": [
                {"trade_day": d, "top_turnover": round(top_to_series[i], 6), "bottom_turnover": round(bot_to_series[i], 6)}
                for i, d in enumerate(days)
            ],
        },
        "cost_decay": cost_decay,
    }


def _compute_factor_autocorrelation(
    processed: pl.DataFrame,
    lags: Sequence[int] = (1, 5, 10, 20),
) -> dict[str, Any]:
    """Cross-sectional rank autocorrelation at multiple lags & decay half-life."""
    base = (
        processed.select(["trade_day", "instrument_id", "factor_value"])
        .filter(pl.col("factor_value").is_finite())
        .sort(["instrument_id", "trade_day"])
        .with_columns(pl.col("factor_value").rank(method="average").over("trade_day").alias("_rk"))
    )
    if base.is_empty():
        return {"lags": {}, "half_life_days": None}

    out_lags: dict[str, float | None] = {}
    for lag in lags:
        lagged = base.with_columns(pl.col("_rk").shift(lag).over("instrument_id").alias("_rk_lag"))
        daily = (
            lagged.filter(pl.col("_rk_lag").is_not_null())
            .group_by("trade_day")
            .agg(pl.corr("_rk", "_rk_lag").alias("rho"), pl.len().alias("n"))
            .filter((pl.col("n") >= 5) & pl.col("rho").is_finite())
        )
        out_lags[f"lag_{lag}"] = _safe_float(daily["rho"].mean()) if not daily.is_empty() else None

    rho1 = out_lags.get("lag_1")
    half_life: float | None = None
    if rho1 is not None and 0.0 < rho1 < 0.9999:
        half_life = _safe_float(-math.log(2.0) / math.log(rho1), digits=3)
    return {"lags": out_lags, "half_life_days": half_life}


def _compute_regime_slicing(
    ic_df: pl.DataFrame,
    quantile_res: dict[str, Any],
    regime_df: pl.DataFrame,
) -> list[dict[str, Any]]:
    """Slice RankIC & Long-Short returns by Serendipity Market Environment Thermometer regimes."""
    if ic_df.is_empty() or regime_df.is_empty():
        return []

    ew_series = quantile_res.get("equal_weight", {}).get("series") or []
    ls_ret_map: dict[str, float] = {}
    prev_nav = 1.0
    for pt in ew_series:
        nav = float(pt.get("long_short_nav", 1.0))
        ls_ret_map[str(pt["trade_day"])] = (nav / prev_nav) - 1.0 if prev_nav > 1e-12 else 0.0
        prev_nav = nav

    joined = ic_df.join(regime_df.select(["trade_day", "regime_label", "regime_score"]), on="trade_day", how="inner")
    if joined.is_empty():
        return []

    slices: list[dict[str, Any]] = []
    for label in ("主升环境", "可交易环境", "震荡环境", "弱势环境", "退潮环境"):
        sub = joined.filter(pl.col("regime_label") == label)
        if sub.is_empty():
            continue
        ric = sub["rank_ic"].to_numpy().astype(np.float64, copy=False)
        ric = ric[np.isfinite(ric)]
        days_list = sub["trade_day"].to_list()
        ls_rets = [ls_ret_map[d] for d in days_list if d in ls_ret_map]
        mean_ric = float(np.mean(ric)) if len(ric) else None
        std_ric = float(np.std(ric, ddof=1)) if len(ric) > 1 else None
        ricir = (mean_ric / std_ric) if (mean_ric is not None and std_ric and std_ric > 1e-12) else None
        slices.append(
            {
                "regime_label": label,
                "days": int(sub.height),
                "avg_regime_score": _safe_float(sub["regime_score"].mean(), digits=2),
                "rank_ic_mean": _safe_float(mean_ric),
                "rank_icir": _safe_float(ricir),
                "rank_ic_win_rate": _safe_float(np.mean(ric > 0)) if len(ric) else None,
                "ls_mean_daily_ret": _safe_float(np.mean(ls_rets)) if ls_rets else None,
            }
        )
    return slices


def _extract_extreme_samples(
    eval_df: pl.DataFrame,
    *,
    ret_col: str,
    top_n: int = 10,
) -> list[dict[str, Any]]:
    """Extract Top N & Bottom N factor-value extreme samples on the latest valid trade_day (0 LLM)."""
    valid = eval_df.filter(pl.col("factor_value").is_finite())
    if valid.is_empty():
        return []
    latest_day = str(valid["trade_day"].max())
    day_df = valid.filter(pl.col("trade_day") == latest_day)
    if day_df.is_empty():
        return []

    cols = ["trade_day", "instrument_id", "factor_value"]
    if ret_col in day_df.columns:
        cols.append(ret_col)
    if "sw_l1_name" in day_df.columns:
        cols.append("sw_l1_name")

    top_rows = day_df.sort("factor_value", descending=True).head(top_n).select(cols).to_dicts()
    bot_rows = day_df.sort("factor_value", descending=False).head(top_n).select(cols).to_dicts()

    # Best-effort read-only name lookup from qdc_market.sqlite
    name_map: dict[str, str] = {}
    try:
        from app.quant_studio.etf_passive_flow import _load_stock_name_and_industry_map

        name_map, _ = _load_stock_name_and_industry_map()
    except Exception:
        pass

    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for side, rows in (("top", top_rows), ("bottom", bot_rows)):
        for r in rows:
            inst = str(r["instrument_id"])
            key = (side, inst)
            if key in seen:
                continue
            seen.add(key)
            code6 = inst[:6]
            out.append(
                {
                    "side": side,
                    "trade_day": str(r["trade_day"]),
                    "instrument_id": inst,
                    "code6": code6,
                    "name": name_map.get(code6, code6),
                    "sw_l1_name": str(r.get("sw_l1_name") or ""),
                    "factor_value": _safe_float(r.get("factor_value"), digits=4),
                    "fwd_ret": _safe_float(r.get(ret_col), digits=4) if ret_col in r else None,
                }
            )
    return out


def _compute_size_and_industry_heatmaps(
    eval_df: pl.DataFrame,
    *,
    ret_col: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compute Size-quintile IC breakdown and Shenwan L1 industry IC heatmap."""
    size_rows: list[dict[str, Any]] = []
    ind_rows: list[dict[str, Any]] = []

    sub = eval_df.filter(pl.col("factor_value").is_finite() & pl.col(ret_col).is_finite())
    if sub.is_empty():
        return size_rows, ind_rows

    # Size quintiles
    if "market_cap" in sub.columns:
        s_sub = sub.filter(pl.col("market_cap").is_finite() & (pl.col("market_cap") > 0))
        if not s_sub.is_empty():
            tier_labels = {1: "微盘(Q1)", 2: "小盘(Q2)", 3: "中盘(Q3)", 4: "大盘(Q4)", 5: "超大盘(Q5)"}
            tiered = (
                s_sub.with_columns(
                    pl.col("market_cap").rank(method="ordinal").over("trade_day").alias("_mrk"),
                    pl.len().over("trade_day").alias("_mcnt"),
                )
                .filter(pl.col("_mcnt") >= 5)
                .with_columns(
                    ((((pl.col("_mrk") - 1) * 5) // pl.col("_mcnt")) + 1)
                    .clip(1, 5)
                    .cast(pl.Int32)
                    .alias("size_tier")
                )
            )
            if not tiered.is_empty():
                daily_tier = (
                    tiered.with_columns(
                        pl.col("factor_value").rank(method="average").over(["trade_day", "size_tier"]).alias("_fr"),
                        pl.col(ret_col).rank(method="average").over(["trade_day", "size_tier"]).alias("_rr"),
                    )
                    .group_by(["trade_day", "size_tier"])
                    .agg(pl.corr("_fr", "_rr").alias("ric"), pl.len().alias("n"))
                    .filter((pl.col("n") >= 3) & pl.col("ric").is_finite())
                )
                for tid in range(1, 6):
                    ts = daily_tier.filter(pl.col("size_tier") == tid)
                    if ts.is_empty():
                        continue
                    arr = ts["ric"].to_numpy().astype(np.float64, copy=False)
                    m = float(np.mean(arr))
                    s = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
                    size_rows.append(
                        {
                            "tier_id": tid,
                            "tier_label": tier_labels[tid],
                            "days": int(ts.height),
                            "avg_stocks": round(float(ts["n"].mean()), 1),
                            "rank_ic_mean": _safe_float(m),
                            "rank_icir": _safe_float(m / s) if s > 1e-12 else None,
                        }
                    )

    # Shenwan L1 industry heatmap
    if "sw_l1_name" in sub.columns:
        i_sub = sub.filter(pl.col("sw_l1_name").is_not_null())
        if not i_sub.is_empty():
            daily_ind = (
                i_sub.with_columns(
                    pl.col("factor_value").rank(method="average").over(["trade_day", "sw_l1_name"]).alias("_fr"),
                    pl.col(ret_col).rank(method="average").over(["trade_day", "sw_l1_name"]).alias("_rr"),
                )
                .group_by(["trade_day", "sw_l1_name"])
                .agg(pl.corr("_fr", "_rr").alias("ric"), pl.len().alias("n"))
                .filter((pl.col("n") >= 3) & pl.col("ric").is_finite())
            )
            if not daily_ind.is_empty():
                agg_ind = (
                    daily_ind.group_by("sw_l1_name")
                    .agg(
                        pl.len().alias("days"),
                        pl.col("n").mean().alias("avg_stocks"),
                        pl.col("ric").mean().alias("ric_mean"),
                        pl.col("ric").std().alias("ric_std"),
                    )
                    .sort("ric_mean", descending=True)
                )
                for r in agg_ind.iter_rows(named=True):
                    m = float(r["ric_mean"]) if r["ric_mean"] is not None else None
                    s = float(r["ric_std"]) if r["ric_std"] is not None else None
                    ind_rows.append(
                        {
                            "sw_l1_name": str(r["sw_l1_name"]),
                            "days": int(r["days"]),
                            "avg_stocks": round(float(r["avg_stocks"]), 1),
                            "rank_ic_mean": _safe_float(m),
                            "rank_icir": _safe_float(m / s) if (m is not None and s and s > 1e-12) else None,
                        }
                    )

    return size_rows, ind_rows


def evaluate_single_factor(
    *,
    factor_id: str | None = None,
    factor_version: str | None = None,
    factor_df: pl.DataFrame | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
    preprocess_config: PreprocessConfig | dict[str, Any] | None = None,
    template_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    primary_horizon: int = 1,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    n_quantiles: int = 5,
    cost_bps_list: Sequence[float] = DEFAULT_COST_BPS,
    persist_run: bool = True,
) -> dict[str, Any]:
    """Run full Alphalens-grade single-factor evaluation (<5s on full 2026 A-share panel)."""
    t0 = perf_counter()
    prov = provider or QdcDuckDbPanelProvider()

    # Load template config if template_id supplied and preprocess_config not explicitly passed
    if preprocess_config is None and template_id:
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT config_json FROM quant_preprocess_template_v1 WHERE template_id = ?",
                (template_id,),
            ).fetchone()
            if row:
                preprocess_config = json.loads(row["config_json"] or "{}")
        finally:
            conn.close()

    pp_cfg = (
        preprocess_config
        if isinstance(preprocess_config, PreprocessConfig)
        else PreprocessConfig.model_validate(preprocess_config or {})
    )

    if factor_df is None:
        if not factor_id:
            raise ValueError("Either factor_id or factor_df must be provided")
        factor_df = load_factor_values(
            factor_id,
            version=factor_version,
            config=prov.config,
            start_date=start_date,
            end_date=end_date,
        )

    eff_horizons = sorted(set(int(h) for h in horizons if int(h) >= 1) | {max(1, int(primary_horizon))})
    req_cols = [
        "trade_day",
        "instrument_id",
        "hfq_close",
        "ret_1d",
        "market_cap",
        "amount_yuan",
        "listed_days",
        "is_st",
        "is_suspended",
        "is_limit_up",
        "is_limit_down",
        "is_one_word_limit_up",
        "is_one_word_limit_down",
        "is_tradable",
        "sw_l1_code",
        "sw_l1_name",
        "sw_l2_code",
    ]
    panel = prov.get_panel(
        start_date=start_date,
        end_date=end_date,
        universe=pp_cfg.universe_id,
        columns=req_cols,
    )

    # 1. Cross-sectional preprocessing
    processed, pp_report = preprocess_factor_panel(
        factor_df,
        panel,
        pp_cfg,
        provider=prov,
    )

    # 2. Forward returns (strictly computed post-preprocessing for evaluation only)
    fwd_df = _compute_forward_returns(panel, eff_horizons)
    eval_df = processed.join(fwd_df, on=["trade_day", "instrument_id"], how="left")

    prim_col = f"fwd_ret_{primary_horizon}"
    # 3. Primary IC & RankIC series + Newey-West t/p
    ic_df = _daily_ic_stats(eval_df, "factor_value", prim_col)
    ic_summary = _summarize_ic_df(ic_df, nw_lags=max(1, primary_horizon - 1) if primary_horizon > 1 else None)

    ic_series: list[dict[str, Any]] = []
    cum_ic = 0.0
    cum_ric = 0.0
    for row in ic_df.iter_rows(named=True):
        ic_v = float(row["ic"]) if row["ic"] is not None and np.isfinite(row["ic"]) else 0.0
        ric_v = float(row["rank_ic"]) if row["rank_ic"] is not None and np.isfinite(row["rank_ic"]) else 0.0
        cum_ic += ic_v
        cum_ric += ric_v
        ic_series.append(
            {
                "trade_day": str(row["trade_day"]),
                "ic": _safe_float(row["ic"]),
                "rank_ic": _safe_float(row["rank_ic"]),
                "cum_ic": round(cum_ic, 6),
                "cum_rank_ic": round(cum_ric, 6),
                "n_stocks": int(row["n_stocks"]),
            }
        )

    # 4. Multi-horizon IC decay (1/3/5/10/20/60)
    horizon_decay: list[dict[str, Any]] = []
    for h in eff_horizons:
        h_ic = ic_df if h == primary_horizon else _daily_ic_stats(eval_df, "factor_value", f"fwd_ret_{h}")
        h_sum = _summarize_ic_df(h_ic, nw_lags=max(1, h - 1) if h > 1 else None)
        horizon_decay.append({"horizon_days": h, **h_sum})

    # 5. Stratified quantile NAV (EW & VW), monotonicity MR, turnover & 0-30bps cost decay
    quantile_res = _compute_quantile_nav_and_turnover(
        eval_df,
        ret_col=prim_col,
        n_quantiles=max(2, int(n_quantiles)),
        cost_bps_list=cost_bps_list,
    )

    # 6. Autocorrelation & half-life
    autocorr = _compute_factor_autocorrelation(processed)

    # 7. Serendipity Market Environment Thermometer regime slicing
    regime_df = prov.get_market_regime_series(start_date=start_date, end_date=end_date)
    regime_slices = _compute_regime_slicing(ic_df, quantile_res, regime_df)

    # 8. Market-cap tier & Shenwan L1 industry IC heatmap
    size_heatmap, industry_heatmap = _compute_size_and_industry_heatmaps(eval_df, ret_col=prim_col)
    extreme_samples = _extract_extreme_samples(eval_df, ret_col=prim_col, top_n=10)

    # 9. ADR-19 Sample-Adequacy Guard
    valid_days = int(ic_summary["valid_days"])
    sample_guard = classify_sample_adequacy(valid_days)

    eff_start = str(ic_df["trade_day"].min()) if not ic_df.is_empty() else (start_date or "")
    eff_end = str(ic_df["trade_day"].max()) if not ic_df.is_empty() else (end_date or "")
    eval_run_id = f"feval_{uuid.uuid4().hex[:12]}"
    elapsed = round(perf_counter() - t0, 3)

    result: dict[str, Any] = {
        "eval_run_id": eval_run_id,
        "factor_id": factor_id or "adhoc",
        "factor_version": factor_version or "v1",
        "universe_id": pp_cfg.universe_id,
        "template_id": template_id,
        "start_date": eff_start,
        "end_date": eff_end,
        "primary_horizon": primary_horizon,
        "trading_days": valid_days,
        "sample_adequacy": sample_guard["level"],
        "sample_adequacy_detail": sample_guard,
        "preprocessing": pp_report,
        "ic_summary": ic_summary,
        "ic_series": ic_series,
        "horizon_decay": horizon_decay,
        "quantiles": quantile_res,
        "autocorrelation": autocorr,
        "regime_slices": regime_slices,
        "size_ic_heatmap": size_heatmap,
        "industry_ic_heatmap": industry_heatmap,
        "extreme_samples": extreme_samples,
        "elapsed_seconds": elapsed,
        "created_at": utc_now_iso(),
    }

    if persist_run and factor_id:
        conn = get_conn()
        try:
            exists = conn.execute(
                "SELECT active_version FROM quant_factor_v1 WHERE factor_id = ?", (factor_id,)
            ).fetchone()
            if exists is not None:
                eff_ver = factor_version or str(exists["active_version"] or "v1")
                compact_summary = {
                    "ic_summary": ic_summary,
                    "horizon_decay": horizon_decay,
                    "monotonicity": quantile_res["monotonicity"],
                    "cost_decay": quantile_res["cost_decay"],
                    "autocorrelation": autocorr,
                    "regime_slices": regime_slices,
                    "sample_adequacy_detail": sample_guard,
                    "preprocessing": pp_report,
                    "elapsed_seconds": elapsed,
                }
                conn.execute(
                    """
                    INSERT INTO quant_factor_eval_run_v1 (
                        eval_run_id, factor_id, factor_version, universe_id, template_id,
                        start_date, end_date, trading_days, sample_adequacy,
                        ic_mean, rank_ic_mean, rank_icir, nw_t_stat, nw_p_value,
                        monotonicity_score, top_turnover_mean, summary_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        eval_run_id,
                        factor_id,
                        eff_ver,
                        pp_cfg.universe_id,
                        template_id,
                        eff_start,
                        eff_end,
                        valid_days,
                        sample_guard["level"],
                        ic_summary["ic_mean"],
                        ic_summary["rank_ic_mean"],
                        ic_summary["rank_icir"],
                        ic_summary["rank_ic_nw_t"],
                        ic_summary["rank_ic_nw_p"],
                        quantile_res["monotonicity"]["score"],
                        quantile_res["turnover"]["top_mean"],
                        json.dumps(compact_summary, ensure_ascii=False),
                        result["created_at"],
                    ),
                )
                conn.commit()
        finally:
            conn.close()

    return result


def compute_factor_correlation_matrix(
    factor_ids: Sequence[str],
    *,
    provider: QdcDuckDbPanelProvider | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    max_sample_days: int = 60,
) -> dict[str, Any]:
    """Compute pairwise mean daily cross-sectional Spearman Rank correlation matrix across factors."""
    prov = provider or QdcDuckDbPanelProvider()
    fids = [str(f).strip() for f in factor_ids if str(f).strip()]
    if len(fids) < 2:
        raise ValueError("At least 2 factor_ids are required to compute a correlation matrix")

    frames: dict[str, pl.DataFrame] = {}
    all_days: set[str] | None = None
    for fid in fids:
        df = load_factor_values(fid, config=prov.config, start_date=start_date, end_date=end_date)
        frames[fid] = df
        days_here = set(df["trade_day"].unique().to_list())
        all_days = days_here if all_days is None else (all_days & days_here)

    common_days = sorted(all_days or [])
    if len(common_days) > max_sample_days:
        step = max(1, len(common_days) // max_sample_days)
        sample_days = common_days[::step][:max_sample_days]
    else:
        sample_days = common_days

    ranked: dict[str, pl.DataFrame] = {}
    for fid in fids:
        ranked[fid] = (
            frames[fid]
            .filter(pl.col("trade_day").is_in(sample_days) & pl.col("raw_value").is_finite())
            .with_columns(pl.col("raw_value").rank(method="average").over("trade_day").alias(f"rk_{fid}"))
            .select(["trade_day", "instrument_id", f"rk_{fid}"])
        )

    n = len(fids)
    mat: list[list[float | None]] = [[1.0 if i == j else None for j in range(n)] for i in range(n)]
    pairs: list[dict[str, Any]] = []
    for i in range(n):
        for j in range(i + 1, n):
            fi, fj = fids[i], fids[j]
            joined = ranked[fi].join(ranked[fj], on=["trade_day", "instrument_id"], how="inner")
            if joined.height >= 10:
                daily = (
                    joined.group_by("trade_day")
                    .agg(pl.corr(f"rk_{fi}", f"rk_{fj}").alias("r"), pl.len().alias("cnt"))
                    .filter((pl.col("cnt") >= 5) & pl.col("r").is_finite())
                )
                corr_val = _safe_float(daily["r"].mean()) if not daily.is_empty() else None
            else:
                corr_val = None
            mat[i][j] = corr_val
            mat[j][i] = corr_val
            pairs.append({"factor_a": fi, "factor_b": fj, "rank_corr": corr_val})

    return {
        "factors": fids,
        "sample_days": len(sample_days),
        "matrix": mat,
        "pairs": pairs,
    }
