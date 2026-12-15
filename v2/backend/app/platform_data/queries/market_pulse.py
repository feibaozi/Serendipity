"""Read-only market pulse query over qdc_market.sqlite (9 broad indices + overseas macro/futures).

Strict invariants (ADR-01, ADR-02, ADR-03, ADR-05):
- Strictly read-only (`?mode=ro` + `PRAGMA query_only=ON`), zero writes, zero external requests.
- Missing observations stay ``None`` (never zero-filled or silently forward-filled).
- Overseas indices and futures carry per-item ``trade_day`` / ``prev_trade_day`` with
  ``source_calendar="source_observed"`` and ``formal_score_impact=False``.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any

from app.platform_data.market_store import connect_ro
from app.platform_data.queries.common import _resolve_store


CORE_BROAD_INDICES: tuple[tuple[str, str, str], ...] = (
    ("000001.XSHG", "上证指数", "SSE"),
    ("399001.XSHE", "深证成指", "SZSE"),
    ("399006.XSHE", "创业板指", "ChiNext"),
    ("000300.XSHG", "沪深300", "HS300"),
    ("000905.XSHG", "中证500", "ZZ500"),
    ("000852.XSHG", "中证1000", "ZZ1000"),
    ("000688.XSHG", "科创50", "STAR50"),
    ("000016.XSHG", "上证50", "SSE50"),
    ("000510.XSHG", "中证A500", "ZZA500"),
)

OVERSEAS_GLOBAL_INDICES: tuple[tuple[str, str], ...] = (
    ("GSPC", "标普500"),
    ("IXIC", "纳斯达克综合"),
    ("DJI", "道琼斯工业"),
    ("HSI", "恒生指数"),
    ("N225", "日经225"),
    ("GDAXI", "德国DAX"),
)

OVERSEAS_US_FUTURES: tuple[tuple[str, str], ...] = (
    ("GC", "COMEX黄金"),
    ("CL", "WTI原油"),
    ("BZ", "布伦特原油"),
    ("HG", "COMEX铜"),
    ("NG", "天然气"),
)


def _pct_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous <= 0:
        return None
    return round((float(current) / float(previous) - 1.0) * 100.0, 2)


def _diff_or_none(left: float | None, right: float | None) -> float | None:
    if left is None or right is None:
        return None
    return round(float(left) - float(right), 2)


def _latest_domain_updated_at(conn: sqlite3.Connection, domain: str) -> str | None:
    row = conn.execute(
        "SELECT published_at FROM dataset_publication WHERE domain=? ORDER BY id DESC LIMIT 1",
        (domain,),
    ).fetchone()
    return str(row["published_at"]) if row and row["published_at"] else None


def _query_broad_indices(
    conn: sqlite3.Connection,
    target_day: str | None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    codes = [spec[0] for spec in CORE_BROAD_INDICES]
    placeholders = ",".join("?" for _ in codes)
    if target_day is not None:
        rows = conn.execute(
            f"""
            WITH dedup AS (
                SELECT index_code, trade_day, open, high, low, close, volume, amount,
                       ROW_NUMBER() OVER (
                           PARTITION BY index_code, trade_day ORDER BY publication_id DESC
                       ) AS rn
                FROM index_daily
                WHERE index_code IN ({placeholders}) AND trade_day <= ?
            ),
            recent AS (
                SELECT index_code, trade_day, open, high, low, close, volume, amount,
                       ROW_NUMBER() OVER (
                           PARTITION BY index_code ORDER BY trade_day DESC
                       ) AS day_rn
                FROM dedup
                WHERE rn = 1
            )
            SELECT index_code, trade_day, open, high, low, close, volume, amount
            FROM recent
            WHERE day_rn <= 15
            ORDER BY index_code ASC, trade_day ASC
            """,
            (*codes, target_day),
        ).fetchall()
    else:
        rows = []

    by_code: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_code.setdefault(str(row["index_code"]), []).append(dict(row))

    items: list[dict[str, Any]] = []
    by_code_summary: dict[str, dict[str, Any]] = {}
    for code, zh_name, alias in CORE_BROAD_INDICES:
        bars = by_code.get(code, [])
        latest = bars[-1] if bars else None
        exact_match = bool(latest is not None and target_day is not None and str(latest["trade_day"]) == target_day)

        if exact_match and latest is not None:
            close_val = float(latest["close"]) if latest["close"] is not None else None
            prev_1d_close = float(bars[-2]["close"]) if len(bars) >= 2 and bars[-2]["close"] is not None else None
            prev_5d_close = float(bars[-6]["close"]) if len(bars) >= 6 and bars[-6]["close"] is not None else None
            pct_1d = _pct_change(close_val, prev_1d_close)
            pct_5d = _pct_change(close_val, prev_5d_close)
            open_val = float(latest["open"]) if latest["open"] is not None else None
            high_val = float(latest["high"]) if latest["high"] is not None else None
            low_val = float(latest["low"]) if latest["low"] is not None else None
            volume_val = float(latest["volume"]) if latest["volume"] is not None else None
            amount_val = float(latest["amount"]) if latest["amount"] is not None else None
            status = "available" if close_val is not None else "missing"
        else:
            close_val = None
            open_val = high_val = low_val = volume_val = amount_val = None
            pct_1d = None
            pct_5d = None
            status = "missing"

        spark_bars = bars[-10:] if bars else []
        sparkline = [
            {
                "trade_day": str(b["trade_day"]),
                "close": round(float(b["close"]), 4) if b["close"] is not None else None,
            }
            for b in spark_bars
        ]

        entry = {
            "index_code": code,
            "name": zh_name,
            "alias": alias,
            "trade_day": target_day if exact_match else None,
            "latest_available_day": str(latest["trade_day"]) if latest is not None else None,
            "observed_on_target_day": exact_match,
            "close": round(close_val, 4) if close_val is not None else None,
            "open": round(open_val, 4) if open_val is not None else None,
            "high": round(high_val, 4) if high_val is not None else None,
            "low": round(low_val, 4) if low_val is not None else None,
            "volume": volume_val,
            "amount": amount_val,
            "pct_1d": pct_1d,
            "pct_5d": pct_5d,
            "sparkline_10d": sparkline,
            "status": status,
        }
        items.append(entry)
        by_code_summary[code] = entry

    hs300 = by_code_summary.get("000300.XSHG") or {}
    zz1000 = by_code_summary.get("000852.XSHG") or {}
    sz50 = by_code_summary.get("000016.XSHG") or {}
    star50 = by_code_summary.get("000688.XSHG") or {}

    scissors = {
        "large_vs_small": {
            "label": "大小盘剪刀差 (沪深300 - 中证1000)",
            "left_code": "000300.XSHG",
            "left_name": "沪深300",
            "right_code": "000852.XSHG",
            "right_name": "中证1000",
            "diff_1d_pct": _diff_or_none(hs300.get("pct_1d"), zz1000.get("pct_1d")),
            "diff_5d_pct": _diff_or_none(hs300.get("pct_5d"), zz1000.get("pct_5d")),
        },
        "value_vs_star": {
            "label": "价值/科创剪刀差 (上证50 - 科创50)",
            "left_code": "000016.XSHG",
            "left_name": "上证50",
            "right_code": "000688.XSHG",
            "right_name": "科创50",
            "diff_1d_pct": _diff_or_none(sz50.get("pct_1d"), star50.get("pct_1d")),
            "diff_5d_pct": _diff_or_none(sz50.get("pct_5d"), star50.get("pct_5d")),
        },
    }
    return items, scissors


def _query_overseas_group(
    conn: sqlite3.Connection,
    category: str,
    specs: tuple[tuple[str, str], ...],
    as_of_day: str | None,
) -> list[dict[str, Any]]:
    symbols = [s[0] for s in specs]
    placeholders = ",".join("?" for _ in symbols)
    where_day = "AND trade_day <= ?" if as_of_day is not None else ""
    params: list[Any] = [category, *symbols]
    if as_of_day is not None:
        params.append(as_of_day)

    rows = conn.execute(
        f"""
        WITH dedup AS (
            SELECT category, symbol, trade_day, name, close, value, unit,
                   ROW_NUMBER() OVER (
                       PARTITION BY category, symbol, trade_day ORDER BY publication_id DESC
                   ) AS rn
            FROM overseas_market_daily
            WHERE category = ? AND symbol IN ({placeholders}) {where_day}
        ),
        recent AS (
            SELECT category, symbol, trade_day, name, close, value, unit,
                   ROW_NUMBER() OVER (
                       PARTITION BY symbol ORDER BY trade_day DESC
                   ) AS day_rn
            FROM dedup
            WHERE rn = 1
        )
        SELECT category, symbol, trade_day, name, close, value, unit
        FROM recent
        WHERE day_rn <= 2
        ORDER BY symbol ASC, trade_day ASC
        """,
        params,
    ).fetchall()

    by_symbol: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_symbol.setdefault(str(row["symbol"]), []).append(dict(row))

    items: list[dict[str, Any]] = []
    for symbol, fallback_name in specs:
        series = by_symbol.get(symbol, [])
        latest = series[-1] if series else None
        prev = series[-2] if len(series) >= 2 else None

        def _val(rec: dict[str, Any] | None) -> float | None:
            if rec is None:
                return None
            raw = rec["close"] if rec["close"] is not None else rec["value"]
            return float(raw) if raw is not None else None

        latest_val = _val(latest)
        prev_val = _val(prev)
        pct_1d = _pct_change(latest_val, prev_val)

        items.append(
            {
                "category": category,
                "symbol": symbol,
                "name": str(latest["name"]) if (latest and latest.get("name")) else fallback_name,
                "unit": str(latest["unit"]) if (latest and latest.get("unit")) else None,
                "trade_day": str(latest["trade_day"]) if latest is not None else None,
                "prev_trade_day": str(prev["trade_day"]) if prev is not None else None,
                "close": round(latest_val, 4) if latest_val is not None else None,
                "prev_close": round(prev_val, 4) if prev_val is not None else None,
                "pct_1d": pct_1d,
                "status": "available" if latest_val is not None else "missing",
                "source_calendar": "source_observed",
                "formal_score_impact": False,
            }
        )
    return items


def get_market_pulse(
    *,
    trade_date: str | None = None,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return read-only broad-index pulse (9 indices + scissors) and overseas macro/futures."""
    if trade_date is not None:
        cleaned = str(trade_date).strip()
        if cleaned:
            date.fromisoformat(cleaned)
            trade_date = cleaned
        else:
            trade_date = None

    resolved = _resolve_store(store_path)
    as_of = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if not resolved.is_file():
        return {
            "status": "unavailable",
            "reason": f"Market database not found: {resolved}",
            "as_of": as_of,
            "trade_date": trade_date,
            "index_platform_updated_at": None,
            "overseas_platform_updated_at": None,
            "broad_indices": [],
            "scissors": {
                "large_vs_small": {
                    "label": "大小盘剪刀差 (沪深300 - 中证1000)",
                    "left_code": "000300.XSHG",
                    "left_name": "沪深300",
                    "right_code": "000852.XSHG",
                    "right_name": "中证1000",
                    "diff_1d_pct": None,
                    "diff_5d_pct": None,
                },
                "value_vs_star": {
                    "label": "价值/科创剪刀差 (上证50 - 科创50)",
                    "left_code": "000016.XSHG",
                    "left_name": "上证50",
                    "right_code": "000688.XSHG",
                    "right_name": "科创50",
                    "diff_1d_pct": None,
                    "diff_5d_pct": None,
                },
            },
            "overseas": {
                "global_indices": [],
                "us_futures": [],
                "source_calendar": "source_observed",
                "formal_score_impact": False,
            },
            "source": "qdc/qdc_market.sqlite",
            "formal_score_impact": False,
            "writes_performed": False,
            "llm_calls": 0,
        }

    conn = connect_ro(resolved)
    try:
        target_day = trade_date
        if target_day is None:
            row = conn.execute("SELECT MAX(trade_day) FROM index_daily").fetchone()
            target_day = str(row[0]) if row and row[0] else None
            if target_day is None:
                row2 = conn.execute("SELECT MAX(trade_day) FROM stock_daily").fetchone()
                target_day = str(row2[0]) if row2 and row2[0] else None

        broad_indices, scissors = _query_broad_indices(conn, target_day)
        global_indices = _query_overseas_group(conn, "global_index", OVERSEAS_GLOBAL_INDICES, target_day)
        us_futures = _query_overseas_group(conn, "us_futures", OVERSEAS_US_FUTURES, target_day)
        idx_updated = _latest_domain_updated_at(conn, "index_daily")
        ovs_updated = _latest_domain_updated_at(conn, "overseas_macro")

        available_idx = sum(1 for item in broad_indices if item["status"] == "available")
        available_ovs = sum(1 for item in (*global_indices, *us_futures) if item["status"] == "available")
        if available_idx == len(CORE_BROAD_INDICES) and available_ovs > 0:
            status = "ready"
        elif available_idx > 0 or available_ovs > 0:
            status = "partial"
        else:
            status = "empty"

        return {
            "status": status,
            "as_of": as_of,
            "trade_date": target_day,
            "index_platform_updated_at": idx_updated,
            "overseas_platform_updated_at": ovs_updated,
            "broad_indices": broad_indices,
            "scissors": scissors,
            "overseas": {
                "global_indices": global_indices,
                "us_futures": us_futures,
                "source_calendar": "source_observed",
                "formal_score_impact": False,
                "note": "海外股指与大宗商品按来源观测日展示，不计入 A 股正式评分（ADR-01/ADR-05）。",
            },
            "source": "qdc/qdc_market.sqlite",
            "formal_score_impact": False,
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()
