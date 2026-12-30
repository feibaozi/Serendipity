"""Read-only hypothesis ledger T+5 / T+20 / T+60 realization review (Package SV1).

Strictly read-only against serendipity_app.sqlite (research_event_v2 + research_basket_v2)
and qdc_market.sqlite via app.platform_data.query_facade (hfq stock daily + benchmark index).

Invariants:
- writes_performed = False
- llm_calls = 0
- ADR-01: forward returns settled strictly along confirmed open trade days, zero look-ahead.
- ADR-02: pending / missing / uncomparable horizons return None + status='pending', never zero-filled.
- ADR-05: does not modify subjective research scores.
"""
from __future__ import annotations

import bisect
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, get_market_db_path
from app.platform_data.query_facade import (
    get_index_daily,
    get_latest_market_trade_day,
    get_open_trade_days,
    get_stock_daily,
)

REVIEW_HORIZONS: tuple[int, ...] = (5, 20, 60)
DEFAULT_BENCHMARK_CODE = "000300.XSHG"
_CODE6_RE = re.compile(r"(\d{6})")


def _extract_code6(raw: Any) -> str:
    text = str(raw or "").strip().upper()
    m = _CODE6_RE.search(text)
    return m.group(1) if m else text


def _empty_horizon_summary(horizon: int, total: int) -> dict[str, Any]:
    return {
        "horizon_days": horizon,
        "label": f"T+{horizon}",
        "total_hypotheses": total,
        "settled_count": 0,
        "pending_count": total,
        "win_rate_pct": None,
        "beat_benchmark_rate_pct": None,
        "avg_return_pct": None,
        "avg_excess_pct": None,
        "payoff_ratio": None,
        "mistake_count": 0,
    }


def _pending_horizon_result(horizon: int, total_stock_count: int, reason: str = "horizon_not_reached") -> dict[str, Any]:
    return {
        "horizon_days": horizon,
        "label": f"T+{horizon}",
        "status": "pending",
        "exit_trade_date": None,
        "return_pct": None,
        "benchmark_return_pct": None,
        "excess_return_pct": None,
        "max_drawdown_pct": None,
        "is_mistake": False,
        "settled_stock_count": 0,
        "total_stock_count": total_stock_count,
        "reason": reason,
    }


def _compute_window_horizon(
    *,
    horizon: int,
    entry_idx: int | None,
    open_days: list[str],
    basket_weights: dict[str, float],
    stock_close_map: dict[str, dict[str, float]],
    bm_close_map: dict[str, float],
) -> dict[str, Any]:
    total_stocks = len(basket_weights)
    if entry_idx is None or not open_days:
        return _pending_horizon_result(horizon, total_stocks, reason="entry_date_after_latest_trade_day")
    exit_idx = entry_idx + horizon
    if exit_idx >= len(open_days):
        return _pending_horizon_result(horizon, total_stocks, reason="insufficient_forward_trade_days")

    window_days = open_days[entry_idx : exit_idx + 1]
    entry_day = window_days[0]
    exit_day = window_days[-1]

    # Build per-stock price trajectory over window_days (ADR-02: exclude stocks with zero observations)
    valid_series: dict[str, tuple[float, list[float]]] = {}
    for code, weight in basket_weights.items():
        if weight <= 0.0:
            continue
        px_by_day = stock_close_map.get(code) or {}
        entry_px = px_by_day.get(entry_day)
        if entry_px is None or entry_px <= 0.0:
            # Find first available close within window if suspended on entry day
            for d in window_days:
                cand = px_by_day.get(d)
                if cand is not None and cand > 0.0:
                    entry_px = cand
                    break
        if entry_px is None or entry_px <= 0.0:
            continue
        last_px = entry_px
        rel_series: list[float] = []
        for d in window_days:
            c = px_by_day.get(d)
            if c is not None and c > 0.0:
                last_px = c
            rel_series.append(last_px / entry_px)
        valid_series[code] = (weight, rel_series)

    if not valid_series:
        return {
            "horizon_days": horizon,
            "label": f"T+{horizon}",
            "status": "pending",
            "exit_trade_date": exit_day,
            "return_pct": None,
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "max_drawdown_pct": None,
            "is_mistake": False,
            "settled_stock_count": 0,
            "total_stock_count": total_stocks,
            "reason": "missing_stock_price_series_adr02",
        }

    w_sum = sum(w for w, _ in valid_series.values())
    n_days = len(window_days)
    nav_series: list[float] = []
    for i in range(n_days):
        nav = sum((w / w_sum) * rel[i] for w, rel in valid_series.values())
        nav_series.append(nav)

    ret_pct = round((nav_series[-1] - 1.0) * 100.0, 2)
    peak = 1.0
    min_dd = 0.0
    for nav in nav_series:
        if nav > peak:
            peak = nav
        if peak > 0.0:
            dd = (nav / peak - 1.0) * 100.0
            if dd < min_dd:
                min_dd = dd
    max_dd_pct = round(min_dd, 2)

    bm_entry = bm_close_map.get(entry_day)
    bm_exit = bm_close_map.get(exit_day)
    if bm_entry is not None and bm_exit is not None and bm_entry > 0.0:
        bm_ret_pct: float | None = round((bm_exit / bm_entry - 1.0) * 100.0, 2)
        excess_pct: float | None = round(ret_pct - bm_ret_pct, 2)
    else:
        bm_ret_pct = None
        excess_pct = None

    is_mistake = bool(ret_pct < 0.0 or (excess_pct is not None and excess_pct <= -5.0))
    return {
        "horizon_days": horizon,
        "label": f"T+{horizon}",
        "status": "settled",
        "exit_trade_date": exit_day,
        "return_pct": ret_pct,
        "benchmark_return_pct": bm_ret_pct,
        "excess_return_pct": excess_pct,
        "max_drawdown_pct": max_dd_pct,
        "is_mistake": is_mistake,
        "settled_stock_count": len(valid_series),
        "total_stock_count": total_stocks,
        "reason": None,
    }


def get_hypothesis_review(
    *,
    benchmark_code: str = DEFAULT_BENCHMARK_CODE,
    limit: int = 100,
    domain_id: str | None = None,
) -> dict[str, Any]:
    """Compute strictly read-only T+5/20/60 realization review for persisted research hypotheses."""
    generated_at = datetime.now(timezone.utc).isoformat()
    bounded_limit = max(1, min(int(limit), 500))
    bm_code = (benchmark_code or DEFAULT_BENCHMARK_CODE).strip().upper()

    events: list[dict[str, Any]] = []
    baskets_by_event: dict[str, list[dict[str, Any]]] = {}

    conn = get_conn()
    try:
        where_clause = "WHERE domain_id = ?" if domain_id else ""
        params: list[Any] = [domain_id, bounded_limit] if domain_id else [bounded_limit]
        try:
            ev_rows = conn.execute(
                f"""
                SELECT research_event_id, event_time, event_type, domain_id, theme_id,
                       chain_node_id, user_note, status, metadata_json, created_at
                FROM research_event_v2
                {where_clause}
                ORDER BY event_time DESC, created_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        except sqlite3.OperationalError:
            ev_rows = []

        events = [dict(r) for r in ev_rows]
        if events:
            eids = [str(e["research_event_id"]) for e in events]
            ph = ",".join("?" for _ in eids)
            b_rows = conn.execute(
                f"""
                SELECT research_event_id, stock_code, stock_name, weight, entry_trade_date, entry_price
                FROM research_basket_v2
                WHERE research_event_id IN ({ph})
                ORDER BY weight DESC, stock_code ASC
                """,
                eids,
            ).fetchall()
            for r in b_rows:
                baskets_by_event.setdefault(str(r["research_event_id"]), []).append(dict(r))
    finally:
        conn.close()

    if not events:
        return {
            "generated_at": generated_at,
            "latest_trade_day": None,
            "benchmark_code": bm_code,
            "horizons": list(REVIEW_HORIZONS),
            "total_hypotheses": 0,
            "summary_by_horizon": {str(h): _empty_horizon_summary(h, 0) for h in REVIEW_HORIZONS},
            "items": [],
            "writes_performed": False,
            "llm_calls": 0,
            "provenance": {
                "source": "serendipity_app.sqlite + qdc_market.sqlite (hfq)",
                "pricing_mode": "hfq",
                "adr_01": "按真实交易日序列结算 T+5/T+20/T+60，零前视泄露",
                "adr_02": "未满期或缺失数据返回 null + pending，绝不补 0",
                "adr_05": "只读复盘，不修改主观评分",
            },
        }

    # Parse event entry dates and collect all unique stock codes
    parsed_events: list[dict[str, Any]] = []
    all_codes6: set[str] = set()
    min_entry_date: str | None = None

    for ev in events:
        eid = str(ev["research_event_id"])
        basket = baskets_by_event.get(eid) or []
        meta_obj: dict[str, Any] = {}
        try:
            parsed_meta = json.loads(ev.get("metadata_json") or "{}")
            if isinstance(parsed_meta, dict):
                meta_obj = parsed_meta
        except (TypeError, ValueError):
            meta_obj = {}

        title = str(
            meta_obj.get("title")
            or meta_obj.get("theme_name")
            or ev.get("theme_id")
            or ev.get("event_type")
            or eid
        )
        entry_date = ""
        raw_weights: dict[str, float] = {}
        stocks_meta: list[dict[str, Any]] = []
        seen_c6: set[str] = set()
        for row in basket:
            c6 = _extract_code6(row.get("stock_code"))
            if not c6 or c6 in seen_c6:
                continue
            seen_c6.add(c6)
            etd = str(row.get("entry_trade_date") or "").strip()[:10]
            if etd and not entry_date:
                entry_date = etd
            w_val = float(row["weight"]) if row.get("weight") is not None else 0.0
            raw_weights[c6] = w_val if (math.isfinite(w_val) and w_val > 0.0) else 0.0
            stocks_meta.append(
                {
                    "stock_code": c6,
                    "stock_name": str(row.get("stock_name") or c6),
                    "weight": w_val,
                }
            )
            all_codes6.add(c6)

        if not entry_date:
            entry_date = str(ev.get("event_time") or "").strip()[:10]

        if entry_date and (min_entry_date is None or entry_date < min_entry_date):
            min_entry_date = entry_date

        w_sum = sum(raw_weights.values())
        if w_sum > 0.0:
            norm_weights = {c: w / w_sum for c, w in raw_weights.items()}
        elif stocks_meta:
            eq = 1.0 / len(stocks_meta)
            norm_weights = {s["stock_code"]: eq for s in stocks_meta}
        else:
            norm_weights = {}
        for s in stocks_meta:
            s["weight"] = round(norm_weights.get(s["stock_code"], 0.0), 6)

        parsed_events.append(
            {
                "research_event_id": eid,
                "title": title,
                "user_note": str(ev.get("user_note") or ""),
                "event_time": str(ev.get("event_time") or ""),
                "event_type": str(ev.get("event_type") or ""),
                "domain_id": ev.get("domain_id"),
                "theme_id": ev.get("theme_id"),
                "status": str(ev.get("status") or "active"),
                "entry_date": entry_date,
                "stocks": stocks_meta,
                "norm_weights": norm_weights,
            }
        )

    market_db = get_market_db_path(configured_only=True)
    latest_trade_day: str | None = None
    open_days: list[str] = []
    stock_close_map: dict[str, dict[str, float]] = {}
    bm_close_map: dict[str, float] = {}

    if market_db is not None and market_db.is_file() and min_entry_date:
        try:
            latest_trade_day = get_latest_market_trade_day(store_path=market_db)
        except Exception:
            latest_trade_day = None
        if latest_trade_day and min_entry_date <= latest_trade_day:
            try:
                open_days = get_open_trade_days(min_entry_date, latest_trade_day, store_path=market_db)
            except Exception:
                open_days = []

            if open_days:
                query_start = open_days[0]
                query_end = open_days[-1]
                for c6 in sorted(all_codes6):
                    try:
                        bars = get_stock_daily(c6, query_start, query_end, adj_mode="hfq", store_path=market_db)
                    except Exception:
                        bars = []
                    day_px: dict[str, float] = {}
                    for b in bars:
                        td = str(b.get("trade_day") or "")
                        c_val = b.get("close")
                        if td and c_val is not None:
                            try:
                                fv = float(c_val)
                                if math.isfinite(fv) and fv > 0.0:
                                    day_px[td] = fv
                            except (TypeError, ValueError):
                                pass
                    stock_close_map[c6] = day_px

                try:
                    bm_bars = get_index_daily(bm_code, query_start, query_end, store_path=market_db)
                except Exception:
                    bm_bars = []
                for b in bm_bars:
                    td = str(b.get("trade_day") or "")
                    c_val = b.get("close")
                    if td and c_val is not None:
                        try:
                            fv = float(c_val)
                            if math.isfinite(fv) and fv > 0.0:
                                bm_close_map[td] = fv
                        except (TypeError, ValueError):
                            pass

    review_items: list[dict[str, Any]] = []
    for ev in parsed_events:
        entry_date = ev["entry_date"]
        entry_idx: int | None = None
        effective_entry_trade_date: str | None = None
        if entry_date and open_days:
            pos = bisect.bisect_left(open_days, entry_date)
            if pos < len(open_days):
                entry_idx = pos
                effective_entry_trade_date = open_days[pos]

        horizons_out: dict[str, dict[str, Any]] = {}
        for h in REVIEW_HORIZONS:
            horizons_out[str(h)] = _compute_window_horizon(
                horizon=h,
                entry_idx=entry_idx,
                open_days=open_days,
                basket_weights=ev["norm_weights"],
                stock_close_map=stock_close_map,
                bm_close_map=bm_close_map,
            )

        # Primary settled horizon for top-level status / mistake tag: T+20 -> T+60 -> T+5
        primary_h: dict[str, Any] | None = None
        for pref in ("20", "60", "5"):
            if horizons_out[pref]["status"] == "settled":
                primary_h = horizons_out[pref]
                break

        is_mistake = bool(primary_h["is_mistake"]) if primary_h else False
        primary_max_dd = primary_h["max_drawdown_pct"] if primary_h else None
        if primary_h is None:
            outcome_label = "pending"
        elif is_mistake:
            outcome_label = "mistake"
        elif primary_h.get("excess_return_pct") is not None and float(primary_h["excess_return_pct"]) > 0.0:
            outcome_label = "beat_benchmark"
        elif float(primary_h.get("return_pct") or 0.0) >= 0.0:
            outcome_label = "positive"
        else:
            outcome_label = "underperform"

        review_items.append(
            {
                "research_event_id": ev["research_event_id"],
                "title": ev["title"],
                "user_note": ev["user_note"],
                "event_time": ev["event_time"],
                "event_type": ev["event_type"],
                "domain_id": ev["domain_id"],
                "theme_id": ev["theme_id"],
                "status": ev["status"],
                "entry_date": entry_date,
                "effective_entry_trade_date": effective_entry_trade_date,
                "symbols": [s["stock_code"] for s in ev["stocks"]],
                "weights": {s["stock_code"]: s["weight"] for s in ev["stocks"]},
                "stocks": ev["stocks"],
                "horizons": horizons_out,
                "primary_horizon_days": primary_h["horizon_days"] if primary_h else None,
                "max_drawdown_pct": primary_max_dd,
                "is_mistake": is_mistake,
                "outcome_label": outcome_label,
            }
        )

    # Aggregate summary per horizon
    summary_by_horizon: dict[str, dict[str, Any]] = {}
    total_count = len(review_items)
    for h in REVIEW_HORIZONS:
        hk = str(h)
        settled_rows = [
            it["horizons"][hk]
            for it in review_items
            if it["horizons"][hk]["status"] == "settled" and it["horizons"][hk]["return_pct"] is not None
        ]
        pending_count = total_count - len(settled_rows)
        returns = [float(r["return_pct"]) for r in settled_rows]
        excesses = [float(r["excess_return_pct"]) for r in settled_rows if r["excess_return_pct"] is not None]
        wins = [r for r in returns if r > 0.0]
        losses = [r for r in returns if r < 0.0]
        beat_count = sum(1 for ex in excesses if ex > 0.0)
        mistake_count = sum(1 for r in settled_rows if r["is_mistake"])

        if wins and losses:
            avg_win = sum(wins) / len(wins)
            avg_loss = abs(sum(losses) / len(losses))
            payoff_ratio: float | None = round(avg_win / avg_loss, 2) if avg_loss > 1e-12 else None
        else:
            payoff_ratio = None

        summary_by_horizon[hk] = {
            "horizon_days": h,
            "label": f"T+{h}",
            "total_hypotheses": total_count,
            "settled_count": len(settled_rows),
            "pending_count": pending_count,
            "win_rate_pct": round(len(wins) / len(returns) * 100.0, 2) if returns else None,
            "beat_benchmark_rate_pct": round(beat_count / len(excesses) * 100.0, 2) if excesses else None,
            "avg_return_pct": round(sum(returns) / len(returns), 2) if returns else None,
            "avg_excess_pct": round(sum(excesses) / len(excesses), 2) if excesses else None,
            "payoff_ratio": payoff_ratio,
            "mistake_count": mistake_count,
        }

    return {
        "generated_at": generated_at,
        "latest_trade_day": latest_trade_day,
        "benchmark_code": bm_code,
        "horizons": list(REVIEW_HORIZONS),
        "total_hypotheses": total_count,
        "summary_by_horizon": summary_by_horizon,
        "items": review_items,
        "writes_performed": False,
        "llm_calls": 0,
        "provenance": {
            "source": "serendipity_app.sqlite (research_event_v2 + research_basket_v2) + qdc_market.sqlite (hfq)",
            "pricing_mode": "hfq",
            "adr_01": "按真实交易日序列偏移结算 T+5/T+20/T+60，零前视泄露",
            "adr_02": "未满期或缺失数据返回 null + pending，绝不补 0",
            "adr_05": "只读复盘，不修改主观评分",
        },
    }
