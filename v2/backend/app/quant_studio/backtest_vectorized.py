"""Vectorized fast backtest engine + shared KPI/benchmark/persistence helpers (Package Q2B).

Zero-lookahead invariant:
Target weights emitted on trade day ``t`` are applied to earn returns on ``t -> t+1``
(strictly 1-day lag between signal close and realized return).
"""
from __future__ import annotations

import json
import logging
import math
from pathlib import Path
import sqlite3
from typing import Any, Literal, Mapping, Sequence
import uuid

import duckdb
import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field
from scipy import stats

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.contracts import TargetIntent, classify_sample_adequacy
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.declarative_strategy import DeclarativeStrategy
from app.quant_studio.overfit_basic import record_backtest_trial
from app.quant_studio.strategy_registry import load_declarative_strategy, record_lineage_edge

logger = logging.getLogger(__name__)


class BacktestRunConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    strategy_id: str = Field(..., min_length=1)
    strategy_version: str | None = None
    engine_type: Literal["vectorized", "event_astock"] = Field(default="vectorized")
    universe_id: str | None = None
    benchmark_code: str = Field(default="000300.XSHG")
    start_date: str | None = None
    end_date: str | None = None
    initial_capital: float = Field(default=1_000_000.0, gt=1000.0)
    execution_price_mode: Literal["next_open", "vwap", "close"] = Field(default="next_open")
    commission_rate: float = Field(default=0.00025, ge=0.0, le=0.01)
    min_commission: float = Field(default=5.0, ge=0.0)
    stamp_duty_rate: float = Field(default=0.0005, ge=0.0, le=0.01)
    transfer_fee_rate: float = Field(default=0.00001, ge=0.0, le=0.01)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=200.0)
    max_participation_rate: float = Field(default=0.05, gt=0.0, le=1.0)
    impact_coeff: float = Field(default=0.1, ge=0.0, le=2.0)
    lot_size: int = Field(default=100, ge=1)
    exclude_unlock_30d_ratio_gt: float | None = Field(default=None, gt=0.0, le=100.0)
    risk_free_rate: float = Field(default=0.02, ge=0.0, le=0.15)
    strategy_profile: Literal["auto", "index_enhancement", "absolute_return", "multi_asset"] = Field(default="auto")
    oos_split_date: str | None = Field(default=None, max_length=10)
    stock_stop_loss_pct: float | None = Field(default=None, gt=0.0, le=0.95)
    trailing_stop_activate_pct: float | None = Field(default=None, gt=0.0, le=5.0)
    trailing_stop_drawdown_pct: float | None = Field(default=None, gt=0.0, le=0.95)
    hold_prev_limit_up: bool = Field(default=False)
    cash_parking_mode: Literal["none", "rf_rate", "etf"] = Field(default="none")
    cash_parking_symbol: str | None = Field(default=None, max_length=24)
    # Optional Multi-Pod portfolio backtest overrides (used when strategy_kind == 'multi_pod')
    mp_dd_control_enabled: bool | None = Field(default=None)
    mp_dd_step1_threshold: float | None = Field(default=None, lt=0.0, gt=-0.95)
    mp_dd_step1_scale: float | None = Field(default=None, gt=0.0, le=1.0)
    mp_dd_step2_threshold: float | None = Field(default=None, lt=0.0, gt=-0.95)
    mp_dd_step2_scale: float | None = Field(default=None, gt=0.0, le=1.0)
    mp_rebalance_mode: Literal["causal_monthly", "static_full_sample"] | None = Field(default=None)
    mp_cov_lookback_days: int | None = Field(default=None, ge=20, le=504)
    mp_cash_parking_rate_annual: float | None = Field(default=None, ge=0.0, le=0.10)


def load_benchmark_returns(
    benchmark_code: str,
    trade_days: Sequence[str],
    *,
    config: QuantStudioConfig | None = None,
) -> dict[str, float]:
    """Load daily simple returns for ``benchmark_code`` strictly read-only from qdc_market.sqlite or QDCData."""
    if not trade_days:
        return {}
    cfg = config or get_quant_config()
    day_set = set(trade_days)
    min_d, max_d = min(trade_days), max(trade_days)
    code_clean = benchmark_code.strip().upper()
    code_6 = code_clean.split(".")[0]
    candidates = {code_clean, code_6, f"{code_6}.XSHG", f"{code_6}.XSHE", f"{code_6}.SH", f"{code_6}.SZ"}

    closes: list[tuple[str, float]] = []

    # 1. Try read-only qdc_market.sqlite (index_daily)
    mdb = cfg.market_db_path
    if mdb is not None and mdb.is_file():
        conn = None
        try:
            conn = sqlite3.connect(mdb.resolve().as_uri() + "?mode=ro", uri=True, timeout=15.0)
            conn.execute("PRAGMA query_only=ON")
            ph = ",".join("?" for _ in candidates)
            rows = conn.execute(
                f"""
                SELECT trade_date, close
                FROM index_daily
                WHERE symbol IN ({ph})
                  AND trade_date >= ? AND trade_date <= ?
                ORDER BY trade_date ASC
                """,
                [*sorted(candidates), min_d, max_d],
            ).fetchall()
            # Deduplicate per trade_date (keep latest)
            seen: dict[str, float] = {}
            for td, c in rows:
                if c is not None and float(c) > 0:
                    seen[str(td)] = float(c)
            closes = sorted(seen.items())
        except Exception as exc:
            logger.warning(
                "[quant_studio.backtest_vectorized] failed to load benchmark %s from qdc_market.sqlite: %s",
                benchmark_code,
                exc,
            )
            closes = []
        finally:
            if conn is not None:
                conn.close()

    # 2. Fallback to read-only QDCData/cn_index_1d/full/*.parquet
    if not closes:
        idx_dir = cfg.qdc_root / "cn_index_1d" / "full"
        if idx_dir.is_dir():
            glob_pat = str(idx_dir / "*.parquet").replace("\\", "/")
            try:
                con = duckdb.connect()
                ph = ",".join(f"'{c}'" for c in sorted(candidates))
                rows = con.sql(
                    f"""
                    SELECT strftime(to_timestamp(ts / 1000) + INTERVAL 8 HOURS, '%Y-%m-%d') AS td, close
                    FROM read_parquet('{glob_pat}')
                    WHERE symbol IN ({ph})
                    ORDER BY td ASC
                    """
                ).fetchall()
                con.close()
                seen = {str(td): float(c) for td, c in rows if c is not None and float(c) > 0}
                closes = sorted(seen.items())
            except Exception as exc:
                logger.warning(
                    "[quant_studio.backtest_vectorized] failed to load benchmark %s from QDCData parquet: %s",
                    benchmark_code,
                    exc,
                )
                closes = []

    if len(closes) < 2:
        return {td: 0.0 for td in trade_days}

    ret_map: dict[str, float] = {}
    prev_c: float | None = None
    for td, c in closes:
        if prev_c is not None and prev_c > 0:
            ret_map[td] = (c / prev_c) - 1.0
        else:
            ret_map[td] = 0.0
        prev_c = c
    return {td: ret_map.get(td, 0.0) for td in trade_days if td in day_set}


_SIZING_BLOCK_REASONS = frozenset(
    {
        "insufficient_cash",
        "min_lot_size",
        "below_lot_size",
        "zero_qty",
        "cash_insufficient",
    }
)


def _compute_slice_metrics(
    daily_ret: np.ndarray,
    bench_ret: np.ndarray,
    nav: np.ndarray,
    bench_nav: np.ndarray,
    *,
    risk_free_rate: float = 0.02,
) -> dict[str, Any]:
    """Compute standardized return/risk/excess metrics for a sub-period slice."""
    n = len(daily_ret)
    if n == 0:
        return {
            "trading_days": 0,
            "strategy_return": 0.0,
            "annual_return": 0.0,
            "benchmark_return": 0.0,
            "excess_return": 0.0,
            "annual_excess_return": 0.0,
            "sharpe": 0.0,
            "sharpe_raw_rf0": 0.0,
            "max_drawdown": 0.0,
            "excess_max_drawdown": 0.0,
            "information_ratio": 0.0,
        }

    fin_ret = daily_ret[np.isfinite(daily_ret)]
    fin_bench = bench_ret[np.isfinite(bench_ret)]

    # Re-base slice wealth from daily returns so every slice starts at 1.0 cleanly
    slice_nav = np.cumprod(1.0 + np.nan_to_num(daily_ret, nan=0.0))
    slice_bench = np.cumprod(1.0 + np.nan_to_num(bench_ret, nan=0.0))
    strat_ret = float(slice_nav[-1] - 1.0)
    b_ret = float(slice_bench[-1] - 1.0)
    exc_ret = strat_ret - b_ret

    years = max(n / 252.0, 1.0 / 252.0)
    ann_ret = float((1.0 + strat_ret) ** (1.0 / years) - 1.0) if (1.0 + strat_ret) > 0 else -1.0
    b_ann = float((1.0 + b_ret) ** (1.0 / years) - 1.0) if (1.0 + b_ret) > 0 else -1.0
    ann_exc = ann_ret - b_ann

    rf_daily = float(risk_free_rate) / 252.0
    if len(fin_ret) >= 2:
        std_r = float(np.std(fin_ret, ddof=1))
        if std_r > 1e-12:
            sharpe_rf0 = float((np.mean(fin_ret) / std_r) * math.sqrt(252.0))
            sharpe_rf = float(((np.mean(fin_ret) - rf_daily) / std_r) * math.sqrt(252.0))
        else:
            sharpe_rf0 = 0.0
            sharpe_rf = 0.0
    else:
        sharpe_rf0 = 0.0
        sharpe_rf = 0.0

    # Absolute max drawdown on slice
    peaks = np.maximum.accumulate(np.concatenate(([1.0], slice_nav)))
    dd = np.where(peaks > 0, (np.concatenate(([1.0], slice_nav)) / peaks) - 1.0, 0.0)
    max_dd = float(np.min(dd)) if len(dd) > 0 else 0.0

    # Excess (relative wealth) max drawdown on slice
    rel_nav = np.where(slice_bench > 1e-12, slice_nav / slice_bench, slice_nav)
    rel_peaks = np.maximum.accumulate(np.concatenate(([1.0], rel_nav)))
    rel_dd = np.where(rel_peaks > 0, (np.concatenate(([1.0], rel_nav)) / rel_peaks) - 1.0, 0.0)
    exc_max_dd = float(np.min(rel_dd)) if len(rel_dd) > 0 else 0.0

    # Information ratio
    act = daily_ret - bench_ret
    fin_act = act[np.isfinite(act)]
    if len(fin_act) >= 2 and float(np.std(fin_act, ddof=1)) > 1e-12:
        ir = float((np.mean(fin_act) / np.std(fin_act, ddof=1)) * math.sqrt(252.0))
    else:
        ir = 0.0

    return {
        "trading_days": int(n),
        "strategy_return": round(strat_ret, 6),
        "annual_return": round(ann_ret, 6),
        "benchmark_return": round(b_ret, 6),
        "excess_return": round(exc_ret, 6),
        "annual_excess_return": round(ann_exc, 6),
        "sharpe": round(sharpe_rf, 4),
        "sharpe_raw_rf0": round(sharpe_rf0, 4),
        "max_drawdown": round(max_dd, 6),
        "excess_max_drawdown": round(exc_max_dd, 6),
        "information_ratio": round(ir, 4),
    }


def _compute_fifo_trade_stats(trades_df: pl.DataFrame) -> dict[str, Any]:
    """Match BUY/SELL executions per instrument via FIFO to compute closed-trade win rate & P/L ratio."""
    empty_res: dict[str, Any] = {
        "closed_trades": 0,
        "win_trades": 0,
        "loss_trades": 0,
        "trade_win_rate": None,
        "profit_loss_ratio": None,
        "avg_win_pct": None,
        "avg_loss_pct": None,
        "avg_holding_days": None,
    }
    if trades_df.is_empty():
        return empty_res
    required = {"trade_day", "instrument_id", "side", "filled_qty", "fill_price"}
    if not required.issubset(set(trades_df.columns)):
        return empty_res

    from collections import deque
    from datetime import date as _date

    def _parse_d(s: str) -> _date | None:
        try:
            parts = str(s)[:10].split("-")
            return _date(int(parts[0]), int(parts[1]), int(parts[2]))
        except (ValueError, IndexError) as exc:
            logger.warning("[quant_studio.backtest_vectorized] invalid trade_day %r in FIFO stats: %s", s, exc)
            return None

    has_comm = "commission" in trades_df.columns
    has_stamp = "stamp_duty" in trades_df.columns
    has_xfer = "transfer_fee" in trades_df.columns

    # Per-instrument FIFO buy lots: [qty, unit_cost, buy_date_obj]
    lots: dict[str, deque[list[Any]]] = {}
    closed_returns: list[float] = []
    holding_days_list: list[float] = []

    for rec in trades_df.sort("trade_day").to_dicts():
        inst = str(rec["instrument_id"])
        side = str(rec["side"]).upper()
        qty = float(rec["filled_qty"] or 0.0)
        px = float(rec["fill_price"] or 0.0)
        if qty <= 1e-9 or px <= 1e-9:
            continue
        fees = (
            (float(rec["commission"] or 0.0) if has_comm else 0.0)
            + (float(rec["stamp_duty"] or 0.0) if has_stamp else 0.0)
            + (float(rec["transfer_fee"] or 0.0) if has_xfer else 0.0)
        )
        td_obj = _parse_d(str(rec["trade_day"]))

        if side == "BUY":
            unit_cost = px + (fees / qty)
            lots.setdefault(inst, deque()).append([qty, unit_cost, td_obj])
        elif side == "SELL":
            unit_proceeds = px - (fees / qty)
            q = lots.get(inst)
            if not q:
                continue
            rem = qty
            while rem > 1e-9 and q:
                lot = q[0]
                matched = min(rem, lot[0])
                buy_cost = float(lot[1])
                if buy_cost > 1e-9:
                    ret_pct = (unit_proceeds - buy_cost) / buy_cost
                    closed_returns.append(ret_pct)
                    if td_obj is not None and lot[2] is not None:
                        holding_days_list.append(float(max(1, (td_obj - lot[2]).days)))
                lot[0] -= matched
                rem -= matched
                if lot[0] <= 1e-9:
                    q.popleft()

    if not closed_returns:
        return empty_res

    wins = [r for r in closed_returns if r > 0.0]
    losses = [r for r in closed_returns if r < 0.0]
    win_rate = len(wins) / len(closed_returns)
    avg_win = float(np.mean(wins)) if wins else None
    avg_loss = float(np.mean(losses)) if losses else None
    pl_ratio = (
        round(avg_win / abs(avg_loss), 4)
        if (avg_win is not None and avg_loss is not None and abs(avg_loss) > 1e-12)
        else None
    )
    avg_hold = round(float(np.mean(holding_days_list)), 2) if holding_days_list else None

    return {
        "closed_trades": len(closed_returns),
        "win_trades": len(wins),
        "loss_trades": len(losses),
        "trade_win_rate": round(win_rate, 4),
        "profit_loss_ratio": pl_ratio,
        "avg_win_pct": round(avg_win, 6) if avg_win is not None else None,
        "avg_loss_pct": round(avg_loss, 6) if avg_loss is not None else None,
        "avg_holding_days": avg_hold,
    }


def _compute_blocked_breakdown(blocked_df: pl.DataFrame, total_trades: int) -> dict[str, Any]:
    """Split blocked orders into market-liquidity episodes vs sizing/cash-tail blocks.

    Consecutive daily retries of the same pending sell order (e.g. a delisted or
    long-suspended stock retried every trading day) are collapsed into a single
    liquidity-block episode for ``market_blocked_count`` / ``market_blocked_rate``
    while preserving raw row counts in ``raw_market_blocked_count`` and ``by_reason``.
    """
    if blocked_df.is_empty() or "block_reason" not in blocked_df.columns:
        return {
            "market_blocked_count": 0,
            "raw_market_blocked_count": 0,
            "deduplicated_retry_rows": 0,
            "dedup_applied": True,
            "market_blocked_rate": 0.0,
            "sizing_blocked_count": 0,
            "total_blocked_count": 0,
            "total_blocked_rate": 0.0,
            "by_reason": {},
        }

    from datetime import date as _date

    _DEFERRED_RETRY_REASONS = {"suspended", "limit_down", "one_word_limit", "t_plus_1"}

    def _parse_td(val: Any) -> _date | None:
        try:
            parts = str(val)[:10].split("-")
            return _date(int(parts[0]), int(parts[1]), int(parts[2]))
        except (ValueError, IndexError):
            return None

    by_reason: dict[str, int] = {}
    raw_market_cnt = 0
    sizing_cnt = 0
    for row in blocked_df.group_by("block_reason").len().to_dicts():
        reason = str(row["block_reason"] or "unknown")
        cnt = int(row["len"])
        by_reason[reason] = cnt
        r_low = reason.lower()
        if r_low in _SIZING_BLOCK_REASONS or "cash" in r_low or "lot" in r_low:
            sizing_cnt += cnt
        else:
            raw_market_cnt += cnt

    # Event-level deduplication for consecutive deferred-sell retries
    has_day_inst = "trade_day" in blocked_df.columns and "instrument_id" in blocked_df.columns
    has_side = "side" in blocked_df.columns
    if has_day_inst and raw_market_cnt > 0:
        cols = ["trade_day", "instrument_id", "block_reason"] + (["side"] if has_side else [])
        last_seen_day: dict[tuple[str, str, str], _date | None] = {}
        market_events = 0
        for rec in blocked_df.select(cols).sort(["instrument_id", "block_reason", "trade_day"]).to_dicts():
            r_raw = str(rec.get("block_reason") or "unknown")
            r_low = r_raw.lower()
            if r_low in _SIZING_BLOCK_REASONS or "cash" in r_low or "lot" in r_low:
                continue
            inst = str(rec.get("instrument_id") or "")
            side_low = str(rec.get("side") or "").lower() if has_side else ""
            td_obj = _parse_td(rec.get("trade_day"))
            if r_low in _DEFERRED_RETRY_REASONS and side_low in {"sell", ""}:
                key = (inst, side_low, r_low)
                prev_day = last_seen_day.get(key)
                if prev_day is not None and td_obj is not None and 0 <= (td_obj - prev_day).days <= 16:
                    # Same pending deferred-sell episode continuing across consecutive trading days
                    last_seen_day[key] = td_obj
                    continue
                last_seen_day[key] = td_obj
                market_events += 1
            else:
                market_events += 1
        market_cnt = market_events
    else:
        market_cnt = raw_market_cnt

    dedup_rows = max(0, raw_market_cnt - market_cnt)
    total_blk = raw_market_cnt + sizing_cnt
    mkt_denom = max(1, total_trades + market_cnt)
    tot_denom = max(1, total_trades + total_blk)
    return {
        "market_blocked_count": market_cnt,
        "raw_market_blocked_count": raw_market_cnt,
        "deduplicated_retry_rows": dedup_rows,
        "dedup_applied": True,
        "market_blocked_rate": round(market_cnt / mkt_denom, 6),
        "sizing_blocked_count": sizing_cnt,
        "total_blocked_count": total_blk,
        "total_blocked_rate": round(total_blk / tot_denom, 6),
        "by_reason": dict(sorted(by_reason.items(), key=lambda kv: (-kv[1], kv[0]))),
    }


def _compute_regime_breakdown(
    equity_df: pl.DataFrame,
    regime_df: pl.DataFrame | None,
) -> list[dict[str, Any]]:
    """Slice backtest returns across 5-tier market environment thermometer regimes."""
    if regime_df is None or regime_df.is_empty() or equity_df.is_empty():
        return []
    if "trade_day" not in regime_df.columns or "regime_label" not in regime_df.columns:
        return []

    joined = equity_df.select(["trade_day", "daily_return", "benchmark_return"]).join(
        regime_df.select(["trade_day", "regime_label"]),
        on="trade_day",
        how="inner",
    )
    if joined.is_empty():
        return []

    total_n = joined.height
    order_hint = ["过热", "偏强", "震荡", "偏弱", "冰点"]
    grouped: dict[str, dict[str, Any]] = {}
    for label, sub in joined.group_by("regime_label"):
        lbl = str(label[0] if isinstance(label, tuple) else label)
        n = sub.height
        if n == 0:
            continue
        r = sub["daily_return"].to_numpy().astype(np.float64)
        b = sub["benchmark_return"].to_numpy().astype(np.float64)
        r = r[np.isfinite(r)]
        b = b[np.isfinite(b)]
        if len(r) == 0:
            continue
        exc = r - b if len(b) == len(r) else r
        strat_ann = float(np.mean(r) * 252.0)
        bench_ann = float(np.mean(b) * 252.0) if len(b) > 0 else 0.0
        exc_ann = strat_ann - bench_ann
        grouped[lbl] = {
            "regime_label": lbl,
            "trading_days": int(n),
            "share_pct": round(n / max(1, total_n), 4),
            "strategy_annual_return": round(strat_ann, 6),
            "benchmark_annual_return": round(bench_ann, 6),
            "excess_annual_return": round(exc_ann, 6),
            "daily_win_rate": round(float(np.mean(r > 0)), 4),
            "excess_win_rate": round(float(np.mean(exc > 0)), 4),
        }

    ordered_keys = [k for k in order_hint if k in grouped] + [k for k in sorted(grouped) if k not in order_hint]
    return [grouped[k] for k in ordered_keys]


def compute_backtest_kpis(
    equity_df: pl.DataFrame,
    trades_df: pl.DataFrame,
    blocked_df: pl.DataFrame,
    *,
    initial_capital: float,
    risk_free_rate: float = 0.02,
    strategy_profile: str = "auto",
    oos_split_date: str | None = None,
    regime_df: pl.DataFrame | None = None,
    data_sanity_audit: dict[str, Any] | None = None,
    cash_parking_yuan: float = 0.0,
) -> dict[str, Any]:
    """Compute standardized institutional backtest performance, rigor & risk metrics."""
    audit_clean = {
        "corrupt_dividends_blocked": int((data_sanity_audit or {}).get("corrupt_dividends_blocked", 0)),
        "extreme_ret_days_flagged": int((data_sanity_audit or {}).get("extreme_ret_days_flagged", 0)),
        "universe_exit_bars_backfilled": int((data_sanity_audit or {}).get("universe_exit_bars_backfilled", 0)),
    }
    n = equity_df.height
    if n == 0:
        return {
            "trading_days": 0,
            "sample_adequacy": classify_sample_adequacy(0),
            "strategy_profile": strategy_profile,
            "risk_free_rate": round(float(risk_free_rate), 6),
            "total_return": 0.0,
            "annual_return": 0.0,
            "benchmark_return": 0.0,
            "excess_return": 0.0,
            "annual_excess_return": 0.0,
            "volatility_annual": 0.0,
            "sharpe_annual": 0.0,
            "sharpe_raw_rf0": 0.0,
            "sortino_annual": 0.0,
            "calmar_ratio": 0.0,
            "max_drawdown": 0.0,
            "max_drawdown_days": 0,
            "max_underwater_days": 0,
            "excess_max_drawdown": 0.0,
            "information_ratio": 0.0,
            "tracking_error": 0.0,
            "win_rate_daily": 0.0,
            "mean_daily_turnover": 0.0,
            "annual_turnover": 0.0,
            "total_trades": 0,
            "blocked_order_count": 0,
            "total_commission": 0.0,
            "total_stamp_duty": 0.0,
            "total_slippage_cost": 0.0,
            "returns_skew": 0.0,
            "returns_kurtosis": 3.0,
            "yearly_breakdown": [],
            "yearly_excess_win_rate": None,
            "top_year_profit_share": None,
            "trade_stats": _compute_fifo_trade_stats(trades_df),
            "period_decay": {"recent_1y": None, "recent_3y": None, "full": None},
            "blocked_breakdown": _compute_blocked_breakdown(blocked_df, 0),
            "cost_drag": {
                "total_cost_yuan": 0.0,
                "total_cost_pct_of_capital": 0.0,
                "commission_pct": 0.0,
                "stamp_duty_pct": 0.0,
                "slippage_pct": 0.0,
                "avg_cash_ratio": None,
            },
            "is_oos_split": None,
            "regime_breakdown": [],
            "data_sanity_audit": audit_clean,
        }

    nav = equity_df["nav"].to_numpy().astype(np.float64)
    bench_nav = equity_df["benchmark_nav"].to_numpy().astype(np.float64)
    daily_ret = equity_df["daily_return"].to_numpy().astype(np.float64)
    bench_ret = equity_df["benchmark_return"].to_numpy().astype(np.float64)
    trade_days_list = [str(d) for d in equity_df["trade_day"].to_list()]
    turnover = (
        equity_df["turnover"].to_numpy().astype(np.float64)
        if "turnover" in equity_df.columns
        else np.zeros(n, dtype=np.float64)
    )

    total_return = float(nav[-1] / max(1e-12, nav[0]) - 1.0) if n >= 1 else 0.0
    bench_total_return = float(bench_nav[-1] / max(1e-12, bench_nav[0]) - 1.0) if n >= 1 else 0.0
    excess_total_return = total_return - bench_total_return

    years = max(n / 252.0, 1.0 / 252.0)
    annual_return = float((1.0 + total_return) ** (1.0 / years) - 1.0) if (1.0 + total_return) > 0 else -1.0
    bench_ann = (
        float((1.0 + bench_total_return) ** (1.0 / years) - 1.0) if (1.0 + bench_total_return) > 0 else -1.0
    )
    annual_excess = annual_return - bench_ann

    fin_ret = daily_ret[np.isfinite(daily_ret)]
    vol_ann = float(np.std(fin_ret, ddof=1) * math.sqrt(252.0)) if len(fin_ret) >= 2 else 0.0
    rf_daily = float(risk_free_rate) / 252.0
    if len(fin_ret) >= 2 and float(np.std(fin_ret, ddof=1)) > 1e-12:
        std_r = float(np.std(fin_ret, ddof=1))
        sharpe_raw_rf0 = float((np.mean(fin_ret) / std_r) * math.sqrt(252.0))
        sharpe = float(((np.mean(fin_ret) - rf_daily) / std_r) * math.sqrt(252.0))
    else:
        sharpe_raw_rf0 = 0.0
        sharpe = 0.0

    neg_ret = fin_ret[fin_ret < 0]
    down_std = float(np.std(neg_ret, ddof=1) * math.sqrt(252.0)) if len(neg_ret) >= 2 else 0.0
    sortino = float((annual_return - float(risk_free_rate)) / down_std) if down_std > 1e-12 else 0.0

    # Max drawdown & underwater duration
    peaks = np.maximum.accumulate(nav)
    dd = np.where(peaks > 0, (nav / peaks) - 1.0, 0.0)
    max_dd = float(np.min(dd)) if len(dd) > 0 else 0.0
    dd_days = 0
    cur_dd_days = 0
    for v in dd:
        if v < -1e-9:
            cur_dd_days += 1
            dd_days = max(dd_days, cur_dd_days)
        else:
            cur_dd_days = 0
    calmar = float(annual_return / abs(max_dd)) if abs(max_dd) > 1e-9 else 0.0

    # Excess (relative wealth) max drawdown
    rel_wealth = np.where(bench_nav > 1e-12, nav / bench_nav, nav)
    rel_peaks = np.maximum.accumulate(rel_wealth)
    rel_dd = np.where(rel_peaks > 0, (rel_wealth / rel_peaks) - 1.0, 0.0)
    excess_max_dd = float(np.min(rel_dd)) if len(rel_dd) > 0 else 0.0

    # Tracking error & Information Ratio
    active_ret = daily_ret - bench_ret
    fin_act = active_ret[np.isfinite(active_ret)]
    te = float(np.std(fin_act, ddof=1) * math.sqrt(252.0)) if len(fin_act) >= 2 else 0.0
    ir = float((np.mean(fin_act) / np.std(fin_act, ddof=1)) * math.sqrt(252.0)) if len(fin_act) >= 2 and np.std(fin_act, ddof=1) > 1e-12 else 0.0

    win_rate = float(np.mean(fin_ret > 0)) if len(fin_ret) > 0 else 0.0
    mean_to = float(np.mean(turnover[np.isfinite(turnover)])) if len(turnover) > 0 else 0.0

    skew = float(stats.skew(fin_ret)) if len(fin_ret) >= 3 and np.std(fin_ret) > 1e-12 else 0.0
    kurt = float(stats.kurtosis(fin_ret, fisher=False)) if len(fin_ret) >= 4 and np.std(fin_ret) > 1e-12 else 3.0

    tot_comm = float(trades_df["commission"].sum()) if (not trades_df.is_empty() and "commission" in trades_df.columns) else 0.0
    tot_stamp = float(trades_df["stamp_duty"].sum()) if (not trades_df.is_empty() and "stamp_duty" in trades_df.columns) else 0.0
    tot_slip = float(trades_df["slippage_cost"].sum()) if (not trades_df.is_empty() and "slippage_cost" in trades_df.columns) else 0.0
    tot_cost = tot_comm + tot_stamp + tot_slip
    cap_base = max(float(initial_capital), 1.0)

    avg_cash_ratio: float | None = None
    if "cash" in equity_df.columns and "equity" in equity_df.columns:
        eq_arr = equity_df["equity"].to_numpy().astype(np.float64)
        cs_arr = equity_df["cash"].to_numpy().astype(np.float64)
        valid_eq = eq_arr > 1e-6
        if np.any(valid_eq):
            avg_cash_ratio = round(float(np.mean(cs_arr[valid_eq] / eq_arr[valid_eq])), 4)
    elif "gross_exposure" in equity_df.columns:
        ge_arr = equity_df["gross_exposure"].to_numpy().astype(np.float64)
        fin_ge = ge_arr[np.isfinite(ge_arr)]
        if len(fin_ge) > 0:
            avg_cash_ratio = round(float(np.clip(1.0 - np.mean(fin_ge), 0.0, 1.0)), 4)

    # Calendar-year breakdown
    year_indices: dict[str, list[int]] = {}
    for idx, td in enumerate(trade_days_list):
        yr = td[:4]
        year_indices.setdefault(yr, []).append(idx)

    yearly_breakdown: list[dict[str, Any]] = []
    for yr in sorted(year_indices.keys()):
        idxs = year_indices[yr]
        sm = _compute_slice_metrics(
            daily_ret[idxs],
            bench_ret[idxs],
            nav[idxs],
            bench_nav[idxs],
            risk_free_rate=risk_free_rate,
        )
        yearly_breakdown.append(
            {
                "year": yr,
                "trading_days": sm["trading_days"],
                "strategy_return": sm["strategy_return"],
                "benchmark_return": sm["benchmark_return"],
                "excess_return": sm["excess_return"],
                "sharpe": sm["sharpe"],
                "max_drawdown": sm["max_drawdown"],
                "excess_max_drawdown": sm["excess_max_drawdown"],
            }
        )

    yearly_excess_win_rate: float | None = (
        round(sum(1 for y in yearly_breakdown if y["excess_return"] > 0.0) / len(yearly_breakdown), 4)
        if yearly_breakdown
        else None
    )
    pos_year_rets = [y["strategy_return"] for y in yearly_breakdown if y["strategy_return"] > 0.0]
    if total_return > 0.0 and pos_year_rets:
        pos_sum = sum(pos_year_rets)
        top_year_profit_share: float | None = round(max(pos_year_rets) / pos_sum, 4) if pos_sum > 1e-12 else None
    else:
        top_year_profit_share = None

    # Recent 1Y / 3Y / Full decay
    full_slice = _compute_slice_metrics(daily_ret, bench_ret, nav, bench_nav, risk_free_rate=risk_free_rate)
    recent_1y = (
        _compute_slice_metrics(daily_ret[-252:], bench_ret[-252:], nav[-252:], bench_nav[-252:], risk_free_rate=risk_free_rate)
        if n >= 60
        else None
    )
    recent_3y = (
        _compute_slice_metrics(daily_ret[-756:], bench_ret[-756:], nav[-756:], bench_nav[-756:], risk_free_rate=risk_free_rate)
        if n >= 260
        else None
    )

    # Optional IS vs OOS split
    is_oos_split: dict[str, Any] | None = None
    if oos_split_date:
        split_str = str(oos_split_date).strip()[:10]
        is_idx = [i for i, td in enumerate(trade_days_list) if td < split_str]
        oos_idx = [i for i, td in enumerate(trade_days_list) if td >= split_str]
        if len(is_idx) >= 2 and len(oos_idx) >= 2:
            is_m = _compute_slice_metrics(
                daily_ret[is_idx], bench_ret[is_idx], nav[is_idx], bench_nav[is_idx], risk_free_rate=risk_free_rate
            )
            oos_m = _compute_slice_metrics(
                daily_ret[oos_idx], bench_ret[oos_idx], nav[oos_idx], bench_nav[oos_idx], risk_free_rate=risk_free_rate
            )
            decay_ratio = (
                round(oos_m["sharpe"] / is_m["sharpe"], 4)
                if is_m["sharpe"] > 0.05
                else None
            )
            is_oos_split = {
                "split_date": split_str,
                "is_days": len(is_idx),
                "oos_days": len(oos_idx),
                "is_kpis": is_m,
                "oos_kpis": oos_m,
                "oos_sharpe_decay_ratio": decay_ratio,
            }

    trade_stats = _compute_fifo_trade_stats(trades_df)
    blocked_breakdown = _compute_blocked_breakdown(blocked_df, int(trades_df.height))
    regime_breakdown = _compute_regime_breakdown(equity_df, regime_df)

    kpis_out: dict[str, Any] = {
        "trading_days": n,
        "initial_capital": round(float(initial_capital), 2),
        "final_equity": round(float(equity_df["equity"][-1]), 2),
        "sample_adequacy": classify_sample_adequacy(n),
        "strategy_profile": strategy_profile,
        "risk_free_rate": round(float(risk_free_rate), 6),
        "total_return": round(total_return, 6),
        "annual_return": round(annual_return, 6),
        "benchmark_return": round(bench_total_return, 6),
        "excess_return": round(excess_total_return, 6),
        "annual_excess_return": round(annual_excess, 6),
        "volatility_annual": round(vol_ann, 6),
        "sharpe_annual": round(sharpe, 4),
        "sharpe_raw_rf0": round(sharpe_raw_rf0, 4),
        "sortino_annual": round(sortino, 4),
        "calmar_ratio": round(calmar, 4),
        "max_drawdown": round(max_dd, 6),
        "max_drawdown_days": dd_days,
        "max_underwater_days": dd_days,
        "excess_max_drawdown": round(excess_max_dd, 6),
        "information_ratio": round(ir, 4),
        "tracking_error": round(te, 6),
        "win_rate_daily": round(win_rate, 4),
        "mean_daily_turnover": round(mean_to, 6),
        "annual_turnover": round(mean_to * 252.0, 4),
        "total_trades": int(trades_df.height),
        "blocked_order_count": int(blocked_df.height),
        "total_commission": round(tot_comm, 2),
        "total_stamp_duty": round(tot_stamp, 2),
        "total_slippage_cost": round(tot_slip, 2),
        "returns_skew": round(skew, 4),
        "returns_kurtosis": round(kurt, 4),
        "yearly_breakdown": yearly_breakdown,
        "yearly_excess_win_rate": yearly_excess_win_rate,
        "top_year_profit_share": top_year_profit_share,
        "trade_stats": trade_stats,
        "period_decay": {
            "recent_1y": recent_1y,
            "recent_3y": recent_3y,
            "full": full_slice,
        },
        "blocked_breakdown": blocked_breakdown,
        "cost_drag": {
            "total_cost_yuan": round(tot_cost, 2),
            "total_cost_pct_of_capital": round(tot_cost / cap_base, 6),
            "commission_pct": round(tot_comm / cap_base, 6),
            "stamp_duty_pct": round(tot_stamp / cap_base, 6),
            "slippage_pct": round(tot_slip / cap_base, 6),
            "avg_cash_ratio": avg_cash_ratio,
            "cash_parking_yuan": round(float(cash_parking_yuan), 2),
            "cash_parking_return_contrib": round(float(cash_parking_yuan) / cap_base, 6),
        },
        "is_oos_split": is_oos_split,
        "regime_breakdown": regime_breakdown,
        "data_sanity_audit": audit_clean,
    }

    # Package AE2: incremental read-only 0-LLM adaptive evaluation blocks
    try:
        from app.quant_studio.adaptive_eval import (
            build_scenario_portrait,
            compute_benchmark_comparison,
            compute_era_slices,
            compute_historical_regime_scores,
        )

        bc = compute_benchmark_comparison(equity_df, risk_free_rate=risk_free_rate)
        hrs = compute_historical_regime_scores(equity_df, risk_free_rate=risk_free_rate)
        es = compute_era_slices(
            equity_df,
            risk_free_rate=risk_free_rate,
            historical_regime_scores=hrs,
            yearly_breakdown=yearly_breakdown,
        )
        sp = build_scenario_portrait(
            historical_regime_scores=hrs,
            regime_breakdown=regime_breakdown,
            era_slices=es,
            benchmark_comparison=bc,
            kpis=kpis_out,
        )
        kpis_out["benchmark_comparison"] = bc
        kpis_out["historical_regime_scores"] = hrs
        kpis_out["era_slices"] = es
        kpis_out["scenario_portrait"] = sp
    except Exception as exc:
        logger.warning("[quant_studio.backtest_vectorized] adaptive evaluation enrichment failed: %s", exc)
        dw = list(kpis_out.get("degraded_warnings") or [])
        dw.append(f"自适应评价块计算降级（{exc}）")
        kpis_out["degraded_warnings"] = dw

    return kpis_out


def persist_backtest_run_artifacts(
    *,
    run_id: str,
    config: BacktestRunConfig,
    strategy_version: str,
    universe_id: str,
    equity_df: pl.DataFrame,
    positions_df: pl.DataFrame,
    trades_df: pl.DataFrame,
    blocked_df: pl.DataFrame,
    kpis: dict[str, Any],
    quant_config: QuantStudioConfig | None = None,
    write_db: bool = True,
) -> Path:
    """Write 4 Parquet tables under ``quant_lake/runs/<run_id>/`` and record metadata in SQLite."""
    qcfg = quant_config or get_quant_config()
    run_dir = qcfg.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    equity_df.write_parquet(run_dir / "equity.parquet")
    positions_df.write_parquet(run_dir / "positions.parquet")
    trades_df.write_parquet(run_dir / "trades.parquet")
    blocked_df.write_parquet(run_dir / "blocked_orders.parquet")

    rel_dir = f"runs/{run_id}"
    if write_db:
        now = utc_now_iso()
        s_date = str(equity_df["trade_day"][0]) if equity_df.height > 0 else (config.start_date or "")
        e_date = str(equity_df["trade_day"][-1]) if equity_df.height > 0 else (config.end_date or "")
        adequacy = str((kpis.get("sample_adequacy") or {}).get("level") or "short_sample_prototype")
        conn = get_conn()
        try:
            conn.execute(
                """
                INSERT OR REPLACE INTO quant_backtest_run_v1 (
                    run_id, strategy_id, strategy_version, engine_type,
                    universe_id, benchmark_code, start_date, end_date,
                    trading_days, sample_adequacy, status, kpi_json,
                    lake_run_rel_dir, error_message, created_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'succeeded', ?, ?, NULL, ?, ?)
                """,
                (
                    run_id,
                    config.strategy_id,
                    strategy_version,
                    config.engine_type,
                    universe_id,
                    config.benchmark_code,
                    s_date,
                    e_date,
                    int(kpis.get("trading_days") or 0),
                    adequacy,
                    json.dumps(kpis, ensure_ascii=False),
                    rel_dir,
                    now,
                    now,
                ),
            )
            trial_audit = record_backtest_trial(
                strategy_family_id=config.strategy_id,
                run_id=run_id,
                trial_kind="backtest",
                params=config.model_dump(),
                sharpe_annual=float(kpis.get("sharpe_annual") or 0.0),
                returns_skew=float(kpis.get("returns_skew") or 0.0),
                returns_kurtosis=float(kpis.get("returns_kurtosis") or 3.0),
                trading_days=int(kpis.get("trading_days") or 0),
                meta={"engine_type": config.engine_type, "strategy_version": strategy_version},
                conn=conn,
            )
            kpis["trial_audit"] = trial_audit
            conn.execute(
                "UPDATE quant_backtest_run_v1 SET kpi_json = ? WHERE run_id = ?",
                (json.dumps(kpis, ensure_ascii=False), run_id),
            )
            record_lineage_edge(
                upstream_kind="strategy",
                upstream_id=config.strategy_id,
                upstream_version=strategy_version,
                downstream_kind="backtest_run",
                downstream_id=run_id,
                downstream_version=config.engine_type,
                relation_type="backtested_as",
                meta={"benchmark_code": config.benchmark_code, "universe_id": universe_id},
                conn=conn,
            )
            conn.commit()
        finally:
            conn.close()
    return run_dir


def run_vectorized_backtest(
    config: BacktestRunConfig,
    *,
    strategy: DeclarativeStrategy | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
    panel: pl.DataFrame | None = None,
    factor_frames: Mapping[str, pl.DataFrame] | None = None,
    intents: Sequence[TargetIntent] | None = None,
    benchmark_returns: Mapping[str, float] | None = None,
    persist: bool = True,
    write_db: bool = True,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Fast NumPy/Polars vectorized backtest engine with strict 1-day signal lag."""
    qcfg = quant_config or get_quant_config()
    prov = provider or QdcDuckDbPanelProvider(qcfg)
    strat = strategy
    if strat is None and intents is None:
        strat = load_declarative_strategy(config.strategy_id, version=config.strategy_version)

    strat_ver = strat.version if strat is not None else (config.strategy_version or "v1")
    universe_id = config.universe_id or (strat.config.universe_id if strat is not None else "ALL_A")

    if panel is None:
        panel = prov.get_panel(
            start_date=config.start_date,
            end_date=config.end_date,
            universe=universe_id,
            columns=[
                "trade_day",
                "instrument_id",
                "close",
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
            ],
        )

    if panel.is_empty():
        raise ValueError("Empty PIT panel for vectorized backtest")

    if intents is None:
        assert strat is not None
        intents, _ = strat.generate_all_intents(
            prov,
            panel=panel,
            start_date=config.start_date,
            end_date=config.end_date,
            factor_frames=factor_frames,
        )

    trade_days = sorted(panel["trade_day"].unique().to_list())
    bench_map = (
        dict(benchmark_returns)
        if benchmark_returns is not None
        else load_benchmark_returns(config.benchmark_code, trade_days, config=qcfg)
    )

    # Optional PIT-safe future 30D unlock risk clearance filter (Package E2)
    if config.exclude_unlock_30d_ratio_gt is not None and intents:
        from app.stock_research.chip_and_inst import filter_intents_by_pit_unlock

        intents, _unlock_audit = filter_intents_by_pit_unlock(
            intents,
            exclude_unlock_30d_ratio_gt=config.exclude_unlock_30d_ratio_gt,
            qdc_root=qcfg.qdc_root,
        )

    # Group intents by signal trade_day
    intents_by_day: dict[str, dict[str, float]] = {}
    for it in intents:
        d = intents_by_day.setdefault(it.trade_day, {})
        d[it.instrument_id] = float(it.target_weight or 0.0)

    # Build fast (trade_day -> {inst: ret_1d}) lookup for held instruments only
    held_insts = {it.instrument_id for it in intents}
    sub_panel = panel.filter(pl.col("instrument_id").is_in(list(held_insts))) if held_insts else panel.head(0)
    ret_lookup: dict[str, dict[str, float]] = {}
    px_lookup: dict[str, dict[str, float]] = {}
    if not sub_panel.is_empty():
        has_close = "close" in sub_panel.columns
        cols = ["trade_day", "instrument_id", "ret_1d"] + (["close"] if has_close else [])
        for row in sub_panel.select(cols).iter_rows():
            td = str(row[0])
            inst = str(row[1])
            r = float(row[2]) if row[2] is not None and math.isfinite(float(row[2])) else 0.0
            ret_lookup.setdefault(td, {})[inst] = r
            if has_close and row[3] is not None:
                px_lookup.setdefault(td, {})[inst] = float(row[3])

    # Cost model per unit of one-way trade
    buy_cost_rate = config.commission_rate + config.transfer_fee_rate + config.slippage_bps / 10000.0
    sell_cost_rate = (
        config.commission_rate
        + config.stamp_duty_rate
        + config.transfer_fee_rate
        + config.slippage_bps / 10000.0
    )

    equity = float(config.initial_capital)
    nav = 1.0
    bench_nav = 1.0
    peak_nav = 1.0

    # Strict 1-day lag: pending_weights from signal day t-1 take effect on day t
    active_weights: dict[str, float] = {}
    pending_weights: dict[str, float] | None = None

    eq_rows: list[dict[str, Any]] = []
    pos_rows: list[dict[str, Any]] = []
    trade_rows: list[dict[str, Any]] = []

    for td in trade_days:
        turnover = 0.0
        day_cost_rate = 0.0
        if pending_weights is not None:
            all_k = set(active_weights.keys()) | set(pending_weights.keys())
            buy_to = 0.0
            sell_to = 0.0
            for k in sorted(all_k):
                w0 = active_weights.get(k, 0.0)
                w1 = pending_weights.get(k, 0.0)
                dw = w1 - w0
                if abs(dw) > 1e-6:
                    amt = abs(dw) * equity
                    px = px_lookup.get(td, {}).get(k, 10.0)
                    if dw > 0:
                        buy_to += dw
                        trade_rows.append(
                            {
                                "trade_day": td,
                                "instrument_id": k,
                                "side": "buy",
                                "filled_qty": round(amt / max(px, 0.01), 2),
                                "fill_price": round(px, 4),
                                "gross_amount": round(amt, 2),
                                "commission": round(amt * config.commission_rate, 4),
                                "stamp_duty": 0.0,
                                "transfer_fee": round(amt * config.transfer_fee_rate, 4),
                                "slippage_cost": round(amt * (config.slippage_bps / 10000.0), 4),
                                "reason": "vectorized_rebalance",
                            }
                        )
                    else:
                        sell_to += abs(dw)
                        trade_rows.append(
                            {
                                "trade_day": td,
                                "instrument_id": k,
                                "side": "sell",
                                "filled_qty": round(amt / max(px, 0.01), 2),
                                "fill_price": round(px, 4),
                                "gross_amount": round(amt, 2),
                                "commission": round(amt * config.commission_rate, 4),
                                "stamp_duty": round(amt * config.stamp_duty_rate, 4),
                                "transfer_fee": round(amt * config.transfer_fee_rate, 4),
                                "slippage_cost": round(amt * (config.slippage_bps / 10000.0), 4),
                                "reason": "vectorized_rebalance",
                            }
                        )
            turnover = buy_to + sell_to
            day_cost_rate = buy_to * buy_cost_rate + sell_to * sell_cost_rate
            active_weights = {k: v for k, v in pending_weights.items() if v > 1e-8}
            pending_weights = None

        day_rets = ret_lookup.get(td, {})
        gross_ret = sum(w * day_rets.get(k, 0.0) for k, w in active_weights.items())
        net_ret = gross_ret - day_cost_rate
        b_ret = float(bench_map.get(td, 0.0))

        equity = equity * (1.0 + net_ret)
        nav = equity / float(config.initial_capital)
        bench_nav = bench_nav * (1.0 + b_ret)
        peak_nav = max(peak_nav, nav)
        dd = (nav / peak_nav) - 1.0 if peak_nav > 0 else 0.0
        gross_exp = sum(active_weights.values())

        eq_rows.append(
            {
                "trade_day": td,
                "equity": round(equity, 2),
                "cash": round(equity * max(0.0, 1.0 - gross_exp), 2),
                "nav": round(nav, 6),
                "benchmark_nav": round(bench_nav, 6),
                "excess_nav": round(nav / max(bench_nav, 1e-12), 6),
                "daily_return": round(net_ret, 6),
                "benchmark_return": round(b_ret, 6),
                "drawdown": round(dd, 6),
                "turnover": round(turnover, 6),
                "gross_exposure": round(gross_exp, 6),
                "holding_count": len(active_weights),
            }
        )

        for k, w in active_weights.items():
            px = px_lookup.get(td, {}).get(k, 0.0)
            mv = equity * w
            pos_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": k,
                    "shares": round(mv / max(px, 0.01), 2) if px > 0 else 0.0,
                    "market_value": round(mv, 2),
                    "weight": round(w, 6),
                }
            )

        # Queue today's signal for next trading day execution (zero lookahead!)
        if td in intents_by_day:
            pending_weights = intents_by_day[td]

    equity_df = pl.DataFrame(eq_rows)
    positions_df = (
        pl.DataFrame(pos_rows)
        if pos_rows
        else pl.DataFrame(
            schema={
                "trade_day": pl.Utf8,
                "instrument_id": pl.Utf8,
                "shares": pl.Float64,
                "market_value": pl.Float64,
                "weight": pl.Float64,
            }
        )
    )
    trades_df = (
        pl.DataFrame(trade_rows)
        if trade_rows
        else pl.DataFrame(
            schema={
                "trade_day": pl.Utf8,
                "instrument_id": pl.Utf8,
                "side": pl.Utf8,
                "filled_qty": pl.Float64,
                "fill_price": pl.Float64,
                "gross_amount": pl.Float64,
                "commission": pl.Float64,
                "stamp_duty": pl.Float64,
                "transfer_fee": pl.Float64,
                "slippage_cost": pl.Float64,
                "reason": pl.Utf8,
            }
        )
    )
    blocked_df = pl.DataFrame(
        schema={
            "trade_day": pl.Utf8,
            "instrument_id": pl.Utf8,
            "side": pl.Utf8,
            "requested_qty": pl.Float64,
            "filled_qty": pl.Float64,
            "block_reason": pl.Utf8,
            "detail": pl.Utf8,
        }
    )

    degraded_warnings: list[str] = []
    extreme_ret_days_flagged = 0
    if not sub_panel.is_empty() and "ret_1d" in sub_panel.columns:
        try:
            extreme_ret_days_flagged = int(
                sub_panel.filter(
                    pl.col("ret_1d").is_not_null()
                    & pl.col("ret_1d").is_finite()
                    & (pl.col("ret_1d").abs() > 0.35)
                ).height
            )
        except Exception as exc:
            logger.warning("[quant_studio.backtest_vectorized] extreme_ret_days scan degraded: %s", exc)
            degraded_warnings.append(f"异常日收益统计降级（{exc}）")
            extreme_ret_days_flagged = 0

    regime_df: pl.DataFrame | None = None
    if trade_days:
        try:
            regime_df = prov.get_market_regime_series(start_date=trade_days[0], end_date=trade_days[-1])
        except Exception as exc:
            logger.warning(
                "[quant_studio.backtest_vectorized] failed to load market regime series (%s..%s): %s",
                trade_days[0],
                trade_days[-1],
                exc,
            )
            degraded_warnings.append(f"市场温度计五档序列读取降级，本次未生成微观市场环境切片（{exc}）")
            regime_df = None

    kpis = compute_backtest_kpis(
        equity_df,
        trades_df,
        blocked_df,
        initial_capital=config.initial_capital,
        risk_free_rate=config.risk_free_rate,
        strategy_profile=config.strategy_profile,
        oos_split_date=config.oos_split_date,
        regime_df=regime_df,
        data_sanity_audit={
            "corrupt_dividends_blocked": 0,
            "extreme_ret_days_flagged": extreme_ret_days_flagged,
            "universe_exit_bars_backfilled": 0,
        },
    )
    if degraded_warnings:
        prev_dw = list(kpis.get("degraded_warnings") or [])
        for w in degraded_warnings:
            if w not in prev_dw:
                prev_dw.append(w)
        kpis["degraded_warnings"] = prev_dw
    run_id = f"bt_vec_{uuid.uuid4().hex[:12]}"
    if persist:
        persist_backtest_run_artifacts(
            run_id=run_id,
            config=config.model_copy(update={"engine_type": "vectorized"}),
            strategy_version=strat_ver,
            universe_id=universe_id,
            equity_df=equity_df,
            positions_df=positions_df,
            trades_df=trades_df,
            blocked_df=blocked_df,
            kpis=kpis,
            quant_config=qcfg,
            write_db=write_db,
        )

    return {
        "run_id": run_id,
        "engine_type": "vectorized",
        "strategy_id": config.strategy_id,
        "strategy_version": strat_ver,
        "universe_id": universe_id,
        "benchmark_code": config.benchmark_code,
        "kpis": kpis,
        "degraded_warnings": list(kpis.get("degraded_warnings") or []),
        "equity_curve": equity_df.to_dicts(),
        "equity_df": equity_df,
        "positions_df": positions_df,
        "trades_df": trades_df,
        "blocked_df": blocked_df,
    }
