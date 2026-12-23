"""183-Dim Anti-Reskin Orthogonality Mirror (`cn_factor_daily`, Package E7 · Module F).

Glass-Box Algorithm:
1. Reads `D:\\数据\\QDCData\\cn_factor_daily` strictly read-only via DuckDB (deduplicating
   overlapping yearly + monthly partitions on `(ts_code, trade_date)`).
2. Computes daily cross-sectional Spearman Rank correlation between the target factor and
   all numeric columns in `cn_factor_daily` (~181 numeric indicators across valuation,
   turnover, momentum, volatility, and technical oscillators).
3. Surfaces the Top 5 traditional factors ranked by `|mean_spearman_corr|`.
4. Performs daily cross-sectional OLS orthogonalization of the target factor against the
   Top 3 traditional factors (`y_resid = y - X @ beta`), then computes transparent
   Before-OLS vs After-OLS `RankIC`, `RankICIR`, `RankIC Win Rate`, and `IC Retention Ratio`.
5. Zero black-box verdicts or scores (`llm_calls=0`, `writes_performed=False`).
"""
from __future__ import annotations

import math
from pathlib import Path
from time import perf_counter
from typing import Any

import duckdb
import numpy as np
import polars as pl
from scipy.stats import rankdata

from app.platform_data.sync_engine import default_qdc_root
from app.quant_studio.config import get_quant_config
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_evaluator import load_factor_values

_ID_COLS: frozenset[str] = frozenset({"ts_code", "trade_date"})

_FACTOR_CN_LABELS: dict[str, tuple[str, str]] = {
    "pe": ("市盈率 PE", "估值"),
    "pe_ttm": ("滚动市盈率 PE_TTM", "估值"),
    "pb": ("市净率 PB", "估值"),
    "ps": ("市销率 PS", "估值"),
    "ps_ttm": ("滚动市销率 PS_TTM", "估值"),
    "dv_ratio": ("股息率", "股息"),
    "dv_ttm": ("滚动股息率 DV_TTM", "股息"),
    "total_mv": ("总市值", "规模"),
    "circ_mv": ("流通市值", "规模"),
    "total_share": ("总股本", "规模"),
    "float_share": ("流通股本", "规模"),
    "free_share": ("自由流通股本", "规模"),
    "turnover_rate": ("换手率", "流动性"),
    "turnover_rate_f": ("自由流通换手率", "流动性"),
    "volume_ratio": ("量比", "流动性"),
    "vol": ("成交量", "量价"),
    "amount": ("成交额", "量价"),
    "pct_chg": ("单日涨跌幅", "动量/反转"),
    "change": ("单日涨跌额", "动量/反转"),
    "close": ("收盘价(不复权)", "价格水平"),
    "close_hfq": ("后复权收盘价", "价格水平"),
    "open": ("开盘价", "价格水平"),
    "high": ("最高价", "价格水平"),
    "low": ("最低价", "价格水平"),
    "pre_close": ("昨收价", "价格水平"),
    "adj_factor": ("复权因子", "价格水平"),
    "downdays": ("连跌天数", "动量/反转"),
    "updays": ("连涨天数", "动量/反转"),
    "lowdays": ("创近期新低天数", "动量/反转"),
    "topdays": ("创近期新高天数", "动量/反转"),
}


def _describe_cn_factor_col(col: str) -> tuple[str, str]:
    if col in _FACTOR_CN_LABELS:
        return _FACTOR_CN_LABELS[col]
    low = col.lower()
    suffix = " (后复权)" if low.endswith("_hfq") or "_hfq_" in low else (" (不复权)" if low.endswith("_bfq") or "_bfq_" in low else "")
    prefix_map = [
        ("rsi_", "相对强弱指标 RSI", "动量/震荡"),
        ("macd", "指数平滑异同平均 MACD", "趋势/动量"),
        ("kdj", "随机指标 KDJ", "超买超卖"),
        ("boll_", "布林带 BOLL", "波动/通道"),
        ("bias", "乖离率 BIAS", "动量/反转"),
        ("atr_", "真实波幅 ATR", "波动率"),
        ("cci_", "顺势指标 CCI", "超买超卖"),
        ("roc_", "变动率 ROC", "动量/反转"),
        ("maroc_", "变动率均线 MAROC", "动量/反转"),
        ("mtm", "动量指标 MTM", "动量/反转"),
        ("obv_", "能量潮 OBV", "量价"),
        ("vr_", "成交量变异率 VR", "量价"),
        ("mfi_", "资金流量指标 MFI", "量价"),
        ("psy", "心理线 PSY", "情绪/震荡"),
        ("wr", "威廉指标 WR", "超买超卖"),
        ("dmi_", "趋向指标 DMI", "趋势/动量"),
        ("ema_", "指数移动平均 EMA", "均线/趋势"),
        ("ma_", "简单移动平均 MA", "均线/趋势"),
        ("expma_", "指数均线 EXPMA", "均线/趋势"),
        ("bbi_", "多空指数 BBI", "均线/趋势"),
        ("brar_", "人气意愿指标 BRAR", "情绪/震荡"),
        ("cr_", "能量指标 CR", "情绪/震荡"),
        ("asi", "振动升降指标 ASI", "趋势/动量"),
        ("dfma_", "平行线差指标 DFMA", "趋势/动量"),
        ("dpo_", "区间震荡线 DPO", "动量/震荡"),
        ("madpo_", "区间震荡均线 MADPO", "动量/震荡"),
        ("emv_", "简易波动指标 EMV", "量价"),
        ("maemv_", "简易波动均线 MAEMV", "量价"),
        ("ktn_", "肯特纳通道 KTN", "波动/通道"),
        ("taq_", "唐奇安通道 TAQ", "波动/通道"),
        ("trix_", "三重指数平滑 TRIX", "趋势/动量"),
        ("trma_", "三重指数均线 TRMA", "趋势/动量"),
        ("mass_", "梅斯线 MASS", "波动率"),
        ("ma_mass_", "梅斯线均线 MA_MASS", "波动率"),
        ("xsii_", "薛斯通道 XSII", "波动/通道"),
    ]
    for pref, label, cat in prefix_map:
        if low.startswith(pref):
            return f"{label} [{col}]{suffix}", cat
    return col, "传统技术/基础指标"


def _safe_float(val: Any, digits: int = 4) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _rank_matrix_cols(arr: np.ndarray) -> np.ndarray:
    """Fast vectorized column-wise average-tie ranks preserving NaN positions (shape: N x M)."""
    n, m = arr.shape
    out = np.full((n, m), np.nan, dtype=np.float64)
    finite_mask = np.isfinite(arr)
    counts = finite_mask.sum(axis=0)
    for j in range(m):
        cnt = int(counts[j])
        if cnt < 10:
            continue
        col = arr[:, j]
        if cnt == n:
            out[:, j] = rankdata(col, method="average")
        else:
            valid = finite_mask[:, j]
            out[valid, j] = rankdata(col[valid], method="average")
    return out


def _spearman_1d(x: np.ndarray, y: np.ndarray) -> float | None:
    mask = np.isfinite(x) & np.isfinite(y)
    if int(mask.sum()) < 10:
        return None
    rx = rankdata(x[mask], method="average")
    ry = rankdata(y[mask], method="average")
    rx -= rx.mean()
    ry -= ry.mean()
    dx = float(np.dot(rx, rx))
    dy = float(np.dot(ry, ry))
    if dx <= 1e-18 or dy <= 1e-18:
        return None
    return float(np.dot(rx, ry) / math.sqrt(dx * dy))


def _summarize_ics(ics: list[float]) -> dict[str, Any]:
    if not ics:
        return {
            "valid_days": 0,
            "rank_ic_mean": None,
            "rank_ic_std": None,
            "rank_icir": None,
            "rank_ic_win_rate": None,
        }
    arr = np.array(ics, dtype=np.float64)
    mean_v = float(np.mean(arr))
    std_v = float(np.std(arr, ddof=1)) if len(arr) > 1 else None
    icir = (mean_v / std_v) if (std_v is not None and std_v > 1e-12) else None
    win = float(np.mean(arr > 0))
    return {
        "valid_days": int(len(arr)),
        "rank_ic_mean": _safe_float(mean_v, 4),
        "rank_ic_std": _safe_float(std_v, 4),
        "rank_icir": _safe_float(icir, 3),
        "rank_ic_win_rate": _safe_float(win, 4),
    }


def _select_cn_factor_files(qdc_root: Path, years: set[int]) -> list[str]:
    ds_dir = qdc_root / "cn_factor_daily"
    if not ds_dir.exists():
        return []
    out: list[str] = []
    for p in sorted(ds_dir.rglob("*.parquet")):
        stem = p.stem
        if stem == "all" or not stem[:4].isdigit():
            out.append(p.as_posix())
        elif int(stem[:4]) in years:
            out.append(p.as_posix())
    return out


def check_factor_orthogonality(
    *,
    factor_id: str | None = None,
    factor_version: str | None = None,
    factor_df: pl.DataFrame | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    primary_horizon: int = 5,
    max_sample_days: int = 40,
    top_k: int = 5,
    orthogonalize_top_n: int = 3,
    qdc_root: str | Path | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
) -> dict[str, Any]:
    """Run 183-dim `cn_factor_daily` Spearman scan + Top-3 cross-sectional OLS orthogonalization."""
    t0 = perf_counter()
    prov = provider or QdcDuckDbPanelProvider()
    root = Path(qdc_root).resolve() if qdc_root else (prov.config.qdc_root or default_qdc_root())

    if factor_df is not None:
        fdf = factor_df
    elif factor_id:
        fdf = load_factor_values(
            factor_id,
            version=factor_version,
            config=prov.config,
            start_date=start_date,
            end_date=end_date,
        )
    else:
        raise ValueError("Either factor_id or factor_df must be provided")

    val_col = "raw_value" if "raw_value" in fdf.columns else ("factor_value" if "factor_value" in fdf.columns else None)
    if val_col is None:
        raise ValueError("factor_df must contain 'raw_value' or 'factor_value'")

    fdf = (
        fdf.select(
            pl.col("trade_day").cast(pl.Utf8),
            pl.col("instrument_id").cast(pl.Utf8),
            pl.col(val_col).cast(pl.Float64).alias("f_val"),
        )
        .filter(pl.col("f_val").is_finite())
        .unique(subset=["trade_day", "instrument_id"], keep="last")
    )
    if start_date:
        fdf = fdf.filter(pl.col("trade_day") >= start_date)
    if end_date:
        fdf = fdf.filter(pl.col("trade_day") <= end_date)

    if fdf.is_empty():
        return {
            "status": "empty",
            "reason": "no_finite_factor_values",
            "factor_id": factor_id or "adhoc",
            "candidate_dim_count": 0,
            "total_qdc_columns": 0,
            "sample_days": 0,
            "top_correlated": [],
            "orthogonalized_against": [],
            "ic_comparison": None,
            "glassbox": None,
            "writes_performed": False,
            "llm_calls": 0,
        }

    f_days = sorted(fdf["trade_day"].unique().to_list())
    years = {int(d[:4]) for d in f_days if len(d) >= 4 and d[:4].isdigit()}
    cn_files = _select_cn_factor_files(root, years)
    if not cn_files:
        return {
            "status": "empty",
            "reason": "cn_factor_daily_missing",
            "factor_id": factor_id or "adhoc",
            "candidate_dim_count": 0,
            "total_qdc_columns": 0,
            "sample_days": 0,
            "top_correlated": [],
            "orthogonalized_against": [],
            "ic_comparison": None,
            "glassbox": None,
            "writes_performed": False,
            "llm_calls": 0,
        }

    con = duckdb.connect()
    try:
        con.execute("PRAGMA threads=4")
        desc_rows = con.execute(
            "DESCRIBE SELECT * FROM read_parquet($f, union_by_name=true)",
            {"f": [cn_files[-1]]},
        ).fetchall()
        total_qdc_cols = len(desc_rows)
        numeric_types = ("DOUBLE", "FLOAT", "BIGINT", "INTEGER", "DECIMAL", "HUGEINT", "SMALLINT")
        cand_cols = [
            str(r[0])
            for r in desc_rows
            if str(r[0]) not in _ID_COLS and any(t in str(r[1]).upper() for t in numeric_types)
        ]

        # Discover overlapping trade_days in cn_factor_daily
        avail_rows = con.execute(
            """
            SELECT DISTINCT substr(CAST(trade_date AS VARCHAR), 1, 10) AS td
            FROM read_parquet($f, union_by_name=true)
            WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) = ANY($days)
            ORDER BY 1 ASC
            """,
            {"f": cn_files, "days": f_days},
        ).fetchall()
        common_days = [str(r[0]) for r in avail_rows]
        if not common_days:
            return {
                "status": "empty",
                "reason": "no_overlapping_trade_days",
                "factor_id": factor_id or "adhoc",
                "candidate_dim_count": len(cand_cols),
                "total_qdc_columns": total_qdc_cols,
                "sample_days": 0,
                "top_correlated": [],
                "orthogonalized_against": [],
                "ic_comparison": None,
                "glassbox": None,
                "writes_performed": False,
                "llm_calls": 0,
            }

        lim_days = max(5, min(int(max_sample_days), 120))
        if len(common_days) > lim_days:
            idx = np.linspace(0, len(common_days) - 1, lim_days).round().astype(int)
            sample_days = [common_days[i] for i in sorted(set(idx.tolist()))]
        else:
            sample_days = common_days

        col_exprs = ", ".join(f'AVG(CAST("{c}" AS DOUBLE)) AS "{c}"' for c in cand_cols)
        qdc_arrow = con.sql(
            f"""
            SELECT
                substr(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                CASE
                    WHEN ts_code LIKE '%.SH' THEN substr(ts_code, 1, 6) || '.XSHG'
                    WHEN ts_code LIKE '%.SZ' THEN substr(ts_code, 1, 6) || '.XSHE'
                    WHEN ts_code LIKE '%.BJ' THEN substr(ts_code, 1, 6) || '.XBSE'
                    ELSE ts_code
                END AS instrument_id,
                {col_exprs}
            FROM read_parquet($f, union_by_name=true)
            WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) = ANY($days)
            GROUP BY 1, 2
            """,
            params={"f": cn_files, "days": sample_days},
        ).to_arrow_table()
        qdc_df = pl.from_arrow(qdc_arrow)
    finally:
        con.close()

    if not isinstance(qdc_df, pl.DataFrame) or qdc_df.is_empty():
        return {
            "status": "empty",
            "reason": "cn_factor_daily_rows_empty",
            "factor_id": factor_id or "adhoc",
            "candidate_dim_count": len(cand_cols),
            "total_qdc_columns": total_qdc_cols,
            "sample_days": 0,
            "top_correlated": [],
            "orthogonalized_against": [],
            "ic_comparison": None,
            "glassbox": None,
            "writes_performed": False,
            "llm_calls": 0,
        }

    # Join target factor with cn_factor_daily on sample_days
    sub_f = fdf.filter(pl.col("trade_day").is_in(sample_days))
    joined = sub_f.join(qdc_df, on=["trade_day", "instrument_id"], how="inner")
    if joined.height < 10:
        return {
            "status": "empty",
            "reason": "insufficient_overlapping_stocks",
            "factor_id": factor_id or "adhoc",
            "candidate_dim_count": len(cand_cols),
            "total_qdc_columns": total_qdc_cols,
            "sample_days": 0,
            "top_correlated": [],
            "orthogonalized_against": [],
            "ic_comparison": None,
            "glassbox": None,
            "writes_performed": False,
            "llm_calls": 0,
        }

    # 1. Cross-sectional Spearman scan across all candidate dimensions
    m_dims = len(cand_cols)
    corr_sums = np.zeros(m_dims, dtype=np.float64)
    corr_cnts = np.zeros(m_dims, dtype=np.int64)
    overlap_sums = np.zeros(m_dims, dtype=np.int64)

    for _day_key, grp in joined.group_by("trade_day", maintain_order=True):
        if grp.height < 15:
            continue
        y_vec = grp["f_val"].to_numpy().astype(np.float64, copy=False)
        x_mat = grp.select(cand_cols).to_numpy().astype(np.float64, copy=False)

        ry = _rank_matrix_cols(y_vec.reshape(-1, 1))[:, 0]
        rx = _rank_matrix_cols(x_mat)

        # Compute exact Pearson between ry and each column of rx (handling column-specific NaNs)
        for j in range(m_dims):
            col_r = rx[:, j]
            mask = np.isfinite(ry) & np.isfinite(col_r)
            n_ok = int(mask.sum())
            if n_ok < 15:
                continue
            a = ry[mask]
            b = col_r[mask]
            a_c = a - a.mean()
            b_c = b - b.mean()
            da = float(np.dot(a_c, a_c))
            db = float(np.dot(b_c, b_c))
            if da <= 1e-18 or db <= 1e-18:
                continue
            r_val = float(np.dot(a_c, b_c) / math.sqrt(da * db))
            if math.isfinite(r_val):
                corr_sums[j] += r_val
                corr_cnts[j] += 1
                overlap_sums[j] += n_ok

    ranked_dims: list[dict[str, Any]] = []
    for j, col in enumerate(cand_cols):
        cnt = int(corr_cnts[j])
        if cnt < 1:
            continue
        mean_r = float(corr_sums[j] / cnt)
        cn_label, cat = _describe_cn_factor_col(col)
        ranked_dims.append(
            {
                "column": col,
                "label": cn_label,
                "category": cat,
                "mean_spearman_corr": round(mean_r, 4),
                "abs_spearman_corr": round(abs(mean_r), 4),
                "valid_days": cnt,
                "avg_overlap_stocks": round(float(overlap_sums[j]) / cnt, 1),
            }
        )

    ranked_dims.sort(key=lambda x: x["abs_spearman_corr"], reverse=True)
    top_n_list = ranked_dims[: max(1, int(top_k))]
    orth_cols = [x["column"] for x in ranked_dims[: max(1, int(orthogonalize_top_n))]]

    # 2. Load forward returns for Before-vs-After OLS RankIC comparison
    h_days = max(1, int(primary_horizon))
    fwd_df: pl.DataFrame | None = None
    try:
        panel_px = prov.get_panel(
            start_date=sample_days[0],
            end_date=None,
            columns=["trade_day", "instrument_id", "hfq_close"],
        )
        if not panel_px.is_empty():
            fwd_df = (
                panel_px.sort(["instrument_id", "trade_day"])
                .with_columns(
                    (
                        pl.col("hfq_close").shift(-h_days).over("instrument_id") / pl.col("hfq_close") - 1.0
                    ).alias("fwd_ret")
                )
                .select(["trade_day", "instrument_id", "fwd_ret"])
                .filter(pl.col("trade_day").is_in(sample_days) & pl.col("fwd_ret").is_finite())
            )
    except Exception:
        fwd_df = None

    # Fallback: derive forward returns directly from cn_factor_daily.close_hfq if PIT panel unavailable
    if (fwd_df is None or fwd_df.is_empty()) and "close_hfq" in cand_cols:
        con2 = duckdb.connect()
        try:
            px_arrow = con2.sql(
                """
                SELECT
                    substr(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                    CASE
                        WHEN ts_code LIKE '%.SH' THEN substr(ts_code, 1, 6) || '.XSHG'
                        WHEN ts_code LIKE '%.SZ' THEN substr(ts_code, 1, 6) || '.XSHE'
                        WHEN ts_code LIKE '%.BJ' THEN substr(ts_code, 1, 6) || '.XBSE'
                        ELSE ts_code
                    END AS instrument_id,
                    AVG(CAST(close_hfq AS DOUBLE)) AS hfq_close
                FROM read_parquet($f, union_by_name=true)
                WHERE close_hfq > 0
                  AND substr(CAST(trade_date AS VARCHAR), 1, 10) >= $d0
                GROUP BY 1, 2
                """,
                params={"f": cn_files, "d0": sample_days[0]},
            ).to_arrow_table()
            px_df = pl.from_arrow(px_arrow)
            if isinstance(px_df, pl.DataFrame) and not px_df.is_empty():
                fwd_df = (
                    px_df.sort(["instrument_id", "trade_day"])
                    .with_columns(
                        (
                            pl.col("hfq_close").shift(-h_days).over("instrument_id") / pl.col("hfq_close") - 1.0
                        ).alias("fwd_ret")
                    )
                    .select(["trade_day", "instrument_id", "fwd_ret"])
                    .filter(pl.col("trade_day").is_in(sample_days) & pl.col("fwd_ret").is_finite())
                )
        finally:
            con2.close()

    # 3. Cross-sectional OLS orthogonalization against Top-3 traditional factors
    raw_ics: list[float] = []
    resid_ics: list[float] = []
    r2_list: list[float] = []

    if orth_cols and fwd_df is not None and not fwd_df.is_empty():
        ols_df = joined.select(["trade_day", "instrument_id", "f_val", *orth_cols]).join(
            fwd_df, on=["trade_day", "instrument_id"], how="inner"
        )
        for _day_key, grp in ols_df.group_by("trade_day", maintain_order=True):
            if grp.height < 20:
                continue
            y = grp["f_val"].to_numpy().astype(np.float64, copy=False)
            fwd = grp["fwd_ret"].to_numpy().astype(np.float64, copy=False)
            x_raw = grp.select(orth_cols).to_numpy().astype(np.float64, copy=False)

            valid = np.isfinite(y) & np.isfinite(fwd) & np.all(np.isfinite(x_raw), axis=1)
            if int(valid.sum()) < 20:
                continue
            yv = y[valid]
            fv = fwd[valid]
            xv = x_raw[valid]

            # Cross-sectional Rank-OLS: rank-standardize target & Top-3 traditional factors
            # so monotonic nonlinear reskins (e.g. 1/PB vs PB) are cleanly orthogonalized without outlier distortion.
            ry_raw = rankdata(yv, method="average")
            ry_std = float(ry_raw.std())
            if ry_std <= 1e-12:
                continue
            ry_z = (ry_raw - ry_raw.mean()) / ry_std

            rx_cols = [rankdata(xv[:, c], method="average") for c in range(xv.shape[1])]
            rx_mat = np.column_stack(rx_cols)
            x_mean = rx_mat.mean(axis=0)
            x_std = rx_mat.std(axis=0)
            keep_cols = x_std > 1e-12
            if not np.any(keep_cols):
                continue
            xz = (rx_mat[:, keep_cols] - x_mean[keep_cols]) / x_std[keep_cols]
            design = np.column_stack([np.ones(len(ry_z), dtype=np.float64), xz])

            beta, *_ = np.linalg.lstsq(design, ry_z, rcond=None)
            y_hat = design @ beta
            resid = ry_z - y_hat

            ss_tot = float(np.sum((ry_z - ry_z.mean()) ** 2))
            ss_res = float(np.sum(resid ** 2))
            if ss_tot > 1e-18:
                r2_list.append(max(0.0, min(1.0, 1.0 - ss_res / ss_tot)))

            ic_before = _spearman_1d(yv, fv)
            ic_after = _spearman_1d(resid, fv)
            if ic_before is not None and ic_after is not None:
                raw_ics.append(ic_before)
                resid_ics.append(ic_after)

    before_stats = _summarize_ics(raw_ics)
    after_stats = _summarize_ics(resid_ics)
    mean_r2 = _safe_float(float(np.mean(r2_list)), 4) if r2_list else None

    ic_retention: float | None = None
    b_ic = before_stats["rank_ic_mean"]
    a_ic = after_stats["rank_ic_mean"]
    if b_ic is not None and a_ic is not None and abs(b_ic) > 1e-6:
        ic_retention = round(a_ic / b_ic, 4)

    icir_retention: float | None = None
    b_ir = before_stats["rank_icir"]
    a_ir = after_stats["rank_icir"]
    if b_ir is not None and a_ir is not None and abs(b_ir) > 1e-6:
        icir_retention = round(a_ir / b_ir, 4)

    top1_txt = (
        f"最相关传统因子 {top_n_list[0]['column']}（{top_n_list[0]['label']}），日均截面 Spearman = {top_n_list[0]['mean_spearman_corr']:+.4f}"
        if top_n_list
        else "无有效重叠传统因子"
    )
    orth_names = ", ".join(orth_cols) if orth_cols else "无"
    substitution = (
        f"抽样 {len(sample_days)} 个重叠交易日（{sample_days[0]} ~ {sample_days[-1]}），扫描 cn_factor_daily 全部 {len(cand_cols)} 维数值因子："
        f"{top1_txt}；对 Top {len(orth_cols)}（{orth_names}）做日截面 OLS 剥离（平均 R² = {mean_r2 if mean_r2 is not None else 'NULL'}）："
        f"T+{h_days} 剥离前 RankIC = {b_ic if b_ic is not None else 'NULL'} (ICIR {b_ir if b_ir is not None else 'NULL'}) → "
        f"正交残差 RankIC = {a_ic if a_ic is not None else 'NULL'} (ICIR {a_ir if a_ir is not None else 'NULL'})，"
        f"RankIC 留存比 = {f'{ic_retention * 100:.1f}%' if ic_retention is not None else 'NULL'}。"
    )

    return {
        "status": "ready",
        "factor_id": factor_id or "adhoc",
        "factor_version": factor_version or "active",
        "primary_horizon": h_days,
        "total_qdc_columns": total_qdc_cols,
        "candidate_dim_count": len(cand_cols),
        "sample_days": len(sample_days),
        "sample_start_date": sample_days[0],
        "sample_end_date": sample_days[-1],
        "top_correlated": top_n_list,
        "orthogonalized_against": [x for x in ranked_dims[: len(orth_cols)]],
        "mean_ols_r2": mean_r2,
        "ic_comparison": {
            "before": before_stats,
            "after": after_stats,
            "ic_retention_ratio": ic_retention,
            "icir_retention_ratio": icir_retention,
        },
        "glassbox": {
            "formula": (
                "日截面 Spearman = Corr(Rank(f_t), Rank(x_{k,t}))；"
                "正交残差 f_resid,t = f_t - (β_0 + Σ_{k=1..3} β_k · Z(x_{k,t}))；"
                "IC 留存比 = RankIC(f_resid, fwd_ret) / RankIC(f_raw, fwd_ret)"
            ),
            "substitution": substitution,
            "lineage": {
                "datasets": ["cn_factor_daily", "quant_lake/pit_panels"],
                "as_of_date": sample_days[-1],
                "availability_note": (
                    f"只读直查 cn_factor_daily（共 {total_qdc_cols} 列 / {len(cand_cols)} 维数值指标），"
                    "按日等距抽样执行截面秩相关与 Top 3 截面 OLS 剥离，不写入任何数据库。"
                ),
                "limitations": [
                    "仅呈现客观相关性、截面 R² 与正交前后 IC/ICIR 对照，不下黑箱‘换皮/有效’主观评语。",
                    "若样本天数较少或前向收益缺失，正交前后 IC 按 ADR-02 显示 NULL 不补零。",
                ],
            },
        },
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "writes_performed": False,
        "llm_calls": 0,
    }
