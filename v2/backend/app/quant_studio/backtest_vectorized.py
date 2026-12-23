"""Vectorized fast backtest engine + shared KPI/benchmark/persistence helpers (Package Q2B).

Zero-lookahead invariant:
Target weights emitted on trade day ``t`` are applied to earn returns on ``t -> t+1``
(strictly 1-day lag between signal close and realized return).
"""
from __future__ import annotations

import json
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
        except Exception:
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
            except Exception:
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


def compute_backtest_kpis(
    equity_df: pl.DataFrame,
    trades_df: pl.DataFrame,
    blocked_df: pl.DataFrame,
    *,
    initial_capital: float,
) -> dict[str, Any]:
    """Compute standardized backtest performance & risk metrics."""
    n = equity_df.height
    if n == 0:
        return {
            "trading_days": 0,
            "sample_adequacy": classify_sample_adequacy(0),
            "total_return": 0.0,
            "annual_return": 0.0,
            "benchmark_return": 0.0,
            "excess_return": 0.0,
            "annual_excess_return": 0.0,
            "volatility_annual": 0.0,
            "sharpe_annual": 0.0,
            "sortino_annual": 0.0,
            "calmar_ratio": 0.0,
            "max_drawdown": 0.0,
            "max_drawdown_days": 0,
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
        }

    nav = equity_df["nav"].to_numpy().astype(np.float64)
    bench_nav = equity_df["benchmark_nav"].to_numpy().astype(np.float64)
    daily_ret = equity_df["daily_return"].to_numpy().astype(np.float64)
    bench_ret = equity_df["benchmark_return"].to_numpy().astype(np.float64)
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
    sharpe = float((np.mean(fin_ret) / np.std(fin_ret, ddof=1)) * math.sqrt(252.0)) if len(fin_ret) >= 2 and np.std(fin_ret, ddof=1) > 1e-12 else 0.0

    neg_ret = fin_ret[fin_ret < 0]
    down_std = float(np.std(neg_ret, ddof=1) * math.sqrt(252.0)) if len(neg_ret) >= 2 else 0.0
    sortino = float(annual_return / down_std) if down_std > 1e-12 else 0.0

    # Max drawdown & duration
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

    return {
        "trading_days": n,
        "initial_capital": round(float(initial_capital), 2),
        "final_equity": round(float(equity_df["equity"][-1]), 2),
        "sample_adequacy": classify_sample_adequacy(n),
        "total_return": round(total_return, 6),
        "annual_return": round(annual_return, 6),
        "benchmark_return": round(bench_total_return, 6),
        "excess_return": round(excess_total_return, 6),
        "annual_excess_return": round(annual_excess, 6),
        "volatility_annual": round(vol_ann, 6),
        "sharpe_annual": round(sharpe, 4),
        "sortino_annual": round(sortino, 4),
        "calmar_ratio": round(calmar, 4),
        "max_drawdown": round(max_dd, 6),
        "max_drawdown_days": dd_days,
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
    }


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

    kpis = compute_backtest_kpis(
        equity_df,
        trades_df,
        blocked_df,
        initial_capital=config.initial_capital,
    )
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
        "equity_curve": equity_df.to_dicts(),
        "equity_df": equity_df,
        "positions_df": positions_df,
        "trades_df": trades_df,
        "blocked_df": blocked_df,
    }
