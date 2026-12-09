"""Multi-day, read-only replay for the historical scoring linkage pipeline."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.signals.historical_linkage_recompute import recompute_historical_scoring_linkage
from app.signals.trade_execution import TRADE_SIGNAL_SCORE_VERSION
from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION
from app.themes.stages import THEME_STAGE_VERSION


HISTORICAL_SCORING_LINKAGE_REPLAY_VERSION = "historical_scoring_linkage_replay_v1"
HISTORICAL_LINKAGE_REPLAY_ACCEPTANCE_VERSION = "historical_linkage_replay_acceptance_v1"
MAX_REPLAY_DATES = 120

# These labels are the current research-only action levels.  The lifecycle
# report compares labels by this explicit order instead of relying on lexical
# ordering, so an English or localized label can still be handled safely.
ACTION_LEVELS = {
    "avoid": 0,
    "observe": 1,
    "track": 2,
    "research": 3,
    "candidate": 4,
}


def _date_text(value: Any, field_name: str) -> str:
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _action_counts(signals: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(str(signal.get("action_label") or "unclassified") for signal in signals)
    return dict(sorted(counts.items()))


def _signal_preview(signal: dict[str, Any]) -> dict[str, Any]:
    source_quality = signal.get("source_quality") if isinstance(signal.get("source_quality"), dict) else {}
    linkage = signal.get("linkage") if isinstance(signal.get("linkage"), dict) else {}
    return {
        "stock_code": signal.get("stock_code"),
        "stock_name": signal.get("stock_name"),
        "action_label": signal.get("action_label"),
        "total_score": signal.get("total_score"),
        "quality_status": signal.get("quality_status"),
        "status": signal.get("status"),
        "missing_components": list(signal.get("missing_components") or []),
        "proxy_factor_ids": list(signal.get("proxy_factor_ids") or []),
        "theme_score_version": linkage.get("theme_score_version") or source_quality.get("theme_score_version"),
        "theme_stage_version": linkage.get("theme_stage_version") or source_quality.get("theme_stage_version"),
        "theme_linkage_status": linkage.get("status") or source_quality.get("linkage_status"),
        "trade_signal_version": signal.get("score_version") or TRADE_SIGNAL_SCORE_VERSION,
    }


def _theme_point(trade_date: str, theme: dict[str, Any]) -> dict[str, Any]:
    theme_score = theme.get("theme_score") or {}
    score = theme_score.get("recomputed") if isinstance(theme_score.get("recomputed"), dict) else {}
    components = score.get("components") if isinstance(score.get("components"), dict) else {}
    industrial_logic = components.get("industrial_logic") if isinstance(components.get("industrial_logic"), dict) else {}
    market_confirmation = components.get("market_confirmation") if isinstance(components.get("market_confirmation"), dict) else {}
    stage = theme.get("theme_stage") or {}
    chain = theme.get("chain_opportunity") or {}
    signals = [item for item in theme.get("signals") or [] if isinstance(item, dict)]
    return {
        "trade_date": trade_date,
        "status": theme.get("status"),
        "theme_score": score.get("total_score"),
        "theme_rating": score.get("rating"),
        "theme_quality_status": score.get("quality_status"),
        "industrial_logic_score": industrial_logic.get("total_score"),
        "market_confirmation_score": market_confirmation.get("total_score"),
        "industrial_logic_quality_status": industrial_logic.get("quality_status"),
        "market_confirmation_quality_status": market_confirmation.get("quality_status"),
        "stage_label": stage.get("stage_label"),
        "stage_score": stage.get("stage_score"),
        "stage_quality_status": stage.get("quality_status"),
        "chain_score": chain.get("total_score"),
        "chain_rating": chain.get("rating"),
        "chain_quality_status": chain.get("quality_status"),
        "version_contract": {
            "theme_score_version": score.get("score_version"),
            "theme_stage_version": stage.get("stage_version"),
            "trade_signal_version": TRADE_SIGNAL_SCORE_VERSION,
            "linkage_status": "aligned" if score.get("score_version") == THEME_MAINLINE_DYNAMIC_SCORE_VERSION and stage.get("stage_version") == THEME_STAGE_VERSION else "missing",
        },
        "signal_count": len(signals),
        "action_counts": _action_counts(signals),
        "signals": [_signal_preview(signal) for signal in signals],
        "missing_components": list((theme.get("explanation") or {}).get("missing_components") or []),
        "proxy_factor_ids": list((theme.get("explanation") or {}).get("proxy_factor_ids") or []),
        "evidence_count": int((theme.get("explanation") or {}).get("evidence_count") or 0),
    }


def _signal_identity(signal: dict[str, Any]) -> str:
    stock_code = str(signal.get("stock_code") or "").strip()
    return stock_code


def _signal_map(point: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return one strongest signal per stock for a usable replay point."""
    if str(point.get("status") or "") in {"blocked", "not_observed"}:
        return {}
    selected: dict[str, dict[str, Any]] = {}
    for signal in point.get("signals") or []:
        if not isinstance(signal, dict):
            continue
        identity = _signal_identity(signal)
        if not identity:
            continue
        current = selected.get(identity)
        if current is None:
            selected[identity] = signal
            continue
        current_score = current.get("total_score")
        candidate_score = signal.get("total_score")
        current_rank = ACTION_LEVELS.get(str(current.get("action_label") or ""), -1)
        candidate_rank = ACTION_LEVELS.get(str(signal.get("action_label") or ""), -1)
        if (
            candidate_rank > current_rank
            or (candidate_rank == current_rank and (candidate_score or -1) > (current_score or -1))
        ):
            selected[identity] = signal
    return selected


def _action_change_counts(
    previous: dict[str, dict[str, Any]],
    current: dict[str, dict[str, Any]],
) -> tuple[int, int]:
    upgrades = 0
    downgrades = 0
    for identity in previous.keys() & current.keys():
        before = ACTION_LEVELS.get(str(previous[identity].get("action_label") or ""), -1)
        after = ACTION_LEVELS.get(str(current[identity].get("action_label") or ""), -1)
        if after > before:
            upgrades += 1
        elif after < before:
            downgrades += 1
    return upgrades, downgrades


def _signal_lifecycle(
    theme_id: str,
    points: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Build per-stock lifecycle rows and daily activity for one theme.

    Blocked and not-observed points are skipped for continuity comparisons.
    A usable date with an empty signal set is an explicit exit, so a signal
    cannot appear continuous across a real, signal-free trading day.
    """
    ordered = sorted(points, key=lambda item: str(item.get("trade_date") or ""))
    lifecycle: dict[str, dict[str, Any]] = {}
    daily_activity: list[dict[str, Any]] = []
    previous: dict[str, dict[str, Any]] | None = None
    seen: set[str] = set()

    for point in ordered:
        point_status = str(point.get("status") or "")
        if point_status in {"blocked", "not_observed"}:
            continue
        current = _signal_map(point)
        previous_map = previous if previous is not None else {}
        previous_ids = set(previous_map)
        current_ids = set(current)
        new_ids = current_ids - previous_ids
        retained_ids = current_ids & previous_ids
        exited_ids = previous_ids - current_ids
        reactivated_ids = new_ids & seen
        upgrades, downgrades = _action_change_counts(previous_map, current)
        trade_date = str(point.get("trade_date") or "")

        for identity in set(lifecycle) - current_ids:
            lifecycle[identity]["current_streak"] = 0
            lifecycle[identity]["status"] = "inactive"

        for identity, signal in current.items():
            row = lifecycle.setdefault(identity, {
                "stock_code": identity,
                "stock_name": signal.get("stock_name"),
                "first_signal_date": trade_date,
                "last_signal_date": trade_date,
                "active_days": 0,
                "current_streak": 0,
                "reentry_count": 0,
                "current_action_label": None,
                "peak_action_label": None,
                "peak_action_rank": -1,
                "status": "active",
            })
            row["stock_name"] = signal.get("stock_name") or row.get("stock_name")
            row["last_signal_date"] = trade_date
            row["active_days"] = int(row.get("active_days") or 0) + 1
            row["current_streak"] = int(row.get("current_streak") or 0) + 1
            if identity in reactivated_ids:
                row["reentry_count"] = int(row.get("reentry_count") or 0) + 1
            action_label = str(signal.get("action_label") or "unclassified")
            action_rank = ACTION_LEVELS.get(action_label, -1)
            row["current_action_label"] = action_label
            if action_rank > int(row.get("peak_action_rank") or -1):
                row["peak_action_rank"] = action_rank
                row["peak_action_label"] = action_label
            row["status"] = "active"
        seen.update(current_ids)
        daily_activity.append({
            "trade_date": trade_date,
            "new_signal_count": len(new_ids),
            "retained_signal_count": len(retained_ids),
            "exited_signal_count": len(exited_ids),
            "reactivated_signal_count": len(reactivated_ids),
            "action_upgrade_count": upgrades,
            "action_downgrade_count": downgrades,
            "active_signal_count": len(current_ids),
        })
        previous = current

    lifecycle_rows = sorted(
        lifecycle.values(),
        key=lambda item: (
            item.get("status") != "active",
            -int(item.get("active_days") or 0),
            str(item.get("stock_code") or ""),
        ),
    )
    summary = {
        "active_signal_count": len(_signal_map(ordered[-1])) if ordered and str(ordered[-1].get("status") or "") not in {"blocked", "not_observed"} else 0,
        "new_signal_count": sum(int(item["new_signal_count"]) for item in daily_activity),
        "retained_signal_count": sum(int(item["retained_signal_count"]) for item in daily_activity),
        "exited_signal_count": sum(int(item["exited_signal_count"]) for item in daily_activity),
        "reactivated_signal_count": sum(int(item["reactivated_signal_count"]) for item in daily_activity),
        "action_upgrade_count": sum(int(item["action_upgrade_count"]) for item in daily_activity),
        "action_downgrade_count": sum(int(item["action_downgrade_count"]) for item in daily_activity),
        "signal_transition_count": sum(
            int(item["new_signal_count"])
            + int(item["exited_signal_count"])
            + int(item["action_upgrade_count"])
            + int(item["action_downgrade_count"])
            for item in daily_activity
        ),
    }
    return {**summary, "signal_lifecycle": lifecycle_rows}, daily_activity


def _daily_summary(trade_date: str, result: dict[str, Any]) -> dict[str, Any]:
    gate = result.get("gate") or {}
    layers = result.get("layers") or {}
    return {
        "trade_date": trade_date,
        "status": result.get("status"),
        "strict_ready": bool(gate.get("strict_ready")),
        "blocking_reasons": list(gate.get("blocking_reasons") or []),
        "theme_count": int(result.get("theme_count") or 0),
        "signal_count": int(result.get("signal_count") or 0),
        "partial_count": int(result.get("partial_count") or 0),
        "blocked_count": int(result.get("blocked_count") or 0),
        "layers": {
            key: {
                "status": value.get("status"),
                "result_count": int(value.get("result_count") or 0),
                "partial_count": int(value.get("partial_count") or 0),
                "blocked_count": int(value.get("blocked_count") or 0),
            }
            for key, value in layers.items()
            if isinstance(value, dict)
        },
        "quality_summary": result.get("quality_summary") or {},
    }


def _series_summary(theme_id: str, points: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = sorted(points, key=lambda item: str(item.get("trade_date") or ""))
    transitions: list[dict[str, Any]] = []
    previous_stage: str | None = None
    first_signal_date: str | None = None
    action_days = 0
    score_values = [
        float(item["theme_score"])
        for item in ordered
        if item.get("theme_score") is not None
    ]
    for point in ordered:
        stage = str(point.get("stage_label") or "").strip()
        if stage and previous_stage and stage != previous_stage:
            transitions.append({
                "trade_date": point.get("trade_date"),
                "from": previous_stage,
                "to": stage,
                "theme_score": point.get("theme_score"),
            })
        if stage:
            previous_stage = stage
        if int(point.get("signal_count") or 0) > 0:
            action_days += 1
            first_signal_date = first_signal_date or str(point.get("trade_date") or "")
    return {
        "theme_id": theme_id,
        "theme_name": None,
        "point_count": len(ordered),
        "signal_days": action_days,
        "first_signal_date": first_signal_date,
        "stage_transition_count": len(transitions),
        "stage_transitions": transitions,
        "score_min": min(score_values) if score_values else None,
        "score_max": max(score_values) if score_values else None,
        "points": ordered,
    }


def _acceptance_summary(
    *,
    expected_date_count: int,
    observed_date_count: int,
    strict_ready: bool,
    daily: list[dict[str, Any]],
    theme_series: list[dict[str, Any]],
    writes_performed: bool,
    future_data_used: bool,
) -> dict[str, Any]:
    point_contracts = [
        point.get("version_contract") or {}
        for series in theme_series
        for point in series.get("points") or []
        if str(point.get("status") or "") not in {"blocked", "not_observed"}
    ]
    version_chain_aligned = bool(point_contracts) and all(
        contract.get("theme_score_version") == THEME_MAINLINE_DYNAMIC_SCORE_VERSION
        and contract.get("theme_stage_version") == THEME_STAGE_VERSION
        and contract.get("trade_signal_version") == TRADE_SIGNAL_SCORE_VERSION
        and contract.get("linkage_status") == "aligned"
        for contract in point_contracts
    )
    checks = {
        "trade_date_coverage_complete": expected_date_count > 0 and observed_date_count == expected_date_count,
        "strict_input_gate_passed": bool(strict_ready),
        "version_chain_aligned": version_chain_aligned,
        "future_data_excluded": not future_data_used,
        "read_only_confirmed": not writes_performed,
        "scored_point_available": bool(point_contracts),
    }
    blocking_reasons = [key for key, passed in checks.items() if not passed]
    can_materialize_formal = all(checks.values())
    return {
        "acceptance_version": HISTORICAL_LINKAGE_REPLAY_ACCEPTANCE_VERSION,
        "status": "ready_for_formal_materialization" if can_materialize_formal else "not_ready",
        "checks": checks,
        "blocking_reasons": blocking_reasons,
        "can_materialize_formal": can_materialize_formal,
        "rule": "正式物化必须满足全部交易日严格通过、至少存在一个完整版本链点、无未来数据且当前回放未写入正式快照。",
    }


def replay_historical_scoring_linkage(
    *,
    start_date: str,
    end_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    mode: str = "strict",
) -> dict[str, Any]:
    start = _date_text(start_date, "start_date")
    end = _date_text(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be on or before end_date")
    normalized_domain = str(domain_id or "").strip()
    scope_id = str(universe_snapshot_id or "").strip()
    normalized_mode = str(mode or "strict").strip().lower()
    if not normalized_domain:
        raise ValueError("historical linkage replay requires domain_id")
    if not scope_id:
        raise ValueError("historical linkage replay requires universe_snapshot_id")
    if normalized_mode not in {"strict", "partial"}:
        raise ValueError("mode must be strict or partial")

    expected_dates = get_open_trade_dates(start, end, market="CN_A_SHARE")
    if len(expected_dates) > MAX_REPLAY_DATES:
        raise ValueError(f"historical linkage replay supports at most {MAX_REPLAY_DATES} trading days")
    base = {
        "replay_version": HISTORICAL_SCORING_LINKAGE_REPLAY_VERSION,
        "mode": normalized_mode,
        "start_date": start,
        "end_date": end,
        "domain_id": normalized_domain,
        "universe_snapshot_id": scope_id,
        "writes_performed": False,
        "future_data_used": False,
        "rules": {
            "calendar": "trade_calendar_v2, is_open=1",
            "daily_pipeline": "theme_score -> theme_stage -> chain_opportunity -> trade_signal",
            "date_policy": "each day is calculated with inputs visible on that trade date; no current-day substitution",
            "strict_mode": "every expected trading day must pass the single-day input gate; partial layer quality remains visible",
            "detail_policy": "multi-day response returns compact points; single-day preview remains the source of full factor evidence",
            "formal_snapshot_write": "disabled",
        },
        "expected_trade_dates": expected_dates,
        "expected_date_count": len(expected_dates),
        "calendar_status": "ready" if expected_dates else "blocked",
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
            "acceptance": {
                "acceptance_version": HISTORICAL_LINKAGE_REPLAY_ACCEPTANCE_VERSION,
                "status": "not_ready",
                "checks": {
                    "trade_date_coverage_complete": False,
                    "strict_input_gate_passed": False,
                    "version_chain_aligned": False,
                    "future_data_excluded": True,
                    "read_only_confirmed": True,
                    "scored_point_available": False,
                },
                "blocking_reasons": ["trade_calendar_coverage_missing"],
                "can_materialize_formal": False,
                "rule": "正式物化必须满足全部交易日严格通过、至少存在一个完整版本链点、无未来数据且当前回放未写入正式快照。",
            },
        }

    daily: list[dict[str, Any]] = []
    points_by_theme: dict[str, list[dict[str, Any]]] = defaultdict(list)
    theme_names: dict[str, str] = {}
    replay_errors: list[dict[str, str]] = []
    for trade_date in expected_dates:
        try:
            result = recompute_historical_scoring_linkage(
                trade_date=trade_date,
                domain_id=normalized_domain,
                universe_snapshot_id=scope_id,
            )
        except (FileNotFoundError, ValueError) as exc:
            replay_errors.append({"trade_date": trade_date, "error": str(exc)})
            daily.append({
                "trade_date": trade_date,
                "status": "blocked",
                "strict_ready": False,
                "blocking_reasons": ["daily_replay_error"],
                "error": str(exc),
                "theme_count": 0,
                "signal_count": 0,
                "partial_count": 0,
                "blocked_count": 0,
                "layers": {},
                "quality_summary": {},
            })
            continue
        daily.append(_daily_summary(trade_date, result))
        for theme in result.get("themes") or []:
            theme_id = str(theme.get("theme_id") or "").strip()
            if not theme_id:
                continue
            theme_names[theme_id] = str(theme.get("theme_name") or theme_id)
            points_by_theme[theme_id].append(_theme_point(trade_date, theme))

    valid_dates = {
        str(item.get("trade_date") or "")
        for item in daily
        if str(item.get("status") or "") != "blocked"
    }
    for theme_id, points in points_by_theme.items():
        observed_dates = {str(item.get("trade_date") or "") for item in points}
        for trade_date in sorted(valid_dates - observed_dates):
            points.append({
                "trade_date": trade_date,
                "status": "not_observed",
                "signal_count": 0,
                "action_counts": {},
                "signals": [],
                "missing_components": [],
                "proxy_factor_ids": [],
                "evidence_count": 0,
            })

    daily_activity_by_date = {
        str(item.get("trade_date") or ""): {
            "trade_date": item.get("trade_date"),
            "status": item.get("status"),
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
    theme_series = []
    for theme_id, points in sorted(points_by_theme.items()):
        series = _series_summary(theme_id, points)
        series["theme_name"] = theme_names.get(theme_id) or theme_id
        lifecycle_summary, theme_daily_activity = _signal_lifecycle(theme_id, points)
        series.update(lifecycle_summary)
        for activity in theme_daily_activity:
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

    blocked_dates = [item["trade_date"] for item in daily if item.get("status") == "blocked" or not item.get("strict_ready")]
    partial_dates = [item["trade_date"] for item in daily if item.get("status") == "partial"]
    succeeded_dates = [item["trade_date"] for item in daily if item.get("status") == "succeeded"]
    strict_ready = len(blocked_dates) == 0 and len(daily) == len(expected_dates)
    blocking_reasons = sorted({
        reason
        for item in daily
        for reason in item.get("blocking_reasons") or []
    })
    if replay_errors:
        blocking_reasons.append("daily_replay_error")
    blocking_reasons = sorted(set(blocking_reasons))
    if normalized_mode == "strict" and not strict_ready:
        status = "blocked"
    elif blocked_dates or partial_dates or replay_errors:
        status = "partial"
    else:
        status = "succeeded"
    acceptance = _acceptance_summary(
        expected_date_count=len(expected_dates),
        observed_date_count=len(daily),
        strict_ready=strict_ready,
        daily=daily,
        theme_series=theme_series,
        writes_performed=False,
        future_data_used=False,
    )
    return {
        **base,
        "status": status,
        "strict_ready": strict_ready,
        "blocking_reasons": blocking_reasons,
        "observed_date_count": len(daily),
        "strict_ready_date_count": sum(bool(item.get("strict_ready")) for item in daily),
        "blocked_date_count": len(blocked_dates),
        "partial_date_count": len(partial_dates),
        "succeeded_date_count": len(succeeded_dates),
        "blocked_dates": blocked_dates,
        "partial_dates": partial_dates,
        "replay_errors": replay_errors,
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
    "HISTORICAL_SCORING_LINKAGE_REPLAY_VERSION",
    "HISTORICAL_LINKAGE_REPLAY_ACCEPTANCE_VERSION",
    "MAX_REPLAY_DATES",
    "replay_historical_scoring_linkage",
]
