"""Event-Driven Strategy Template & Backtest Runner (Package Q5B).

Implements strict causal event trading:
- Event disclosed on day ``T`` -> earliest entry is ``T+1`` open (never same-day lookahead).
- Holds up to ``hold_days`` trading days or exits early on ``stop_loss_pct`` / ``take_profit_pct``.
- Enforces ``max_positions`` capital cap and delegates execution to ``AStockExecutionModel``.
"""
from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.contracts import ExecutionContext, TargetIntent
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.event_study import load_events_from_qdc
from app.quant_studio.execution_astock import AStockExecutionModel, PortfolioLedger


class EventStrategyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="事件驱动策略", min_length=1, max_length=120)
    event_source: Literal[
        "cn_lhb",
        "cn_earnings_preann",
        "cn_equity_holdertrade",
        "imai_revision",
        "serendipity_news",
        "custom",
    ] = Field(default="cn_lhb")
    sub_type: str | None = Field(default="lhb_net_buy")
    hold_days: int = Field(default=10, ge=1, le=60)
    stop_loss_pct: float = Field(default=-0.08, lt=0.0, gt=-0.95)
    take_profit_pct: float = Field(default=0.20, gt=0.0, lt=5.0)
    max_positions: int = Field(default=10, ge=1, le=100)
    initial_capital: float = Field(default=1_000_000.0, gt=10_000.0)
    start_date: str | None = None
    end_date: str | None = None
    custom_events: list[dict[str, str]] | None = None


def run_event_driven_backtest(
    cfg: EventStrategyConfig,
    *,
    quant_config: QuantStudioConfig | None = None,
    panel_override: pl.DataFrame | None = None,
    events_override: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """Simulate an event-driven strategy via AStockExecutionModel with strict T+1 entry."""
    qcfg = quant_config or get_quant_config()
    provider = QdcDuckDbPanelProvider(qcfg)

    panel = (
        panel_override.clone()
        if panel_override is not None
        else provider.get_panel(
            start_date=cfg.start_date,
            end_date=cfg.end_date,
            columns=[
                "trade_day",
                "instrument_id",
                "open",
                "close",
                "hfq_close",
                "volume",
                "amount_yuan",
                "is_suspended",
                "limit_up_price",
                "limit_down_price",
                "is_limit_up",
                "is_limit_down",
            ],
        )
    )
    if panel.is_empty():
        raise ValueError("Empty PIT panel for event-driven backtest")

    all_days = sorted(panel["trade_day"].unique().to_list())
    day_to_idx = {d: i for i, d in enumerate(all_days)}

    events_df = (
        events_override.clone()
        if events_override is not None
        else load_events_from_qdc(
            cfg.event_source,
            qcfg=qcfg,
            sub_type=cfg.sub_type,
            start_date=cfg.start_date or all_days[0],
            end_date=cfg.end_date or all_days[-1],
            max_events=500,
            custom_events=cfg.custom_events,
        )
    )

    # Map each event on day T to signal_day = T (so execution occurs on T+1 open!)
    events_by_day: dict[str, list[str]] = {}
    for r in events_df.iter_rows(named=True):
        ed = str(r["event_date"])[:10]
        inst = str(r["instrument_id"])
        t0 = next((d for d in all_days if d >= ed), None)
        if t0 is not None:
            events_by_day.setdefault(t0, []).append(inst)

    # Group panel bars by trade_day
    bars_by_day: dict[str, dict[str, dict[str, Any]]] = {}
    for r in panel.iter_rows(named=True):
        td = str(r["trade_day"])
        inst = str(r["instrument_id"])
        bars_by_day.setdefault(td, {})[inst] = r

    exec_model = AStockExecutionModel()
    ledger = PortfolioLedger(cash=float(cfg.initial_capital))
    # Track active event positions: inst -> {entry_idx, entry_price}
    active_holds: dict[str, dict[str, Any]] = {}
    pending_intents: list[TargetIntent] | None = None

    equity_curve: list[dict[str, Any]] = []
    total_trades = 0
    total_blocked = 0
    entry_days_log: list[dict[str, Any]] = []

    for idx, td in enumerate(all_days):
        ledger.unlock_t_plus_1()
        day_bars = bars_by_day.get(td, {})
        close_prices = {
            inst: float(b["close"])
            for inst, b in day_bars.items()
            if b.get("close") is not None and float(b["close"]) > 0
        }

        # 1) Execute yesterday's pending intents at today's open (strictly T+1!)
        if pending_intents is not None:
            nav_ref = ledger.mark_to_market(close_prices)
            ctx = ExecutionContext(
                trade_day=td,
                execution_price_mode="next_open",
            )
            fills, blocked = exec_model.execute_day(
                pending_intents,
                day_bars,
                {"ledger": ledger, "nav_ref": nav_ref},
                ctx,
            )
            total_trades += len(fills)
            total_blocked += len(blocked)
            for tr in fills:
                if tr.side == "buy":
                    active_holds[tr.instrument_id] = {"entry_idx": idx, "entry_price": tr.fill_price}
                    entry_days_log.append({"instrument_id": tr.instrument_id, "entry_day": td})
                elif tr.side == "sell" and tr.instrument_id not in ledger.positions:
                    active_holds.pop(tr.instrument_id, None)
            pending_intents = None

        # Mark to market
        eq = ledger.mark_to_market(close_prices)
        nav = eq / float(cfg.initial_capital)
        equity_curve.append(
            {
                "trade_day": td,
                "nav": round(nav, 6),
                "equity": round(eq, 2),
                "positions": len(ledger.positions),
            }
        )

        # 2) End-of-day signal check for tomorrow (T+1):
        #    Check exits (hold_days / stop_loss / take_profit) + new events disclosed today
        keep_insts: list[str] = []
        for inst, meta in list(active_holds.items()):
            held = idx - int(meta["entry_idx"])
            px = close_prices.get(inst, float(meta["entry_price"]))
            pnl = (px / float(meta["entry_price"])) - 1.0 if float(meta["entry_price"]) > 0 else 0.0
            if held >= cfg.hold_days or pnl <= cfg.stop_loss_pct or pnl >= cfg.take_profit_pct:
                continue  # Exit tomorrow
            keep_insts.append(inst)

        new_cands = [s for s in events_by_day.get(td, []) if s not in keep_insts]
        slots_left = max(0, cfg.max_positions - len(keep_insts))
        chosen = keep_insts + new_cands[:slots_left]
        if chosen or ledger.positions:
            per_w = min(1.0 / cfg.max_positions, 0.95 / max(1, len(chosen)))
            pending_intents = [
                TargetIntent(
                    trade_day=td,
                    instrument_id=inst,
                    target_weight=per_w,
                    reason=f"event:{cfg.event_source}",
                )
                for inst in chosen
            ]

    navs = np.array([r["nav"] for r in equity_curve], dtype=np.float64)
    rets = np.diff(navs) / np.maximum(navs[:-1], 1e-12) if len(navs) >= 2 else np.array([0.0])
    total_ret = float(navs[-1] - 1.0) if len(navs) else 0.0
    ann_ret = float(navs[-1] ** (252.0 / max(1, len(navs))) - 1.0) if len(navs) and navs[-1] > 0 else 0.0
    vol = float(np.std(rets, ddof=1) * math.sqrt(252.0)) if len(rets) >= 2 else 0.0
    sharpe = (ann_ret / vol) if vol > 1e-12 else 0.0
    max_dd = float(np.min(navs / np.maximum.accumulate(navs) - 1.0)) if len(navs) else 0.0

    return {
        "name": cfg.name,
        "event_source": cfg.event_source,
        "kpis": {
            "total_return": round(total_ret, 6),
            "annual_return": round(ann_ret, 6),
            "sharpe": round(sharpe, 4),
            "max_drawdown": round(max_dd, 6),
            "total_trades": total_trades,
            "total_blocked": total_blocked,
            "trading_days": len(all_days),
        },
        "entries": entry_days_log[:50],
        "equity_curve": equity_curve,
    }
