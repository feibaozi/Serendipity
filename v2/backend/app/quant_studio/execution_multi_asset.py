"""Multi-Asset Execution Models: ETF, Convertible Bond & Index Futures Hedging (Package Q5C).

Implements Q1A ``ExecutionModel`` contracts for:
- ``ETFExecutionModel``: 0% stamp duty, 100-share lot, optional T+0 for cross-border/bond ETFs.
- ``CBExecutionModel``: T+0 same-day sellable, 0% stamp duty, 10-bond lot.
- ``FuturesExecutionModel``: CFFEX IF/IH (300/pt) & IC/IM (200/pt) real contract multipliers,
  margin freeze, daily mark-to-market settlement, and true contract roll-over & basis drag
  accounting (NEVER using raw unadjusted continuous contract jumps as PnL).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
import math
from typing import Any, Literal, Mapping, Sequence

import duckdb
import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.contracts import (
    AssetClass,
    BlockedOrder,
    ExecutionContext,
    OrderFill,
    TargetIntent,
)
from app.quant_studio.execution_astock import PortfolioLedger, PositionLot

logger = logging.getLogger(__name__)


FUTURES_MULTIPLIERS: dict[str, float] = {
    "IF": 300.0,  # CSI 300
    "IH": 300.0,  # SSE 50
    "IC": 200.0,  # CSI 500
    "IM": 200.0,  # CSI 1000
}


class ETFExecutionModel:
    """CN ETF ExecutionModel: strictly 0% stamp duty, 100-share lot, optional T+0."""

    asset_class: AssetClass = AssetClass.CN_ETF

    def __init__(
        self,
        *,
        commission_rate: float = 0.0001,
        min_commission: float = 1.0,
        t_plus_0_symbols: set[str] | None = None,
    ) -> None:
        self.commission_rate = float(commission_rate)
        self.min_commission = float(min_commission)
        self.stamp_duty_rate = 0.0  # HARD RULE: ETF stamp duty is strictly 0
        self.t_plus_0_symbols = set(t_plus_0_symbols or set())

    def execute_day(
        self,
        intents: Sequence[TargetIntent],
        market_slice: Mapping[str, Mapping[str, Any]],
        portfolio_state: Mapping[str, Any],
        context: ExecutionContext,
    ) -> tuple[list[OrderFill], list[BlockedOrder]]:
        ledger: PortfolioLedger = portfolio_state["ledger"]
        nav_ref = float(portfolio_state.get("nav_ref") or ledger.cash)
        lot_size = 100
        fills: list[OrderFill] = []
        blocked: list[BlockedOrder] = []

        desired: dict[str, int] = {}
        for it in intents:
            row = market_slice.get(it.instrument_id)
            px = float(row.get("open") or row.get("close") or 0.0) if row else 0.0
            if px > 0 and it.target_weight and it.target_weight > 0:
                desired[it.instrument_id] = (int((nav_ref * float(it.target_weight)) / px) // lot_size) * lot_size
            elif it.target_qty is not None:
                desired[it.instrument_id] = (max(0, int(it.target_qty)) // lot_size) * lot_size
            else:
                desired[it.instrument_id] = 0

        # Sells first
        for inst in sorted(set(ledger.positions.keys()) | set(desired.keys())):
            pos = ledger.positions.get(inst)
            cur = pos.total_shares if pos else 0
            tgt = desired.get(inst, 0)
            if cur <= tgt or pos is None:
                continue
            row = market_slice.get(inst)
            px = float(row.get("open") or row.get("close") or 0.0) if row else 0.0
            if px <= 0:
                continue
            qty = min(cur - tgt, pos.sellable_shares)
            qty = (qty // lot_size) * lot_size
            if qty <= 0:
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="sell",
                        requested_qty=float(cur - tgt),
                        filled_qty=0.0,
                        block_reason="t_plus_1_locked",
                        detail="ETF shares locked by T+1",
                    )
                )
                continue
            notional = qty * px
            comm = max(self.min_commission, notional * self.commission_rate)
            stamp = 0.0  # Strictly 0 for ETF
            ledger.cash += notional - comm - stamp
            pos.total_shares -= qty
            pos.sellable_shares -= qty
            pos.last_price = px
            if pos.total_shares <= 0:
                del ledger.positions[inst]
            fills.append(
                OrderFill(
                    trade_day=context.trade_day,
                    instrument_id=inst,
                    side="sell",
                    filled_qty=float(qty),
                    fill_price=px,
                    gross_amount=notional,
                    commission=comm,
                    stamp_duty=0.0,
                    transfer_fee=0.0,
                    slippage_cost=0.0,
                    reason="etf_rebalance",
                )
            )

        # Buys next
        for inst in sorted(desired.keys()):
            pos = ledger.positions.get(inst)
            cur = pos.total_shares if pos else 0
            tgt = desired.get(inst, 0)
            if tgt <= cur:
                continue
            row = market_slice.get(inst)
            px = float(row.get("open") or row.get("close") or 0.0) if row else 0.0
            if px <= 0:
                continue
            req = tgt - cur
            max_aff = int(max(0.0, ledger.cash - self.min_commission) / (px * (1.0 + self.commission_rate)))
            qty = (min(req, max_aff) // lot_size) * lot_size
            if qty <= 0:
                continue
            notional = qty * px
            comm = max(self.min_commission, notional * self.commission_rate)
            ledger.cash -= notional + comm
            is_t0 = inst in self.t_plus_0_symbols
            if pos is None:
                ledger.positions[inst] = PositionLot(
                    instrument_id=inst,
                    total_shares=qty,
                    sellable_shares=qty if is_t0 else 0,
                    avg_cost=px,
                    last_price=px,
                )
            else:
                pos.total_shares += qty
                if is_t0:
                    pos.sellable_shares += qty
                pos.last_price = px
            fills.append(
                OrderFill(
                    trade_day=context.trade_day,
                    instrument_id=inst,
                    side="buy",
                    filled_qty=float(qty),
                    fill_price=px,
                    gross_amount=notional,
                    commission=comm,
                    stamp_duty=0.0,
                    transfer_fee=0.0,
                    slippage_cost=0.0,
                    reason="etf_rebalance",
                )
            )
        return fills, blocked


class CBExecutionModel:
    """CN Convertible Bond ExecutionModel: T+0, 0% stamp duty, 10-bond lot."""

    asset_class: AssetClass = AssetClass.CN_CB

    def __init__(self, *, commission_rate: float = 0.0001, min_commission: float = 1.0) -> None:
        self.commission_rate = float(commission_rate)
        self.min_commission = float(min_commission)
        self.stamp_duty_rate = 0.0  # Strictly 0 for convertible bonds
        self.lot_size = 10  # 10 bonds per lot

    def execute_day(
        self,
        intents: Sequence[TargetIntent],
        market_slice: Mapping[str, Mapping[str, Any]],
        portfolio_state: Mapping[str, Any],
        context: ExecutionContext,
    ) -> tuple[list[OrderFill], list[BlockedOrder]]:
        ledger: PortfolioLedger = portfolio_state["ledger"]
        nav_ref = float(portfolio_state.get("nav_ref") or ledger.cash)
        lot = self.lot_size
        fills: list[OrderFill] = []
        blocked: list[BlockedOrder] = []

        desired: dict[str, int] = {}
        for it in intents:
            row = market_slice.get(it.instrument_id)
            px = float(row.get("open") or row.get("close") or 0.0) if row else 0.0
            if px > 0 and it.target_weight and it.target_weight > 0:
                desired[it.instrument_id] = (int((nav_ref * float(it.target_weight)) / px) // lot) * lot
            elif it.target_qty is not None:
                desired[it.instrument_id] = (max(0, int(it.target_qty)) // lot) * lot
            else:
                desired[it.instrument_id] = 0

        # T+0: all positions are immediately sellable
        for pos in ledger.positions.values():
            pos.sellable_shares = pos.total_shares

        # Sells first
        for inst in sorted(set(ledger.positions.keys()) | set(desired.keys())):
            pos = ledger.positions.get(inst)
            cur = pos.total_shares if pos else 0
            tgt = desired.get(inst, 0)
            if cur <= tgt or pos is None:
                continue
            row = market_slice.get(inst)
            px = float(row.get("open") or row.get("close") or 0.0) if row else 0.0
            if px <= 0:
                continue
            qty = ((cur - tgt) // lot) * lot
            if qty <= 0:
                continue
            notional = qty * px
            comm = max(self.min_commission, notional * self.commission_rate)
            ledger.cash += notional - comm
            pos.total_shares -= qty
            pos.sellable_shares = pos.total_shares
            pos.last_price = px
            if pos.total_shares <= 0:
                del ledger.positions[inst]
            fills.append(
                OrderFill(
                    trade_day=context.trade_day,
                    instrument_id=inst,
                    side="sell",
                    filled_qty=float(qty),
                    fill_price=px,
                    gross_amount=notional,
                    commission=comm,
                    stamp_duty=0.0,
                    transfer_fee=0.0,
                    slippage_cost=0.0,
                    reason="cb_t0_rebalance",
                )
            )

        # Buys next (T+0 -> sellable immediately!)
        for inst in sorted(desired.keys()):
            pos = ledger.positions.get(inst)
            cur = pos.total_shares if pos else 0
            tgt = desired.get(inst, 0)
            if tgt <= cur:
                continue
            row = market_slice.get(inst)
            px = float(row.get("open") or row.get("close") or 0.0) if row else 0.0
            if px <= 0:
                continue
            max_aff = int(max(0.0, ledger.cash - self.min_commission) / (px * (1.0 + self.commission_rate)))
            qty = (min(tgt - cur, max_aff) // lot) * lot
            if qty <= 0:
                continue
            notional = qty * px
            comm = max(self.min_commission, notional * self.commission_rate)
            ledger.cash -= notional + comm
            if pos is None:
                ledger.positions[inst] = PositionLot(
                    instrument_id=inst,
                    total_shares=qty,
                    sellable_shares=qty,  # T+0 immediately sellable
                    avg_cost=px,
                    last_price=px,
                )
            else:
                pos.total_shares += qty
                pos.sellable_shares = pos.total_shares
                pos.last_price = px
            fills.append(
                OrderFill(
                    trade_day=context.trade_day,
                    instrument_id=inst,
                    side="buy",
                    filled_qty=float(qty),
                    fill_price=px,
                    gross_amount=notional,
                    commission=comm,
                    stamp_duty=0.0,
                    transfer_fee=0.0,
                    slippage_cost=0.0,
                    reason="cb_t0_rebalance",
                )
            )
        return fills, blocked


@dataclass
class FuturesPosition:
    variety: str
    contract_code: str
    signed_lots: int  # >0 long, <0 short
    last_settle: float
    multiplier: float
    margin_ratio: float


class FuturesExecutionModel:
    """CFFEX Index Futures (IF/IH/IC/IM) Margin, Daily MTM & True Contract Roll-Over Engine."""

    asset_class: AssetClass = AssetClass.CN_FUTURE

    def __init__(
        self,
        *,
        variety: str = "IF",
        margin_ratio: float = 0.12,
        fee_rate: float = 0.000023,
    ) -> None:
        v = variety.strip().upper()
        if v not in FUTURES_MULTIPLIERS:
            raise ValueError(f"Unsupported futures variety '{v}'. Supported: {sorted(FUTURES_MULTIPLIERS)}")
        self.variety = v
        self.multiplier = FUTURES_MULTIPLIERS[v]
        self.margin_ratio = float(margin_ratio)
        self.fee_rate = float(fee_rate)

    def required_margin(self, lots: int, price: float) -> float:
        return abs(int(lots)) * float(price) * self.multiplier * self.margin_ratio

    def target_short_lots(self, equity_notional: float, futures_price: float, beta: float, hedge_ratio: float) -> int:
        """Compute integer short futures lots needed to hedge ``equity_notional * beta * hedge_ratio``."""
        if futures_price <= 0 or equity_notional <= 0 or hedge_ratio <= 0:
            return 0
        contract_notional = futures_price * self.multiplier
        raw = (equity_notional * max(0.0, float(beta)) * float(hedge_ratio)) / contract_notional
        return -int(round(raw))

    def step_day(
        self,
        *,
        pos: FuturesPosition | None,
        target_contract: str,
        target_signed_lots: int,
        old_contract_settle: float | None,
        new_contract_settle: float,
    ) -> tuple[FuturesPosition | None, dict[str, float]]:
        """Settle daily MTM PnL, handle true contract roll-over, and return (new_pos, day_metrics)."""
        mtm_pnl = 0.0
        roll_fee = 0.0
        trade_fee = 0.0
        basis_roll_cost = 0.0

        # 1) Mark-to-market existing position on its OWN contract (never raw main-cont jump!)
        if pos is not None and pos.signed_lots != 0:
            settle_for_old = old_contract_settle if (old_contract_settle and old_contract_settle > 0) else pos.last_settle
            mtm_pnl = (settle_for_old - pos.last_settle) * pos.signed_lots * self.multiplier

            # 2) Handle contract roll-over if main contract changed
            if pos.contract_code != target_contract:
                # Close old contract at old_contract_settle, open new at new_contract_settle
                roll_fee = (
                    abs(pos.signed_lots) * (settle_for_old + new_contract_settle) * self.multiplier * self.fee_rate
                )
                # Track explicit basis spread between old and new contracts (cost of rolling short into discount)
                basis_roll_cost = (new_contract_settle - settle_for_old) * pos.signed_lots * self.multiplier
                delta_lots = target_signed_lots - pos.signed_lots
                if delta_lots != 0:
                    trade_fee = abs(delta_lots) * new_contract_settle * self.multiplier * self.fee_rate
            else:
                delta_lots = target_signed_lots - pos.signed_lots
                if delta_lots != 0:
                    trade_fee = abs(delta_lots) * new_contract_settle * self.multiplier * self.fee_rate
        else:
            if target_signed_lots != 0:
                trade_fee = abs(target_signed_lots) * new_contract_settle * self.multiplier * self.fee_rate

        new_pos = (
            FuturesPosition(
                variety=self.variety,
                contract_code=target_contract,
                signed_lots=int(target_signed_lots),
                last_settle=float(new_contract_settle),
                multiplier=self.multiplier,
                margin_ratio=self.margin_ratio,
            )
            if target_signed_lots != 0
            else None
        )
        margin = self.required_margin(target_signed_lots, new_contract_settle)
        return new_pos, {
            "mtm_pnl": mtm_pnl,
            "roll_fee": roll_fee,
            "trade_fee": trade_fee,
            "basis_roll_cost": basis_roll_cost,
            "margin_used": margin,
        }


class MultiAssetBacktestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_class: Literal["cn_etf", "cn_cb"] = Field(default="cn_etf")
    top_k: int = Field(default=5, ge=1, le=30)
    lookback_days: int = Field(default=20, ge=3, le=120)
    rebalance_interval: int = Field(default=5, ge=1, le=30)
    initial_capital: float = Field(default=1_000_000.0, gt=10_000.0)
    start_date: str | None = None
    end_date: str | None = None
    symbols: list[str] | None = Field(default=None, max_length=40)
    persist_as_pod: bool = Field(default=True)


class FuturesHedgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(..., min_length=1, max_length=120)
    variety: Literal["IF", "IH", "IC", "IM"] = Field(default="IF")
    hedge_ratio: float = Field(default=1.0, ge=0.0, le=1.5)
    dynamic_beta: bool = Field(default=True)
    beta_window: int = Field(default=20, ge=5, le=120)
    margin_ratio: float = Field(default=0.12, ge=0.05, le=0.5)
    initial_capital: float = Field(default=10_000_000.0, gt=500_000.0)
    persist_as_pod: bool = Field(default=True)


def _persist_hetero_pod_run(
    *,
    pod_run_id: str,
    strategy_id: str,
    strategy_name: str,
    pod_track_type: str,
    asset_scope: str,
    universe_id: str,
    benchmark_code: str,
    curve_rows: list[dict[str, Any]],
    kpis: dict[str, Any],
    qcfg: QuantStudioConfig,
    degraded_warnings: list[str] | None = None,
) -> str | None:
    """Persist standardized equity.parquet & quant_backtest_run_v1 metadata for Multi-Pod composition."""
    if not curve_rows:
        return None
    import json
    from app.db.connection import get_conn
    from app.quant_studio.config import utc_now_iso
    from app.quant_studio.contracts import classify_sample_adequacy

    run_dir = qcfg.runs_dir / pod_run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    eq_df = pl.DataFrame(curve_rows)
    eq_df.write_parquet(run_dir / "equity.parquet")

    days = [str(r["trade_day"]) for r in curve_rows]
    adequacy = classify_sample_adequacy(len(days))
    now = utc_now_iso()
    kpis_payload = dict(kpis)
    kpis_payload["pod_track_type"] = pod_track_type
    kpis_payload.setdefault("sample_adequacy", adequacy)

    try:
        conn = get_conn()
        try:
            conn.execute(
                """
                INSERT OR IGNORE INTO quant_strategy_v1 (
                    strategy_id, name, strategy_kind, asset_scope, source_kind,
                    description, status, active_version, created_at, updated_at
                ) VALUES (?, ?, 'declarative', ?, 'in_house', ?, 'validated', 'v1', ?, ?)
                """,
                (strategy_id, strategy_name, asset_scope, f"Auto-registered {pod_track_type} pod track", now, now),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO quant_backtest_run_v1 (
                    run_id, strategy_id, strategy_version, engine_type, universe_id,
                    benchmark_code, start_date, end_date, trading_days, sample_adequacy,
                    status, kpi_json, lake_run_rel_dir, created_at, finished_at
                ) VALUES (?, ?, 'v1', 'event_astock', ?, ?, ?, ?, ?, ?, 'succeeded', ?, ?, ?, ?)
                """,
                (
                    pod_run_id,
                    strategy_id,
                    universe_id,
                    benchmark_code,
                    days[0],
                    days[-1],
                    len(days),
                    str(adequacy.get("level") or "short_sample_prototype"),
                    json.dumps(kpis_payload, ensure_ascii=False),
                    f"runs/{pod_run_id}",
                    now,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        logger.warning(
            "[quant_studio.execution_multi_asset] failed to persist hetero pod run %s (%s): %s",
            pod_run_id,
            strategy_id,
            exc,
        )
        if degraded_warnings is not None:
            degraded_warnings.append(f"多资产子策略回测元数据落库降级（{exc}）")
    return pod_run_id


def _load_multi_asset_panel(asset_class: str, qcfg: QuantStudioConfig, start_date: str | None, end_date: str | None) -> pl.DataFrame:
    sub_dir = qcfg.qdc_root / ("cn_etf_1d" if asset_class == "cn_etf" else "cn_cb_1d") / "full"
    all_files = sorted(sub_dir.glob("*.parquet"))
    if not all_files:
        raise FileNotFoundError(f"No parquet files found under {sub_dir}")
    if start_date or end_date:
        y0 = int(start_date[:4]) if start_date and len(start_date) >= 4 and start_date[:4].isdigit() else 1990
        y1 = int(end_date[:4]) if end_date and len(end_date) >= 4 and end_date[:4].isdigit() else 2100
        selected = [
            p for p in all_files
            if len(p.stem) >= 4 and p.stem[:4].isdigit() and y0 <= int(p.stem[:4]) <= y1
        ]
        files = selected or all_files[-5:]
    else:
        files = all_files[-3:]
    glob_list = "[" + ",".join(f"'{p.as_posix()}'" for p in files) + "]"
    con = duckdb.connect(":memory:")
    try:
        sql = f"""
        SELECT
            strftime(timezone('Asia/Shanghai', to_timestamp(ts / 1000.0)), '%Y-%m-%d') AS trade_day,
            symbol AS instrument_id,
            open,
            close,
            volume
        FROM read_parquet({glob_list})
        WHERE close > 0 AND volume > 0
        ORDER BY trade_day, instrument_id
        """
        df = pl.from_arrow(con.sql(sql).to_arrow_table())
    finally:
        con.close()
    if start_date:
        df = df.filter(pl.col("trade_day") >= start_date)
    if end_date:
        df = df.filter(pl.col("trade_day") <= end_date)
    return df


def run_multi_asset_rotation_backtest(
    req: MultiAssetBacktestRequest,
    *,
    quant_config: QuantStudioConfig | None = None,
    panel_override: pl.DataFrame | None = None,
    benchmark_code: str = "000300.XSHG",
    strategy_id_override: str | None = None,
    universe_id_override: str | None = None,
    oos_split_date: str | None = None,
    risk_free_rate: float = 0.02,
) -> dict[str, Any]:
    """Run ETF momentum rotation or Convertible Bond low-price/momentum rotation."""
    qcfg = quant_config or get_quant_config()
    df = (
        panel_override.clone()
        if panel_override is not None
        else _load_multi_asset_panel(req.asset_class, qcfg, req.start_date, req.end_date)
    )
    if req.symbols:
        want = {s.strip().upper() for s in req.symbols if s.strip()}
        want_6 = {s.split(".")[0] for s in want}
        filtered = df.filter(
            pl.col("instrument_id").cast(pl.Utf8).str.to_uppercase().is_in(list(want))
            | pl.col("instrument_id").cast(pl.Utf8).str.slice(0, 6).is_in(list(want_6))
        )
        if not filtered.is_empty():
            df = filtered
    if df.is_empty():
        raise ValueError(f"Empty panel for {req.asset_class}")

    # Strictly causal: signals for executing at day t's open MUST only use closes up to t-1 (zero 1-day lookahead)
    df = df.sort(["instrument_id", "trade_day"]).with_columns(
        pl.col("close").shift(1).over("instrument_id").alias("prev_close"),
        (
            pl.col("close").shift(1).over("instrument_id")
            / pl.col("close").shift(req.lookback_days + 1).over("instrument_id")
            - 1.0
        ).alias("mom"),
    )
    days = sorted(df["trade_day"].unique().to_list())
    bars_by_day: dict[str, dict[str, dict[str, Any]]] = {}
    for r in df.iter_rows(named=True):
        bars_by_day.setdefault(str(r["trade_day"]), {})[str(r["instrument_id"])] = r

    exec_model: ETFExecutionModel | CBExecutionModel = (
        ETFExecutionModel() if req.asset_class == "cn_etf" else CBExecutionModel()
    )
    ledger = PortfolioLedger(cash=float(req.initial_capital))
    curve: list[dict[str, Any]] = []
    total_trades = 0
    total_stamp_duty = 0.0

    for idx, td in enumerate(days):
        ledger.unlock_t_plus_1()
        day_bars = bars_by_day.get(td, {})
        opens = {
            k: float(v.get("open") or v.get("close"))
            for k, v in day_bars.items()
            if (v.get("open") or v.get("close"))
        }
        closes = {k: float(v["close"]) for k, v in day_bars.items() if v.get("close")}
        if idx >= req.lookback_days + 1 and (idx - req.lookback_days - 1) % req.rebalance_interval == 0:
            # Rank instruments strictly from t-1 features: ETF highest momentum; CB lowest prev_close + momentum
            scored = []
            for inst, b in day_bars.items():
                m = b.get("mom")
                c_prev = b.get("prev_close")
                if c_prev is None or not math.isfinite(float(c_prev)):
                    continue
                if req.asset_class == "cn_etf":
                    if m is not None and math.isfinite(float(m)):
                        scored.append((float(m), inst))
                else:
                    # CB double-low proxy: prefer lower price + positive momentum
                    score = -float(c_prev) + (20.0 * float(m) if (m is not None and math.isfinite(float(m))) else 0.0)
                    scored.append((score, inst))
            scored.sort(reverse=True)
            chosen = [inst for _, inst in scored[: req.top_k]]
            w = 0.95 / max(1, len(chosen))
            intents = [
                TargetIntent(trade_day=td, instrument_id=inst, target_weight=w, reason=f"{req.asset_class}_rot")
                for inst in chosen
            ]
            nav_ref = ledger.mark_to_market(opens)
            fills, _ = exec_model.execute_day(
                intents,
                day_bars,
                {"ledger": ledger, "nav_ref": nav_ref},
                ExecutionContext(trade_day=td, execution_price_mode="next_open"),
            )
            total_trades += len(fills)
            total_stamp_duty += sum(f.stamp_duty for f in fills)

        eq = ledger.mark_to_market(closes)
        curve.append({"trade_day": td, "nav": round(eq / float(req.initial_capital), 6), "positions": len(ledger.positions)})

    from app.quant_studio.backtest_vectorized import compute_backtest_kpis, load_benchmark_returns
    from app.quant_studio.data_provider import QdcDuckDbPanelProvider

    degraded_warnings: list[str] = []
    bench_ret_map = load_benchmark_returns(benchmark_code, days, config=qcfg) if days else {}
    bench_nav = 1.0
    peak_nav = 1.0
    prev_nav = 1.0
    eq_rows: list[dict[str, Any]] = []
    for idx, c in enumerate(curve):
        td = str(c["trade_day"])
        nav_v = float(c["nav"])
        d_ret = (nav_v / prev_nav - 1.0) if (idx > 0 and prev_nav > 1e-12) else 0.0
        prev_nav = nav_v
        b_ret = float(bench_ret_map.get(td, 0.0))
        bench_nav *= 1.0 + b_ret
        peak_nav = max(peak_nav, nav_v)
        dd_v = (nav_v / peak_nav - 1.0) if peak_nav > 1e-12 else 0.0
        eq_rows.append(
            {
                "trade_day": td,
                "equity": round(float(req.initial_capital) * nav_v, 2),
                "cash": 0.0,
                "nav": round(nav_v, 6),
                "benchmark_nav": round(bench_nav, 6),
                "excess_nav": round(nav_v / max(bench_nav, 1e-12), 6),
                "daily_return": round(d_ret, 6),
                "benchmark_return": round(b_ret, 6),
                "drawdown": round(dd_v, 6),
                "turnover": 0.0,
                "gross_exposure": 0.95 if int(c.get("positions") or 0) > 0 else 0.0,
                "holding_count": int(c.get("positions") or 0),
                "positions": int(c.get("positions") or 0),
            }
        )

    eq_df = pl.DataFrame(eq_rows) if eq_rows else pl.DataFrame(schema={"trade_day": pl.Utf8, "nav": pl.Float64})
    empty_trades = pl.DataFrame(
        schema={
            "trade_day": pl.Utf8,
            "instrument_id": pl.Utf8,
            "side": pl.Utf8,
            "filled_qty": pl.Float64,
            "fill_price": pl.Float64,
        }
    )
    empty_blocked = pl.DataFrame(schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "reason": pl.Utf8})

    regime_df: pl.DataFrame | None = None
    if days:
        try:
            prov = QdcDuckDbPanelProvider(qcfg)
            rdf = prov.get_market_regime_series(start_date=days[0], end_date=days[-1])
            if rdf is not None and not rdf.is_empty():
                regime_df = rdf
        except Exception as exc:
            logger.warning(
                "[quant_studio.execution_multi_asset] failed to load market regime series (%s..%s): %s",
                days[0],
                days[-1],
                exc,
            )
            degraded_warnings.append(f"市场温度计五档序列读取降级，本次未生成微观市场环境切片（{exc}）")
            regime_df = None

    std_kpis = compute_backtest_kpis(
        eq_df,
        empty_trades,
        empty_blocked,
        initial_capital=float(req.initial_capital),
        risk_free_rate=float(risk_free_rate),
        strategy_profile="multi_asset",
        oos_split_date=oos_split_date,
        regime_df=regime_df,
    )
    pod_track = "multi_asset_etf" if req.asset_class == "cn_etf" else "multi_asset_cb"
    eff_strategy_id = (strategy_id_override or f"sys_{pod_track}").strip()
    eff_universe_id = (
        universe_id_override or ("ETF_POOL" if req.asset_class == "cn_etf" else "CB_POOL")
    ).strip()

    ma_kpis: dict[str, Any] = dict(std_kpis)
    ma_kpis["sharpe"] = float(std_kpis.get("sharpe_annual") or 0.0)
    ma_kpis["total_trades"] = total_trades
    ma_kpis["trading_days"] = len(days)
    ma_kpis["pod_track_type"] = pod_track
    ma_kpis["asset_class"] = req.asset_class
    ma_kpis["top_k"] = int(req.top_k)
    ma_kpis["lookback_days"] = int(req.lookback_days)
    ma_kpis["rebalance_interval"] = int(req.rebalance_interval)
    if req.symbols:
        ma_kpis["symbols"] = list(req.symbols)
    if degraded_warnings:
        prev_w = ma_kpis.get("degraded_warnings")
        merged_w = list(prev_w) if isinstance(prev_w, list) else []
        for w in degraded_warnings:
            if w not in merged_w:
                merged_w.append(w)
        ma_kpis["degraded_warnings"] = merged_w

    pod_run_id: str | None = None
    if req.persist_as_pod and eq_rows:
        import uuid
        pod_id = f"bt_ma_{req.asset_class}_{uuid.uuid4().hex[:8]}"
        pod_run_id = _persist_hetero_pod_run(
            pod_run_id=pod_id,
            strategy_id=eff_strategy_id,
            strategy_name="ETF 动量轮动子策略" if req.asset_class == "cn_etf" else "可转债双低轮动子策略",
            pod_track_type=pod_track,
            asset_scope=req.asset_class,
            universe_id=eff_universe_id,
            benchmark_code=benchmark_code,
            curve_rows=eq_rows,
            kpis=ma_kpis,
            qcfg=qcfg,
            degraded_warnings=degraded_warnings,
        )

    return {
        "asset_class": req.asset_class,
        "run_id": pod_run_id,
        "pod_run_id": pod_run_id,
        "engine_type": pod_track,
        "strategy_id": eff_strategy_id,
        "strategy_version": "v1",
        "universe_id": eff_universe_id,
        "benchmark_code": benchmark_code,
        "stamp_duty_paid": round(total_stamp_duty, 6),
        "lot_size": 100 if req.asset_class == "cn_etf" else 10,
        "t_plus_0": req.asset_class == "cn_cb",
        "kpis": ma_kpis,
        "curve": curve,
        "equity_curve": eq_rows,
        "degraded_warnings": list(ma_kpis.get("degraded_warnings") or degraded_warnings),
    }


def _load_futures_series(variety: str, qcfg: QuantStudioConfig, start_date: str, end_date: str) -> pl.DataFrame:
    """Load real main contract mapping + contract settle prices + spot basis from read-only QDCData."""
    bars_dir = qcfg.qdc_root / "cn_futures_1d" / "bars" / "full"
    map_p = qcfg.qdc_root / "cn_futures_1m" / "main_map" / "full" / "all.parquet"
    all_files = sorted(bars_dir.glob("*.parquet"))
    y0 = int(start_date[:4]) if start_date and start_date[:4].isdigit() else 1990
    y1 = int(end_date[:4]) if end_date and end_date[:4].isdigit() else 2100
    files = [p for p in all_files if p.stem[:4].isdigit() and y0 <= int(p.stem[:4]) <= y1]
    if not files:
        files = all_files[-2:]
    if not files:
        raise FileNotFoundError(f"No futures bars parquet under {bars_dir}")
    glob_list = "[" + ",".join(f"'{p.as_posix()}'" for p in files) + "]"
    con = duckdb.connect(":memory:")
    try:
        if map_p.exists():
            sql = f"""
            WITH mapped AS (
                SELECT
                    CAST(trade_date AS VARCHAR) AS trade_day,
                    real_contract
                FROM read_parquet('{map_p.as_posix()}')
                WHERE UPPER(cont_symbol) LIKE '{variety.upper()}%'
                  AND CAST(trade_date AS VARCHAR) BETWEEN '{start_date}' AND '{end_date}'
            ),
            bars AS (
                SELECT
                    CAST(trade_date AS VARCHAR) AS trade_day,
                    symbol,
                    COALESCE(settle, close) AS settle_price
                FROM read_parquet({glob_list})
                WHERE UPPER(variety) = '{variety.upper()}'
                  AND COALESCE(settle, close) > 0
            )
            SELECT
                b.trade_day,
                b.symbol AS contract_code,
                b.settle_price,
                (m.real_contract IS NOT NULL AND UPPER(b.symbol) = UPPER(m.real_contract)) AS is_main
            FROM bars b
            LEFT JOIN mapped m ON b.trade_day = m.trade_day
            ORDER BY b.trade_day, is_main DESC, b.symbol
            """
        else:
            sql = f"""
            SELECT
                CAST(trade_date AS VARCHAR) AS trade_day,
                symbol AS contract_code,
                COALESCE(settle, close) AS settle_price,
                TRUE AS is_main
            FROM read_parquet({glob_list})
            WHERE UPPER(variety) = '{variety.upper()}'
              AND COALESCE(settle, close) > 0
            ORDER BY trade_day, symbol
            """
        return pl.from_arrow(con.sql(sql).to_arrow_table())
    finally:
        con.close()


def apply_futures_hedge_to_equity_run(
    req: FuturesHedgeRequest,
    *,
    quant_config: QuantStudioConfig | None = None,
    equity_curve_override: pl.DataFrame | None = None,
    futures_bars_override: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """Attach a dynamic-Beta or fixed-ratio short IF/IH/IC/IM futures hedge to a stock equity curve."""
    qcfg = quant_config or get_quant_config()

    if equity_curve_override is not None:
        eq_df = equity_curve_override.sort("trade_day")
    else:
        run_dir = qcfg.runs_dir / req.run_id
        eq_p = run_dir / "equity.parquet"
        if not eq_p.exists():
            eq_p = run_dir / "equity_curve.parquet"
        if not eq_p.exists():
            raise FileNotFoundError(f"Equity parquet not found for run_id={req.run_id}")
        eq_df = pl.read_parquet(eq_p).sort("trade_day")

    cols = set(eq_df.columns)
    nav_col = "nav" if "nav" in cols else "portfolio_nav"
    bench_col = "benchmark_nav" if "benchmark_nav" in cols else None
    eq_df = eq_df.select(
        pl.col("trade_day").cast(pl.Utf8),
        pl.col(nav_col).cast(pl.Float64).alias("nav"),
        (pl.col(bench_col).cast(pl.Float64) if bench_col else pl.lit(1.0)).alias("bench_nav"),
    ).with_columns(
        (pl.col("nav") / pl.col("nav").shift(1) - 1.0).fill_null(0.0).alias("stock_ret"),
        (pl.col("bench_nav") / pl.col("bench_nav").shift(1) - 1.0).fill_null(0.0).alias("bench_ret"),
    )

    days = eq_df["trade_day"].to_list()
    if len(days) < 5:
        raise ValueError("Insufficient trading days for futures hedging")

    f_df = (
        futures_bars_override.clone()
        if futures_bars_override is not None
        else _load_futures_series(req.variety, qcfg, days[0], days[-1])
    )
    if f_df.is_empty():
        raise FileNotFoundError(f"No futures data found for variety {req.variety} in [{days[0]}, {days[-1]}]")

    # Index contract settle prices per day + pick main contract per day
    settle_by_day_contract: dict[tuple[str, str], float] = {}
    main_contract_by_day: dict[str, tuple[str, float]] = {}
    for r in f_df.iter_rows(named=True):
        td = str(r["trade_day"])
        cc = str(r["contract_code"])
        sp = float(r["settle_price"])
        settle_by_day_contract[(td, cc)] = sp
        if td not in main_contract_by_day or bool(r.get("is_main")):
            main_contract_by_day[td] = (cc, sp)

    f_model = FuturesExecutionModel(variety=req.variety, margin_ratio=req.margin_ratio)
    cap = float(req.initial_capital)
    stock_equity = cap
    futures_cash_pnl = 0.0
    pos: FuturesPosition | None = None
    total_roll_fee = 0.0
    total_trade_fee = 0.0
    total_basis_drag = 0.0
    roll_count = 0

    stock_rets_hist: list[float] = []
    fut_rets_hist: list[float] = []
    hedged_rets: list[float] = []
    prev_main_price: float | None = None
    curve_out: list[dict[str, Any]] = []

    for row in eq_df.iter_rows(named=True):
        td = str(row["trade_day"])
        s_ret = float(row["stock_ret"])
        b_ret = float(row["bench_ret"])
        stock_pnl = stock_equity * s_ret
        stock_equity += stock_pnl

        mc = main_contract_by_day.get(td)
        if mc is None:
            hedged_eq = stock_equity + futures_cash_pnl
            hedged_rets.append(s_ret)
            curve_out.append(
                {
                    "trade_day": td,
                    "unhedged_nav": round(stock_equity / cap, 6),
                    "hedged_nav": round(hedged_eq / cap, 6),
                    "futures_lots": pos.signed_lots if pos else 0,
                    "margin_ratio_used": 0.0,
                }
            )
            continue

        contract_code, settle_px = mc
        f_ret = (settle_px / prev_main_price - 1.0) if (prev_main_price and prev_main_price > 0) else b_ret
        prev_main_price = settle_px

        # Causal rolling Beta strictly using history PRIOR to today
        beta_est = 1.0
        if req.dynamic_beta and len(stock_rets_hist) >= min(req.beta_window, 10):
            sr = np.asarray(stock_rets_hist[-req.beta_window :], dtype=np.float64)
            fr = np.asarray(fut_rets_hist[-req.beta_window :], dtype=np.float64)
            vf = float(np.var(fr))
            if vf > 1e-12:
                beta_est = float(np.clip(np.cov(sr, fr, ddof=0)[0, 1] / vf, 0.2, 2.0))

        old_settle = settle_by_day_contract.get((td, pos.contract_code)) if pos else None
        is_roll = pos is not None and pos.contract_code != contract_code
        tgt_lots = f_model.target_short_lots(stock_equity, settle_px, beta_est, req.hedge_ratio)

        prev_hedged_eq = (stock_equity - stock_pnl) + futures_cash_pnl
        pos, m = f_model.step_day(
            pos=pos,
            target_contract=contract_code,
            target_signed_lots=tgt_lots,
            old_contract_settle=old_settle,
            new_contract_settle=settle_px,
        )
        if is_roll:
            roll_count += 1
        futures_cash_pnl += m["mtm_pnl"] - m["roll_fee"] - m["trade_fee"]
        total_roll_fee += m["roll_fee"]
        total_trade_fee += m["trade_fee"]
        total_basis_drag += m["basis_roll_cost"]

        hedged_eq = stock_equity + futures_cash_pnl
        h_ret = (hedged_eq / prev_hedged_eq - 1.0) if prev_hedged_eq > 1e-9 else 0.0
        hedged_rets.append(h_ret)
        stock_rets_hist.append(s_ret)
        fut_rets_hist.append(f_ret)

        curve_out.append(
            {
                "trade_day": td,
                "unhedged_nav": round(stock_equity / cap, 6),
                "hedged_nav": round(hedged_eq / cap, 6),
                "futures_lots": pos.signed_lots if pos else 0,
                "contract_code": contract_code,
                "margin_ratio_used": round(m["margin_used"] / max(hedged_eq, 1.0), 4),
            }
        )

    sr_all = np.asarray(stock_rets_hist, dtype=np.float64)
    fr_all = np.asarray(fut_rets_hist, dtype=np.float64)
    hr_all = np.asarray(hedged_rets[: len(fr_all)], dtype=np.float64)
    vf_all = float(np.var(fr_all)) if len(fr_all) >= 3 else 0.0
    unhedged_beta = float(np.cov(sr_all, fr_all, ddof=0)[0, 1] / vf_all) if vf_all > 1e-12 else 1.0
    hedged_beta = float(np.cov(hr_all, fr_all, ddof=0)[0, 1] / vf_all) if vf_all > 1e-12 else 0.0

    h_navs = np.array([c["hedged_nav"] for c in curve_out], dtype=np.float64)
    h_tot = float(h_navs[-1] - 1.0)
    h_dd = float(np.min(h_navs / np.maximum.accumulate(h_navs) - 1.0))
    u_tot = float(curve_out[-1]["unhedged_nav"] - 1.0)

    pod_run_id: str | None = None
    if req.persist_as_pod and curve_out:
        import uuid
        pod_id = f"bt_fh_{req.variety.lower()}_{uuid.uuid4().hex[:8]}"
        eq_rows = [
            {
                "trade_day": c["trade_day"],
                "nav": float(c["hedged_nav"]),
                "benchmark_nav": float(c["unhedged_nav"]),
            }
            for c in curve_out
        ]
        ann_h = float((h_navs[-1] ** (252.0 / max(1, len(h_navs)))) - 1.0) if h_navs[-1] > 0 else -1.0
        h_std = float(np.std(hr_all, ddof=1) * math.sqrt(252.0)) if len(hr_all) >= 2 else 0.0
        h_sh = (ann_h / h_std) if h_std > 1e-12 else 0.0
        pod_run_id = _persist_hetero_pod_run(
            pod_run_id=pod_id,
            strategy_id=f"sys_futures_hedge_{req.variety.lower()}",
            strategy_name=f"{req.variety} 期货中性对冲子策略",
            pod_track_type="futures_hedge",
            asset_scope="cn_future",
            universe_id=f"HEDGE_{req.variety}",
            benchmark_code="000300.XSHG",
            curve_rows=eq_rows,
            kpis={
                "total_return": round(h_tot, 6),
                "annual_return": round(ann_h, 6),
                "sharpe_annual": round(h_sh, 4),
                "max_drawdown": round(h_dd, 6),
                "trading_days": len(curve_out),
                "source_run_id": req.run_id,
                "variety": req.variety,
            },
            qcfg=qcfg,
        )

    return {
        "run_id": req.run_id,
        "pod_run_id": pod_run_id,
        "engine_type": "futures_hedge",
        "variety": req.variety,
        "multiplier": f_model.multiplier,
        "hedge_ratio": req.hedge_ratio,
        "dynamic_beta": req.dynamic_beta,
        "summary": {
            "unhedged_total_return": round(u_tot, 6),
            "hedged_total_return": round(h_tot, 6),
            "hedged_max_drawdown": round(h_dd, 6),
            "unhedged_beta": round(unhedged_beta, 4),
            "hedged_beta": round(hedged_beta, 4),
            "roll_count": roll_count,
            "total_futures_fees_yuan": round(total_roll_fee + total_trade_fee, 2),
            "total_basis_roll_drag_yuan": round(total_basis_drag, 2),
        },
        "curve": curve_out,
    }
