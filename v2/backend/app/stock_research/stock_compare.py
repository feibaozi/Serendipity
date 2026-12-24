"""Read-only Multi-Stock Compare Workbench Engine (Wave 2 · Package R3).

Compares 2–4 A-share stocks side-by-side (strictly read-only, 0 LLM, 0 DB writes):
- Aligned trading-day normalized NAV (base=100) and optional excess return vs 000300.XSHG
- Window risk/return stats: period return, excess return, max drawdown, annualized volatility, rough Sharpe
- Deterministic moving chip summary (CYQ winner rate, average cost deviation, 90% concentration)
- 6-dimension standardized radar scores (valuation cheapness, growth, profitability, momentum, capital flow, chip profit)
- Core valuation/financial/capital comparison metrics (ADR-02 null-safe)
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from pathlib import Path
import re
import statistics
from typing import Any

import duckdb

from app.db.connection import get_market_db_path
from app.platform_data.market_store import connect_ro
from app.platform_data.sync_engine import default_qdc_root

_CODE6_RE = re.compile(r"(\d{6})")
VALID_WINDOWS = (20, 60, 120, 250)


def _clean_float(val: Any, digits: int = 2) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def _norm_symbol(raw: str) -> tuple[str, str, str]:
    text = str(raw or "").strip().upper()
    m = _CODE6_RE.search(text)
    if not m:
        raise ValueError(f"Invalid A-share symbol: {raw!r}")
    code6 = m.group(1)
    if ".SH" in text or ".XSHG" in text:
        return code6, f"{code6}.XSHG", f"{code6}.SH"
    if ".SZ" in text or ".XSHE" in text:
        return code6, f"{code6}.XSHE", f"{code6}.SZ"
    if ".BJ" in text or ".XBSE" in text:
        return code6, f"{code6}.XBSE", f"{code6}.BJ"
    if code6.startswith(("6", "9")):
        return code6, f"{code6}.XSHG", f"{code6}.SH"
    if code6.startswith(("4", "8")):
        return code6, f"{code6}.XBSE", f"{code6}.BJ"
    return code6, f"{code6}.XSHE", f"{code6}.SZ"


def _compute_chip_summary(bars: list[dict[str, float]]) -> dict[str, float | None]:
    """Lightweight deterministic CYQ chip distribution summary over OHLCV bars."""
    if len(bars) < 5:
        return {
            "winner_rate_pct": None,
            "avg_cost": None,
            "avg_cost_deviation_pct": None,
            "concentration_90_pct": None,
        }

    # Decay-weighted typical price histogram (50 bins across min_low..max_high)
    lows = [b["low"] for b in bars if b["low"] > 0]
    highs = [b["high"] for b in bars if b["high"] > 0]
    if not lows or not highs:
        return {
            "winner_rate_pct": None,
            "avg_cost": None,
            "avg_cost_deviation_pct": None,
            "concentration_90_pct": None,
        }
    p_min = min(lows)
    p_max = max(highs)
    latest_close = bars[-1]["close"]
    if p_max <= p_min or latest_close <= 0:
        return {
            "winner_rate_pct": 50.0,
            "avg_cost": round(latest_close, 2),
            "avg_cost_deviation_pct": 0.0,
            "concentration_90_pct": 0.0,
        }

    n_bins = 50
    step = (p_max - p_min) / n_bins
    bins = [0.0] * n_bins
    # Exponential decay ~0.97 per day so recent turnover dominates
    decay = 0.97
    for b in bars:
        for j in range(n_bins):
            bins[j] *= decay
        vol = max(1.0, b["volume"])
        lo_idx = max(0, min(n_bins - 1, int((b["low"] - p_min) / step)))
        hi_idx = max(0, min(n_bins - 1, int((b["high"] - p_min) / step)))
        span = max(1, hi_idx - lo_idx + 1)
        per_bin = vol / span
        for j in range(lo_idx, hi_idx + 1):
            bins[j] += per_bin

    total_w = sum(bins)
    if total_w <= 0:
        return {
            "winner_rate_pct": None,
            "avg_cost": None,
            "avg_cost_deviation_pct": None,
            "concentration_90_pct": None,
        }

    avg_cost = 0.0
    winner_w = 0.0
    cum = 0.0
    p05 = p_min
    p95 = p_max
    found_05 = False
    found_95 = False
    for j in range(n_bins):
        mid = p_min + (j + 0.5) * step
        w = bins[j] / total_w
        avg_cost += mid * w
        if mid <= latest_close:
            winner_w += w
        cum += w
        if not found_05 and cum >= 0.05:
            p05 = mid
            found_05 = True
        if not found_95 and cum >= 0.95:
            p95 = mid
            found_95 = True

    conc_90 = ((p95 - p05) / (p95 + p05)) * 100.0 if (p95 + p05) > 0 else 0.0
    dev_pct = ((latest_close / avg_cost) - 1.0) * 100.0 if avg_cost > 0 else None
    return {
        "winner_rate_pct": round(_clamp(winner_w * 100.0), 1),
        "avg_cost": round(avg_cost, 2),
        "avg_cost_deviation_pct": _clean_float(dev_pct, 2),
        "concentration_90_pct": round(_clamp(conc_90), 1),
    }


def _compute_risk_stats(
    closes: list[float],
    bench_return_pct: float | None,
) -> dict[str, float | None]:
    if len(closes) < 2 or closes[0] <= 0:
        return {
            "period_return_pct": None,
            "excess_return_pct": None,
            "max_drawdown_pct": None,
            "annualized_volatility_pct": None,
            "sharpe_rough": None,
        }
    period_ret = ((closes[-1] / closes[0]) - 1.0) * 100.0
    excess_ret = (period_ret - bench_return_pct) if bench_return_pct is not None else None

    peak = closes[0]
    max_dd = 0.0
    daily_rets: list[float] = []
    for i in range(1, len(closes)):
        c = closes[i]
        prev = closes[i - 1]
        if prev > 0:
            daily_rets.append((c / prev) - 1.0)
        if c > peak:
            peak = c
        if peak > 0:
            dd = ((c / peak) - 1.0) * 100.0
            if dd < max_dd:
                max_dd = dd

    ann_vol: float | None = None
    sharpe: float | None = None
    if len(daily_rets) >= 2:
        std_d = statistics.stdev(daily_rets)
        ann_vol = std_d * math.sqrt(252.0) * 100.0
        if ann_vol > 1e-6:
            ann_ret = ((closes[-1] / closes[0]) ** (252.0 / len(daily_rets)) - 1.0) * 100.0
            sharpe = ann_ret / ann_vol

    return {
        "period_return_pct": _clean_float(period_ret, 2),
        "excess_return_pct": _clean_float(excess_ret, 2),
        "max_drawdown_pct": _clean_float(max_dd, 2),
        "annualized_volatility_pct": _clean_float(ann_vol, 2),
        "sharpe_rough": _clean_float(sharpe, 2),
    }


def compare_stocks(
    symbols: list[str],
    *,
    window_days: int = 60,
    benchmark: str = "000300.XSHG",
    adjust: str = "hfq",
    as_of_date: str | None = None,
    qdc_root: str | Path | None = None,
    market_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compare 2–4 A-share stocks over aligned trading days (strictly read-only, 0 LLM)."""
    if not symbols or len(symbols) < 2 or len(symbols) > 4:
        raise ValueError("symbols must contain between 2 and 4 A-share stocks")
    win = int(window_days)
    if win not in VALID_WINDOWS:
        raise ValueError(f"window_days must be one of {VALID_WINDOWS}")
    bench = str(benchmark or "none").strip()
    if bench not in ("000300.XSHG", "none"):
        raise ValueError("benchmark must be '000300.XSHG' or 'none'")
    adj = str(adjust or "hfq").strip().lower()
    if adj not in ("hfq", "raw"):
        raise ValueError("adjust must be 'hfq' or 'raw'")

    parsed: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for raw in symbols:
        c6, iid, ts = _norm_symbol(raw)
        if c6 in seen:
            continue
        seen.add(c6)
        parsed.append((c6, iid, ts))
    if len(parsed) < 2:
        raise ValueError("Must provide at least 2 distinct A-share symbols")

    inst_ids = [p[1] for p in parsed]
    db_path = Path(market_db_path) if market_db_path else get_market_db_path(configured_only=False)
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()

    names_map: dict[str, str] = {}
    ind_map: dict[str, str] = {}
    val_map: dict[str, dict[str, Any]] = {}
    fin_map: dict[str, dict[str, Any]] = {}
    mf_map: dict[str, float | None] = {}
    bars_by_inst: dict[str, dict[str, dict[str, float]]] = {}
    bench_closes_by_day: dict[str, float] = {}
    sources: list[str] = []

    if db_path is not None and Path(db_path).exists():
        con = connect_ro(db_path)
        try:
            sources.append("qdc_market.sqlite (?mode=ro)")
            ph = ",".join("?" for _ in inst_ids)

            for r in con.execute(
                f"SELECT instrument_id, name FROM instrument_identity WHERE instrument_id IN ({ph}) ORDER BY publication_id ASC",
                inst_ids,
            ).fetchall():
                if r[1]:
                    names_map[str(r[0])] = str(r[1])

            for r in con.execute(
                f"SELECT instrument_id, l1_name, l2_name FROM stock_industry WHERE instrument_id IN ({ph}) ORDER BY snapshot_date ASC, publication_id ASC",
                inst_ids,
            ).fetchall():
                lbl = str(r[2] or r[1] or "").strip()
                if lbl:
                    ind_map[str(r[0])] = lbl

            # Determine anchor trade day
            if as_of_date:
                anchor_day = as_of_date[:10]
            else:
                row_max = con.execute(
                    f"SELECT MAX(trade_day) FROM stock_daily WHERE instrument_id IN ({ph})",
                    inst_ids,
                ).fetchone()
                anchor_day = str(row_max[0]) if row_max and row_max[0] else datetime.now(timezone.utc).date().isoformat()

            # Generous calendar lookback to capture `window_days` trading days
            lookback_cal_days = int(win * 1.65) + 30
            cutoff_day = (date.fromisoformat(anchor_day) - timedelta(days=lookback_cal_days)).isoformat()

            # Load adjustment factors if hfq
            adj_by_inst: dict[str, list[tuple[str, float]]] = {}
            if adj == "hfq":
                for r in con.execute(
                    f"""
                    SELECT instrument_id, effective_day, hfq_factor
                    FROM stock_adj_factor
                    WHERE instrument_id IN ({ph}) AND effective_day <= ?
                    ORDER BY effective_day ASC, publication_id ASC
                    """,
                    [*inst_ids, anchor_day],
                ).fetchall():
                    if r[2] is not None and float(r[2]) > 0:
                        adj_by_inst.setdefault(str(r[0]), []).append((str(r[1]), float(r[2])))

            def _factor(iid: str, tday: str) -> float:
                if adj != "hfq":
                    return 1.0
                pairs = adj_by_inst.get(iid)
                if not pairs:
                    return 1.0
                fac = 1.0
                for eff, val in pairs:
                    if eff <= tday:
                        fac = val
                    else:
                        break
                return fac

            for r in con.execute(
                f"""
                SELECT instrument_id, trade_day, open, high, low, close, volume_shares
                FROM stock_daily
                WHERE instrument_id IN ({ph}) AND trade_day >= ? AND trade_day <= ?
                ORDER BY trade_day ASC, publication_id ASC
                """,
                [*inst_ids, cutoff_day, anchor_day],
            ).fetchall():
                if r[5] is None or float(r[5]) <= 0:
                    continue
                iid = str(r[0])
                tday = str(r[1])
                fac = _factor(iid, tday)
                bars_by_inst.setdefault(iid, {})[tday] = {
                    "open": float(r[2] or r[5]) * fac,
                    "high": float(r[3] or r[5]) * fac,
                    "low": float(r[4] or r[5]) * fac,
                    "close": float(r[5]) * fac,
                    "volume": float(r[6] or 0.0),
                }

            if bench != "none":
                for r in con.execute(
                    """
                    SELECT trade_day, close
                    FROM index_daily
                    WHERE index_code = ? AND trade_day >= ? AND trade_day <= ?
                    ORDER BY trade_day ASC, publication_id ASC
                    """,
                    (bench, cutoff_day, anchor_day),
                ).fetchall():
                    if r[1] is not None and float(r[1]) > 0:
                        bench_closes_by_day[str(r[0])] = float(r[1])

            # Latest valuation
            for r in con.execute(
                f"""
                SELECT instrument_id, trade_day, close, pe_ttm, pb, ps_ttm, market_cap
                FROM stock_valuation_daily
                WHERE instrument_id IN ({ph}) AND trade_day <= ?
                ORDER BY trade_day ASC, publication_id ASC
                """,
                [*inst_ids, anchor_day],
            ).fetchall():
                val_map[str(r[0])] = {
                    "close": _clean_float(r[2], 2),
                    "pe_ttm": _clean_float(r[3], 2),
                    "pb": _clean_float(r[4], 2),
                    "ps_ttm": _clean_float(r[5], 2),
                    "market_cap_yuan": _clean_float(r[6], 2),
                }

            # Latest financial current
            for r in con.execute(
                f"""
                SELECT instrument_id, total_operating_revenue_yoy_pct, parent_netprofit_yoy_pct,
                       sales_gross_margin_pct, sales_net_margin_pct, weighted_roe_pct, debt_to_assets_pct
                FROM stock_financial_current
                WHERE instrument_id IN ({ph})
                ORDER BY report_period ASC, publication_id ASC
                """,
                inst_ids,
            ).fetchall():
                fin_map[str(r[0])] = {
                    "revenue_yoy_pct": _clean_float(r[1], 2),
                    "netprofit_yoy_pct": _clean_float(r[2], 2),
                    "gross_margin_pct": _clean_float(r[3], 2),
                    "net_margin_pct": _clean_float(r[4], 2),
                    "roe_pct": _clean_float(r[5], 2),
                    "debt_to_assets_pct": _clean_float(r[6], 2),
                }

            # 5D mainflow sum
            mf_cut = (date.fromisoformat(anchor_day) - timedelta(days=15)).isoformat()
            mf_days: dict[str, dict[str, float]] = {}
            for r in con.execute(
                f"""
                SELECT instrument_id, trade_day, main_net_amount
                FROM stock_mainflow_daily
                WHERE instrument_id IN ({ph}) AND trade_day >= ? AND trade_day <= ?
                ORDER BY trade_day ASC, publication_id ASC
                """,
                [*inst_ids, mf_cut, anchor_day],
            ).fetchall():
                if r[2] is not None and math.isfinite(float(r[2])):
                    mf_days.setdefault(str(r[0]), {})[str(r[1])] = float(r[2])
            for iid, dmap in mf_days.items():
                last5 = sorted(dmap.keys())[-5:]
                if last5:
                    mf_map[iid] = round(sum(dmap[d] for d in last5), 2)
        finally:
            con.close()
    else:
        anchor_day = as_of_date[:10] if as_of_date else datetime.now(timezone.utc).date().isoformat()

    # 3Y PE percentile via DuckDB zero-copy (optional enrichment)
    pe_3y_pct_map: dict[str, float | None] = {}
    val_dir = root / "cn_valuation_1d" / "full"
    val_files = [p.as_posix() for p in sorted(val_dir.glob("*.parquet"))] if val_dir.exists() else []
    if val_files:
        dcon = duckdb.connect(":memory:")
        try:
            cutoff_3y = (date.fromisoformat(anchor_day) - timedelta(days=3 * 366)).isoformat()
            rows = dcon.execute(
                """
                SELECT symbol, pe_ttm
                FROM read_parquet($1, union_by_name=true)
                WHERE symbol = ANY($2)
                  AND trade_date >= $3 AND trade_date <= $4
                  AND pe_ttm > 0 AND pe_ttm <= 500
                """,
                [val_files, inst_ids, cutoff_3y, anchor_day],
            ).fetchall()
            hist_pe: dict[str, list[float]] = {}
            for r in rows:
                hist_pe.setdefault(str(r[0]), []).append(float(r[1]))
            if hist_pe:
                sources.append("QDC cn_valuation_1d (3Y PE percentile)")
            for iid, vals in hist_pe.items():
                cur_pe = (val_map.get(iid) or {}).get("pe_ttm")
                if cur_pe is not None and cur_pe > 0 and vals:
                    le = sum(1 for v in vals if v <= cur_pe)
                    pe_3y_pct_map[iid] = round((le / len(vals)) * 100.0, 1)
        except Exception:
            pass
        finally:
            dcon.close()

    # Align union trading days (take latest `win` days)
    all_days_set: set[str] = set()
    for dmap in bars_by_inst.values():
        all_days_set.update(dmap.keys())
    aligned_days = sorted(all_days_set)[-win:]

    # Benchmark normalized NAV series
    bench_nav: list[float | None] = []
    bench_base: float | None = None
    bench_valid_closes: list[float] = []
    if bench != "none" and aligned_days:
        last_b: float | None = None
        for d in aligned_days:
            c = bench_closes_by_day.get(d)
            if c is not None:
                last_b = c
            if last_b is not None:
                if bench_base is None:
                    bench_base = last_b
                bench_valid_closes.append(last_b)
                bench_nav.append(round((last_b / bench_base) * 100.0, 2))
            else:
                bench_nav.append(None)
    bench_ret_pct = (
        round(((bench_valid_closes[-1] / bench_valid_closes[0]) - 1.0) * 100.0, 2)
        if len(bench_valid_closes) >= 2 and bench_valid_closes[0] > 0
        else None
    )

    items_out: list[dict[str, Any]] = []
    for c6, iid, _ts in parsed:
        dmap = bars_by_inst.get(iid) or {}
        ordered_bars: list[dict[str, float]] = []
        nav_series: list[float | None] = []
        excess_series: list[float | None] = []
        base_close: float | None = None
        last_close: float | None = None

        for idx, d in enumerate(aligned_days):
            b = dmap.get(d)
            if b is not None:
                ordered_bars.append(b)
                last_close = b["close"]
            if last_close is not None:
                if base_close is None:
                    base_close = last_close
                nav_val = round((last_close / base_close) * 100.0, 2)
                nav_series.append(nav_val)
                b_val = bench_nav[idx] if idx < len(bench_nav) else None
                excess_series.append(round(nav_val - b_val, 2) if b_val is not None else None)
            else:
                nav_series.append(None)
                excess_series.append(None)

        closes_only = [b["close"] for b in ordered_bars]
        risk_stats = _compute_risk_stats(closes_only, bench_ret_pct)
        chip_summary = _compute_chip_summary(ordered_bars)

        v = val_map.get(iid) or {}
        f = fin_map.get(iid) or {}
        pe_pct = pe_3y_pct_map.get(iid)
        mf_5d = mf_map.get(iid)
        mcap = v.get("market_cap_yuan")

        # 6-dimension standardized radar scores (0..100)
        missing_dims: list[str] = []
        # 1. Valuation cheapness
        if pe_pct is not None:
            r_val = round(_clamp(100.0 - pe_pct), 1)
        elif v.get("pe_ttm") is not None and v["pe_ttm"] > 0:
            r_val = round(_clamp(100.0 - min(100.0, v["pe_ttm"] * 1.2)), 1)
        else:
            r_val = 50.0
            missing_dims.append("valuation_cheapness")

        # 2. Growth
        g_vals = [x for x in (f.get("revenue_yoy_pct"), f.get("netprofit_yoy_pct")) if x is not None]
        if g_vals:
            avg_g = sum(g_vals) / len(g_vals)
            r_growth = round(_clamp(50.0 + avg_g * 0.8), 1)
        else:
            r_growth = 50.0
            missing_dims.append("growth")

        # 3. Profitability
        p_scores: list[float] = []
        if f.get("gross_margin_pct") is not None:
            p_scores.append(_clamp(f["gross_margin_pct"] * 1.1))
        if f.get("roe_pct") is not None:
            p_scores.append(_clamp(f["roe_pct"] * 3.0))
        if p_scores:
            r_prof = round(sum(p_scores) / len(p_scores), 1)
        else:
            r_prof = 50.0
            missing_dims.append("profitability")

        # 4. Momentum
        if risk_stats["period_return_pct"] is not None:
            r_mom = round(_clamp(50.0 + risk_stats["period_return_pct"] * 1.2), 1)
        else:
            r_mom = 50.0
            missing_dims.append("momentum")

        # 5. Capital flow
        if mf_5d is not None and mcap and mcap > 0:
            flow_ratio_pct = (mf_5d / mcap) * 100.0
            r_flow = round(_clamp(50.0 + flow_ratio_pct * 30.0), 1)
        elif mf_5d is not None:
            r_flow = round(_clamp(50.0 + (15.0 if mf_5d > 0 else -15.0)), 1)
        else:
            r_flow = 50.0
            missing_dims.append("capital_flow")

        # 6. Chip profit
        if chip_summary["winner_rate_pct"] is not None:
            r_chip = chip_summary["winner_rate_pct"]
        else:
            r_chip = 50.0
            missing_dims.append("chip_profit")

        items_out.append(
            {
                "code6": c6,
                "symbol": iid,
                "name": names_map.get(iid, c6),
                "industry": ind_map.get(iid),
                "nav_series": nav_series,
                "excess_series": excess_series,
                "risk": risk_stats,
                "chip": chip_summary,
                "radar": {
                    "valuation_cheapness": r_val,
                    "growth": r_growth,
                    "profitability": r_prof,
                    "momentum": r_mom,
                    "capital_flow": r_flow,
                    "chip_profit": r_chip,
                    "missing_dims": missing_dims,
                },
                "metrics": {
                    "close": v.get("close"),
                    "market_cap_yuan": mcap,
                    "pe_ttm": v.get("pe_ttm"),
                    "pe_3y_percentile": pe_pct,
                    "pb": v.get("pb"),
                    "ps_ttm": v.get("ps_ttm"),
                    "revenue_yoy_pct": f.get("revenue_yoy_pct"),
                    "netprofit_yoy_pct": f.get("netprofit_yoy_pct"),
                    "gross_margin_pct": f.get("gross_margin_pct"),
                    "net_margin_pct": f.get("net_margin_pct"),
                    "roe_pct": f.get("roe_pct"),
                    "debt_to_assets_pct": f.get("debt_to_assets_pct"),
                    "main_net_5d_yuan": mf_5d,
                },
            }
        )

    return {
        "window_days": win,
        "benchmark": bench,
        "adjust": adj,
        "as_of_date": aligned_days[-1] if aligned_days else anchor_day,
        "dates": aligned_days,
        "benchmark_nav": bench_nav if bench != "none" else [],
        "benchmark_return_pct": bench_ret_pct if bench != "none" else None,
        "stocks": items_out,
        "contract": {
            "writes_performed": False,
            "llm_calls": 0,
            "missing_policy": "adr02_null_no_zero_fill",
            "sources": list(dict.fromkeys(sources)),
        },
    }
