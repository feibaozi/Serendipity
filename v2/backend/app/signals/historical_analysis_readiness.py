"""Coverage gate for the formally materialized historical analysis layers."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.signals.historical_analysis_batch import (
    HISTORICAL_ANALYSIS_BATCH_VERSION,
    HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION,
    _existing_materialization_counts,
    _is_complete,
    _theme_ids,
)


HISTORICAL_ANALYSIS_READINESS_VERSION = "historical_analysis_materialization_readiness_v1"


def _parse_date(value: str, field_name: str) -> str:
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def inspect_historical_analysis_readiness(
    *,
    start_date: str,
    end_date: str,
    domain_id: str,
    universe_snapshot_id: str,
) -> dict[str, Any]:
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be on or before end_date")
    domain = str(domain_id or "").strip()
    scope = str(universe_snapshot_id or "").strip()
    if not domain or not scope:
        raise ValueError("domain_id and universe_snapshot_id are required")

    trade_dates = [str(item)[:10] for item in get_open_trade_dates(start, end, market="CN_A_SHARE")]
    expected_theme_count = len(_theme_ids(domain))
    date_results: list[dict[str, Any]] = []
    for trade_date in trade_dates:
        counts = _existing_materialization_counts(
            domain_id=domain,
            trade_date=trade_date,
            universe_snapshot_id=scope,
        )
        complete = _is_complete(counts, expected_theme_count)
        missing_layers = [
            layer
            for layer in ("theme_score", "theme_stage", "chain_opportunity")
            if int(counts.get(layer) or 0) < expected_theme_count
        ]
        if int(counts.get("trade_signal") or 0) <= 0:
            missing_layers.append("trade_signal")
        date_results.append({
            "trade_date": trade_date,
            "status": "passed" if complete else "blocked",
            "strict_ready": complete,
            "expected_theme_count": expected_theme_count,
            "layer_counts": counts,
            "missing_layers": missing_layers,
            "rows_available": sum(int(value or 0) for value in counts.values()),
            "future_data_used": False,
        })

    passed_dates = [item for item in date_results if item["strict_ready"]]
    missing_dates = [item["trade_date"] for item in date_results if not item["strict_ready"]]
    strict_ready = bool(trade_dates) and len(passed_dates) == len(trade_dates)
    blocking_reasons: list[str] = []
    if not trade_dates:
        blocking_reasons.append("trade_calendar_coverage_missing")
    if expected_theme_count <= 0:
        blocking_reasons.append("domain_theme_universe_empty")
    if missing_dates:
        blocking_reasons.append("historical_analysis_materialization_coverage_incomplete")
    status = "passed" if strict_ready else "partial" if passed_dates else "blocked"
    return {
        "readiness_version": HISTORICAL_ANALYSIS_READINESS_VERSION,
        "batch_version": HISTORICAL_ANALYSIS_BATCH_VERSION,
        "materialization_version": HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION,
        "status": status,
        "strict_ready": strict_ready,
        "domain_id": domain,
        "universe_snapshot_id": scope,
        "start_date": start,
        "end_date": end,
        "expected_trade_dates": trade_dates,
        "expected_date_count": len(trade_dates),
        "covered_date_count": len(passed_dates),
        "coverage_pct": round(len(passed_dates) / len(trade_dates) * 100, 2) if trade_dates else 0,
        "expected_theme_count": expected_theme_count,
        "missing_dates": missing_dates,
        "blocking_reasons": blocking_reasons,
        "date_results": date_results,
        "writes_performed": False,
        "future_data_used": False,
    }


__all__ = [
    "HISTORICAL_ANALYSIS_READINESS_VERSION",
    "inspect_historical_analysis_readiness",
]
