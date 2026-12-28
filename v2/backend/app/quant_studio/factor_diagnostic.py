"""One-click full-dimension single-factor diagnostic & multi-factor tournament engine.

Strictly read-only (`writes_performed=False`, `llm_calls=0`):
- Loads the PIT panel (including broad index weight columns `w_000300`, `w_000905`, `w_000852`)
  and 6-horizon forward returns ONCE per request and slices universes in memory via Polars.
- Computes 6 golden comparison groups (`all_a_neutral`, `all_a_raw`, `hs300_neutral`,
  `zz500_neutral`, `zz1000_neutral`, `all_a_rank`), auto-peak horizon (`1/3/5/10/20/60`),
  neutralization retention, full primary visual details, and optional 183-dim orthogonality.
- Computes multi-factor tournament leaderboard, in-memory pairwise Spearman correlation matrix,
  and deterministic greedy low-correlation top-3 recommendations (`|corr| < 0.45`).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import math
import os
import sqlite3
from time import perf_counter
from typing import Any, Sequence

import numpy as np
import polars as pl

from app.db.connection import get_v2_db_path
from app.quant_studio.config import (
    ALIAS_TO_INDEX_CODE,
    BROAD_INDEX_SPECS,
    QuantStudioConfig,
    get_quant_config,
)
from app.quant_studio.contracts import classify_sample_adequacy
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_evaluator import (
    DEFAULT_COST_BPS,
    DEFAULT_HORIZONS,
    _compute_factor_autocorrelation,
    _compute_forward_returns,
    _compute_quantile_nav_and_turnover,
    _compute_regime_slicing,
    _compute_size_and_industry_heatmaps,
    _daily_ic_stats,
    _extract_extreme_samples,
    _safe_float,
    _summarize_ic_df,
)
from app.quant_studio.factor_orthogonality import check_factor_orthogonality


HYGIENE_DEFAULTS_META: dict[str, Any] = {
    "winsorize": "MAD 3x",
    "winsorize_method": "mad",
    "winsorize_n": 3.0,
    "nan_policy": "keep",
    "standardize": "zscore",
    "n_quantiles": 5,
    "min_listed_days": 60,
    "exclude_st": True,
    "exclude_suspended": True,
    "exclude_one_word_limit": True,
}

_PANEL_BASE_COLS: list[str] = [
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
    "w_000300",
    "w_000905",
    "w_000852",
]

_DIAGNOSTIC_GROUP_SPECS: tuple[dict[str, Any], ...] = (
    {
        "group_key": "all_a_neutral",
        "label": "全 A 行业+市值双中性（基准）",
        "universe_id": "ALL_A",
        "neutralized": True,
        "neutralize_industry": "sw_l1",
        "neutralize_size": True,
        "standardize_method": "zscore",
    },
    {
        "group_key": "all_a_raw",
        "label": "全 A 原始未中性",
        "universe_id": "ALL_A",
        "neutralized": False,
        "neutralize_industry": "none",
        "neutralize_size": False,
        "standardize_method": "zscore",
    },
    {
        "group_key": "hs300_neutral",
        "label": "沪深 300 成分内双中性",
        "universe_id": "HS300",
        "neutralized": True,
        "neutralize_industry": "sw_l1",
        "neutralize_size": True,
        "standardize_method": "zscore",
    },
    {
        "group_key": "zz500_neutral",
        "label": "中证 500 成分内双中性",
        "universe_id": "ZZ500",
        "neutralized": True,
        "neutralize_industry": "sw_l1",
        "neutralize_size": True,
        "standardize_method": "zscore",
    },
    {
        "group_key": "zz1000_neutral",
        "label": "中证 1000 成分内双中性",
        "universe_id": "ZZ1000",
        "neutralized": True,
        "neutralize_industry": "sw_l1",
        "neutralize_size": True,
        "standardize_method": "zscore",
    },
    {
        "group_key": "all_a_rank",
        "label": "全 A 截尾 Rank 稳健组",
        "universe_id": "ALL_A",
        "neutralized": True,
        "neutralize_industry": "sw_l1",
        "neutralize_size": True,
        "winsorize_method": "quantile",
        "winsorize_lower_q": 0.05,
        "winsorize_upper_q": 0.95,
        "standardize_method": "rank",
    },
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_traditional_baseline_factor(
    factor_id: str,
    *,
    category: str | None = None,
    compute_mode: str | None = None,
    source_kind: str | None = None,
) -> bool:
    """Return True for built-in traditional/style baseline factors exempt from reskin red cards."""
    fid = (factor_id or "").strip().lower()
    return (
        fid.startswith("style_")
        or fid.startswith("classic_")
        or (category or "").strip().lower() == "style_barra"
        or (compute_mode or "").strip().lower() == "qdc_native"
        or (source_kind or "").strip().lower() == "paid_vendor"
    )


def _open_app_ro() -> sqlite3.Connection | None:
    """Open serendipity_app SQLite strictly read-only (`?mode=ro`) with zero writes."""
    db_path = get_v2_db_path()
    if not db_path.is_file():
        return None
    try:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.Error:
        return None


def _load_factor_meta_ro(factor_id: str) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "factor_id": factor_id,
        "name": factor_id,
        "category": "custom",
        "compute_mode": "unknown",
        "source_kind": "in_house",
        "status": "validated",
        "active_version": "v1",
        "is_traditional_baseline": is_traditional_baseline_factor(factor_id),
    }
    conn = _open_app_ro()
    if conn is None:
        return meta
    try:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_factor_v1'"
        ).fetchone()
        if not has_tbl:
            return meta
        row = conn.execute(
            """
            SELECT factor_id, name, category, compute_mode, source_kind, status, active_version
            FROM quant_factor_v1
            WHERE factor_id = ?
            """,
            (factor_id,),
        ).fetchone()
        if row is not None:
            cat = str(row["category"] or "custom")
            cm = str(row["compute_mode"] or "unknown")
            sk = str(row["source_kind"] or "in_house")
            meta.update(
                {
                    "name": str(row["name"] or factor_id),
                    "category": cat,
                    "compute_mode": cm,
                    "source_kind": sk,
                    "status": str(row["status"] or "validated"),
                    "active_version": str(row["active_version"] or "v1"),
                    "is_traditional_baseline": is_traditional_baseline_factor(
                        factor_id, category=cat, compute_mode=cm, source_kind=sk
                    ),
                }
            )
    finally:
        conn.close()
    return meta


def _list_active_registered_factors_ro(limit: int = 30) -> list[dict[str, Any]]:
    conn = _open_app_ro()
    if conn is None:
        return []
    try:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_factor_v1'"
        ).fetchone()
        if not has_tbl:
            return []
        rows = conn.execute(
            """
            SELECT factor_id, name, category, compute_mode, source_kind, status, active_version
            FROM quant_factor_v1
            WHERE status <> 'deprecated'
            ORDER BY
                CASE WHEN category = 'style_barra' THEN 1 ELSE 0 END ASC,
                factor_id ASC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            fid = str(r["factor_id"])
            cat = str(r["category"] or "custom")
            cm = str(r["compute_mode"] or "unknown")
            sk = str(r["source_kind"] or "in_house")
            out.append(
                {
                    "factor_id": fid,
                    "name": str(r["name"] or fid),
                    "category": cat,
                    "compute_mode": cm,
                    "source_kind": sk,
                    "status": str(r["status"] or "validated"),
                    "active_version": str(r["active_version"] or "v1"),
                    "is_traditional_baseline": is_traditional_baseline_factor(
                        fid, category=cat, compute_mode=cm, source_kind=sk
                    ),
                }
            )
        return out
    finally:
        conn.close()


def _load_factor_values_ro(
    factor_id: str,
    *,
    version: str | None = None,
    config: QuantStudioConfig | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> pl.DataFrame:
    """Read-only factor Parquet loader (never touches SQLite WAL or write locks)."""
    cfg = config or get_quant_config()
    rel_path: str | None = None

    conn = _open_app_ro()
    if conn is not None:
        try:
            has_ver = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_factor_version_v1'"
            ).fetchone()
            if has_ver:
                if version:
                    row = conn.execute(
                        "SELECT parquet_rel_path FROM quant_factor_version_v1 WHERE factor_id = ? AND version = ?",
                        (factor_id, version),
                    ).fetchone()
                else:
                    row = conn.execute(
                        """
                        SELECT v.parquet_rel_path
                        FROM quant_factor_v1 f
                        JOIN quant_factor_version_v1 v
                          ON f.factor_id = v.factor_id AND f.active_version = v.version
                        WHERE f.factor_id = ?
                        """,
                        (factor_id,),
                    ).fetchone()
                if row and row["parquet_rel_path"]:
                    rel_path = str(row["parquet_rel_path"])
        finally:
            conn.close()

    if rel_path:
        path = cfg.quant_lake_root / rel_path
    else:
        path = cfg.factors_dir / factor_id / f"{version or 'v1'}.parquet"

    if not path.is_file():
        raise FileNotFoundError(f"Cached parquet not found for factor '{factor_id}' ({path})")

    lf = pl.scan_parquet(str(path))
    if start_date:
        lf = lf.filter(pl.col("trade_day") >= str(start_date)[:10])
    if end_date:
        lf = lf.filter(pl.col("trade_day") <= str(end_date)[:10])
    return lf.collect()


def _pre_filter_panel(panel: pl.DataFrame) -> pl.DataFrame:
    """Apply standard hygiene tradability filters ONCE on the shared PIT panel."""
    if panel.is_empty():
        return panel
    expr = pl.lit(True)
    if "is_st" in panel.columns:
        expr = expr & (pl.col("is_st").fill_null(0) == 0)
    if "is_suspended" in panel.columns:
        expr = expr & (pl.col("is_suspended").fill_null(0) == 0)
    if "is_one_word_limit_up" in panel.columns:
        expr = expr & (pl.col("is_one_word_limit_up").fill_null(0) == 0)
    if "is_one_word_limit_down" in panel.columns:
        expr = expr & (pl.col("is_one_word_limit_down").fill_null(0) == 0)
    if "listed_days" in panel.columns:
        expr = expr & (pl.col("listed_days").is_null() | (pl.col("listed_days") >= 60))
    out = panel.filter(expr)
    if "market_cap" in out.columns:
        out = out.with_columns(
            pl.when(pl.col("market_cap").is_finite() & (pl.col("market_cap") > 0))
            .then(pl.col("market_cap").cast(pl.Float64).log())
            .otherwise(None)
            .alias("_log_mc")
        )
    else:
        out = out.with_columns(pl.lit(None, dtype=pl.Float64).alias("_log_mc"))
    if "sw_l1_code" in out.columns:
        out = out.with_columns(pl.col("sw_l1_code").cast(pl.Utf8).fill_null("__OTHER__").alias("_ind_key"))
    else:
        out = out.with_columns(pl.lit("__OTHER__").alias("_ind_key"))
    return out


def _fast_preprocess_polars(
    factor_df: pl.DataFrame,
    filtered_panel: pl.DataFrame,
    *,
    winsorize_method: str = "mad",
    winsorize_n: float = 3.0,
    winsorize_lower_q: float = 0.01,
    winsorize_upper_q: float = 0.99,
    neutralize_industry: str = "sw_l1",
    neutralize_size: bool = True,
    standardize_method: str = "zscore",
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Exact vectorized Polars preprocessing using Frisch-Waugh-Lovell OLS neutralization.

    Mathematically identical to daily OLS on [sw_l1 dummies, log(market_cap)],
    executing 10x-30x faster on 10M-row multi-year A-share panels with zero Python loops.
    """
    if factor_df.is_empty() or filtered_panel.is_empty():
        empty = pl.DataFrame(
            schema={
                "trade_day": pl.Utf8,
                "instrument_id": pl.Utf8,
                "raw_value": pl.Float64,
                "factor_value": pl.Float64,
            }
        )
        return empty, {"input_rows": 0, "after_filter_rows": 0, "nan_filled_count": 0, "nan_fill_rate": 0.0}

    df = filtered_panel.join(
        factor_df.select(
            "trade_day",
            "instrument_id",
            pl.col("raw_value").cast(pl.Float64),
        ),
        on=["trade_day", "instrument_id"],
        how="left",
    )
    after_filter_rows = df.height

    # Normalize non-finite values to null so Polars aggregations ignore them cleanly
    df = df.with_columns(
        pl.when(pl.col("raw_value").is_finite())
        .then(pl.col("raw_value"))
        .otherwise(None)
        .alias("_v")
    )

    # 1. Cross-sectional winsorization (only when >= 5 valid values on trade_day)
    if winsorize_method == "mad":
        df = (
            df.with_columns(
                pl.col("_v").count().over("trade_day").alias("_cnt"),
                pl.col("_v").median().over("trade_day").alias("_med"),
            )
            .with_columns(
                ((pl.col("_v") - pl.col("_med")).abs().median().over("trade_day") * 1.4826).alias("_mad")
            )
            .with_columns(
                pl.when((pl.col("_cnt") >= 5) & (pl.col("_mad") > 1e-12) & pl.col("_v").is_not_null())
                .then(
                    pl.col("_v").clip(
                        pl.col("_med") - float(winsorize_n) * pl.col("_mad"),
                        pl.col("_med") + float(winsorize_n) * pl.col("_mad"),
                    )
                )
                .otherwise(pl.col("_v"))
                .alias("_v")
            )
            .drop(["_cnt", "_med", "_mad"])
        )
    elif winsorize_method == "quantile":
        df = (
            df.with_columns(
                pl.col("_v").count().over("trade_day").alias("_cnt"),
                pl.col("_v").quantile(float(winsorize_lower_q)).over("trade_day").alias("_lo"),
                pl.col("_v").quantile(float(winsorize_upper_q)).over("trade_day").alias("_hi"),
            )
            .with_columns(
                pl.when((pl.col("_cnt") >= 5) & pl.col("_v").is_not_null())
                .then(pl.col("_v").clip(pl.col("_lo"), pl.col("_hi")))
                .otherwise(pl.col("_v"))
                .alias("_v")
            )
            .drop(["_cnt", "_lo", "_hi"])
        )

    # 2. Exact Frisch-Waugh-Lovell OLS Neutralization (sw_l1 + log(market_cap))
    do_ind = neutralize_industry == "sw_l1" and "_ind_key" in df.columns
    do_size = neutralize_size and "_log_mc" in df.columns
    if do_ind and do_size:
        df = (
            df.with_columns(
                (pl.col("_v").is_not_null() & pl.col("_log_mc").is_not_null()).alias("_ok")
            )
            .with_columns(
                pl.when(pl.col("_ok")).then(pl.col("_v")).otherwise(None).alias("_vy"),
                pl.when(pl.col("_ok")).then(pl.col("_log_mc")).otherwise(None).alias("_vx"),
            )
            .with_columns(
                (pl.col("_vy") - pl.col("_vy").mean().over(["trade_day", "_ind_key"])).alias("_yt"),
                (pl.col("_vx") - pl.col("_vx").mean().over(["trade_day", "_ind_key"])).alias("_xt"),
            )
            .with_columns(
                (pl.col("_xt") * pl.col("_yt")).sum().over("trade_day").alias("_sxy"),
                (pl.col("_xt") * pl.col("_xt")).sum().over("trade_day").alias("_sxx"),
            )
            .with_columns(
                pl.when(pl.col("_ok"))
                .then(
                    pl.when(pl.col("_sxx") > 1e-12)
                    .then(pl.col("_yt") - (pl.col("_sxy") / pl.col("_sxx")) * pl.col("_xt"))
                    .otherwise(pl.col("_yt"))
                )
                .otherwise(None)
                .alias("_v")
            )
            .drop(["_ok", "_vy", "_vx", "_yt", "_xt", "_sxy", "_sxx"])
        )
    elif do_ind:
        df = df.with_columns(
            (pl.col("_v") - pl.col("_v").mean().over(["trade_day", "_ind_key"])).alias("_v")
        )
    elif do_size:
        df = (
            df.with_columns(
                (pl.col("_v").is_not_null() & pl.col("_log_mc").is_not_null()).alias("_ok")
            )
            .with_columns(
                pl.when(pl.col("_ok")).then(pl.col("_v")).otherwise(None).alias("_vy"),
                pl.when(pl.col("_ok")).then(pl.col("_log_mc")).otherwise(None).alias("_vx"),
            )
            .with_columns(
                (pl.col("_vy") - pl.col("_vy").mean().over("trade_day")).alias("_yt"),
                (pl.col("_vx") - pl.col("_vx").mean().over("trade_day")).alias("_xt"),
            )
            .with_columns(
                (pl.col("_xt") * pl.col("_yt")).sum().over("trade_day").alias("_sxy"),
                (pl.col("_xt") * pl.col("_xt")).sum().over("trade_day").alias("_sxx"),
            )
            .with_columns(
                pl.when(pl.col("_ok"))
                .then(
                    pl.when(pl.col("_sxx") > 1e-12)
                    .then(pl.col("_yt") - (pl.col("_sxy") / pl.col("_sxx")) * pl.col("_xt"))
                    .otherwise(pl.col("_yt"))
                )
                .otherwise(None)
                .alias("_v")
            )
            .drop(["_ok", "_vy", "_vx", "_yt", "_xt", "_sxy", "_sxx"])
        )

    # 3. Cross-sectional standardization
    if standardize_method == "zscore":
        df = (
            df.with_columns(
                pl.col("_v").count().over("trade_day").alias("_cnt"),
                pl.col("_v").mean().over("trade_day").alias("_mu"),
                pl.col("_v").std(ddof=0).over("trade_day").alias("_sd"),
            )
            .with_columns(
                pl.when((pl.col("_cnt") >= 2) & pl.col("_v").is_not_null())
                .then(
                    pl.when(pl.col("_sd") > 1e-12)
                    .then((pl.col("_v") - pl.col("_mu")) / pl.col("_sd"))
                    .otherwise(0.0)
                )
                .otherwise(pl.col("_v"))
                .alias("factor_value")
            )
            .drop(["_v", "_cnt", "_mu", "_sd"])
        )
    elif standardize_method == "rank":
        df = (
            df.with_columns(
                pl.col("_v").count().over("trade_day").alias("_cnt"),
                pl.col("_v").rank(method="average").over("trade_day").alias("_rk"),
            )
            .with_columns(
                pl.when((pl.col("_cnt") >= 2) & pl.col("_v").is_not_null())
                .then((pl.col("_rk") - 1.0) / (pl.col("_cnt") - 1.0))
                .otherwise(pl.col("_v"))
                .alias("factor_value")
            )
            .drop(["_v", "_cnt", "_rk"])
        )
    else:
        df = df.rename({"_v": "factor_value"})

    report = {
        "input_rows": after_filter_rows,
        "after_filter_rows": after_filter_rows,
        "nan_filled_count": 0,
        "nan_fill_rate": 0.0,
        "engine": "polars_fwl_vectorized",
    }
    return df, report


def _slice_panel_by_universe(panel: pl.DataFrame, universe_id: str) -> pl.DataFrame:
    u_key = str(universe_id).strip().upper()
    if u_key in {"ALL", "ALL_A", "CN_ALL_A"}:
        return panel
    idx_code = ALIAS_TO_INDEX_CODE.get(u_key)
    if idx_code is not None:
        _, _, wcol = BROAD_INDEX_SPECS[idx_code]
        if wcol in panel.columns:
            return panel.filter(pl.col(wcol).is_not_null())
        return panel.head(0)
    return panel.head(0)


def _pick_best_horizon(
    horizon_decay: Sequence[dict[str, Any]],
    fallback_horizon: int = 5,
) -> int:
    best_h: int | None = None
    best_score = -1.0
    for row in horizon_decay:
        valid_days = int(row.get("valid_days") or 0)
        icir = row.get("rank_icir")
        if valid_days >= 5 and icir is not None and math.isfinite(float(icir)):
            score = abs(float(icir))
            if score > best_score:
                best_score = score
                best_h = int(row["horizon_days"])
    return best_h if best_h is not None else int(fallback_horizon)


def _extract_cost20_returns(
    cost_decay: Sequence[dict[str, Any]],
) -> tuple[float | None, float | None]:
    target: dict[str, Any] | None = None
    for item in cost_decay:
        if abs(float(item.get("cost_bps", -1.0)) - 20.0) < 0.01:
            target = item
            break
    if target is None and cost_decay:
        target = cost_decay[0]
    if target is None:
        return None, None
    return (
        _safe_float(target.get("ls_annualized_return")),
        _safe_float(target.get("top_annualized_return")),
    )


def _build_group_summary_row(
    spec: dict[str, Any],
    ic_df: pl.DataFrame,
    ic_summary: dict[str, Any],
    quantile_res: dict[str, Any],
) -> dict[str, Any]:
    avg_stocks = _safe_float(ic_df["n_stocks"].mean(), digits=1) if not ic_df.is_empty() else None
    ew_ls_ann = _safe_float(
        ((quantile_res.get("equal_weight") or {}).get("summary") or {})
        .get("long_short", {})
        .get("annualized_return")
    )
    vw_ls_ann = _safe_float(
        ((quantile_res.get("cap_weight") or {}).get("summary") or {})
        .get("long_short", {})
        .get("annualized_return")
    )
    mono = quantile_res.get("monotonicity") or {}
    turn = quantile_res.get("turnover") or {}
    c20_ls, c20_top = _extract_cost20_returns(quantile_res.get("cost_decay") or [])
    return {
        "group_key": spec["group_key"],
        "label": spec["label"],
        "universe_id": spec["universe_id"],
        "neutralized": bool(spec["neutralized"]),
        "standardize_method": spec["standardize_method"],
        "valid_days": int(ic_summary.get("valid_days") or 0),
        "avg_stocks": avg_stocks,
        "rank_ic_mean": ic_summary.get("rank_ic_mean"),
        "rank_icir": ic_summary.get("rank_icir"),
        "rank_ic_nw_t": ic_summary.get("rank_ic_nw_t"),
        "rank_ic_win_rate": ic_summary.get("rank_ic_win_rate"),
        "monotonicity_score": mono.get("score"),
        "is_strictly_monotonic": bool(mono.get("is_strictly_monotonic", False)),
        "top_turnover_mean": turn.get("top_mean"),
        "ew_ls_annualized_return": ew_ls_ann,
        "vw_ls_annualized_return": vw_ls_ann,
        "cost_20bps_ls_annualized_return": c20_ls,
        "cost_20bps_top_annualized_return": c20_top,
    }


def _compute_in_memory_correlation_matrix(
    frames: dict[str, pl.DataFrame],
    factor_order: Sequence[str],
    *,
    max_sample_days: int = 60,
) -> dict[str, Any]:
    fids = [f for f in factor_order if f in frames and not frames[f].is_empty()]
    if len(fids) < 2:
        return {
            "factors": fids,
            "sample_days": 0,
            "matrix": [[1.0]] if len(fids) == 1 else [],
            "pairs": [],
        }

    all_days: set[str] | None = None
    for fid in fids:
        days_here = set(frames[fid]["trade_day"].unique().to_list())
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


def _select_low_corr_winners(
    rows: Sequence[dict[str, Any]],
    corr_data: dict[str, Any],
    *,
    max_picks: int = 3,
    corr_threshold: float = 0.45,
) -> tuple[list[str], str]:
    pair_lookup: dict[tuple[str, str], float | None] = {}
    for p in corr_data.get("pairs") or []:
        fa, fb, rv = str(p["factor_a"]), str(p["factor_b"]), p.get("rank_corr")
        pair_lookup[(fa, fb)] = rv
        pair_lookup[(fb, fa)] = rv

    selected: list[dict[str, Any]] = []
    for row in rows:
        if len(selected) >= max_picks:
            break
        abs_ic = row.get("abs_rank_ic_mean")
        nw_t = row.get("rank_ic_nw_t")
        c20_ls = row.get("cost_20bps_ls_annualized_return")
        if abs_ic is None or float(abs_ic) < 0.015:
            continue
        if nw_t is None or abs(float(nw_t)) < 1.96:
            continue
        if c20_ls is not None and float(c20_ls) <= 0.0:
            continue

        fid = str(row["factor_id"])
        conflict = False
        for prev in selected:
            cv = pair_lookup.get((fid, str(prev["factor_id"])))
            if cv is not None and abs(float(cv)) >= corr_threshold:
                conflict = True
                break
        if not conflict:
            selected.append(row)

    picked_ids = [str(r["factor_id"]) for r in selected]
    if not picked_ids:
        return [], "当前筛选范围内暂无同时满足 |RankIC|≥0.015、|NW-t|≥1.96 且 20bps 费后多空年化>0 的低相关候选因子。"

    max_pair_corr = 0.0
    for i in range(len(picked_ids)):
        for j in range(i + 1, len(picked_ids)):
            cv = pair_lookup.get((picked_ids[i], picked_ids[j]))
            if cv is not None:
                max_pair_corr = max(max_pair_corr, abs(float(cv)))

    parts = [
        f"{r['factor_id']}(|ICIR|={float(r['abs_rank_icir']):.2f}, T+{r['best_horizon']})"
        if r.get("abs_rank_icir") is not None
        else f"{r['factor_id']}(T+{r['best_horizon']})"
        for r in selected
    ]
    rationale = (
        f"按 |RankICIR| 降序贪心筛选 {len(picked_ids)} 个达标因子（{'、'.join(parts)}），"
        f"任意两两横截面相关系数最大值 {max_pair_corr:.2f} < {corr_threshold:.2f}，兼顾收益强度与低冗余。"
    )
    return picked_ids, rationale


def run_single_factor_diagnostic(
    *,
    factor_id: str | None = None,
    factor_version: str | None = None,
    factor_df: pl.DataFrame | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    auto_peak_horizon: bool = True,
    primary_horizon: int = 5,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    include_orthogonality: bool = True,
    ortho_max_sample_days: int = 40,
    provider: QdcDuckDbPanelProvider | None = None,
    shared_panel: pl.DataFrame | None = None,
    shared_filtered_panel: pl.DataFrame | None = None,
    shared_fwd_df: pl.DataFrame | None = None,
    shared_regime_df: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """Run one-click 6-group full-dimension single-factor diagnostic (strictly read-only, 0 LLM)."""
    t0 = perf_counter()
    prov = provider or QdcDuckDbPanelProvider()

    if factor_df is None:
        if not factor_id:
            raise ValueError("Either factor_id or factor_df must be provided")
        factor_df = _load_factor_values_ro(
            factor_id,
            version=factor_version,
            config=prov.config,
            start_date=start_date,
            end_date=end_date,
        )

    eff_fid = factor_id or "adhoc"
    factor_meta = _load_factor_meta_ro(eff_fid)
    eff_ver = factor_version or str(factor_meta.get("active_version") or "v1")
    eff_horizons = sorted(set(int(h) for h in horizons if int(h) >= 1) | {max(1, int(primary_horizon))})

    # 1. Single shared read of full A-share PIT panel (clamping bounds to factor coverage)
    panel_start = start_date
    panel_end = end_date
    if not factor_df.is_empty():
        f_min = str(factor_df["trade_day"].min())
        f_max = str(factor_df["trade_day"].max())
        if not panel_start or f_min > str(panel_start)[:10]:
            panel_start = f_min
        if not panel_end or f_max < str(panel_end)[:10]:
            panel_end = f_max

    def _clamp_days(df_in: pl.DataFrame) -> pl.DataFrame:
        out_df = df_in
        if panel_start:
            out_df = out_df.filter(pl.col("trade_day") >= str(panel_start)[:10])
        if panel_end:
            out_df = out_df.filter(pl.col("trade_day") <= str(panel_end)[:10])
        return out_df

    if shared_panel is not None:
        panel = _clamp_days(shared_panel)
    else:
        panel = prov.get_panel(
            start_date=panel_start,
            end_date=end_date,
            universe="ALL_A",
            columns=_PANEL_BASE_COLS,
        )

    needed_fwd_cols = {f"fwd_ret_{h}" for h in eff_horizons}
    if shared_fwd_df is not None and needed_fwd_cols.issubset(set(shared_fwd_df.columns)):
        fwd_df = _clamp_days(shared_fwd_df)
    else:
        fwd_df = _compute_forward_returns(panel, eff_horizons)

    if shared_filtered_panel is not None:
        filtered_panel = _clamp_days(shared_filtered_panel)
    else:
        filtered_panel = _pre_filter_panel(panel)

    if shared_regime_df is not None:
        regime_df = _clamp_days(shared_regime_df)
    else:
        regime_df = prov.get_market_regime_series(start_date=panel_start, end_date=end_date)

    # 2. Primary baseline group: all_a_neutral (vectorized Polars FWL)
    primary_spec = _DIAGNOSTIC_GROUP_SPECS[0]
    primary_processed, primary_pp_report = _fast_preprocess_polars(
        factor_df,
        filtered_panel,
        winsorize_method="mad",
        winsorize_n=3.0,
        neutralize_industry="sw_l1",
        neutralize_size=True,
        standardize_method="zscore",
    )
    primary_eval_df = primary_processed.join(fwd_df, on=["trade_day", "instrument_id"], how="left")

    # 3. Sweep all 6 horizons on primary group & auto-select best_horizon
    horizon_ic_dfs: dict[int, pl.DataFrame] = {}
    horizon_decay: list[dict[str, Any]] = []
    for h in eff_horizons:
        h_ic_df = _daily_ic_stats(primary_eval_df, "factor_value", f"fwd_ret_{h}")
        horizon_ic_dfs[h] = h_ic_df
        h_sum = _summarize_ic_df(h_ic_df, nw_lags=max(1, h - 1) if h > 1 else None)
        horizon_decay.append({"horizon_days": h, **h_sum})

    best_horizon = (
        _pick_best_horizon(horizon_decay, fallback_horizon=primary_horizon)
        if auto_peak_horizon
        else int(primary_horizon)
    )
    prim_col = f"fwd_ret_{best_horizon}"
    nw_lags = max(1, best_horizon - 1) if best_horizon > 1 else None

    primary_ic_df = horizon_ic_dfs.get(best_horizon)
    if primary_ic_df is None:
        primary_ic_df = _daily_ic_stats(primary_eval_df, "factor_value", prim_col)
    primary_ic_summary = _summarize_ic_df(primary_ic_df, nw_lags=nw_lags)

    ic_series: list[dict[str, Any]] = []
    cum_ic = 0.0
    cum_ric = 0.0
    for row in primary_ic_df.iter_rows(named=True):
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

    primary_quantiles = _compute_quantile_nav_and_turnover(
        primary_eval_df,
        ret_col=prim_col,
        n_quantiles=5,
        cost_bps_list=DEFAULT_COST_BPS,
    )
    primary_autocorr = _compute_factor_autocorrelation(primary_processed)
    primary_regime_slices = _compute_regime_slicing(primary_ic_df, primary_quantiles, regime_df)
    primary_size_hm, primary_ind_hm = _compute_size_and_industry_heatmaps(primary_eval_df, ret_col=prim_col)
    primary_extremes = _extract_extreme_samples(primary_eval_df, ret_col=prim_col, top_n=10)

    valid_days = int(primary_ic_summary["valid_days"])
    sample_guard = classify_sample_adequacy(valid_days)
    eff_start = str(primary_ic_df["trade_day"].min()) if not primary_ic_df.is_empty() else (start_date or "")
    eff_end = str(primary_ic_df["trade_day"].max()) if not primary_ic_df.is_empty() else (end_date or "")

    groups: list[dict[str, Any]] = [
        _build_group_summary_row(primary_spec, primary_ic_df, primary_ic_summary, primary_quantiles)
    ]

    # 4. Remaining 5 golden comparison groups + optional 183-dim ortho in parallel (GIL released by Polars/BLAS/DuckDB)
    fwd_single = fwd_df.select(["trade_day", "instrument_id", prim_col])

    def _run_secondary_group(spec: dict[str, Any]) -> dict[str, Any]:
        sub_panel = _slice_panel_by_universe(filtered_panel, spec["universe_id"])
        g_processed, _ = _fast_preprocess_polars(
            factor_df,
            sub_panel,
            winsorize_method=spec.get("winsorize_method", "mad"),
            winsorize_n=3.0,
            winsorize_lower_q=float(spec.get("winsorize_lower_q", 0.01)),
            winsorize_upper_q=float(spec.get("winsorize_upper_q", 0.99)),
            neutralize_industry=spec["neutralize_industry"],
            neutralize_size=bool(spec["neutralize_size"]),
            standardize_method=spec["standardize_method"],
        )
        g_eval_df = g_processed.join(fwd_single, on=["trade_day", "instrument_id"], how="left")
        g_ic_df = _daily_ic_stats(g_eval_df, "factor_value", prim_col)
        g_ic_sum = _summarize_ic_df(g_ic_df, nw_lags=nw_lags)
        g_quantiles = _compute_quantile_nav_and_turnover(
            g_eval_df,
            ret_col=prim_col,
            n_quantiles=5,
            cost_bps_list=(20.0,),
        )
        return _build_group_summary_row(spec, g_ic_df, g_ic_sum, g_quantiles)

    def _run_ortho() -> dict[str, Any] | None:
        if not include_orthogonality:
            return None
        try:
            return check_factor_orthogonality(
                factor_id=eff_fid,
                factor_version=eff_ver,
                factor_df=factor_df,
                start_date=start_date,
                end_date=end_date,
                primary_horizon=best_horizon,
                max_sample_days=ortho_max_sample_days,
                provider=prov,
            )
        except (FileNotFoundError, ValueError) as exc:
            return {
                "status": "unavailable",
                "factor_id": eff_fid,
                "reason": str(exc),
                "writes_performed": False,
                "llm_calls": 0,
            }

    max_workers = min(6, max(2, os.cpu_count() or 4))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        grp_futs = [pool.submit(_run_secondary_group, spec) for spec in _DIAGNOSTIC_GROUP_SPECS[1:]]
        ortho_fut = pool.submit(_run_ortho) if include_orthogonality else None
        for fut in grp_futs:
            groups.append(fut.result())
        orthogonality = ortho_fut.result() if ortho_fut is not None else None

    # 5. Neutralization retention, suggested direction, best universe
    grp_map = {g["group_key"]: g for g in groups}
    neu_ic = grp_map["all_a_neutral"].get("rank_ic_mean")
    raw_ic = grp_map["all_a_raw"].get("rank_ic_mean")
    neutralization_retention: float | None = None
    if neu_ic is not None and raw_ic is not None and abs(float(raw_ic)) > 1e-9:
        neutralization_retention = _safe_float(abs(float(neu_ic)) / abs(float(raw_ic)), digits=4)

    suggested_direction = -1 if (neu_ic is not None and float(neu_ic) < 0) else 1

    best_universe_key: str | None = None
    best_u_score = -1.0
    for uk in ("all_a_neutral", "hs300_neutral", "zz500_neutral", "zz1000_neutral"):
        g = grp_map.get(uk)
        if g and int(g.get("valid_days") or 0) >= 5 and g.get("rank_icir") is not None:
            sc = abs(float(g["rank_icir"]))
            if sc > best_u_score:
                best_u_score = sc
                best_universe_key = uk

    now_iso = _utc_now_iso()
    elapsed = round(perf_counter() - t0, 3)

    primary_detail: dict[str, Any] = {
        "eval_run_id": f"diag_{eff_fid}",
        "factor_id": eff_fid,
        "factor_version": eff_ver,
        "universe_id": "ALL_A",
        "template_id": None,
        "start_date": eff_start,
        "end_date": eff_end,
        "primary_horizon": best_horizon,
        "trading_days": valid_days,
        "sample_adequacy": sample_guard["level"],
        "sample_adequacy_detail": sample_guard,
        "preprocessing": primary_pp_report,
        "ic_summary": primary_ic_summary,
        "ic_series": ic_series,
        "horizon_decay": horizon_decay,
        "quantiles": primary_quantiles,
        "autocorrelation": primary_autocorr,
        "regime_slices": primary_regime_slices,
        "size_ic_heatmap": primary_size_hm,
        "industry_ic_heatmap": primary_ind_hm,
        "extreme_samples": primary_extremes,
        "elapsed_seconds": elapsed,
        "created_at": now_iso,
    }

    return {
        "factor_id": eff_fid,
        "factor_version": eff_ver,
        "factor_meta": factor_meta,
        "hygiene_defaults": dict(HYGIENE_DEFAULTS_META),
        "start_date": eff_start,
        "end_date": eff_end,
        "trading_days": valid_days,
        "sample_adequacy": sample_guard["level"],
        "sample_adequacy_detail": sample_guard,
        "auto_peak_horizon": bool(auto_peak_horizon),
        "best_horizon": best_horizon,
        "suggested_direction": suggested_direction,
        "best_universe_key": best_universe_key,
        "neutralization_retention": neutralization_retention,
        "horizon_decay": horizon_decay,
        "groups": groups,
        "primary_detail": primary_detail,
        "orthogonality": orthogonality,
        "writes_performed": False,
        "llm_calls": 0,
        "elapsed_seconds": elapsed,
        "created_at": now_iso,
    }


def run_factor_tournament(
    *,
    factor_ids: Sequence[str] | None = None,
    factor_frames: dict[str, pl.DataFrame] | None = None,
    universe_id: str = "ALL_A",
    neutralize: bool = True,
    auto_peak_horizon: bool = True,
    primary_horizon: int = 5,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    start_date: str | None = None,
    end_date: str | None = None,
    corr_max_sample_days: int = 60,
    provider: QdcDuckDbPanelProvider | None = None,
) -> dict[str, Any]:
    """Run batch tournament across registered factors sharing a single PIT panel read (0 writes, 0 LLM)."""
    t0 = perf_counter()
    prov = provider or QdcDuckDbPanelProvider()
    eff_horizons = sorted(set(int(h) for h in horizons if int(h) >= 1) | {max(1, int(primary_horizon))})

    # 1. Resolve candidate factor metadata list (max 30)
    meta_list: list[dict[str, Any]] = []
    if factor_frames is not None:
        keys = list(factor_ids) if factor_ids else list(factor_frames.keys())
        seen: set[str] = set()
        for raw_fid in keys:
            fid = str(raw_fid).strip()
            if not fid or fid in seen:
                continue
            seen.add(fid)
            meta_list.append(_load_factor_meta_ro(fid))
            if len(meta_list) >= 30:
                break
    elif factor_ids:
        seen = set()
        for raw_fid in factor_ids:
            fid = str(raw_fid).strip()
            if not fid or fid in seen:
                continue
            seen.add(fid)
            meta_list.append(_load_factor_meta_ro(fid))
            if len(meta_list) >= 30:
                break
    else:
        meta_list = _list_active_registered_factors_ro(limit=30)

    # 2. Preload candidate factor Parquet DataFrames in memory (fast) & skip missing
    skipped_factors: list[dict[str, str]] = []
    loaded_frames: dict[str, pl.DataFrame] = {}
    active_metas: list[dict[str, Any]] = []
    min_factor_day: str | None = None
    for meta in meta_list:
        fid = str(meta["factor_id"])
        try:
            if factor_frames is not None and fid in factor_frames:
                fdf = factor_frames[fid]
            else:
                fdf = _load_factor_values_ro(
                    fid,
                    version=str(meta.get("active_version") or "v1"),
                    config=prov.config,
                    start_date=start_date,
                    end_date=end_date,
                )
        except FileNotFoundError as exc:
            skipped_factors.append({"factor_id": fid, "reason": str(exc)})
            continue

        if fdf.is_empty():
            skipped_factors.append({"factor_id": fid, "reason": "empty_factor_values"})
            continue

        loaded_frames[fid] = fdf
        active_metas.append(meta)
        f_min = str(fdf["trade_day"].min())
        if min_factor_day is None or f_min < min_factor_day:
            min_factor_day = f_min

    # 3. Single shared PIT panel read + 6-horizon forward returns
    panel_start = start_date
    if min_factor_day and (not panel_start or min_factor_day > str(panel_start)[:10]):
        panel_start = min_factor_day

    panel = prov.get_panel(
        start_date=panel_start,
        end_date=end_date,
        universe=universe_id,
        columns=_PANEL_BASE_COLS,
    )
    fwd_df = _compute_forward_returns(panel, eff_horizons)
    filtered_panel = _pre_filter_panel(panel)

    def _eval_one_factor(meta: dict[str, Any]) -> dict[str, Any]:
        fid = str(meta["factor_id"])
        fdf = loaded_frames[fid]
        f_min_d = str(fdf["trade_day"].min())
        f_max_d = str(fdf["trade_day"].max())
        sub_panel = filtered_panel.filter((pl.col("trade_day") >= f_min_d) & (pl.col("trade_day") <= f_max_d))
        processed, _ = _fast_preprocess_polars(
            fdf,
            sub_panel,
            winsorize_method="mad",
            winsorize_n=3.0,
            neutralize_industry="sw_l1" if neutralize else "none",
            neutralize_size=bool(neutralize),
            standardize_method="zscore",
        )
        eval_df = processed.join(fwd_df, on=["trade_day", "instrument_id"], how="left")

        if auto_peak_horizon:
            h_summaries: list[dict[str, Any]] = []
            h_ic_map: dict[int, tuple[pl.DataFrame, dict[str, Any]]] = {}
            for h in eff_horizons:
                hic = _daily_ic_stats(eval_df, "factor_value", f"fwd_ret_{h}")
                hsum = _summarize_ic_df(hic, nw_lags=max(1, h - 1) if h > 1 else None)
                h_ic_map[h] = (hic, hsum)
                h_summaries.append({"horizon_days": h, **hsum})
            best_h = _pick_best_horizon(h_summaries, fallback_horizon=primary_horizon)
            best_ic_df, best_ic_sum = h_ic_map[best_h]
        else:
            best_h = int(primary_horizon)
            best_ic_df = _daily_ic_stats(eval_df, "factor_value", f"fwd_ret_{best_h}")
            best_ic_sum = _summarize_ic_df(best_ic_df, nw_lags=max(1, best_h - 1) if best_h > 1 else None)

        qres = _compute_quantile_nav_and_turnover(
            eval_df,
            ret_col=f"fwd_ret_{best_h}",
            n_quantiles=5,
            cost_bps_list=(20.0,),
        )
        vdays = int(best_ic_sum.get("valid_days") or 0)
        sg = classify_sample_adequacy(vdays)
        ric = best_ic_sum.get("rank_ic_mean")
        ricir = best_ic_sum.get("rank_icir")
        ew_ls_ann = _safe_float(
            ((qres.get("equal_weight") or {}).get("summary") or {})
            .get("long_short", {})
            .get("annualized_return")
        )
        vw_ls_ann = _safe_float(
            ((qres.get("cap_weight") or {}).get("summary") or {})
            .get("long_short", {})
            .get("annualized_return")
        )
        c20_ls, _ = _extract_cost20_returns(qres.get("cost_decay") or [])
        mono = qres.get("monotonicity") or {}
        turn = qres.get("turnover") or {}

        return {
            "factor_id": fid,
            "name": meta["name"],
            "category": meta["category"],
            "compute_mode": meta["compute_mode"],
            "source_kind": meta["source_kind"],
            "is_traditional_baseline": bool(meta["is_traditional_baseline"]),
            "best_horizon": best_h,
            "suggested_direction": -1 if (ric is not None and float(ric) < 0) else 1,
            "valid_days": vdays,
            "rank_ic_mean": ric,
            "abs_rank_ic_mean": _safe_float(abs(float(ric))) if ric is not None else None,
            "rank_icir": ricir,
            "abs_rank_icir": _safe_float(abs(float(ricir))) if ricir is not None else None,
            "rank_ic_nw_t": best_ic_sum.get("rank_ic_nw_t"),
            "rank_ic_win_rate": best_ic_sum.get("rank_ic_win_rate"),
            "monotonicity_score": mono.get("score"),
            "is_strictly_monotonic": bool(mono.get("is_strictly_monotonic", False)),
            "top_turnover_mean": turn.get("top_mean"),
            "ew_ls_annualized_return": ew_ls_ann,
            "vw_ls_annualized_return": vw_ls_ann,
            "cost_20bps_ls_annualized_return": c20_ls,
            "sample_adequacy": sg["level"],
        }

    max_workers = min(6, max(2, os.cpu_count() or 4))
    rows: list[dict[str, Any]] = []
    if active_metas:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            rows = list(pool.map(_eval_one_factor, active_metas))
    max_valid_days = max((int(r["valid_days"]) for r in rows), default=0)

    # Sort descending by |RankICIR|, then |RankIC|
    rows.sort(
        key=lambda r: (
            r["abs_rank_icir"] is not None,
            float(r["abs_rank_icir"]) if r["abs_rank_icir"] is not None else -1.0,
            float(r["abs_rank_ic_mean"]) if r["abs_rank_ic_mean"] is not None else -1.0,
        ),
        reverse=True,
    )

    ordered_fids = [str(r["factor_id"]) for r in rows]
    corr_data = _compute_in_memory_correlation_matrix(
        loaded_frames, ordered_fids, max_sample_days=corr_max_sample_days
    )
    recommended_ids, rationale = _select_low_corr_winners(rows, corr_data)

    overall_guard = classify_sample_adequacy(max_valid_days)
    elapsed = round(perf_counter() - t0, 3)

    return {
        "universe_id": universe_id,
        "neutralized": bool(neutralize),
        "auto_peak_horizon": bool(auto_peak_horizon),
        "evaluated_count": len(rows),
        "skipped_factors": skipped_factors,
        "trading_days": max_valid_days,
        "sample_adequacy": overall_guard["level"],
        "sample_adequacy_detail": overall_guard,
        "rows": rows,
        "correlation": corr_data,
        "recommended_low_corr_ids": recommended_ids,
        "recommendation_rationale": rationale,
        "writes_performed": False,
        "llm_calls": 0,
        "elapsed_seconds": elapsed,
        "created_at": _utc_now_iso(),
    }
