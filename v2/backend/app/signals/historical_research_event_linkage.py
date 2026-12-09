"""Read-only linkage from replayed signals to research-event previews."""

from __future__ import annotations

import hashlib
from typing import Any

from app.signals.trade_execution import TRADE_SIGNAL_SCORE_VERSION
from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION
from app.themes.stages import THEME_STAGE_VERSION


HISTORICAL_RESEARCH_EVENT_LINKAGE_VERSION = "historical_research_event_linkage_v1"
MAX_RESEARCH_EVENT_PREVIEWS = 200


def _preview_id(
    *,
    domain_id: str,
    universe_snapshot_id: str,
    theme_id: str,
    stock_code: str,
    first_signal_date: str,
) -> str:
    identity = "|".join((domain_id, universe_snapshot_id, theme_id, stock_code, first_signal_date))
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
    return f"rep_{digest}"


def _signal_for_stock(point: dict[str, Any], stock_code: str) -> dict[str, Any] | None:
    candidates = [
        item
        for item in point.get("signals") or []
        if isinstance(item, dict) and str(item.get("stock_code") or "").strip() == stock_code
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: float(item.get("total_score") or -1))


def _timeline(series: dict[str, Any], stock_code: str) -> list[dict[str, Any]]:
    timeline: list[dict[str, Any]] = []
    for point in series.get("points") or []:
        signal = _signal_for_stock(point, stock_code)
        if signal is None:
            continue
        timeline.append({
            "trade_date": point.get("trade_date"),
            "status": point.get("status"),
            "theme_score": point.get("theme_score"),
            "stage_label": point.get("stage_label"),
            "stage_score": point.get("stage_score"),
            "chain_score": point.get("chain_score"),
            "action_label": signal.get("action_label"),
            "action_score": signal.get("total_score"),
            "quality_status": signal.get("quality_status") or point.get("status"),
            "missing_components": list(signal.get("missing_components") or []),
            "proxy_factor_ids": list(signal.get("proxy_factor_ids") or []),
        })
    return timeline


def build_historical_research_event_linkage(
    replay: dict[str, Any],
    *,
    theme_id: str | None = None,
    stock_code: str | None = None,
    limit: int = MAX_RESEARCH_EVENT_PREVIEWS,
) -> dict[str, Any]:
    """Convert replay lifecycle rows into deterministic, non-persistent previews."""
    normalized_theme = str(theme_id or "").strip() or None
    normalized_stock = str(stock_code or "").strip() or None
    bounded_limit = max(1, min(int(limit), MAX_RESEARCH_EVENT_PREVIEWS))
    materialized_source = replay.get("source_mode") == "formal_materialized_snapshots"
    formal_materialization_confirmed = bool(replay.get("formal_materialization_confirmed"))
    events: list[dict[str, Any]] = []
    for series in replay.get("theme_series") or []:
        if materialized_source and not formal_materialization_confirmed:
            break
        current_theme_id = str(series.get("theme_id") or "").strip()
        if not current_theme_id or (normalized_theme and current_theme_id != normalized_theme):
            continue
        for lifecycle in series.get("signal_lifecycle") or []:
            current_stock_code = str(lifecycle.get("stock_code") or "").strip()
            if not current_stock_code or (normalized_stock and current_stock_code != normalized_stock):
                continue
            first_signal_date = str(lifecycle.get("first_signal_date") or "").strip()
            timeline = _timeline(series, current_stock_code)
            if not first_signal_date or not timeline:
                continue
            lifecycle_status = str(lifecycle.get("status") or "inactive")
            if lifecycle_status == "active" and int(lifecycle.get("reentry_count") or 0) > 0:
                event_status = "reentered"
            elif lifecycle_status == "active":
                event_status = "active"
            else:
                event_status = "exited"
            quality_statuses = sorted({
                str(item.get("quality_status") or "unknown")
                for item in timeline
            })
            event = {
                "preview_id": _preview_id(
                    domain_id=str(replay.get("domain_id") or ""),
                    universe_snapshot_id=str(replay.get("universe_snapshot_id") or ""),
                    theme_id=current_theme_id,
                    stock_code=current_stock_code,
                    first_signal_date=first_signal_date,
                ),
                "event_type": "historical_signal_preview",
                "domain_id": replay.get("domain_id"),
                "universe_snapshot_id": replay.get("universe_snapshot_id"),
                "theme_id": current_theme_id,
                "theme_name": series.get("theme_name") or current_theme_id,
                "stock_code": current_stock_code,
                "stock_name": lifecycle.get("stock_name"),
                "event_date": first_signal_date,
                "status": event_status,
                "lifecycle": {
                    "first_signal_date": lifecycle.get("first_signal_date"),
                    "last_signal_date": lifecycle.get("last_signal_date"),
                    "active_days": int(lifecycle.get("active_days") or 0),
                    "current_streak": int(lifecycle.get("current_streak") or 0),
                    "reentry_count": int(lifecycle.get("reentry_count") or 0),
                    "current_action_label": lifecycle.get("current_action_label"),
                    "peak_action_label": lifecycle.get("peak_action_label"),
                    "status": lifecycle_status,
                },
                "score_range": {
                    "theme_score_min": series.get("score_min"),
                    "theme_score_max": series.get("score_max"),
                },
                "timeline": timeline,
                "evidence": {
                    "source_ids": [
                        "historical_scoring_linkage_replay_v1",
                        "theme_series.points",
                    ] + (["historical_analysis_materialization_v1"] if materialized_source else []),
                    "source_mode": replay.get("source_mode") or "historical_replay",
                    "formal_materialization_confirmed": formal_materialization_confirmed,
                    "materialization_version": (replay.get("materialization_readiness") or {}).get("materialization_version"),
                    "quality_statuses": quality_statuses,
                    "blocking_reasons": list(replay.get("blocking_reasons") or []),
                    "future_data_used": False,
                    "version_contract": replay.get("version_contract") or {
                        "theme_score_version": THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
                        "theme_stage_version": THEME_STAGE_VERSION,
                        "trade_signal_version": TRADE_SIGNAL_SCORE_VERSION,
                        "linkage_status": "v2_aligned",
                    },
                },
            }
            events.append(event)
            if len(events) >= bounded_limit:
                break
        if len(events) >= bounded_limit:
            break
    return {
        "linkage_version": HISTORICAL_RESEARCH_EVENT_LINKAGE_VERSION,
        "status": replay.get("status"),
        "mode": replay.get("mode"),
        "start_date": replay.get("start_date"),
        "end_date": replay.get("end_date"),
        "domain_id": replay.get("domain_id"),
        "universe_snapshot_id": replay.get("universe_snapshot_id"),
        "source_mode": replay.get("source_mode") or "historical_replay",
        "formal_materialization_confirmed": formal_materialization_confirmed,
        "materialization_readiness": replay.get("materialization_readiness"),
        "strict_ready": bool(replay.get("strict_ready")),
        "blocking_reasons": list(replay.get("blocking_reasons") or []),
        "writes_performed": False,
        "future_data_used": False,
        "version_contract": replay.get("version_contract") or {
            "theme_score_version": THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
            "theme_stage_version": THEME_STAGE_VERSION,
            "trade_signal_version": TRADE_SIGNAL_SCORE_VERSION,
            "linkage_status": "v2_aligned",
        },
        "event_count": len(events),
        "events": events,
    }


__all__ = [
    "HISTORICAL_RESEARCH_EVENT_LINKAGE_VERSION",
    "MAX_RESEARCH_EVENT_PREVIEWS",
    "build_historical_research_event_linkage",
]
