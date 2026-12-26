"""5-in-1 Strictly Causal Market Timing Overlays (Package QR3, ADR-01 / ADR-18 / ADR-20).

All 5 timing overlays are strictly causal (at trade day ``t``, they inspect ONLY data ``<= t``),
purely read-only (``writes_performed=False``), and 0-LLM (``llm_calls=0``):
1. ``thermometer``: Serendipity 5-tier market environment thermometer.
2. ``causal_hmm``: Expanding-window Forward-filtered Gaussian HMM (reuses ``regime_hmm.py``).
3. ``vol_rsrs``: Volume-weighted right-skewed modified RSRS (default ``N=18, M=200``).
4. ``market_breadth``: Cross-sectional percentage of stocks closing above their ``MA(20)``.
5. ``macro_erp``: Causal 10Y expanding percentile of CSI300 Equity Risk Premium (read-only
   from ``market_cockpit.sqlite``, graceful ``1.0x`` fallback when unavailable).
"""
from __future__ import annotations

import math
from pathlib import Path
import sqlite3
from typing import Any, Literal, Mapping, Sequence

import duckdb
import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.regime_hmm import run_causal_hmm_filter


DEFAULT_THERMOMETER_EXPOSURE_MAP: dict[str, float] = {
    "主升环境": 1.0,
    "可交易环境": 0.9,
    "震荡环境": 0.7,
    "弱势环境": 0.4,
    "退潮环境": 0.2,
    "过热": 1.0,
    "偏强": 0.9,
    "震荡": 0.7,
    "偏弱": 0.4,
    "冰点": 0.2,
}


class TimingOverlayConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mode: Literal[
        "none", "thermometer", "causal_hmm", "vol_rsrs", "market_breadth", "macro_erp"
    ] = Field(default="thermometer")
    benchmark_code: str = Field(default="000300.XSHG")
    rsrs_window: int = Field(default=18, ge=10, le=60)
    rsrs_zscore_window: int = Field(default=200, ge=25, le=600)
    rsrs_buy_threshold: float = Field(default=0.7, ge=0.0, le=3.0)
    rsrs_sell_threshold: float = Field(default=-0.7, ge=-3.0, le=0.0)
    breadth_ma_window: int = Field(default=20, ge=5, le=120)
    min_exposure: float = Field(default=0.2, ge=0.0, le=1.0)
    max_exposure: float = Field(default=1.0, ge=0.1, le=1.0)


def _clamp_exposure(val: float, lo: float, hi: float) -> float:
    lo_c = max(0.0, min(1.0, float(lo)))
    hi_c = max(lo_c, min(1.0, float(hi)))
    if not math.isfinite(val):
        return hi_c
    return round(max(lo_c, min(hi_c, float(val))), 4)


def _load_index_ohlcv_ro(
    benchmark_code: str,
    start_date: str,
    end_date: str,
    qcfg: QuantStudioConfig,
) -> pl.DataFrame:
    """Strictly read-only OHLCV loader for ``benchmark_code`` from qdc_market.sqlite or QDCData."""
    empty = pl.DataFrame(
        schema={
            "trade_day": pl.Utf8,
            "high": pl.Float64,
            "low": pl.Float64,
            "close": pl.Float64,
            "volume": pl.Float64,
        }
    )
    code_clean = benchmark_code.strip().upper()
    code_6 = code_clean.split(".")[0]
    candidates = sorted({code_clean, code_6, f"{code_6}.XSHG", f"{code_6}.XSHE"})

    # 1. Try qdc_market.sqlite (read-only)
    mdb = qcfg.market_db_path
    if mdb is not None and mdb.is_file():
        conn = None
        try:
            conn = sqlite3.connect(mdb.resolve().as_uri() + "?mode=ro", uri=True, timeout=15.0)
            conn.execute("PRAGMA query_only=ON")
            ph = ",".join("?" for _ in candidates)
            rows = conn.execute(
                f"""
                SELECT trade_date, high, low, close, COALESCE(volume, amount, 1.0) AS vol
                FROM index_daily
                WHERE symbol IN ({ph})
                  AND trade_date <= ?
                ORDER BY trade_date ASC
                """,
                [*candidates, end_date],
            ).fetchall()
            if rows:
                seen: dict[str, tuple[float, float, float, float]] = {}
                for td, hi, lo, cl, vl in rows:
                    if hi is not None and lo is not None and cl is not None and float(cl) > 0:
                        seen[str(td)] = (float(hi), float(lo), float(cl), max(float(vl or 1.0), 1.0))
                if seen:
                    items = sorted(seen.items())
                    return pl.DataFrame(
                        {
                            "trade_day": [k for k, _ in items],
                            "high": [v[0] for _, v in items],
                            "low": [v[1] for _, v in items],
                            "close": [v[2] for _, v in items],
                            "volume": [v[3] for _, v in items],
                        }
                    )
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()

    # 2. Fallback to QDCData/cn_index_1d/full/*.parquet
    idx_dir = qcfg.qdc_root / "cn_index_1d" / "full"
    if idx_dir.is_dir():
        glob_pat = str(idx_dir / "*.parquet").replace("\\", "/")
        con = duckdb.connect()
        try:
            ph = ",".join(f"'{c}'" for c in candidates)
            rows = con.sql(
                f"""
                SELECT
                    strftime(to_timestamp(ts / 1000) + INTERVAL 8 HOURS, '%Y-%m-%d') AS td,
                    CAST(high AS DOUBLE) AS high,
                    CAST(low AS DOUBLE) AS low,
                    CAST(close AS DOUBLE) AS close,
                    COALESCE(CAST(volume AS DOUBLE), CAST(amount AS DOUBLE), 1.0) AS vol
                FROM read_parquet('{glob_pat}')
                WHERE symbol IN ({ph})
                ORDER BY td ASC
                """
            ).fetchall()
            seen2: dict[str, tuple[float, float, float, float]] = {}
            for td, hi, lo, cl, vl in rows:
                td_s = str(td)
                if td_s <= end_date and hi is not None and lo is not None and cl is not None and float(cl) > 0:
                    seen2[td_s] = (float(hi), float(lo), float(cl), max(float(vl or 1.0), 1.0))
            if seen2:
                items = sorted(seen2.items())
                return pl.DataFrame(
                    {
                        "trade_day": [k for k, _ in items],
                        "high": [v[0] for _, v in items],
                        "low": [v[1] for _, v in items],
                        "close": [v[2] for _, v in items],
                        "volume": [v[3] for _, v in items],
                    }
                )
        except Exception:
            return empty
        finally:
            con.close()
    return empty


def _load_macro_erp_ro(end_date: str, qcfg: QuantStudioConfig) -> dict[str, float]:
    """Read-only loader for CSI300 ERP daily series from ``market_cockpit.sqlite``."""
    db_candidates: list[Path] = []
    if qcfg.market_db_path is not None:
        db_candidates.append(qcfg.market_db_path.parent / "market_cockpit.sqlite")
    if qcfg.app_db_path is not None:
        db_candidates.append(qcfg.app_db_path.parent / "market_cockpit.sqlite")

    for db_p in db_candidates:
        if not db_p.is_file():
            continue
        conn = None
        try:
            conn = sqlite3.connect(db_p.resolve().as_uri() + "?mode=ro", uri=True, timeout=10.0)
            conn.execute("PRAGMA query_only=ON")
            tables = {
                str(r[0])
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            # Try standard macro ERP / bond yield tables if present
            if "macro_erp_daily" in tables:
                rows = conn.execute(
                    "SELECT trade_date, erp FROM macro_erp_daily WHERE trade_date <= ? ORDER BY trade_date ASC",
                    (end_date,),
                ).fetchall()
                out = {str(d)[:10]: float(v) for d, v in rows if v is not None and math.isfinite(float(v))}
                if out:
                    return out
            if "cn_macro_daily" in tables:
                cols = {str(r[1]).lower() for r in conn.execute("PRAGMA table_info(cn_macro_daily)").fetchall()}
                if "erp" in cols and "trade_date" in cols:
                    rows = conn.execute(
                        "SELECT trade_date, erp FROM cn_macro_daily WHERE trade_date <= ? ORDER BY trade_date ASC",
                        (end_date,),
                    ).fetchall()
                    out = {str(d)[:10]: float(v) for d, v in rows if v is not None and math.isfinite(float(v))}
                    if out:
                        return out
        except Exception:
            continue
        finally:
            if conn is not None:
                conn.close()
    return {}


def compute_vol_rsrs_series(
    index_ohlcv: pl.DataFrame,
    *,
    window: int = 18,
    zscore_window: int = 200,
    buy_threshold: float = 0.7,
    sell_threshold: float = -0.7,
    min_exposure: float = 0.2,
    max_exposure: float = 1.0,
) -> dict[str, dict[str, Any]]:
    """Strictly causal volume-weighted right-skewed modified RSRS timing signal.

    At index ``t``:
    - Weighted OLS of ``high`` on ``low`` over ``[t - N + 1 : t + 1]`` with volume weights.
    - Expanding/rolling Z-score over ``betas[max(0, t - M + 1) : t + 1]`` (strictly ``<= t``).
    - Right-skewed score ``score_t = z_t * r2_t * beta_t``.
    """
    if index_ohlcv.is_empty():
        return {}
    df = index_ohlcv.sort("trade_day")
    days = [str(d) for d in df["trade_day"].to_list()]
    highs = df["high"].to_numpy().astype(np.float64)
    lows = df["low"].to_numpy().astype(np.float64)
    vols = (
        df["volume"].to_numpy().astype(np.float64)
        if "volume" in df.columns
        else np.ones(len(days), dtype=np.float64)
    )
    vols = np.where(np.isfinite(vols) & (vols > 0), vols, 1.0)

    T = len(days)
    betas = np.full(T, np.nan, dtype=np.float64)
    r2s = np.full(T, np.nan, dtype=np.float64)

    for t in range(window - 1, T):
        x = lows[t - window + 1 : t + 1]
        y = highs[t - window + 1 : t + 1]
        w = vols[t - window + 1 : t + 1]
        w_sum = float(np.sum(w))
        if w_sum <= 1e-12:
            continue
        wn = w / w_sum
        mx = float(np.sum(wn * x))
        my = float(np.sum(wn * y))
        dx = x - mx
        dy = y - my
        var_x = float(np.sum(wn * dx * dx))
        var_y = float(np.sum(wn * dy * dy))
        if var_x <= 1e-12:
            continue
        cov_xy = float(np.sum(wn * dx * dy))
        beta = cov_xy / var_x
        r2 = (cov_xy * cov_xy) / (var_x * var_y) if var_y > 1e-12 else 0.0
        betas[t] = beta
        r2s[t] = max(0.0, min(1.0, r2))

    out: dict[str, dict[str, Any]] = {}
    span = max(1e-6, buy_threshold - sell_threshold)
    for t, td in enumerate(days):
        b = betas[t]
        r2 = r2s[t]
        if not (math.isfinite(b) and math.isfinite(r2)):
            out[td] = {"exposure": _clamp_exposure(max_exposure, min_exposure, max_exposure), "label": "rsrs_warmup", "signal": None, "mode": "vol_rsrs"}
            continue
        hist_start = max(0, t - zscore_window + 1)
        hist = betas[hist_start : t + 1]
        hist = hist[np.isfinite(hist)]
        if len(hist) < 10:
            out[td] = {"exposure": _clamp_exposure(max_exposure, min_exposure, max_exposure), "label": "rsrs_warmup", "signal": None, "mode": "vol_rsrs"}
            continue
        mu = float(np.mean(hist))
        sd = float(np.std(hist, ddof=1))
        if sd <= 1e-12:
            z_mod = 0.0
        else:
            z = (b - mu) / sd
            z_mod = float(z * r2 * max(0.2, min(3.0, b)))

        if z_mod >= buy_threshold:
            exp = max_exposure
            lbl = "rsrs_bull"
        elif z_mod <= sell_threshold:
            exp = min_exposure
            lbl = "rsrs_bear"
        else:
            frac = (z_mod - sell_threshold) / span
            exp = min_exposure + frac * (max_exposure - min_exposure)
            lbl = "rsrs_neutral"
        out[td] = {
            "exposure": _clamp_exposure(exp, min_exposure, max_exposure),
            "label": lbl,
            "signal": round(z_mod, 4),
            "mode": "vol_rsrs",
        }
    return out


def compute_market_breadth_series(
    panel: pl.DataFrame,
    *,
    ma_window: int = 20,
    min_exposure: float = 0.2,
    max_exposure: float = 1.0,
) -> dict[str, dict[str, Any]]:
    """Strictly causal cross-sectional breadth (% of stocks above own MA(window))."""
    if panel.is_empty():
        return {}
    px_col = "hfq_close" if "hfq_close" in panel.columns else ("close" if "close" in panel.columns else None)
    if px_col is None:
        return {}

    df = (
        panel.select(["trade_day", "instrument_id", px_col])
        .sort(["instrument_id", "trade_day"])
        .with_columns(
            pl.col(px_col)
            .rolling_mean(window_size=ma_window, min_samples=ma_window)
            .over("instrument_id")
            .alias("_ma")
        )
        .filter(pl.col("_ma").is_not_null() & pl.col(px_col).is_not_null())
        .with_columns((pl.col(px_col) > pl.col("_ma")).cast(pl.Float64).alias("_above"))
        .group_by("trade_day")
        .agg(pl.col("_above").mean().alias("breadth"))
        .sort("trade_day")
    )

    out: dict[str, dict[str, Any]] = {}
    for rec in df.to_dicts():
        td = str(rec["trade_day"])
        b = float(rec["breadth"]) if rec["breadth"] is not None else 0.5
        if b >= 0.65:
            exp = max_exposure
            lbl = "breadth_strong"
        elif b <= 0.25:
            exp = min_exposure
            lbl = "breadth_weak"
        else:
            frac = (b - 0.25) / 0.40
            exp = min_exposure + frac * (max_exposure - min_exposure)
            lbl = "breadth_neutral"
        out[td] = {
            "exposure": _clamp_exposure(exp, min_exposure, max_exposure),
            "label": lbl,
            "signal": round(b, 4),
            "mode": "market_breadth",
        }
    return out


def compute_macro_erp_series(
    erp_map: Mapping[str, float],
    trade_days: Sequence[str],
    *,
    lookback_days: int = 2520,
    min_exposure: float = 0.2,
    max_exposure: float = 1.0,
) -> dict[str, dict[str, Any]]:
    """Strictly causal expanding/rolling 10Y percentile rank of CSI300 ERP."""
    if not erp_map:
        return {
            td: {
                "exposure": _clamp_exposure(max_exposure, min_exposure, max_exposure),
                "label": "erp_unavailable_fallback",
                "signal": None,
                "mode": "macro_erp",
            }
            for td in trade_days
        }

    all_erp_days = sorted(erp_map.keys())
    all_vals = np.array([float(erp_map[d]) for d in all_erp_days], dtype=np.float64)
    day_to_idx = {d: i for i, d in enumerate(all_erp_days)}

    out: dict[str, dict[str, Any]] = {}
    for td in trade_days:
        idx = day_to_idx.get(td)
        if idx is None:
            # Causal forward-fill: latest ERP date <= td
            pos = int(np.searchsorted(all_erp_days, td, side="right")) - 1
            if pos < 0:
                out[td] = {
                    "exposure": _clamp_exposure(max_exposure, min_exposure, max_exposure),
                    "label": "erp_warmup",
                    "signal": None,
                    "mode": "macro_erp",
                }
                continue
            idx = pos
        start_i = max(0, idx - lookback_days + 1)
        hist = all_vals[start_i : idx + 1]
        cur = float(all_vals[idx])
        if len(hist) < 10:
            pct = 0.5
        else:
            pct = float(np.mean(hist <= cur))

        if pct >= 0.70:
            exp = max_exposure
            lbl = "erp_cheap"
        elif pct <= 0.20:
            exp = min_exposure
            lbl = "erp_expensive"
        else:
            frac = (pct - 0.20) / 0.50
            exp = min_exposure + frac * (max_exposure - min_exposure)
            lbl = "erp_neutral"
        out[td] = {
            "exposure": _clamp_exposure(exp, min_exposure, max_exposure),
            "label": lbl,
            "signal": round(pct, 4),
            "mode": "macro_erp",
        }
    return out


def compute_timing_exposure_series(
    cfg: TimingOverlayConfig,
    trade_days: Sequence[str],
    *,
    panel: pl.DataFrame | None = None,
    regime_series: pl.DataFrame | None = None,
    index_ohlcv: pl.DataFrame | None = None,
    erp_series: Mapping[str, float] | None = None,
    regime_exposure_map: Mapping[str, float] | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute strictly causal daily exposure scale dict for all 5 timing overlay modes."""
    days = sorted(set(str(d) for d in trade_days))
    if not days:
        return {}
    qcfg = quant_config or get_quant_config()

    if cfg.mode == "none":
        return {
            td: {"exposure": 1.0, "label": "unscaled", "signal": None, "mode": "none"}
            for td in days
        }

    if cfg.mode == "thermometer":
        reg_df = regime_series
        if reg_df is None and provider is not None:
            try:
                reg_df = provider.get_market_regime_series(start_date=days[0], end_date=days[-1])
            except Exception:
                reg_df = None
        exp_map = dict(DEFAULT_THERMOMETER_EXPOSURE_MAP)
        if regime_exposure_map:
            exp_map.update(regime_exposure_map)
        lbl_by_day: dict[str, str] = {}
        score_by_day: dict[str, float | None] = {}
        if reg_df is not None and not reg_df.is_empty():
            for rec in reg_df.to_dicts():
                td = str(rec["trade_day"])
                lbl_by_day[td] = str(rec.get("regime_label") or "")
                sc = rec.get("regime_score")
                score_by_day[td] = float(sc) if sc is not None and math.isfinite(float(sc)) else None
        out: dict[str, dict[str, Any]] = {}
        for td in days:
            lbl = lbl_by_day.get(td, "")
            raw_exp = exp_map.get(lbl, cfg.max_exposure) if lbl else cfg.max_exposure
            out[td] = {
                "exposure": _clamp_exposure(raw_exp, cfg.min_exposure, cfg.max_exposure),
                "label": lbl or "unscaled",
                "signal": score_by_day.get(td),
                "mode": "thermometer",
            }
        return out

    if cfg.mode == "causal_hmm":
        # Build strictly causal 3-feature daily matrix: [mkt_ret, rolling_vol_10, up_ratio]
        feat_rows: list[tuple[str, float, float]] = []
        if panel is not None and not panel.is_empty() and "ret_1d" in panel.columns:
            agg = (
                panel.group_by("trade_day")
                .agg(
                    pl.col("ret_1d").mean().alias("mret"),
                    (pl.col("ret_1d") > 0).mean().alias("up_ratio"),
                )
                .sort("trade_day")
            )
            for rec in agg.to_dicts():
                td = str(rec["trade_day"])
                if td <= days[-1]:
                    mr = float(rec["mret"]) if rec["mret"] is not None and math.isfinite(float(rec["mret"])) else 0.0
                    ur = float(rec["up_ratio"]) if rec["up_ratio"] is not None and math.isfinite(float(rec["up_ratio"])) else 0.5
                    feat_rows.append((td, mr, ur))
        if len(feat_rows) < 20:
            return {
                td: {"exposure": _clamp_exposure(cfg.max_exposure, cfg.min_exposure, cfg.max_exposure), "label": "hmm_warmup", "signal": None, "mode": "causal_hmm"}
                for td in days
            }
        f_days = [r[0] for r in feat_rows]
        mrets = np.array([r[1] for r in feat_rows], dtype=np.float64)
        up_r = np.array([r[2] for r in feat_rows], dtype=np.float64)
        # Causal 10-day rolling volatility
        vol10 = np.zeros(len(mrets), dtype=np.float64)
        for i in range(len(mrets)):
            w_slice = mrets[max(0, i - 9) : i + 1]
            vol10[i] = float(np.std(w_slice, ddof=1)) if len(w_slice) >= 2 else 0.01
        feats = np.column_stack([mrets, vol10, up_r])
        warmup = min(40, max(15, len(f_days) // 4))
        hmm_res = run_causal_hmm_filter(feats, n_states=3, min_warmup_days=warmup, refit_interval_days=15, max_em_iter=20)
        probs = hmm_res["filtered_probs"]  # (T, 3): state 0 = bear, 1 = neutral, 2 = bull
        mid_exp = 0.5 * (cfg.min_exposure + cfg.max_exposure)
        state_exps = np.array([cfg.min_exposure, mid_exp, cfg.max_exposure], dtype=np.float64)
        by_day: dict[str, dict[str, Any]] = {}
        labels = ["hmm_bear", "hmm_neutral", "hmm_bull"]
        for i, td in enumerate(f_days):
            p = probs[i]
            exp = float(p @ state_exps)
            dom = int(np.argmax(p))
            by_day[td] = {
                "exposure": _clamp_exposure(exp, cfg.min_exposure, cfg.max_exposure),
                "label": labels[dom],
                "signal": round(float(p[2] - p[0]), 4),
                "mode": "causal_hmm",
            }
        return {
            td: by_day.get(td, {"exposure": _clamp_exposure(cfg.max_exposure, cfg.min_exposure, cfg.max_exposure), "label": "hmm_warmup", "signal": None, "mode": "causal_hmm"})
            for td in days
        }

    if cfg.mode == "vol_rsrs":
        ohlcv = (
            index_ohlcv
            if index_ohlcv is not None
            else _load_index_ohlcv_ro(cfg.benchmark_code, days[0], days[-1], qcfg)
        )
        raw_map = compute_vol_rsrs_series(
            ohlcv,
            window=cfg.rsrs_window,
            zscore_window=cfg.rsrs_zscore_window,
            buy_threshold=cfg.rsrs_buy_threshold,
            sell_threshold=cfg.rsrs_sell_threshold,
            min_exposure=cfg.min_exposure,
            max_exposure=cfg.max_exposure,
        )
        return {
            td: raw_map.get(td, {"exposure": _clamp_exposure(cfg.max_exposure, cfg.min_exposure, cfg.max_exposure), "label": "rsrs_warmup", "signal": None, "mode": "vol_rsrs"})
            for td in days
        }

    if cfg.mode == "market_breadth":
        raw_map = (
            compute_market_breadth_series(
                panel,
                ma_window=cfg.breadth_ma_window,
                min_exposure=cfg.min_exposure,
                max_exposure=cfg.max_exposure,
            )
            if panel is not None
            else {}
        )
        return {
            td: raw_map.get(td, {"exposure": _clamp_exposure(cfg.max_exposure, cfg.min_exposure, cfg.max_exposure), "label": "breadth_warmup", "signal": None, "mode": "market_breadth"})
            for td in days
        }

    if cfg.mode == "macro_erp":
        erp_map = erp_series if erp_series is not None else _load_macro_erp_ro(days[-1], qcfg)
        return compute_macro_erp_series(
            erp_map,
            days,
            min_exposure=cfg.min_exposure,
            max_exposure=cfg.max_exposure,
        )

    return {
        td: {"exposure": 1.0, "label": "unscaled", "signal": None, "mode": "none"}
        for td in days
    }
