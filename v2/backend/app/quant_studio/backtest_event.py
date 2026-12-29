"""Event-driven daily A-share high-fidelity backtest engine (Package Q2B).

Daily simulation loop (zero lookahead):
1. Pre-market: unlock T+1 sellable shares & apply ``cn_dividend`` cash payouts / bonus shares.
2. Execution: execute queued target intents emitted at close of ``t-1`` (plus deferred sells from
   prior limit-down/suspension days) via ``AStockExecutionModel``.
3. Mark-to-market: value holdings at today's close (holding last price if suspended) and record
   daily equity, positions, fills, and blocked orders.
4. Persistence: write 4 Parquet artifacts under ``quant_lake/runs/<run_id>/`` and lightweight KPIs
   to ``quant_backtest_run_v1`` + lineage edge in ``quant_lineage_edge_v1``.
"""
from __future__ import annotations

import logging
import math
from typing import Any, Mapping, Sequence
import uuid

import duckdb
import polars as pl

from app.quant_studio.backtest_vectorized import (
    BacktestRunConfig,
    compute_backtest_kpis,
    load_benchmark_returns,
    persist_backtest_run_artifacts,
)
from app.quant_studio.config import QuantStudioConfig, get_quant_config, normalize_instrument_id
from app.quant_studio.contracts import ExecutionContext, TargetIntent
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.declarative_strategy import DeclarativeStrategy
from app.quant_studio.execution_astock import (
    AStockExecutionModel,
    CorporateAction,
    PortfolioLedger,
)
from app.quant_studio.strategy_registry import load_declarative_strategy

logger = logging.getLogger(__name__)


def load_corporate_actions(
    start_date: str,
    end_date: str,
    *,
    instruments: set[str] | None = None,
    config: QuantStudioConfig | None = None,
    audit_out: dict[str, int] | None = None,
) -> dict[str, dict[str, CorporateAction]]:
    """Read deduplicated ex-dividend corporate actions from read-only ``QDCData/cn_dividend``."""
    qcfg = config or get_quant_config()
    div_path = qcfg.qdc_root / "cn_dividend" / "full" / "all.parquet"
    if not div_path.is_file():
        return {}

    p_str = str(div_path).replace("\\", "/")
    con = duckdb.connect()
    try:
        desc_cols = {
            str(d[0]).lower()
            for d in (con.sql(f"SELECT * FROM read_parquet('{p_str}') LIMIT 0").description or [])
        }
        ypx_expr = "CAST(yield_price AS DOUBLE)" if "yield_price" in desc_cols else "NULL"
        dy_expr = "CAST(div_yield AS DOUBLE)" if "div_yield" in desc_cols else "NULL"
        rows = con.sql(
            f"""
            SELECT
                symbol,
                CAST(ex_date AS VARCHAR) AS ex_d,
                COALESCE(CAST(realized_cash_per_share AS DOUBLE), CAST(cash_per_share AS DOUBLE), CAST(cash AS DOUBLE) / 10.0, 0.0) AS cps,
                COALESCE(CAST(bonus_total AS DOUBLE), COALESCE(CAST(bonus_share AS DOUBLE), 0.0) + COALESCE(CAST(convert_share AS DOUBLE), 0.0), 0.0) / 10.0 AS bratio,
                CASE WHEN progress = '实施分配' OR is_realized = TRUE THEN 2 ELSE 1 END AS prio,
                {ypx_expr} AS ypx,
                {dy_expr} AS dy
            FROM read_parquet('{p_str}')
            WHERE ex_date IS NOT NULL
              AND CAST(ex_date AS VARCHAR) >= '{start_date}'
              AND CAST(ex_date AS VARCHAR) <= '{end_date}'
            """
        ).fetchall()
    except Exception as exc:
        logger.warning(
            "[quant_studio.backtest_event] failed to load corporate actions (%s..%s): %s",
            start_date,
            end_date,
            exc,
        )
        return {}
    finally:
        con.close()

    # Deduplicate per (ex_date, instrument_id) keeping highest priority (realized over announced)
    # and reject clearly corrupted upstream PDF rows (e.g. year 2025/2026 parsed as cash_per_share)
    best: dict[tuple[str, str], tuple[int, CorporateAction]] = {}
    for sym, ex_d, cps, bratio, prio, ypx, dy in rows:
        inst = normalize_instrument_id(str(sym))
        if not inst:
            continue
        if instruments is not None and inst not in instruments:
            continue
        cps_f = float(cps) if cps is not None and math.isfinite(float(cps)) else 0.0
        br_f = float(bratio) if bratio is not None and math.isfinite(float(bratio)) else 0.0
        ypx_f = float(ypx) if ypx is not None and math.isfinite(float(ypx)) else 0.0
        dy_f = float(dy) if dy is not None and math.isfinite(float(dy)) else 0.0
        if (ypx_f > 0.0 and cps_f > ypx_f * 0.50) or (dy_f > 50.0):
            if cps_f > 0.0 and audit_out is not None:
                audit_out["corrupt_dividends_blocked"] = audit_out.get("corrupt_dividends_blocked", 0) + 1
            cps_f = 0.0
        if br_f > 5.0:
            br_f = 0.0
        if cps_f <= 0.0 and br_f <= 0.0:
            continue
        key = (str(ex_d), inst)
        prev = best.get(key)
        if prev is None or int(prio) >= prev[0]:
            best[key] = (
                int(prio),
                CorporateAction(
                    instrument_id=inst,
                    ex_date=str(ex_d),
                    cash_per_share=cps_f,
                    bonus_ratio_per_share=br_f,
                ),
            )

    by_day: dict[str, dict[str, CorporateAction]] = {}
    for (ex_d, inst), (_, act) in best.items():
        by_day.setdefault(ex_d, {})[inst] = act
    return by_day


def _load_etf_parking_returns_ro(
    symbol: str,
    trade_days: list[str],
    qcfg: QuantStudioConfig,
) -> dict[str, float]:
    """Strictly read-only ETF daily return loader from QDCData/cn_etf_1d/full/*.parquet."""
    if not symbol or not trade_days:
        return {}
    etf_dir = qcfg.qdc_root / "cn_etf_1d" / "full"
    if not etf_dir.is_dir():
        return {}
    code_clean = symbol.strip().upper()
    code_6 = code_clean.split(".")[0]
    candidates = sorted({code_clean, code_6, f"{code_6}.XSHG", f"{code_6}.XSHE"})
    glob_pat = str(etf_dir / "*.parquet").replace("\\", "/")
    con = duckdb.connect()
    try:
        ph = ",".join(f"'{c}'" for c in candidates)
        rows = con.sql(
            f"""
            SELECT strftime(to_timestamp(ts / 1000) + INTERVAL 8 HOURS, '%Y-%m-%d') AS td,
                   CAST(close AS DOUBLE) AS close
            FROM read_parquet('{glob_pat}')
            WHERE symbol IN ({ph})
            ORDER BY td ASC
            """
        ).fetchall()
        seen = {str(td): float(c) for td, c in rows if c is not None and float(c) > 0}
        closes = sorted(seen.items())
    except Exception as exc:
        logger.warning(
            "[quant_studio.backtest_event] failed to load ETF cash-parking returns for %s: %s",
            symbol,
            exc,
        )
        return {}
    finally:
        con.close()

    if len(closes) < 2:
        return {}
    ret_map: dict[str, float] = {}
    prev_c: float | None = None
    for td, c in closes:
        if prev_c is not None and prev_c > 0:
            ret_map[td] = (c / prev_c) - 1.0
        prev_c = c
    day_set = set(trade_days)
    return {td: ret_map.get(td, 0.0) for td in trade_days if td in day_set}


def run_event_backtest(
    config: BacktestRunConfig,
    *,
    strategy: DeclarativeStrategy | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
    panel: pl.DataFrame | None = None,
    factor_frames: Mapping[str, pl.DataFrame] | None = None,
    intents: Sequence[TargetIntent] | None = None,
    benchmark_returns: Mapping[str, float] | None = None,
    corporate_actions: Mapping[str, Mapping[str, CorporateAction]] | None = None,
    etf_parking_returns: Mapping[str, float] | None = None,
    persist: bool = True,
    write_db: bool = True,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Run high-fidelity A-share event-driven backtest with full ledger & blocked-order audit."""
    qcfg = quant_config or get_quant_config()
    prov = provider or QdcDuckDbPanelProvider(qcfg)
    strat = strategy
    if strat is None and intents is None:
        strat = load_declarative_strategy(config.strategy_id, version=config.strategy_version)

    strat_ver = strat.version if strat is not None else (config.strategy_version or "v1")
    universe_id = config.universe_id or (strat.config.universe_id if strat is not None else "ALL_A")

    _event_panel_cols = [
        "trade_day",
        "instrument_id",
        "open",
        "high",
        "low",
        "close",
        "hfq_close",
        "volume_shares",
        "amount_yuan",
        "ret_1d",
        "market_cap",
        "listed_days",
        "up_limit",
        "down_limit",
        "is_st",
        "is_suspended",
        "is_limit_up",
        "is_limit_down",
        "is_one_word_limit_up",
        "is_one_word_limit_down",
        "is_tradable",
        "sw_l1_code",
        "sw_l2_code",
    ]
    panel_was_loaded = panel is None
    if panel is None:
        panel = prov.get_panel(
            start_date=config.start_date,
            end_date=config.end_date,
            universe=universe_id,
            columns=_event_panel_cols,
        )

    if panel.is_empty():
        raise ValueError("Empty PIT panel for event backtest")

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
    intents_by_day: dict[str, list[TargetIntent]] = {}
    touched_insts: set[str] = set()
    for it in intents:
        intents_by_day.setdefault(it.trade_day, []).append(it)
        touched_insts.add(it.instrument_id)

    # Execution & mark-to-market must use FULL-MARKET daily bars for touched instruments
    # so stocks removed from an index universe (e.g. HS300 rebalance exit) can be sold cleanly
    # instead of appearing permanently "suspended / missing market data".
    data_sanity_audit: dict[str, int] = {
        "corrupt_dividends_blocked": 0,
        "extreme_ret_days_flagged": 0,
        "universe_exit_bars_backfilled": 0,
        "delisted_or_long_suspended_positions": 0,
    }
    u_upper = str(universe_id or "ALL_A").strip().upper()
    if touched_insts and panel_was_loaded and u_upper not in {"ALL", "ALL_A", "CN_ALL_A"}:
        uni_sub_h = panel.filter(pl.col("instrument_id").is_in(list(touched_insts))).height
        sub_panel = prov.get_panel(
            start_date=config.start_date,
            end_date=config.end_date,
            universe=None,
            instruments=sorted(touched_insts),
            columns=_event_panel_cols,
        ).sort(["instrument_id", "trade_day"])
        data_sanity_audit["universe_exit_bars_backfilled"] = max(0, int(sub_panel.height) - int(uni_sub_h))
    else:
        sub_panel = panel.filter(pl.col("instrument_id").is_in(list(touched_insts))) if touched_insts else panel.head(0)

    degraded_warnings: list[str] = []
    if not sub_panel.is_empty() and "ret_1d" in sub_panel.columns:
        try:
            data_sanity_audit["extreme_ret_days_flagged"] = int(
                sub_panel.filter(
                    pl.col("ret_1d").is_not_null()
                    & pl.col("ret_1d").is_finite()
                    & (pl.col("ret_1d").abs() > 0.35)
                ).height
            )
        except Exception as exc:
            logger.warning("[quant_studio.backtest_event] extreme_ret_days scan degraded: %s", exc)
            degraded_warnings.append(f"异常日收益统计降级（{exc}）")
            data_sanity_audit["extreme_ret_days_flagged"] = 0

    # Attach backward-looking 20d ADV & daily volatility for square-root market impact
    if not sub_panel.is_empty():
        exprs = []
        if "amount_yuan" in sub_panel.columns:
            exprs.append(
                pl.col("amount_yuan")
                .rolling_mean(window_size=20, min_samples=1)
                .over("instrument_id")
                .alias("adv_yuan")
            )
        else:
            exprs.append(pl.lit(1e8).alias("adv_yuan"))
        if "ret_1d" in sub_panel.columns:
            exprs.append(
                pl.col("ret_1d")
                .rolling_std(window_size=20, min_samples=3)
                .over("instrument_id")
                .fill_null(0.02)
                .alias("daily_vol")
            )
        else:
            exprs.append(pl.lit(0.02).alias("daily_vol"))
        sub_panel = sub_panel.sort(["instrument_id", "trade_day"]).with_columns(exprs)

    # Build fast per-day market dict: day -> {inst: row_dict}
    market_by_day: dict[str, dict[str, dict[str, Any]]] = {}
    if not sub_panel.is_empty():
        for rec in sub_panel.to_dicts():
            td = str(rec["trade_day"])
            inst = str(rec["instrument_id"])
            market_by_day.setdefault(td, {})[inst] = rec

    actions_by_day = (
        corporate_actions
        if corporate_actions is not None
        else load_corporate_actions(
            trade_days[0],
            trade_days[-1],
            instruments=touched_insts if touched_insts else None,
            config=qcfg,
            audit_out=data_sanity_audit,
        )
    )

    # Optional idle cash parking daily return lookup
    cash_parking_ret_map: dict[str, float] = {}
    if config.cash_parking_mode == "etf":
        if etf_parking_returns is not None:
            cash_parking_ret_map = {str(k): float(v) for k, v in etf_parking_returns.items()}
        elif config.cash_parking_symbol:
            cash_parking_ret_map = _load_etf_parking_returns_ro(config.cash_parking_symbol, trade_days, qcfg)

    exec_model = AStockExecutionModel()
    ledger = PortfolioLedger(cash=float(config.initial_capital))
    prev_equity = float(config.initial_capital)
    bench_nav = 1.0
    peak_nav = 1.0
    total_cash_parking_yuan = 0.0

    # Strict 1-day signal lag: target_intents_active carries latest desired target portfolio
    queued_intents: list[TargetIntent] | None = None
    has_deferred_sells = False
    last_desired_intents: list[TargetIntent] = []
    prev_limit_up_insts: set[str] = set()
    # Strictly causal streak counter for held stocks missing valid bars (>=60d = delisted/long-suspended)
    missing_bar_streak: dict[str, int] = {}
    frozen_suspended_insts: set[str] = set()
    ever_frozen_insts: set[str] = set()
    _DELIST_STREAK_CAP = 60

    eq_rows: list[dict[str, Any]] = []
    pos_rows: list[dict[str, Any]] = []
    trade_rows: list[dict[str, Any]] = []
    blocked_rows: list[dict[str, Any]] = []

    for td in trade_days:
        # 1. Pre-market: T+1 unlock & corporate actions (cash dividends / bonus shares)
        ledger.unlock_t_plus_1()
        day_actions = actions_by_day.get(td)
        if day_actions:
            ca_events = ledger.apply_corporate_actions(day_actions)
            for ev in ca_events:
                if ev.get("skipped_corrupt_cash_per_share") is not None:
                    data_sanity_audit["corrupt_dividends_blocked"] += 1

        day_market = market_by_day.get(td, {})

        # 1a. Update strictly causal missing-bar / suspension streak for current holdings
        for inst in list(missing_bar_streak.keys()):
            if inst not in ledger.positions:
                missing_bar_streak.pop(inst, None)
                frozen_suspended_insts.discard(inst)
        for inst in ledger.positions:
            m_row = day_market.get(inst)
            if m_row is None or bool(m_row.get("is_suspended")):
                streak = missing_bar_streak.get(inst, 0) + 1
                missing_bar_streak[inst] = streak
                if streak >= _DELIST_STREAK_CAP:
                    frozen_suspended_insts.add(inst)
                    ever_frozen_insts.add(inst)
            else:
                missing_bar_streak.pop(inst, None)
                if inst in frozen_suspended_insts:
                    # Resumed trading after long suspension: re-arm deferred sell immediately
                    frozen_suspended_insts.discard(inst)
                    has_deferred_sells = True

        # 1b. Causal per-stock stop-loss & trailing-stop trigger check (using prior EOD / today open)
        stop_sell_insts: dict[str, str] = {}
        if (config.stock_stop_loss_pct is not None) or (
            config.trailing_stop_activate_pct is not None and config.trailing_stop_drawdown_pct is not None
        ):
            for inst, pos in ledger.positions.items():
                if pos.sellable_shares <= 0 or pos.avg_cost <= 1e-9:
                    continue
                ref_row = day_market.get(inst)
                ref_px = float(ref_row.get("open") or ref_row.get("close") or pos.last_price) if ref_row else pos.last_price
                if ref_px <= 1e-9:
                    continue
                # Fixed stop-loss from average cost
                if config.stock_stop_loss_pct is not None:
                    if (ref_px / pos.avg_cost - 1.0) <= -float(config.stock_stop_loss_pct):
                        stop_sell_insts[inst] = "stock_stop_loss"
                        continue
                # Trailing take-profit stop (only after peak gained >= activate_pct)
                if (
                    config.trailing_stop_activate_pct is not None
                    and config.trailing_stop_drawdown_pct is not None
                    and pos.peak_price > 1e-9
                ):
                    peak_gain = (pos.peak_price / pos.avg_cost) - 1.0
                    dd_from_peak = (ref_px / pos.peak_price) - 1.0
                    if peak_gain >= float(config.trailing_stop_activate_pct) and dd_from_peak <= -float(
                        config.trailing_stop_drawdown_pct
                    ):
                        stop_sell_insts[inst] = "trailing_stop_profit"

        # 2. Execute queued intents from t-1 (or retry deferred sells / stop-loss exits)
        day_fills = []
        day_blocked = []
        intents_to_run: list[TargetIntent] | None = None
        if queued_intents is not None:
            intents_to_run = list(queued_intents)
            # Optional hold_prev_limit_up: on rebalance day, retain held stocks that hit limit-up yesterday
            if config.hold_prev_limit_up and prev_limit_up_insts:
                desired_pos_insts = {
                    it.instrument_id
                    for it in intents_to_run
                    if (it.target_qty is not None and it.target_qty > 0)
                    or (it.target_weight is not None and it.target_weight > 0)
                }
                for inst in sorted(prev_limit_up_insts):
                    pos = ledger.positions.get(inst)
                    if pos is not None and pos.total_shares > 0 and inst not in desired_pos_insts and inst not in stop_sell_insts:
                        intents_to_run.append(
                            TargetIntent(
                                trade_day=td,
                                instrument_id=inst,
                                target_qty=float(pos.total_shares),
                                side="rebalance",
                                order_type=config.execution_price_mode,
                                reason="hold_prev_limit_up",
                            )
                        )
            last_desired_intents = intents_to_run
            queued_intents = None
        elif has_deferred_sells and last_desired_intents is not None:
            # Retry only exit/reduce sells for holdings with zero/absent desired target
            desired_set = {
                it.instrument_id
                for it in last_desired_intents
                if (it.target_qty is not None and it.target_qty > 0)
                or (it.target_weight is not None and it.target_weight > 0)
            }
            stale_holdings = [
                inst for inst in ledger.positions
                if inst not in desired_set and inst not in frozen_suspended_insts
            ]
            if stale_holdings:
                intents_to_run = [
                    TargetIntent(
                        trade_day=td,
                        instrument_id=inst,
                        target_qty=0.0,
                        side="sell",
                        order_type=config.execution_price_mode,
                        reason="deferred_sell_retry",
                    )
                    for inst in stale_holdings
                ] + [
                    TargetIntent(
                        trade_day=td,
                        instrument_id=inst,
                        target_qty=float(pos.total_shares),
                        side="rebalance",
                        order_type=config.execution_price_mode,
                        reason="keep_existing",
                    )
                    for inst, pos in ledger.positions.items()
                    if inst in desired_set
                ]

        # Apply stop-loss / trailing-stop forced liquidations
        if stop_sell_insts:
            if intents_to_run is None:
                intents_to_run = [
                    TargetIntent(
                        trade_day=td,
                        instrument_id=inst,
                        target_qty=0.0,
                        side="sell",
                        order_type=config.execution_price_mode,
                        reason=rsn,
                    )
                    for inst, rsn in sorted(stop_sell_insts.items())
                ] + [
                    TargetIntent(
                        trade_day=td,
                        instrument_id=inst,
                        target_qty=float(pos.total_shares),
                        side="rebalance",
                        order_type=config.execution_price_mode,
                        reason="keep_existing",
                    )
                    for inst, pos in ledger.positions.items()
                    if inst not in stop_sell_insts
                ]
            else:
                intents_to_run = [it for it in intents_to_run if it.instrument_id not in stop_sell_insts] + [
                    TargetIntent(
                        trade_day=td,
                        instrument_id=inst,
                        target_qty=0.0,
                        side="sell",
                        order_type=config.execution_price_mode,
                        reason=rsn,
                    )
                    for inst, rsn in sorted(stop_sell_insts.items())
                ]

        if intents_to_run is not None:
            ctx = ExecutionContext(
                trade_day=td,
                commission_rate=config.commission_rate,
                min_commission=config.min_commission,
                stamp_duty_rate=config.stamp_duty_rate,
                transfer_fee_rate=config.transfer_fee_rate,
                max_participation_rate=config.max_participation_rate,
                impact_coeff=config.impact_coeff,
                lot_size=config.lot_size,
                execution_price_mode=config.execution_price_mode,
            )
            nav_pre = ledger.mark_to_market(
                {inst: float(r.get("open") or r.get("close") or 0.0) for inst, r in day_market.items()}
            )
            day_fills, day_blocked = exec_model.execute_day(
                intents_to_run,
                day_market,
                {"ledger": ledger, "nav_ref": nav_pre, "frozen_suspended_insts": frozen_suspended_insts},
                ctx,
            )
            has_deferred_sells = any(
                b.side == "sell" and b.block_reason in {"limit_down", "one_word_limit", "suspended", "t_plus_1", "participation_cap"}
                for b in day_blocked
            )
        else:
            has_deferred_sells = False

        # 2b. Idle cash parking yield (strictly on uninvested cash)
        if ledger.cash > 0.0 and config.cash_parking_mode != "none":
            if config.cash_parking_mode == "rf_rate":
                park_ret = float(config.risk_free_rate) / 252.0
            else:
                park_ret = float(cash_parking_ret_map.get(td, 0.0))
            if math.isfinite(park_ret) and abs(park_ret) > 1e-12:
                delta_cash = ledger.cash * park_ret
                ledger.cash += delta_cash
                total_cash_parking_yuan += delta_cash

        # 3. End-of-day mark-to-market valuation
        close_prices = {
            inst: float(r["close"])
            for inst, r in day_market.items()
            if r.get("close") is not None and not bool(r.get("is_suspended"))
        }
        equity = ledger.mark_to_market(close_prices)
        # Track today's limit-up holdings for next trading day's optional hold_prev_limit_up
        prev_limit_up_insts = {
            inst
            for inst, r in day_market.items()
            if bool(r.get("is_limit_up")) or bool(r.get("is_one_word_limit_up"))
        }
        nav = equity / float(config.initial_capital)
        daily_ret = (equity / prev_equity - 1.0) if prev_equity > 1e-12 else 0.0
        prev_equity = equity

        b_ret = float(bench_map.get(td, 0.0))
        bench_nav = bench_nav * (1.0 + b_ret)
        peak_nav = max(peak_nav, nav)
        dd = (nav / peak_nav) - 1.0 if peak_nav > 0 else 0.0

        day_traded_amt = sum(f.gross_amount for f in day_fills)
        turnover = day_traded_amt / max(equity, 1e-6)
        holdings_val = sum(pos.total_shares * pos.last_price for pos in ledger.positions.values())
        gross_exp = holdings_val / max(equity, 1e-6)

        eq_rows.append(
            {
                "trade_day": td,
                "equity": round(equity, 2),
                "cash": round(ledger.cash, 2),
                "nav": round(nav, 6),
                "benchmark_nav": round(bench_nav, 6),
                "excess_nav": round(nav / max(bench_nav, 1e-12), 6),
                "daily_return": round(daily_ret, 6),
                "benchmark_return": round(b_ret, 6),
                "drawdown": round(dd, 6),
                "turnover": round(turnover, 6),
                "gross_exposure": round(gross_exp, 6),
                "holding_count": len(ledger.positions),
            }
        )

        for inst, pos in sorted(ledger.positions.items()):
            mv = pos.total_shares * pos.last_price
            pos_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "shares": float(pos.total_shares),
                    "sellable_shares": float(pos.sellable_shares),
                    "market_value": round(mv, 2),
                    "weight": round(mv / max(equity, 1e-6), 6),
                }
            )

        for f in day_fills:
            trade_rows.append(
                {
                    "trade_day": f.trade_day,
                    "instrument_id": f.instrument_id,
                    "side": f.side,
                    "filled_qty": f.filled_qty,
                    "fill_price": f.fill_price,
                    "gross_amount": f.gross_amount,
                    "commission": f.commission,
                    "stamp_duty": f.stamp_duty,
                    "transfer_fee": f.transfer_fee,
                    "slippage_cost": f.slippage_cost,
                    "reason": f.reason,
                }
            )

        for b in day_blocked:
            blocked_rows.append(
                {
                    "trade_day": b.trade_day,
                    "instrument_id": b.instrument_id,
                    "side": b.side,
                    "requested_qty": b.requested_qty,
                    "filled_qty": b.filled_qty,
                    "block_reason": b.block_reason,
                    "detail": b.detail,
                }
            )

        # 4. Queue signals emitted at today's close for next trading day
        if td in intents_by_day:
            queued_intents = intents_by_day[td]

    equity_df = pl.DataFrame(eq_rows)
    positions_df = (
        pl.DataFrame(pos_rows)
        if pos_rows
        else pl.DataFrame(
            schema={
                "trade_day": pl.Utf8,
                "instrument_id": pl.Utf8,
                "shares": pl.Float64,
                "sellable_shares": pl.Float64,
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
    blocked_df = (
        pl.DataFrame(blocked_rows)
        if blocked_rows
        else pl.DataFrame(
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
    )

    regime_df: pl.DataFrame | None = None
    if trade_days:
        try:
            regime_df = prov.get_market_regime_series(start_date=trade_days[0], end_date=trade_days[-1])
        except Exception as exc:
            logger.warning(
                "[quant_studio.backtest_event] failed to load market regime series (%s..%s): %s",
                trade_days[0],
                trade_days[-1],
                exc,
            )
            degraded_warnings.append(f"市场温度计五档序列读取降级，本次未生成微观市场环境切片（{exc}）")
            regime_df = None

    data_sanity_audit["delisted_or_long_suspended_positions"] = len(ever_frozen_insts)

    kpis = compute_backtest_kpis(
        equity_df,
        trades_df,
        blocked_df,
        initial_capital=config.initial_capital,
        risk_free_rate=config.risk_free_rate,
        strategy_profile=config.strategy_profile,
        oos_split_date=config.oos_split_date,
        regime_df=regime_df,
        data_sanity_audit=data_sanity_audit,
        cash_parking_yuan=total_cash_parking_yuan,
    )
    if degraded_warnings:
        prev_dw = list(kpis.get("degraded_warnings") or [])
        for w in degraded_warnings:
            if w not in prev_dw:
                prev_dw.append(w)
        kpis["degraded_warnings"] = prev_dw
    run_id = f"bt_evt_{uuid.uuid4().hex[:12]}"
    if persist:
        persist_backtest_run_artifacts(
            run_id=run_id,
            config=config.model_copy(update={"engine_type": "event_astock"}),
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
        "engine_type": "event_astock",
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
