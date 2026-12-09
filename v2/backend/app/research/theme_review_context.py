"""Read-only historical validation context for one theme."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.research.conclusion_robustness import build_conclusion_robustness_aggregate


THEME_REVIEW_CONTEXT_VERSION = "theme_review_context_v2"
SUPPORTED_HORIZONS = (5, 10, 20)


def _date10(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        return raw[:10]
    if len(raw) >= 8 and raw[:8].isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    return ""


def _before_trade_date(value: Any) -> str:
    clean = _date10(value)
    if clean:
        return clean
    return datetime.now(timezone.utc).astimezone().date().isoformat()


def _loads(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(str(value or "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def _settlement_trade_date(detail_value: Any, status: Any, horizon: int) -> str | None:
    """Read the real outcome date; calc_date is only the persistence date."""
    if str(status or "").strip() != "settled":
        return None
    detail = _loads(detail_value)
    for value in detail.get("curve") or []:
        day_index = _number(value.get("day_index")) if isinstance(value, dict) else None
        if day_index is not None and int(day_index) == horizon:
            curve_date = _date10(value.get("trade_date"))
            if curve_date:
                return curve_date
    dates: list[str] = []
    benchmark = detail.get("benchmark")
    if isinstance(benchmark, dict):
        benchmark_date = _date10(benchmark.get("exit_trade_date"))
        if benchmark_date:
            dates.append(benchmark_date)
    for value in detail.get("stocks") or []:
        if isinstance(value, dict):
            exit_date = _date10(value.get("exit_trade_date"))
            if exit_date:
                dates.append(exit_date)
    if not dates:
        for value in (detail.get("attribution") or {}).get("stocks") or []:
            if isinstance(value, dict):
                exit_date = _date10(value.get("exit_trade_date"))
                if exit_date:
                    dates.append(exit_date)
    if not dates:
        for value in detail.get("curve") or []:
            if isinstance(value, dict):
                curve_date = _date10(value.get("trade_date"))
                if curve_date:
                    dates.append(curve_date)
    return max(dates) if dates else None


def _latest_returns(
    conn,
    event_ids: list[str],
    before_trade_date: str,
) -> dict[tuple[str, int], dict[str, Any]]:
    if not event_ids:
        return {}
    placeholders = ",".join("?" for _ in event_ids)
    rows = conn.execute(
        f"""
        SELECT research_event_id, horizon_days, calc_date,
               basket_return_pct, benchmark_return_pct, excess_return_pct,
               max_drawdown_pct, status, detail_json, created_at
        FROM research_basket_return_v2
        WHERE research_event_id IN ({placeholders})
          AND calc_date IS NOT NULL
          AND horizon_days IN (5, 10, 20)
        ORDER BY research_event_id, horizon_days, created_at DESC, calc_date DESC
        """,
        event_ids,
    ).fetchall()
    latest: dict[tuple[str, int], dict[str, Any]] = {}
    for row in rows:
        settlement_trade_date = _settlement_trade_date(
            row["detail_json"],
            row["status"],
            int(row["horizon_days"]),
        )
        if not settlement_trade_date or settlement_trade_date > before_trade_date:
            continue
        key = (str(row["research_event_id"]), int(row["horizon_days"]))
        if key not in latest:
            latest[key] = {
                **dict(row),
                "settlement_trade_date": settlement_trade_date,
            }
    return latest


def _basket_members(
    conn,
    event_ids: list[str],
) -> dict[str, list[dict[str, Any]]]:
    if not event_ids:
        return {}
    placeholders = ",".join("?" for _ in event_ids)
    rows = conn.execute(
        f"""
        SELECT research_event_id, stock_code, stock_name, weight
        FROM research_basket_v2
        WHERE research_event_id IN ({placeholders})
        ORDER BY research_event_id, stock_code
        """,
        event_ids,
    ).fetchall()
    members: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        members.setdefault(str(row["research_event_id"]), []).append(
            {
                "stock_code": str(row["stock_code"] or "").strip(),
                "stock_name": row["stock_name"],
                "weight": _number(row["weight"]),
            }
        )
    return members


def _attribution_row(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    return {
        "stock_code": str(value.get("stock_code") or "").strip() or None,
        "stock_name": value.get("stock_name"),
        "weight": _number(value.get("weight")),
        "return_pct": _number(value.get("return_pct")),
        "contribution_pct": _number(value.get("contribution_pct")),
        "max_drawdown_pct": _number(value.get("max_drawdown_pct")),
    }


def _attribution_summary(detail_value: Any, basket_stock_count: int) -> dict[str, Any]:
    detail = _loads(detail_value)
    attribution = detail.get("attribution") if isinstance(detail.get("attribution"), dict) else {}
    stocks = [
        row
        for value in (attribution.get("stocks") or [])
        for row in [_attribution_row(value)]
        if row and row.get("stock_code")
    ]
    contributors = [
        row
        for value in (attribution.get("top_contributors") or [])
        for row in [_attribution_row(value)]
        if row and row.get("stock_code")
    ]
    drags = [
        row
        for value in (attribution.get("top_drags") or [])
        for row in [_attribution_row(value)]
        if row and row.get("stock_code")
    ]
    if not contributors:
        contributors = sorted(
            [row for row in stocks if (row.get("contribution_pct") or 0) > 0],
            key=lambda row: float(row.get("contribution_pct") or 0),
            reverse=True,
        )[:5]
    if not drags:
        drags = sorted(
            [row for row in stocks if (row.get("contribution_pct") or 0) < 0],
            key=lambda row: float(row.get("contribution_pct") or 0),
        )[:5]
    covered_count = len(stocks)
    if not covered_count:
        status = "insufficient"
    elif basket_stock_count and covered_count < basket_stock_count:
        status = "partial"
    else:
        status = "available"
    return {
        "status": status,
        "stock_count": basket_stock_count or covered_count,
        "covered_stock_count": covered_count,
        "coverage_pct": round(covered_count / basket_stock_count * 100, 4) if basket_stock_count else None,
        "top_contributors": contributors,
        "top_drags": drags,
        "top1_abs_concentration_pct": _number(attribution.get("top1_abs_concentration_pct")),
        "source_table": "research_basket_return_v2.detail_json",
    }


def _event_action_signal_context(
    conn,
    *,
    domain_id: str,
    theme_id: str,
    event_date: str,
    stock_codes: list[str],
) -> dict[str, Any]:
    clean_codes = sorted({str(code or "").strip() for code in stock_codes if str(code or "").strip()})
    if not clean_codes or not event_date:
        return {
            "status": "missing",
            "source_table": "trade_signal_snapshot_v2",
            "snapshot_date": event_date or None,
            "basket_stock_count": len(clean_codes),
            "matched_stock_count": 0,
            "coverage_pct": 0.0 if clean_codes else None,
            "action_label_counts": {},
            "signals": [],
        }
    placeholders = ",".join("?" for _ in clean_codes)
    rows = conn.execute(
        f"""
        SELECT snapshot_id, stock_code, stock_name, snapshot_date,
               total_score, action_label, scope_status, score_version
        FROM trade_signal_snapshot_v2
        WHERE domain_id = ?
          AND theme_id = ?
          AND snapshot_date = ?
          AND stock_code IN ({placeholders})
        ORDER BY stock_code, updated_at DESC, created_at DESC, snapshot_id DESC
        """,
        [domain_id, theme_id, event_date, *clean_codes],
    ).fetchall()
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        code = str(row["stock_code"] or "").strip()
        if code and code not in latest:
            latest[code] = {
                "stock_code": code,
                "stock_name": row["stock_name"],
                "snapshot_date": row["snapshot_date"],
                "total_score": _number(row["total_score"]),
                "action_label": row["action_label"],
                "scope_status": row["scope_status"],
                "score_version": row["score_version"],
                "source_snapshot_id": row["snapshot_id"],
            }
    signals = list(latest.values())
    action_label_counts: dict[str, int] = {}
    for signal in signals:
        label = str(signal.get("action_label") or "").strip()
        if label:
            action_label_counts[label] = action_label_counts.get(label, 0) + 1
    matched_count = len(signals)
    return {
        "status": "available" if matched_count == len(clean_codes) else "partial" if matched_count else "missing",
        "source_table": "trade_signal_snapshot_v2",
        "snapshot_date": event_date,
        "basket_stock_count": len(clean_codes),
        "matched_stock_count": matched_count,
        "coverage_pct": round(matched_count / len(clean_codes) * 100, 4),
        "action_label_counts": action_label_counts,
        "signals": signals,
    }


def _event_items(
    conn,
    *,
    domain_id: str,
    theme_id: str,
    before_trade_date: str,
    event_limit: int,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT research_event_id, event_time, event_type, domain_id, theme_id,
               chain_node_id, scope_status, status, metadata_json
        FROM research_event_v2
        WHERE domain_id = ?
          AND theme_id = ?
          AND SUBSTR(event_time, 1, 10) < ?
        ORDER BY event_time DESC, created_at DESC, research_event_id DESC
        LIMIT ?
        """,
        (domain_id, theme_id, before_trade_date, event_limit),
    ).fetchall()
    event_ids = [str(row["research_event_id"]) for row in rows]
    returns = _latest_returns(conn, event_ids, before_trade_date)
    basket_members = _basket_members(conn, event_ids)
    items: list[dict[str, Any]] = []
    for row in rows:
        event_id = str(row["research_event_id"])
        metadata = _loads(row["metadata_json"])
        event_date = _date10(row["event_time"])
        members = basket_members.get(event_id, [])
        member_codes = [str(member.get("stock_code") or "") for member in members]
        horizons: dict[str, dict[str, Any]] = {}
        for horizon in SUPPORTED_HORIZONS:
            outcome = returns.get((event_id, horizon))
            horizons[str(horizon)] = {
                "status": str((outcome or {}).get("status") or "missing"),
                "calc_date": (outcome or {}).get("calc_date"),
                "settlement_trade_date": (outcome or {}).get("settlement_trade_date"),
                "basket_return_pct": _number((outcome or {}).get("basket_return_pct")),
                "benchmark_return_pct": _number((outcome or {}).get("benchmark_return_pct")),
                "excess_return_pct": _number((outcome or {}).get("excess_return_pct")),
                "max_drawdown_pct": _number((outcome or {}).get("max_drawdown_pct")),
                "attribution": _attribution_summary(
                    (outcome or {}).get("detail_json"),
                    len(members),
                ) if outcome else _attribution_summary({}, len(members)),
            }
        items.append(
            {
                "research_event_id": event_id,
                "event_date": event_date,
                "event_type": row["event_type"],
                "domain_id": row["domain_id"],
                "theme_id": row["theme_id"],
                "theme_name": str(metadata.get("theme_name") or theme_id),
                "chain_node_id": row["chain_node_id"],
                "scope_status": row["scope_status"],
                "status": row["status"],
                "action_signal": _event_action_signal_context(
                    conn,
                    domain_id=str(row["domain_id"] or domain_id),
                    theme_id=str(row["theme_id"] or theme_id),
                    event_date=event_date,
                    stock_codes=member_codes,
                ),
                "horizons": horizons,
            }
        )
    return items


def _horizon_summary(items: list[dict[str, Any]], horizon: int) -> dict[str, Any]:
    outcomes = [
        (item.get("horizons") or {}).get(str(horizon), {})
        for item in items
    ]
    settled = [row for row in outcomes if row.get("status") == "settled"]
    basket_values = [float(row["basket_return_pct"]) for row in settled if row.get("basket_return_pct") is not None]
    benchmark_values = [float(row["benchmark_return_pct"]) for row in settled if row.get("benchmark_return_pct") is not None]
    excess_values = [float(row["excess_return_pct"]) for row in settled if row.get("excess_return_pct") is not None]
    drawdown_values = [float(row["max_drawdown_pct"]) for row in settled if row.get("max_drawdown_pct") is not None]
    benchmark_wins = sum(value > 0 for value in excess_values)
    robustness = build_conclusion_robustness_aggregate(items, horizon)
    if excess_values:
        status = "available"
    elif settled:
        status = "partial"
    else:
        status = "insufficient"
    return {
        "horizon_days": horizon,
        "status": status,
        "event_count": len(items),
        "settled_event_count": len(settled),
        "coverage_pct": round(len(settled) / len(items) * 100, 4) if items else 0.0,
        "basket_return_count": len(basket_values),
        "benchmark_compared_count": len(benchmark_values),
        "excess_return_count": len(excess_values),
        "average_basket_return_pct": _average(basket_values),
        "average_benchmark_return_pct": _average(benchmark_values),
        "average_excess_return_pct": _average(excess_values),
        "average_max_drawdown_pct": _average(drawdown_values),
        "benchmark_win_rate_pct": round(benchmark_wins / len(excess_values) * 100, 4) if excess_values else None,
        "conclusion_robustness": robustness,
    }


def build_theme_review_context(
    *,
    domain_id: str,
    theme_id: str,
    before_trade_date: str | None = None,
    event_limit: int = 100,
) -> dict[str, Any]:
    """Summarize settled historical research events known before a cutoff date."""
    clean_domain_id = str(domain_id or "").strip()
    clean_theme_id = str(theme_id or "").strip()
    if not clean_domain_id or not clean_theme_id:
        return {"ok": False, "data": None, "error": "domain_id and theme_id are required"}
    cutoff = _before_trade_date(before_trade_date)
    clean_limit = max(1, min(int(event_limit or 100), 1000))
    init_db()
    conn = get_conn()
    try:
        items = _event_items(
            conn,
            domain_id=clean_domain_id,
            theme_id=clean_theme_id,
            before_trade_date=cutoff,
            event_limit=clean_limit,
        )
    finally:
        conn.close()

    horizons = {str(horizon): _horizon_summary(items, horizon) for horizon in SUPPORTED_HORIZONS}
    available_horizons = [row for row in horizons.values() if row["status"] == "available"]
    if not items:
        status = "no_history"
        label = "暂无历史验证"
        reason = "截止日前没有该题材的研究事件，不使用当前数据补造历史结论。"
    elif not available_horizons:
        status = "insufficient"
        label = "历史验证不足"
        reason = "已有研究事件，但没有已结算且具备可比超额收益的标准周期。"
    elif len(available_horizons) < len(SUPPORTED_HORIZONS):
        status = "partial"
        label = "部分周期可验证"
        reason = f"已有 {len(available_horizons)}/{len(SUPPORTED_HORIZONS)} 个标准周期具备可比结算结果。"
    else:
        status = "observed"
        label = "历史验证可用"
        reason = "三个标准周期均有可比结算结果，可作为当前题材判断的历史参考。"

    event_dates = [str(item["event_date"]) for item in items if item.get("event_date")]
    data = {
        "version": THEME_REVIEW_CONTEXT_VERSION,
        "status": status,
        "label": label,
        "reason": reason,
        "domain_id": clean_domain_id,
        "theme_id": clean_theme_id,
        "before_trade_date": cutoff,
        "event_count": len(items),
        "source_event_ids": [str(item["research_event_id"]) for item in items],
        "source_date_range": {
            "min_event_date": min(event_dates) if event_dates else None,
            "max_event_date": max(event_dates) if event_dates else None,
        },
        "horizons": horizons,
        "policy": {
            "read_only": True,
            "future_data_used": False,
            "event_cutoff": "SUBSTR(research_event_v2.event_time, 1, 10) < before_trade_date",
            "settlement_cutoff": "detail_json.curve[day_index=horizon].trade_date <= before_trade_date",
            "signal_cutoff": "trade_signal_snapshot_v2.snapshot_date = research_event_v2.event_time date",
            "unsettled_excluded_from_metrics": True,
            "current_score_not_used": True,
            "action_signal_current_data_fallback": False,
            "disclaimer": "历史验证只提供同题材研究事件的已结算参考，不改变当前评分、信号或交易建议。",
        },
        "source_tables": ["research_event_v2", "research_basket_v2", "research_basket_return_v2", "trade_signal_snapshot_v2"],
        "events": items,
    }
    return {"ok": True, "data": data, "error": None}


__all__ = ["THEME_REVIEW_CONTEXT_VERSION", "build_theme_review_context"]
