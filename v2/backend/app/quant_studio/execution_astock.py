"""A-Share daily high-fidelity ExecutionModel (Contract #4).

Implements realistic CN A-share market microstructure rules:
- T+1 sellable share locking (bought shares unlock on the next trading day)
- 100-share lot size floor rounding on buys (and normal sells; allows full odd-lot liquidation)
- Exact limit-up / limit-down / one-word limit blocking via QDC ``cn_limit_flag``
- Suspension freezing & carry-over
- Ex-dividend cash payout & bonus/conversion share adjustment via ``cn_dividend``
- Daily volume participation cap (default 5%)
- Square-root market impact ``impact_coeff * daily_vol * sqrt(order_amount / ADV)``
- Tiered commission (min 5 RMB), sell-side stamp duty (0.05%), and transfer fee (0.001%)
- Full audit trail of ``OrderFill`` and ``BlockedOrder`` records
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Mapping, Sequence

from app.quant_studio.contracts import (
    AssetClass,
    BlockedOrder,
    ExecutionContext,
    ExecutionModel,
    OrderFill,
    TargetIntent,
)


@dataclass
class PositionLot:
    instrument_id: str
    total_shares: int = 0
    sellable_shares: int = 0
    avg_cost: float = 0.0
    last_price: float = 0.0
    peak_price: float = 0.0


@dataclass
class CorporateAction:
    instrument_id: str
    ex_date: str
    cash_per_share: float = 0.0
    bonus_ratio_per_share: float = 0.0  # (bonus_share + convert_share) / 10.0


@dataclass
class PortfolioLedger:
    cash: float
    positions: dict[str, PositionLot] = field(default_factory=dict)

    def unlock_t_plus_1(self) -> None:
        """Unlock all previously bought shares at pre-market of the next trading day."""
        for pos in self.positions.values():
            pos.sellable_shares = pos.total_shares

    def apply_corporate_actions(
        self,
        actions: Mapping[str, CorporateAction],
        *,
        max_cash_div_price_ratio: float = 0.50,
    ) -> list[dict[str, Any]]:
        """Apply ex-dividend cash payouts and bonus/conversion shares pre-market.

        Guards against corrupted upstream dividend rows where cash_per_share exceeds
        ``max_cash_div_price_ratio`` (default 50%) of the holding's last reference price.
        """
        events: list[dict[str, Any]] = []
        for inst, pos in list(self.positions.items()):
            if pos.total_shares <= 0:
                continue
            act = actions.get(inst)
            if act is None:
                continue
            raw_cps = max(0.0, act.cash_per_share)
            skipped_corrupt_cps: float | None = None
            if (
                raw_cps > 0.0
                and pos.last_price > 0.0
                and raw_cps > pos.last_price * max_cash_div_price_ratio
            ):
                skipped_corrupt_cps = raw_cps
                raw_cps = 0.0
            cash_div = round(pos.total_shares * raw_cps, 4)
            bonus_shares = int(round(pos.total_shares * max(0.0, act.bonus_ratio_per_share)))
            if cash_div > 0.0:
                self.cash += cash_div
            if bonus_shares > 0:
                old_shares = pos.total_shares
                pos.total_shares += bonus_shares
                # Bonus shares on existing pre-ex-date holdings are sellable on ex-date
                pos.sellable_shares += bonus_shares
                if old_shares > 0 and pos.avg_cost > 0:
                    pos.avg_cost = (pos.avg_cost * old_shares) / pos.total_shares
            if cash_div > 0.0 or bonus_shares > 0 or skipped_corrupt_cps is not None:
                ev: dict[str, Any] = {
                    "instrument_id": inst,
                    "ex_date": act.ex_date,
                    "cash_dividend": cash_div,
                    "bonus_shares": bonus_shares,
                }
                if skipped_corrupt_cps is not None:
                    ev["skipped_corrupt_cash_per_share"] = skipped_corrupt_cps
                    ev["ref_price"] = pos.last_price
                events.append(ev)
        return events

    def mark_to_market(self, prices: Mapping[str, float]) -> float:
        """Update last prices (holding prior price when suspended) and return total equity."""
        holdings_val = 0.0
        for inst, pos in self.positions.items():
            if pos.total_shares <= 0:
                continue
            px = prices.get(inst)
            if px is not None and math.isfinite(px) and px > 0:
                pos.last_price = float(px)
                pos.peak_price = max(pos.peak_price, pos.last_price)
            holdings_val += pos.total_shares * pos.last_price
        return self.cash + holdings_val


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _select_exec_price(row: Mapping[str, Any], mode: str) -> float:
    if mode == "next_open":
        px = _safe_float(row.get("open"), 0.0)
        if px > 0:
            return px
    elif mode == "vwap":
        amt = _safe_float(row.get("amount_yuan"), 0.0)
        vol = _safe_float(row.get("volume_shares"), 0.0)
        if amt > 0 and vol > 0:
            return amt / vol
    px = _safe_float(row.get("close"), 0.0)
    return px


def _compute_impact_rate(
    order_amount: float,
    adv_yuan: float,
    daily_vol: float,
    impact_coeff: float,
) -> float:
    if order_amount <= 0 or impact_coeff <= 0:
        return 0.0
    eff_adv = adv_yuan if adv_yuan > 1e-6 else max(order_amount * 20.0, 1e7)
    eff_vol = daily_vol if daily_vol > 1e-6 else 0.02
    raw = impact_coeff * eff_vol * math.sqrt(max(0.0, order_amount / eff_adv))
    return min(0.03, max(0.0, raw))


class AStockExecutionModel:
    """High-fidelity CN A-share execution simulator implementing ``ExecutionModel``."""

    asset_class: AssetClass = AssetClass.CN_STOCK

    def execute_day(
        self,
        intents: Sequence[TargetIntent],
        market_slice: Mapping[str, Mapping[str, Any]],
        portfolio_state: Mapping[str, Any],
        context: ExecutionContext,
    ) -> tuple[list[OrderFill], list[BlockedOrder]]:
        """Execute target intents against today's market slice, mutating ``ledger`` in ``portfolio_state``."""
        ledger: PortfolioLedger = portfolio_state["ledger"]
        nav_ref = float(portfolio_state.get("nav_ref") or ledger.cash)
        frozen_suspended_insts: set[str] = set(portfolio_state.get("frozen_suspended_insts") or ())
        lot_size = max(1, int(context.lot_size))
        fills: list[OrderFill] = []
        blocked: list[BlockedOrder] = []

        # Build target share map from intents (target_weight or target_qty)
        desired_shares: dict[str, int] = {}
        intent_reasons: dict[str, str] = {}
        for it in intents:
            inst = it.instrument_id
            intent_reasons[inst] = it.reason
            if it.target_qty is not None:
                desired_shares[inst] = max(0, int(round(it.target_qty)))
            elif it.target_weight is not None:
                row = market_slice.get(inst)
                px = _select_exec_price(row, context.execution_price_mode) if row else 0.0
                if px <= 0:
                    pos = ledger.positions.get(inst)
                    px = pos.last_price if pos else 0.0
                if px > 0 and it.target_weight > 0:
                    desired_shares[inst] = max(0, int((nav_ref * float(it.target_weight)) / px))
                else:
                    desired_shares[inst] = 0

        # Identify sells (current holdings > desired) and buys (desired > current holdings)
        sell_orders: list[tuple[str, int, bool]] = []  # (inst, qty, is_full_exit)
        buy_orders: list[tuple[str, int]] = []

        all_insts = set(ledger.positions.keys()) | set(desired_shares.keys())
        for inst in sorted(all_insts):
            pos = ledger.positions.get(inst)
            cur_qty = pos.total_shares if pos else 0
            tgt_qty = desired_shares.get(inst, 0)
            if cur_qty > tgt_qty:
                sell_orders.append((inst, cur_qty - tgt_qty, tgt_qty == 0))
            elif tgt_qty > cur_qty:
                buy_orders.append((inst, tgt_qty - cur_qty))

        # ------------------------------------------------------------------
        # Phase 1: Process SELL orders first to release cash
        # ------------------------------------------------------------------
        for inst, req_qty, is_full_exit in sell_orders:
            pos = ledger.positions.get(inst)
            if pos is None or pos.total_shares <= 0:
                continue
            row = market_slice.get(inst)
            if row is None or bool(row.get("is_suspended")):
                if inst in frozen_suspended_insts:
                    # Permanently delisted or >60d suspended holding: do not spam daily retry rows
                    continue
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="sell",
                        requested_qty=float(req_qty),
                        filled_qty=0.0,
                        block_reason="suspended",
                        detail="Stock suspended or missing market bar; sell deferred",
                    )
                )
                continue

            # T+1 sellable check
            sellable = pos.sellable_shares
            if sellable <= 0:
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="sell",
                        requested_qty=float(req_qty),
                        filled_qty=0.0,
                        block_reason="t_plus_1",
                        detail=f"T+1 locked: total={pos.total_shares}, sellable=0",
                    )
                )
                continue

            qty = min(req_qty, sellable)
            if qty < req_qty:
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="sell",
                        requested_qty=float(req_qty),
                        filled_qty=float(qty),
                        block_reason="t_plus_1",
                        detail=f"T+1 partial lock: requested={req_qty}, sellable={sellable}",
                    )
                )

            exec_px = _select_exec_price(row, context.execution_price_mode)
            if exec_px <= 0:
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="sell",
                        requested_qty=float(qty),
                        filled_qty=0.0,
                        block_reason="suspended",
                        detail="Invalid zero execution price",
                    )
                )
                continue

            # Limit-down / one-word limit-down check
            down_limit = _safe_float(row.get("down_limit"), 0.0)
            is_one_word_dn = bool(row.get("is_one_word_limit_down"))
            is_lim_dn = bool(row.get("is_limit_down"))
            at_down_limit = down_limit > 0 and exec_px <= down_limit * (1.0 + 1e-4)
            if is_one_word_dn or (is_lim_dn and at_down_limit):
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="sell",
                        requested_qty=float(qty),
                        filled_qty=0.0,
                        block_reason="one_word_limit" if is_one_word_dn else "limit_down",
                        detail=f"Cannot sell at limit-down price={exec_px:.3f} (down_limit={down_limit:.3f})",
                    )
                )
                continue

            # Volume participation cap
            vol_shares = _safe_float(row.get("volume_shares"), 0.0)
            if vol_shares > 0 and context.max_participation_rate > 0:
                max_part_qty = int(vol_shares * context.max_participation_rate)
                if not is_full_exit or max_part_qty >= lot_size:
                    max_part_qty = (max_part_qty // lot_size) * lot_size
                if qty > max_part_qty:
                    clipped_from = qty
                    qty = max_part_qty
                    blocked.append(
                        BlockedOrder(
                            trade_day=context.trade_day,
                            instrument_id=inst,
                            side="sell",
                            requested_qty=float(clipped_from),
                            filled_qty=float(qty),
                            block_reason="participation_cap",
                            detail=f"Clipped sell to {context.max_participation_rate:.1%} of volume ({vol_shares:.0f} sh)",
                        )
                    )
                    if qty <= 0:
                        continue

            # Partial sell lot rounding (allow full exit of odd-lot remainders)
            if not is_full_exit and qty >= lot_size:
                qty = (qty // lot_size) * lot_size
            elif not is_full_exit and qty < lot_size:
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="sell",
                        requested_qty=float(qty),
                        filled_qty=0.0,
                        block_reason="lot_size",
                        detail=f"Partial sell below 1 lot ({lot_size} sh)",
                    )
                )
                continue

            if qty <= 0:
                continue

            # Market impact + fees
            adv_yuan = _safe_float(row.get("adv_yuan"), _safe_float(row.get("amount_yuan"), 0.0))
            daily_vol = _safe_float(row.get("daily_vol"), 0.02)
            raw_amt = qty * exec_px
            impact_rate = _compute_impact_rate(raw_amt, adv_yuan, daily_vol, context.impact_coeff)
            fill_px = exec_px * (1.0 - impact_rate)
            if down_limit > 0:
                fill_px = max(down_limit, fill_px)
            gross_amt = round(qty * fill_px, 4)
            slippage_cost = round(max(0.0, raw_amt - gross_amt), 4)
            commission = round(max(context.min_commission, gross_amt * context.commission_rate), 4)
            stamp_duty = round(gross_amt * context.stamp_duty_rate, 4)
            transfer_fee = round(gross_amt * context.transfer_fee_rate, 4)

            net_proceeds = gross_amt - commission - stamp_duty - transfer_fee
            ledger.cash += net_proceeds
            pos.total_shares -= qty
            pos.sellable_shares = max(0, pos.sellable_shares - qty)
            pos.last_price = _safe_float(row.get("close"), fill_px)
            if pos.total_shares <= 0:
                ledger.positions.pop(inst, None)

            fills.append(
                OrderFill(
                    trade_day=context.trade_day,
                    instrument_id=inst,
                    side="sell",
                    filled_qty=float(qty),
                    fill_price=round(fill_px, 6),
                    gross_amount=gross_amt,
                    commission=commission,
                    stamp_duty=stamp_duty,
                    transfer_fee=transfer_fee,
                    slippage_cost=slippage_cost,
                    reason=intent_reasons.get(inst, "rebalance_sell"),
                )
            )

        # ------------------------------------------------------------------
        # Phase 2: Process BUY orders using available cash
        # ------------------------------------------------------------------
        for inst, req_qty in buy_orders:
            row = market_slice.get(inst)
            if row is None or bool(row.get("is_suspended")):
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="buy",
                        requested_qty=float(req_qty),
                        filled_qty=0.0,
                        block_reason="suspended",
                        detail="Stock suspended or missing market bar; buy blocked",
                    )
                )
                continue

            exec_px = _select_exec_price(row, context.execution_price_mode)
            if exec_px <= 0:
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="buy",
                        requested_qty=float(req_qty),
                        filled_qty=0.0,
                        block_reason="suspended",
                        detail="Invalid zero execution price",
                    )
                )
                continue

            # Limit-up / one-word limit-up check
            up_limit = _safe_float(row.get("up_limit"), 0.0)
            is_one_word_up = bool(row.get("is_one_word_limit_up"))
            is_lim_up = bool(row.get("is_limit_up"))
            at_up_limit = up_limit > 0 and exec_px >= up_limit * (1.0 - 1e-4)
            if is_one_word_up or (is_lim_up and at_up_limit):
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="buy",
                        requested_qty=float(req_qty),
                        filled_qty=0.0,
                        block_reason="one_word_limit" if is_one_word_up else "limit_up",
                        detail=f"Cannot buy at limit-up price={exec_px:.3f} (up_limit={up_limit:.3f})",
                    )
                )
                continue

            # Lot size floor rounding
            qty = (req_qty // lot_size) * lot_size
            if qty <= 0:
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="buy",
                        requested_qty=float(req_qty),
                        filled_qty=0.0,
                        block_reason="lot_size",
                        detail=f"Requested {req_qty} sh < 1 lot ({lot_size} sh)",
                    )
                )
                continue

            # Volume participation cap
            vol_shares = _safe_float(row.get("volume_shares"), 0.0)
            if vol_shares > 0 and context.max_participation_rate > 0:
                max_part_qty = (int(vol_shares * context.max_participation_rate) // lot_size) * lot_size
                if qty > max_part_qty:
                    clipped_from = qty
                    qty = max_part_qty
                    blocked.append(
                        BlockedOrder(
                            trade_day=context.trade_day,
                            instrument_id=inst,
                            side="buy",
                            requested_qty=float(clipped_from),
                            filled_qty=float(qty),
                            block_reason="participation_cap",
                            detail=f"Clipped buy to {context.max_participation_rate:.1%} of volume ({vol_shares:.0f} sh)",
                        )
                    )
                    if qty <= 0:
                        continue

            adv_yuan = _safe_float(row.get("adv_yuan"), _safe_float(row.get("amount_yuan"), 0.0))
            daily_vol = _safe_float(row.get("daily_vol"), 0.02)

            def _calc_buy_cost(q: int) -> tuple[float, float, float, float, float]:
                raw_a = q * exec_px
                imp = _compute_impact_rate(raw_a, adv_yuan, daily_vol, context.impact_coeff)
                f_px = exec_px * (1.0 + imp)
                if up_limit > 0:
                    f_px = min(up_limit, f_px)
                g_amt = round(q * f_px, 4)
                slip = round(max(0.0, g_amt - raw_a), 4)
                comm = round(max(context.min_commission, g_amt * context.commission_rate), 4)
                tfee = round(g_amt * context.transfer_fee_rate, 4)
                return f_px, g_amt, slip, comm, tfee

            fill_px, gross_amt, slippage_cost, commission, transfer_fee = _calc_buy_cost(qty)
            total_outlay = gross_amt + commission + transfer_fee

            # Cash affordability check
            if total_outlay > ledger.cash:
                orig_qty = qty
                max_afford_px = fill_px * (1.0 + context.commission_rate + context.transfer_fee_rate)
                avail = max(0.0, ledger.cash - context.min_commission)
                qty = (int(avail / max_afford_px) // lot_size) * lot_size if max_afford_px > 0 else 0
                while qty > 0:
                    fill_px, gross_amt, slippage_cost, commission, transfer_fee = _calc_buy_cost(qty)
                    total_outlay = gross_amt + commission + transfer_fee
                    if total_outlay <= ledger.cash + 1e-6:
                        break
                    qty -= lot_size
                blocked.append(
                    BlockedOrder(
                        trade_day=context.trade_day,
                        instrument_id=inst,
                        side="buy",
                        requested_qty=float(orig_qty),
                        filled_qty=float(qty),
                        block_reason="insufficient_cash",
                        detail=f"Cash={ledger.cash:.2f} insufficient for {orig_qty} sh; filled {qty} sh",
                    )
                )
                if qty <= 0:
                    continue

            ledger.cash -= total_outlay
            pos = ledger.positions.get(inst)
            if pos is None:
                # Newly bought shares are NOT sellable today (T+1 lock)
                init_px = _safe_float(row.get("close"), fill_px)
                ledger.positions[inst] = PositionLot(
                    instrument_id=inst,
                    total_shares=qty,
                    sellable_shares=0,
                    avg_cost=fill_px,
                    last_price=init_px,
                    peak_price=max(fill_px, init_px),
                )
            else:
                new_total = pos.total_shares + qty
                pos.avg_cost = (pos.avg_cost * pos.total_shares + fill_px * qty) / max(1, new_total)
                pos.total_shares = new_total
                cur_px = _safe_float(row.get("close"), fill_px)
                pos.last_price = cur_px
                pos.peak_price = max(pos.peak_price, fill_px, cur_px)

            fills.append(
                OrderFill(
                    trade_day=context.trade_day,
                    instrument_id=inst,
                    side="buy",
                    filled_qty=float(qty),
                    fill_price=round(fill_px, 6),
                    gross_amount=gross_amt,
                    commission=commission,
                    stamp_duty=0.0,
                    transfer_fee=transfer_fee,
                    slippage_cost=slippage_cost,
                    reason=intent_reasons.get(inst, "rebalance_buy"),
                )
            )

        return fills, blocked


assert isinstance(AStockExecutionModel(), ExecutionModel)
