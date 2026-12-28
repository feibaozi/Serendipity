"""No-Code Declarative Strategy implementing StrategyContract -> TargetIntent.

Pipeline:
  Universe -> Multi-Factor Combine -> Rebalance Schedule (daily/weekly/biweekly/monthly)
  -> Buy/Sell Rank Buffer (turnover suppression)
  -> Weighting Rule (equal / score_linear / softmax / market_cap / inv_volatility)
  -> Serendipity Market Environment Thermometer Position Scaler
  -> Standardized TargetIntent stream
"""
from __future__ import annotations

from datetime import date
import math
from typing import Any, Literal, Mapping, Sequence

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.contracts import AssetClass, TargetIntent
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_combiner import FactorCombineConfig, combine_factors
from app.quant_studio.factor_registry import load_factor_values
from app.quant_studio.timing_overlays import TimingOverlayConfig, compute_timing_exposure_series


class FactorGateConfig(BaseModel):
    """PIT-safe cross-sectional tail-elimination gate (Package QF2).

    Applied strictly after ``hard_filters`` and before ``combine_factors`` on each trade_day t:
    - ``direction = +1``: smaller values are worse -> drop bottom ``drop_bottom_pct``.
    - ``direction = -1``: larger values are worse -> drop top ``drop_bottom_pct``.
    - ``nan_policy = 'keep'``: conservatively keep stocks with missing gate factor (ADR-02);
      ``'drop'`` strictly eliminates missing rows.
    """

    model_config = ConfigDict(extra="ignore")

    factor_id: str = Field(..., min_length=1)
    factor_version: str | None = None
    direction: Literal[1, -1] = Field(default=1)
    drop_bottom_pct: float = Field(default=0.20, gt=0.0, le=0.80)
    nan_policy: Literal["keep", "drop"] = Field(default="keep")


class HardFilterConfig(BaseModel):
    """PIT-safe fundamental, valuation & board hard filters (Package QR3)."""

    model_config = ConfigDict(extra="ignore")

    enable_guojiutiao_basic: bool = Field(default=False)
    min_pe_ttm: float | None = Field(default=None)
    max_pe_ttm: float | None = Field(default=None)
    min_market_cap: float | None = Field(default=None, ge=0.0)
    max_market_cap: float | None = Field(default=None, gt=0.0)
    min_listed_days: int = Field(default=0, ge=0, le=2000)
    exclude_star_market: bool = Field(default=False)
    exclude_bj_market: bool = Field(default=False)
    exclude_chinext: bool = Field(default=False)


class TwoStageIndustryConfig(BaseModel):
    """Two-stage causal industry rotation -> leader stock selection (Package QR5)."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool = Field(default=False)
    top_industries: int = Field(default=5, ge=1, le=31)
    stocks_per_industry: int = Field(default=4, ge=1, le=50)
    industry_metric: Literal["sharpe_60d", "breadth_ma20", "composite_trend_crowd"] = Field(
        default="sharpe_60d"
    )


DEFAULT_REGIME_EXPOSURE_MAP: dict[str, float] = {
    "主升环境": 1.0,
    "可交易环境": 0.9,
    "震荡环境": 0.7,
    "弱势环境": 0.4,
    "退潮环境": 0.2,
}


class DeclarativeStrategyConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    universe_id: str = Field(default="ALL_A")
    combine_config: FactorCombineConfig
    rebalance_freq: Literal["daily", "weekly", "biweekly", "monthly"] = Field(default="weekly")
    top_n: int = Field(default=30, ge=1, le=500)
    buy_rank_limit: int = Field(default=30, ge=1, le=1000)
    hold_rank_limit: int = Field(default=50, ge=1, le=2000)
    weighting_method: Literal[
        "equal",
        "score_linear",
        "softmax",
        "market_cap",
        "inv_volatility",
        "mvo_cvxpy",
        "hrp",
        "risk_parity",
        "black_litterman",
    ] = Field(default="equal")
    optimizer_config: dict[str, Any] = Field(default_factory=dict)
    bl_views: list[dict[str, Any]] = Field(default_factory=list)
    softmax_temperature: float = Field(default=1.0, gt=0.01)
    vol_window: int = Field(default=20, ge=5, le=120)
    max_single_weight: float = Field(default=0.10, gt=0.0, le=1.0)
    max_industry_weight: float | None = Field(default=None, gt=0.0, le=1.0)
    max_stocks_per_industry: int | None = Field(default=None, ge=1, le=200)
    hard_filters: HardFilterConfig = Field(default_factory=HardFilterConfig)
    factor_gates: list[FactorGateConfig] = Field(default_factory=list)
    two_stage_industry: TwoStageIndustryConfig = Field(default_factory=TwoStageIndustryConfig)
    empty_months: list[int] = Field(default_factory=list)
    timing_overlay: TimingOverlayConfig | None = None
    exclude_st: bool = Field(default=True)
    exclude_suspended: bool = Field(default=True)
    exclude_one_word_limit: bool = Field(default=True)
    use_regime_scaler: bool = Field(default=True)
    regime_exposure_map: dict[str, float] = Field(
        default_factory=lambda: dict(DEFAULT_REGIME_EXPOSURE_MAP)
    )
    order_type: Literal["next_open", "vwap", "close"] = Field(default="next_open")
    fee_config: dict[str, float] = Field(
        default_factory=lambda: {
            "commission_rate": 0.00025,
            "min_commission": 5.0,
            "stamp_duty_rate": 0.0005,
            "transfer_fee_rate": 0.00001,
            "slippage_bps": 5.0,
        }
    )


def select_rebalance_days(trade_days: list[str], freq: str) -> set[str]:
    """Deterministically pick rebalance dates from sorted trading calendar."""
    if not trade_days:
        return set()
    if freq == "daily":
        return set(trade_days)
    rebal: set[str] = {trade_days[0]}
    if freq == "weekly":
        prev_iso = date.fromisoformat(trade_days[0]).isocalendar()[:2]
        for td in trade_days[1:]:
            cur_iso = date.fromisoformat(td).isocalendar()[:2]
            if cur_iso != prev_iso:
                rebal.add(td)
                prev_iso = cur_iso
        return rebal
    if freq == "biweekly":
        week_starts: list[str] = [trade_days[0]]
        prev_iso = date.fromisoformat(trade_days[0]).isocalendar()[:2]
        for td in trade_days[1:]:
            cur_iso = date.fromisoformat(td).isocalendar()[:2]
            if cur_iso != prev_iso:
                week_starts.append(td)
                prev_iso = cur_iso
        return set(week_starts[::2])
    if freq == "monthly":
        prev_ym = trade_days[0][:7]
        for td in trade_days[1:]:
            cur_ym = td[:7]
            if cur_ym != prev_ym:
                rebal.add(td)
                prev_ym = cur_ym
        return rebal
    return set(trade_days)


def _cap_and_normalize_weights(
    raw_weights: dict[str, float],
    *,
    target_gross: float,
    max_single: float,
    industry_map: Mapping[str, str] | None = None,
    max_industry: float | None = None,
) -> dict[str, float]:
    """Normalize positive weights to sum to ``target_gross`` with per-stock & per-industry caps."""
    if not raw_weights or target_gross <= 1e-12:
        return {}
    clean = {k: max(0.0, float(v)) for k, v in raw_weights.items() if np.isfinite(v) and v > 0}
    if not clean:
        eq = target_gross / len(raw_weights)
        clean = {k: eq for k in raw_weights}

    # Ensure single-stock cap is feasible (at least target_gross / len(clean))
    eff_cap = max(max_single, target_gross / max(1, len(clean)))
    total = sum(clean.values())
    weights = {k: (v / total) * target_gross for k, v in clean.items()}

    # Determine feasible industry cap if requested
    eff_ind_cap: float | None = None
    ind_groups: dict[str, list[str]] = {}
    if max_industry is not None and industry_map is not None:
        for k in weights:
            ind = str(industry_map.get(k) or "IND_OTHER")
            ind_groups.setdefault(ind, []).append(k)
        if ind_groups:
            eff_ind_cap = max(float(max_industry), target_gross / len(ind_groups))

    # Iterative water-filling cap enforcing both single-stock and SW L1 industry hard caps
    capped_stocks: set[str] = set()
    capped_inds: set[str] = set()
    for _ in range(len(weights) * 2 + 6):
        changed = False
        # 1. Enforce per-stock cap
        over = {k: v for k, v in weights.items() if k not in capped_stocks and v > eff_cap + 1e-12}
        if over:
            changed = True
            excess = sum(v - eff_cap for v in over.values())
            for k in over:
                weights[k] = eff_cap
                capped_stocks.add(k)
            under_keys = [
                k
                for k in weights
                if k not in capped_stocks
                and (eff_ind_cap is None or str((industry_map or {}).get(k) or "IND_OTHER") not in capped_inds)
            ]
            if under_keys:
                under_sum = sum(weights[k] for k in under_keys)
                if under_sum <= 1e-12:
                    share = excess / len(under_keys)
                    for k in under_keys:
                        weights[k] += share
                else:
                    for k in under_keys:
                        weights[k] += excess * (weights[k] / under_sum)

        # 2. Enforce per-industry hard cap
        if eff_ind_cap is not None:
            over_inds: dict[str, float] = {}
            for ind, members in ind_groups.items():
                if ind in capped_inds:
                    continue
                ind_sum = sum(weights[m] for m in members)
                if ind_sum > eff_ind_cap + 1e-12:
                    over_inds[ind] = ind_sum
            if over_inds:
                changed = True
                excess_ind = 0.0
                for ind, ind_sum in over_inds.items():
                    scale = eff_ind_cap / ind_sum
                    for m in ind_groups[ind]:
                        weights[m] *= scale
                    excess_ind += ind_sum - eff_ind_cap
                    capped_inds.add(ind)
                free_keys = [
                    k
                    for k in weights
                    if k not in capped_stocks
                    and str((industry_map or {}).get(k) or "IND_OTHER") not in capped_inds
                ]
                if free_keys and excess_ind > 1e-12:
                    free_sum = sum(weights[k] for k in free_keys)
                    if free_sum <= 1e-12:
                        share = excess_ind / len(free_keys)
                        for k in free_keys:
                            weights[k] += share
                    else:
                        for k in free_keys:
                            weights[k] += excess_ind * (weights[k] / free_sum)

        if not changed:
            break
    return weights


def _compute_rule_weights(
    selected_rows: list[dict[str, Any]],
    cfg: DeclarativeStrategyConfig,
    target_gross: float,
) -> dict[str, float]:
    if not selected_rows or target_gross <= 1e-12:
        return {}
    method = cfg.weighting_method
    raw: dict[str, float] = {}

    if method == "equal":
        raw = {r["instrument_id"]: 1.0 for r in selected_rows}
    elif method == "score_linear":
        scores = np.asarray([float(r["composite_score"]) for r in selected_rows], dtype=np.float64)
        min_s = float(np.min(scores))
        shifted = scores - min_s + 1e-3
        raw = {r["instrument_id"]: float(shifted[i]) for i, r in enumerate(selected_rows)}
    elif method == "softmax":
        scores = np.asarray([float(r["composite_score"]) for r in selected_rows], dtype=np.float64)
        temp = float(cfg.softmax_temperature)
        scaled = (scores - float(np.max(scores))) / temp
        exps = np.exp(np.clip(scaled, -50.0, 50.0))
        raw = {r["instrument_id"]: float(exps[i]) for i, r in enumerate(selected_rows)}
    elif method == "market_cap":
        for r in selected_rows:
            mc = r.get("market_cap")
            raw[r["instrument_id"]] = float(mc) if (mc is not None and np.isfinite(mc) and mc > 0) else 1.0
    elif method == "inv_volatility":
        for r in selected_rows:
            vol = r.get("rolling_vol")
            raw[r["instrument_id"]] = (
                1.0 / max(float(vol), 1e-4)
                if (vol is not None and np.isfinite(vol) and vol > 0)
                else 1.0
            )
    elif method in {"mvo_cvxpy", "hrp", "risk_parity", "black_litterman"}:
        from app.quant_studio.black_litterman import BlViewSpec, solve_black_litterman
        from app.quant_studio.optimizer_cvxpy import MvoConstraints, solve_mvo_cvxpy
        from app.quant_studio.optimizer_hrp import solve_hrp, solve_risk_parity

        insts = [str(r["instrument_id"]) for r in selected_rows]
        n = len(insts)
        vols = np.array(
            [
                max(float(r.get("rolling_vol") or 0.02), 0.005) * math.sqrt(252.0)
                for r in selected_rows
            ],
            dtype=np.float64,
        )
        # Diagonal + modest common-market correlation structure when full cov is not supplied
        corr = np.full((n, n), 0.25, dtype=np.float64)
        np.fill_diagonal(corr, 1.0)
        cov = np.outer(vols, vols) * corr
        alpha = np.array([float(r.get("composite_score") or 0.0) * 0.05 for r in selected_rows], dtype=np.float64)

        if method == "hrp":
            res = solve_hrp(instruments=insts, cov=cov, target_gross=target_gross)
            ind_map = {str(r["instrument_id"]): str(r.get("sw_l1_code") or "IND_OTHER") for r in selected_rows}
            return _cap_and_normalize_weights(
                res["weights"],
                target_gross=target_gross,
                max_single=cfg.max_single_weight,
                industry_map=ind_map,
                max_industry=cfg.max_industry_weight,
            )
        if method == "risk_parity":
            res = solve_risk_parity(instruments=insts, cov=cov, target_gross=target_gross)
            ind_map = {str(r["instrument_id"]): str(r.get("sw_l1_code") or "IND_OTHER") for r in selected_rows}
            return _cap_and_normalize_weights(
                res["weights"],
                target_gross=target_gross,
                max_single=cfg.max_single_weight,
                industry_map=ind_map,
                max_industry=cfg.max_industry_weight,
            )
        if method == "black_litterman":
            views = [BlViewSpec.model_validate(v) for v in cfg.bl_views]
            mvo_c = MvoConstraints(
                target_gross=target_gross,
                max_single_weight=max(cfg.max_single_weight, target_gross / max(1, n) + 1e-4),
                risk_aversion=float(cfg.optimizer_config.get("risk_aversion", 2.5)),
                allow_relaxation=True,
            )
            res = solve_black_litterman(
                instruments=insts,
                cov=cov,
                prior_returns=alpha,
                views=views,
                constraints=mvo_c,
            )
            if res.get("weights"):
                return res["weights"]
        else:
            mvo_c = MvoConstraints(
                target_gross=target_gross,
                max_single_weight=max(cfg.max_single_weight, target_gross / max(1, n) + 1e-4),
                risk_aversion=float(cfg.optimizer_config.get("risk_aversion", 2.0)),
                turnover_penalty=float(cfg.optimizer_config.get("turnover_penalty", 0.002)),
                max_industry_dev=cfg.optimizer_config.get("max_industry_dev"),
                allow_relaxation=bool(cfg.optimizer_config.get("allow_relaxation", True)),
            )
            ind_labels = [str(r.get("sw_l1_code") or "IND_OTHER") for r in selected_rows]
            res = solve_mvo_cvxpy(
                instruments=insts,
                alpha=alpha,
                cov=cov,
                constraints=mvo_c,
                industry_labels=ind_labels if mvo_c.max_industry_dev is not None else None,
            )
            if res.get("feasible") and res.get("weights"):
                return res["weights"]
        # Explicit fallback if solver infeasible without relaxation
        raw = {r["instrument_id"]: 1.0 for r in selected_rows}
    else:
        raw = {r["instrument_id"]: 1.0 for r in selected_rows}

    ind_map = {str(r["instrument_id"]): str(r.get("sw_l1_code") or "IND_OTHER") for r in selected_rows}
    return _cap_and_normalize_weights(
        raw,
        target_gross=target_gross,
        max_single=cfg.max_single_weight,
        industry_map=ind_map,
        max_industry=cfg.max_industry_weight,
    )


def compute_causal_industry_rankings(
    panel: pl.DataFrame,
    metric: Literal["sharpe_60d", "breadth_ma20", "composite_trend_crowd"] = "sharpe_60d",
) -> dict[str, list[str]]:
    """Strictly causal (<= t) SW L1 industry ranking per trade_day for two-stage selection."""
    if panel.is_empty() or "sw_l1_code" not in panel.columns:
        return {}
    has_ret = "ret_1d" in panel.columns
    px_col = "hfq_close" if "hfq_close" in panel.columns else ("close" if "close" in panel.columns else None)

    work = panel.filter(pl.col("sw_l1_code").is_not_null())
    if work.is_empty():
        return {}

    if px_col is not None:
        work = (
            work.sort(["instrument_id", "trade_day"])
            .with_columns(
                pl.col(px_col)
                .rolling_mean(window_size=20, min_samples=5)
                .over("instrument_id")
                .alias("_ma20")
            )
            .with_columns(
                pl.when(pl.col("_ma20").is_not_null() & (pl.col(px_col) > pl.col("_ma20")))
                .then(1.0)
                .otherwise(0.0)
                .alias("_above_ma20")
            )
        )
    else:
        work = work.with_columns(pl.lit(0.5).alias("_above_ma20"))

    if not has_ret:
        work = work.with_columns(pl.lit(0.0).alias("ret_1d"))

    ind_daily = (
        work.group_by(["trade_day", "sw_l1_code"])
        .agg(
            pl.col("ret_1d").mean().alias("ind_ret"),
            pl.col("_above_ma20").mean().alias("ind_breadth"),
        )
        .sort(["sw_l1_code", "trade_day"])
        .with_columns(
            pl.col("ind_ret")
            .rolling_mean(window_size=60, min_samples=3)
            .over("sw_l1_code")
            .alias("_m60"),
            pl.col("ind_ret")
            .rolling_std(window_size=60, min_samples=3)
            .over("sw_l1_code")
            .alias("_s60"),
        )
        .with_columns(
            pl.when(pl.col("_s60").is_not_null() & (pl.col("_s60") > 1e-8))
            .then((pl.col("_m60") / pl.col("_s60")) * math.sqrt(252.0))
            .otherwise(pl.col("_m60").fill_null(0.0) * 252.0)
            .alias("sharpe_60d")
        )
    )

    if metric == "breadth_ma20":
        ind_daily = ind_daily.with_columns(pl.col("ind_breadth").fill_null(0.0).alias("ind_score"))
    elif metric == "composite_trend_crowd":
        ind_daily = ind_daily.with_columns(
            (0.6 * pl.col("sharpe_60d").fill_null(0.0) + 0.4 * (pl.col("ind_breadth").fill_null(0.5) * 4.0 - 2.0)).alias("ind_score")
        )
    else:
        ind_daily = ind_daily.with_columns(pl.col("sharpe_60d").fill_null(0.0).alias("ind_score"))

    out: dict[str, list[str]] = {}
    for rec in ind_daily.sort(["trade_day", "ind_score", "sw_l1_code"], descending=[False, True, False]).to_dicts():
        td = str(rec["trade_day"])
        ind = str(rec["sw_l1_code"])
        out.setdefault(td, []).append(ind)
    return out


def _apply_tradability_and_hard_filters(
    df: pl.DataFrame,
    cfg: DeclarativeStrategyConfig,
) -> pl.DataFrame:
    """Strictly <= t cross-sectional tradability + PIT hard filters (single source of truth)."""
    out = df
    if cfg.exclude_st and "is_st" in out.columns:
        out = out.filter(pl.col("is_st").fill_null(0) == 0)
    if cfg.exclude_suspended and "is_suspended" in out.columns:
        out = out.filter(pl.col("is_suspended").fill_null(0) == 0)
    if cfg.exclude_one_word_limit:
        if "is_one_word_limit_up" in out.columns:
            out = out.filter(pl.col("is_one_word_limit_up").fill_null(0) == 0)
        if "is_one_word_limit_down" in out.columns:
            out = out.filter(pl.col("is_one_word_limit_down").fill_null(0) == 0)

    hf = cfg.hard_filters
    if hf.min_listed_days > 0 and "listed_days" in out.columns:
        out = out.filter(pl.col("listed_days").fill_null(0) >= int(hf.min_listed_days))
    if hf.exclude_star_market:
        out = out.filter(~pl.col("instrument_id").cast(pl.Utf8).str.starts_with("688"))
    if hf.exclude_chinext:
        out = out.filter(
            ~(
                pl.col("instrument_id").cast(pl.Utf8).str.starts_with("300")
                | pl.col("instrument_id").cast(pl.Utf8).str.starts_with("301")
            )
        )
    if hf.exclude_bj_market:
        out = out.filter(
            ~(
                pl.col("instrument_id").cast(pl.Utf8).str.ends_with(".BJ")
                | pl.col("instrument_id").cast(pl.Utf8).str.starts_with("8")
                | pl.col("instrument_id").cast(pl.Utf8).str.starts_with("4")
                | pl.col("instrument_id").cast(pl.Utf8).str.starts_with("920")
            )
        )
    if hf.enable_guojiutiao_basic:
        if "stmt_total_operate_income" in out.columns:
            out = out.filter(
                pl.col("stmt_total_operate_income").is_not_null()
                & (pl.col("stmt_total_operate_income") > 1e8)
            )
        if "stmt_netprofit" in out.columns:
            out = out.filter(
                pl.col("stmt_netprofit").is_not_null() & (pl.col("stmt_netprofit") > 0.0)
            )
        if "fin_roe_kcjq" in out.columns:
            out = out.filter(
                pl.col("fin_roe_kcjq").is_not_null() & (pl.col("fin_roe_kcjq") > 0.0)
            )
    if hf.min_pe_ttm is not None and "pe_ttm" in out.columns:
        out = out.filter(pl.col("pe_ttm").is_not_null() & (pl.col("pe_ttm") >= float(hf.min_pe_ttm)))
    if hf.max_pe_ttm is not None and "pe_ttm" in out.columns:
        out = out.filter(pl.col("pe_ttm").is_not_null() & (pl.col("pe_ttm") <= float(hf.max_pe_ttm)))
    if hf.min_market_cap is not None and "market_cap" in out.columns:
        out = out.filter(
            pl.col("market_cap").is_not_null() & (pl.col("market_cap") >= float(hf.min_market_cap))
        )
    if hf.max_market_cap is not None and "market_cap" in out.columns:
        out = out.filter(
            pl.col("market_cap").is_not_null() & (pl.col("market_cap") <= float(hf.max_market_cap))
        )
    return out


def apply_factor_gates(
    panel: pl.DataFrame,
    gates: Sequence[FactorGateConfig],
    *,
    cfg: DeclarativeStrategyConfig | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
    factor_frames: Mapping[str, pl.DataFrame] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Apply PIT-safe cross-sectional bottom-tail elimination gates strictly per trade_day t.

    Returns ``(surviving_keys_df, gate_report)`` where ``surviving_keys_df`` contains
    the unique ``(trade_day, instrument_id)`` pairs surviving ``hard_filters`` and all ``gates``.
    """
    if panel.is_empty():
        empty = pl.DataFrame(schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8})
        return empty, {"enabled": bool(gates), "gates": []}

    base_df = _apply_tradability_and_hard_filters(panel, cfg) if cfg is not None else panel
    surviving = base_df.select(["trade_day", "instrument_id"]).unique()

    if not gates or surviving.is_empty():
        return surviving, {"enabled": bool(gates), "gates": []}

    prov = provider
    gate_reports: list[dict[str, Any]] = []

    for g in gates:
        input_rows = surviving.height
        if input_rows == 0:
            gate_reports.append(
                {
                    "factor_id": g.factor_id,
                    "factor_version": g.factor_version,
                    "direction": g.direction,
                    "drop_bottom_pct": g.drop_bottom_pct,
                    "nan_policy": g.nan_policy,
                    "days_evaluated": 0,
                    "total_input_rows": 0,
                    "total_dropped_tail": 0,
                    "total_dropped_nan": 0,
                    "total_kept_rows": 0,
                    "avg_drop_ratio": 0.0,
                }
            )
            continue

        if factor_frames is not None and g.factor_id in factor_frames:
            fdf = factor_frames[g.factor_id]
        else:
            if prov is None:
                prov = QdcDuckDbPanelProvider()
            fdf = load_factor_values(
                g.factor_id,
                version=g.factor_version,
                config=prov.config,
                start_date=start_date,
                end_date=end_date,
            )

        if fdf is None or fdf.is_empty():
            raise ValueError(f"Factor gate values unavailable for '{g.factor_id}'")

        val_col = "raw_value" if "raw_value" in fdf.columns else "factor_value"
        f_clean = (
            fdf.select(
                pl.col("trade_day").cast(pl.Utf8),
                pl.col("instrument_id").cast(pl.Utf8),
                pl.col(val_col).cast(pl.Float64).alias("_raw_g"),
            )
            .unique(subset=["trade_day", "instrument_id"], keep="last")
            .with_columns(
                pl.when(pl.col("_raw_g").is_finite())
                .then(pl.col("_raw_g") * float(g.direction))
                .otherwise(None)
                .alias("_g_val")
            )
            .select(["trade_day", "instrument_id", "_g_val"])
        )

        # Purely cross-sectional per trade_day t: zero dependence on any day t' != t (ADR-01/18)
        joined = (
            surviving.join(f_clean, on=["trade_day", "instrument_id"], how="left")
            .with_columns(
                pl.col("_g_val").count().over("trade_day").alias("_fin_cnt"),
                pl.col("_g_val").min().over("trade_day").alias("_min_v"),
                pl.col("_g_val").max().over("trade_day").alias("_max_v"),
                pl.col("_g_val").rank(method="average").over("trade_day").alias("_rk"),
            )
            .with_columns(
                pl.when(
                    pl.col("_g_val").is_not_null()
                    & (pl.col("_fin_cnt") >= 2)
                    & ((pl.col("_max_v") - pl.col("_min_v")) > 1e-12)
                    & ((pl.col("_rk") / pl.col("_fin_cnt")) <= (float(g.drop_bottom_pct) + 1e-12))
                )
                .then(True)
                .otherwise(False)
                .alias("_drop_tail"),
                (pl.col("_g_val").is_null() & pl.lit(g.nan_policy == "drop")).alias("_drop_nan"),
            )
        )

        dropped_tail = int(joined["_drop_tail"].sum())
        dropped_nan = int(joined["_drop_nan"].sum())
        days_eval = int(joined["trade_day"].n_unique())

        surviving = joined.filter(~pl.col("_drop_tail") & ~pl.col("_drop_nan")).select(
            ["trade_day", "instrument_id"]
        )
        kept_rows = surviving.height
        drop_ratio = round(float(dropped_tail + dropped_nan) / float(max(1, input_rows)), 6)

        gate_reports.append(
            {
                "factor_id": g.factor_id,
                "factor_version": g.factor_version,
                "direction": g.direction,
                "drop_bottom_pct": g.drop_bottom_pct,
                "nan_policy": g.nan_policy,
                "days_evaluated": days_eval,
                "total_input_rows": input_rows,
                "total_dropped_tail": dropped_tail,
                "total_dropped_nan": dropped_nan,
                "total_kept_rows": kept_rows,
                "avg_drop_ratio": drop_ratio,
            }
        )

    return surviving, {"enabled": True, "gates": gate_reports}


class DeclarativeStrategy:
    """Contract #3 implementation: No-Code Declarative Multi-Factor Strategy."""

    def __init__(
        self,
        *,
        strategy_id: str,
        version: str,
        config: DeclarativeStrategyConfig,
    ) -> None:
        self.strategy_id = strategy_id
        self.version = version
        self.config = config

    def generate_intents(
        self,
        panel: pl.DataFrame,
        trade_day: str,
        context: Mapping[str, Any] | None = None,
    ) -> list[TargetIntent]:
        """Generate TargetIntent list for a single trade_day given pre-scored panel slice."""
        ctx = context or {}
        current_holdings: set[str] = set(ctx.get("current_holdings") or [])
        regime_label: str | None = ctx.get("regime_label")
        cfg = self.config

        # Empty-month calendar filter (e.g. [1, 4] earnings/small-cap calendar avoidance)
        if cfg.empty_months:
            try:
                cur_month = int(str(trade_day)[5:7])
                if cur_month in set(cfg.empty_months):
                    return []
            except Exception:
                pass

        day_df = panel.filter(
            (pl.col("trade_day") == trade_day) & pl.col("composite_score").is_finite()
        )
        if "_factor_gate_passed" in day_df.columns:
            day_df = day_df.filter(pl.col("_factor_gate_passed").fill_null(False))
        day_df = _apply_tradability_and_hard_filters(day_df, cfg)

        if day_df.is_empty():
            return []

        # Package QR5: Optional Two-Stage Industry Rotation -> Leader Stock Selection
        ts_cfg = cfg.two_stage_industry
        eff_max_per_ind = cfg.max_stocks_per_industry
        if ts_cfg.enabled and "sw_l1_code" in day_df.columns:
            ranked_inds: list[str] | None = ctx.get("ranked_industries")
            if ranked_inds is None:
                hist_ranks = compute_causal_industry_rankings(
                    panel.filter(pl.col("trade_day") <= trade_day),
                    metric=ts_cfg.industry_metric,
                )
                ranked_inds = hist_ranks.get(trade_day, [])
            top_inds = ranked_inds[: int(ts_cfg.top_industries)]
            if top_inds:
                day_df = day_df.filter(pl.col("sw_l1_code").cast(pl.Utf8).is_in(top_inds))
            if day_df.is_empty():
                return []
            if eff_max_per_ind is None:
                eff_max_per_ind = int(ts_cfg.stocks_per_industry)
            else:
                eff_max_per_ind = min(eff_max_per_ind, int(ts_cfg.stocks_per_industry))

        ranked = day_df.sort(["composite_score", "instrument_id"], descending=[True, False])
        rows = ranked.to_dicts()
        rank_by_inst = {str(r["instrument_id"]): idx + 1 for idx, r in enumerate(rows)}
        row_by_inst = {str(r["instrument_id"]): r for r in rows}

        # Buy/Sell Rank Buffer logic + optional max_stocks_per_industry quota
        hold_limit = max(cfg.hold_rank_limit, cfg.buy_rank_limit, cfg.top_n)
        buy_limit = max(1, cfg.buy_rank_limit)
        max_per_ind = eff_max_per_ind
        ind_counts: dict[str, int] = {}

        def _can_add_ind(inst_id: str) -> bool:
            if max_per_ind is None:
                return True
            ind = str(row_by_inst[inst_id].get("sw_l1_code") or "IND_OTHER")
            return ind_counts.get(ind, 0) < max_per_ind

        def _mark_ind(inst_id: str) -> None:
            ind = str(row_by_inst[inst_id].get("sw_l1_code") or "IND_OTHER")
            ind_counts[ind] = ind_counts.get(ind, 0) + 1

        kept: list[str] = []
        for inst in sorted(current_holdings, key=lambda x: rank_by_inst.get(x, 10**9)):
            if len(kept) >= cfg.top_n:
                break
            rk = rank_by_inst.get(inst)
            if rk is not None and rk <= hold_limit and _can_add_ind(inst):
                kept.append(inst)
                _mark_ind(inst)

        kept_set = set(kept)

        # Fill remaining slots from top candidates within buy_rank_limit
        selected_ids = list(kept)
        for r in rows:
            if len(selected_ids) >= cfg.top_n:
                break
            inst = str(r["instrument_id"])
            if inst in kept_set:
                continue
            if rank_by_inst[inst] <= buy_limit and _can_add_ind(inst):
                selected_ids.append(inst)
                kept_set.add(inst)
                _mark_ind(inst)

        # Apply pluggable causal timing overlay exposure scale (or legacy thermometer scaler)
        if ctx.get("exposure_scale") is not None:
            exposure_scale = max(0.0, min(1.0, float(ctx["exposure_scale"])))
        else:
            exposure_scale = 1.0
            if cfg.use_regime_scaler and regime_label:
                exposure_scale = float(cfg.regime_exposure_map.get(regime_label, 1.0))
                exposure_scale = max(0.0, min(1.0, exposure_scale))

        selected_rows = [row_by_inst[i] for i in selected_ids if i in row_by_inst]
        weights = _compute_rule_weights(selected_rows, cfg, target_gross=exposure_scale)

        intents: list[TargetIntent] = []
        for inst, w in sorted(weights.items()):
            intents.append(
                TargetIntent(
                    trade_day=trade_day,
                    asset_class=AssetClass.CN_STOCK,
                    instrument_id=inst,
                    target_weight=round(float(w), 6),
                    side="rebalance",
                    order_type=cfg.order_type,
                    urgency="normal",
                    reason=(
                        f"rank={rank_by_inst.get(inst)}, "
                        f"regime={regime_label or 'unscaled'}({exposure_scale:.2f}), "
                        f"buffer={buy_limit}/{hold_limit}"
                    ),
                    metadata={
                        "rank": rank_by_inst.get(inst),
                        "composite_score": round(float(row_by_inst[inst]["composite_score"]), 6),
                        "regime_label": regime_label,
                        "exposure_scale": exposure_scale,
                    },
                )
            )
        return intents

    def generate_all_intents(
        self,
        provider: QdcDuckDbPanelProvider | None = None,
        *,
        panel: pl.DataFrame | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        factor_frames: Mapping[str, pl.DataFrame] | None = None,
        regime_series: pl.DataFrame | None = None,
    ) -> tuple[list[TargetIntent], dict[str, Any]]:
        """Run full multi-day pipeline from PIT panel -> composite score -> TargetIntent schedule."""
        cfg = self.config
        if panel is None:
            prov = provider if provider is not None else QdcDuckDbPanelProvider()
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
                "is_one_word_limit_up",
                "is_one_word_limit_down",
                "is_tradable",
                "sw_l1_code",
                "sw_l2_code",
            ]
            hf = cfg.hard_filters
            if hf.enable_guojiutiao_basic:
                req_cols.extend(["stmt_total_operate_income", "stmt_netprofit", "fin_roe_kcjq"])
            if hf.min_pe_ttm is not None or hf.max_pe_ttm is not None:
                req_cols.append("pe_ttm")
            panel = prov.get_panel(
                start_date=start_date,
                end_date=end_date,
                universe=cfg.universe_id,
                columns=req_cols,
            )
        else:
            prov = provider
        if panel.is_empty():
            return [], {"rebalance_days": 0, "mean_two_sided_turnover": 0.0, "combine_report": {}}

        # Attach backward-looking rolling volatility for inv_volatility weighting
        panel = (
            panel.sort(["instrument_id", "trade_day"])
            .with_columns(
                pl.col("ret_1d")
                .rolling_std(window_size=cfg.vol_window, min_samples=max(3, cfg.vol_window // 2))
                .over("instrument_id")
                .alias("rolling_vol")
            )
        )

        # Package QF2: Apply PIT-safe factor_gates strictly after hard_filters and before combine_factors
        gate_report: dict[str, Any] = {"enabled": False, "gates": []}
        eff_factor_frames: Mapping[str, pl.DataFrame] | None = factor_frames
        gate_keys_df: pl.DataFrame | None = None
        if cfg.factor_gates:
            gate_keys_df, gate_report = apply_factor_gates(
                panel,
                cfg.factor_gates,
                cfg=cfg,
                provider=prov,
                factor_frames=factor_frames,
                start_date=start_date,
                end_date=end_date,
            )
            if gate_keys_df.is_empty():
                return [], {
                    "strategy_id": self.strategy_id,
                    "version": self.version,
                    "universe_id": cfg.universe_id,
                    "rebalance_freq": cfg.rebalance_freq,
                    "rebalance_days": 0,
                    "total_intents": 0,
                    "mean_two_sided_turnover": 0.0,
                    "buy_rank_limit": cfg.buy_rank_limit,
                    "hold_rank_limit": cfg.hold_rank_limit,
                    "weighting_method": cfg.weighting_method,
                    "use_regime_scaler": cfg.use_regime_scaler,
                    "exposure_log": [],
                    "factor_gate_report": gate_report,
                    "combine_report": {},
                }
            masked_frames: dict[str, pl.DataFrame] = {}
            for fspec in cfg.combine_config.factors:
                if factor_frames is not None and fspec.factor_id in factor_frames:
                    raw_f = factor_frames[fspec.factor_id]
                else:
                    loader_prov = prov if prov is not None else QdcDuckDbPanelProvider()
                    raw_f = load_factor_values(
                        fspec.factor_id,
                        version=fspec.factor_version,
                        config=loader_prov.config,
                        start_date=start_date,
                        end_date=end_date,
                    )
                if raw_f is None or raw_f.is_empty():
                    masked_frames[fspec.factor_id] = raw_f
                else:
                    # Keep only post-gate surviving (trade_day, instrument_id) so eliminated tails
                    # never enter cross-sectional z-score / orthogonalization / composite ranking.
                    masked_frames[fspec.factor_id] = raw_f.join(
                        gate_keys_df, on=["trade_day", "instrument_id"], how="inner"
                    )
            eff_factor_frames = masked_frames

        comp_df, combine_report = combine_factors(
            cfg.combine_config,
            provider=prov,
            panel=panel,
            factor_frames=eff_factor_frames,
            start_date=start_date,
            end_date=end_date,
            universe_id=cfg.universe_id,
        )
        scored_panel = panel.join(comp_df, on=["trade_day", "instrument_id"], how="left")
        if gate_keys_df is not None:
            scored_panel = scored_panel.join(
                gate_keys_df.with_columns(pl.lit(True).alias("_factor_gate_passed")),
                on=["trade_day", "instrument_id"],
                how="left",
            ).with_columns(pl.col("_factor_gate_passed").fill_null(False))

        trade_days = sorted(scored_panel["trade_day"].unique().to_list())
        rebal_days = select_rebalance_days(trade_days, cfg.rebalance_freq)

        eff_timing = (
            cfg.timing_overlay
            if cfg.timing_overlay is not None
            else TimingOverlayConfig(mode="thermometer" if cfg.use_regime_scaler else "none")
        )
        timing_map = compute_timing_exposure_series(
            eff_timing,
            trade_days,
            panel=scored_panel,
            regime_series=regime_series,
            regime_exposure_map=cfg.regime_exposure_map,
            provider=prov if prov is not None else (QdcDuckDbPanelProvider() if eff_timing.mode == "thermometer" else None),
        )

        industry_rankings: dict[str, list[str]] = (
            compute_causal_industry_rankings(scored_panel, metric=cfg.two_stage_industry.industry_metric)
            if cfg.two_stage_industry.enabled
            else {}
        )

        all_intents: list[TargetIntent] = []
        prev_weights: dict[str, float] = {}
        turnovers: list[float] = []
        exposure_log: list[dict[str, Any]] = []

        for td in trade_days:
            if td not in rebal_days:
                continue
            t_info = timing_map.get(td, {"exposure": 1.0, "label": "unscaled"})
            day_intents = self.generate_intents(
                scored_panel,
                td,
                context={
                    "current_holdings": set(prev_weights.keys()),
                    "regime_label": t_info.get("label"),
                    "exposure_scale": t_info.get("exposure"),
                    "ranked_industries": industry_rankings.get(td) if cfg.two_stage_industry.enabled else None,
                },
            )
            cur_weights = {it.instrument_id: float(it.target_weight or 0.0) for it in day_intents}
            if prev_weights:
                all_keys = set(prev_weights.keys()) | set(cur_weights.keys())
                to = sum(abs(cur_weights.get(k, 0.0) - prev_weights.get(k, 0.0)) for k in all_keys)
                turnovers.append(to)
            prev_weights = cur_weights
            all_intents.extend(day_intents)
            exposure_log.append(
                {
                    "trade_day": td,
                    "regime_label": t_info.get("label"),
                    "gross_exposure": round(sum(cur_weights.values()), 6),
                    "holding_count": len(cur_weights),
                }
            )

        summary = {
            "strategy_id": self.strategy_id,
            "version": self.version,
            "universe_id": cfg.universe_id,
            "rebalance_freq": cfg.rebalance_freq,
            "rebalance_days": len(rebal_days),
            "total_intents": len(all_intents),
            "mean_two_sided_turnover": round(float(np.mean(turnovers)), 6) if turnovers else 0.0,
            "buy_rank_limit": cfg.buy_rank_limit,
            "hold_rank_limit": cfg.hold_rank_limit,
            "weighting_method": cfg.weighting_method,
            "use_regime_scaler": cfg.use_regime_scaler,
            "exposure_log": exposure_log,
            "factor_gate_report": gate_report,
            "combine_report": {
                "method": combine_report.get("method"),
                "orthogonalize": combine_report.get("orthogonalize"),
                "average_weights": combine_report.get("average_weights"),
                "causal_ic_lag_days": combine_report.get("causal_ic_lag_days"),
            },
        }
        return all_intents, summary
