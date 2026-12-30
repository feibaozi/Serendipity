"""Strict, static equal-weight basket backtest executor."""

from __future__ import annotations

import json
import hashlib
import math
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from app.backtests.readiness import get_backtest_readiness
from app.backtests.benchmark import (
    DEFAULT_BENCHMARK_CODE,
    default_benchmark_code,
    get_benchmark_coverage,
    list_benchmark_daily_records,
)
from app.backtests.analytics import ANALYTICS_VERSION, analyze_backtest
from app.backtests.execution_rules import (
    evaluate_hard_block_readiness,
    evaluate_limit_event_rules,
    evaluate_order_fill_facts,
    evaluate_order_execution_replay,
    evaluate_order_observations,
)
from app.data_history.trade_calendar import get_open_trade_dates
from app.data_history.stock_limit_events import SOURCE_ID as LIMIT_EVENT_SOURCE_ID, get_limit_fact_coverage
from app.backtests.order_facts import list_order_facts
from app.backtests.order_source_probe import run_order_source_probe
from app.db.connection import get_conn, get_market_db_path, init_db
from app.market_universe.scope import resolve_universe_scope
from app.themes.configuration import (
    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
    _legacy_universe_table_is_empty,
)


STRATEGY_ID = "equal_weight_buy_hold_v1"
VALUATION_POLICY = "carry_forward_last_close"
ENTRY_POLICY = "first_valid_open"
WEIGHT_POLICY = "equal_weight_fixed_target"
RESUME_EXECUTION_POLICY = "resume_open"
END_DATE_POLICY = "mark_unrealized_if_unavailable"
SETTLEMENT_POLICY = "none"
MAX_SETTLEMENT_DAYS = 20
PRICING_MODE = "raw"
SUPPORTED_PRICING_MODES = {"hfq", "raw"}
COST_MODEL = "zero"
SIMPLE_BPS_COST_MODEL = "simple_bps_v1"
SUPPORTED_COST_MODELS = {COST_MODEL, SIMPLE_BPS_COST_MODEL}
MAX_COST_PARAMETER_BPS = 1000.0
EXECUTION_CONSTRAINT_MODEL = "valuation_only"
A_SHARE_FACT_CHECK_CONSTRAINT_MODEL = "a_share_fact_check_v1"
A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL = "a_share_fact_check_v2"
SUPPORTED_EXECUTION_CONSTRAINT_MODELS = {
    EXECUTION_CONSTRAINT_MODEL,
    A_SHARE_FACT_CHECK_CONSTRAINT_MODEL,
    A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL,
}
REBALANCE_FREQUENCY_DEFAULT = "buy_and_hold"
SUPPORTED_REBALANCE_FREQUENCIES = {"buy_and_hold", "weekly", "monthly"}
WEIGHT_MODE_DEFAULT = "equal"
SUPPORTED_WEIGHT_MODES = {"equal", "custom", "market_cap"}
_CODE6_RE = re.compile(r"(\d{6})")


def _extract_code6(raw: Any) -> str:
    text = str(raw or "").strip().upper()
    m = _CODE6_RE.search(text)
    return m.group(1) if m else text


def _resolve_member_weights(
    members: list[dict[str, Any]],
    *,
    weight_mode: str,
    custom_weights: dict[str, float] | None,
    entry_date: str,
    use_qdc: bool,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Resolve normalized target weights summing to 1.0 under equal / custom / market_cap modes.

    Follows ADR-02: if circulating_market_cap is missing for any member under
    ``market_cap`` mode (or market DB is unavailable), falls back to equal weight
    and explicitly records the fallback in metadata/provenance.
    """
    codes = [str(m["stock_code"]) for m in members]
    if not codes:
        return {}, {
            "requested_weight_mode": weight_mode,
            "effective_weight_mode": "equal",
            "fallback_to_equal": False,
            "fallback_reason": None,
            "missing_market_cap_symbols": [],
        }

    equal_w = 1.0 / len(codes)
    equal_map = {c: equal_w for c in codes}

    if weight_mode == "equal":
        return equal_map, {
            "requested_weight_mode": "equal",
            "effective_weight_mode": "equal",
            "fallback_to_equal": False,
            "fallback_reason": None,
            "missing_market_cap_symbols": [],
        }

    if weight_mode == "custom":
        raw_map = custom_weights or {}
        lookup: dict[str, float] = {}
        for k, v in raw_map.items():
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(fv) or fv <= 0.0:
                continue
            lookup[str(k).strip().upper()] = fv
            lookup[_extract_code6(k)] = fv

        matched: dict[str, float] = {}
        for c in codes:
            val = lookup.get(c.strip().upper())
            if val is None:
                val = lookup.get(_extract_code6(c))
            if val is not None and val > 0.0:
                matched[c] = val

        total_w = sum(matched.values())
        if total_w <= 0.0:
            return equal_map, {
                "requested_weight_mode": "custom",
                "effective_weight_mode": "equal",
                "fallback_to_equal": True,
                "fallback_reason": "no_positive_custom_weights_matched",
                "missing_market_cap_symbols": [],
            }
        normalized = {c: (matched.get(c, 0.0) / total_w) for c in codes}
        return normalized, {
            "requested_weight_mode": "custom",
            "effective_weight_mode": "custom",
            "fallback_to_equal": False,
            "fallback_reason": None,
            "matched_symbol_count": len(matched),
            "zero_weight_symbols": [c for c in codes if normalized[c] <= 0.0],
            "missing_market_cap_symbols": [],
        }

    # weight_mode == "market_cap"
    market_db = get_market_db_path(configured_only=True) if use_qdc else None
    if market_db is None or not market_db.is_file():
        return equal_map, {
            "requested_weight_mode": "market_cap",
            "effective_weight_mode": "equal",
            "fallback_to_equal": True,
            "fallback_reason": "qdc_market_store_unavailable_adr02",
            "missing_market_cap_symbols": list(codes),
        }

    from app.platform_data.market_store import connect_ro

    codes6 = [_extract_code6(c) for c in codes]
    unique_c6 = sorted(set(codes6))
    cap_by_code6: dict[str, float] = {}
    conn = connect_ro(market_db)
    try:
        ph = ",".join("?" for _ in unique_c6)
        id_rows = conn.execute(
            f"""
            SELECT instrument_id, code6
            FROM instrument_identity
            WHERE code6 IN ({ph}) AND is_a_share = 1
            ORDER BY publication_id DESC
            """,
            unique_c6,
        ).fetchall()
        c6_to_iid: dict[str, str] = {}
        for r in id_rows:
            c6 = str(r["code6"])
            if c6 not in c6_to_iid:
                c6_to_iid[c6] = str(r["instrument_id"])
        iids = list(c6_to_iid.values())
        if iids:
            iph = ",".join("?" for _ in iids)
            val_rows = conn.execute(
                f"""
                SELECT v.instrument_id, v.circulating_market_cap
                FROM stock_valuation_daily v
                INNER JOIN (
                    SELECT instrument_id, MAX(trade_day) AS max_day
                    FROM stock_valuation_daily
                    WHERE instrument_id IN ({iph})
                      AND trade_day <= ?
                      AND circulating_market_cap IS NOT NULL
                      AND circulating_market_cap > 0
                    GROUP BY instrument_id
                ) latest ON v.instrument_id = latest.instrument_id AND v.trade_day = latest.max_day
                ORDER BY v.publication_id DESC
                """,
                [*iids, entry_date[:10]],
            ).fetchall()
            iid_to_cap: dict[str, float] = {}
            for r in val_rows:
                iid = str(r["instrument_id"])
                if iid not in iid_to_cap and r["circulating_market_cap"] is not None:
                    cap_val = float(r["circulating_market_cap"])
                    if math.isfinite(cap_val) and cap_val > 0.0:
                        iid_to_cap[iid] = cap_val
            for c6, iid in c6_to_iid.items():
                if iid in iid_to_cap:
                    cap_by_code6[c6] = iid_to_cap[iid]
    finally:
        conn.close()

    missing = [c for c in codes if _extract_code6(c) not in cap_by_code6]
    if missing:
        return equal_map, {
            "requested_weight_mode": "market_cap",
            "effective_weight_mode": "equal",
            "fallback_to_equal": True,
            "fallback_reason": "missing_circulating_market_cap_adr02",
            "missing_market_cap_symbols": missing,
        }

    total_cap = sum(cap_by_code6[_extract_code6(c)] for c in codes)
    if total_cap <= 0.0:
        return equal_map, {
            "requested_weight_mode": "market_cap",
            "effective_weight_mode": "equal",
            "fallback_to_equal": True,
            "fallback_reason": "non_positive_total_market_cap_adr02",
            "missing_market_cap_symbols": list(codes),
        }

    normalized = {c: cap_by_code6[_extract_code6(c)] / total_cap for c in codes}
    return normalized, {
        "requested_weight_mode": "market_cap",
        "effective_weight_mode": "market_cap",
        "fallback_to_equal": False,
        "fallback_reason": None,
        "missing_market_cap_symbols": [],
        "as_of_entry_date": entry_date[:10],
        "source": "qdc_market.sqlite:stock_valuation_daily.circulating_market_cap",
    }


def _compute_stock_max_drawdown_pct(
    stock_code: str,
    entry_date: str | None,
    entry_price: float | None,
    open_dates: list[str],
    prices: dict[tuple[str, str], dict[str, Any]],
) -> float | None:
    """Compute a single stock's peak-to-trough max drawdown % (<= 0.0) over its holding window."""
    if not entry_date or entry_price is None or entry_price <= 0.0 or not open_dates:
        return None
    peak = float(entry_price)
    last_close = float(entry_price)
    min_dd = 0.0
    for td in open_dates:
        if td < entry_date:
            continue
        row = prices.get((stock_code, td))
        close_val = row.get("close") if row else None
        if close_val is not None:
            try:
                cv = float(close_val)
                if math.isfinite(cv) and cv > 0.0:
                    last_close = cv
            except (TypeError, ValueError):
                pass
        if last_close > peak:
            peak = last_close
        if peak > 0.0:
            dd = (last_close / peak - 1.0) * 100.0
            if dd < min_dd:
                min_dd = dd
    return round(min_dd, 4)


def _enrich_positions_and_summary_contributions(
    positions: list[dict[str, Any]],
    summary: dict[str, Any],
    *,
    open_dates: list[str],
    prices: dict[tuple[str, str], dict[str, Any]],
    benchmark_return_pct: float | None,
    weight_mode: str,
    weight_resolution: dict[str, Any],
) -> None:
    """Attach per-stock contribution_pct, stock_max_drawdown_pct, excess_vs_benchmark_pct to positions & summary."""
    contributions: list[dict[str, Any]] = []
    for pos in positions:
        code = str(pos.get("stock_code") or "")
        weight = float(pos.get("weight") or 0.0)
        ret_pct = float(pos.get("return_pct") or 0.0)
        contrib_pct = round(weight * ret_pct, 4)
        stock_mdd = _compute_stock_max_drawdown_pct(
            code,
            str(pos.get("actual_entry_date") or "") or None,
            float(pos["entry_price"]) if pos.get("entry_price") is not None else None,
            open_dates,
            prices,
        )
        excess_pct = (
            round(ret_pct - float(benchmark_return_pct), 4)
            if benchmark_return_pct is not None and math.isfinite(float(benchmark_return_pct))
            else None
        )
        pos["contribution_pct"] = contrib_pct
        pos["stock_max_drawdown_pct"] = stock_mdd
        pos["excess_vs_benchmark_pct"] = excess_pct
        contributions.append(
            {
                "stock_code": code,
                "canonical_name": pos.get("canonical_name"),
                "weight": round(weight, 6),
                "return_pct": round(ret_pct, 4),
                "contribution_pct": contrib_pct,
                "stock_max_drawdown_pct": stock_mdd,
                "excess_vs_benchmark_pct": excess_pct,
                "actual_entry_date": pos.get("actual_entry_date"),
                "actual_exit_date": pos.get("actual_exit_date"),
                "is_stale_mark": int(pos.get("is_stale_mark") or 0),
            }
        )

    contributions.sort(key=lambda item: float(item["contribution_pct"]), reverse=True)
    positive_count = sum(1 for item in contributions if float(item["return_pct"]) > 0.0)
    total_count = len(contributions)

    summary["weight_mode"] = weight_mode
    summary["effective_weight_mode"] = weight_resolution.get("effective_weight_mode", "equal")
    summary["weight_resolution"] = weight_resolution
    summary["stock_contributions"] = contributions
    summary["top_contributor"] = contributions[0] if contributions else None
    summary["worst_detractor"] = contributions[-1] if contributions else None
    summary["positive_stock_count"] = positive_count
    summary["total_stock_count"] = total_count
    summary["stock_win_rate_pct"] = (
        round(positive_count / total_count * 100.0, 2) if total_count > 0 else None
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_prices(snapshot_id: str, start_date: str, end_date: str) -> tuple[list[str], dict[tuple[str, str], dict[str, Any]]]:
    conn = get_conn()
    try:
        open_dates = [
            str(row["trade_date"])
            for row in conn.execute(
                "SELECT DISTINCT trade_date FROM trade_calendar_v2 "
                "WHERE market='CN_A_SHARE' AND is_open=1 AND trade_date>=? AND trade_date<=? "
                "ORDER BY trade_date",
                (start_date, end_date),
            ).fetchall()
        ]
        rows = conn.execute(
            """
            WITH included AS (
                SELECT stock_code
                FROM market_universe_member_v2
                WHERE snapshot_id=? AND is_included=1 AND is_tradable=1
            ), ranked AS (
            SELECT d.stock_code, d.trade_date, d.open, d.high, d.low, d.close,
                   d.pre_close, d.pct_change, d.quality_status, d.source_id,
                       ROW_NUMBER() OVER (
                           PARTITION BY d.stock_code, d.trade_date
                           ORDER BY CASE LOWER(COALESCE(d.quality_status, 'unknown'))
                               WHEN 'verified' THEN 0 WHEN 'passed' THEN 1 WHEN 'ok' THEN 2
                               WHEN 'warning' THEN 3 WHEN 'degraded' THEN 4 ELSE 5 END,
                               d.fetched_at DESC, d.source_id ASC
                       ) AS row_rank
                FROM stock_daily_v2 d
                JOIN included i ON i.stock_code=d.stock_code
                WHERE d.trade_date>=? AND d.trade_date<=?
            )
            SELECT stock_code, trade_date, open, high, low, close, pre_close,
                   pct_change, quality_status, source_id
            FROM ranked
            WHERE row_rank=1
              AND (open IS NOT NULL OR close IS NOT NULL)
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
            """,
            (snapshot_id, start_date, end_date),
        ).fetchall()
    finally:
        conn.close()
    return open_dates, {(str(row["stock_code"]), str(row["trade_date"])): dict(row) for row in rows}


def _load_limit_events(start_date: str, end_date: str) -> list[dict[str, Any]]:
    """Load dated limit facts once so rule and order audits share evidence."""

    init_db()
    conn = get_conn()
    try:
        return [
            dict(row)
            for row in conn.execute(
                """
            SELECT trade_date, stock_code, limit_type, pct_change, first_time,
                       open_times, last_time, source_id, quality_status
                FROM stock_limit_event_v2
                WHERE trade_date>=? AND trade_date<=?
                ORDER BY trade_date, stock_code
                """,
                (start_date, end_date),
            ).fetchall()
        ]
    finally:
        conn.close()


def _load_limit_rule_audit(start_date: str, end_date: str) -> dict[str, Any]:
    """Load only dated limit facts and master facts available by each event date."""

    events = _load_limit_events(start_date, end_date)
    conn = get_conn()
    try:
        codes = sorted({str(event["stock_code"]) for event in events})
        master_rows: list[dict[str, Any]] = []
        if codes:
            placeholders = ",".join("?" for _ in codes)
            master_rows = [
                dict(row)
                for row in conn.execute(
                    f"""
                    SELECT stock_code, board, is_st, list_date, updated_at
                    FROM stock_master_v2
                    WHERE stock_code IN ({placeholders})
                    """,
                    codes,
                ).fetchall()
            ]
    finally:
        conn.close()

    master_facts = {
        str(row["stock_code"]): {
            "board": row.get("board"),
            "is_st": row.get("is_st"),
            "list_date": row.get("list_date"),
            "available_as_of": row.get("updated_at"),
        }
        for row in master_rows
    }
    listing_dates = [
        str(fact.get("list_date"))[:10]
        for fact in master_facts.values()
        if fact.get("list_date")
    ]
    calendar_start = min([start_date, *listing_dates]) if listing_dates else start_date
    calendar_dates = get_open_trade_dates(calendar_start, end_date)
    return evaluate_limit_event_rules(
        events,
        master_facts=master_facts,
        calendar_dates=calendar_dates,
    )


def _apply_execution_constraints_v2(
    positions: list[dict[str, Any]],
    curve: list[dict[str, Any]],
    open_dates: list[str],
    *,
    limit_status: dict[tuple[str, str], dict[str, Any]],
    suspensions: dict[tuple[str, str], bool],
    st_flags: dict[tuple[str, str], bool],
    publication_ids: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """QDC real-fact A-share constraint audit (a_share_fact_check_v2).

    Consumes stock_limit_status (close_limit_up/down, touched_up/down),
    stock_suspend, and stock_st directly from qdc_market.sqlite without any
    9.8% return-proxy heuristics or future data leakage.
    """
    if not open_dates:
        return positions, curve, {
            "model": A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL,
            "status": "blocked",
            "execution_policy": "mark_unrealized_on_constraint",
            "reason": "no_open_trading_date",
            "proxy_threshold_used": False,
            "future_data_used": False,
        }

    final_date = open_dates[-1]
    updated_positions: list[dict[str, Any]] = []
    audit_events: list[dict[str, Any]] = []
    t_plus_one_blocked = 0
    real_limit_up_days = 0
    real_limit_down_days = 0
    broken_board_days = 0
    suspended_days = 0
    st_position_count = 0
    entry_constrained_count = 0
    exit_constrained_count = 0
    stale_position_count = 0

    for position in positions:
        item = dict(position)
        code = str(item.get("stock_code") or "")
        entered_date = str(item.get("actual_entry_date") or "")
        exited_date = str(item.get("actual_exit_date") or final_date)
        reasons: list[str] = []

        if entered_date == final_date:
            item["is_realizable"] = 0
            item["exit_valuation_method"] = "mark_to_market_t_plus_one"
            reasons.append("t_plus_one_exit_blocked")
            t_plus_one_blocked += 1
            audit_events.append({
                "trade_date": final_date,
                "stock_code": code,
                "side": "exit",
                "constraint_type": "t_plus_one_exit_blocked",
                "detail": "T+1 rule prevents selling on entry trade date",
            })

        if int(item.get("is_stale_mark") or 0):
            stale_position_count += 1

        # Entry day real constraints
        entry_lim = limit_status.get((code, entered_date)) or {}
        entry_susp = bool(suspensions.get((code, entered_date))) or (
            str(entry_lim.get("trading_state") or "").lower() in {"suspended", "halted"}
        )
        entry_lim_up = bool(entry_lim.get("close_limit_up"))
        if entry_susp:
            reasons.append("entry_suspended")
            entry_constrained_count += 1
            audit_events.append({
                "trade_date": entered_date,
                "stock_code": code,
                "side": "entry",
                "constraint_type": "entry_suspended",
                "detail": "QDC stock_suspend / trading_state indicates suspension on entry day",
            })
        elif entry_lim_up:
            reasons.append("entry_limit_up_observed")
            entry_constrained_count += 1
            audit_events.append({
                "trade_date": entered_date,
                "stock_code": code,
                "side": "entry",
                "constraint_type": "entry_limit_up_observed",
                "detail": f"QDC stock_limit_status close_limit_up=1 (pct_chg={entry_lim.get('pct_chg')})",
            })

        # Exit day real constraints
        exit_lim = limit_status.get((code, final_date)) or {}
        exit_susp = bool(suspensions.get((code, final_date))) or (
            str(exit_lim.get("trading_state") or "").lower() in {"suspended", "halted"}
        )
        exit_lim_dn = bool(exit_lim.get("close_limit_down"))
        if exit_susp:
            item["is_realizable"] = 0
            reasons.append("exit_suspended")
            exit_constrained_count += 1
            audit_events.append({
                "trade_date": final_date,
                "stock_code": code,
                "side": "exit",
                "constraint_type": "exit_suspended",
                "detail": "QDC stock_suspend / trading_state indicates suspension on exit day",
            })
        elif exit_lim_dn:
            item["is_realizable"] = 0
            reasons.append("exit_limit_down_observed")
            exit_constrained_count += 1
            audit_events.append({
                "trade_date": final_date,
                "stock_code": code,
                "side": "exit",
                "constraint_type": "exit_limit_down_observed",
                "detail": f"QDC stock_limit_status close_limit_down=1 (pct_chg={exit_lim.get('pct_chg')})",
            })

        # Holding window real ST / suspension / limit observations
        saw_st = False
        for td in open_dates:
            if td < entered_date:
                continue
            if st_flags.get((code, td)):
                saw_st = True
            lim = limit_status.get((code, td)) or {}
            is_susp_day = bool(suspensions.get((code, td))) or (
                str(lim.get("trading_state") or "").lower() in {"suspended", "halted"}
            )
            if is_susp_day:
                suspended_days += 1
                if td != entered_date and td != final_date:
                    audit_events.append({
                        "trade_date": td,
                        "stock_code": code,
                        "side": "hold",
                        "constraint_type": "holding_suspended",
                        "detail": "Suspended during holding window; mark carried forward",
                    })
            if lim.get("close_limit_up"):
                real_limit_up_days += 1
            if lim.get("close_limit_down"):
                real_limit_down_days += 1
            if lim.get("touched_up") and not lim.get("close_limit_up"):
                broken_board_days += 1

        if saw_st:
            st_position_count += 1
            reasons.append("st_interval_active")
            audit_events.append({
                "trade_date": entered_date,
                "stock_code": code,
                "side": "hold",
                "constraint_type": "st_interval_active",
                "detail": "QDC stock_st interval active during holding window",
            })

        item["execution_constraint_reasons"] = sorted(set(reasons))
        if any(r in {"t_plus_one_exit_blocked", "exit_suspended", "exit_limit_down_observed", "entry_suspended"} for r in reasons):
            item["execution_constraint_status"] = "blocked"
        elif reasons:
            item["execution_constraint_status"] = "warning"
        else:
            item["execution_constraint_status"] = "passed"
        updated_positions.append(item)

    stale_mark_count = sum(int(point.get("stale_mark_count") or 0) for point in curve)
    has_constraints = bool(
        t_plus_one_blocked
        or entry_constrained_count
        or exit_constrained_count
        or suspended_days
        or stale_mark_count
    )
    overall_status = "partial" if has_constraints else "passed"
    return updated_positions, curve, {
        "model": A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL,
        "status": overall_status,
        "execution_policy": "qdc_real_fact_constraint_audit",
        "source": "qdc/qdc_market.sqlite",
        "publication_ids": publication_ids or {},
        "proxy_threshold_used": False,
        "future_data_used": False,
        "t_plus_one": {
            "status": "blocked" if t_plus_one_blocked else "passed",
            "blocked_position_count": t_plus_one_blocked,
            "rule": "entry_date must be earlier than the requested exit date for a realizable sell",
        },
        "suspension": {
            "status": "partial" if (suspended_days or stale_mark_count) else "passed",
            "suspended_day_count": suspended_days,
            "stale_mark_count": stale_mark_count,
            "stale_position_count": stale_position_count,
            "source": "qdc_market.stock_suspend + stock_limit_status",
        },
        "st_risk": {
            "status": "warning" if st_position_count else "passed",
            "st_position_count": st_position_count,
            "source": "qdc_market.stock_st",
        },
        "limit_events": {
            "status": "passed",
            "real_limit_up_days": real_limit_up_days,
            "real_limit_down_days": real_limit_down_days,
            "broken_board_days": broken_board_days,
            "possible_up_count": real_limit_up_days,
            "possible_down_count": real_limit_down_days,
            "entry_constrained_count": entry_constrained_count,
            "exit_constrained_count": exit_constrained_count,
            "source": "qdc_market.stock_limit_status",
        },
        "audit_event_count": len(audit_events),
        "audit_events": audit_events[:200],
        "missing_authoritative_facts": [],
    }


def _apply_execution_constraints(
    positions: list[dict[str, Any]],
    curve: list[dict[str, Any]],
    open_dates: list[str],
    prices: dict[tuple[str, str], dict[str, Any]],
    *,
    execution_constraint_model: str,
    qdc_limit_status: dict[tuple[str, str], dict[str, Any]] | None = None,
    qdc_suspensions: dict[tuple[str, str], bool] | None = None,
    qdc_st_flags: dict[tuple[str, str], bool] | None = None,
    qdc_publication_ids: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Add auditable execution facts without changing mark-to-market values."""

    if execution_constraint_model == A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL:
        return _apply_execution_constraints_v2(
            positions,
            curve,
            open_dates,
            limit_status=qdc_limit_status or {},
            suspensions=qdc_suspensions or {},
            st_flags=qdc_st_flags or {},
            publication_ids=qdc_publication_ids,
        )
    if execution_constraint_model == EXECUTION_CONSTRAINT_MODEL:
        return positions, curve, {
            "model": EXECUTION_CONSTRAINT_MODEL,
            "status": "not_checked",
            "execution_policy": "valuation_only",
            "t_plus_one": {"status": "not_checked", "blocked_position_count": 0},
            "suspension": {"status": "not_checked", "stale_mark_count": 0},
            "limit_events": {"status": "not_checked", "possible_up_count": 0, "possible_down_count": 0},
            "missing_authoritative_facts": [],
            "future_data_used": False,
        }
    if execution_constraint_model != A_SHARE_FACT_CHECK_CONSTRAINT_MODEL:
        raise ValueError(f"Unsupported execution_constraint_model: {execution_constraint_model}")

    if not open_dates:
        return positions, curve, {
            "model": A_SHARE_FACT_CHECK_CONSTRAINT_MODEL,
            "status": "blocked",
            "execution_policy": "mark_unrealized_on_constraint",
            "reason": "no_open_trading_date",
            "future_data_used": False,
        }

    final_date = open_dates[-1]
    updated_positions: list[dict[str, Any]] = []
    t_plus_one_blocked = 0
    possible_limit_up = 0
    possible_limit_down = 0
    stale_position_count = 0
    for position in positions:
        item = dict(position)
        code = str(item.get("stock_code") or "")
        entered_date = str(item.get("actual_entry_date") or "")
        reasons: list[str] = []
        if entered_date == final_date:
            item["is_realizable"] = 0
            item["execution_constraint_status"] = "blocked"
            item["execution_constraint_reasons"] = ["t_plus_one_exit_blocked"]
            item["exit_valuation_method"] = "mark_to_market_t_plus_one"
            reasons.append("t_plus_one_exit_blocked")
            t_plus_one_blocked += 1
        else:
            item["execution_constraint_status"] = "passed"
            item["execution_constraint_reasons"] = []
        if int(item.get("is_stale_mark") or 0):
            stale_position_count += 1
        for trade_date in open_dates:
            row = prices.get((code, trade_date)) or {}
            pct_change = row.get("pct_change")
            try:
                pct_change_value = float(pct_change) if pct_change is not None else None
            except (TypeError, ValueError):
                pct_change_value = None
            if pct_change_value is not None and pct_change_value >= 9.8:
                possible_limit_up += 1
            if pct_change_value is not None and pct_change_value <= -9.8:
                possible_limit_down += 1
        updated_positions.append(item)

    stale_mark_count = sum(int(point.get("stale_mark_count") or 0) for point in curve)
    limit_fact_status = "partial"
    t_plus_one_status = "blocked" if t_plus_one_blocked else "passed"
    overall_status = "partial" if t_plus_one_blocked or stale_mark_count or limit_fact_status == "partial" else "passed"
    return updated_positions, curve, {
        "model": A_SHARE_FACT_CHECK_CONSTRAINT_MODEL,
        "status": overall_status,
        "execution_policy": "mark_unrealized_on_constraint",
        "t_plus_one": {
            "status": t_plus_one_status,
            "blocked_position_count": t_plus_one_blocked,
            "rule": "entry_date must be earlier than the requested exit date for a realizable sell",
        },
        "suspension": {
            "status": "partial" if stale_mark_count else "passed",
            "stale_mark_count": stale_mark_count,
            "stale_position_count": stale_position_count,
            "rule": "missing close is marked with the last valid close and is not treated as an executable exit",
        },
        "limit_events": {
            "status": limit_fact_status,
            "possible_up_count": possible_limit_up,
            "possible_down_count": possible_limit_down,
            "source": "stock_daily_v2.pct_change",
            "rule": "9.8% threshold is a warning proxy only; board/ST-specific limit facts are not available in this slice",
        },
        "missing_authoritative_facts": ["board_specific_limit_rule", "st_specific_limit_rule"],
        "future_data_used": False,
    }


def _build_zero_valuation(
    members: list[dict[str, Any]],
    open_dates: list[str],
    prices: dict[tuple[str, str], dict[str, Any]],
    *,
    member_weights: dict[str, float] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Build V1 delayed-entry positions and a daily carry-forward curve."""

    if not members or not open_dates:
        return [], [], {"initial_capital": 1.0, "final_portfolio_value": 1.0}
    default_weight = 1.0 / len(members)
    state: dict[str, dict[str, Any]] = {
        str(member["stock_code"]): {
            "member": member,
            "target_weight": float(member_weights.get(str(member["stock_code"]), default_weight)) if member_weights else default_weight,
            "actual_entry_date": None,
            "entry_close": None,
            "entry_source_id": None,
            "entry_quality_status": None,
            "last_close": None,
            "last_close_date": None,
        }
        for member in members
    }
    curve: list[dict[str, Any]] = []
    previous_value = 1.0
    for trade_date in open_dates:
        portfolio_value = 0.0
        cash_value = 0.0
        invested_value = 0.0
        actual_price_count = 0
        stale_mark_count = 0
        delayed_entry_count = 0
        for code, item in state.items():
            row = prices.get((code, trade_date))
            if item["actual_entry_date"] is None:
                open_value = row.get("open") if row else None
                if open_value is None:
                    cash_value += item["target_weight"]
                    delayed_entry_count += 1
                    portfolio_value += item["target_weight"]
                    continue
                item["actual_entry_date"] = trade_date
                item["entry_close"] = float(open_value)
                item["entry_source_id"] = str(row.get("source_id") or "")
                item["entry_quality_status"] = str(row.get("quality_status") or "unknown")
                if row.get("close") is not None:
                    item["last_close"] = float(row["close"])
                    item["last_close_date"] = trade_date
                    actual_price_count += 1
                else:
                    item["last_close"] = float(open_value)
                    item["last_close_date"] = trade_date
                    stale_mark_count += 1
                position_value = item["target_weight"] * float(item["last_close"]) / float(item["entry_close"])
                invested_value += position_value
                portfolio_value += position_value
                continue

            close_value = row.get("close") if row else None
            if close_value is not None:
                item["last_close"] = float(close_value)
                item["last_close_date"] = trade_date
                actual_price_count += 1
            elif item["last_close"] is not None:
                stale_mark_count += 1
            current_value = float(item["last_close"] or item["entry_close"])
            position_value = item["target_weight"] * current_value / float(item["entry_close"])
            invested_value += position_value
            portfolio_value += position_value

        daily_return_pct = (portfolio_value / previous_value - 1.0) * 100.0
        curve.append(
            {
                "trade_date": trade_date,
                "portfolio_value": portfolio_value,
                "cash_value": cash_value,
                "invested_value": invested_value,
                "daily_return_pct": daily_return_pct,
                "actual_price_count": actual_price_count,
                "stale_mark_count": stale_mark_count,
                "delayed_entry_count": delayed_entry_count,
                "unrealized_position_count": stale_mark_count,
                "quality_status": "partial" if stale_mark_count else "passed",
            }
        )
        previous_value = portfolio_value

    final_date = open_dates[-1]
    positions: list[dict[str, Any]] = []
    for code, item in state.items():
        if item["actual_entry_date"] is None:
            continue
        final_row = prices.get((code, final_date))
        final_close = final_row.get("close") if final_row else None
        is_stale = final_close is None
        exit_close = float(final_close) if final_close is not None else float(item["last_close"])
        exit_date = final_date if not is_stale else item["last_close_date"]
        return_pct = (exit_close / float(item["entry_close"]) - 1.0) * 100.0
        source_ids = {str(item["entry_source_id"] or "")}
        if final_row and final_row.get("source_id"):
            source_ids.add(str(final_row["source_id"]))
        positions.append(
            {
                "stock_code": code,
                "canonical_name": item["member"].get("canonical_name"),
                "weight": item["target_weight"],
                "entry_price": float(item["entry_close"]),
                "exit_price": exit_close,
                "entry_close": float(item["entry_close"]),
                "exit_close": exit_close,
                "return_pct": return_pct,
                "entry_quality_status": item["entry_quality_status"],
                "exit_quality_status": str(final_row.get("quality_status") if final_row else "stale_mark"),
                "source_ids": sorted(source_ids - {""}),
                "actual_entry_date": item["actual_entry_date"],
                "actual_exit_date": exit_date,
                "entry_valuation_method": "actual_open",
                "exit_valuation_method": "actual_close" if not is_stale else "carry_forward_last_close",
                "is_stale_mark": int(is_stale),
                "is_realizable": int(not is_stale),
            }
        )
    summary = {
        "initial_capital": 1.0,
        "final_portfolio_value": curve[-1]["portfolio_value"] if curve else 1.0,
        "final_cash_value": curve[-1]["cash_value"] if curve else 1.0,
        "final_invested_value": curve[-1]["invested_value"] if curve else 0.0,
        "gross_return_pct": ((curve[-1]["portfolio_value"] if curve else 1.0) - 1.0) * 100.0,
        "mean_stock_return_pct": (
            sum(item["return_pct"] for item in positions) / len(positions) if positions else 0.0
        ),
        "winner_count": sum(item["return_pct"] > 0 for item in positions),
        "loser_count": sum(item["return_pct"] < 0 for item in positions),
        "flat_count": sum(item["return_pct"] == 0 for item in positions),
        "stale_mark_position_count": sum(item["is_stale_mark"] for item in positions),
        "delayed_entry_count": sum(item["actual_entry_date"] != open_dates[0] for item in positions),
        "unentered_member_count": len(members) - len(positions),
        "weighting": "equal_weight_fixed_target",
        "cost_model": "zero",
        "net_return_pct": ((curve[-1]["portfolio_value"] if curve else 1.0) - 1.0) * 100.0,
        "cost_summary": {
            "cost_model": "zero",
            "buy_cost_bps": 0.0,
            "sell_cost_bps": 0.0,
            "slippage_bps": 0.0,
            "total_cost_value": 0.0,
            "gross_return_pct": ((curve[-1]["portfolio_value"] if curve else 1.0) - 1.0) * 100.0,
            "net_return_pct": ((curve[-1]["portfolio_value"] if curve else 1.0) - 1.0) * 100.0,
            "cost_impact_pct": 0.0,
            "calculation_note": "零成本模型不扣除交易费用或滑点。",
        },
    }
    return positions, curve, summary


def _build_simple_bps_valuation(
    members: list[dict[str, Any]],
    open_dates: list[str],
    prices: dict[tuple[str, str], dict[str, Any]],
    *,
    buy_cost_bps: float,
    sell_cost_bps: float,
    slippage_bps: float,
    member_weights: dict[str, float] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Build a transparent normalized basket with configurable BPS frictions.

    This is an assumption model, not a claim about statutory A-share rates. Buy
    fees are deducted from each target allocation, slippage changes the
    execution price, and sell fees/slippage are charged only when the final
    close is an executable observation. Missing final closes remain unrealized.
    """

    if not members or not open_dates:
        return [], [], {
            "initial_capital": 1.0,
            "final_portfolio_value": 1.0,
            "gross_return_pct": 0.0,
            "net_return_pct": 0.0,
            "cost_model": SIMPLE_BPS_COST_MODEL,
        }

    buy_rate = float(buy_cost_bps) / 10000.0
    sell_rate = float(sell_cost_bps) / 10000.0
    slippage_rate = float(slippage_bps) / 10000.0
    default_weight = 1.0 / len(members)
    state: dict[str, dict[str, Any]] = {
        str(member["stock_code"]): {
            "member": member,
            "target_weight": float(member_weights.get(str(member["stock_code"]), default_weight)) if member_weights else default_weight,
            "actual_entry_date": None,
            "raw_entry_price": None,
            "execution_entry_price": None,
            "units": 0.0,
            "entry_fee_value": 0.0,
            "entry_slippage_value": 0.0,
            "entry_source_id": None,
            "entry_quality_status": None,
            "last_close": None,
            "last_close_date": None,
        }
        for member in members
    }
    curve: list[dict[str, Any]] = []
    previous_value = 1.0

    for trade_date in open_dates:
        portfolio_value = 0.0
        cash_value = 0.0
        invested_value = 0.0
        actual_price_count = 0
        stale_mark_count = 0
        delayed_entry_count = 0
        for code, item in state.items():
            row = prices.get((code, trade_date))
            if item["actual_entry_date"] is None:
                open_value = row.get("open") if row else None
                if open_value is None:
                    cash_value += item["target_weight"]
                    delayed_entry_count += 1
                    portfolio_value += item["target_weight"]
                    continue

                raw_entry_price = float(open_value)
                execution_entry_price = raw_entry_price * (1.0 + slippage_rate)
                entry_fee_value = item["target_weight"] * buy_rate
                investable_value = item["target_weight"] - entry_fee_value
                units = investable_value / execution_entry_price
                item["actual_entry_date"] = trade_date
                item["raw_entry_price"] = raw_entry_price
                item["execution_entry_price"] = execution_entry_price
                item["units"] = units
                item["entry_fee_value"] = entry_fee_value
                item["entry_slippage_value"] = investable_value - units * raw_entry_price
                item["entry_source_id"] = str(row.get("source_id") or "")
                item["entry_quality_status"] = str(row.get("quality_status") or "unknown")
                if row.get("close") is not None:
                    item["last_close"] = float(row["close"])
                    item["last_close_date"] = trade_date
                    actual_price_count += 1
                else:
                    item["last_close"] = raw_entry_price
                    item["last_close_date"] = trade_date
                    stale_mark_count += 1
                position_value = units * float(item["last_close"])
                invested_value += position_value
                portfolio_value += position_value
                continue

            close_value = row.get("close") if row else None
            if close_value is not None:
                item["last_close"] = float(close_value)
                item["last_close_date"] = trade_date
                actual_price_count += 1
            elif item["last_close"] is not None:
                stale_mark_count += 1
            position_value = item["units"] * float(item["last_close"] or item["raw_entry_price"])
            invested_value += position_value
            portfolio_value += position_value

        curve.append(
            {
                "trade_date": trade_date,
                "portfolio_value": portfolio_value,
                "cash_value": cash_value,
                "invested_value": invested_value,
                "daily_return_pct": (portfolio_value / previous_value - 1.0) * 100.0,
                "actual_price_count": actual_price_count,
                "stale_mark_count": stale_mark_count,
                "delayed_entry_count": delayed_entry_count,
                "unrealized_position_count": stale_mark_count,
                "quality_status": "partial" if stale_mark_count else "passed",
            }
        )
        previous_value = portfolio_value

    final_date = open_dates[-1]
    positions: list[dict[str, Any]] = []
    gross_final_value = 0.0
    net_final_value = 0.0
    exit_fee_total = 0.0
    exit_slippage_total = 0.0
    for code, item in state.items():
        if item["actual_entry_date"] is None:
            gross_final_value += item["target_weight"]
            net_final_value += item["target_weight"]
            continue
        final_row = prices.get((code, final_date))
        final_close = final_row.get("close") if final_row else None
        is_stale = final_close is None
        raw_exit_price = float(final_close) if final_close is not None else float(item["last_close"])
        exit_date = final_date if not is_stale else item["last_close_date"]
        gross_exit_value = item["units"] * raw_exit_price
        if is_stale:
            net_exit_value = gross_exit_value
            exit_fee_value = 0.0
            exit_slippage_value = 0.0
            execution_exit_price = raw_exit_price
        else:
            execution_exit_price = raw_exit_price * (1.0 - slippage_rate)
            exit_slippage_value = gross_exit_value - item["units"] * execution_exit_price
            exit_fee_value = item["units"] * execution_exit_price * sell_rate
            net_exit_value = gross_exit_value - exit_slippage_value - exit_fee_value
        raw_entry_price = float(item["raw_entry_price"])
        gross_return_pct = (raw_exit_price / raw_entry_price - 1.0) * 100.0
        net_return_pct = (
            (net_exit_value / item["target_weight"] - 1.0) * 100.0
            if item["target_weight"] > 1e-12
            else gross_return_pct
        )
        gross_final_value += item["target_weight"] * raw_exit_price / raw_entry_price
        net_final_value += net_exit_value
        exit_fee_total += exit_fee_value
        exit_slippage_total += exit_slippage_value
        source_ids = {str(item["entry_source_id"] or "")}
        if final_row and final_row.get("source_id"):
            source_ids.add(str(final_row["source_id"]))
        positions.append(
            {
                "stock_code": code,
                "canonical_name": item["member"].get("canonical_name"),
                "weight": item["target_weight"],
                "entry_price": raw_entry_price,
                "exit_price": raw_exit_price,
                "entry_close": raw_entry_price,
                "exit_close": raw_exit_price,
                "execution_entry_price": item["execution_entry_price"],
                "execution_exit_price": execution_exit_price,
                "return_pct": net_return_pct,
                "gross_return_pct": gross_return_pct,
                "net_return_pct": net_return_pct,
                "entry_cost_value": item["entry_fee_value"] + item["entry_slippage_value"],
                "exit_cost_value": exit_fee_value + exit_slippage_value,
                "entry_quality_status": item["entry_quality_status"],
                "exit_quality_status": str(final_row.get("quality_status") if final_row else "stale_mark"),
                "source_ids": sorted(source_ids - {""}),
                "actual_entry_date": item["actual_entry_date"],
                "actual_exit_date": exit_date,
                "entry_valuation_method": "actual_open_with_bps_cost",
                "exit_valuation_method": "actual_close_with_bps_cost" if not is_stale else "carry_forward_last_close",
                "is_stale_mark": int(is_stale),
                "is_realizable": int(not is_stale),
            }
        )

    if curve:
        curve[-1]["invested_value"] = net_final_value - curve[-1]["cash_value"]
        curve[-1]["portfolio_value"] = net_final_value
        curve[-1]["daily_return_pct"] = (net_final_value / (curve[-2]["portfolio_value"] if len(curve) > 1 else 1.0) - 1.0) * 100.0

    entry_fee_total = sum(item["entry_fee_value"] for item in state.values() if item["actual_entry_date"] is not None)
    entry_slippage_total = sum(item["entry_slippage_value"] for item in state.values() if item["actual_entry_date"] is not None)
    cost_summary = {
        "cost_model": SIMPLE_BPS_COST_MODEL,
        "buy_cost_bps": float(buy_cost_bps),
        "sell_cost_bps": float(sell_cost_bps),
        "slippage_bps": float(slippage_bps),
        "entry_fee_value": entry_fee_total,
        "entry_slippage_value": entry_slippage_total,
        "exit_fee_value": exit_fee_total,
        "exit_slippage_value": exit_slippage_total,
        "total_cost_value": entry_fee_total + entry_slippage_total + exit_fee_total + exit_slippage_total,
        "gross_return_pct": (gross_final_value - 1.0) * 100.0,
        "net_return_pct": (net_final_value - 1.0) * 100.0,
        "cost_impact_pct": (gross_final_value - net_final_value) * 100.0,
        "calculation_note": "BPS 参数仅作为可调假设；买卖成本按成交名义价值计，滑点按执行价格偏离原始开盘/收盘价计。",
    }
    summary = {
        "initial_capital": 1.0,
        "final_portfolio_value": net_final_value,
        "final_cash_value": curve[-1]["cash_value"] if curve else 1.0,
        "final_invested_value": curve[-1]["invested_value"] if curve else 0.0,
        "gross_return_pct": cost_summary["gross_return_pct"],
        "net_return_pct": cost_summary["net_return_pct"],
        "mean_stock_return_pct": sum(item["return_pct"] for item in positions) / len(positions) if positions else 0.0,
        "winner_count": sum(item["return_pct"] > 0 for item in positions),
        "loser_count": sum(item["return_pct"] < 0 for item in positions),
        "flat_count": sum(item["return_pct"] == 0 for item in positions),
        "stale_mark_position_count": sum(item["is_stale_mark"] for item in positions),
        "delayed_entry_count": sum(item["actual_entry_date"] != open_dates[0] for item in positions),
        "unentered_member_count": len(members) - len(positions),
        "weighting": "equal_weight_fixed_target",
        "cost_model": SIMPLE_BPS_COST_MODEL,
        "cost_summary": cost_summary,
    }
    return positions, curve, summary


def _select_rebalance_dates(open_dates: list[str], frequency: str) -> set[str]:
    """Identify periodic rebalance trigger dates strictly from calendar structure (zero future data)."""
    if frequency not in {"weekly", "monthly"} or len(open_dates) <= 1:
        return set()
    triggers: set[str] = set()
    prev_bucket: tuple[int, int] | None = None
    for idx, d in enumerate(open_dates):
        dt = datetime.strptime(d[:10], "%Y-%m-%d")
        if frequency == "weekly":
            iso = dt.isocalendar()
            bucket = (int(iso[0]), int(iso[1]))
        else:
            bucket = (dt.year, dt.month)
        if idx > 0 and prev_bucket is not None and bucket != prev_bucket:
            triggers.add(d)
        prev_bucket = bucket
    return triggers


def _build_rebalanced_valuation(
    members: list[dict[str, Any]],
    open_dates: list[str],
    prices: dict[tuple[str, str], dict[str, Any]],
    *,
    rebalance_frequency: str,
    cost_model: str = COST_MODEL,
    buy_cost_bps: float = 0.0,
    sell_cost_bps: float = 0.0,
    slippage_bps: float = 0.0,
    enforce_v2_constraints: bool = False,
    qdc_limit_status: dict[tuple[str, str], dict[str, Any]] | None = None,
    qdc_suspensions: dict[tuple[str, str], bool] | None = None,
    member_weights: dict[str, float] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Target-weight periodic rebalancing valuation with real A-share limit/suspension blocking."""
    limit_map = qdc_limit_status or {}
    susp_map = qdc_suspensions or {}
    rebalance_dates = _select_rebalance_dates(open_dates, rebalance_frequency)
    buy_rate = float(buy_cost_bps) / 10000.0 if cost_model == SIMPLE_BPS_COST_MODEL else 0.0
    sell_rate = float(sell_cost_bps) / 10000.0 if cost_model == SIMPLE_BPS_COST_MODEL else 0.0
    slip_rate = float(slippage_bps) / 10000.0 if cost_model == SIMPLE_BPS_COST_MODEL else 0.0

    default_weight = 1.0 / len(members)
    state: dict[str, dict[str, Any]] = {
        str(m["stock_code"]): {
            "member": m,
            "target_weight": float(member_weights.get(str(m["stock_code"]), default_weight)) if member_weights else default_weight,
            "units": 0.0,
            "actual_entry_date": None,
            "raw_entry_price": None,
            "execution_entry_price": None,
            "entry_quality_status": None,
            "entry_source_id": None,
            "last_close": None,
            "last_close_date": None,
            "entry_cost_total": 0.0,
            "rebalance_cost_total": 0.0,
        }
        for m in members
    }

    cash = 1.0
    curve: list[dict[str, Any]] = []
    previous_value = 1.0
    total_turnover = 0.0
    rebalance_cost_total = 0.0
    entry_cost_total = 0.0
    blocked_orders: list[dict[str, Any]] = []
    executed_rebalance_dates: list[str] = []

    for day_idx, trade_date in enumerate(open_dates):
        # 1. Initial entry for unentered members on first available open
        for code, item in state.items():
            if item["actual_entry_date"] is not None:
                continue
            row = prices.get((code, trade_date))
            if not row or row.get("open") is None:
                continue
            if enforce_v2_constraints:
                lim = limit_map.get((code, trade_date)) or {}
                is_susp = bool(susp_map.get((code, trade_date))) or str(lim.get("trading_state") or "").lower() in {"suspended", "halted"}
                if is_susp or bool(lim.get("close_limit_up")):
                    blocked_orders.append({
                        "trade_date": trade_date,
                        "stock_code": code,
                        "side": "buy",
                        "phase": "initial_entry",
                        "reason": "suspended" if is_susp else "limit_up",
                    })
                    continue
            alloc = min(cash, float(item["target_weight"]))
            if alloc <= 1e-12:
                continue
            raw_open = float(row["open"])
            exec_open = raw_open * (1.0 + slip_rate)
            cost_denom = exec_open * (1.0 + buy_rate)
            units = alloc / cost_denom
            fee = units * exec_open * buy_rate
            slip = units * (exec_open - raw_open)
            item["units"] = units
            item["actual_entry_date"] = trade_date
            item["raw_entry_price"] = raw_open
            item["execution_entry_price"] = exec_open
            item["entry_quality_status"] = str(row.get("quality_status") or "passed")
            item["entry_source_id"] = row.get("source_id")
            item["entry_cost_total"] = fee + slip
            entry_cost_total += fee + slip
            cash -= alloc

        # 2. Periodic equal-weight rebalance at open of trigger dates (only using current day facts)
        if trade_date in rebalance_dates and day_idx > 0:
            active_codes = [c for c, it in state.items() if it["actual_entry_date"] is not None]
            if active_codes:
                executed_rebalance_dates.append(trade_date)
                # Value portfolio at current day's open (or last close if suspended/missing)
                open_marks: dict[str, float] = {}
                for c in active_codes:
                    row = prices.get((c, trade_date))
                    px = row.get("open") if row and row.get("open") is not None else (
                        row.get("close") if row and row.get("close") is not None else state[c]["last_close"]
                    )
                    open_marks[c] = float(px) if px is not None else float(state[c]["raw_entry_price"] or 1.0)
                total_nav_open = cash + sum(state[c]["units"] * open_marks[c] for c in active_codes)
                active_weight_sum = sum(float(state[c]["target_weight"]) for c in active_codes)
                target_vals: dict[str, float] = {
                    c: (
                        total_nav_open * float(state[c]["target_weight"]) / active_weight_sum
                        if active_weight_sum > 1e-12
                        else total_nav_open / len(active_codes)
                    )
                    for c in active_codes
                }

                # Pass A: Sells first to free cash
                for c in active_codes:
                    cur_val = state[c]["units"] * open_marks[c]
                    diff = cur_val - target_vals[c]
                    if diff <= 1e-6:
                        continue
                    row = prices.get((c, trade_date))
                    lim = limit_map.get((c, trade_date)) or {}
                    is_susp = (row is None) or bool(susp_map.get((c, trade_date))) or str(lim.get("trading_state") or "").lower() in {"suspended", "halted"}
                    is_lim_down = bool(lim.get("close_limit_down"))
                    if enforce_v2_constraints and (is_susp or is_lim_down):
                        blocked_orders.append({
                            "trade_date": trade_date,
                            "stock_code": c,
                            "side": "sell",
                            "phase": "rebalance",
                            "reason": "suspended" if is_susp else "limit_down",
                        })
                        continue
                    if row is None or (row.get("open") is None and row.get("close") is None):
                        continue
                    px = float(row["open"] if row.get("open") is not None else row["close"])
                    sell_units = min(state[c]["units"], diff / px)
                    gross_proceeds = sell_units * px
                    exec_px = px * (1.0 - slip_rate)
                    slip = gross_proceeds - sell_units * exec_px
                    fee = sell_units * exec_px * sell_rate
                    net_proceeds = gross_proceeds - slip - fee
                    state[c]["units"] -= sell_units
                    state[c]["rebalance_cost_total"] += slip + fee
                    cash += net_proceeds
                    total_turnover += gross_proceeds / max(total_nav_open, 1e-9)
                    rebalance_cost_total += slip + fee

                # Pass B: Buys using available cash
                buy_needs: list[tuple[str, float]] = []
                for c in active_codes:
                    cur_val = state[c]["units"] * open_marks[c]
                    need = target_vals[c] - cur_val
                    if need > 1e-6:
                        buy_needs.append((c, need))
                total_need = sum(n for _, n in buy_needs)
                scale = min(1.0, cash / total_need) if total_need > 1e-9 else 0.0
                for c, need in buy_needs:
                    spend = min(cash, need * scale)
                    if spend <= 1e-6:
                        continue
                    row = prices.get((c, trade_date))
                    lim = limit_map.get((c, trade_date)) or {}
                    is_susp = (row is None) or bool(susp_map.get((c, trade_date))) or str(lim.get("trading_state") or "").lower() in {"suspended", "halted"}
                    is_lim_up = bool(lim.get("close_limit_up"))
                    if enforce_v2_constraints and (is_susp or is_lim_up):
                        blocked_orders.append({
                            "trade_date": trade_date,
                            "stock_code": c,
                            "side": "buy",
                            "phase": "rebalance",
                            "reason": "suspended" if is_susp else "limit_up",
                        })
                        continue
                    if row is None or (row.get("open") is None and row.get("close") is None):
                        continue
                    px = float(row["open"] if row.get("open") is not None else row["close"])
                    exec_px = px * (1.0 + slip_rate)
                    buy_units = spend / (exec_px * (1.0 + buy_rate))
                    fee = buy_units * exec_px * buy_rate
                    slip = buy_units * (exec_px - px)
                    state[c]["units"] += buy_units
                    state[c]["rebalance_cost_total"] += slip + fee
                    cash -= spend
                    total_turnover += spend / max(total_nav_open, 1e-9)
                    rebalance_cost_total += slip + fee

        # 3. End-of-day mark-to-market
        invested_value = 0.0
        actual_price_count = 0
        stale_mark_count = 0
        delayed_entry_count = 0
        for code, item in state.items():
            if item["actual_entry_date"] is None:
                delayed_entry_count += 1
                continue
            row = prices.get((code, trade_date))
            close_val = row.get("close") if row else None
            if close_val is not None:
                item["last_close"] = float(close_val)
                item["last_close_date"] = trade_date
                actual_price_count += 1
            elif item["last_close"] is not None:
                stale_mark_count += 1
            else:
                item["last_close"] = float(item["raw_entry_price"])
                item["last_close_date"] = trade_date
                stale_mark_count += 1
            invested_value += item["units"] * float(item["last_close"])

        portfolio_value = cash + invested_value
        curve.append(
            {
                "trade_date": trade_date,
                "portfolio_value": portfolio_value,
                "cash_value": cash,
                "invested_value": invested_value,
                "daily_return_pct": (portfolio_value / previous_value - 1.0) * 100.0,
                "actual_price_count": actual_price_count,
                "stale_mark_count": stale_mark_count,
                "delayed_entry_count": delayed_entry_count,
                "unrealized_position_count": stale_mark_count,
                "quality_status": "partial" if stale_mark_count else "passed",
            }
        )
        previous_value = portfolio_value

    final_date = open_dates[-1]
    positions: list[dict[str, Any]] = []
    exit_cost_total = 0.0
    final_invested_net = 0.0
    for code, item in state.items():
        if item["actual_entry_date"] is None:
            continue
        final_row = prices.get((code, final_date))
        final_close = final_row.get("close") if final_row else None
        is_stale = final_close is None
        raw_exit = float(final_close) if final_close is not None else float(item["last_close"])
        exit_date = final_date if not is_stale else item["last_close_date"]
        gross_exit = item["units"] * raw_exit
        if is_stale:
            exit_cost = 0.0
            exec_exit = raw_exit
            net_exit = gross_exit
        else:
            exec_exit = raw_exit * (1.0 - slip_rate)
            slip = gross_exit - item["units"] * exec_exit
            fee = item["units"] * exec_exit * sell_rate
            exit_cost = slip + fee
            net_exit = gross_exit - exit_cost
        exit_cost_total += exit_cost
        final_invested_net += net_exit
        raw_entry = float(item["raw_entry_price"])
        gross_ret = (raw_exit / raw_entry - 1.0) * 100.0
        source_ids = {str(item["entry_source_id"] or "")}
        if final_row and final_row.get("source_id"):
            source_ids.add(str(final_row["source_id"]))
        positions.append(
            {
                "stock_code": code,
                "canonical_name": item["member"].get("canonical_name"),
                "weight": item["target_weight"],
                "entry_price": raw_entry,
                "exit_price": raw_exit,
                "entry_close": raw_entry,
                "exit_close": raw_exit,
                "execution_entry_price": item["execution_entry_price"],
                "execution_exit_price": exec_exit,
                "return_pct": gross_ret,
                "gross_return_pct": gross_ret,
                "net_return_pct": gross_ret,
                "entry_cost_value": item["entry_cost_total"],
                "exit_cost_value": exit_cost,
                "entry_quality_status": item["entry_quality_status"],
                "exit_quality_status": str(final_row.get("quality_status") if final_row else "stale_mark"),
                "source_ids": sorted(source_ids - {""}),
                "actual_entry_date": item["actual_entry_date"],
                "actual_exit_date": exit_date,
                "entry_valuation_method": f"periodic_rebalance_{rebalance_frequency}",
                "exit_valuation_method": "actual_close" if not is_stale else "carry_forward_last_close",
                "is_stale_mark": int(is_stale),
                "is_realizable": int(not is_stale),
            }
        )

    net_final_value = cash + final_invested_net
    if curve:
        curve[-1]["invested_value"] = final_invested_net
        curve[-1]["portfolio_value"] = net_final_value
        curve[-1]["daily_return_pct"] = (
            net_final_value / (curve[-2]["portfolio_value"] if len(curve) > 1 else 1.0) - 1.0
        ) * 100.0

    total_cost_value = entry_cost_total + rebalance_cost_total + exit_cost_total
    gross_final_approx = net_final_value + total_cost_value
    rebalance_summary = {
        "rebalance_frequency": rebalance_frequency,
        "rebalance_date_count": len(executed_rebalance_dates),
        "rebalance_dates": executed_rebalance_dates,
        "total_turnover": round(total_turnover, 6),
        "rebalance_cost_value": round(rebalance_cost_total, 6),
        "blocked_order_count": len(blocked_orders),
        "blocked_orders": blocked_orders[:50],
        "future_data_used": False,
    }
    cost_summary = {
        "cost_model": cost_model,
        "buy_cost_bps": float(buy_cost_bps),
        "sell_cost_bps": float(sell_cost_bps),
        "slippage_bps": float(slippage_bps),
        "total_cost_value": total_cost_value,
        "gross_return_pct": (gross_final_approx - 1.0) * 100.0,
        "net_return_pct": (net_final_value - 1.0) * 100.0,
        "cost_impact_pct": total_cost_value * 100.0,
    }
    summary = {
        "initial_capital": 1.0,
        "final_portfolio_value": net_final_value,
        "final_cash_value": cash,
        "final_invested_value": final_invested_net,
        "gross_return_pct": (gross_final_approx - 1.0) * 100.0,
        "net_return_pct": (net_final_value - 1.0) * 100.0,
        "mean_stock_return_pct": sum(p["return_pct"] for p in positions) / len(positions) if positions else 0.0,
        "winner_count": sum(p["return_pct"] > 0 for p in positions),
        "loser_count": sum(p["return_pct"] < 0 for p in positions),
        "flat_count": sum(p["return_pct"] == 0 for p in positions),
        "stale_mark_position_count": sum(p["is_stale_mark"] for p in positions),
        "delayed_entry_count": sum(p["actual_entry_date"] != open_dates[0] for p in positions),
        "unentered_member_count": len(members) - len(positions),
        "weighting": f"equal_weight_{rebalance_frequency}",
        "rebalance_frequency": rebalance_frequency,
        "rebalance_summary": rebalance_summary,
        "cost_model": cost_model,
        "cost_summary": cost_summary,
    }
    return positions, curve, summary


def _build_v1_valuation(
    members: list[dict[str, Any]],
    open_dates: list[str],
    prices: dict[tuple[str, str], dict[str, Any]],
    *,
    cost_model: str = COST_MODEL,
    buy_cost_bps: float = 0.0,
    sell_cost_bps: float = 0.0,
    slippage_bps: float = 0.0,
    member_weights: dict[str, float] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    if cost_model == COST_MODEL:
        if any(float(value) != 0.0 for value in (buy_cost_bps, sell_cost_bps, slippage_bps)):
            raise ValueError("zero cost model requires all BPS parameters to be 0")
        return _build_zero_valuation(members, open_dates, prices, member_weights=member_weights)
    if cost_model == SIMPLE_BPS_COST_MODEL:
        return _build_simple_bps_valuation(
            members,
            open_dates,
            prices,
            buy_cost_bps=buy_cost_bps,
            sell_cost_bps=sell_cost_bps,
            slippage_bps=slippage_bps,
            member_weights=member_weights,
        )
    raise ValueError(f"Unsupported cost_model: {cost_model}")


def execute_static_backtest(
    *,
    universe_snapshot_id: str | None = None,
    entry_date: str | None = None,
    end_date: str | None = None,
    strategy_id: str = STRATEGY_ID,
    valuation_policy: str = VALUATION_POLICY,
    cost_model: str = COST_MODEL,
    buy_cost_bps: float = 0.0,
    sell_cost_bps: float = 0.0,
    slippage_bps: float = 0.0,
    execution_constraint_model: str | None = None,
    pricing_mode: str | None = None,
    benchmark_code: str | None = None,
    symbols: list[str] | None = None,
    rebalance_frequency: str = REBALANCE_FREQUENCY_DEFAULT,
    weight_mode: str = WEIGHT_MODE_DEFAULT,
    custom_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Run one V1 static basket and persist an auditable result.

    The function creates no run when readiness fails. It uses only the explicit
    V2 snapshot or QDC point-in-time market store; no provider fallback is
    allowed here. Suspension gaps are carried in the valuation layer only. The
    optional BPS model is an explicit assumption layer and does not change the
    raw source prices.
    """

    use_qdc = get_market_db_path(configured_only=True) is not None and (
        not universe_snapshot_id
        or str(universe_snapshot_id).startswith("qdc_universe:")
        or str(universe_snapshot_id).strip() == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
        or _legacy_universe_table_is_empty()
    )
    effective_pricing_mode = (pricing_mode or ("hfq" if use_qdc else PRICING_MODE)).strip().lower()
    if effective_pricing_mode not in SUPPORTED_PRICING_MODES:
        return {"ok": False, "data": None, "error": f"Unsupported pricing_mode: {effective_pricing_mode}"}
    effective_constraint_model = execution_constraint_model or (
        A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL if use_qdc else EXECUTION_CONSTRAINT_MODEL
    )
    effective_benchmark = benchmark_code or default_benchmark_code()

    if strategy_id != STRATEGY_ID:
        return {"ok": False, "data": None, "error": f"Unsupported strategy_id: {strategy_id}"}
    if valuation_policy != VALUATION_POLICY:
        return {"ok": False, "data": None, "error": f"Unsupported valuation_policy: {valuation_policy}"}
    if cost_model not in SUPPORTED_COST_MODELS:
        return {"ok": False, "data": None, "error": f"Unsupported cost_model: {cost_model}"}
    for name, value in {
        "buy_cost_bps": buy_cost_bps,
        "sell_cost_bps": sell_cost_bps,
        "slippage_bps": slippage_bps,
    }.items():
        if float(value) < 0 or float(value) > MAX_COST_PARAMETER_BPS:
            return {
                "ok": False,
                "data": None,
                "error": f"{name} must be between 0 and {MAX_COST_PARAMETER_BPS:g} bps",
            }
    if cost_model == COST_MODEL and any(float(value) != 0.0 for value in (buy_cost_bps, sell_cost_bps, slippage_bps)):
        return {"ok": False, "data": None, "error": "zero cost model requires all BPS parameters to be 0"}
    if effective_constraint_model not in SUPPORTED_EXECUTION_CONSTRAINT_MODELS:
        return {
            "ok": False,
            "data": None,
            "error": f"Unsupported execution_constraint_model: {effective_constraint_model}",
        }
    effective_rebalance = (rebalance_frequency or REBALANCE_FREQUENCY_DEFAULT).strip().lower()
    if effective_rebalance not in SUPPORTED_REBALANCE_FREQUENCIES:
        return {
            "ok": False,
            "data": None,
            "error": f"Unsupported rebalance_frequency: {effective_rebalance}",
        }
    effective_weight_mode = (weight_mode or WEIGHT_MODE_DEFAULT).strip().lower()
    if effective_weight_mode not in SUPPORTED_WEIGHT_MODES:
        return {
            "ok": False,
            "data": None,
            "error": f"Unsupported weight_mode: {effective_weight_mode}",
        }
    readiness = get_backtest_readiness(
        universe_snapshot_id,
        entry_date=entry_date,
        end_date=end_date,
        valuation_policy=valuation_policy,
        symbols=symbols,
    )
    readiness_data = readiness.get("data") or {}
    if not readiness.get("ok") or not readiness_data.get("strict_ready"):
        return {
            "ok": False,
            "data": {"readiness": readiness_data, "execution_policy": "no_run_created"},
            "error": "Backtest readiness gate is blocked",
        }

    start = str(readiness_data["entry_date"])
    requested_end = str(readiness_data["end_date"])
    snapshot_id = str(
        (readiness_data.get("universe_scope") or {}).get("universe_snapshot_id")
        or universe_snapshot_id
        or QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
    )

    qdc_limit_status: dict[tuple[str, str], dict[str, Any]] = {}
    qdc_suspensions: dict[tuple[str, str], bool] = {}
    qdc_st_flags: dict[tuple[str, str], bool] = {}
    qdc_pub_ids: dict[str, int] = {}

    if use_qdc:
        from app.platform_data.query_facade import get_backtest_price_grid

        grid = get_backtest_price_grid(
            symbols,
            start,
            requested_end,
            pricing_mode=effective_pricing_mode,
        )
        open_dates = grid["open_dates"]
        prices = grid["prices"]
        members = grid["members"]
        qdc_limit_status = grid["limit_status"]
        qdc_suspensions = grid["suspensions"]
        qdc_st_flags = grid["st_flags"]
        qdc_pub_ids = grid["publication_ids"]
        snapshot = (readiness_data.get("universe_scope") or {}).get("snapshot") or {}
    else:
        open_dates, prices = _load_prices(snapshot_id, start, requested_end)
        scope = resolve_universe_scope(snapshot_id)
        snapshot = scope.get("snapshot") or {}
        conn = get_conn()
        try:
            members = [
                dict(row)
                for row in conn.execute(
                    "SELECT stock_code, canonical_name FROM market_universe_member_v2 "
                    "WHERE snapshot_id=? AND is_included=1 AND is_tradable=1 ORDER BY stock_code",
                    (snapshot_id,),
                ).fetchall()
            ]
        finally:
            conn.close()

    if not open_dates:
        return {"ok": False, "data": None, "error": "No open trading date is available in the requested range"}
    if not members:
        return {"ok": False, "data": None, "error": "Executable basket is empty"}

    member_weights, weight_resolution = _resolve_member_weights(
        members,
        weight_mode=effective_weight_mode,
        custom_weights=custom_weights,
        entry_date=start,
        use_qdc=use_qdc,
    )

    if effective_rebalance == REBALANCE_FREQUENCY_DEFAULT:
        positions, curve, summary = _build_v1_valuation(
            members,
            open_dates,
            prices,
            cost_model=cost_model,
            buy_cost_bps=buy_cost_bps,
            sell_cost_bps=sell_cost_bps,
            slippage_bps=slippage_bps,
            member_weights=member_weights,
        )
        summary["rebalance_frequency"] = REBALANCE_FREQUENCY_DEFAULT
    else:
        positions, curve, summary = _build_rebalanced_valuation(
            members,
            open_dates,
            prices,
            rebalance_frequency=effective_rebalance,
            cost_model=cost_model,
            buy_cost_bps=buy_cost_bps,
            sell_cost_bps=sell_cost_bps,
            slippage_bps=slippage_bps,
            enforce_v2_constraints=(effective_constraint_model == A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL),
            qdc_limit_status=qdc_limit_status,
            qdc_suspensions=qdc_suspensions,
            member_weights=member_weights,
        )
    if weight_resolution.get("effective_weight_mode") != "equal":
        summary["weighting"] = (
            f"{weight_resolution['effective_weight_mode']}_weight_fixed_target"
            if effective_rebalance == REBALANCE_FREQUENCY_DEFAULT
            else f"{weight_resolution['effective_weight_mode']}_weight_{effective_rebalance}"
        )
    positions, curve, constraint_summary = _apply_execution_constraints(
        positions,
        curve,
        open_dates,
        prices,
        execution_constraint_model=effective_constraint_model,
        qdc_limit_status=qdc_limit_status,
        qdc_suspensions=qdc_suspensions,
        qdc_st_flags=qdc_st_flags,
        qdc_publication_ids=qdc_pub_ids,
    )
    exit_date = open_dates[-1]
    if effective_constraint_model == A_SHARE_FACT_CHECK_CONSTRAINT_MODEL:
        limit_coverage = get_limit_fact_coverage(start, exit_date)
        limit_events = _load_limit_events(start, exit_date)
        constraint_summary["limit_events"]["observed_fact_coverage"] = limit_coverage
        constraint_summary["limit_events"]["observed_event_count"] = int(
            limit_coverage.get("event_count") or 0
        )
        constraint_summary["limit_events"]["observed_fact_source"] = f"stock_limit_event_v2:{LIMIT_EVENT_SOURCE_ID}"
        constraint_summary["limit_events"]["limit_rule_audit"] = _load_limit_rule_audit(
            start,
            exit_date,
        )
        order_observations = evaluate_order_observations(
            positions,
            limit_events,
            coverage=limit_coverage.get("rows") or [],
        )
        constraint_summary["limit_events"]["order_observations"] = order_observations
        order_execution_replay = evaluate_order_execution_replay(order_observations)
        constraint_summary["limit_events"]["order_execution_replay"] = order_execution_replay
        order_source_probe = run_order_source_probe()
        constraint_summary["limit_events"]["order_source_probe"] = order_source_probe
        constraint_summary["limit_events"]["hard_block_gate"] = evaluate_hard_block_readiness(
            order_execution_replay,
            order_source_status=order_source_probe.get("status"),
        )
        if limit_coverage.get("status") != "passed":
            constraint_summary["missing_authoritative_facts"].append(
                "daily_limit_event_fact_coverage"
            )
    summary["execution_constraint_summary"] = constraint_summary
    summary["pricing_mode"] = effective_pricing_mode
    summary["benchmark_code"] = effective_benchmark
    benchmark_coverage = get_benchmark_coverage(
        effective_benchmark,
        start_date=start,
        end_date=exit_date,
    )
    benchmark_records = (
        list_benchmark_daily_records(effective_benchmark, start_date=start, end_date=exit_date)
        if benchmark_coverage.get("strict_ready")
        else []
    )
    analytics = analyze_backtest(
        curve,
        positions,
        benchmark_curve=benchmark_records,
        benchmark_metadata=benchmark_coverage,
    )
    bm_ret_metric = (analytics.get("metrics") or {}).get("benchmark", {}).get("benchmark_cumulative_return_pct")
    bm_return_val = (
        float(bm_ret_metric["value"])
        if isinstance(bm_ret_metric, dict) and bm_ret_metric.get("value") is not None
        else None
    )
    _enrich_positions_and_summary_contributions(
        positions,
        summary,
        open_dates=open_dates,
        prices=prices,
        benchmark_return_pct=bm_return_val,
        weight_mode=effective_weight_mode,
        weight_resolution=weight_resolution,
    )
    mdd_metric = (analytics.get("metrics") or {}).get("risk", {}).get("max_drawdown_pct")
    if isinstance(mdd_metric, dict) and mdd_metric.get("value") is not None:
        summary["max_drawdown_pct"] = float(mdd_metric["value"])
    if bm_return_val is not None:
        summary["benchmark_return_pct"] = round(bm_return_val, 4)
        summary["excess_return_pct"] = round(
            float(summary.get("net_return_pct", summary.get("gross_return_pct", 0.0))) - bm_return_val,
            4,
        )
    equity_hash = hashlib.sha256(
        json.dumps(curve, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    run_id = f"btv2-{uuid.uuid4().hex}"
    provenance = {
        "universe_snapshot_id": snapshot_id,
        "rule_id": snapshot.get("rule_id"),
        "rule_version": snapshot.get("rule_version"),
        "market": snapshot.get("market"),
        "price_source_policy": "qdc_market_sqlite_point_in_time" if use_qdc else "local_v2_passed_or_verified_only",
        "qdc_publication_ids": qdc_pub_ids if use_qdc else {},
        "benchmark_code": benchmark_coverage.get("benchmark_code") or effective_benchmark,
        "symbols": list(symbols) if symbols else None,
        "entry_policy": ENTRY_POLICY,
        "weight_policy": WEIGHT_POLICY,
        "weight_mode": effective_weight_mode,
        "weight_resolution": weight_resolution,
        "valuation_policy": valuation_policy,
        "resume_execution_policy": RESUME_EXECUTION_POLICY,
        "end_date_policy": END_DATE_POLICY,
        "settlement_policy": SETTLEMENT_POLICY,
        "max_settlement_days": MAX_SETTLEMENT_DAYS,
        "pricing_mode": effective_pricing_mode,
        "rebalance_frequency": effective_rebalance,
        "cost_model": cost_model,
        "cost_parameters": {
            "buy_cost_bps": float(buy_cost_bps),
            "sell_cost_bps": float(sell_cost_bps),
            "slippage_bps": float(slippage_bps),
        },
        "execution_constraint_model": effective_constraint_model,
        "execution_constraint_facts": (
            constraint_summary.get("limit_events", {})
            if effective_constraint_model in {A_SHARE_FACT_CHECK_CONSTRAINT_MODEL, A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL}
            else {"status": "not_checked"}
        ),
        "execution_rule_audit": (
            constraint_summary.get("limit_events", {}).get("limit_rule_audit", {})
            if effective_constraint_model == A_SHARE_FACT_CHECK_CONSTRAINT_MODEL
            else {"status": "qdc_native" if effective_constraint_model == A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL else "not_checked"}
        ),
        "execution_order_observation": (
            constraint_summary.get("limit_events", {}).get("order_observations", {})
            if effective_constraint_model == A_SHARE_FACT_CHECK_CONSTRAINT_MODEL
            else {"status": "qdc_native" if effective_constraint_model == A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL else "not_checked"}
        ),
        "execution_order_replay": (
            constraint_summary.get("limit_events", {}).get("order_execution_replay", {})
            if effective_constraint_model == A_SHARE_FACT_CHECK_CONSTRAINT_MODEL
            else {"status": "not_checked"}
        ),
        "hard_block_gate": (
            constraint_summary.get("limit_events", {}).get("hard_block_gate", {})
            if effective_constraint_model == A_SHARE_FACT_CHECK_CONSTRAINT_MODEL
            else {"status": "not_checked"}
        ),
        "execution_order_source_probe": (
            constraint_summary.get("limit_events", {}).get("order_source_probe", {})
            if effective_constraint_model == A_SHARE_FACT_CHECK_CONSTRAINT_MODEL
            else {"status": "not_checked"}
        ),
        "readiness_checks": readiness_data.get("checks", []),
    }
    created_at = _now()
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO backtest_run_v2
            (run_id, universe_snapshot_id, strategy_id, entry_date, requested_end_date,
             exit_date, status, position_count, input_json, summary_json,
             provenance_json, entry_policy, weight_policy, valuation_policy,
             resume_execution_policy, end_date_policy, settlement_policy,
             max_settlement_days, pricing_mode, cost_model,
             execution_constraint_model, created_at, finished_at)
            VALUES (?, ?, ?, ?, ?, ?, 'succeeded', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id, snapshot_id, strategy_id, start, requested_end, exit_date,
                len(positions), json.dumps({
                    "entry_date": start,
                    "end_date": requested_end,
                    "pricing_mode": effective_pricing_mode,
                    "benchmark_code": benchmark_coverage.get("benchmark_code") or effective_benchmark,
                    "symbols": list(symbols) if symbols else None,
                    "weight_mode": effective_weight_mode,
                    "custom_weights": custom_weights,
                    "cost_model": cost_model,
                    "cost_parameters": provenance["cost_parameters"],
                    "execution_constraint_model": effective_constraint_model,
                }, ensure_ascii=False),
                json.dumps(summary, ensure_ascii=False), json.dumps(provenance, ensure_ascii=False),
                ENTRY_POLICY, WEIGHT_POLICY, VALUATION_POLICY, RESUME_EXECUTION_POLICY,
                END_DATE_POLICY, SETTLEMENT_POLICY, MAX_SETTLEMENT_DAYS, effective_pricing_mode,
                cost_model, effective_constraint_model, created_at, _now(),
            ),
        )
        conn.executemany(
            """
            INSERT INTO backtest_position_v2
            (run_id, stock_code, canonical_name, weight, entry_close, exit_close,
             entry_price, exit_price, return_pct, entry_quality_status, exit_quality_status, source_ids_json,
             actual_entry_date, actual_exit_date, entry_valuation_method,
             exit_valuation_method, is_stale_mark, is_realizable)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_id, item["stock_code"], item["canonical_name"], item["weight"],
                    item["entry_close"], item["exit_close"], item["entry_price"], item["exit_price"],
                    item["return_pct"],
                    item["entry_quality_status"], item["exit_quality_status"],
                    json.dumps(item["source_ids"]),
                    item["actual_entry_date"], item["actual_exit_date"],
                    item["entry_valuation_method"], item["exit_valuation_method"],
                    item["is_stale_mark"], item["is_realizable"],
                )
                for item in positions
            ],
        )
        conn.executemany(
            """
            INSERT INTO backtest_equity_curve_v2
            (run_id, trade_date, portfolio_value, cash_value, invested_value,
             daily_return_pct, actual_price_count, stale_mark_count,
             delayed_entry_count, unrealized_position_count, quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_id, item["trade_date"], item["portfolio_value"], item["cash_value"],
                    item["invested_value"], item["daily_return_pct"], item["actual_price_count"],
                    item["stale_mark_count"], item["delayed_entry_count"],
                    item["unrealized_position_count"], item["quality_status"],
                )
                for item in curve
            ],
        )
        conn.execute(
            """
            INSERT INTO backtest_analytics_v2
            (analytics_id, run_id, analytics_version, summary_json, risk_json,
             exposure_json, attribution_json, benchmark_json, quality_json,
             series_json, input_equity_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"bta-{uuid.uuid4().hex}",
                run_id,
                ANALYTICS_VERSION,
                json.dumps(
                    {
                        "returns": analytics["metrics"]["returns"],
                        "positions": analytics["metrics"]["positions"],
                        "benchmark": analytics["metrics"]["benchmark"],
                    },
                    ensure_ascii=False,
                ),
                json.dumps(analytics["metrics"]["risk"], ensure_ascii=False),
                json.dumps(analytics["metrics"]["exposure"], ensure_ascii=False),
                json.dumps(
                    {
                        "contributions": analytics["series"]["contributions"],
                        "position_metrics": analytics["metrics"]["positions"],
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "status": analytics["provenance"]["benchmark_status"],
                        "provenance": analytics["provenance"].get("benchmark", {}),
                        "metrics": analytics["metrics"]["benchmark"],
                    },
                    ensure_ascii=False,
                ),
                json.dumps(analytics["quality"], ensure_ascii=False),
                json.dumps(analytics["series"], ensure_ascii=False),
                equity_hash,
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "ok": True,
        "data": {
            "run_id": run_id,
            "status": "succeeded",
            "strategy_id": strategy_id,
            "universe_snapshot_id": snapshot_id,
            "entry_date": start,
            "requested_end_date": requested_end,
            "exit_date": exit_date,
            "position_count": len(positions),
            "valuation_policy": VALUATION_POLICY,
            "pricing_mode": effective_pricing_mode,
            "benchmark_code": benchmark_coverage.get("benchmark_code") or effective_benchmark,
            "cost_model": cost_model,
            "execution_constraint_model": effective_constraint_model,
            "summary": summary,
            "provenance": provenance,
            "positions": positions,
            "equity_curve": curve,
        },
        "error": None,
    }


def get_static_backtest(run_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        run = conn.execute("SELECT * FROM backtest_run_v2 WHERE run_id=?", (run_id,)).fetchone()
        if run is None:
            return None
        positions = conn.execute(
            "SELECT * FROM backtest_position_v2 WHERE run_id=? ORDER BY return_pct DESC, stock_code",
            (run_id,),
        ).fetchall()
        curve = conn.execute(
            "SELECT * FROM backtest_equity_curve_v2 WHERE run_id=? ORDER BY trade_date",
            (run_id,),
        ).fetchall()
    finally:
        conn.close()
    result = dict(run)
    for field, target in (("input_json", "input"), ("summary_json", "summary"), ("provenance_json", "provenance")):
        result[target] = json.loads(result.pop(field) or "{}")
    contrib_by_code = {
        str(c.get("stock_code") or ""): c
        for c in (result.get("summary") or {}).get("stock_contributions") or []
        if isinstance(c, dict)
    }
    result["positions"] = [
        {
            **dict(row),
            "source_ids": json.loads(row["source_ids_json"] or "[]"),
            **(
                {
                    "contribution_pct": contrib_by_code[str(row["stock_code"])].get("contribution_pct"),
                    "stock_max_drawdown_pct": contrib_by_code[str(row["stock_code"])].get("stock_max_drawdown_pct"),
                    "excess_vs_benchmark_pct": contrib_by_code[str(row["stock_code"])].get("excess_vs_benchmark_pct"),
                }
                if str(row["stock_code"]) in contrib_by_code
                else {}
            ),
        }
        for row in positions
    ]
    result["equity_curve"] = [dict(row) for row in curve]
    return result


def evaluate_persisted_order_facts(run_id: str) -> dict[str, Any] | None:
    """Explicitly evaluate stored order facts and update only audit JSON."""

    run = get_static_backtest(run_id)
    if run is None:
        return None
    fact_data = list_order_facts(run_id)
    fill_evaluation = evaluate_order_fill_facts(
        run.get("positions") or [],
        fact_data.get("facts") or [],
        fact_data.get("coverage") or [],
    )
    summary = dict(run.get("summary") or {})
    constraint_summary = dict(summary.get("execution_constraint_summary") or {})
    limit_events = dict(constraint_summary.get("limit_events") or {})
    limit_events["order_fill_facts"] = fill_evaluation
    replay = dict(limit_events.get("order_execution_replay") or {})
    if not replay:
        replay = {
            "status": "not_observed",
            "queue_model": "queue_not_modeled",
            "partial_fill_model": "partial_fill_not_modeled",
        }
    order_source_probe = run_order_source_probe()
    limit_events["order_source_probe"] = order_source_probe
    hard_block_gate = evaluate_hard_block_readiness(
        replay,
        available_fact_fields=set(fill_evaluation.get("available_fact_fields") or []),
        order_source_status=order_source_probe.get("status"),
    )
    limit_events["hard_block_gate"] = hard_block_gate
    constraint_summary["limit_events"] = limit_events
    summary["execution_constraint_summary"] = constraint_summary

    provenance = dict(run.get("provenance") or {})
    provenance["execution_order_facts"] = {
        "version": fill_evaluation.get("version"),
        "status": fill_evaluation.get("status"),
        "coverage_status": fill_evaluation.get("coverage_status"),
        "fact_count": fill_evaluation.get("fact_count", 0),
        "position_count": fill_evaluation.get("position_count", 0),
        "available_fact_fields": fill_evaluation.get("available_fact_fields", []),
        "missing_fact_fields": fill_evaluation.get("missing_fact_fields", []),
        "writes_performed": False,
        "future_data_used": False,
    }
    provenance["hard_block_gate"] = hard_block_gate
    provenance["execution_order_source_probe"] = order_source_probe
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE backtest_run_v2 SET summary_json=?, provenance_json=? WHERE run_id=?",
            (
                json.dumps(summary, ensure_ascii=False),
                json.dumps(provenance, ensure_ascii=False),
                run_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return get_static_backtest(run_id)


def list_static_backtests(
    *,
    limit: int = 20,
    status: str | None = "succeeded",
    universe_snapshot_id: str | None = None,
) -> dict[str, Any]:
    """List persisted static backtests without loading positions or curves.

    The history selector needs lightweight run metadata. Keeping this separate
    from ``get_static_backtest`` avoids transferring thousands of positions just
    to populate a dropdown.
    """

    init_db()
    bounded_limit = max(1, min(int(limit), 100))
    clauses: list[str] = []
    params: list[str] = []
    if status:
        clauses.append("status=?")
        params.append(status)
    if universe_snapshot_id:
        clauses.append("universe_snapshot_id=?")
        params.append(universe_snapshot_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT run_id, universe_snapshot_id, strategy_id, entry_date,
                   requested_end_date, exit_date, status, position_count,
                   summary_json, created_at, finished_at, error_message
            FROM backtest_run_v2
            {where}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (*params, bounded_limit),
        ).fetchall()
    finally:
        conn.close()

    runs: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["summary"] = json.loads(item.pop("summary_json") or "{}")
        runs.append(item)
    return {"runs": runs, "count": len(runs)}


def _load_persisted_analytics(run_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM backtest_analytics_v2 WHERE run_id=?",
            (run_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    summary = json.loads(row["summary_json"] or "{}")
    benchmark_payload = json.loads(row["benchmark_json"] or "{}")
    return {
        "analytics_id": row["analytics_id"],
        "run_id": row["run_id"],
        "analytics_version": row["analytics_version"],
        "metrics": {
            **{"returns": summary.get("returns", {})},
            "risk": json.loads(row["risk_json"] or "{}"),
            "exposure": json.loads(row["exposure_json"] or "{}"),
            "positions": summary.get("positions", {}),
            "benchmark": benchmark_payload.get("metrics", summary.get("benchmark", {})),
        },
        "series": json.loads(row["series_json"] or "{}"),
        "provenance": {
            "benchmark_status": benchmark_payload.get("status", "not_configured"),
            "benchmark": benchmark_payload.get("provenance", {}),
        },
        "quality": json.loads(row["quality_json"] or "{}"),
        "input_equity_hash": row["input_equity_hash"],
        "created_at": row["created_at"],
    }


def get_static_backtest_analytics(run_id: str) -> dict[str, Any] | None:
    """Read persisted analytics, or calculate a compatible result for old runs."""

    init_db()
    persisted = _load_persisted_analytics(run_id)
    if persisted is not None and "rolling_risk" in (persisted.get("series") or {}) and "benchmark" in (persisted.get("metrics") or {}):
        return persisted
    run = get_static_backtest(run_id)
    if run is None:
        return None
    start_date = str(run.get("entry_date") or "")
    end_date = str(run.get("exit_date") or run.get("requested_end_date") or start_date)
    benchmark_coverage = get_benchmark_coverage(
        DEFAULT_BENCHMARK_CODE,
        start_date=start_date,
        end_date=end_date,
    ) if start_date and end_date else {"status": "not_configured", "reason": "run_dates_missing"}
    benchmark_records = (
        list_benchmark_daily_records(DEFAULT_BENCHMARK_CODE, start_date=start_date, end_date=end_date)
        if benchmark_coverage.get("strict_ready")
        else []
    )
    recalculated = analyze_backtest(
        run.get("equity_curve", []),
        run.get("positions", []),
        benchmark_curve=benchmark_records,
        benchmark_metadata=benchmark_coverage,
    )
    if persisted is not None:
        recalculated.update(
            {
                "analytics_id": persisted.get("analytics_id"),
                "run_id": persisted.get("run_id", run_id),
                "input_equity_hash": persisted.get("input_equity_hash"),
                "created_at": persisted.get("created_at"),
            }
        )
    return recalculated
