"""Read formally materialized V2 analysis snapshots for research previews."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db
from app.signals.historical_analysis_readiness import inspect_historical_analysis_readiness
from app.signals.historical_linkage_replay import (
    HISTORICAL_LINKAGE_REPLAY_ACCEPTANCE_VERSION,
    HISTORICAL_SCORING_LINKAGE_REPLAY_VERSION,
    _acceptance_summary,
    _daily_summary,
    _series_summary,
    _signal_lifecycle,
    _theme_point,
)
from app.signals.trade_execution import TRADE_SIGNAL_SCORE_VERSION
from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION
from app.themes.stages import THEME_STAGE_VERSION


HISTORICAL_MATERIALIZED_REPLAY_VERSION = "historical_materialized_replay_v1"


def _parse_date(value: str, field_name: str) -> str:
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _json(value: Any, default: Any) -> Any:
    try:
        parsed = json.loads(value or "") if isinstance(value, str) else value
    except (TypeError, json.JSONDecodeError):
        return default
    return parsed if isinstance(parsed, type(default)) else default


def _rows_for_date(
    *,
    domain_id: str,
    trade_date: str,
    universe_snapshot_id: str,
) -> dict[str, list[dict[str, Any]]]:
    init_db()
    conn = get_conn()
    try:
        def query(table: str) -> list[dict[str, Any]]:
            return [
                dict(row)
                for row in conn.execute(
                    f"""
                    SELECT * FROM {table}
                    WHERE domain_id=? AND snapshot_date=? AND universe_snapshot_id=?
                    ORDER BY updated_at DESC
                    """,
                    (domain_id, trade_date, universe_snapshot_id),
                ).fetchall()
            ]

        return {
            "theme_score": query("theme_score_snapshot_v2"),
            "theme_stage": query("theme_stage_snapshot_v2"),
            "chain_opportunity": query("chain_opportunity_snapshot_v2"),
            "trade_signal": query("trade_signal_snapshot_v2"),
        }
    finally:
        conn.close()


def _latest_by(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        value = str(row.get(key) or "").strip()
        if value and value not in result:
            result[value] = row
    return result


def _day_result(
    *,
    domain_id: str,
    trade_date: str,
    universe_snapshot_id: str,
    readiness_day: dict[str, Any],
) -> dict[str, Any]:
    counts = readiness_day.get("layer_counts") or {}
    if not readiness_day.get("strict_ready"):
        return {
            "status": "blocked",
            "gate": {
                "strict_ready": False,
                "blocking_reasons": list(readiness_day.get("missing_layers") or ["historical_analysis_materialization_coverage_incomplete"]),
            },
            "theme_count": 0,
            "signal_count": 0,
            "partial_count": 0,
            "blocked_count": 1,
            "layers": {
                key: {"status": "blocked", "result_count": int(value or 0), "partial_count": 0, "blocked_count": 1}
                for key, value in counts.items()
            },
            "themes": [],
        }

    rows = _rows_for_date(
        domain_id=domain_id,
        trade_date=trade_date,
        universe_snapshot_id=universe_snapshot_id,
    )
    theme_rows = _latest_by(rows["theme_score"], "theme_id")
    stage_rows = _latest_by(rows["theme_stage"], "theme_id")
    chain_rows = _latest_by(rows["chain_opportunity"], "node_id")
    signals_by_theme: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows["trade_signal"]:
        theme_id = str(row.get("theme_id") or "").strip()
        if theme_id:
            signals_by_theme[theme_id].append(row)

    themes: list[dict[str, Any]] = []
    for theme_id, score_row in sorted(theme_rows.items()):
        score = _json(score_row.get("score_json"), {})
        score["score_version"] = score.get("score_version") or score_row.get("score_version")
        score["source_quality"] = score.get("source_quality") or _json(score_row.get("source_quality_json"), {})
        stage_row = stage_rows.get(theme_id) or {}
        stage = {
            **stage_row,
            "stage_version": stage_row.get("stage_version") or THEME_STAGE_VERSION,
            "features": _json(stage_row.get("features_json"), {}),
            "weights": _json(stage_row.get("weights_json"), {}),
            "source_quality": _json(stage_row.get("source_quality_json"), {}),
            "evidence_refs": _json(stage_row.get("evidence_refs_json"), []),
        }
        chain_row = chain_rows.get(theme_id) or {}
        chain = _json(chain_row.get("score_json"), {})
        chain.update({
            "node_id": chain.get("node_id") or chain_row.get("node_id") or theme_id,
            "node_name": chain.get("node_name") or chain_row.get("node_name") or score_row.get("theme_name") or theme_id,
            "total_score": chain.get("total_score") if chain.get("total_score") is not None else chain_row.get("total_score"),
            "rating": chain.get("rating") or chain_row.get("rating"),
            "quality_status": chain.get("quality_status") or chain_row.get("quality_status"),
            "source_quality": chain.get("source_quality") or _json(chain_row.get("source_quality_json"), {}),
            "as_of": chain.get("as_of") or chain_row.get("as_of") or f"{trade_date}T16:00:00+08:00",
        })
        signals: list[dict[str, Any]] = []
        for signal_row in signals_by_theme.get(theme_id, []):
            signal = _json(signal_row.get("score_json"), {})
            signal.update({
                "stock_code": signal.get("stock_code") or signal_row.get("stock_code"),
                "stock_name": signal.get("stock_name") or signal_row.get("stock_name"),
                "theme_id": signal.get("theme_id") or theme_id,
                "chain_node_id": signal.get("chain_node_id") or signal_row.get("chain_node_id") or theme_id,
                "score_version": signal.get("score_version") or signal_row.get("score_version") or TRADE_SIGNAL_SCORE_VERSION,
                "action_label": signal.get("action_label") or signal_row.get("action_label"),
                "total_score": signal.get("total_score") if signal.get("total_score") is not None else signal_row.get("total_score"),
                "source_quality": signal.get("source_quality") or _json(signal_row.get("source_quality_json"), {}),
                "as_of": signal.get("as_of") or signal_row.get("as_of") or f"{trade_date}T16:00:00+08:00",
            })
            signals.append(signal)
        themes.append({
            "theme_id": theme_id,
            "theme_name": score_row.get("theme_name") or theme_id,
            "status": "succeeded",
            "theme_score": {"recomputed": score},
            "theme_stage": stage,
            "chain_opportunity": chain,
            "signals": signals,
            "explanation": {
                "missing_components": [],
                "proxy_factor_ids": [],
                "evidence_count": 0,
            },
        })
    return {
        "status": "succeeded",
        "gate": {"strict_ready": True, "blocking_reasons": []},
        "theme_count": len(themes),
        "signal_count": sum(len(theme["signals"]) for theme in themes),
        "partial_count": 0,
        "blocked_count": 0,
        "layers": {
            key: {"status": "succeeded", "result_count": int(value or 0), "partial_count": 0, "blocked_count": 0}
            for key, value in counts.items()
        },
        "themes": themes,
    }


def replay_historical_materialized_analysis(
    *,
    start_date: str,
    end_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    mode: str = "strict",
) -> dict[str, Any]:
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be on or before end_date")
    normalized_mode = str(mode or "strict").strip().lower()
    if normalized_mode not in {"strict", "partial"}:
        raise ValueError("mode must be strict or partial")
    readiness = inspect_historical_analysis_readiness(
        start_date=start,
        end_date=end,
        domain_id=domain_id,
        universe_snapshot_id=universe_snapshot_id,
    )
    expected_dates = readiness["expected_trade_dates"]
    readiness_by_date = {item["trade_date"]: item for item in readiness["date_results"]}
    base = {
        "replay_version": HISTORICAL_SCORING_LINKAGE_REPLAY_VERSION,
        "materialized_replay_version": HISTORICAL_MATERIALIZED_REPLAY_VERSION,
        "mode": normalized_mode,
        "source_mode": "formal_materialized_snapshots",
        "start_date": start,
        "end_date": end,
        "domain_id": str(domain_id).strip(),
        "universe_snapshot_id": str(universe_snapshot_id).strip(),
        "writes_performed": False,
        "future_data_used": False,
        "formal_materialization_confirmed": bool(readiness["strict_ready"]),
        "materialization_readiness": readiness,
        "version_contract": {
            "theme_score_version": THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
            "theme_stage_version": THEME_STAGE_VERSION,
            "trade_signal_version": TRADE_SIGNAL_SCORE_VERSION,
            "linkage_status": "v2_aligned",
        },
    }
    if not expected_dates:
        return {
            **base,
            "status": "blocked",
            "strict_ready": False,
            "blocking_reasons": ["trade_calendar_coverage_missing"],
            "expected_date_count": 0,
            "observed_date_count": 0,
            "strict_ready_date_count": 0,
            "blocked_date_count": 0,
            "partial_date_count": 0,
            "succeeded_date_count": 0,
            "signal_count": 0,
            "theme_count": 0,
            "transition_count": 0,
            "daily": [],
            "theme_series": [],
            "daily_signal_activity": [],
            "acceptance": _acceptance_summary(
                expected_date_count=0,
                observed_date_count=0,
                strict_ready=False,
                daily=[],
                theme_series=[],
                writes_performed=False,
                future_data_used=False,
            ),
        }

    daily: list[dict[str, Any]] = []
    points_by_theme: dict[str, list[dict[str, Any]]] = defaultdict(list)
    theme_names: dict[str, str] = {}
    for trade_date in expected_dates:
        result = _day_result(
            domain_id=str(domain_id).strip(),
            trade_date=trade_date,
            universe_snapshot_id=str(universe_snapshot_id).strip(),
            readiness_day=readiness_by_date[trade_date],
        )
        daily.append(_daily_summary(trade_date, result))
        for theme in result.get("themes") or []:
            theme_id = str(theme.get("theme_id") or "").strip()
            if not theme_id:
                continue
            theme_names[theme_id] = str(theme.get("theme_name") or theme_id)
            points_by_theme[theme_id].append(_theme_point(trade_date, theme))

    blocked_dates = [item["trade_date"] for item in daily if item.get("status") == "blocked"]
    strict_ready = not blocked_dates and len(daily) == len(expected_dates)
    if normalized_mode == "strict" and not strict_ready:
        status = "blocked"
    elif blocked_dates:
        status = "partial"
    else:
        status = "succeeded"

    daily_activity_by_date = {
        str(item["trade_date"]): {
            "trade_date": item["trade_date"],
            "status": item["status"],
            "new_signal_count": 0,
            "retained_signal_count": 0,
            "exited_signal_count": 0,
            "reactivated_signal_count": 0,
            "action_upgrade_count": 0,
            "action_downgrade_count": 0,
            "active_signal_count": 0,
            "active_theme_count": 0,
        }
        for item in daily
    }
    theme_series: list[dict[str, Any]] = []
    for theme_id, points in sorted(points_by_theme.items()):
        series = _series_summary(theme_id, points)
        series["theme_name"] = theme_names.get(theme_id) or theme_id
        lifecycle_summary, theme_activity = _signal_lifecycle(theme_id, points)
        series.update(lifecycle_summary)
        for activity in theme_activity:
            aggregate = daily_activity_by_date.get(str(activity["trade_date"]))
            if aggregate is None:
                continue
            for key in (
                "new_signal_count",
                "retained_signal_count",
                "exited_signal_count",
                "reactivated_signal_count",
                "action_upgrade_count",
                "action_downgrade_count",
                "active_signal_count",
            ):
                aggregate[key] += int(activity.get(key) or 0)
            if int(activity.get("active_signal_count") or 0) > 0:
                aggregate["active_theme_count"] += 1
        theme_series.append(series)

    daily_signal_activity = [daily_activity_by_date[str(item["trade_date"])] for item in daily]
    for item in daily:
        item["signal_activity"] = daily_activity_by_date[str(item["trade_date"])]
    blocking_reasons = list(readiness.get("blocking_reasons") or [])
    acceptance = _acceptance_summary(
        expected_date_count=len(expected_dates),
        observed_date_count=len(daily),
        strict_ready=strict_ready,
        daily=daily,
        theme_series=theme_series,
        writes_performed=False,
        future_data_used=False,
    )
    acceptance["checks"]["formal_materialization_confirmed"] = bool(readiness["strict_ready"])
    if not readiness["strict_ready"]:
        acceptance["blocking_reasons"] = list(dict.fromkeys(
            list(acceptance.get("blocking_reasons") or []) + ["formal_materialization_coverage_incomplete"]
        ))
        acceptance["can_materialize_formal"] = False
        acceptance["status"] = "not_ready"
    return {
        **base,
        "status": status,
        "strict_ready": strict_ready,
        "blocking_reasons": blocking_reasons,
        "expected_date_count": len(expected_dates),
        "observed_date_count": len(daily),
        "strict_ready_date_count": sum(bool(item.get("strict_ready")) for item in daily),
        "blocked_date_count": len(blocked_dates),
        "partial_date_count": len(blocked_dates),
        "succeeded_date_count": len(daily) - len(blocked_dates),
        "signal_count": sum(int(item.get("signal_count") or 0) for item in daily),
        "theme_count": len(theme_series),
        "transition_count": sum(int(item.get("stage_transition_count") or 0) for item in theme_series),
        "signal_transition_count": sum(int(item.get("signal_transition_count") or 0) for item in theme_series),
        "daily_signal_activity": daily_signal_activity,
        "daily": daily,
        "theme_series": theme_series,
        "acceptance": acceptance,
    }


__all__ = [
    "HISTORICAL_MATERIALIZED_REPLAY_VERSION",
    "replay_historical_materialized_analysis",
]
