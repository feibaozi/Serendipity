"""Adaptive Objective Evaluation Engine for Quant Studio (SOP AE2).

Pure read-only, deterministic, 0-LLM evaluation blocks:
1. ``compute_benchmark_comparison``: same-period benchmark Sharpe/DD/Calmar & relative deltas.
2. ``compute_historical_regime_scores``: objective grading across all 9 main cycles + 3 stress
   windows + user custom regimes from ``regime_archive.py``.
3. ``compute_era_slices``: modern_era_2019_plus (R03-R09), guojiutiao_era_2024_plus (R07-R09),
   and mandatory full_period_stress transparency block.
4. ``build_scenario_portrait``: fuses regime clearance badges + 5-tier thermometer regimes +
   suggested_role + era_divergence_note.
5. ``compute_portfolio_complementarity``: read-only correlation & 20% blend marginal Sharpe/DD
   impact against current validated / production_paper curated flagship & core legs.
6. ``ensure_adaptive_eval_on_detail``: on-the-fly read-only enrichment for historical backtests.

Red Lines:
- writes_performed = False, llm_calls = 0
- ADR-01 (zero lookahead), ADR-02 (missing -> None, never zero-fill), ADR-19 (short-sample honest).
"""
from __future__ import annotations

from datetime import date
import json
import logging
import math
from typing import Any

import numpy as np
import polars as pl

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.regime_archive import (
    compute_equity_slice_on_window,
    list_regime_archive,
    load_benchmark_returns_readonly,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

def _ensure_benchmark_columns(
    equity_df: pl.DataFrame,
    *,
    benchmark_code: str = "000300.XSHG",
    quant_config: QuantStudioConfig | None = None,
) -> tuple[pl.DataFrame, bool]:
    """Return (df_with_benchmark, has_real_benchmark) strictly in-memory & read-only."""
    if equity_df.is_empty() or "trade_day" not in equity_df.columns:
        return equity_df, False

    has_real = False
    if "benchmark_nav" in equity_df.columns:
        bnav = equity_df["benchmark_nav"].to_numpy().astype(np.float64)
        fin = bnav[np.isfinite(bnav)]
        if len(fin) >= 2 and float(np.max(fin) - np.min(fin)) > 1e-6:
            has_real = True

    if has_real:
        if "benchmark_return" not in equity_df.columns:
            bnav = equity_df["benchmark_nav"].to_numpy().astype(np.float64)
            bret = np.concatenate([[0.0], np.diff(bnav) / np.maximum(bnav[:-1], 1e-12)])
            return equity_df.with_columns(pl.Series("benchmark_return", bret)), True
        return equity_df, True

    # Flat 1.0 or missing benchmark_nav -> backfill read-only from QDC / qdc_market.sqlite
    td_list = [str(d) for d in equity_df["trade_day"].to_list()]
    ret_map = load_benchmark_returns_readonly(
        benchmark_code, td_list, quant_config=quant_config
    )
    if ret_map is None:
        return equity_df, False

    b_daily = np.array([ret_map.get(td, 0.0) for td in td_list], dtype=np.float64)
    b_curve = np.cumprod(1.0 + b_daily)
    enriched = equity_df.with_columns(
        [
            pl.Series("benchmark_nav", b_curve),
            pl.Series("benchmark_return", b_daily),
        ]
    )
    return enriched, True


def _series_metrics(
    nav: np.ndarray,
    daily_ret: np.ndarray,
    *,
    risk_free_rate: float = 0.02,
) -> dict[str, float | None]:
    n = len(nav)
    if n < 2:
        return {
            "total_return": None,
            "annual_return": None,
            "volatility_annual": None,
            "sharpe": None,
            "max_drawdown": None,
            "calmar": None,
        }
    total_ret = float(nav[-1] / max(float(nav[0]), 1e-12) - 1.0)
    years = max(n / 252.0, 1.0 / 252.0)
    ann_ret = float((1.0 + total_ret) ** (1.0 / years) - 1.0) if (1.0 + total_ret) > 0 else -1.0

    fin_r = daily_ret[np.isfinite(daily_ret)]
    rf_daily = float(risk_free_rate) / 252.0
    if len(fin_r) >= 2 and float(np.std(fin_r, ddof=1)) > 1e-12:
        std_d = float(np.std(fin_r, ddof=1))
        vol_ann: float | None = float(std_d * math.sqrt(252.0))
        sharpe: float | None = float(((float(np.mean(fin_r)) - rf_daily) / std_d) * math.sqrt(252.0))
    else:
        vol_ann = None
        sharpe = None

    peaks = np.maximum.accumulate(nav)
    dds = np.where(peaks > 0, (nav / peaks) - 1.0, 0.0)
    max_dd = float(np.min(dds))
    calmar: float | None = float(ann_ret / abs(max_dd)) if abs(max_dd) > 1e-9 else None

    return {
        "total_return": total_ret,
        "annual_return": ann_ret,
        "volatility_annual": vol_ann,
        "sharpe": sharpe,
        "max_drawdown": max_dd,
        "calmar": calmar,
    }


def _positive_year_ratio(trade_days: list[str], nav: np.ndarray) -> float | None:
    if len(trade_days) < 2:
        return None
    by_year: dict[str, list[int]] = {}
    for idx, td in enumerate(trade_days):
        by_year.setdefault(td[:4], []).append(idx)
    if not by_year:
        return None
    pos = 0
    total = 0
    for yr in sorted(by_year.keys()):
        idxs = by_year[yr]
        if len(idxs) < 2:
            continue
        first_idx = idxs[0]
        base = float(nav[first_idx - 1]) if first_idx > 0 else float(nav[first_idx])
        ret = float(nav[idxs[-1]] / max(base, 1e-12) - 1.0)
        total += 1
        if ret > 0.0:
            pos += 1
    return round(pos / total, 4) if total > 0 else None


# ---------------------------------------------------------------------------
# 1. Benchmark Comparison Block (SOP §3.1)
# ---------------------------------------------------------------------------

def compute_benchmark_comparison(
    equity_df: pl.DataFrame,
    *,
    risk_free_rate: float = 0.02,
    benchmark_code: str = "000300.XSHG",
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Compute same-period benchmark metrics and relative drawdown/Sharpe/Calmar deltas."""
    if equity_df.is_empty() or equity_df.height < 2:
        return {
            "benchmark_code": benchmark_code,
            "has_real_benchmark": False,
            "benchmark_annual_return": None,
            "benchmark_volatility_annual": None,
            "benchmark_sharpe": None,
            "benchmark_max_drawdown": None,
            "benchmark_calmar": None,
            "drawdown_ratio": None,
            "sharpe_delta": None,
            "calmar_delta": None,
            "positive_year_ratio": None,
        }

    df, has_real_bench = _ensure_benchmark_columns(
        equity_df.sort("trade_day"),
        benchmark_code=benchmark_code,
        quant_config=quant_config,
    )
    nav = df["nav"].to_numpy().astype(np.float64)
    daily_ret = (
        df["daily_return"].to_numpy().astype(np.float64)
        if "daily_return" in df.columns
        else np.concatenate([[0.0], np.diff(nav) / np.maximum(nav[:-1], 1e-12)])
    )
    trade_days = [str(d) for d in df["trade_day"].to_list()]
    sm = _series_metrics(nav, daily_ret, risk_free_rate=risk_free_rate)
    pos_yr = _positive_year_ratio(trade_days, nav)

    if not has_real_bench:
        return {
            "benchmark_code": benchmark_code,
            "has_real_benchmark": False,
            "benchmark_annual_return": None,
            "benchmark_volatility_annual": None,
            "benchmark_sharpe": None,
            "benchmark_max_drawdown": None,
            "benchmark_calmar": None,
            "drawdown_ratio": None,
            "sharpe_delta": None,
            "calmar_delta": None,
            "positive_year_ratio": pos_yr,
        }

    bnav = df["benchmark_nav"].to_numpy().astype(np.float64)
    bret = df["benchmark_return"].to_numpy().astype(np.float64)
    bm = _series_metrics(bnav, bret, risk_free_rate=risk_free_rate)

    dd_ratio: float | None = None
    if sm["max_drawdown"] is not None and bm["max_drawdown"] is not None and abs(bm["max_drawdown"]) > 1e-9:
        dd_ratio = round(abs(sm["max_drawdown"]) / max(abs(bm["max_drawdown"]), 0.01), 4)

    sharpe_delta = (
        round(sm["sharpe"] - bm["sharpe"], 4)
        if (sm["sharpe"] is not None and bm["sharpe"] is not None)
        else None
    )
    calmar_delta = (
        round(sm["calmar"] - bm["calmar"], 4)
        if (sm["calmar"] is not None and bm["calmar"] is not None)
        else None
    )

    return {
        "benchmark_code": benchmark_code,
        "has_real_benchmark": True,
        "benchmark_annual_return": round(bm["annual_return"], 6) if bm["annual_return"] is not None else None,
        "benchmark_volatility_annual": round(bm["volatility_annual"], 6) if bm["volatility_annual"] is not None else None,
        "benchmark_sharpe": round(bm["sharpe"], 4) if bm["sharpe"] is not None else None,
        "benchmark_max_drawdown": round(bm["max_drawdown"], 6) if bm["max_drawdown"] is not None else None,
        "benchmark_calmar": round(bm["calmar"], 4) if bm["calmar"] is not None else None,
        "drawdown_ratio": dd_ratio,
        "sharpe_delta": sharpe_delta,
        "calmar_delta": calmar_delta,
        "positive_year_ratio": pos_yr,
    }


# ---------------------------------------------------------------------------
# 2. Historical Regime Clearance Scores (SOP §3.2)
# ---------------------------------------------------------------------------

def compute_historical_regime_scores(
    equity_df: pl.DataFrame,
    *,
    risk_free_rate: float = 0.02,
    benchmark_code: str = "000300.XSHG",
    quant_config: QuantStudioConfig | None = None,
) -> list[dict[str, Any]]:
    """Score equity_df across all built-in + user custom regimes with sufficient overlap."""
    if equity_df.is_empty() or equity_df.height < 5:
        return []
    cfg = quant_config or get_quant_config()
    df, _ = _ensure_benchmark_columns(
        equity_df.sort("trade_day"),
        benchmark_code=benchmark_code,
        quant_config=cfg,
    )
    archive = list_regime_archive(quant_config=cfg, include_fingerprints=False)

    results: list[dict[str, Any]] = []
    for reg in archive["items"]:
        sd = str(reg["start_date"])
        ed = str(reg["end_date"])
        kind = str(reg.get("kind") or "main_cycle")
        tone = str(reg.get("market_tone") or "sideways")
        try:
            cal_days = (date.fromisoformat(ed) - date.fromisoformat(sd)).days
        except ValueError:
            continue
        min_days = 5 if (kind == "stress_window" or cal_days < 40) else 20
        sl = compute_equity_slice_on_window(
            df,
            sd,
            ed,
            risk_free_rate=risk_free_rate,
            market_tone=tone,
            kind=kind,
            min_days=min_days,
            benchmark_code=benchmark_code,
            quant_config=cfg,
        )
        if sl is None:
            continue
        results.append(
            {
                "regime_id": reg["regime_id"],
                "name": reg["name"],
                "short_label": reg.get("short_label") or reg["name"][:14],
                "kind": kind,
                "era_group": reg.get("era_group") or "custom",
                "market_tone": tone,
                "built_in": bool(reg.get("built_in", False)),
                "start_date": sd,
                "end_date": ed,
                **sl,
            }
        )
    return results


# ---------------------------------------------------------------------------
# 3. Dual-Era Slices & Mandatory Full-Period Stress Block (SOP §3.2)
# ---------------------------------------------------------------------------

def _compute_era_window(
    df: pl.DataFrame,
    *,
    era_key: str,
    label: str,
    start_date: str,
    risk_free_rate: float,
    has_real_bench: bool,
) -> dict[str, Any] | None:
    sub = df.filter(pl.col("trade_day") >= start_date).sort("trade_day")
    n = sub.height
    if n < 20:
        return None
    nav = sub["nav"].to_numpy().astype(np.float64)
    daily_ret = (
        sub["daily_return"].to_numpy().astype(np.float64)
        if "daily_return" in sub.columns
        else np.concatenate([[0.0], np.diff(nav) / np.maximum(nav[:-1], 1e-12)])
    )
    trade_days = [str(d) for d in sub["trade_day"].to_list()]
    sm = _series_metrics(nav, daily_ret, risk_free_rate=risk_free_rate)
    pos_yr = _positive_year_ratio(trade_days, nav)

    bm: dict[str, float | None] = {
        "total_return": None,
        "annual_return": None,
        "sharpe": None,
        "max_drawdown": None,
    }
    if has_real_bench and "benchmark_nav" in sub.columns and "benchmark_return" in sub.columns:
        bnav = sub["benchmark_nav"].to_numpy().astype(np.float64)
        bret = sub["benchmark_return"].to_numpy().astype(np.float64)
        bm = _series_metrics(bnav, bret, risk_free_rate=risk_free_rate)

    excess_ret = (
        round(sm["total_return"] - bm["total_return"], 6)
        if (sm["total_return"] is not None and bm["total_return"] is not None)
        else None
    )
    ann_excess = (
        round(sm["annual_return"] - bm["annual_return"], 6)
        if (sm["annual_return"] is not None and bm["annual_return"] is not None)
        else None
    )
    sharpe_delta = (
        round(sm["sharpe"] - bm["sharpe"], 4)
        if (sm["sharpe"] is not None and bm["sharpe"] is not None)
        else None
    )
    dd_ratio = (
        round(abs(sm["max_drawdown"]) / max(abs(bm["max_drawdown"]), 0.01), 4)
        if (sm["max_drawdown"] is not None and bm["max_drawdown"] is not None and abs(bm["max_drawdown"]) > 1e-9)
        else None
    )

    return {
        "era_key": era_key,
        "label": label,
        "start_date": trade_days[0],
        "end_date": trade_days[-1],
        "trading_days": int(n),
        "strategy_return": round(sm["total_return"], 6) if sm["total_return"] is not None else None,
        "annual_return": round(sm["annual_return"], 6) if sm["annual_return"] is not None else None,
        "benchmark_return": round(bm["total_return"], 6) if bm["total_return"] is not None else None,
        "benchmark_annual_return": round(bm["annual_return"], 6) if bm["annual_return"] is not None else None,
        "excess_return": excess_ret,
        "annual_excess_return": ann_excess,
        "sharpe": round(sm["sharpe"], 4) if sm["sharpe"] is not None else None,
        "benchmark_sharpe": round(bm["sharpe"], 4) if bm["sharpe"] is not None else None,
        "sharpe_delta": sharpe_delta,
        "max_drawdown": round(sm["max_drawdown"], 6) if sm["max_drawdown"] is not None else None,
        "benchmark_max_drawdown": round(bm["max_drawdown"], 6) if bm["max_drawdown"] is not None else None,
        "drawdown_ratio": dd_ratio,
        "calmar": round(sm["calmar"], 4) if sm["calmar"] is not None else None,
        "positive_year_ratio": pos_yr,
    }


def compute_era_slices(
    equity_df: pl.DataFrame,
    *,
    risk_free_rate: float = 0.02,
    benchmark_code: str = "000300.XSHG",
    historical_regime_scores: list[dict[str, Any]] | None = None,
    yearly_breakdown: list[dict[str, Any]] | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Compute modern_era_2019_plus, guojiutiao_era_2024_plus, and mandatory full_period_stress."""
    if equity_df.is_empty() or equity_df.height < 2:
        return {
            "modern_era_2019_plus": None,
            "guojiutiao_era_2024_plus": None,
            "full_period_stress": {
                "full_max_drawdown": None,
                "pre_2019_max_drawdown": None,
                "pre_2019_trading_days": 0,
                "worst_year": None,
                "worst_regime": None,
                "has_severe_full_drawdown": False,
            },
        }

    df, has_real_bench = _ensure_benchmark_columns(
        equity_df.sort("trade_day"),
        benchmark_code=benchmark_code,
        quant_config=quant_config,
    )
    modern = _compute_era_window(
        df,
        era_key="modern_era_2019_plus",
        label="2019+ 注册制现代窗（R03–R09）",
        start_date="2019-01-01",
        risk_free_rate=risk_free_rate,
        has_real_bench=has_real_bench,
    )
    guojiutiao = _compute_era_window(
        df,
        era_key="guojiutiao_era_2024_plus",
        label="2024+ 新国九条时代（R07–R09）",
        start_date="2024-01-01",
        risk_free_rate=risk_free_rate,
        has_real_bench=has_real_bench,
    )

    nav_full = df["nav"].to_numpy().astype(np.float64)
    peaks_full = np.maximum.accumulate(nav_full)
    full_max_dd = float(np.min(np.where(peaks_full > 0, (nav_full / peaks_full) - 1.0, 0.0)))

    pre_df = df.filter(pl.col("trade_day") < "2019-01-01")
    pre_days = int(pre_df.height)
    pre_max_dd: float | None = None
    if pre_days >= 2:
        pre_nav = pre_df["nav"].to_numpy().astype(np.float64)
        pre_peaks = np.maximum.accumulate(pre_nav)
        pre_max_dd = round(
            float(np.min(np.where(pre_peaks > 0, (pre_nav / pre_peaks) - 1.0, 0.0))),
            6,
        )

    # Worst calendar year
    worst_year: dict[str, Any] | None = None
    if yearly_breakdown:
        valid_years = [y for y in yearly_breakdown if y.get("strategy_return") is not None]
        if valid_years:
            wy = min(valid_years, key=lambda y: float(y["strategy_return"]))
            worst_year = {
                "year": str(wy["year"]),
                "strategy_return": wy.get("strategy_return"),
                "benchmark_return": wy.get("benchmark_return"),
                "max_drawdown": wy.get("max_drawdown"),
            }
    else:
        tds = [str(d) for d in df["trade_day"].to_list()]
        by_yr: dict[str, list[int]] = {}
        for i, td in enumerate(tds):
            by_yr.setdefault(td[:4], []).append(i)
        yr_rows = []
        for yr, idxs in sorted(by_yr.items()):
            if len(idxs) < 2:
                continue
            b = float(nav_full[idxs[0] - 1]) if idxs[0] > 0 else float(nav_full[idxs[0]])
            sret = float(nav_full[idxs[-1]] / max(b, 1e-12) - 1.0)
            p = np.maximum.accumulate(nav_full[idxs])
            mdd = float(np.min(np.where(p > 0, (nav_full[idxs] / p) - 1.0, 0.0)))
            yr_rows.append({"year": yr, "strategy_return": round(sret, 6), "max_drawdown": round(mdd, 6)})
        if yr_rows:
            worst_year = min(yr_rows, key=lambda y: float(y["strategy_return"]))

    # Worst regime
    worst_regime: dict[str, Any] | None = None
    if historical_regime_scores:
        wr = min(
            historical_regime_scores,
            key=lambda r: (float(r.get("max_drawdown") or 0.0), float(r.get("strategy_return") or 0.0)),
        )
        worst_regime = {
            "regime_id": wr["regime_id"],
            "name": wr["name"],
            "short_label": wr.get("short_label") or wr["name"][:14],
            "strategy_return": wr.get("strategy_return"),
            "excess_return": wr.get("excess_return"),
            "max_drawdown": wr.get("max_drawdown"),
            "grade": wr.get("grade"),
        }

    return {
        "modern_era_2019_plus": modern,
        "guojiutiao_era_2024_plus": guojiutiao,
        "full_period_stress": {
            "full_max_drawdown": round(full_max_dd, 6),
            "pre_2019_max_drawdown": pre_max_dd,
            "pre_2019_trading_days": pre_days,
            "worst_year": worst_year,
            "worst_regime": worst_regime,
            "has_severe_full_drawdown": bool(full_max_dd < -0.30),
        },
    }


# ---------------------------------------------------------------------------
# 4. Scenario Portrait (SOP §3.3.1)
# ---------------------------------------------------------------------------

def build_scenario_portrait(
    *,
    historical_regime_scores: list[dict[str, Any]],
    regime_breakdown: list[dict[str, Any]] | None = None,
    era_slices: dict[str, Any] | None = None,
    benchmark_comparison: dict[str, Any] | None = None,
    kpis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Synthesize regime clearance badges, 5-tier thermometer strengths, suggested role & era divergence."""
    proven_badges: list[dict[str, Any]] = []
    fail_badges: list[dict[str, Any]] = []
    excel_count = 0
    pass_count = 0
    weak_count = 0
    fail_count = 0

    for r in historical_regime_scores:
        g = str(r.get("grade") or "weak")
        short = str(r.get("short_label") or r.get("name") or r["regime_id"])
        if g == "excel":
            excel_count += 1
            proven_badges.append(
                {
                    "regime_id": r["regime_id"],
                    "label": f"{short}🏆",
                    "name": r["name"],
                    "kind": r["kind"],
                    "grade": g,
                    "strategy_return": r.get("strategy_return"),
                    "excess_return": r.get("excess_return"),
                    "drawdown_ratio": r.get("drawdown_ratio"),
                }
            )
        elif g == "pass":
            pass_count += 1
        elif g == "fail":
            fail_count += 1
            fail_badges.append(
                {
                    "regime_id": r["regime_id"],
                    "label": f"{short}✕",
                    "name": r["name"],
                    "kind": r["kind"],
                    "grade": g,
                    "strategy_return": r.get("strategy_return"),
                    "excess_return": r.get("excess_return"),
                    "max_drawdown": r.get("max_drawdown"),
                }
            )
        else:
            weak_count += 1

    # 5-tier daily thermometer best / weak regimes
    best_therm: list[str] = []
    weak_therm: list[str] = []
    if regime_breakdown:
        valid_rb = [
            x for x in regime_breakdown
            if isinstance(x, dict) and int(x.get("trading_days") or 0) >= 10
        ]

        def _rb_score(x: dict[str, Any]) -> float:
            if x.get("sharpe") is not None:
                return float(x["sharpe"])
            if x.get("excess_annual_return") is not None:
                return float(x["excess_annual_return"])
            if x.get("strategy_annual_return") is not None:
                return float(x["strategy_annual_return"])
            return float(x.get("annual_return") or 0.0)

        sorted_rb = sorted(valid_rb, key=_rb_score, reverse=True)
        for item in sorted_rb:
            label = str(item.get("regime_label") or item.get("label") or item.get("regime") or "").strip()
            sh = float(item["sharpe"]) if item.get("sharpe") is not None else None
            ar_raw = (
                item.get("strategy_annual_return")
                if item.get("strategy_annual_return") is not None
                else item.get("annual_return")
            )
            ar = float(ar_raw) if ar_raw is not None else 0.0
            exc = float(item["excess_annual_return"]) if item.get("excess_annual_return") is not None else 0.0
            if not label:
                continue
            if (sh is not None and sh >= 0.5) or ar >= 0.08 or exc >= 0.06:
                if len(best_therm) < 2 and label not in best_therm:
                    best_therm.append(label)
        for item in reversed(sorted_rb):
            label = str(item.get("regime_label") or item.get("label") or item.get("regime") or "").strip()
            sh = float(item["sharpe"]) if item.get("sharpe") is not None else None
            ar_raw = (
                item.get("strategy_annual_return")
                if item.get("strategy_annual_return") is not None
                else item.get("annual_return")
            )
            ar = float(ar_raw) if ar_raw is not None else 0.0
            exc = float(item["excess_annual_return"]) if item.get("excess_annual_return") is not None else 0.0
            if not label or label in best_therm:
                continue
            if (sh is not None and sh < 0.0) or (ar < -0.05 and exc <= 0.0) or exc < -0.08:
                if len(weak_therm) < 2 and label not in weak_therm:
                    weak_therm.append(label)

    # Determine suggested_role
    bc = benchmark_comparison or {}
    es = era_slices or {}
    modern = es.get("modern_era_2019_plus") or {}
    full_stress = es.get("full_period_stress") or {}
    kpi_map = kpis or {}

    full_dd = full_stress.get("full_max_drawdown")
    if full_dd is None:
        full_dd = kpi_map.get("max_drawdown")
    full_sharpe = kpi_map.get("sharpe_annual")
    full_dd_ratio = bc.get("drawdown_ratio")
    full_sh_delta = bc.get("sharpe_delta")

    bear_scores = [
        r for r in historical_regime_scores
        if r.get("market_tone") in ("bear", "stress") or r.get("kind") == "stress_window"
    ]
    bull_scores = [r for r in historical_regime_scores if r.get("market_tone") == "bull"]
    bear_excels = sum(1 for r in bear_scores if r.get("grade") == "excel")
    bull_weaks = sum(1 for r in bull_scores if r.get("grade") in ("weak", "fail"))

    core_ok = (
        (full_dd_ratio is not None and full_dd_ratio <= 0.65)
        or (full_dd is not None and abs(float(full_dd)) <= 0.20)
    ) and (
        full_sh_delta is not None and full_sh_delta >= 0.35
    ) and (
        full_sharpe is None or float(full_sharpe) >= 0.45
    )

    mod_sh_delta = modern.get("sharpe_delta")
    mod_ann_ex = modern.get("annual_excess_return")
    mod_dd_ratio = modern.get("drawdown_ratio")
    mod_dd = modern.get("max_drawdown")
    satellite_ok = (
        (mod_sh_delta is not None and mod_sh_delta >= 0.35)
        or (mod_ann_ex is not None and mod_ann_ex >= 0.05)
    ) and (
        (mod_dd_ratio is not None and mod_dd_ratio <= 0.85)
        or (mod_dd is not None and abs(float(mod_dd)) <= 0.25)
    )

    stress_fails = sum(
        1 for r in historical_regime_scores
        if r.get("kind") == "stress_window" and r.get("grade") == "fail"
    )
    is_defensive_dd = (
        (full_dd_ratio is not None and full_dd_ratio <= 0.65)
        or (full_dd is not None and abs(float(full_dd)) <= 0.28)
    )

    if core_ok:
        suggested_role = "core"
        suggested_role_label = "🛡️ 核心压舱石"
    elif bear_excels >= 2 and bull_weaks >= 1 and is_defensive_dd and stress_fails == 0:
        suggested_role = "hedge"
        suggested_role_label = "🧯 熊市防盾 / 对冲腿"
    elif satellite_ok:
        suggested_role = "satellite"
        suggested_role_label = "🎯 卫星 / 场景战术"
    else:
        suggested_role = "observe"
        suggested_role_label = "🔍 观察待打磨"

    # Era divergence note
    pre_dd = full_stress.get("pre_2019_max_drawdown")
    era_divergence_note: str | None = None
    if pre_dd is not None and pre_dd < -0.28 and satellite_ok and not core_ok:
        era_divergence_note = (
            f"存在明显跨制度断层：2019年前核准制/去杠杆阶段最大回撤达 {pre_dd * 100:.1f}%，"
            f"但2019+注册制现代窗表现稳健（回撤 {float(mod_dd or 0.0) * 100:.1f}%），更适合作为卫星/场景战术腿并严控仓位上限。"
        )
    elif (
        es.get("guojiutiao_era_2024_plus")
        and modern
        and es["guojiutiao_era_2024_plus"].get("sharpe") is not None
        and modern.get("sharpe") is not None
        and (float(es["guojiutiao_era_2024_plus"]["sharpe"]) - float(modern["sharpe"])) <= -0.50
    ):
        era_divergence_note = (
            "近两年新国九条时代（2024+）夏普较2019+现代窗明显回落，需重点排查微盘流动性或风格衰减风险。"
        )
    elif core_ok and full_stress.get("has_severe_full_drawdown"):
        era_divergence_note = (
            f"虽然相对基准超额与夏普达标，但全周期曾出现 {float(full_dd or 0.0) * 100:.1f}% 深度回撤，建议搭配防盾或择时保护。"
        )

    return {
        "suggested_role": suggested_role,
        "suggested_role_label": suggested_role_label,
        "proven_regime_badges": proven_badges,
        "fail_regime_badges": fail_badges,
        "regime_summary": {
            "total": len(historical_regime_scores),
            "excel": excel_count,
            "pass": pass_count,
            "weak": weak_count,
            "fail": fail_count,
        },
        "best_regimes": best_therm,
        "weak_regimes": weak_therm,
        "era_divergence_note": era_divergence_note,
    }


# ---------------------------------------------------------------------------
# 5. Curated Portfolio Complementarity Radar (SOP §3.3.2)
# ---------------------------------------------------------------------------

def compute_portfolio_complementarity(
    equity_df: pl.DataFrame,
    *,
    current_run_id: str | None = None,
    current_strategy_id: str | None = None,
    current_pod_run_ids: list[str] | None = None,
    risk_free_rate: float = 0.02,
    blend_weight: float = 0.20,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Read-only correlation & 20% blend marginal Sharpe/DD impact vs curated flagship & core legs."""
    cfg = quant_config or get_quant_config()
    if equity_df.is_empty() or equity_df.height < 30 or "trade_day" not in equity_df.columns:
        return {
            "verdict": "insufficient_sample",
            "verdict_label": "样本不足",
            "flagship_strategy_id": None,
            "flagship_strategy_name": None,
            "blend_weight": blend_weight,
            "marginal_sharpe_delta": None,
            "marginal_dd_delta": None,
            "max_correlation": None,
            "peers": [],
            "writes_performed": False,
            "llm_calls": 0,
        }

    cand_df = equity_df.sort("trade_day")
    if "daily_return" not in cand_df.columns:
        cnav = cand_df["nav"].to_numpy().astype(np.float64)
        cret = np.concatenate([[0.0], np.diff(cnav) / np.maximum(cnav[:-1], 1e-12)])
        cand_df = cand_df.with_columns(pl.Series("daily_return", cret))
    cand_map: dict[str, float] = {
        str(td): float(r)
        for td, r in zip(cand_df["trade_day"].to_list(), cand_df["daily_return"].to_list())
        if r is not None and math.isfinite(float(r))
    }

    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT
                s.strategy_id,
                s.name,
                s.strategy_kind,
                s.status,
                s.source_metadata_json,
                r.run_id,
                r.lake_run_rel_dir,
                r.engine_type,
                r.created_at
            FROM quant_strategy_v1 s
            JOIN quant_backtest_run_v1 r ON r.strategy_id = s.strategy_id
            WHERE s.status IN ('validated', 'production_paper')
              AND r.status IN ('succeeded', 'completed')
            ORDER BY
                CASE WHEN s.strategy_kind = 'multi_pod' THEN 0 ELSE 1 END ASC,
                CASE WHEN s.status = 'production_paper' THEN 0 ELSE 1 END ASC,
                CASE WHEN r.engine_type = 'event_astock' THEN 0 ELSE 1 END ASC,
                r.created_at DESC
            """
        ).fetchall()
    finally:
        conn.close()

    # Detect whether the inspected strategy is itself the curated flagship Multi-Pod
    cur_is_flagship_mp = False
    for row in rows:
        if (
            current_strategy_id
            and str(row["strategy_id"]) == current_strategy_id
            and str(row["strategy_kind"] or "") == "multi_pod"
        ):
            cur_is_flagship_mp = True
            break

    child_run_set = {str(x) for x in (current_pod_run_ids or []) if x}

    # Keep latest run per curated strategy (excluding current strategy)
    peers: list[dict[str, Any]] = []
    seen_sids: set[str] = set()
    flagship_blend: dict[str, Any] | None = None

    for row in rows:
        sid = str(row["strategy_id"])
        if sid in seen_sids or (current_strategy_id and sid == current_strategy_id):
            continue
        if current_run_id and str(row["run_id"]) == current_run_id:
            continue
        rel = row["lake_run_rel_dir"] or f"runs/{row['run_id']}"
        eq_path = cfg.quant_lake_root / rel / "equity.parquet"
        if not eq_path.is_file():
            continue
        try:
            pdf = pl.read_parquet(eq_path).sort("trade_day")
        except Exception as exc:
            logger.warning(
                "[quant_studio.adaptive_eval] failed to read peer equity parquet %s: %s",
                eq_path,
                exc,
            )
            continue
        if pdf.height < 30 or "trade_day" not in pdf.columns:
            continue
        if "daily_return" not in pdf.columns and "nav" in pdf.columns:
            pnav = pdf["nav"].to_numpy().astype(np.float64)
            pret = np.concatenate([[0.0], np.diff(pnav) / np.maximum(pnav[:-1], 1e-12)])
            pdf = pdf.with_columns(pl.Series("daily_return", pret))
        if "daily_return" not in pdf.columns:
            continue

        peer_map = {
            str(td): float(r)
            for td, r in zip(pdf["trade_day"].to_list(), pdf["daily_return"].to_list())
            if r is not None and math.isfinite(float(r))
        }
        common_days = sorted(set(cand_map.keys()) & set(peer_map.keys()))
        if len(common_days) < 30:
            continue

        seen_sids.add(sid)
        c_arr = np.array([cand_map[d] for d in common_days], dtype=np.float64)
        p_arr = np.array([peer_map[d] for d in common_days], dtype=np.float64)

        if float(np.std(c_arr, ddof=1)) > 1e-12 and float(np.std(p_arr, ddof=1)) > 1e-12:
            corr: float | None = round(float(np.corrcoef(c_arr, p_arr)[0, 1]), 4)
        else:
            corr = None

        # Compute 80% peer + 20% candidate marginal impact
        w = float(blend_weight)
        b_arr = (1.0 - w) * p_arr + w * c_arr
        p_nav = np.cumprod(1.0 + p_arr)
        b_nav = np.cumprod(1.0 + b_arr)
        pm = _series_metrics(p_nav, p_arr, risk_free_rate=risk_free_rate)
        bm = _series_metrics(b_nav, b_arr, risk_free_rate=risk_free_rate)

        m_sh_delta = (
            round(bm["sharpe"] - pm["sharpe"], 4)
            if (bm["sharpe"] is not None and pm["sharpe"] is not None)
            else None
        )
        # Negative marginal_dd_delta means absolute drawdown REDUCED (improved)
        m_dd_delta = (
            round(abs(bm["max_drawdown"]) - abs(pm["max_drawdown"]), 6)
            if (bm["max_drawdown"] is not None and pm["max_drawdown"] is not None)
            else None
        )

        meta: dict[str, Any] = {}
        try:
            parsed = json.loads(row["source_metadata_json"] or "{}")
            if isinstance(parsed, dict):
                meta = parsed
        except Exception as exc:
            logger.warning(
                "[quant_studio.adaptive_eval] malformed source_metadata_json for strategy %s: %s",
                sid,
                exc,
            )
            meta = {}

        peer_entry = {
            "strategy_id": sid,
            "strategy_name": str(row["name"] or sid),
            "strategy_kind": str(row["strategy_kind"] or "declarative"),
            "status": str(row["status"]),
            "strategy_role": meta.get("strategy_role"),
            "run_id": str(row["run_id"]),
            "overlap_days": len(common_days),
            "correlation": corr,
            "peer_sharpe": round(pm["sharpe"], 4) if pm["sharpe"] is not None else None,
            "blend_sharpe": round(bm["sharpe"], 4) if bm["sharpe"] is not None else None,
            "marginal_sharpe_delta": m_sh_delta,
            "peer_max_drawdown": round(pm["max_drawdown"], 6) if pm["max_drawdown"] is not None else None,
            "blend_max_drawdown": round(bm["max_drawdown"], 6) if bm["max_drawdown"] is not None else None,
            "marginal_dd_delta": m_dd_delta,
        }
        peers.append(peer_entry)
        if flagship_blend is None:
            flagship_blend = peer_entry
        if len(peers) >= 8:
            break

    if not peers or flagship_blend is None:
        return {
            "verdict": "no_flagship_reference",
            "verdict_label": "暂无精选参照",
            "flagship_strategy_id": None,
            "flagship_strategy_name": None,
            "blend_weight": blend_weight,
            "marginal_sharpe_delta": None,
            "marginal_dd_delta": None,
            "max_correlation": None,
            "peers": [],
            "writes_performed": False,
            "llm_calls": 0,
        }

    valid_corrs = [float(p["correlation"]) for p in peers if p["correlation"] is not None]
    max_corr = round(max(valid_corrs), 4) if valid_corrs else None

    if cur_is_flagship_mp:
        # Inspecting the curated flagship Multi-Pod itself: do not mislabel as redundant with its own child pods
        non_child_peers = [p for p in peers if str(p.get("run_id") or "") not in child_run_set]
        if not non_child_peers:
            return {
                "verdict": "flagship_self",
                "verdict_label": "👑 当前精选旗舰基准",
                "flagship_strategy_id": current_strategy_id,
                "flagship_strategy_name": None,
                "blend_weight": blend_weight,
                "marginal_sharpe_delta": None,
                "marginal_dd_delta": None,
                "max_correlation": max_corr,
                "peers": peers,
                "writes_performed": False,
                "llm_calls": 0,
            }
        flagship_blend = non_child_peers[0]
        nc_corrs = [float(p["correlation"]) for p in non_child_peers if p["correlation"] is not None]
        max_corr = round(max(nc_corrs), 4) if nc_corrs else None

    fg_sh_delta = flagship_blend.get("marginal_sharpe_delta")
    fg_dd_delta = flagship_blend.get("marginal_dd_delta")

    if (
        max_corr is not None
        and max_corr < 0.55
        and (
            (fg_sh_delta is not None and fg_sh_delta >= 0.03)
            or (fg_dd_delta is not None and fg_dd_delta <= -0.005)
        )
    ):
        verdict = "high_diversifier"
        verdict_label = "💎 稀缺增厚源"
    elif max_corr is not None and max_corr >= 0.75:
        verdict = "redundant_overlap"
        verdict_label = "📎 高相关同质"
    elif (
        (fg_sh_delta is not None and fg_sh_delta > 0.0)
        or (fg_dd_delta is not None and fg_dd_delta < 0.0)
    ):
        verdict = "moderate_complement"
        verdict_label = "🧩 温和互补"
    else:
        verdict = "dilutive"
        verdict_label = "⚠️ 稀释旗舰风险收益"

    return {
        "verdict": verdict,
        "verdict_label": verdict_label,
        "flagship_strategy_id": flagship_blend["strategy_id"],
        "flagship_strategy_name": flagship_blend["strategy_name"],
        "blend_weight": blend_weight,
        "marginal_sharpe_delta": fg_sh_delta,
        "marginal_dd_delta": fg_dd_delta,
        "max_correlation": max_corr,
        "peers": peers,
        "writes_performed": False,
        "llm_calls": 0,
    }


# ---------------------------------------------------------------------------
# 6. On-The-Fly Read-Only Backtest Detail Enrichment (SOP AE2)
# ---------------------------------------------------------------------------

def _compute_readonly_regime_breakdown(
    equity_df: pl.DataFrame,
    *,
    benchmark_code: str = "000300.XSHG",
    quant_config: QuantStudioConfig,
    degraded_warnings: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Read-only backfill of 5-tier thermometer regime_breakdown from equity.parquet."""
    if equity_df.is_empty() or "trade_day" not in equity_df.columns:
        return []
    df_sorted, _ = _ensure_benchmark_columns(
        equity_df.sort("trade_day"),
        benchmark_code=benchmark_code,
        quant_config=quant_config,
    )
    if "daily_return" not in df_sorted.columns:
        if "nav" not in df_sorted.columns:
            return []
        nav = df_sorted["nav"].to_numpy().astype(np.float64)
        dret = np.concatenate([[0.0], np.diff(nav) / np.maximum(nav[:-1], 1e-12)])
        df_sorted = df_sorted.with_columns(pl.Series("daily_return", dret))
    if "benchmark_return" not in df_sorted.columns:
        df_sorted = df_sorted.with_columns(pl.lit(0.0).alias("benchmark_return"))

    tds = [str(d) for d in df_sorted["trade_day"].to_list()]
    if not tds:
        return []
    try:
        from app.quant_studio.backtest_vectorized import _compute_regime_breakdown
        from app.quant_studio.data_provider import QdcDuckDbPanelProvider

        prov = QdcDuckDbPanelProvider(quant_config)
        rdf = prov.get_market_regime_series(start_date=tds[0], end_date=tds[-1])
        if rdf is None or rdf.is_empty():
            return []
        return _compute_regime_breakdown(df_sorted, rdf)
    except Exception as exc:
        logger.warning(
            "[quant_studio.adaptive_eval] readonly regime_breakdown backfill failed (%s..%s): %s",
            tds[0],
            tds[-1],
            exc,
        )
        if degraded_warnings is not None:
            degraded_warnings.append(f"五档市场温度计只读补算降级（{exc}）")
        return []


def ensure_adaptive_eval_on_detail(
    detail_meta: dict[str, Any],
    equity_df: pl.DataFrame | None,
    *,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Enrich a backtest detail payload with adaptive_eval blocks strictly read-only & 0-LLM."""
    if equity_df is None or equity_df.is_empty():
        return detail_meta

    cfg = quant_config or get_quant_config()
    kpis = detail_meta.get("kpis")
    if not isinstance(kpis, dict):
        kpis = {}
        detail_meta["kpis"] = kpis

    warnings_out: list[str] = list(detail_meta.get("degraded_warnings") or [])
    if isinstance(kpis.get("degraded_warnings"), list):
        for w in kpis["degraded_warnings"]:
            if str(w) not in warnings_out:
                warnings_out.append(str(w))

    rf = float(kpis.get("risk_free_rate") if kpis.get("risk_free_rate") is not None else 0.02)
    bcode = str(detail_meta.get("benchmark_code") or "000300.XSHG")

    if not kpis.get("benchmark_comparison"):
        kpis["benchmark_comparison"] = compute_benchmark_comparison(
            equity_df, risk_free_rate=rf, benchmark_code=bcode, quant_config=cfg
        )

    if not kpis.get("historical_regime_scores"):
        kpis["historical_regime_scores"] = compute_historical_regime_scores(
            equity_df, risk_free_rate=rf, benchmark_code=bcode, quant_config=cfg
        )

    if not kpis.get("era_slices"):
        kpis["era_slices"] = compute_era_slices(
            equity_df,
            risk_free_rate=rf,
            benchmark_code=bcode,
            historical_regime_scores=kpis.get("historical_regime_scores"),
            yearly_breakdown=kpis.get("yearly_breakdown"),
            quant_config=cfg,
        )

    # Read-only backfill of 5-tier thermometer regime_breakdown for legacy/historical runs (writes_performed = False)
    regime_backfilled = False
    if not kpis.get("regime_breakdown"):
        computed_rb = _compute_readonly_regime_breakdown(
            equity_df,
            benchmark_code=bcode,
            quant_config=cfg,
            degraded_warnings=warnings_out,
        )
        if computed_rb:
            kpis["regime_breakdown"] = computed_rb
            regime_backfilled = True

    existing_sp = kpis.get("scenario_portrait")
    needs_sp_rebuild = (
        not existing_sp
        or (
            regime_backfilled
            and isinstance(existing_sp, dict)
            and not existing_sp.get("best_regimes")
            and not existing_sp.get("weak_regimes")
        )
    )
    if needs_sp_rebuild:
        kpis["scenario_portrait"] = build_scenario_portrait(
            historical_regime_scores=kpis.get("historical_regime_scores") or [],
            regime_breakdown=kpis.get("regime_breakdown") or [],
            era_slices=kpis.get("era_slices"),
            benchmark_comparison=kpis.get("benchmark_comparison"),
            kpis=kpis,
        )

    # Read-only backfill of event-deduplicated blocked_breakdown for pre-fix historical runs
    existing_bb = kpis.get("blocked_breakdown")
    lake_rel = str(detail_meta.get("lake_run_rel_dir") or "").strip()
    if (
        lake_rel
        and isinstance(existing_bb, dict)
        and existing_bb.get("dedup_applied") is not True
        and int(existing_bb.get("market_blocked_count") or 0) > 0
    ):
        try:
            blocked_path = cfg.quant_lake_root / lake_rel / "blocked_orders.parquet"
            if blocked_path.exists():
                from app.quant_studio.backtest_vectorized import _compute_blocked_breakdown

                b_df = pl.read_parquet(blocked_path)
                total_tr = int(kpis.get("total_trades") or 0)
                kpis["blocked_breakdown"] = _compute_blocked_breakdown(b_df, total_tr)
        except Exception as exc:
            logger.warning(
                "[quant_studio.adaptive_eval] readonly blocked_breakdown dedup backfill failed (%s): %s",
                lake_rel,
                exc,
            )
            warnings_out.append(f"受阻订单事件去重只读补算降级（{exc}）")

    # Always compute complementarity live (curated validated/production_paper pool evolves)
    raw_pod_ids = kpis.get("pod_run_ids")
    pod_ids_list = [str(x) for x in raw_pod_ids] if isinstance(raw_pod_ids, list) else None
    kpis["portfolio_complementarity"] = compute_portfolio_complementarity(
        equity_df,
        current_run_id=str(detail_meta.get("run_id") or "") or None,
        current_strategy_id=str(detail_meta.get("strategy_id") or "") or None,
        current_pod_run_ids=pod_ids_list,
        risk_free_rate=rf,
        quant_config=cfg,
    )
    detail_meta["degraded_warnings"] = warnings_out
    return detail_meta
