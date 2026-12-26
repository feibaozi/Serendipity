"""Manual EOD Paper Trading Engine with Implementation Shortfall Tracking (Package Q3D).

Strict safety invariants:
- Manual-only EOD advancement (zero broker auto-order, zero background auto-scheduler).
- Strictly idempotent per (portfolio_id, trade_day): advancing the same day twice is a no-op.
- Reuses ``AStockExecutionModel`` for realistic T+1, 100-share lot, limit-up/down, suspension,
  commission, stamp duty, and blocked-order audit logging.
- Tracks theoretical frictionless NAV alongside actual paper NAV to compute Implementation Shortfall (bps).
"""
from __future__ import annotations

import json
import math
from typing import Any, Mapping, Sequence
import uuid

import polars as pl

from app.db.connection import get_conn
from app.quant_studio.backtest_vectorized import load_benchmark_returns
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.contracts import ExecutionContext, TargetIntent
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.execution_astock import AStockExecutionModel, PortfolioLedger, PositionLot
from app.quant_studio.ml_tabular import assert_ml_model_paper_eligible
from app.quant_studio.strategy_registry import get_strategy_detail, load_declarative_strategy, record_lineage_edge


def deploy_paper_portfolio(
    *,
    name: str,
    strategy_id: str,
    strategy_version: str | None = None,
    initial_capital: float = 1_000_000.0,
    benchmark_code: str = "000300.XSHG",
    execution_price_mode: str = "next_open",
    universe_id: str | None = None,
    portfolio_id: str | None = None,
    config_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deploy a frozen strategy version as an independent manual EOD paper portfolio."""
    assert_ml_model_paper_eligible(strategy_id)
    detail = get_strategy_detail(strategy_id)
    ver = strategy_version or (detail.get("active_version") if detail else "v1") or "v1"
    univ = universe_id or "HS300"
    if detail and detail.get("versions"):
        matched = next((v for v in detail["versions"] if v["version"] == ver), detail["versions"][0])
        if universe_id is None and isinstance(matched.get("config"), dict):
            univ = str(matched["config"].get("universe_id") or univ)

    pid = (portfolio_id or f"paper_{uuid.uuid4().hex[:10]}").strip()
    now = utc_now_iso()
    cap = float(initial_capital)

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_paper_portfolio_v1 (
                portfolio_id, name, strategy_id, strategy_version, universe_id,
                benchmark_code, initial_capital, cash, latest_equity, latest_nav,
                latest_trade_day, execution_price_mode, status, config_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1.0, NULL, ?, 'active', ?, ?, ?)
            """,
            (
                pid,
                name.strip(),
                strategy_id,
                ver,
                univ,
                benchmark_code,
                cap,
                cap,
                cap,
                execution_price_mode,
                json.dumps(config_overrides or {}, ensure_ascii=False),
                now,
                now,
            ),
        )
        record_lineage_edge(
            upstream_kind="strategy",
            upstream_id=strategy_id,
            upstream_version=ver,
            downstream_kind="paper_portfolio",
            downstream_id=pid,
            downstream_version="active",
            relation_type="deployed_as_paper",
            meta={"initial_capital": cap, "benchmark_code": benchmark_code},
            conn=conn,
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "portfolio_id": pid,
        "name": name.strip(),
        "strategy_id": strategy_id,
        "strategy_version": ver,
        "universe_id": univ,
        "benchmark_code": benchmark_code,
        "initial_capital": cap,
        "cash": cap,
        "latest_equity": cap,
        "latest_nav": 1.0,
        "latest_trade_day": None,
        "execution_price_mode": execution_price_mode,
        "status": "active",
        "created_at": now,
    }


def list_paper_portfolios(*, status: str | None = None) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        if status:
            rows = conn.execute(
                "SELECT * FROM quant_paper_portfolio_v1 WHERE status = ? ORDER BY updated_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM quant_paper_portfolio_v1 ORDER BY updated_at DESC"
            ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["config"] = json.loads(d.pop("config_json", "{}") or "{}")
            items.append(d)
        return items
    finally:
        conn.close()


def enrich_pending_orders_exec_advice(
    pending_orders: list[dict[str, Any]],
    *,
    latest_equity: float,
    latest_trade_day: str | None = None,
    adv_lookup_override: Mapping[str, float] | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> list[dict[str, Any]]:
    """Attach read-only 20D ADV, order/ADV ratio, TWAP/VWAP algo suggestion & impact bps (pure advisory)."""
    if not pending_orders:
        return pending_orders

    adv_map: dict[str, float] = {}
    if adv_lookup_override is not None:
        adv_map = {str(k): float(v) for k, v in adv_lookup_override.items() if v is not None and float(v) > 0}
    else:
        insts = sorted({str(o["instrument_id"]) for o in pending_orders if o.get("instrument_id")})
        if insts:
            try:
                qcfg = quant_config or get_quant_config()
                prov = QdcDuckDbPanelProvider(qcfg)
                all_days = prov.get_trade_days()
                if all_days:
                    end_d = latest_trade_day or all_days[-1]
                    recent = [d for d in all_days if d <= end_d][-20:]
                    if recent:
                        p = prov.get_panel(
                            start_date=recent[0],
                            end_date=recent[-1],
                            instruments=insts,
                            columns=["trade_day", "instrument_id", "amount_yuan"],
                        )
                        if not p.is_empty():
                            agg = p.group_by("instrument_id").agg(pl.col("amount_yuan").mean().alias("adv"))
                            for rec in agg.to_dicts():
                                if rec["adv"] is not None and float(rec["adv"]) > 0:
                                    adv_map[str(rec["instrument_id"])] = float(rec["adv"])
            except Exception:
                pass

    eq = max(float(latest_equity or 0.0), 1.0)
    out: list[dict[str, Any]] = []
    for o in pending_orders:
        item = dict(o)
        inst = str(item.get("instrument_id") or "")
        tw = float(item.get("target_weight") or 0.0)
        est_notional = abs(tw) * eq
        adv = adv_map.get(inst)
        if adv is not None and adv > 1e-6:
            ratio = est_notional / adv
            if ratio > 0.03:
                algo = "VWAP 分4段执行"
            elif ratio >= 0.01:
                algo = "TWAP 分2-3段执行"
            else:
                algo = "开盘限价单"
            impact_bps = round(10000.0 * 0.1 * 0.02 * math.sqrt(max(ratio, 0.0)), 1)
            item["adv_20d_yuan"] = round(adv, 2)
            item["order_adv_ratio"] = round(ratio, 6)
            item["suggested_exec_algo"] = algo
            item["estimated_impact_bps"] = impact_bps
        else:
            item["adv_20d_yuan"] = None
            item["order_adv_ratio"] = None
            item["suggested_exec_algo"] = "开盘限价单"
            item["estimated_impact_bps"] = None
        out.append(item)
    return out


def enrich_positions_stop_alerts(
    pos_rows: list[dict[str, Any]],
    *,
    peak_price_map: Mapping[str, float] | None = None,
    stop_loss_pct: float = 0.10,
    trailing_activate_pct: float = 0.15,
    trailing_drawdown_pct: float = 0.08,
) -> list[dict[str, Any]]:
    """Attach read-only advisory stop-loss & trailing-stop alert lines (zero auto-order)."""
    peaks = peak_price_map or {}
    out: list[dict[str, Any]] = []
    for r in pos_rows:
        item = dict(r)
        inst = str(item.get("instrument_id") or "")
        avg_cost = float(item.get("avg_cost") or 0.0)
        last_px = float(item.get("last_price") or 0.0)
        peak_px = max(float(peaks.get(inst, 0.0)), last_px, avg_cost)

        stop_px = round(avg_cost * (1.0 - stop_loss_pct), 2) if avg_cost > 1e-6 else None
        trail_px: float | None = None
        if avg_cost > 1e-6 and peak_px > 1e-6:
            if (peak_px / avg_cost - 1.0) >= trailing_activate_pct:
                trail_px = round(peak_px * (1.0 - trailing_drawdown_pct), 2)

        alert = "normal"
        if stop_px is not None and last_px > 0 and last_px <= stop_px:
            alert = "stop_loss_triggered"
        elif trail_px is not None and last_px > 0 and last_px <= trail_px:
            alert = "trailing_stop_triggered"
        elif stop_px is not None and last_px > 0 and last_px <= stop_px * 1.03:
            alert = "near_stop_loss"

        item["peak_price"] = round(peak_px, 2) if peak_px > 0 else None
        item["stop_loss_price"] = stop_px
        item["trailing_stop_price"] = trail_px
        item["alert_status"] = alert
        out.append(item)
    return out


def get_paper_portfolio_detail(portfolio_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM quant_paper_portfolio_v1 WHERE portfolio_id = ?", (portfolio_id,)
        ).fetchone()
        if row is None:
            return None
        port = dict(row)
        port["config"] = json.loads(port.pop("config_json", "{}") or "{}")

        nav_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM quant_paper_nav_v1 WHERE portfolio_id = ? ORDER BY trade_day ASC",
                (portfolio_id,),
            ).fetchall()
        ]
        latest_day = port.get("latest_trade_day")
        pos_rows = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM quant_paper_position_v1 WHERE portfolio_id = ? AND trade_day = ? ORDER BY weight DESC",
                    (portfolio_id, latest_day),
                ).fetchall()
            ]
            if latest_day
            else []
        )
        peak_rows = conn.execute(
            "SELECT instrument_id, MAX(last_price) AS max_px FROM quant_paper_position_v1 WHERE portfolio_id = ? GROUP BY instrument_id",
            (portfolio_id,),
        ).fetchall()
        peak_map = {str(r["instrument_id"]): float(r["max_px"] or 0.0) for r in peak_rows}
        pending_orders = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM quant_paper_order_v1 WHERE portfolio_id = ? AND status = 'pending_next_day' ORDER BY target_weight DESC",
                (portfolio_id,),
            ).fetchall()
        ]
        recent_orders = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM quant_paper_order_v1 WHERE portfolio_id = ? AND status != 'pending_next_day' ORDER BY updated_at DESC LIMIT 100",
                (portfolio_id,),
            ).fetchall()
        ]
        cfg_d = port.get("config") or {}
        port["nav_curve"] = nav_rows
        port["positions"] = enrich_positions_stop_alerts(
            pos_rows,
            peak_price_map=peak_map,
            stop_loss_pct=float(cfg_d.get("stock_stop_loss_pct") or 0.10),
            trailing_activate_pct=float(cfg_d.get("trailing_stop_activate_pct") or 0.15),
            trailing_drawdown_pct=float(cfg_d.get("trailing_stop_drawdown_pct") or 0.08),
        )
        port["pending_orders"] = enrich_pending_orders_exec_advice(
            pending_orders,
            latest_equity=float(port.get("latest_equity") or port.get("initial_capital") or 1_000_000.0),
            latest_trade_day=latest_day,
        )
        port["recent_orders"] = recent_orders
        return port
    finally:
        conn.close()


def advance_paper_portfolio_eod(
    portfolio_id: str,
    *,
    trade_day: str | None = None,
    panel: pl.DataFrame | None = None,
    next_day_intents: Sequence[TargetIntent] | None = None,
    benchmark_return: float | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Manually advance a paper portfolio by one EOD trading day (strictly idempotent)."""
    qcfg = quant_config or get_quant_config()
    conn = get_conn()
    try:
        p_row = conn.execute(
            "SELECT * FROM quant_paper_portfolio_v1 WHERE portfolio_id = ?", (portfolio_id,)
        ).fetchone()
        if p_row is None:
            raise KeyError(f"Paper portfolio not found: {portfolio_id}")
        port = dict(p_row)
    finally:
        conn.close()

    prov = QdcDuckDbPanelProvider(qcfg)
    if trade_day is None:
        if panel is not None and not panel.is_empty():
            all_days = sorted(panel["trade_day"].unique().to_list())
        else:
            all_days = prov.get_trade_days()
        if not all_days:
            raise ValueError("No trading days available in PIT panel")
        prev_day = port.get("latest_trade_day")
        if prev_day is None:
            # Start from 5th-to-last trading day if available so user can advance multiple days smoothly
            trade_day = all_days[-min(5, len(all_days))]
        else:
            later = [d for d in all_days if d > str(prev_day)]
            trade_day = later[0] if later else str(prev_day)

    # Strict idempotency check: if already booked for trade_day, return immediately with 0 duplicates!
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT * FROM quant_paper_nav_v1 WHERE portfolio_id = ? AND trade_day = ?",
            (portfolio_id, trade_day),
        ).fetchone()
        if existing is not None:
            return {
                "portfolio_id": portfolio_id,
                "trade_day": trade_day,
                "already_processed": True,
                "orders_executed": 0,
                "orders_blocked": 0,
                "nav": float(existing["nav"]),
                "equity": float(existing["equity"]),
                "implementation_shortfall_bps": float(existing["implementation_shortfall_bps"]),
            }
    finally:
        conn.close()

    # Load today's market slice
    if panel is not None:
        day_df = panel.filter(pl.col("trade_day") == trade_day)
    else:
        day_df = prov.get_panel(
            start_date=trade_day,
            end_date=trade_day,
            columns=[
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
                "up_limit",
                "down_limit",
                "is_st",
                "is_suspended",
                "is_limit_up",
                "is_limit_down",
                "is_one_word_limit_up",
                "is_one_word_limit_down",
                "is_tradable",
            ],
        )
    if day_df.is_empty():
        raise ValueError(f"No market data available for trade_day={trade_day}")

    day_market: dict[str, dict[str, Any]] = {str(r["instrument_id"]): r for r in day_df.to_dicts()}

    # Load previous ledger state & pending orders from SQLite
    conn = get_conn()
    try:
        prev_day = port.get("latest_trade_day")
        prev_nav_row = (
            conn.execute(
                "SELECT * FROM quant_paper_nav_v1 WHERE portfolio_id = ? AND trade_day = ?",
                (portfolio_id, prev_day),
            ).fetchone()
            if prev_day
            else None
        )
        prev_pos_rows = (
            conn.execute(
                "SELECT * FROM quant_paper_position_v1 WHERE portfolio_id = ? AND trade_day = ?",
                (portfolio_id, prev_day),
            ).fetchall()
            if prev_day
            else []
        )
        pending_rows = conn.execute(
            "SELECT * FROM quant_paper_order_v1 WHERE portfolio_id = ? AND status = 'pending_next_day'",
            (portfolio_id,),
        ).fetchall()
    finally:
        conn.close()

    ledger = PortfolioLedger(cash=float(port["cash"]))
    for pr in prev_pos_rows:
        ledger.positions[str(pr["instrument_id"])] = PositionLot(
            instrument_id=str(pr["instrument_id"]),
            total_shares=int(pr["total_shares"]),
            sellable_shares=int(pr["sellable_shares"]),
            avg_cost=float(pr["avg_cost"]),
            last_price=float(pr["last_price"]),
        )
    # Pre-market T+1 unlock
    ledger.unlock_t_plus_1()

    # Execute pending orders from prior close via AStockExecutionModel
    fills = []
    blocked = []
    pending_target_weights: dict[str, float] = {}
    if pending_rows:
        intents_exec: list[TargetIntent] = []
        for o in pending_rows:
            tw = float(o["target_weight"]) if o["target_weight"] is not None else None
            tq = float(o["requested_qty"]) if (tw is None and o["requested_qty"] is not None) else None
            if tw is not None and tw > 0:
                pending_target_weights[str(o["instrument_id"])] = tw
            intents_exec.append(
                TargetIntent(
                    trade_day=trade_day,
                    instrument_id=str(o["instrument_id"]),
                    target_weight=tw,
                    target_qty=tq,
                    side=str(o["side"]),
                    order_type=str(port["execution_price_mode"]),
                    reason="paper_eod_execute",
                )
            )
        exec_model = AStockExecutionModel()
        ctx = ExecutionContext(
            trade_day=trade_day,
            execution_price_mode=str(port["execution_price_mode"]),
        )
        nav_pre = ledger.mark_to_market(
            {inst: float(r.get("open") or r.get("close") or 0.0) for inst, r in day_market.items()}
        )
        fills, blocked = exec_model.execute_day(
            intents_exec,
            day_market,
            {"ledger": ledger, "nav_ref": nav_pre},
            ctx,
        )

    # Mark-to-market end of day
    close_prices = {
        inst: float(r["close"])
        for inst, r in day_market.items()
        if r.get("close") is not None and not bool(r.get("is_suspended"))
    }
    equity = ledger.mark_to_market(close_prices)
    init_cap = max(1e-6, float(port["initial_capital"]))
    prev_equity = float(prev_nav_row["equity"]) if prev_nav_row else init_cap
    prev_theo_nav = float(prev_nav_row["theoretical_nav"]) if prev_nav_row else 1.0
    prev_bench_nav = float(prev_nav_row["benchmark_nav"]) if prev_nav_row else 1.0

    nav = equity / init_cap
    daily_ret = (equity / prev_equity - 1.0) if prev_equity > 1e-12 else 0.0

    # Benchmark daily return
    if benchmark_return is not None:
        b_ret = float(benchmark_return)
    else:
        b_map = load_benchmark_returns(str(port["benchmark_code"]), [trade_day], config=qcfg)
        b_ret = float(b_map.get(trade_day, 0.0))
    bench_nav = prev_bench_nav * (1.0 + b_ret)

    # Theoretical frictionless return (from pending target weights or previous weights)
    if pending_target_weights:
        theo_w = pending_target_weights
    else:
        theo_w = {str(pr["instrument_id"]): float(pr["weight"]) for pr in prev_pos_rows}
    theo_ret = sum(
        w * float((day_market.get(inst) or {}).get("ret_1d") or 0.0)
        for inst, w in theo_w.items()
    )
    theo_nav = prev_theo_nav * (1.0 + theo_ret)
    is_bps = round((theo_nav - nav) * 10000.0, 2)

    # Generate tomorrow's suggested rebalance orders (pending_next_day)
    tomorrow_intents: list[TargetIntent] = []
    if next_day_intents is not None:
        tomorrow_intents = list(next_day_intents)
    else:
        try:
            strat = load_declarative_strategy(
                str(port["strategy_id"]), version=str(port["strategy_version"])
            )
            # Generate latest day intents on a small recent window
            all_intents, _ = strat.generate_all_intents(prov, end_date=trade_day)
            if all_intents:
                last_sig_day = max(it.trade_day for it in all_intents)
                tomorrow_intents = [it for it in all_intents if it.trade_day == last_sig_day]
        except Exception:
            tomorrow_intents = []

    now = utc_now_iso()
    fill_by_inst = {f.instrument_id: f for f in fills}
    blk_by_inst = {b.instrument_id: b for b in blocked}

    conn = get_conn()
    try:
        # 1. Mark previous pending orders as filled / blocked / cancelled
        for o in pending_rows:
            oid = str(o["order_id"])
            inst = str(o["instrument_id"])
            f = fill_by_inst.get(inst)
            b = blk_by_inst.get(inst)
            if f is not None:
                status = "partially_filled" if b is not None else "filled"
                conn.execute(
                    """
                    UPDATE quant_paper_order_v1
                    SET exec_day = ?, filled_qty = ?, fill_price = ?, gross_amount = ?,
                        commission = ?, stamp_duty = ?, transfer_fee = ?, slippage_cost = ?,
                        status = ?, block_reason = ?, detail = ?, updated_at = ?
                    WHERE order_id = ?
                    """,
                    (
                        trade_day,
                        f.filled_qty,
                        f.fill_price,
                        f.gross_amount,
                        f.commission,
                        f.stamp_duty,
                        f.transfer_fee,
                        f.slippage_cost,
                        status,
                        b.block_reason if b else None,
                        b.detail if b else f.reason,
                        now,
                        oid,
                    ),
                )
            elif b is not None:
                conn.execute(
                    """
                    UPDATE quant_paper_order_v1
                    SET exec_day = ?, status = 'blocked', block_reason = ?, detail = ?, updated_at = ?
                    WHERE order_id = ?
                    """,
                    (trade_day, b.block_reason, b.detail, now, oid),
                )
            else:
                conn.execute(
                    "UPDATE quant_paper_order_v1 SET exec_day = ?, status = 'cancelled', detail = 'no_delta', updated_at = ? WHERE order_id = ?",
                    (trade_day, now, oid),
                )

        # Record any extra fills/blocks not in pending_rows (e.g. exit sells)
        pending_insts = {str(o["instrument_id"]) for o in pending_rows}
        for f in fills:
            if f.instrument_id not in pending_insts:
                conn.execute(
                    """
                    INSERT INTO quant_paper_order_v1 (
                        order_id, portfolio_id, signal_day, exec_day, instrument_id, side,
                        target_weight, requested_qty, filled_qty, fill_price, gross_amount,
                        commission, stamp_duty, transfer_fee, slippage_cost, status, detail, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 0.0, ?, ?, ?, ?, ?, ?, ?, ?, 'filled', ?, ?, ?)
                    """,
                    (
                        f"po_{uuid.uuid4().hex[:12]}",
                        portfolio_id,
                        prev_day or trade_day,
                        trade_day,
                        f.instrument_id,
                        f.side,
                        f.filled_qty,
                        f.filled_qty,
                        f.fill_price,
                        f.gross_amount,
                        f.commission,
                        f.stamp_duty,
                        f.transfer_fee,
                        f.slippage_cost,
                        f.reason,
                        now,
                        now,
                    ),
                )

        # 2. Insert daily NAV row
        conn.execute(
            """
            INSERT INTO quant_paper_nav_v1 (
                portfolio_id, trade_day, equity, cash, nav, daily_return,
                benchmark_nav, theoretical_nav, implementation_shortfall_bps, holding_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                portfolio_id,
                trade_day,
                round(equity, 2),
                round(ledger.cash, 2),
                round(nav, 6),
                round(daily_ret, 6),
                round(bench_nav, 6),
                round(theo_nav, 6),
                is_bps,
                len(ledger.positions),
                now,
            ),
        )

        # 3. Insert daily positions
        for inst, pos in sorted(ledger.positions.items()):
            mv = pos.total_shares * pos.last_price
            conn.execute(
                """
                INSERT INTO quant_paper_position_v1 (
                    portfolio_id, trade_day, instrument_id, total_shares, sellable_shares,
                    avg_cost, last_price, market_value, weight
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    portfolio_id,
                    trade_day,
                    inst,
                    int(pos.total_shares),
                    int(pos.sellable_shares),
                    round(pos.avg_cost, 4),
                    round(pos.last_price, 4),
                    round(mv, 2),
                    round(mv / max(equity, 1e-6), 6),
                ),
            )

        # 4. Queue tomorrow's suggested rebalance orders (manual advisory list)
        for it in tomorrow_intents:
            conn.execute(
                """
                INSERT INTO quant_paper_order_v1 (
                    order_id, portfolio_id, signal_day, exec_day, instrument_id, side,
                    target_weight, requested_qty, status, detail, created_at, updated_at
                ) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, 'pending_next_day', ?, ?, ?)
                """,
                (
                    f"po_{uuid.uuid4().hex[:12]}",
                    portfolio_id,
                    trade_day,
                    it.instrument_id,
                    it.side if it.side in {"buy", "sell", "rebalance"} else "rebalance",
                    it.target_weight,
                    float(it.target_qty or 0.0),
                    it.reason or "suggested_next_day_rebalance",
                    now,
                    now,
                ),
            )

        # 5. Update portfolio header
        conn.execute(
            """
            UPDATE quant_paper_portfolio_v1
            SET cash = ?, latest_equity = ?, latest_nav = ?, latest_trade_day = ?, updated_at = ?
            WHERE portfolio_id = ?
            """,
            (round(ledger.cash, 2), round(equity, 2), round(nav, 6), trade_day, now, portfolio_id),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "portfolio_id": portfolio_id,
        "trade_day": trade_day,
        "already_processed": False,
        "orders_executed": len(fills),
        "orders_blocked": len(blocked),
        "queued_tomorrow_orders": len(tomorrow_intents),
        "equity": round(equity, 2),
        "cash": round(ledger.cash, 2),
        "nav": round(nav, 6),
        "theoretical_nav": round(theo_nav, 6),
        "benchmark_nav": round(bench_nav, 6),
        "implementation_shortfall_bps": is_bps,
        "holding_count": len(ledger.positions),
    }
