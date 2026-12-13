"""Cross-sectional factor preprocessing pipeline (universe, winsorization, NaN policy, OLS neutralization & standardization)."""
from __future__ import annotations

import json
from typing import Any, Literal
import uuid

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field
from scipy import stats as sp_stats

from app.db.connection import get_conn
from app.quant_studio.config import utc_now_iso
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_catalog_qdc import (
    LITE_BARRA_STYLE_IDS,
    compute_lite_barra_styles,
    load_cached_lite_barra_styles,
)


class PreprocessConfig(BaseModel):
    """Configurable cross-sectional preprocessing specification (persisted in quant_preprocess_template_v1)."""

    model_config = ConfigDict(extra="ignore")

    universe_id: str = Field(default="ALL_A")
    min_listed_days: int = Field(default=60, ge=0)
    exclude_st: bool = Field(default=True)
    exclude_suspended: bool = Field(default=True)
    exclude_one_word_limit: bool = Field(default=True)
    exclude_limit_up_down: bool = Field(default=False)
    liquidity_bottom_pct: float = Field(default=0.0, ge=0.0, lt=0.5)

    winsorize_method: Literal["mad", "sigma", "quantile", "none"] = Field(default="mad")
    winsorize_n: float = Field(default=3.0, gt=0.0)
    winsorize_lower_q: float = Field(default=0.01, ge=0.0, lt=0.5)
    winsorize_upper_q: float = Field(default=0.99, gt=0.5, le=1.0)

    nan_policy: Literal["keep", "industry_median", "market_median"] = Field(default="keep")

    neutralize_industry: Literal["none", "sw_l1", "sw_l2"] = Field(default="sw_l1")
    neutralize_size: bool = Field(default=True)
    neutralize_styles: list[str] = Field(default_factory=list)

    standardize_method: Literal["zscore", "rank", "rank_gaussian", "none"] = Field(default="zscore")


def _cross_section_day_slices(days: np.ndarray) -> list[tuple[int, int]]:
    if len(days) == 0:
        return []
    changes = np.flatnonzero(days[1:] != days[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [len(days)]))
    return list(zip(starts.tolist(), ends.tolist()))


def _winsorize_slice(
    vals: np.ndarray,
    method: str,
    n: float,
    lo_q: float,
    hi_q: float,
) -> np.ndarray:
    if method == "none":
        return vals
    fin = np.isfinite(vals)
    if int(fin.sum()) < 5:
        return vals
    v = vals[fin]
    if method == "mad":
        med = float(np.median(v))
        mad = float(np.median(np.abs(v - med))) * 1.4826
        if mad > 1e-12:
            lo, hi = med - n * mad, med + n * mad
            out = vals.copy()
            out[fin] = np.clip(v, lo, hi)
            return out
        return vals
    if method == "sigma":
        mean = float(np.mean(v))
        std = float(np.std(v))
        if std > 1e-12:
            lo, hi = mean - n * std, mean + n * std
            out = vals.copy()
            out[fin] = np.clip(v, lo, hi)
            return out
        return vals
    if method == "quantile":
        lo = float(np.quantile(v, lo_q))
        hi = float(np.quantile(v, hi_q))
        out = vals.copy()
        out[fin] = np.clip(v, lo, hi)
        return out
    return vals


def _standardize_slice(vals: np.ndarray, method: str) -> np.ndarray:
    if method == "none":
        return vals
    fin = np.isfinite(vals)
    cnt = int(fin.sum())
    if cnt < 2:
        return vals
    out = np.full_like(vals, np.nan, dtype=np.float64)
    v = vals[fin]
    if method == "zscore":
        s = float(np.std(v))
        if s > 1e-12:
            out[fin] = (v - float(np.mean(v))) / s
        else:
            out[fin] = 0.0
        return out
    if method == "rank":
        rk = sp_stats.rankdata(v, method="average")
        out[fin] = (rk - 1.0) / (cnt - 1.0)
        return out
    if method == "rank_gaussian":
        rk = sp_stats.rankdata(v, method="average")
        # Blom / Van der Waerden normal scores in (0, 1)
        u = (rk - 0.5) / cnt
        out[fin] = sp_stats.norm.ppf(np.clip(u, 1e-6, 1.0 - 1e-6))
        return out
    return vals


def preprocess_factor_panel(
    factor_df: pl.DataFrame,
    panel: pl.DataFrame,
    config: PreprocessConfig | None = None,
    *,
    provider: QdcDuckDbPanelProvider | None = None,
    styles_df: pl.DataFrame | None = None,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Run full cross-sectional preprocessing pipeline and return ``(processed_df, report)``.

    Output ``processed_df`` includes ``trade_day``, ``instrument_id``, ``raw_value``,
    ``factor_value`` (processed), plus metadata columns needed by downstream evaluators.
    """
    cfg = config or PreprocessConfig()
    if factor_df.is_empty() or panel.is_empty():
        empty = pl.DataFrame(
            schema={
                "trade_day": pl.Utf8,
                "instrument_id": pl.Utf8,
                "raw_value": pl.Float64,
                "factor_value": pl.Float64,
            }
        )
        return empty, {"input_rows": 0, "after_filter_rows": 0, "nan_filled_count": 0, "nan_fill_rate": 0.0}

    # Join factor onto PIT panel
    merged = panel.join(
        factor_df.select(
            "trade_day",
            "instrument_id",
            pl.col("raw_value").cast(pl.Float64),
        ),
        on=["trade_day", "instrument_id"],
        how="left",
    )
    input_rows = merged.height

    # 1. Universe & Tradability filters
    filter_expr = pl.lit(True)
    if cfg.exclude_st and "is_st" in merged.columns:
        filter_expr = filter_expr & (pl.col("is_st").fill_null(0) == 0)
    if cfg.exclude_suspended and "is_suspended" in merged.columns:
        filter_expr = filter_expr & (pl.col("is_suspended").fill_null(0) == 0)
    if cfg.exclude_one_word_limit:
        if "is_one_word_limit_up" in merged.columns:
            filter_expr = filter_expr & (pl.col("is_one_word_limit_up").fill_null(0) == 0)
        if "is_one_word_limit_down" in merged.columns:
            filter_expr = filter_expr & (pl.col("is_one_word_limit_down").fill_null(0) == 0)
    if cfg.exclude_limit_up_down:
        if "is_limit_up" in merged.columns:
            filter_expr = filter_expr & (pl.col("is_limit_up").fill_null(0) == 0)
        if "is_limit_down" in merged.columns:
            filter_expr = filter_expr & (pl.col("is_limit_down").fill_null(0) == 0)
    if cfg.min_listed_days > 0 and "listed_days" in merged.columns:
        filter_expr = filter_expr & (
            pl.col("listed_days").is_null() | (pl.col("listed_days") >= cfg.min_listed_days)
        )

    filtered = merged.filter(filter_expr)

    # Optional liquidity bottom tail filter (per trade_day quantile of amount_yuan)
    if cfg.liquidity_bottom_pct > 0 and "amount_yuan" in filtered.columns and not filtered.is_empty():
        filtered = (
            filtered.with_columns(
                pl.col("amount_yuan").quantile(cfg.liquidity_bottom_pct).over("trade_day").alias("_amt_cut")
            )
            .filter(pl.col("amount_yuan").is_not_null() & (pl.col("amount_yuan") >= pl.col("_amt_cut")))
            .drop("_amt_cut")
        )

    after_filter_rows = filtered.height
    if after_filter_rows == 0:
        return (
            filtered.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")),
            {
                "input_rows": input_rows,
                "after_filter_rows": 0,
                "nan_filled_count": 0,
                "nan_fill_rate": 0.0,
                "config": cfg.model_dump(),
            },
        )

    # Optional Lite-Barra styles join for style neutralization
    req_styles = [s for s in cfg.neutralize_styles if s in LITE_BARRA_STYLE_IDS]
    if req_styles:
        missing_styles = [s for s in req_styles if s not in filtered.columns]
        if missing_styles:
            s_df = styles_df
            if s_df is None and provider is not None:
                min_d = str(filtered["trade_day"].min())
                max_d = str(filtered["trade_day"].max())
                s_df = load_cached_lite_barra_styles(
                    provider.config,
                    style_ids=missing_styles,
                    start_date=min_d,
                    end_date=max_d,
                )
                if s_df is None:
                    s_df = compute_lite_barra_styles(provider, panel=panel)
            if s_df is not None and not s_df.is_empty():
                avail_s = [c for c in missing_styles if c in s_df.columns]
                if avail_s:
                    filtered = filtered.join(
                        s_df.select(["trade_day", "instrument_id", *avail_s]),
                        on=["trade_day", "instrument_id"],
                        how="left",
                    )

    # Sort by (trade_day, instrument_id) so each trade_day is a contiguous slice!
    filtered = filtered.sort(["trade_day", "instrument_id"])
    days_arr = filtered["trade_day"].to_numpy()
    raw_arr = filtered["raw_value"].to_numpy().astype(np.float64, copy=True)
    slices = _cross_section_day_slices(days_arr)

    ind_col = (
        "sw_l1_code"
        if cfg.neutralize_industry == "sw_l1" and "sw_l1_code" in filtered.columns
        else (
            "sw_l2_code"
            if cfg.neutralize_industry == "sw_l2" and "sw_l2_code" in filtered.columns
            else None
        )
    )
    ind_list = filtered[ind_col].to_list() if ind_col else None
    # For industry_median NaN fill even if neutralize_industry='none'
    fill_ind_col = ind_col or ("sw_l1_code" if "sw_l1_code" in filtered.columns else None)
    fill_ind_list = (
        ind_list
        if fill_ind_col == ind_col and ind_list is not None
        else (filtered[fill_ind_col].to_list() if fill_ind_col else None)
    )

    log_mc_arr: np.ndarray | None = None
    if cfg.neutralize_size and "market_cap" in filtered.columns:
        mc_raw = filtered["market_cap"].to_numpy().astype(np.float64, copy=False)
        log_mc_arr = np.where(np.isfinite(mc_raw) & (mc_raw > 0), np.log(np.where(mc_raw > 0, mc_raw, 1.0)), np.nan)

    style_arrays: dict[str, np.ndarray] = {}
    for s in req_styles:
        if s in filtered.columns:
            # Avoid duplicate collinear regressor if both neutralize_size and style_size are set
            if s == "style_size" and cfg.neutralize_size:
                continue
            style_arrays[s] = filtered[s].to_numpy().astype(np.float64, copy=False)

    out_arr = np.full(len(raw_arr), np.nan, dtype=np.float64)
    nan_filled_count = 0
    total_missing_before_fill = int(np.sum(~np.isfinite(raw_arr)))

    for s_idx, e_idx in slices:
        v = raw_arr[s_idx:e_idx].copy()

        # 2. Outlier winsorization
        v = _winsorize_slice(
            v,
            cfg.winsorize_method,
            cfg.winsorize_n,
            cfg.winsorize_lower_q,
            cfg.winsorize_upper_q,
        )

        # 3. Explicit NaN policy (ADR-02 mandatory disclosure of fill rate)
        if cfg.nan_policy != "keep":
            nan_mask = ~np.isfinite(v)
            if np.any(nan_mask) and np.any(~nan_mask):
                mkt_med = float(np.median(v[~nan_mask]))
                if cfg.nan_policy == "industry_median" and fill_ind_list is not None:
                    day_inds = fill_ind_list[s_idx:e_idx]
                    ind_vals: dict[str, list[float]] = {}
                    for k in range(len(v)):
                        if np.isfinite(v[k]) and day_inds[k] is not None:
                            ind_vals.setdefault(str(day_inds[k]), []).append(float(v[k]))
                    ind_meds = {k: float(np.median(lst)) for k, lst in ind_vals.items() if lst}
                    for k in np.flatnonzero(nan_mask):
                        key = str(day_inds[k]) if day_inds[k] is not None else ""
                        v[k] = ind_meds.get(key, mkt_med)
                        nan_filled_count += 1
                else:
                    v[nan_mask] = mkt_med
                    nan_filled_count += int(nan_mask.sum())

        # 4. Cross-sectional OLS Neutralization (Shenwan L1/L2 + log(market_cap) + optional Lite-Barra styles)
        do_neut = (ind_list is not None) or (log_mc_arr is not None) or bool(style_arrays)
        if do_neut:
            valid = np.isfinite(v)
            if log_mc_arr is not None:
                lm_slice = log_mc_arr[s_idx:e_idx]
                valid = valid & np.isfinite(lm_slice)
            else:
                lm_slice = None
            s_slices: list[np.ndarray] = []
            for sa in style_arrays.values():
                sl = sa[s_idx:e_idx]
                valid = valid & np.isfinite(sl)
                s_slices.append(sl)

            n_valid = int(valid.sum())
            if n_valid >= 5:
                v_idx = np.flatnonzero(valid)
                yv = v[v_idx]
                x_cols: list[np.ndarray] = [np.ones(n_valid, dtype=np.float64)]

                if lm_slice is not None:
                    lmv = lm_slice[v_idx]
                    sd = float(np.std(lmv))
                    if sd > 1e-12:
                        x_cols.append((lmv - float(np.mean(lmv))) / sd)

                for sl in s_slices:
                    sv = sl[v_idx]
                    sd = float(np.std(sv))
                    if sd > 1e-12:
                        x_cols.append((sv - float(np.mean(sv))) / sd)

                if ind_list is not None:
                    inds = [str(ind_list[s_idx + int(i)]) if ind_list[s_idx + int(i)] is not None else "__MISSING__" for i in v_idx]
                    uniq = sorted(set(inds))
                    if len(uniq) > 1:
                        ind_map = {u: j for j, u in enumerate(uniq[1:])}
                        ind_mat = np.zeros((n_valid, len(uniq) - 1), dtype=np.float64)
                        for row_i, u in enumerate(inds):
                            col_j = ind_map.get(u)
                            if col_j is not None:
                                ind_mat[row_i, col_j] = 1.0
                        x_cols.append(ind_mat)

                X = np.column_stack(x_cols)
                if X.shape[1] < n_valid:
                    beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
                    resid = yv - X @ beta
                    v_new = np.full_like(v, np.nan, dtype=np.float64)
                    v_new[v_idx] = resid
                    v = v_new
                else:
                    v = np.full_like(v, np.nan, dtype=np.float64)
            else:
                v = np.full_like(v, np.nan, dtype=np.float64)

        # 5. Standardization
        v = _standardize_slice(v, cfg.standardize_method)
        out_arr[s_idx:e_idx] = v

    processed = filtered.with_columns(
        pl.Series(name="factor_value", values=out_arr, dtype=pl.Float64)
    )
    valid_after = int(np.sum(np.isfinite(out_arr)))
    report = {
        "input_rows": input_rows,
        "after_filter_rows": after_filter_rows,
        "filtered_out_rows": input_rows - after_filter_rows,
        "valid_output_rows": valid_after,
        "missing_before_fill": total_missing_before_fill,
        "nan_filled_count": nan_filled_count,
        "nan_fill_rate": round(nan_filled_count / after_filter_rows, 6) if after_filter_rows > 0 else 0.0,
        "neutralized_industry": ind_col or "none",
        "neutralized_size": bool(log_mc_arr is not None),
        "neutralized_styles": sorted(style_arrays.keys()),
        "config": cfg.model_dump(),
    }
    return processed, report


# ---------------------------------------------------------------------------
# Preprocessing Template CRUD (quant_preprocess_template_v1)
# ---------------------------------------------------------------------------

def list_preprocess_templates() -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM quant_preprocess_template_v1 ORDER BY is_default DESC, updated_at DESC"
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["config"] = json.loads(item.pop("config_json", "{}") or "{}")
            item["is_default"] = bool(item["is_default"])
            out.append(item)
        return out
    finally:
        conn.close()


def save_preprocess_template(
    *,
    name: str,
    config: PreprocessConfig | dict[str, Any],
    description: str = "",
    template_id: str | None = None,
    is_default: bool = False,
) -> dict[str, Any]:
    cfg_obj = config if isinstance(config, PreprocessConfig) else PreprocessConfig.model_validate(config)
    tid = (template_id or f"tmpl_{uuid.uuid4().hex[:12]}").strip()
    now = utc_now_iso()
    conn = get_conn()
    try:
        if is_default:
            conn.execute("UPDATE quant_preprocess_template_v1 SET is_default = 0")
        conn.execute(
            """
            INSERT INTO quant_preprocess_template_v1 (
                template_id, name, description, config_json, is_default, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(template_id) DO UPDATE SET
                name = excluded.name,
                description = excluded.description,
                config_json = excluded.config_json,
                is_default = excluded.is_default,
                updated_at = excluded.updated_at
            """,
            (
                tid,
                name.strip(),
                description.strip(),
                json.dumps(cfg_obj.model_dump(), ensure_ascii=False),
                1 if is_default else 0,
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "template_id": tid,
        "name": name.strip(),
        "description": description.strip(),
        "config": cfg_obj.model_dump(),
        "is_default": is_default,
        "updated_at": now,
    }


def delete_preprocess_template(template_id: str) -> bool:
    conn = get_conn()
    try:
        cur = conn.execute(
            "DELETE FROM quant_preprocess_template_v1 WHERE template_id = ?",
            (template_id,),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
