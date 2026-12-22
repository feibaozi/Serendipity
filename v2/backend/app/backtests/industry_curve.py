"""Daily industry curves for strict static backtests.

The first version uses each position's fixed target weight and resolves the
industry hierarchy on every open trading date.  It is deliberately separate
from the V1 portfolio executor: a missing historical industry fact blocks this
analysis and never changes the original backtest result.
"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, Iterable, Iterator

from app.backtests.industry_attribution import INDUSTRY_LEVELS
from app.backtests.static_executor import get_static_backtest
from app.db.connection import get_conn, init_db
from app.market_universe.choice_industry_membership import get_choice_industry_membership_evidence
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


INDUSTRY_CURVE_VERSION = "industry_curve_v1"
INDUSTRY_CURVE_MODES = {"strict", "partial"}
UNCLASSIFIED_SECTOR_CODE = "__unclassified__"
UNCLASSIFIED_SECTOR_NAME = "待归属行业"
UNCLASSIFIED_SOURCE_ID = "unresolved/historical_membership"


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _membership_level(row: dict[str, Any]) -> str:
    try:
        raw = json.loads(row.get("raw_json") or "{}")
    except (TypeError, ValueError):
        raw = {}
    return str(raw.get("membership_level") or "").lower()


def _resolve_level_rows(
    intervals: list[dict[str, Any]],
    trade_date: str,
    level: str,
) -> list[dict[str, Any]]:
    return [
        row
        for row in intervals
        if _membership_level(row) == level
        and str(row["in_date"]) <= trade_date
        and (row.get("out_date") is None or str(row["out_date"]) > trade_date)
    ]


def _load_open_dates(start_date: str, end_date: str) -> list[str]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT DISTINCT trade_date FROM trade_calendar_v2 "
            "WHERE market='CN_A_SHARE' AND is_open=1 AND trade_date>=? AND trade_date<=? "
            "ORDER BY trade_date",
            (start_date, end_date),
        ).fetchall()
        return [str(row["trade_date"]) for row in rows]
    finally:
        conn.close()


def _load_intervals(stock_codes: list[str], start_date: str, end_date: str) -> dict[str, list[dict[str, Any]]]:
    if not stock_codes:
        return {}
    placeholders = ",".join("?" for _ in stock_codes)
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT stock_code, sector_code, sector_name, in_date, out_date,
                   source_id, quality_status, raw_json
            FROM sector_membership_interval_v2
            WHERE sector_type='industry'
              AND stock_code IN ({placeholders})
              AND in_date<=?
              AND (out_date IS NULL OR out_date>?)
              AND source_id=?
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed', 'reviewed')
            ORDER BY stock_code, in_date DESC, sector_code
            """,
            [*stock_codes, end_date, start_date, CHOICE_SECTOR_SOURCE_ID],
        ).fetchall()
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            item = dict(row)
            grouped[str(item["stock_code"])].append(item)
        return dict(grouped)
    finally:
        conn.close()


def _iter_daily_prices(
    *,
    open_dates: list[str],
    stock_codes: list[str],
    start_date: str,
    end_date: str,
) -> Iterator[tuple[str, dict[str, dict[str, Any]]]]:
    """Stream one date of selected stock prices at a time."""

    if not stock_codes:
        for trade_date in open_dates:
            yield trade_date, {}
        return
    placeholders = ",".join("?" for _ in stock_codes)
    conn = get_conn()
    try:
        cursor = conn.execute(
            f"""
            WITH ranked AS (
                SELECT d.stock_code, d.trade_date, d.open, d.close,
                       d.quality_status, d.source_id,
                       ROW_NUMBER() OVER (
                           PARTITION BY d.stock_code, d.trade_date
                           ORDER BY CASE LOWER(COALESCE(d.quality_status, 'unknown'))
                               WHEN 'verified' THEN 0 WHEN 'passed' THEN 1
                               WHEN 'ok' THEN 2 WHEN 'warning' THEN 3
                               WHEN 'degraded' THEN 4 ELSE 5 END,
                               d.fetched_at DESC, d.source_id ASC
                       ) AS row_rank
                FROM stock_daily_v2 d
                WHERE d.stock_code IN ({placeholders})
                  AND d.trade_date>=? AND d.trade_date<=?
            )
            SELECT stock_code, trade_date, open, close, quality_status, source_id
            FROM ranked
            WHERE row_rank=1
              AND (open IS NOT NULL OR close IS NOT NULL)
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
            ORDER BY trade_date, stock_code
            """,
            [*stock_codes, start_date, end_date],
        )
        next_row = cursor.fetchone()
        for trade_date in open_dates:
            daily: dict[str, dict[str, Any]] = {}
            while next_row is not None and str(next_row["trade_date"]) < trade_date:
                next_row = cursor.fetchone()
            while next_row is not None and str(next_row["trade_date"]) == trade_date:
                daily[str(next_row["stock_code"])] = dict(next_row)
                next_row = cursor.fetchone()
            yield trade_date, daily
    finally:
        conn.close()


def build_daily_industry_curve(
    *,
    positions: list[dict[str, Any]],
    open_dates: list[str],
    daily_prices: Iterable[tuple[str, dict[str, dict[str, Any]]]],
    intervals_by_stock: dict[str, list[dict[str, Any]]],
    level: str = "l3",
    mode: str = "strict",
) -> dict[str, Any]:
    """Build a daily fixed-target-weight industry curve from supplied facts.

    ``strict`` blocks when a historical membership is missing.  ``partial``
    keeps the real stock return in an explicit unclassified bucket instead of
    inventing a historical industry label.  Price gaps still block both modes.
    """

    normalized_level = str(level or "l3").lower()
    if normalized_level not in INDUSTRY_LEVELS:
        raise ValueError(f"Unsupported industry curve level: {level}")
    normalized_mode = str(mode or "strict").lower()
    if normalized_mode not in INDUSTRY_CURVE_MODES:
        raise ValueError(f"Unsupported industry curve mode: {mode}")

    states = {
        str(position["stock_code"]): {
            "position": position,
            "last_close": None,
        }
        for position in positions
    }
    industry_nav: dict[tuple[str, str], float] = {}
    curve_rows: list[dict[str, Any]] = []
    daily_summary: list[dict[str, Any]] = []
    price_gap_sample: list[dict[str, str]] = []
    membership_gap_sample: list[dict[str, str]] = []
    unresolved_membership_count = 0
    multi_membership_count = 0

    for trade_date, prices in daily_prices:
        groups: dict[tuple[str, str], dict[str, Any]] = defaultdict(
            lambda: {
                "weight": 0.0,
                "contribution": 0.0,
                "returns": [],
                "winner_count": 0,
                "loser_count": 0,
                "flat_count": 0,
                "stale_mark_count": 0,
                "classification_status": "verified",
                "unresolved_membership_count": 0,
                "source_ids": set(),
                "stock_codes": [],
            }
        )
        cash_weight = 0.0
        stale_mark_count = 0
        entered_weight = 0.0

        for stock_code, state in states.items():
            position = state["position"]
            weight = _as_float(position.get("weight"))
            entry_date = str(position.get("actual_entry_date") or "")
            if not entry_date or trade_date < entry_date:
                cash_weight += weight
                continue
            row = prices.get(stock_code)
            if trade_date == entry_date:
                open_price = row.get("open") if row else None
                if open_price is None:
                    if len(price_gap_sample) < 100:
                        price_gap_sample.append({"stock_code": stock_code, "trade_date": trade_date})
                    continue
                state["last_close"] = _as_float(row.get("close"), _as_float(open_price)) if row else _as_float(open_price)
                daily_return = (
                    _as_float(row.get("close")) / _as_float(open_price) - 1.0
                    if row and row.get("close") is not None and _as_float(open_price) != 0
                    else 0.0
                )
            else:
                previous_close = state.get("last_close")
                close_price = row.get("close") if row else None
                if close_price is None:
                    daily_return = 0.0
                    stale_mark_count += 1
                elif previous_close in (None, 0):
                    if len(price_gap_sample) < 100:
                        price_gap_sample.append({"stock_code": stock_code, "trade_date": trade_date})
                    continue
                else:
                    daily_return = _as_float(close_price) / _as_float(previous_close) - 1.0
                    state["last_close"] = _as_float(close_price)

            entered_weight += weight
            intervals = intervals_by_stock.get(stock_code, [])
            level_rows = _resolve_level_rows(intervals, trade_date, normalized_level)
            if not level_rows:
                if normalized_mode == "strict":
                    if len(membership_gap_sample) < 100:
                        membership_gap_sample.append({"stock_code": stock_code, "trade_date": trade_date})
                    continue
                unresolved_membership_count += 1
                level_rows = [None]
            else:
                if len(level_rows) > 1:
                    multi_membership_count += len(level_rows) - 1
            allocation_count = len(level_rows)
            allocation_weight = weight / allocation_count if allocation_count else 0.0
            for level_row in level_rows:
                if level_row is None:
                    key = (UNCLASSIFIED_SECTOR_CODE, UNCLASSIFIED_SECTOR_NAME)
                    classification_status = "unresolved"
                else:
                    key = (str(level_row["sector_code"]), str(level_row["sector_name"]))
                    classification_status = "verified"
                group = groups[key]
                group["weight"] += allocation_weight
                group["contribution"] += allocation_weight * daily_return
                group["returns"].append(daily_return)
                group["winner_count"] += int(daily_return > 0)
                group["loser_count"] += int(daily_return < 0)
                group["flat_count"] += int(daily_return == 0)
                group["stale_mark_count"] += int(row is None or row.get("close") is None)
                group["classification_status"] = classification_status
                group["unresolved_membership_count"] += int(classification_status == "unresolved")
                group["source_ids"].add(
                    UNCLASSIFIED_SOURCE_ID
                    if classification_status == "unresolved"
                    else str(level_row.get("source_id") or "")
                )
                group["stock_codes"].append(stock_code)

        if price_gap_sample or (normalized_mode == "strict" and membership_gap_sample):
            return {
                "status": "blocked",
                "strict_ready": False,
                "reason": "industry_curve_price_or_membership_gap",
                "rows": [],
                "daily_summary": [],
                "price_gap_sample": price_gap_sample,
                "membership_gap_sample": membership_gap_sample,
                "mode": normalized_mode,
            }

        date_rows: list[dict[str, Any]] = []
        for (sector_code, sector_name), group in sorted(groups.items()):
            weight = group["weight"]
            industry_return = group["contribution"] / weight if weight else 0.0
            key = (sector_code, sector_name)
            industry_nav[key] = industry_nav.get(key, 1.0) * (1.0 + industry_return)
            date_rows.append(
                {
                    "trade_date": trade_date,
                    "sector_code": sector_code,
                    "sector_name": sector_name,
                    "level": normalized_level,
                    "classification_status": group.get("classification_status", "verified"),
                    "position_count": len(group["stock_codes"]),
                    "weight_pct": weight * 100.0,
                    "industry_return_pct": industry_return * 100.0,
                    "contribution_pct": group["contribution"] * 100.0,
                    "industry_nav": industry_nav[key],
                    "winner_count": group["winner_count"],
                    "loser_count": group["loser_count"],
                    "flat_count": group["flat_count"],
                    "stale_mark_count": group["stale_mark_count"],
                    "unresolved_membership_count": int(
                        group.get("unresolved_membership_count", 0)
                    ),
                    "source_ids": sorted(source_id for source_id in group["source_ids"] if source_id),
                    "stock_codes": sorted(group["stock_codes"]),
                }
            )
        curve_rows.extend(date_rows)
        daily_summary.append(
            {
                "trade_date": trade_date,
                "industry_count": len(date_rows),
                "entered_weight_pct": entered_weight * 100.0,
                "cash_weight_pct": cash_weight * 100.0,
                "stale_mark_count": stale_mark_count,
                "unresolved_membership_count": sum(
                    int(group.get("unresolved_membership_count", 0))
                    for group in groups.values()
                ),
                "quality_status": (
                    "partial"
                    if stale_mark_count
                    or any(group.get("classification_status") == "unresolved" for group in groups.values())
                    else "passed"
                ),
            }
        )

    status = "partial" if unresolved_membership_count else "ready"
    return {
        "status": status,
        "strict_ready": not unresolved_membership_count,
        "rows": curve_rows,
        "daily_summary": daily_summary,
        "price_gap_sample": [],
        "membership_gap_sample": membership_gap_sample,
        "unresolved_membership_pair_count": unresolved_membership_count,
        "mode": normalized_mode,
        "provenance": {
            "curve_version": INDUSTRY_CURVE_VERSION,
            "mode": normalized_mode,
            "weight_policy": "fixed_position_target_weight",
            "membership_policy": "in_date <= trade_date < out_date; NULL out_date is current",
            "source_id": CHOICE_SECTOR_SOURCE_ID,
            "taxonomy": "choice",
            "multi_membership_policy": "equal_weight_across_complete_paths",
            "daily_return_policy": "entry_day close/open; later close/previous_close; stale close carries forward with zero return",
            "current_label_fallback": False,
            "unclassified_policy": (
                "missing historical membership keeps real stock return in an explicit unclassified bucket"
                if normalized_mode == "partial"
                else "missing historical membership blocks the curve"
            ),
        },
    }


def _blocked_payload(
    *, run_id: str, level: str, mode: str, evidence: dict[str, Any]
) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "status": "blocked",
        "strict_ready": False,
        "curve_version": INDUSTRY_CURVE_VERSION,
        "level": level,
        "mode": mode,
        "reason": str(evidence.get("reason") or "industry_membership_evidence_incomplete"),
        "rows": [],
        "daily_summary": [],
        "quality_gate": evidence,
        "provenance": {
            "membership_table": "sector_membership_interval_v2",
            "current_label_fallback": False,
            "mode": mode,
            "source_id": CHOICE_SECTOR_SOURCE_ID,
            "taxonomy": "choice",
        },
    }


def get_static_backtest_industry_curve(
    run_id: str,
    *,
    level: str = "l3",
    mode: str = "strict",
) -> dict[str, Any] | None:
    """Build a strict daily industry curve without changing the saved run."""

    normalized_level = str(level or "l3").lower()
    if normalized_level not in INDUSTRY_LEVELS:
        raise ValueError(f"Unsupported industry curve level: {level}")
    normalized_mode = str(mode or "strict").lower()
    if normalized_mode not in INDUSTRY_CURVE_MODES:
        raise ValueError(f"Unsupported industry curve mode: {mode}")
    run = get_static_backtest(run_id)
    if run is None:
        return None
    positions = run.get("positions") or []
    start_date = str(run.get("entry_date") or "")
    end_date = str(run.get("exit_date") or run.get("requested_end_date") or start_date)
    if not positions or not start_date or not end_date:
        return {
            "run_id": run_id,
            "status": "blocked",
            "strict_ready": False,
            "curve_version": INDUSTRY_CURVE_VERSION,
            "level": normalized_level,
            "mode": normalized_mode,
            "reason": "backtest_positions_or_dates_missing",
            "rows": [],
            "daily_summary": [],
        }

    stock_codes = sorted({str(row.get("stock_code") or "") for row in positions if row.get("stock_code")})
    from app.db.connection import get_market_db_path

    if get_market_db_path(configured_only=True) is not None:
        from app.platform_data.query_facade import get_backtest_price_grid

        grid = get_backtest_price_grid(
            stock_codes,
            start_date,
            end_date,
            pricing_mode=str(run.get("pricing_mode") or "hfq"),
        )
        open_dates = list(grid.get("open_dates") or [])
        prices_map = grid.get("prices") or {}
        industries_map = grid.get("industries") or {}
        qdc_intervals: dict[str, list[dict[str, Any]]] = {}
        for code in stock_codes:
            ind = industries_map.get(code)
            if not isinstance(ind, dict):
                continue
            rows_for_code: list[dict[str, Any]] = []
            for lvl, name_key in (("l1", "l1_name"), ("l2", "l2_name"), ("l3", "l3_name")):
                sec_name = str(ind.get(name_key) or "").strip()
                if sec_name:
                    rows_for_code.append(
                        {
                            "stock_code": code,
                            "sector_code": f"qdc_sw_{lvl}_{sec_name}",
                            "sector_name": sec_name,
                            "in_date": "1990-01-01",
                            "out_date": None,
                            "source_id": "qdc/stock_industry",
                            "quality_status": "verified",
                            "raw_json": json.dumps({"membership_level": lvl}, ensure_ascii=False),
                        }
                    )
            if rows_for_code:
                qdc_intervals[code] = rows_for_code

        def _qdc_price_iter() -> Iterator[tuple[str, dict[str, dict[str, Any]]]]:
            for td in open_dates:
                day_map: dict[str, dict[str, Any]] = {}
                for code in stock_codes:
                    bar = (prices_map.get(code) or {}).get(td)
                    if bar is not None:
                        day_map[code] = {
                            "stock_code": code,
                            "trade_date": td,
                            "open": bar.get("open"),
                            "close": bar.get("close"),
                            "quality_status": "verified",
                            "source_id": "qdc/stock_daily",
                        }
                yield td, day_map

        qdc_evidence = {
            "strict_ready": len(qdc_intervals) == len(stock_codes),
            "source_ids": ["qdc/stock_daily", "qdc/stock_industry"],
            "mode": "qdc_native",
        }
        result = build_daily_industry_curve(
            positions=[dict(row) for row in positions],
            open_dates=open_dates,
            daily_prices=_qdc_price_iter(),
            intervals_by_stock=qdc_intervals,
            level=normalized_level,
            mode=normalized_mode,
        )
        result.update(
            {
                "run_id": run_id,
                "curve_version": INDUSTRY_CURVE_VERSION,
                "level": normalized_level,
                "mode": normalized_mode,
                "entry_date": start_date,
                "exit_date": end_date,
                "quality_gate": qdc_evidence,
                "source_ids": qdc_evidence["source_ids"],
            }
        )
        return result

    evidence = get_choice_industry_membership_evidence(
        start_date=start_date,
        end_date=end_date,
        stock_codes=stock_codes,
        sample_limit=1,
    )
    if not evidence.get("strict_ready") and normalized_mode == "strict":
        return _blocked_payload(
            run_id=run_id,
            level=normalized_level,
            mode=normalized_mode,
            evidence=evidence,
        )

    open_dates = _load_open_dates(start_date, end_date)
    intervals = _load_intervals(stock_codes, start_date, end_date)
    result = build_daily_industry_curve(
        positions=[dict(row) for row in positions],
        open_dates=open_dates,
        daily_prices=_iter_daily_prices(
            open_dates=open_dates,
            stock_codes=stock_codes,
            start_date=start_date,
            end_date=end_date,
        ),
        intervals_by_stock=intervals,
        level=normalized_level,
        mode=normalized_mode,
    )
    if result.get("status") != "ready":
        result.update(
            {
                "run_id": run_id,
                "curve_version": INDUSTRY_CURVE_VERSION,
                "level": normalized_level,
                "mode": normalized_mode,
                "quality_gate": evidence,
            }
        )
        return result
    result.update(
        {
            "run_id": run_id,
            "curve_version": INDUSTRY_CURVE_VERSION,
            "level": normalized_level,
            "mode": normalized_mode,
            "entry_date": start_date,
            "exit_date": end_date,
            "quality_gate": evidence,
            "source_ids": evidence.get("source_ids") or [],
        }
    )
    return result
