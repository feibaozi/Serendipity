"""Deterministic audit of observed A-share limit events.

This module describes rule evidence only.  A ``blocked`` event means the
source observed a likely sealed limit at the open; it is intentionally not a
backtest order block until order timing and queue semantics are implemented.
"""

from __future__ import annotations

from datetime import date
from typing import Any


RULE_VERSION = "a_share_limit_rule_audit_v1"
ORDER_OBSERVATION_VERSION = "a_share_order_observation_v1"
ORDER_EXECUTION_REPLAY_VERSION = "a_share_order_execution_replay_v1"
HARD_BLOCK_GATE_VERSION = "a_share_hard_block_gate_v1"
ORDER_FILL_FACT_VERSION = "a_share_order_fill_fact_v1"
EVENT_PCT_TOLERANCE = 0.35
NEW_LISTING_NO_LIMIT_TRADING_DAYS = 5

_BOARD_ALIASES = {
    "MAIN": "main",
    "主板": "main",
    "M": "main",
    "GEM": "gem",
    "创业板": "gem",
    "STAR": "star",
    "科创板": "star",
    "BSE": "bse",
    "北交所": "bse",
}
_BOARD_LIMIT_PCT = {"main": 10.0, "gem": 20.0, "star": 20.0, "bse": 30.0}


def normalize_board(value: Any) -> str | None:
    raw = str(value or "").strip().upper()
    return _BOARD_ALIASES.get(raw)


def _normalize_date(value: Any) -> str | None:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    elif len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        return None


def _is_st(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    raw = str(value).strip().lower()
    if raw in {"1", "true", "yes", "y", "st", "是"}:
        return True
    if raw in {"0", "false", "no", "n", "非st", "否"}:
        return False
    return None


def _time_value(value: Any) -> str | None:
    raw = str(value or "").strip()
    if not raw or not raw.isdigit():
        return None
    if len(raw) < 6:
        raw = raw.zfill(6)
    return raw[:6]


def _expected_limit_pct(master: dict[str, Any]) -> tuple[float | None, str | None, list[str]]:
    missing: list[str] = []
    board = normalize_board(master.get("board"))
    st = _is_st(master.get("is_st"))
    if st is None:
        missing.append("is_st")
    if board is None:
        missing.append("board")
    if missing:
        return None, None, sorted(missing)
    if st:
        return 5.0, "st", []
    return _BOARD_LIMIT_PCT.get(board), board, []


def _new_listing_status(
    *,
    list_date: str | None,
    trade_date: str,
    calendar_dates: list[str],
) -> tuple[bool | None, int | None]:
    if not list_date:
        return None, None
    dates = [item for item in calendar_dates if list_date <= item <= trade_date]
    if not dates:
        return None, None
    age = len(dates)
    return age <= NEW_LISTING_NO_LIMIT_TRADING_DAYS, age


def evaluate_limit_event_rules(
    events: list[dict[str, Any]],
    *,
    master_facts: dict[str, dict[str, Any]],
    calendar_dates: list[str],
) -> dict[str, Any]:
    """Audit observed limit events without changing any valuation rows."""

    rows: list[dict[str, Any]] = []
    status_counts = {"passed": 0, "warning": 0, "blocked": 0, "unknown": 0}
    missing_fields: set[str] = set()
    rule_counts: dict[str, int] = {}
    for event in events:
        code = str(event.get("stock_code") or "")
        trade_date = _normalize_date(event.get("trade_date")) or ""
        event_type = str(event.get("limit_type") or "unknown")
        master = dict(master_facts.get(code) or {})
        available_as_of = _normalize_date(master.get("available_as_of"))
        if available_as_of and trade_date and available_as_of > trade_date:
            master = {}
        expected_pct, rule_name, missing = _expected_limit_pct(master)
        missing_fields.update(missing)
        new_listing, listing_age = _new_listing_status(
            list_date=_normalize_date(master.get("list_date")),
            trade_date=trade_date,
            calendar_dates=calendar_dates,
        )
        if new_listing is True:
            rule_name = "new_listing_no_limit"
            expected_pct = None
            missing_fields.add("new_listing_rule_confirmation")
        observed_pct = event.get("pct_change")
        try:
            observed_pct_value = abs(float(observed_pct)) if observed_pct is not None else None
        except (TypeError, ValueError):
            observed_pct_value = None
        open_times = event.get("open_times")
        sealed = open_times is not None and str(open_times).strip() == "0"
        first_time = _time_value(event.get("first_time"))
        sealed_at_open = bool(sealed and first_time and first_time <= "093000")
        pct_delta = (
            round(abs(observed_pct_value - expected_pct), 4)
            if observed_pct_value is not None and expected_pct is not None
            else None
        )

        if missing or new_listing is True or event_type == "unknown":
            row_status = "unknown"
        elif event_type == "broken_board":
            row_status = "warning"
        elif pct_delta is not None and pct_delta > EVENT_PCT_TOLERANCE:
            row_status = "warning"
        elif event_type in {"limit_up", "limit_down"} and sealed_at_open:
            row_status = "blocked"
        else:
            row_status = "passed"

        status_counts[row_status] += 1
        rule_key = rule_name or "unknown"
        rule_counts[rule_key] = rule_counts.get(rule_key, 0) + 1
        rows.append(
            {
                "trade_date": trade_date,
                "stock_code": code,
                "limit_type": event_type,
                "rule_status": row_status,
                "rule_name": rule_name,
                "expected_limit_pct": expected_pct,
                "observed_abs_pct": observed_pct_value,
                "pct_delta": pct_delta,
                "sealed": sealed,
                "first_time": first_time,
                "sealed_at_open": sealed_at_open,
                "listing_age_trading_days": listing_age,
                "missing_fields": missing,
                "hard_block_applied": False,
            }
        )

    event_count = len(rows)
    status = "passed" if event_count and status_counts["warning"] == 0 and status_counts["blocked"] == 0 and status_counts["unknown"] == 0 else (
        "partial" if event_count else "pending"
    )
    return {
        "version": RULE_VERSION,
        "status": status,
        "event_count": event_count,
        "status_counts": status_counts,
        "rule_counts": rule_counts,
        "missing_fields": sorted(missing_fields),
        "hard_block_applied": False,
        "rows": rows[:500],
        "rows_truncated": max(0, event_count - 500),
    }


def _observation_status_counts() -> dict[str, int]:
    return {"passed": 0, "warning": 0, "blocked_observation": 0, "unknown": 0}


def _worst_observation_status(left: str, right: str) -> str:
    severity = {"passed": 0, "warning": 1, "blocked_observation": 2, "unknown": 3}
    return max((left, right), key=lambda value: severity[value])


def _event_evidence(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "trade_date": _normalize_date(event.get("trade_date")),
        "stock_code": str(event.get("stock_code") or ""),
        "limit_type": str(event.get("limit_type") or "unknown"),
        "first_time": _time_value(event.get("first_time")),
        "last_time": _time_value(event.get("last_time")),
        "open_times": event.get("open_times"),
        "source_id": str(event.get("source_id") or ""),
    }


def _observe_order_side(events: list[dict[str, Any]], side: str) -> tuple[str, list[str], list[dict[str, Any]]]:
    """Classify one actual entry/exit date from observed limit-event facts."""

    reasons: list[str] = []
    evidence = [_event_evidence(event) for event in events]
    if not events:
        return "passed", [f"{side}_no_limit_event_observed"], evidence

    status = "passed"
    for event in events:
        event_type = str(event.get("limit_type") or "unknown")
        open_times = event.get("open_times")
        sealed = open_times is not None and str(open_times).strip() == "0"
        first_time = _time_value(event.get("first_time"))
        sealed_at_open = sealed and first_time is not None and first_time <= "093000"
        if event_type == "unknown":
            status = _worst_observation_status(status, "unknown")
            reasons.append(f"{side}_unknown_limit_event")
        elif event_type == "broken_board":
            status = _worst_observation_status(status, "warning")
            reasons.append(f"{side}_broken_board_observed")
        elif event_type == "limit_up" and side == "entry":
            if sealed_at_open:
                status = _worst_observation_status(status, "blocked_observation")
                reasons.append("entry_limit_up_sealed_at_open")
            elif first_time is None or open_times is None:
                status = _worst_observation_status(status, "warning")
                reasons.append("entry_limit_up_timing_incomplete")
            else:
                reasons.append("entry_limit_up_not_sealed_at_open")
        elif event_type == "limit_down" and side == "exit":
            if sealed_at_open:
                status = _worst_observation_status(status, "blocked_observation")
                reasons.append("exit_limit_down_sealed_at_open")
            elif first_time is None or open_times is None:
                status = _worst_observation_status(status, "warning")
                reasons.append("exit_limit_down_timing_incomplete")
            else:
                reasons.append("exit_limit_down_not_sealed_at_open")

    if not reasons:
        # An event on the opposite side is evidence, but it is not an order
        # constraint for this side.
        reasons.append(f"{side}_no_relevant_limit_event")
    return status, sorted(set(reasons)), evidence


def evaluate_order_observations(
    positions: list[dict[str, Any]],
    events: list[dict[str, Any]],
    *,
    coverage: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Relate actual position dates to limit facts without blocking orders."""

    coverage_by_date = {
        str(row.get("trade_date")): str(row.get("fetch_status") or "unknown")
        for row in coverage or []
    }
    events_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for event in events:
        date_value = _normalize_date(event.get("trade_date"))
        code = str(event.get("stock_code") or "")
        if date_value and code:
            events_by_key.setdefault((code, date_value), []).append(event)

    rows: list[dict[str, Any]] = []
    overall_counts = _observation_status_counts()
    entry_counts = _observation_status_counts()
    exit_counts = _observation_status_counts()
    for position in positions:
        code = str(position.get("stock_code") or "")
        entry_date = _normalize_date(position.get("actual_entry_date"))
        exit_date = _normalize_date(position.get("actual_exit_date"))
        entry_coverage = coverage_by_date.get(entry_date or "", "unknown")
        exit_coverage = coverage_by_date.get(exit_date or "", "unknown")
        entry_events = events_by_key.get((code, entry_date or ""), []) if entry_date else []
        exit_events = events_by_key.get((code, exit_date or ""), []) if exit_date else []

        entry_status, entry_reasons, entry_evidence = _observe_order_side(entry_events, "entry")
        exit_status, exit_reasons, exit_evidence = _observe_order_side(exit_events, "exit")
        if entry_coverage != "passed":
            entry_status = "unknown"
            entry_reasons = ["entry_limit_fact_coverage_incomplete"]
        if exit_coverage != "passed":
            exit_status = "unknown"
            exit_reasons = ["exit_limit_fact_coverage_incomplete"]

        for counts, status in ((entry_counts, entry_status), (exit_counts, exit_status)):
            counts[status] += 1
        severity = {"passed": 0, "warning": 1, "blocked_observation": 2, "unknown": 3}
        overall_status = max((entry_status, exit_status), key=lambda value: severity[value])
        overall_counts[overall_status] += 1
        rows.append(
            {
                "stock_code": code,
                "canonical_name": position.get("canonical_name"),
                "actual_entry_date": entry_date,
                "actual_exit_date": exit_date,
                "entry_status": entry_status,
                "entry_reasons": entry_reasons,
                "entry_coverage_status": entry_coverage,
                "entry_evidence": entry_evidence,
                "exit_status": exit_status,
                "exit_reasons": exit_reasons,
                "exit_coverage_status": exit_coverage,
                "exit_evidence": exit_evidence,
                "overall_status": overall_status,
                "hard_block_applied": False,
            }
        )

    position_count = len(rows)
    if position_count == 0:
        status = "not_observed"
    elif overall_counts["unknown"] or overall_counts["warning"] or overall_counts["blocked_observation"]:
        status = "partial"
    else:
        status = "passed"
    return {
        "version": ORDER_OBSERVATION_VERSION,
        "status": status,
        "position_count": position_count,
        "status_counts": overall_counts,
        "entry_status_counts": entry_counts,
        "exit_status_counts": exit_counts,
        "hard_block_applied": False,
        "rows": rows[:500],
        "rows_truncated": max(0, position_count - 500),
    }


def _replay_status(observation_status: Any) -> str:
    if observation_status == "passed":
        return "eligible_observed"
    if observation_status in {"warning", "blocked_observation"}:
        return "review_required"
    return "unknown"


def evaluate_order_execution_replay(observations: dict[str, Any]) -> dict[str, Any]:
    """Translate observation facts into explicit order semantics only."""

    status_counts = {"eligible_observed": 0, "review_required": 0, "unknown": 0}
    rows: list[dict[str, Any]] = []
    for observation in observations.get("rows") or []:
        entry_status = _replay_status(observation.get("entry_status"))
        exit_status = _replay_status(observation.get("exit_status"))
        overall_status = (
            "unknown"
            if "unknown" in {entry_status, exit_status}
            else "review_required"
            if "review_required" in {entry_status, exit_status}
            else "eligible_observed"
        )
        status_counts[overall_status] += 1
        rows.append(
            {
                "stock_code": observation.get("stock_code"),
                "canonical_name": observation.get("canonical_name"),
                "actual_entry_date": observation.get("actual_entry_date"),
                "actual_exit_date": observation.get("actual_exit_date"),
                "entry_order_timing": "market_open",
                "entry_status": entry_status,
                "entry_observation_status": observation.get("entry_status"),
                "entry_reasons": observation.get("entry_reasons") or [],
                "exit_order_timing": "market_close",
                "exit_status": exit_status,
                "exit_observation_status": observation.get("exit_status"),
                "exit_reasons": observation.get("exit_reasons") or [],
                "overall_status": overall_status,
                "queue_model": "queue_not_modeled",
                "partial_fill_model": "partial_fill_not_modeled",
                "hard_block_applied": False,
            }
        )

    position_count = len(rows)
    status = "not_observed" if position_count == 0 else (
        "passed" if status_counts["review_required"] == 0 and status_counts["unknown"] == 0 else "partial"
    )
    return {
        "version": ORDER_EXECUTION_REPLAY_VERSION,
        "status": status,
        "position_count": position_count,
        "status_counts": status_counts,
        "entry_order_timing": "market_open",
        "exit_order_timing": "market_close",
        "queue_model": "queue_not_modeled",
        "partial_fill_model": "partial_fill_not_modeled",
        "hard_block_applied": False,
        "rows": rows[:500],
        "rows_truncated": max(0, position_count - 500),
    }


def evaluate_hard_block_readiness(
    order_replay: dict[str, Any],
    *,
    available_fact_fields: set[str] | None = None,
    order_source_status: str | None = None,
) -> dict[str, Any]:
    """Check whether order evidence is sufficient to consider hard blocking."""

    available = set(available_fact_fields or set())
    required = {
        "order_timestamp",
        "order_status",
        "order_quantity",
        "filled_quantity",
        "queue_evidence",
        "partial_fill_rule",
    }
    missing = sorted(required - available)
    reasons: list[str] = []
    if order_replay.get("queue_model") != "queue_v1":
        reasons.append("queue_model_not_implemented")
    if order_replay.get("partial_fill_model") != "partial_fill_v1":
        reasons.append("partial_fill_model_not_implemented")
    if order_replay.get("status") in {"partial", "not_observed"}:
        reasons.append("order_replay_not_complete")
    if order_source_status == "blocked":
        reasons.append("order_source_capability_blocked")
    if missing:
        reasons.append("order_fact_fields_incomplete")

    status = "ready_for_review" if not reasons else "blocked"
    return {
        "version": HARD_BLOCK_GATE_VERSION,
        "status": status,
        "hard_block_enabled": False,
        "hard_block_applied": False,
        "required_fact_fields": sorted(required),
        "available_fact_fields": sorted(available),
        "missing_fact_fields": missing,
        "order_source_status": order_source_status or "not_checked",
        "blocking_reasons": sorted(set(reasons)),
        "policy": "observation_only_until_order_facts_complete",
    }


def _resolve_fill_status(facts: list[dict[str, Any]]) -> tuple[str, list[str]]:
    if not facts:
        return "unknown", ["order_fact_missing"]
    statuses = {str(fact.get("order_status") or "unknown") for fact in facts}
    if "unknown" in statuses:
        return "unknown", ["order_fact_status_unknown"]
    if "partial" in statuses:
        return "partial", ["partial_fill_observed"]
    if "filled" in statuses and "rejected" in statuses:
        return "unknown", ["conflicting_order_statuses"]
    if statuses == {"rejected"}:
        return "rejected", ["order_rejected_observed"]
    if statuses == {"filled"}:
        return "filled", ["order_filled_observed"]
    return "unknown", ["unsupported_order_status"]


def evaluate_order_fill_facts(
    positions: list[dict[str, Any]],
    facts: list[dict[str, Any]],
    coverage: list[dict[str, Any]],
) -> dict[str, Any]:
    """Evaluate explicit order facts without changing any valuation result."""

    facts_by_key: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for fact in facts:
        key = (
            str(fact.get("stock_code") or ""),
            str(fact.get("order_side") or ""),
            _normalize_date(fact.get("trade_date")) or "",
        )
        if key[0] and key[2]:
            facts_by_key.setdefault(key, []).append(fact)

    available: set[str] = set()
    if facts and all(fact.get("order_timestamp") for fact in facts):
        available.add("order_timestamp")
    if facts and all(fact.get("order_status") for fact in facts):
        available.add("order_status")
    if facts and all(fact.get("order_quantity") is not None for fact in facts):
        available.add("order_quantity")
    if facts and all(fact.get("filled_quantity") is not None for fact in facts):
        available.add("filled_quantity")
    if facts and all(
        fact.get("queue_position") is not None or fact.get("matched_volume") is not None
        for fact in facts
    ):
        available.add("queue_evidence")
    if facts and all(fact.get("partial_fill_rule") for fact in facts):
        available.add("partial_fill_rule")

    coverage_statuses = {str(row.get("fetch_status") or "unknown") for row in coverage}
    coverage_status = "passed" if coverage_statuses and coverage_statuses == {"passed"} else (
        "partial" if coverage_statuses else "unknown"
    )
    status_counts = {"filled": 0, "partial": 0, "rejected": 0, "unknown": 0}
    rows: list[dict[str, Any]] = []
    for position in positions:
        code = str(position.get("stock_code") or "")
        entry_date = _normalize_date(position.get("actual_entry_date"))
        exit_date = _normalize_date(position.get("actual_exit_date"))
        entry_facts = facts_by_key.get((code, "entry", entry_date or ""), [])
        exit_facts = facts_by_key.get((code, "exit", exit_date or ""), [])
        entry_status, entry_reasons = _resolve_fill_status(entry_facts)
        exit_status, exit_reasons = _resolve_fill_status(exit_facts)
        overall_status = "unknown" if "unknown" in {entry_status, exit_status} else (
            "rejected" if "rejected" in {entry_status, exit_status} else (
                "partial" if "partial" in {entry_status, exit_status} else "filled"
            )
        )
        status_counts[overall_status] += 1
        rows.append(
            {
                "stock_code": code,
                "canonical_name": position.get("canonical_name"),
                "actual_entry_date": entry_date,
                "actual_exit_date": exit_date,
                "entry_fill_status": entry_status,
                "entry_reasons": entry_reasons,
                "entry_fact_ids": [str(fact.get("order_id") or "") for fact in entry_facts],
                "exit_fill_status": exit_status,
                "exit_reasons": exit_reasons,
                "exit_fact_ids": [str(fact.get("order_id") or "") for fact in exit_facts],
                "overall_status": overall_status,
                "hard_block_applied": False,
            }
        )

    position_count = len(rows)
    status = "not_observed" if position_count == 0 else (
        "passed" if status_counts["unknown"] == 0 and status_counts["partial"] == 0 else "partial"
    )
    required_fields = {
        "order_timestamp",
        "order_status",
        "order_quantity",
        "filled_quantity",
        "queue_evidence",
        "partial_fill_rule",
    }
    return {
        "version": ORDER_FILL_FACT_VERSION,
        "status": status,
        "coverage_status": coverage_status,
        "position_count": position_count,
        "fact_count": len(facts),
        "status_counts": status_counts,
        "available_fact_fields": sorted(available),
        "missing_fact_fields": sorted(required_fields - available),
        "hard_block_applied": False,
        "rows": rows[:500],
        "rows_truncated": max(0, position_count - 500),
    }
