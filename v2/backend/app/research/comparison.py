from __future__ import annotations

import json
from datetime import date, datetime, timezone
from statistics import median, pstdev
from typing import Any

from app.db.connection import get_conn, init_db
from app.research.conclusion_robustness import build_conclusion_robustness_aggregate
from app.research.cost_sensitivity import build_cost_sensitivity_summary
from app.research.statistical_inference import build_research_statistical_inference
from app.research.uncertainty import build_research_uncertainty_summary
from app.research.service import (
    RESEARCH_CONCLUSION_READINESS_VERSION,
    RESEARCH_DECISION_CHAIN_VERSION,
    build_research_event_conclusion_readiness,
    build_research_event_explanation,
)
from app.signals.action_review import summarize_trade_signal_reviews


RESEARCH_COMPARISON_VERSION = "research_comparison_rule_v1"
RESEARCH_COMPARISON_MATRIX_VERSION = "research_comparison_matrix_rule_v1"
RESEARCH_EVENT_COMPARISON_VERSION = "research_event_comparison_rule_v1"
RESEARCH_DOMAIN_COMPARISON_VERSION = "research_domain_comparison_rule_v1"
RESEARCH_RECOGNITION_COMPARISON_VERSION = "research_recognition_comparison_rule_v1"
RESEARCH_STABILITY_SUMMARY_VERSION = "research_stability_summary_rule_v1"
RESEARCH_DECISION_CHAIN_COVERAGE_VERSION = "research_decision_chain_coverage_v1"
DEFAULT_HORIZON_DAYS = 5
SUPPORTED_HORIZONS = (5, 10, 20)
PHASE_SCORE_DELTA_EPSILON = 0.01
MIN_DOMAIN_COMPARABLE_EVENTS = 2
MIN_RECOGNITION_COMPARABLE_SETTLED_EVENTS = 5
MIN_STABILITY_OBSERVATION_EVENTS = 2
MIN_STABILITY_STRONG_EVENTS = 5
DECISION_CHAIN_STATUSES = ("complete", "partial", "insufficient")


def _date10(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        return raw[:10]
    if len(raw) >= 8 and raw[:8].isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    return ""


def _validated_as_of_date(value: str | None) -> str:
    effective = str(value or date.today().isoformat()).strip()
    try:
        datetime.strptime(effective, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("统计截止日必须是 YYYY-MM-DD") from exc
    return effective


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _loads(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(str(value or "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def _median(values: list[float]) -> float | None:
    return round(float(median(values)), 4) if values else None


def _stddev(values: list[float]) -> float | None:
    return round(float(pstdev(values)), 4) if values else None


def _return_distribution(values: list[float]) -> list[dict[str, Any]]:
    buckets = (
        ("< -5%", lambda value: value < -5),
        ("-5% 至 0%", lambda value: -5 <= value < 0),
        ("0% 至 5%", lambda value: 0 <= value < 5),
        ("5% 至 10%", lambda value: 5 <= value < 10),
        (">= 10%", lambda value: value >= 10),
    )
    total = len(values)
    return [
        {
            "label": label,
            "count": sum(1 for value in values if predicate(value)),
            "share_pct": round(sum(1 for value in values if predicate(value)) / total * 100, 4) if total else 0.0,
        }
        for label, predicate in buckets
    ]


def _quality_status(settled_count: int, recorded_count: int, total_count: int) -> str:
    if total_count > 0 and settled_count == total_count:
        return "passed"
    if settled_count > 0 or recorded_count > 0:
        return "partial"
    return "insufficient"


def _event_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    settled = [
        row
        for row in rows
        if row.get("return")
        and row["return"].get("status") == "settled"
        and _number(row["return"].get("basket_return_pct")) is not None
    ]
    returns = [_number(row["return"].get("basket_return_pct")) for row in settled]
    benchmark_returns = [_number(row["return"].get("benchmark_return_pct")) for row in settled]
    excess_returns = [
        _number(row["return"].get("excess_return_pct"))
        if _number(row["return"].get("benchmark_return_pct")) is not None
        else None
        for row in settled
    ]
    drawdowns = [_number(row["return"].get("max_drawdown_pct")) for row in settled]
    return {
        "event_count": len(rows),
        "recorded_event_count": sum(1 for row in rows if row.get("return")),
        "settled_event_count": len(settled),
        "ongoing_event_count": sum(1 for row in rows if (row.get("return") or {}).get("status") == "ongoing"),
        "insufficient_data_event_count": sum(1 for row in rows if (row.get("return") or {}).get("status") == "insufficient_data"),
        "settlement_coverage_pct": round(len(settled) / len(rows) * 100, 4) if rows else 0.0,
        "average_basket_return_pct": _average([value for value in returns if value is not None]),
        "average_benchmark_return_pct": _average([value for value in benchmark_returns if value is not None]),
        "average_excess_return_pct": _average([value for value in excess_returns if value is not None]),
        "average_max_drawdown_pct": _average([value for value in drawdowns if value is not None]),
        "benchmark_compared_event_count": sum(1 for value in excess_returns if value is not None),
        "outperformed_event_count": sum(1 for value in excess_returns if value is not None and value > 0),
        "benchmark_win_rate_pct": (
            round(sum(1 for value in excess_returns if value is not None and value > 0) / sum(1 for value in excess_returns if value is not None) * 100, 4)
            if any(value is not None for value in excess_returns)
            else None
        ),
        "status": _quality_status(len(settled), sum(1 for row in rows if row.get("return")), len(rows)),
        "event_ids": [str(row["event"].get("research_event_id")) for row in rows],
        "event_dates": sorted({str(row["event_date"]) for row in rows if row.get("event_date")}),
    }


def _signal_metrics(group: dict[str, Any] | None) -> dict[str, Any] | None:
    if not group:
        return None
    return {
        "snapshot_count": int(group.get("snapshot_count") or 0),
        "review_count": int(group.get("review_count") or 0),
        "settled_count": int(group.get("settled_count") or 0),
        "coverage_pct": group.get("coverage_pct"),
        "average_forward_return_pct": group.get("average_forward_return_pct"),
        "average_excess_return_pct": group.get("average_excess_return_pct"),
        "average_max_drawdown_pct": group.get("average_max_drawdown_pct"),
        "benchmark_compared_count": int(group.get("benchmark_compared_count") or 0),
        "outperformed_count": int(group.get("outperformed_count") or 0),
        "benchmark_win_rate_pct": group.get("benchmark_win_rate_pct"),
        "status": _quality_status(
            int(group.get("settled_count") or 0),
            int(group.get("review_count") or 0),
            int(group.get("review_count") or 0),
        ),
    }


def _load_event_rows(
    *,
    domain_id: str | None,
    theme_id: str | None,
    snapshot_date: str | None,
    horizon_days: int,
    limit: int,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if domain_id:
        clauses.append("e.domain_id = ?")
        params.append(domain_id)
    if theme_id:
        clauses.append("e.theme_id = ?")
        params.append(theme_id)
    if snapshot_date:
        clauses.append("substr(e.event_time, 1, 10) = ?")
        params.append(snapshot_date)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    init_db()
    conn = get_conn()
    try:
        event_rows = conn.execute(
            f"""
            SELECT e.research_event_id, e.event_time, e.domain_id, e.theme_id,
                   e.metadata_json
            FROM research_event_v2 e
            {where_sql}
            ORDER BY e.event_time DESC, e.research_event_id DESC
            LIMIT ?
            """,
            [*params, max(1, min(int(limit), 20000))],
        ).fetchall()
        event_ids = [str(row["research_event_id"]) for row in event_rows]
        if not event_ids:
            return []
        placeholders = ",".join("?" for _ in event_ids)
        return_rows = conn.execute(
            f"""
            SELECT research_event_id, horizon_days, calc_date,
                   basket_return_pct, benchmark_return_pct, excess_return_pct,
                   max_drawdown_pct, status
            FROM research_basket_return_v2
            WHERE research_event_id IN ({placeholders}) AND horizon_days = ?
            ORDER BY research_event_id, calc_date DESC
            """,
            [*event_ids, horizon_days],
        ).fetchall()
    finally:
        conn.close()

    latest_returns: dict[str, dict[str, Any]] = {}
    for row in return_rows:
        event_id = str(row["research_event_id"])
        if event_id not in latest_returns:
            latest_returns[event_id] = dict(row)

    result = []
    for row in event_rows:
        event = dict(row)
        event["metadata"] = _loads(event.pop("metadata_json", "{}"))
        event_date = _date10(event.get("event_time"))
        result.append(
            {
                "event": event,
                "event_date": event_date,
                "theme_name": str(event["metadata"].get("theme_name") or event.get("theme_id") or "未命名题材"),
                "return": latest_returns.get(str(event.get("research_event_id"))),
            }
        )
    return result


def build_research_comparison(
    *,
    domain_id: str | None = None,
    theme_id: str | None = None,
    action_label: str | None = None,
    snapshot_date: str | None = None,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    limit: int = 5000,
) -> dict[str, Any]:
    if horizon_days not in SUPPORTED_HORIZONS:
        raise ValueError(f"研究比较只支持 T+{', T+'.join(str(item) for item in SUPPORTED_HORIZONS)}")

    event_rows = _load_event_rows(
        domain_id=domain_id,
        theme_id=theme_id,
        snapshot_date=snapshot_date,
        horizon_days=horizon_days,
        limit=limit,
    )
    grouped_events: dict[tuple[str, str], list[dict[str, Any]]] = {}
    labels: dict[tuple[str, str], str] = {}
    for row in event_rows:
        event = row["event"]
        key = (str(event.get("domain_id") or "unassigned"), str(event.get("theme_id") or "unassigned"))
        grouped_events.setdefault(key, []).append(row)
        labels[key] = row["theme_name"]

    signal_summary = summarize_trade_signal_reviews(
        domain_id=domain_id,
        theme_id=theme_id,
        action_label=action_label,
        snapshot_date=snapshot_date,
        horizon_days=horizon_days,
        limit=limit,
    )
    signal_horizon = (signal_summary.get("by_horizon") or {}).get(str(horizon_days)) or {}
    signal_groups = {
        (str(group.get("domain_id") or group.get("key", "").split("/", 1)[0] or "unassigned"), str(group.get("theme_id") or group.get("key", "").split("/", 1)[-1] or "unassigned")): group
        for group in signal_horizon.get("by_theme") or []
    }

    rows = []
    keys = set(grouped_events) | set(signal_groups)
    for key in keys:
        event_metrics = _event_metrics(grouped_events[key]) if key in grouped_events else None
        signal_metrics = _signal_metrics(signal_groups.get(key))
        rows.append(
            {
                "key": f"{key[0]}/{key[1]}",
                "domain_id": key[0],
                "theme_id": key[1],
                "theme_name": labels.get(key, key[1]),
                "research": event_metrics,
                "signal": signal_metrics,
                "status": (event_metrics or {}).get("status") or (signal_metrics or {}).get("status") or "insufficient",
            }
        )
    rows.sort(
        key=lambda row: (
            -int((row.get("research") or {}).get("settled_event_count") or 0),
            -int((row.get("signal") or {}).get("settled_count") or 0),
            str(row.get("theme_name") or ""),
        )
    )

    overall_event_metrics = _event_metrics(event_rows) if event_rows else None
    overall_signal_metrics = _signal_metrics(signal_horizon.get("overall"))
    return {
        "comparison_version": RESEARCH_COMPARISON_VERSION,
        "filters": {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "action_label": action_label,
            "snapshot_date": snapshot_date,
            "horizon_days": horizon_days,
            "limit": limit,
        },
        "horizon_days": horizon_days,
        "event_count": len(event_rows),
        "signal_review_count": int(signal_summary.get("review_row_count") or 0),
        "overall": {
            "research": overall_event_metrics,
            "signal": overall_signal_metrics,
        },
        "rows": rows,
        "signal_by_action": signal_horizon.get("by_action") or [],
        "calculated_at": datetime.now(timezone.utc).isoformat(),
    }


def _domain_event_highlight(row: dict[str, Any]) -> dict[str, Any] | None:
    event = row.get("event") or {}
    return_row = row.get("return") or {}
    excess = _number(return_row.get("excess_return_pct"))
    if excess is None or return_row.get("status") != "settled":
        return None
    return {
        "research_event_id": event.get("research_event_id"),
        "event_date": row.get("event_date"),
        "theme_id": event.get("theme_id"),
        "theme_name": row.get("theme_name"),
        "basket_return_pct": _number(return_row.get("basket_return_pct")),
        "benchmark_return_pct": _number(return_row.get("benchmark_return_pct")),
        "excess_return_pct": excess,
    }


def _domain_theme_summaries(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    labels: dict[str, str] = {}
    for row in rows:
        event = row.get("event") or {}
        theme_id = str(event.get("theme_id") or "unassigned")
        grouped.setdefault(theme_id, []).append(row)
        labels[theme_id] = str(row.get("theme_name") or theme_id)
    summaries = []
    for theme_id, theme_rows in grouped.items():
        metrics = _event_metrics(theme_rows)
        summaries.append(
            {
                "theme_id": theme_id,
                "theme_name": labels.get(theme_id, theme_id),
                "event_count": metrics["event_count"],
                "settled_event_count": metrics["settled_event_count"],
                "settlement_coverage_pct": metrics["settlement_coverage_pct"],
                "average_excess_return_pct": metrics["average_excess_return_pct"],
                "status": metrics["status"],
            }
        )
    summaries.sort(
        key=lambda item: (
            -(int(item.get("settled_event_count") or 0)),
            -(
                float(item["average_excess_return_pct"])
                if item.get("average_excess_return_pct") is not None
                else -10**9
            ),
            str(item.get("theme_name") or ""),
        )
    )
    return summaries


def _domain_comparison_conclusion(rows: list[dict[str, Any]]) -> dict[str, Any]:
    comparable = [
        row
        for row in rows
        if int((row.get("metrics") or {}).get("settled_event_count") or 0) >= MIN_DOMAIN_COMPARABLE_EVENTS
        and _number((row.get("metrics") or {}).get("average_excess_return_pct")) is not None
    ]
    if len(comparable) < 2:
        return {
            "code": "insufficient_data",
            "label": "领域样本不足",
            "quality_status": "partial" if rows else "insufficient",
            "reason": f"至少需要两个领域各有 {MIN_DOMAIN_COMPARABLE_EVENTS} 条已结算事件，才能进行领域间结论比较。",
            "comparable_domain_count": len(comparable),
            "winner_domain_id": None,
        }
    ranked = sorted(
        comparable,
        key=lambda row: float((row.get("metrics") or {}).get("average_excess_return_pct") or -10**9),
        reverse=True,
    )
    winner = ranked[0]
    winner_metrics = winner["metrics"]
    return {
        "code": "highest_average_excess",
        "label": "领域间相对表现",
        "quality_status": "passed",
        "reason": (
            f"在满足最低样本门槛的 {len(comparable)} 个领域中，"
            f"{winner['domain_name']} 的平均基准超额收益最高 "
            f"（{winner_metrics['average_excess_return_pct']:.2f}%）。"
        ),
        "comparable_domain_count": len(comparable),
        "winner_domain_id": winner["domain_id"],
    }


def build_research_domain_comparison(
    *,
    domain_id: str | None = None,
    theme_id: str | None = None,
    snapshot_date: str | None = None,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    limit: int = 5000,
) -> dict[str, Any]:
    if horizon_days not in SUPPORTED_HORIZONS:
        raise ValueError(f"研究比较只支持 T+{', T+'.join(str(item) for item in SUPPORTED_HORIZONS)}")

    event_rows = _load_event_rows(
        domain_id=domain_id,
        theme_id=theme_id,
        snapshot_date=snapshot_date,
        horizon_days=horizon_days,
        limit=limit,
    )
    grouped: dict[str, list[dict[str, Any]]] = {}
    domain_names: dict[str, str] = {}
    for row in event_rows:
        event = row.get("event") or {}
        current_domain_id = str(event.get("domain_id") or "unassigned")
        grouped.setdefault(current_domain_id, []).append(row)
        metadata = event.get("metadata") if isinstance(event.get("metadata"), dict) else {}
        domain_names[current_domain_id] = str(
            metadata.get("domain_name") or metadata.get("domain_label") or current_domain_id
        )

    rows = []
    for current_domain_id, domain_rows in grouped.items():
        metrics = _event_metrics(domain_rows)
        themes = _domain_theme_summaries(domain_rows)
        comparable_themes = [
            theme for theme in themes if theme.get("average_excess_return_pct") is not None
        ]
        best_theme = max(
            comparable_themes,
            key=lambda theme: float(theme["average_excess_return_pct"]),
            default=None,
        )
        settled_highlights = [
            highlight
            for highlight in (_domain_event_highlight(row) for row in domain_rows)
            if highlight is not None
        ]
        settled_highlights.sort(key=lambda item: float(item.get("excess_return_pct") or 0), reverse=True)
        rows.append(
            {
                "domain_id": current_domain_id,
                "domain_name": domain_names.get(current_domain_id, current_domain_id),
                "theme_count": len(themes),
                "metrics": metrics,
                "best_event": settled_highlights[0] if settled_highlights else None,
                "worst_event": settled_highlights[-1] if settled_highlights else None,
                "best_theme": best_theme,
                "themes": themes,
            }
        )
    rows.sort(
        key=lambda row: (
            -int((row.get("metrics") or {}).get("settled_event_count") or 0),
            -(float((row.get("metrics") or {}).get("average_excess_return_pct") or -10**9)),
            str(row.get("domain_name") or ""),
        )
    )
    for index, row in enumerate(rows, start=1):
        row["rank"] = index

    overall = _event_metrics(event_rows) if event_rows else {
        "event_count": 0,
        "recorded_event_count": 0,
        "settled_event_count": 0,
        "settlement_coverage_pct": 0.0,
        "status": "insufficient",
    }
    conclusion = _domain_comparison_conclusion(rows)
    return {
        "comparison_version": RESEARCH_DOMAIN_COMPARISON_VERSION,
        "filters": {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "snapshot_date": snapshot_date,
            "horizon_days": horizon_days,
            "limit": limit,
        },
        "horizon_days": horizon_days,
        "domain_count": len(rows),
        "comparable_domain_count": conclusion["comparable_domain_count"],
        "overall": overall,
        "conclusion": conclusion,
        "rows": rows,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
    }


def _source_metrics(row: dict[str, Any], source: str) -> dict[str, Any] | None:
    value = row.get(source)
    return value if isinstance(value, dict) else None


def _source_excess(metrics: dict[str, Any] | None, source: str) -> float | None:
    if not metrics:
        return None
    return _number(metrics.get("average_excess_return_pct"))


def _source_status(metrics: dict[str, Any] | None) -> str:
    return str((metrics or {}).get("status") or "insufficient")


def _build_source_pattern(
    cells: dict[str, dict[str, Any] | None],
    *,
    source: str,
) -> dict[str, Any]:
    values = {
        horizon: _source_excess(_source_metrics(cells.get(str(horizon)) or {}, source), source)
        for horizon in SUPPORTED_HORIZONS
    }
    observed = [(horizon, value) for horizon, value in values.items() if value is not None]
    statuses = [_source_status(_source_metrics(cells.get(str(horizon)) or {}, source)) for horizon in SUPPORTED_HORIZONS]
    quality_status = (
        "passed"
        if len(observed) == len(SUPPORTED_HORIZONS)
        and all(status == "passed" for status in statuses)
        else "partial"
    )
    if not observed:
        return {
            "code": "insufficient_data",
            "label": "数据不足",
            "quality_status": "insufficient",
            "reason": "T+5/T+10/T+20 都没有可比较的基准超额收益。",
            "observed_horizons": [],
        }
    if len(observed) < 2:
        return {
            "code": "insufficient_data",
            "label": "周期不足",
            "quality_status": quality_status,
            "reason": "至少需要两个已结算周期才能判断走势形态。",
            "observed_horizons": [horizon for horizon, _ in observed],
        }

    short_value = values.get(5)
    long_value = values.get(20)
    if short_value is not None and long_value is not None and short_value > 0 and long_value > 0:
        code, label, reason = "trend_continuation", "趋势延续", "T+5 与 T+20 均跑赢基准。"
    elif short_value is not None and long_value is not None and short_value > 0 and long_value <= 0:
        code, label, reason = "short_burst_fade", "短线发酵后转弱", "短周期跑赢基准，但 T+20 未能延续。"
    elif short_value is not None and long_value is not None and short_value <= 0 and long_value > 0:
        code, label, reason = "delayed_confirmation", "延迟确认", "短周期尚未跑赢基准，但 T+20 出现改善。"
    elif all(value is not None and value <= 0 for _, value in observed):
        code, label, reason = "weak_follow_through", "跟随偏弱", "已观察周期均未跑赢基准。"
    else:
        code, label, reason = "mixed", "周期分化", "不同周期的相对收益方向不一致。"
    return {
        "code": code,
        "label": label,
        "quality_status": quality_status,
        "reason": reason,
        "observed_horizons": [horizon for horizon, _ in observed],
        "excess_by_horizon": {str(horizon): value for horizon, value in values.items() if value is not None},
    }


def _combined_pattern(
    research_pattern: dict[str, Any],
    signal_pattern: dict[str, Any],
) -> dict[str, Any]:
    research_code = research_pattern.get("code")
    signal_code = signal_pattern.get("code")
    research_usable = research_code not in {None, "insufficient_data"}
    signal_usable = signal_code not in {None, "insufficient_data"}
    if research_usable and signal_usable and research_code == signal_code:
        return {
            "code": research_code,
            "label": research_pattern.get("label") or "周期形态",
            "quality_status": "passed" if research_pattern.get("quality_status") == "passed" and signal_pattern.get("quality_status") == "passed" else "partial",
            "reason": "研究篮子与动作信号呈现相同周期形态。",
        }
    if research_usable and signal_usable:
        return {
            "code": "divergent",
            "label": "两套口径分歧",
            "quality_status": "partial",
            "reason": f"研究篮子为“{research_pattern.get('label')}”，动作信号为“{signal_pattern.get('label')}”。",
        }
    available = research_pattern if research_usable else signal_pattern if signal_usable else research_pattern
    return {
        "code": available.get("code") or "insufficient_data",
        "label": f"单一口径：{available.get('label') or '数据不足'}" if available.get("code") != "insufficient_data" else "数据不足",
        "quality_status": available.get("quality_status") or "insufficient",
        "reason": "只有一套口径具备至少两个周期的可比结果。" if available.get("code") != "insufficient_data" else "研究篮子和动作信号都不足以形成多周期判断。",
    }


def build_research_comparison_matrix(
    *,
    domain_id: str | None = None,
    theme_id: str | None = None,
    action_label: str | None = None,
    snapshot_date: str | None = None,
    limit: int = 5000,
) -> dict[str, Any]:
    comparisons = {
        str(horizon): build_research_comparison(
            domain_id=domain_id,
            theme_id=theme_id,
            action_label=action_label,
            snapshot_date=snapshot_date,
            horizon_days=horizon,
            limit=limit,
        )
        for horizon in SUPPORTED_HORIZONS
    }
    row_maps = {
        horizon: {str(row["key"]): row for row in comparison.get("rows") or []}
        for horizon, comparison in comparisons.items()
    }
    keys = set().union(*(mapping.keys() for mapping in row_maps.values()))
    rows = []
    for key in sorted(keys):
        cells = {horizon: row_maps[horizon].get(key) for horizon in map(str, SUPPORTED_HORIZONS)}
        reference = next((row for row in cells.values() if row), None) or {}
        research_pattern = _build_source_pattern(cells, source="research")
        signal_pattern = _build_source_pattern(cells, source="signal")
        rows.append(
            {
                "key": key,
                "domain_id": reference.get("domain_id"),
                "theme_id": reference.get("theme_id"),
                "theme_name": reference.get("theme_name") or reference.get("theme_id"),
                "horizons": cells,
                "research_pattern": research_pattern,
                "signal_pattern": signal_pattern,
                "combined_pattern": _combined_pattern(research_pattern, signal_pattern),
            }
        )
    rows.sort(
        key=lambda row: (
            str((row.get("combined_pattern") or {}).get("code") == "insufficient_data"),
            str(row.get("theme_name") or ""),
        )
    )
    return {
        "matrix_version": RESEARCH_COMPARISON_MATRIX_VERSION,
        "filters": {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "action_label": action_label,
            "snapshot_date": snapshot_date,
            "limit": limit,
        },
        "horizons": list(SUPPORTED_HORIZONS),
        "comparisons": comparisons,
        "rows": rows,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
    }


def _event_theme_context(metadata: dict[str, Any], event_date: str) -> dict[str, Any]:
    source_context = metadata.get("source_context") if isinstance(metadata.get("source_context"), dict) else {}
    theme_score = _number(source_context.get("theme_score"))
    theme_stage = str(source_context.get("theme_stage") or "").strip() or None
    if theme_score is None or not theme_stage:
        timeline = [item for item in (metadata.get("timeline") or []) if isinstance(item, dict)]
        point = next((item for item in timeline if _date10(item.get("trade_date")) == event_date), None)
        if point:
            theme_score = theme_score if theme_score is not None else _number(point.get("theme_score"))
            theme_stage = theme_stage or str(point.get("stage_label") or "").strip() or None
    return {"theme_score": theme_score, "theme_stage": theme_stage}


def _event_action_label(metadata: dict[str, Any], event_date: str) -> str | None:
    source_context = metadata.get("source_context") if isinstance(metadata.get("source_context"), dict) else {}
    label = str(source_context.get("action_label") or metadata.get("action_label") or "").strip()
    if label:
        return label
    timeline = [item for item in (metadata.get("timeline") or []) if isinstance(item, dict)]
    point = next((item for item in timeline if _date10(item.get("trade_date")) == event_date), None)
    if point:
        label = str(point.get("action_label") or "").strip()
        return label or None
    return None


def _event_decision_chain_summary(event: dict[str, Any]) -> dict[str, Any]:
    """Return the same decision-chain read model used by event details.

    Stability lists intentionally expose only compact node fields, but their
    availability must stay identical to the event explanation endpoint. This
    prevents the list and detail views from making different historical-data
    claims for the same event.
    """
    explanation = build_research_event_explanation(str(event.get("research_event_id") or ""))
    data = explanation.get("data") if isinstance(explanation, dict) else None
    chain = data.get("decision_chain") if isinstance(data, dict) else None
    if not isinstance(chain, dict):
        unavailable_nodes = [
            {"key": key, "label": label, "value": None, "score": None, "status": "unavailable", "detail": "事件解释事实不可用。", "source": None}
            for key, label in (
                ("industrial_logic", "产业逻辑分"),
                ("market_confirmation", "市场验证分"),
                ("theme_stage", "题材阶段"),
                ("action_signal", "动作信号"),
            )
        ]
        return {
            "version": RESEARCH_DECISION_CHAIN_VERSION,
            "status": "insufficient",
            "event_date": _date10(event.get("event_time")),
            "future_data_used": False,
            "available_count": 0,
            "required_count": len(unavailable_nodes),
            "missing_nodes": [node["key"] for node in unavailable_nodes],
            "nodes": unavailable_nodes,
            "policy": "稳定性列表与事件详情复用同一事件日/宇宙作用域决策链；完整规则请打开事件详情。",
        }

    nodes = []
    for node in chain.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        nodes.append({
            "key": node.get("key"),
            "label": node.get("label"),
            "value": node.get("value"),
            "score": node.get("score"),
            "status": node.get("status"),
            "detail": node.get("detail"),
            "source": node.get("source"),
        })
    return {
        "version": chain.get("version") or RESEARCH_DECISION_CHAIN_VERSION,
        "status": chain.get("status") or "insufficient",
        "event_date": chain.get("event_date") or _date10(event.get("event_time")),
        "future_data_used": chain.get("future_data_used") is True,
        "available_count": int(chain.get("available_count") or 0),
        "required_count": int(chain.get("required_count") or 4),
        "missing_nodes": list(chain.get("missing_nodes") or []),
        "nodes": nodes,
        "policy": "稳定性列表与事件详情复用同一事件日/宇宙作用域决策链；完整规则请打开事件详情。",
    }


def _event_return_quality(scope_status: str, horizon_rows: dict[str, dict[str, Any]]) -> str:
    statuses = [str(row.get("status") or "") for row in horizon_rows.values()]
    if not statuses or not any(statuses):
        return "insufficient"
    if scope_status != "resolved":
        return "partial" if any(status == "settled" for status in statuses) else "insufficient"
    if all(status == "settled" for status in statuses):
        return "passed"
    if any(status in {"settled", "ongoing", "insufficient_data"} for status in statuses):
        return "partial"
    return "insufficient"


def _event_return_row(row: dict[str, Any]) -> dict[str, Any]:
    detail = _loads(row.get("detail_json"))
    attribution = detail.get("attribution") if isinstance(detail.get("attribution"), dict) else {}
    contributors = [item for item in (attribution.get("top_contributors") or []) if isinstance(item, dict)]
    top = contributors[0] if contributors else None
    return {
        "horizon_days": int(row.get("horizon_days") or 0),
        "calc_date": _date10(row.get("calc_date")),
        "status": row.get("status"),
        "basket_return_pct": _number(row.get("basket_return_pct")),
        "benchmark_return_pct": _number(row.get("benchmark_return_pct")),
        "excess_return_pct": _number(row.get("excess_return_pct")),
        "max_drawdown_pct": _number(row.get("max_drawdown_pct")),
        "top_contributor": {
            "stock_code": top.get("stock_code"),
            "stock_name": top.get("stock_name"),
            "contribution_pct": _number(top.get("contribution_pct")),
            "return_pct": _number(top.get("return_pct")),
        } if top else None,
        "concentration_pct": _number(attribution.get("top1_abs_concentration_pct")),
    }


def _event_preferred_outcome(horizons: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    for horizon in SUPPORTED_HORIZONS:
        row = horizons.get(str(horizon))
        if row and row.get("status") == "settled" and row.get("excess_return_pct") is not None:
            return row
    return None


def _event_group_judgment(events: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    outcomes = [event["preferred_outcome"] for event in events if event.get("preferred_outcome")]
    excess_values = [float(row["excess_return_pct"]) for row in outcomes if row.get("excess_return_pct") is not None]
    if len(outcomes) < 2:
        repeatability = {
            "code": "insufficient_data" if not outcomes else "single_event_success",
            "label": "样本不足" if not outcomes else "单次有效",
            "quality_status": "insufficient" if not outcomes else "partial",
            "reason": "至少需要两个有可比收益的研究事件，才能判断题材是否具备可重复性。" if not outcomes else "当前只有一个事件具备可比收益，暂不能确认题材可重复性。",
            "observed_event_count": len(outcomes),
            "win_rate_pct": None,
        }
    else:
        win_rate = round(sum(value > 0 for value in excess_values) / len(excess_values) * 100, 4) if excess_values else None
        average_excess = _average(excess_values)
        if win_rate is not None and win_rate >= 66.67 and (average_excess or 0) > 0:
            code, label, reason = "repeatable_strength", "多事件持续有效", "多数可比事件跑赢基准，且平均超额收益为正。"
        elif win_rate is not None and win_rate <= 33.33 and (average_excess or 0) < 0:
            code, label, reason = "repeatable_weakness", "多事件跟随偏弱", "多数可比事件未跑赢基准，且平均超额收益为负。"
        else:
            code, label, reason = "event_dispersion", "事件表现分化", "同一题材不同事件的后续表现方向或强度不一致。"
        repeatability = {
            "code": code,
            "label": label,
            "quality_status": "passed" if len(outcomes) >= 2 else "partial",
            "reason": reason,
            "observed_event_count": len(outcomes),
            "win_rate_pct": win_rate,
            "average_excess_return_pct": average_excess,
        }

    concentrations = [
        float(row["concentration_pct"])
        for row in outcomes
        if row.get("concentration_pct") is not None
    ]
    average_concentration = _average(concentrations)
    if average_concentration is None:
        driver = {
            "code": "insufficient_data",
            "label": "归因不足",
            "reason": "可比收益中没有保存个股贡献集中度。",
            "average_concentration_pct": None,
        }
    elif average_concentration >= 45:
        driver = {
            "code": "single_stock_driven",
            "label": "单票驱动",
            "reason": "可比事件的平均最大单票贡献集中度达到 45% 以上。",
            "average_concentration_pct": average_concentration,
        }
    else:
        driver = {
            "code": "theme_diffusion",
            "label": "题材扩散",
            "reason": "可比事件的平均最大单票贡献集中度低于 45%。",
            "average_concentration_pct": average_concentration,
        }
    return repeatability, driver


def _score_direction(score_delta: float | None) -> str:
    if score_delta is None:
        return "not_recorded"
    if score_delta > PHASE_SCORE_DELTA_EPSILON:
        return "rising"
    if score_delta < -PHASE_SCORE_DELTA_EPSILON:
        return "falling"
    return "flat"


def _days_between(start_date: str | None, end_date: str | None) -> int | None:
    if not start_date or not end_date:
        return None
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        end = datetime.strptime(end_date, "%Y-%m-%d").date()
    except ValueError:
        return None
    return (end - start).days


def _phase_outcome(event: dict[str, Any]) -> dict[str, Any] | None:
    outcome = event.get("preferred_outcome")
    if not isinstance(outcome, dict):
        return None
    return {
        "status": outcome.get("status"),
        "horizon_days": outcome.get("horizon_days"),
        "excess_return_pct": outcome.get("excess_return_pct"),
    }


def _build_phase_analysis(events: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ordered = sorted(
        events,
        key=lambda item: (str(item.get("event_date") or ""), str(item.get("research_event_id") or "")),
    )
    timeline: list[dict[str, Any]] = []
    stage_path: list[str] = []
    changed_rows: list[dict[str, Any]] = []
    score_values: list[float] = []
    transition_counts = {"changed": 0, "unchanged": 0, "not_recorded": 0}

    previous: dict[str, Any] | None = None
    for event in ordered:
        score = _number(event.get("theme_score"))
        stage = str(event.get("theme_stage") or "").strip() or None
        if score is not None:
            score_values.append(score)
        if stage and (not stage_path or stage_path[-1] != stage):
            stage_path.append(stage)

        previous_score = _number(previous.get("theme_score")) if previous else None
        previous_stage = str(previous.get("theme_stage") or "").strip() or None if previous else None
        score_delta = round(score - previous_score, 4) if score is not None and previous_score is not None else None
        if not previous:
            transition_code = "not_recorded"
            transition_label = "首个事件"
        elif stage and previous_stage:
            transition_code = "changed" if stage != previous_stage else "unchanged"
            transition_label = "阶段变化" if transition_code == "changed" else "阶段维持"
        else:
            transition_code = "not_recorded"
            transition_label = "阶段未完整记录"
        transition_counts[transition_code] += 1

        row = {
            "research_event_id": event.get("research_event_id"),
            "event_date": event.get("event_date"),
            "theme_score": score,
            "theme_stage": stage,
            "previous_event_date": previous.get("event_date") if previous else None,
            "previous_theme_score": previous_score,
            "previous_theme_stage": previous_stage,
            "days_since_previous": _days_between(previous.get("event_date"), event.get("event_date")) if previous else None,
            "score_delta": score_delta,
            "score_direction": _score_direction(score_delta),
            "stage_transition_code": transition_code,
            "stage_transition_label": transition_label,
            "post_transition_outcome": _phase_outcome(event) if transition_code == "changed" else None,
        }
        timeline.append(row)
        if transition_code == "changed":
            changed_rows.append(row)
        previous = event

    comparable_count = sum(1 for row in timeline if row.get("theme_score") is not None or row.get("theme_stage"))
    settled_outcomes = [
        row["post_transition_outcome"]
        for row in changed_rows
        if isinstance(row.get("post_transition_outcome"), dict)
        and row["post_transition_outcome"].get("status") == "settled"
        and row["post_transition_outcome"].get("excess_return_pct") is not None
    ]
    excess_values = [float(row["excess_return_pct"]) for row in settled_outcomes]
    if comparable_count < 2:
        quality_status = "insufficient"
        code, label, reason = "insufficient_data", "阶段数据不足", "至少需要两个事件的已保存评分或阶段，才能比较变化。"
    elif changed_rows:
        quality_status = "passed"
        code, label, reason = "stage_changed", "阶段发生变化", "已识别到相邻研究事件之间的阶段变化。"
    else:
        quality_status = "partial"
        code, label, reason = "stage_stable", "阶段暂未变化", "已有多个可比较事件，但相邻事件的阶段标签没有变化。"

    score_start = score_values[0] if score_values else None
    score_end = score_values[-1] if score_values else None
    score_delta = round(score_end - score_start, 4) if score_start is not None and score_end is not None else None
    phase_summary = {
        "quality_status": quality_status,
        "code": code,
        "label": label,
        "reason": reason,
        "observed_event_count": len(events),
        "comparable_event_count": comparable_count,
        "transition_count": len(changed_rows),
        "transition_counts": transition_counts,
        "stage_path": stage_path,
        "score_start": score_start,
        "score_end": score_end,
        "score_delta": score_delta,
        "score_direction": _score_direction(score_delta),
        "post_transition_outcome": {
            "event_count": len(changed_rows),
            "settled_event_count": len(settled_outcomes),
            "coverage_pct": round(len(settled_outcomes) / len(changed_rows) * 100, 4) if changed_rows else 0.0,
            "average_excess_return_pct": _average(excess_values),
            "win_rate_pct": round(sum(value > 0 for value in excess_values) / len(excess_values) * 100, 4) if excess_values else None,
        },
    }
    return phase_summary, timeline


def build_research_event_comparison(
    *,
    domain_id: str | None = None,
    theme_id: str | None = None,
    chain_node_id: str | None = None,
    action_label: str | None = None,
    recognition_mode: str | None = None,
    decision_chain_status: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    settlement_as_of_date: str | None = None,
    limit: int = 5000,
) -> dict[str, Any]:
    if decision_chain_status and decision_chain_status not in DECISION_CHAIN_STATUSES:
        raise ValueError("决策证据状态只支持 complete、partial、insufficient")
    clauses: list[str] = []
    params: list[Any] = []
    if domain_id:
        clauses.append("e.domain_id = ?")
        params.append(domain_id)
    if theme_id:
        clauses.append("e.theme_id = ?")
        params.append(theme_id)
    if chain_node_id:
        clauses.append("e.chain_node_id = ?")
        params.append(chain_node_id)
    if start_date:
        clauses.append("substr(e.event_time, 1, 10) >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("substr(e.event_time, 1, 10) <= ?")
        params.append(end_date)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    init_db()
    conn = get_conn()
    try:
        event_rows = conn.execute(
            f"""
            SELECT e.research_event_id, e.event_time, e.event_type, e.domain_id,
                   e.theme_id, e.chain_node_id, e.scope_status, e.metadata_json,
                   COUNT(b.stock_code) AS basket_size
            FROM research_event_v2 e
            LEFT JOIN research_basket_v2 b ON b.research_event_id=e.research_event_id
            {where_sql}
            GROUP BY e.research_event_id
            ORDER BY e.event_time DESC, e.research_event_id DESC
            LIMIT ?
            """,
            [*params, max(1, min(int(limit), 20000))],
        ).fetchall()
        event_ids = [str(row["research_event_id"]) for row in event_rows]
        return_rows = []
        if event_ids:
            placeholders = ",".join("?" for _ in event_ids)
            horizon_placeholders = ",".join("?" for _ in SUPPORTED_HORIZONS)
            return_clauses = [
                f"research_event_id IN ({placeholders})",
                f"horizon_days IN ({horizon_placeholders})",
            ]
            return_params: list[Any] = [*event_ids, *SUPPORTED_HORIZONS]
            if settlement_as_of_date:
                return_clauses.append("calc_date IS NOT NULL AND substr(calc_date, 1, 10) <= ?")
                return_params.append(settlement_as_of_date)
            return_rows = conn.execute(
                f"""
                SELECT research_event_id, horizon_days, calc_date,
                       basket_return_pct, benchmark_return_pct, excess_return_pct,
                       max_drawdown_pct, status, detail_json
                FROM research_basket_return_v2
                WHERE {' AND '.join(return_clauses)}
                ORDER BY research_event_id, horizon_days, calc_date DESC
                """,
                return_params,
            ).fetchall()
    finally:
        conn.close()

    latest_returns: dict[tuple[str, int], dict[str, Any]] = {}
    for row in return_rows:
        key = (str(row["research_event_id"]), int(row["horizon_days"]))
        if key not in latest_returns:
            latest_returns[key] = dict(row)

    event_items: list[dict[str, Any]] = []
    for row in event_rows:
        event = dict(row)
        event_id = str(event["research_event_id"])
        metadata = _loads(event.pop("metadata_json"))
        event_date = _date10(event.get("event_time"))
        horizons = {
            str(horizon): _event_return_row(latest_returns[(event_id, horizon)])
            for horizon in SUPPORTED_HORIZONS
            if (event_id, horizon) in latest_returns
        }
        context = _event_theme_context(metadata, event_date)
        quality_status = _event_return_quality(str(event.get("scope_status") or ""), horizons)
        historical_reconstructed = (
            metadata.get("historical_reconstructed") is True
            or metadata.get("event_origin") == "historical_reconstructed"
            or metadata.get("sample_mode") in {"historical_backfill", "historical_seed"}
        )
        item = {
            "research_event_id": event_id,
            "event_date": event_date,
            "event_type": event.get("event_type"),
            "domain_id": event.get("domain_id"),
            "theme_id": event.get("theme_id"),
            "theme_name": str(metadata.get("theme_name") or event.get("theme_id") or "未命名题材"),
            "chain_node_id": event.get("chain_node_id"),
            "basket_size": int(event.get("basket_size") or 0),
            "theme_score": context["theme_score"],
            "theme_stage": context["theme_stage"],
            "action_label": _event_action_label(metadata, event_date),
            "recognition_mode": _recognition_mode({"metadata": metadata}),
            "sample_origin": "historical_reconstructed" if historical_reconstructed else "live_observed",
            "scope_status": event.get("scope_status"),
            "input_quality_status": quality_status,
            "decision_chain": _event_decision_chain_summary(event),
            "horizons": horizons,
        }
        item["preferred_outcome"] = _event_preferred_outcome(horizons)
        event_items.append(item)

    if action_label:
        event_items = [item for item in event_items if item.get("action_label") == action_label]
    if recognition_mode:
        event_items = [item for item in event_items if item.get("recognition_mode") == recognition_mode]
    if decision_chain_status:
        event_items = [item for item in event_items if (item.get("decision_chain") or {}).get("status") == decision_chain_status]

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in event_items:
        key = (str(item.get("domain_id") or "unassigned"), str(item.get("theme_id") or "unassigned"))
        grouped.setdefault(key, []).append(item)

    groups = []
    for key, items in grouped.items():
        repeatability, driver = _event_group_judgment(items)
        phase_summary, phase_timeline = _build_phase_analysis(items)
        horizon_summary = {}
        for horizon in SUPPORTED_HORIZONS:
            observations = [
                item["horizons"].get(str(horizon))
                for item in items
                if item["horizons"].get(str(horizon), {}).get("status") == "settled"
                and item["horizons"].get(str(horizon), {}).get("excess_return_pct") is not None
            ]
            values = [float(item["excess_return_pct"]) for item in observations]
            horizon_summary[str(horizon)] = {
                "event_count": len(items),
                "settled_event_count": len(observations),
                "coverage_pct": round(len(observations) / len(items) * 100, 4) if items else 0.0,
                "average_excess_return_pct": _average(values),
                "win_rate_pct": round(sum(value > 0 for value in values) / len(values) * 100, 4) if values else None,
            }
        groups.append({
            "key": f"{key[0]}/{key[1]}",
            "domain_id": key[0],
            "theme_id": key[1],
            "theme_name": items[0]["theme_name"],
            "event_count": len(items),
            "repeatability": repeatability,
            "driver_pattern": driver,
            "phase_summary": phase_summary,
            "phase_timeline": phase_timeline,
            "horizon_summary": horizon_summary,
            "events": items,
        })
    groups.sort(key=lambda item: (-int(item["event_count"]), str(item["theme_name"])))
    return {
        "comparison_version": RESEARCH_EVENT_COMPARISON_VERSION,
        "filters": {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "chain_node_id": chain_node_id,
            "action_label": action_label,
            "recognition_mode": recognition_mode,
            "decision_chain_status": decision_chain_status,
            "start_date": start_date,
            "end_date": end_date,
            "limit": limit,
        },
        "horizons": list(SUPPORTED_HORIZONS),
        "event_count": len(event_items),
        "group_count": len(groups),
        "groups": groups,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
    }


def _recognition_mode(event: dict[str, Any]) -> str:
    metadata = event.get("metadata") if isinstance(event.get("metadata"), dict) else {}
    mode = str(metadata.get("historical_recognition_mode") or "").strip()
    if mode in {"first_signal", "lagged"} and metadata.get("sample_mode") == "historical_backfill":
        return mode
    return "unclassified"


def _recognition_mode_label(mode: str) -> str:
    return {
        "first_signal": "首发识别",
        "lagged": "滞后识别",
        "unclassified": "未标记历史事件",
    }.get(mode, "未标记历史事件")


def _recognition_conclusion(
    first: dict[str, Any],
    lagged: dict[str, Any],
    *,
    horizon: int,
) -> dict[str, Any]:
    first_count = int(first.get("settled_event_count") or 0)
    lagged_count = int(lagged.get("settled_event_count") or 0)
    first_excess = _number(first.get("average_excess_return_pct"))
    lagged_excess = _number(lagged.get("average_excess_return_pct"))
    if first_count == 0 or lagged_count == 0 or first_excess is None or lagged_excess is None:
        return {
            "status": "insufficient",
            "label": "样本不足",
            "quality_status": "insufficient",
            "minimum_settled_events_per_mode": MIN_RECOGNITION_COMPARABLE_SETTLED_EVENTS,
            "average_excess_delta_pct": None,
            "reason": f"T+{horizon} 尚未同时获得首发和滞后识别的已结算收益。",
        }
    delta = round(lagged_excess - first_excess, 4)
    strong_ready = min(first_count, lagged_count) >= MIN_RECOGNITION_COMPARABLE_SETTLED_EVENTS
    return {
        "status": "passed" if strong_ready else "partial",
        "label": "达到比较门槛" if strong_ready else "可观察差异",
        "quality_status": "passed" if strong_ready else "partial",
        "minimum_settled_events_per_mode": MIN_RECOGNITION_COMPARABLE_SETTLED_EVENTS,
        "average_excess_delta_pct": delta,
        "reason": (
            f"T+{horizon} 滞后识别相对首发识别的平均超额收益差为 {delta:.2f} 个百分点；"
            f"当前首发 {first_count} 条、滞后 {lagged_count} 条已结算样本。"
        ),
    }


def build_research_recognition_comparison(
    *,
    domain_id: str | None = None,
    theme_id: str | None = None,
    snapshot_date: str | None = None,
    limit: int = 5000,
) -> dict[str, Any]:
    """Compare historical first-signal and lagged recognition samples.

    This is a read-only aggregation over persisted research events and their
    latest standard settlement rows. It never recalculates returns or scores.
    """
    event_map: dict[str, dict[str, Any]] = {}
    for horizon in SUPPORTED_HORIZONS:
        for row in _load_event_rows(
            domain_id=domain_id,
            theme_id=theme_id,
            snapshot_date=snapshot_date,
            horizon_days=horizon,
            limit=limit,
        ):
            event = row.get("event") or {}
            event_id = str(event.get("research_event_id") or "").strip()
            if not event_id:
                continue
            item = event_map.setdefault(event_id, {
                "event": event,
                "event_date": row.get("event_date"),
                "returns": {},
            })
            if row.get("return"):
                item["returns"][str(horizon)] = row["return"]

    modes = ("first_signal", "lagged", "unclassified")
    mode_rows: dict[str, list[dict[str, Any]]] = {mode: [] for mode in modes}
    for item in event_map.values():
        mode_rows[_recognition_mode(item["event"])].append(item)

    mode_summaries = []
    for mode in modes:
        items = mode_rows[mode]
        metadata_rows = [item["event"].get("metadata") or {} for item in items]
        lag_values = [
            float(metadata["historical_lag_days"])
            for metadata in metadata_rows
            if _number(metadata.get("historical_lag_days")) is not None
        ]
        horizon_summary: dict[str, dict[str, Any]] = {}
        for horizon in SUPPORTED_HORIZONS:
            rows = [
                {
                    "event": item["event"],
                    "event_date": item["event_date"],
                    "return": item["returns"].get(str(horizon)),
                }
                for item in items
            ]
            horizon_summary[str(horizon)] = _event_metrics(rows)
        mode_summaries.append({
            "mode": mode,
            "label": _recognition_mode_label(mode),
            "event_count": len(items),
            "event_ids": [item["event"].get("research_event_id") for item in items],
            "event_dates": sorted({str(item["event_date"]) for item in items if item.get("event_date")}),
            "average_lag_days": _average(lag_values),
            "horizons": horizon_summary,
        })

    by_mode = {item["mode"]: item for item in mode_summaries}
    conclusions = {}
    for horizon in SUPPORTED_HORIZONS:
        conclusions[str(horizon)] = _recognition_conclusion(
            by_mode["first_signal"]["horizons"][str(horizon)],
            by_mode["lagged"]["horizons"][str(horizon)],
            horizon=horizon,
        )
    return {
        "comparison_version": RESEARCH_RECOGNITION_COMPARISON_VERSION,
        "filters": {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "snapshot_date": snapshot_date,
            "limit": limit,
        },
        "event_count": len(event_map),
        "historical_backfill_event_count": len(mode_rows["first_signal"]) + len(mode_rows["lagged"]),
        "unclassified_event_count": len(mode_rows["unclassified"]),
        "minimum_settled_events_per_mode": MIN_RECOGNITION_COMPARABLE_SETTLED_EVENTS,
        "modes": mode_summaries,
        "conclusions": conclusions,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
    }


def _stability_horizon_metrics(items: list[dict[str, Any]], horizon: int) -> dict[str, Any]:
    observations = [
        item
        for item in items
        if (item.get("horizons") or {}).get(str(horizon), {}).get("status") == "settled"
        and _number((item.get("horizons") or {}).get(str(horizon), {}).get("basket_return_pct")) is not None
    ]
    returns = [float(item["horizons"][str(horizon)]["basket_return_pct"]) for item in observations]
    excess = [
        float(item["horizons"][str(horizon)]["excess_return_pct"])
        for item in observations
        if _number(item["horizons"][str(horizon)].get("excess_return_pct")) is not None
    ]
    drawdowns = [
        float(item["horizons"][str(horizon)]["max_drawdown_pct"])
        for item in observations
        if _number(item["horizons"][str(horizon)].get("max_drawdown_pct")) is not None
    ]
    benchmark_comparable_count = len(excess)
    settled_count = len(observations)
    cost_sensitivity = build_cost_sensitivity_summary([
        item["horizons"][str(horizon)]
        for item in observations
    ])
    conclusion_robustness = build_conclusion_robustness_aggregate(items, horizon)
    uncertainty_summary = build_research_uncertainty_summary(excess, horizon_days=horizon)
    if settled_count >= MIN_STABILITY_STRONG_EVENTS:
        status, label, quality_status = "strong", "达到参考门槛", "passed"
    elif settled_count >= MIN_STABILITY_OBSERVATION_EVENTS:
        status, label, quality_status = "observation", "初步观察", "partial"
    else:
        status, label, quality_status = "insufficient", "样本不足", "insufficient"

    def event_highlight(item: dict[str, Any]) -> dict[str, Any]:
        outcome = item["horizons"][str(horizon)]
        return {
            "research_event_id": item.get("research_event_id"),
            "event_date": item.get("event_date"),
            "theme_id": item.get("theme_id"),
            "theme_name": item.get("theme_name"),
            "basket_return_pct": _number(outcome.get("basket_return_pct")),
            "benchmark_return_pct": _number(outcome.get("benchmark_return_pct")),
            "excess_return_pct": _number(outcome.get("excess_return_pct")),
            "max_drawdown_pct": _number(outcome.get("max_drawdown_pct")),
        }

    def excess_value(item: dict[str, Any]) -> float:
        value = _number(item["horizons"][str(horizon)].get("excess_return_pct"))
        return value if value is not None else 0.0

    comparable_observations = [
        item for item in observations
        if _number(item["horizons"][str(horizon)].get("excess_return_pct")) is not None
    ]
    best = max(comparable_observations, key=excess_value, default=None)
    worst = min(comparable_observations, key=excess_value, default=None)
    return {
        "event_count": len(items),
        "settled_event_count": settled_count,
        "coverage_pct": round(settled_count / len(items) * 100, 4) if items else 0.0,
        "benchmark_compared_event_count": benchmark_comparable_count,
        "average_basket_return_pct": _average(returns),
        "median_basket_return_pct": _median(returns),
        "average_excess_return_pct": _average(excess),
        "median_excess_return_pct": _median(excess),
        "return_stddev_pct": _stddev(returns),
        "excess_stddev_pct": _stddev(excess),
        "excess_return_distribution": _return_distribution(excess),
        "min_excess_return_pct": min(excess) if excess else None,
        "max_excess_return_pct": max(excess) if excess else None,
        "positive_return_event_count": sum(value > 0 for value in returns),
        "positive_return_rate_pct": round(sum(value > 0 for value in returns) / len(returns) * 100, 4) if returns else None,
        "outperformed_event_count": sum(value > 0 for value in excess),
        "benchmark_win_rate_pct": round(sum(value > 0 for value in excess) / len(excess) * 100, 4) if excess else None,
        "average_max_drawdown_pct": _average(drawdowns),
        "cost_sensitivity": cost_sensitivity,
        "conclusion_robustness": conclusion_robustness,
        "uncertainty_summary": uncertainty_summary,
        "best_event": event_highlight(best) if best else None,
        "worst_event": event_highlight(worst) if worst else None,
        "status": status,
        "label": label,
        "quality_status": quality_status,
    }


def _decision_chain_coverage(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize decision-evidence availability without changing sample gates."""
    labels = {
        "industrial_logic": "产业逻辑分",
        "market_confirmation": "市场验证分",
        "theme_stage": "题材阶段",
        "action_signal": "动作信号",
    }
    event_count = len(items)
    chains = [item.get("decision_chain") if isinstance(item.get("decision_chain"), dict) else {} for item in items]
    complete_event_count = sum(1 for chain in chains if chain.get("status") == "complete")
    partial_event_count = sum(1 for chain in chains if chain.get("status") == "partial")
    insufficient_event_count = event_count - complete_event_count - partial_event_count
    nodes = []
    for key, label in labels.items():
        available_event_count = sum(
            1
            for chain in chains
            if any(
                isinstance(node, dict) and node.get("key") == key and node.get("status") == "available"
                for node in (chain.get("nodes") or [])
            )
        )
        nodes.append({
            "key": key,
            "label": label,
            "event_count": event_count,
            "available_event_count": available_event_count,
            "coverage_pct": round(available_event_count / event_count * 100, 4) if event_count else 0.0,
        })
    available_node_count = sum(node["available_event_count"] for node in nodes)
    status = (
        "insufficient"
        if not event_count or not available_node_count
        else "complete"
        if complete_event_count == event_count
        else "partial"
    )
    return {
        "version": RESEARCH_DECISION_CHAIN_COVERAGE_VERSION,
        "status": status,
        "event_count": event_count,
        "complete_event_count": complete_event_count,
        "partial_event_count": partial_event_count,
        "insufficient_event_count": insufficient_event_count,
        "complete_coverage_pct": round(complete_event_count / event_count * 100, 4) if event_count else 0.0,
        "required_node_count": len(labels),
        "nodes": nodes,
        "quality_policy": "仅用于判断样本的决策证据完整度，不改变收益统计、稳定性门槛或交易结论。",
    }


def _conclusion_readiness(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Show whether the selected events can support a complete review conclusion."""
    event_count = len(items)
    event_readiness_rows = []
    for item in items:
        raw_horizons = item.get("horizons") if isinstance(item.get("horizons"), dict) else {}
        horizons = []
        for raw_horizon, value in raw_horizons.items():
            if not isinstance(value, dict):
                continue
            try:
                horizon_days = int(raw_horizon)
            except (TypeError, ValueError):
                continue
            horizons.append({**value, "horizon_days": horizon_days})
        event_readiness_rows.append(build_research_event_conclusion_readiness(
            decision_chain=item.get("decision_chain"),
            horizons=horizons,
            event_date=item.get("event_date"),
        ))

    decision_ready_count = sum(1 for item in event_readiness_rows if item["decision_evidence_ready"])
    full_settlement_count = sum(
        1 for item in event_readiness_rows
        if item["full_horizon_settlement"]
    )
    ready_event_count = sum(
        1 for item in event_readiness_rows
        if item["status"] == "ready"
    )
    horizons = []
    for horizon in SUPPORTED_HORIZONS:
        settled_count = sum(
            1
            for item in event_readiness_rows
            if any(row["horizon_days"] == horizon and row["comparable"] for row in item["horizons"])
        )
        ready_count = sum(
            1 for item in event_readiness_rows
            if item["decision_evidence_ready"]
            and any(row["horizon_days"] == horizon and row["comparable"] for row in item["horizons"])
        )
        horizons.append({
            "horizon_days": horizon,
            "event_count": event_count,
            "decision_chain_complete_event_count": decision_ready_count,
            "settled_event_count": settled_count,
            "ready_event_count": ready_count,
            "ready_coverage_pct": round(ready_count / event_count * 100, 4) if event_count else 0.0,
        })
    status = (
        "insufficient"
        if not event_count or not ready_event_count
        else "ready"
        if ready_event_count == event_count
        else "partial"
    )
    reason = (
        "没有事件同时具备完整决策证据和三个标准周期的可比收益。"
        if status == "insufficient"
        else "当前仅部分事件同时具备完整决策证据和三个标准周期的可比收益。"
        if status == "partial"
        else "筛选范围内每条事件均具备完整决策证据和三个标准周期的可比收益。"
    )
    return {
        "version": RESEARCH_CONCLUSION_READINESS_VERSION,
        "status": status,
        "event_count": event_count,
        "ready_event_count": ready_event_count,
        "decision_chain_complete_event_count": decision_ready_count,
        "full_horizon_settled_event_count": full_settlement_count,
        "ready_coverage_pct": round(ready_event_count / event_count * 100, 4) if event_count else 0.0,
        "horizons": horizons,
        "reason": reason,
        "quality_policy": "只有事件日四项决策证据齐全、未使用未来数据，且 T+5/T+10/T+20 均有可比超额收益时，事件才可形成完整结论；该标记不改变收益统计。",
    }


def build_research_stability_summary(
    *,
    domain_id: str | None = None,
    theme_id: str | None = None,
    chain_node_id: str | None = None,
    action_label: str | None = None,
    recognition_mode: str | None = None,
    decision_chain_status: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    as_of_date: str | None = None,
    limit: int = 5000,
) -> dict[str, Any]:
    """Aggregate settled research events for repeatability observation.

    The summary only reads event and settlement records. It does not recalculate
    returns, scores, or recommendations, and it keeps incomplete horizons visible.
    """
    if recognition_mode and recognition_mode not in {"first_signal", "lagged", "unclassified"}:
        raise ValueError("识别模式只支持 first_signal、lagged、unclassified")
    if decision_chain_status and decision_chain_status not in DECISION_CHAIN_STATUSES:
        raise ValueError("决策证据状态只支持 complete、partial、insufficient")
    if start_date and end_date and start_date > end_date:
        raise ValueError("稳定性统计的起始日期不能晚于结束日期")
    effective_as_of_date = _validated_as_of_date(as_of_date)
    comparison = build_research_event_comparison(
        domain_id=domain_id,
        theme_id=theme_id,
        chain_node_id=chain_node_id,
        action_label=action_label,
        recognition_mode=recognition_mode,
        decision_chain_status=decision_chain_status,
        start_date=start_date,
        end_date=end_date,
        settlement_as_of_date=effective_as_of_date,
        limit=limit,
    )
    groups = comparison.get("groups") or []
    all_items = [event for group in groups for event in (group.get("events") or [])]
    event_map = {str(item.get("research_event_id")): item for item in all_items if item.get("research_event_id")}
    all_items = list(event_map.values())
    historical_items = [
        item for item in all_items
        if item.get("sample_origin") == "historical_reconstructed"
    ]
    # Historical seeds are useful for UI and settlement acceptance, but they are
    # not observations from real usage and must not enter official stability stats.
    items = [
        item for item in all_items
        if item.get("sample_origin") != "historical_reconstructed"
    ]
    filtered_groups = []
    for group in groups:
        live_events = [
            item for item in (group.get("events") or [])
            if item.get("sample_origin") != "historical_reconstructed"
        ]
        if live_events:
            filtered_groups.append({**group, "events": live_events})
    groups = filtered_groups
    horizon_summary = {
        str(horizon): _stability_horizon_metrics(items, horizon)
        for horizon in SUPPORTED_HORIZONS
    }
    horizon_samples = {
        horizon: [
            {
                "excess_return_pct": outcome.get("excess_return_pct"),
                "research_event_id": item.get("research_event_id"),
                "sample_origin": item.get("sample_origin", "unknown"),
            }
            for item in items
            for outcome in [((item.get("horizons") or {}).get(str(horizon)) or {})]
            if outcome.get("status") == "settled"
            and _number(outcome.get("basket_return_pct")) is not None
            and _number(outcome.get("benchmark_return_pct")) is not None
            and _number(outcome.get("excess_return_pct")) is not None
        ]
        for horizon in SUPPORTED_HORIZONS
    }
    statistical_inference = build_research_statistical_inference(
        horizon_samples,
        as_of_date=effective_as_of_date,
    )
    strong_horizons = sum(1 for item in horizon_summary.values() if item["status"] == "strong")
    observation_horizons = sum(1 for item in horizon_summary.values() if item["status"] in {"strong", "observation"})
    if strong_horizons == len(SUPPORTED_HORIZONS):
        status, label, reason = "strong", "达到稳定性参考门槛", "T+5、T+10、T+20 均至少有 5 条已结算事件。"
    elif observation_horizons:
        status, label, reason = "observation", "处于初步观察期", "至少一个周期有 2 条已结算事件，但尚未达到三个周期的稳定性参考门槛。"
    else:
        status, label, reason = "insufficient", "样本不足", "三个标准周期都没有达到至少 2 条已结算事件的观察门槛。"

    group_summaries = []
    for group in groups:
        group_items = group.get("events") or []
        group_horizons = {
            str(horizon): _stability_horizon_metrics(group_items, horizon)
            for horizon in SUPPORTED_HORIZONS
        }
        group_status = "strong" if all(item["status"] == "strong" for item in group_horizons.values()) else (
            "observation" if any(item["status"] in {"strong", "observation"} for item in group_horizons.values()) else "insufficient"
        )
        group_summaries.append({
            "key": group.get("key"),
            "domain_id": group.get("domain_id"),
            "theme_id": group.get("theme_id"),
            "theme_name": group.get("theme_name"),
            "event_count": len(group_items),
            "status": group_status,
            "horizons": group_horizons,
            "events": group_items,
        })
    group_summaries.sort(key=lambda item: (-int(item.get("event_count") or 0), str(item.get("theme_name") or "")))
    complete_event_count = sum(
        1
        for item in items
        if all((item.get("horizons") or {}).get(str(horizon), {}).get("status") == "settled" for horizon in SUPPORTED_HORIZONS)
    )
    return {
        "stability_version": RESEARCH_STABILITY_SUMMARY_VERSION,
        "filters": {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "chain_node_id": chain_node_id,
            "action_label": action_label,
            "recognition_mode": recognition_mode,
            "decision_chain_status": decision_chain_status,
            "start_date": start_date,
            "end_date": end_date,
            "as_of_date": effective_as_of_date,
            "sample_origin": "live_observed",
            "limit": limit,
        },
        "sample_policy": {
            "version": "research_stability_sample_policy_v1",
            "included_origin": "live_observed",
            "excluded_origins": ["historical_reconstructed"],
            "excluded_event_count": len(historical_items),
            "description": "正式稳定性统计只使用用户实际确认的研究事件；历史重构样本仅用于验收和回看。",
        },
        "status": status,
        "label": label,
        "reason": reason,
        "event_count": len(items),
        "complete_event_count": complete_event_count,
        "group_count": len(group_summaries),
        "minimum_observation_events": MIN_STABILITY_OBSERVATION_EVENTS,
        "minimum_strong_events": MIN_STABILITY_STRONG_EVENTS,
        "horizons": list(SUPPORTED_HORIZONS),
        "horizon_summary": horizon_summary,
        "statistical_inference": statistical_inference,
        "decision_chain_coverage": _decision_chain_coverage(items),
        "conclusion_readiness": _conclusion_readiness(items),
        "groups": group_summaries,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
    }


__all__ = [
    "RESEARCH_EVENT_COMPARISON_VERSION",
    "RESEARCH_COMPARISON_MATRIX_VERSION",
    "RESEARCH_COMPARISON_VERSION",
    "RESEARCH_DOMAIN_COMPARISON_VERSION",
    "RESEARCH_RECOGNITION_COMPARISON_VERSION",
    "RESEARCH_STABILITY_SUMMARY_VERSION",
    "SUPPORTED_HORIZONS",
    "MIN_RECOGNITION_COMPARABLE_SETTLED_EVENTS",
    "MIN_STABILITY_OBSERVATION_EVENTS",
    "MIN_STABILITY_STRONG_EVENTS",
    "build_research_comparison",
    "build_research_comparison_matrix",
    "build_research_event_comparison",
    "build_research_domain_comparison",
    "build_research_recognition_comparison",
    "build_research_stability_summary",
    "RESEARCH_DECISION_CHAIN_COVERAGE_VERSION",
    "RESEARCH_CONCLUSION_READINESS_VERSION",
    "build_research_uncertainty_summary",
    "build_research_statistical_inference",
]
