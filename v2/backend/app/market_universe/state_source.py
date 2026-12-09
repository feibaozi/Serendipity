from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any, Callable

from app.data_sources.probes import _post_tushare


@dataclass(frozen=True)
class HistoryStateSourceSpec:
    source_id: str
    facet: str
    endpoint: str | None
    required_fields: tuple[str, ...]
    mode: str
    strict_capable: bool
    notes: str
    available_from: str | None = None


HISTORY_STATE_SOURCE_SPECS: tuple[HistoryStateSourceSpec, ...] = (
    HistoryStateSourceSpec(
        source_id="tushare/stock_basic",
        facet="listing_boundary",
        endpoint="stock_basic",
        required_fields=("ts_code", "name", "list_date", "list_status"),
        mode="current_master",
        strict_capable=True,
        notes="Current master plus immutable listing boundary candidates.",
    ),
    HistoryStateSourceSpec(
        source_id="tushare/namechange",
        facet="name_history",
        endpoint="namechange",
        required_fields=("ts_code", "name", "start_date"),
        mode="event_interval",
        strict_capable=False,
        notes="Requires interval reconstruction before point-in-time reads.",
    ),
    HistoryStateSourceSpec(
        source_id="tushare/suspend_d",
        facet="suspension_history",
        endpoint="suspend_d",
        required_fields=("ts_code", "trade_date", "suspend_timing", "suspend_type"),
        mode="event_interval",
        strict_capable=False,
        notes="Suspension and resumption events must be paired into intervals.",
    ),
    HistoryStateSourceSpec(
        source_id="tushare/stock_st",
        facet="st_history",
        endpoint="stock_st",
        required_fields=("ts_code", "name", "trade_date", "type", "type_name"),
        mode="daily_state",
        strict_capable=True,
        notes="Authoritative daily ST list candidate; source history starts at 2016-01-01.",
        available_from="2016-01-01",
    ),
)

_REQUIRED_FACETS = ("listing_boundary", "name_history", "suspension_history", "st_history")
Requester = Callable[[str, dict[str, Any], str], dict[str, Any]]


def _parse_date(value: str | date | None, *, field_name: str) -> date:
    if isinstance(value, date):
        return value
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}: {value!r}") from exc


def _compact(value: date) -> str:
    return value.strftime("%Y%m%d")


def _records(payload: dict[str, Any]) -> list[dict[str, Any]]:
    fields = [str(field) for field in payload.get("fields") or []]
    rows = payload.get("items") or []
    return [
        {field: row[index] if index < len(row) else None for index, field in enumerate(fields)}
        for row in rows
    ]


def _date_values(records: list[dict[str, Any]], fields: tuple[str, ...]) -> list[str]:
    values: list[str] = []
    for record in records:
        for field in fields:
            value = record.get(field)
            if value not in (None, ""):
                raw = str(value).strip().replace("/", "-")
                if len(raw) == 8 and raw.isdigit():
                    raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
                values.append(raw[:10])
    return sorted(values)


def _parse_optional_date(value: Any, *, field_name: str) -> date | None:
    if value in (None, ""):
        return None
    return _parse_date(value, field_name=field_name)


def _normalize_target_dates(target_dates: list[str | date]) -> list[date]:
    return sorted(
        {
            _parse_date(value, field_name="target_date")
            for value in target_dates or []
        }
    )


def _normalize_state_name(value: Any) -> str:
    """Compare names while ignoring common ST risk prefixes."""

    name = str(value or "").strip().upper()
    for prefix in ("S*ST", "*ST", "SST", "ST"):
        if name.startswith(prefix):
            return name[len(prefix) :].strip()
    return name


def reconstruct_name_intervals(
    events: list[dict[str, Any]],
    *,
    start_date: str | date,
    end_date: str | date,
) -> dict[str, Any]:
    # A missing interval remains unknown; no current name is carried backwards.
    start = _parse_date(start_date, field_name="start_date")
    end = _parse_date(end_date, field_name="end_date")
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")

    normalized: list[dict[str, Any]] = []
    invalid_events: list[dict[str, Any]] = []
    for index, event in enumerate(events or []):
        if not isinstance(event, dict):
            invalid_events.append({"event_index": index, "reason": "event must be an object"})
            continue
        name = str(event.get("name") or event.get("canonical_name") or "").strip()
        raw_start = event.get("start_date") or event.get("date")
        try:
            event_start = _parse_date(raw_start, field_name="event.start_date")
            event_end = _parse_optional_date(
                event.get("end_date"), field_name="event.end_date"
            )
        except ValueError as exc:
            invalid_events.append({"event_index": index, "reason": str(exc)})
            continue
        if not name:
            invalid_events.append({"event_index": index, "reason": "name is required"})
            continue
        if event_end and event_end < event_start:
            invalid_events.append(
                {"event_index": index, "reason": "end_date is earlier than start_date"}
            )
            continue
        normalized.append(
            {
                "event_index": index,
                "canonical_name": name,
                "start_date": event_start,
                "end_date": event_end,
            }
        )

    normalized.sort(key=lambda row: (row["start_date"], row["event_index"]))
    intervals: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for index, row in enumerate(normalized):
        next_start = (
            normalized[index + 1]["start_date"]
            if index + 1 < len(normalized)
            else None
        )
        effective_end = row["end_date"]
        if effective_end is None:
            effective_end = next_start - timedelta(days=1) if next_start else end
        elif next_start and next_start <= effective_end:
            conflicts.append(
                {
                    "type": "overlapping_name_intervals",
                    "event_indexes": [
                        row["event_index"],
                        normalized[index + 1]["event_index"],
                    ],
                }
            )
        clipped_start = max(start, row["start_date"])
        clipped_end = min(end, effective_end)
        if clipped_start <= clipped_end:
            intervals.append(
                {
                    "event_index": row["event_index"],
                    "canonical_name": row["canonical_name"],
                    "start_date": clipped_start.isoformat(),
                    "end_date": clipped_end.isoformat(),
                    "open_ended": row["end_date"] is None and next_start is None,
                }
            )

    for left_index, left in enumerate(intervals):
        for right in intervals[left_index + 1 :]:
            if left["canonical_name"] == right["canonical_name"]:
                continue
            if (
                left["start_date"] <= right["end_date"]
                and right["start_date"] <= left["end_date"]
            ):
                conflicts.append(
                    {
                        "type": "overlapping_name_intervals",
                        "event_indexes": [left["event_index"], right["event_index"]],
                    }
                )

    return {
        "intervals": intervals,
        "invalid_events": invalid_events,
        "conflicts": conflicts,
        "status": (
            "empty"
            if not intervals
            else ("partial" if invalid_events or conflicts else "reconstructed")
        ),
        "coverage_status": "event_intervals" if intervals else "empty",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }


def materialize_name_history(
    events: list[dict[str, Any]],
    target_dates: list[str | date],
) -> dict[str, Any]:
    # The caller supplies trading dates; this function does not query a calendar.
    dates = _normalize_target_dates(target_dates)
    if not dates:
        return {
            "states": {},
            "intervals": [],
            "invalid_events": [],
            "conflicts": [],
        }
    report = reconstruct_name_intervals(
        events,
        start_date=dates[0],
        end_date=dates[-1],
    )
    states: dict[str, dict[str, Any]] = {}
    for observed in dates:
        key = observed.isoformat()
        active = [
            interval
            for interval in report["intervals"]
            if interval["start_date"] <= key <= interval["end_date"]
        ]
        if not active:
            states[key] = {
                "canonical_name": None,
                "status": "unknown",
                "quality_status": "unknown",
                "source_event_indexes": [],
            }
        elif len({interval["canonical_name"] for interval in active}) > 1:
            states[key] = {
                "canonical_name": None,
                "status": "conflict",
                "quality_status": "partial",
                "source_event_indexes": [interval["event_index"] for interval in active],
            }
        else:
            states[key] = {
                "canonical_name": active[0]["canonical_name"],
                "status": "known",
                "quality_status": "reconstructed",
                "source_event_indexes": [active[0]["event_index"]],
            }
    return {**report, "states": states}


def _normalize_suspend_type(value: Any) -> str | None:
    raw = str(value or "").strip().upper()
    if raw in {"S", "SUSPEND", "SUSPENDED"}:
        return "S"
    if raw in {"R", "RESUME", "RESUMED"}:
        return "R"
    return None


def reconstruct_suspension_intervals(
    events: list[dict[str, Any]],
    *,
    start_date: str | date,
    end_date: str | date,
) -> dict[str, Any]:
    # S is inclusive; R makes the resumption date non-suspended.
    start = _parse_date(start_date, field_name="start_date")
    end = _parse_date(end_date, field_name="end_date")
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")

    normalized: list[dict[str, Any]] = []
    invalid_events: list[dict[str, Any]] = []
    for index, event in enumerate(events or []):
        if not isinstance(event, dict):
            invalid_events.append({"event_index": index, "reason": "event must be an object"})
            continue
        raw_date = event.get("trade_date") or event.get("date")
        event_type = _normalize_suspend_type(
            event.get("suspend_type") or event.get("type")
        )
        try:
            event_date = _parse_date(raw_date, field_name="event.trade_date")
        except ValueError as exc:
            invalid_events.append({"event_index": index, "reason": str(exc)})
            continue
        if event_type is None:
            invalid_events.append(
                {"event_index": index, "reason": "suspend_type must be S or R"}
            )
            continue
        normalized.append(
            {
                "event_index": index,
                "trade_date": event_date,
                "suspend_type": event_type,
                "suspend_timing": str(event.get("suspend_timing") or "").strip() or None,
            }
        )

    normalized.sort(key=lambda row: (row["trade_date"], row["event_index"]))
    intervals: list[dict[str, Any]] = []
    transitions: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    active: dict[str, Any] | None = None
    for row in normalized:
        event_date = row["trade_date"]
        if event_date > end:
            continue
        if row["suspend_type"] == "S":
            transitions.append(
                {
                    "trade_date": event_date.isoformat(),
                    "is_suspended": True,
                    "suspend_timing": row["suspend_timing"],
                    "event_index": row["event_index"],
                }
            )
            # suspend_d is a daily table: repeated S rows extend the same
            # suspension interval and are not independent conflicts.
            if active is None:
                active = row
            continue
        transitions.append(
            {
                "trade_date": event_date.isoformat(),
                "is_suspended": False,
                "suspend_timing": row["suspend_timing"],
                "event_index": row["event_index"],
            }
        )
        if active is None:
            conflicts.append(
                {"type": "unmatched_resume", "event_indexes": [row["event_index"]]}
            )
            continue
        interval_end = event_date - timedelta(days=1)
        clipped_start = max(start, active["trade_date"])
        clipped_end = min(end, interval_end)
        if clipped_start <= clipped_end:
            intervals.append(
                {
                    "start_date": clipped_start.isoformat(),
                    "end_date": clipped_end.isoformat(),
                    "event_index": active["event_index"],
                    "resume_event_index": row["event_index"],
                    "suspend_timing": active["suspend_timing"],
                    "open_ended": False,
                }
            )
        active = None

    if active is not None:
        clipped_start = max(start, active["trade_date"])
        if clipped_start <= end:
            intervals.append(
                {
                    "start_date": clipped_start.isoformat(),
                    "end_date": end.isoformat(),
                    "event_index": active["event_index"],
                    "resume_event_index": None,
                    "suspend_timing": active["suspend_timing"],
                    "open_ended": True,
                }
            )

    transitions.sort(key=lambda row: (row["trade_date"], row["event_index"]))
    transition_values: dict[str, set[bool]] = {}
    for transition in transitions:
        transition_values.setdefault(transition["trade_date"], set()).add(
            bool(transition["is_suspended"])
        )
    conflict_dates = {
        observed_date
        for observed_date, values in transition_values.items()
        if len(values) > 1
    }
    if conflict_dates:
        conflicts.append(
            {
                "type": "same_day_conflicting_transitions",
                "dates": sorted(conflict_dates),
            }
        )
    return {
        "intervals": intervals,
        "transitions": transitions,
        "invalid_events": invalid_events,
        "conflicts": conflicts,
        "conflict_dates": sorted(conflict_dates),
        "status": (
            "empty"
            if not transitions
            else ("partial" if invalid_events or conflicts else "reconstructed")
        ),
        "coverage_status": "event_transitions" if transitions else "empty",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }


def materialize_suspension_history(
    events: list[dict[str, Any]],
    target_dates: list[str | date],
) -> dict[str, Any]:
    # No event before a target date means that target remains unknown.
    dates = _normalize_target_dates(target_dates)
    if not dates:
        return {
            "states": {},
            "intervals": [],
            "transitions": [],
            "invalid_events": [],
            "conflicts": [],
        }
    report = reconstruct_suspension_intervals(
        events,
        start_date=dates[0],
        end_date=dates[-1],
    )
    states: dict[str, dict[str, Any]] = {}
    for observed in dates:
        key = observed.isoformat()
        if key in report["conflict_dates"]:
            states[key] = {
                "is_suspended": None,
                "event_is_suspended": None,
                "status": "conflict",
                "quality_status": "partial",
                "source_event_indexes": [
                    item["event_index"]
                    for item in report["transitions"]
                    if item["trade_date"] == key
                ],
            }
            continue
        prior = [
            item for item in report["transitions"] if item["trade_date"] <= key
        ]
        if not prior:
            states[key] = {
                "is_suspended": None,
                "event_is_suspended": None,
                "status": "unknown",
                "quality_status": "unknown",
                "source_event_indexes": [],
            }
            continue
        latest = prior[-1]
        states[key] = {
            "is_suspended": None,
            "event_is_suspended": latest["is_suspended"],
            "status": "event_indicated",
            "quality_status": "partial",
            "suspend_timing": latest.get("suspend_timing"),
            "source_event_indexes": [latest["event_index"]],
        }
    return {**report, "states": states}
def resolve_suspension_history_against_daily(
    report: dict[str, Any],
    daily_dates: list[str | date],
) -> dict[str, Any]:
    # Event rows are evidence. A final state needs an independent daily check.
    raw_states = report.get("states") or {}
    target_dates = _normalize_target_dates(
        [str(key) for key in raw_states.keys()]
    )
    quote_dates = {
        observed.isoformat()
        for observed in _normalize_target_dates(daily_dates)
    }
    intervals = report.get("intervals") or []
    resolved_states: dict[str, dict[str, Any]] = {}
    blocking_reasons: set[str] = set()

    for observed in target_dates:
        key = observed.isoformat()
        raw = raw_states.get(key) or {}
        event_state = raw.get("event_is_suspended")
        has_daily_quote = key in quote_dates
        has_open_interval = any(
            bool(interval.get("open_ended"))
            and str(interval.get("start_date") or "") <= key <= str(interval.get("end_date") or "")
            for interval in intervals
        )
        base = {
            "event_is_suspended": event_state,
            "is_suspended": None,
            "suspend_timing": raw.get("suspend_timing"),
            "source_event_indexes": list(raw.get("source_event_indexes") or []),
            "daily_quote_present": has_daily_quote,
        }

        if raw.get("status") == "conflict":
            base.update(
                {
                    "status": "conflict",
                    "quality_status": "partial",
                    "resolution_method": "event_conflict",
                    "reason_code": "event_conflict",
                }
            )
            blocking_reasons.add("suspension_event_conflict")
        elif event_state is True and has_daily_quote:
            base.update(
                {
                    "status": "conflict",
                    "quality_status": "partial",
                    "resolution_method": "event_plus_daily_cross_check",
                    "reason_code": "event_suspension_but_daily_quote",
                }
            )
            blocking_reasons.add("suspension_daily_reference_conflict")
        elif event_state is True and has_open_interval:
            base.update(
                {
                    "status": "unknown",
                    "quality_status": "partial",
                    "resolution_method": "event_only_open_interval",
                    "reason_code": "suspension_end_unproven",
                }
            )
            blocking_reasons.add("suspension_open_interval_unresolved")
        elif event_state is True:
            base.update(
                {
                    "is_suspended": True,
                    "status": "known",
                    "quality_status": "partial",
                    "resolution_method": "paired_event_without_daily_quote",
                    "reason_code": "event_pair_consistent_with_daily_gap",
                }
            )
        elif event_state is False and has_daily_quote:
            base.update(
                {
                    "is_suspended": False,
                    "status": "known",
                    "quality_status": "partial",
                    "resolution_method": "resume_event_plus_daily_quote",
                    "reason_code": "resumed_with_daily_quote",
                }
            )
        elif event_state is False:
            base.update(
                {
                    "status": "unknown",
                    "quality_status": "partial",
                    "resolution_method": "resume_event_without_daily_quote",
                    "reason_code": "resume_without_daily_quote",
                }
            )
            blocking_reasons.add("resume_without_daily_quote")
        elif has_daily_quote:
            base.update(
                {
                    "is_suspended": False,
                    "status": "known",
                    "quality_status": "partial",
                    "resolution_method": "daily_quote_without_event",
                    "reason_code": "daily_quote_evidence",
                }
            )
        else:
            base.update(
                {
                    "status": "unknown",
                    "quality_status": "unknown",
                    "resolution_method": "no_suspension_evidence",
                    "reason_code": "no_evidence",
                }
            )
        resolved_states[key] = base

    return {
        "states": resolved_states,
        "daily_quote_count": len(quote_dates),
        "target_date_count": len(target_dates),
        "status": "partial" if blocking_reasons else "resolved",
        "quality_status": "partial" if blocking_reasons else "unknown",
        "blocking_reasons": sorted(blocking_reasons),
        "writes_business_history": False,
    }

def materialize_st_history(
    events: list[dict[str, Any]],
    target_dates: list[str | date],
    *,
    source_status: str = "passed",
    available_from: str | date = "2016-01-01",
) -> dict[str, Any]:
    """Materialize daily ST-list membership without inferring pre-source history."""
    dates = _normalize_target_dates(target_dates)
    source_start = _parse_date(available_from, field_name="available_from")
    normalized: list[dict[str, Any]] = []
    invalid_events: list[dict[str, Any]] = []
    rows_by_date: dict[str, list[dict[str, Any]]] = {}

    for index, event in enumerate(events or []):
        if not isinstance(event, dict):
            invalid_events.append({"event_index": index, "reason": "event must be an object"})
            continue
        try:
            trade_date = _parse_date(
                event.get("trade_date") or event.get("date"),
                field_name="event.trade_date",
            )
        except ValueError as exc:
            invalid_events.append({"event_index": index, "reason": str(exc)})
            continue
        normalized_code = str(event.get("ts_code") or event.get("stock_code") or "").strip().upper()
        if not normalized_code:
            invalid_events.append({"event_index": index, "reason": "ts_code is required"})
            continue
        row = {
            "event_index": index,
            "ts_code": normalized_code,
            "trade_date": trade_date.isoformat(),
            "name": str(event.get("name") or "").strip() or None,
            "type": str(event.get("type") or "").strip() or None,
            "type_name": str(event.get("type_name") or "").strip() or None,
        }
        normalized.append(row)
        rows_by_date.setdefault(row["trade_date"], []).append(row)

    states: dict[str, dict[str, Any]] = {}
    blocking_reasons: set[str] = set()
    if source_status != "passed":
        blocking_reasons.add(f"st_history_source_{source_status}")

    for observed in dates:
        key = observed.isoformat()
        base = {
            "is_st": None,
            "status": "unknown",
            "quality_status": "unknown",
            "source_event_indexes": [],
            "source_row_count": 0,
            "canonical_name": None,
            "st_type": None,
            "st_type_name": None,
            "reason_code": "no_evidence",
        }
        if observed < source_start:
            base.update(
                {
                    "quality_status": "unknown",
                    "reason_code": "source_history_unavailable",
                }
            )
            blocking_reasons.add("st_history_source_history_unavailable")
        elif source_status != "passed":
            base.update(
                {
                    "quality_status": "partial",
                    "reason_code": f"source_{source_status}",
                }
            )
        else:
            rows = rows_by_date.get(key) or []
            base.update(
                {
                    "is_st": bool(rows),
                    "status": "known",
                    "quality_status": "partial",
                    "source_event_indexes": [row["event_index"] for row in rows],
                    "source_row_count": len(rows),
                    "canonical_name": rows[0].get("name") if rows else None,
                    "st_type": rows[0].get("type") if rows else None,
                    "st_type_name": rows[0].get("type_name") if rows else None,
                    "reason_code": "daily_membership_present" if rows else "daily_membership_absent",
                }
            )
        states[key] = base

    if invalid_events:
        blocking_reasons.add("st_history_invalid_events")
    return {
        "states": states,
        "events": normalized,
        "invalid_events": invalid_events,
        "conflicts": [],
        "available_from": source_start.isoformat(),
        "coverage_status": "daily_membership" if source_status == "passed" else "unavailable",
        "status": "partial" if blocking_reasons else ("resolved" if dates else "empty"),
        "quality_status": "partial" if blocking_reasons else ("partial" if dates else "unknown"),
        "blocking_reasons": sorted(blocking_reasons),
        "writes_business_history": False,
    }

def _classify_source_error(exc: BaseException) -> str:
    message = str(exc or "")
    lowered = message.lower()
    permission_tokens = (
        "permission",
        "no access",
        "not authorized",
        "\u6743\u9650",
        "\u6ca1\u6709\u63a5\u53e3",
        "\u8bbf\u95ee\u6743\u9650",
    )
    if any(token in lowered or token in message for token in permission_tokens):
        return "permission_denied"
    return exc.__class__.__name__
def get_history_state_source_capabilities() -> dict[str, Any]:
    """Return the static source contract without making network calls."""
    sources = [asdict(spec) for spec in HISTORY_STATE_SOURCE_SPECS]
    return {
        "required_facets": list(_REQUIRED_FACETS),
        "sources": sources,
        "strict_gate": {
            "requires_all_facets": True,
            "requires_historical_date_coverage": True,
            "requires_sample_comparison": True,
            "allows_inferred_st": False,
        },
        "strict_ready": False,
        "blocking_reasons": [
            "name_history_requires_interval_reconstruction",
            "suspension_history_requires_interval_reconstruction",
            "st_history_source_window_limited",
        ],
    }


def _request_for(
    spec: HistoryStateSourceSpec,
    *,
    stock_code: str,
    start_date: date,
    end_date: date,
) -> tuple[dict[str, Any], str]:
    if spec.endpoint == "stock_basic":
        return {"exchange": "", "list_status": "L"}, ",".join(spec.required_fields)
    if spec.endpoint == "stock_st":
        # stock_st is a daily membership list. The proxy accepts the
        # trade_date filter, but does not support combining ts_code with a
        # historical date range. Filter the requested stock locally instead.
        return {"trade_date": _compact(end_date)}, ",".join(spec.required_fields)
    if spec.endpoint in {"namechange", "suspend_d"}:
        return (
            {
                "ts_code": stock_code,
                "start_date": _compact(start_date),
                "end_date": _compact(end_date),
            },
            ",".join(spec.required_fields),
        )
    raise ValueError(f"Unsupported history state endpoint: {spec.endpoint}")


def _audit_one(
    spec: HistoryStateSourceSpec,
    *,
    stock_code: str,
    start_date: date,
    end_date: date,
    requester: Requester,
) -> dict[str, Any]:
    base = {
        "source_id": spec.source_id,
        "facet": spec.facet,
        "endpoint": spec.endpoint,
        "mode": spec.mode,
        "strict_capable": False,
        "required_fields": list(spec.required_fields),
        "observed_fields": [],
        "missing_fields": list(spec.required_fields),
        "sample_count": 0,
        "earliest_date": None,
        "latest_date": None,
        "coverage_status": "not_checked",
        "status": "missing",
        "error_type": None,
        "error_message": None,
        "notes": spec.notes,
        "available_from": spec.available_from,
        "requested_start_date": start_date.isoformat(),
        "requested_end_date": end_date.isoformat(),
        "effective_start_date": start_date.isoformat(),
    }
    if spec.endpoint is None:
        base["error_type"] = "source_missing"
        base["error_message"] = "No authoritative source is configured for this facet."
        return base
    effective_start = start_date
    partial_source_window = False
    if spec.available_from:
        available_from = _parse_date(spec.available_from, field_name="available_from")
        if end_date < available_from:
            base["status"] = "degraded"
            base["coverage_status"] = "outside_source_history"
            base["error_type"] = "source_history_unavailable"
            base["error_message"] = (
                f"Source history starts at {spec.available_from}; requested window ends "
                f"at {end_date.isoformat()}."
            )
            return base
        if start_date < available_from:
            effective_start = available_from
            partial_source_window = True
            base["effective_start_date"] = effective_start.isoformat()

    try:
        params, fields = _request_for(
            spec,
            stock_code=stock_code,
            start_date=effective_start,
            end_date=end_date,
        )
        payload = requester(spec.endpoint, params, fields)
        observed = [str(field) for field in payload.get("fields") or []]
        records = _records(payload)
        missing = [field for field in spec.required_fields if field not in observed]
        dates = _date_values(records, ("start_date", "end_date", "trade_date", "list_date"))
        base.update(
            {
                "observed_fields": observed,
                "missing_fields": missing,
                "sample_count": len(records),
                "earliest_date": dates[0] if dates else None,
                "latest_date": dates[-1] if dates else None,
                "coverage_status": "sampled" if records else "empty_sample",
            }
        )
        if missing:
            base["status"] = "degraded"
            base["error_type"] = "schema_missing_fields"
            base["error_message"] = "Required fields are missing from the response."
        elif partial_source_window:
            base["status"] = "degraded"
            base["coverage_status"] = "partial_source_window"
            base["error_type"] = "source_history_partial"
            base["error_message"] = (
                f"Source history starts at {spec.available_from}; the requested window "
                f"starts at {start_date.isoformat()}."
            )
        elif not records:
            base["status"] = "passed"
            base["error_type"] = "empty_sample"
            base["error_message"] = "The source schema responded, but this sample window has no events."
        else:
            base["status"] = "passed"
            base["strict_capable"] = spec.strict_capable
    except Exception as exc:
        base["status"] = "failed"
        base["error_type"] = _classify_source_error(exc)
        base["error_message"] = str(exc)[:500]
    return base


def build_history_state_sample_report(
    *,
    stock_code: str = "000001.SZ",
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    target_dates: list[str | date] | None = None,
    requester: Requester | None = None,
) -> dict[str, Any]:
    # Fetch event samples and materialize a non-persistent audit report.
    finish = _parse_date(end_date, field_name="end_date") if end_date else date.today()
    begin = (
        _parse_date(start_date, field_name="start_date")
        if start_date
        else finish - timedelta(days=365)
    )
    if begin > finish:
        raise ValueError("start_date must be earlier than or equal to end_date")
    dates = _normalize_target_dates(target_dates or [])
    request = requester or _post_tushare

    source_events: dict[str, dict[str, Any]] = {}
    name_events: list[dict[str, Any]] = []
    suspension_events: list[dict[str, Any]] = []
    st_events: list[dict[str, Any]] = []
    st_source_status = "missing"
    source_errors: list[dict[str, str]] = []
    for endpoint, event_key in (
        ("namechange", "name_history"),
        ("suspend_d", "suspension_history"),
        ("stock_st", "st_history"),
    ):
        spec = next(item for item in HISTORY_STATE_SOURCE_SPECS if item.endpoint == endpoint)
        request_start = begin
        if spec.available_from:
            source_start = _parse_date(spec.available_from, field_name="available_from")
            if finish < source_start:
                source_events[endpoint] = {
                    "fields": [],
                    "sample_count": 0,
                    "records": [],
                    "status": "degraded",
                    "coverage_status": "outside_source_history",
                    "error_type": "source_history_unavailable",
                    "error_message": f"Source history starts at {spec.available_from}.",
                    "available_from": spec.available_from,
                }
                st_source_status = "degraded" if endpoint == "stock_st" else st_source_status
                source_errors.append(
                    {
                        "facet": event_key,
                        "error_type": "source_history_unavailable",
                        "error_message": f"Source history starts at {spec.available_from}.",
                    }
                )
                continue
            request_start = max(begin, source_start)
        params, fields = _request_for(
            spec,
            stock_code=stock_code,
            start_date=request_start,
            end_date=finish,
        )
        if endpoint == "stock_st" and dates:
            # Fetch one daily ST list per requested date. The endpoint returns
            # the whole list for a date, so only retain the requested stock.
            try:
                normalized_stock_code = str(stock_code).strip().upper()
                daily_records: list[dict[str, Any]] = []
                observed_fields: set[str] = set()
                raw_sample_count = 0
                for target_date in dates:
                    payload = request(
                        endpoint,
                        {"trade_date": _compact(target_date)},
                        fields,
                    )
                    observed_fields.update(
                        str(field) for field in payload.get("fields") or []
                    )
                    batch = _records(payload)
                    raw_sample_count += len(batch)
                    for record in batch:
                        record_code = str(record.get("ts_code") or "").strip().upper()
                        record_date = str(record.get("trade_date") or "").strip()
                        if record_code != normalized_stock_code:
                            continue
                        if record_date and record_date != _compact(target_date):
                            continue
                        daily_records.append(record)
                source_events[endpoint] = {
                    "fields": sorted(observed_fields),
                    "sample_count": len(daily_records),
                    "raw_sample_count": raw_sample_count,
                    "records": daily_records,
                    "status": "passed",
                    "requested_dates": [item.isoformat() for item in dates],
                    "available_from": spec.available_from,
                }
                st_events = daily_records
                st_source_status = "passed"
            except Exception as exc:
                error_type = _classify_source_error(exc)
                source_events[endpoint] = {
                    "fields": [],
                    "sample_count": 0,
                    "raw_sample_count": 0,
                    "records": [],
                    "status": "failed",
                    "error_type": error_type,
                    "error_message": str(exc)[:500],
                    "requested_dates": [item.isoformat() for item in dates],
                    "available_from": spec.available_from,
                }
                st_source_status = "failed"
                source_errors.append(
                    {
                        "facet": event_key,
                        "error_type": error_type,
                        "error_message": str(exc)[:500],
                    }
                )
            continue
        try:
            payload = request(endpoint, params, fields)
            records = _records(payload)
            source_events[endpoint] = {
                "fields": [str(field) for field in payload.get("fields") or []],
                "sample_count": len(records),
                "records": records,
                "status": "passed",
                "requested_start_date": request_start.isoformat(),
                "requested_end_date": finish.isoformat(),
                "available_from": spec.available_from,
            }
            if endpoint == "namechange":
                name_events = records
            elif endpoint == "suspend_d":
                suspension_events = records
            else:
                st_events = records
                st_source_status = "passed"
        except Exception as exc:
            error_type = _classify_source_error(exc)
            source_events[endpoint] = {
                "fields": [],
                "sample_count": 0,
                "records": [],
                "status": "failed",
                "error_type": error_type,
                "error_message": str(exc)[:500],
                "requested_start_date": request_start.isoformat(),
                "requested_end_date": finish.isoformat(),
                "available_from": spec.available_from,
            }
            if endpoint == "stock_st":
                st_source_status = "failed"
            source_errors.append(
                {
                    "facet": event_key,
                    "error_type": error_type,
                    "error_message": str(exc)[:500],
                }
            )

    name_report = (
        materialize_name_history(name_events, dates)
        if dates
        else reconstruct_name_intervals(
            name_events,
            start_date=begin,
            end_date=finish,
        )
    )
    suspension_report = (
        materialize_suspension_history(suspension_events, dates)
        if dates
        else reconstruct_suspension_intervals(
            suspension_events,
            start_date=begin,
            end_date=finish,
        )
    )
    st_report = materialize_st_history(
        st_events,
        dates,
        source_status=st_source_status,
    )

    resolved_suspension_report: dict[str, Any] | None = None
    comparison: dict[str, Any] = {
        "status": "pending_external_reference",
        "reference_sources": [],
        "checks": {
            "suspension_vs_daily": "not_checked",
            "name_history_independent": "pending",
            "st_history_authoritative": "pending",
        },
        "metrics": {},
        "required_checks": [
            "Compare reconstructed suspension state with an independent daily availability source.",
            "Compare at least one historical name sample with an independent dated record.",
            "Resolve authoritative historical ST source before strict verification.",
        ],
    }
    st_source = source_events.get("stock_st") or {}
    if st_source.get("status") == "passed" and not (
        "st_history_source_history_unavailable" in st_report.get("blocking_reasons", [])
    ):
        comparison["checks"]["st_history_authoritative"] = "passed"
    elif st_source.get("status") == "degraded":
        comparison["checks"]["st_history_authoritative"] = "outside_source_history"
    elif st_source.get("status") == "failed":
        comparison["checks"]["st_history_authoritative"] = "failed"

    if dates and name_events and st_events:
        name_states = name_report.get("states") or {}
        st_names_by_date: dict[str, list[str]] = {}
        for event in st_events:
            event_date = str(event.get("trade_date") or event.get("date") or "").strip()
            event_name = str(event.get("name") or "").strip()
            if event_date and event_name:
                try:
                    event_key = _parse_date(
                        event_date,
                        field_name="event.trade_date",
                    ).isoformat()
                except ValueError:
                    event_key = event_date[:10]
                st_names_by_date.setdefault(event_key, []).append(event_name)
        matched_dates: list[str] = []
        mismatched_dates: list[str] = []
        for observed in dates:
            key = observed.isoformat()
            canonical_name = (name_states.get(key) or {}).get("canonical_name")
            candidates = st_names_by_date.get(key) or []
            if not canonical_name or not candidates:
                continue
            if any(
                _normalize_state_name(canonical_name) == _normalize_state_name(candidate)
                for candidate in candidates
            ):
                matched_dates.append(key)
            else:
                mismatched_dates.append(key)
        if mismatched_dates:
            comparison["checks"]["name_history_independent"] = "partial"
        elif matched_dates:
            comparison["checks"]["name_history_independent"] = "passed"
        comparison["metrics"].update(
            {
                "name_history_match_dates": matched_dates,
                "name_history_mismatch_dates": mismatched_dates,
            }
        )

    if dates:
        daily_params = {
            "ts_code": stock_code,
            "start_date": _compact(begin),
            "end_date": _compact(finish),
        }
        try:
            daily_payload = request("daily", daily_params, "ts_code,trade_date")
            daily_records = _records(daily_payload)
            daily_dates = set(_date_values(daily_records, ("trade_date", "date")))
            resolved_suspension_report = resolve_suspension_history_against_daily(
                suspension_report,
                sorted(daily_dates),
            )
            source_events["daily_reference"] = {
                "fields": [str(field) for field in daily_payload.get("fields") or []],
                "sample_count": len(daily_records),
                "earliest_date": min(daily_dates) if daily_dates else None,
                "latest_date": max(daily_dates) if daily_dates else None,
                "status": "passed",
            }
            suspension_states = suspension_report.get("states") or {}
            contradictory_quote_dates: list[str] = []
            unexplained_missing_dates: list[str] = []
            corroborated_unknown_count = 0
            for observed in dates:
                key = observed.isoformat()
                state = suspension_states.get(key) or {}
                has_daily_quote = key in daily_dates
                if state.get("event_is_suspended") is True and has_daily_quote:
                    contradictory_quote_dates.append(key)
                elif state.get("event_is_suspended") is False and not has_daily_quote:
                    unexplained_missing_dates.append(key)
                elif state.get("event_is_suspended") is None and has_daily_quote:
                    corroborated_unknown_count += 1
            comparison["reference_sources"] = ["tushare/daily"]
            comparison["checks"]["suspension_vs_daily"] = (
                "passed"
                if not contradictory_quote_dates and not unexplained_missing_dates
                else "partial"
            )
            comparison["metrics"].update({
                "daily_quote_count": len(daily_dates),
                "target_date_count": len(dates),
                "contradictory_quote_count": len(contradictory_quote_dates),
                "unexplained_missing_count": len(unexplained_missing_dates),
                "corroborated_unknown_count": corroborated_unknown_count,
                "contradictory_quote_dates": contradictory_quote_dates[:20],
                "unexplained_missing_dates": unexplained_missing_dates[:20],
            })
            comparison["status"] = (
                "passed"
                if all(
                    comparison["checks"].get(check) == "passed"
                    for check in (
                        "suspension_vs_daily",
                        "name_history_independent",
                        "st_history_authoritative",
                    )
                )
                else (
                    "partial"
                    if comparison["checks"]["suspension_vs_daily"] == "passed"
                    else "partial_conflict"
                )
            )
        except Exception as exc:
            source_events["daily_reference"] = {
                "fields": [],
                "sample_count": 0,
                "status": "failed",
                "error_type": exc.__class__.__name__,
                "error_message": str(exc)[:500],
            }
            comparison["checks"]["suspension_vs_daily"] = "failed"
            comparison["error_type"] = exc.__class__.__name__
            comparison["error_message"] = str(exc)[:500]
            source_errors.append(
                {
                    "facet": "daily_reference",
                    "error_type": exc.__class__.__name__,
                    "error_message": str(exc)[:500],
                }
            )

    def state_counts(report: dict[str, Any], state_key: str) -> dict[str, int]:
        states = report.get("states") or {}
        counts = {"known": 0, "unknown": 0, "conflict": 0}
        for state in states.values():
            status = str(state.get("status") or "unknown")
            if status not in counts:
                status = "unknown"
            counts[status] += 1
        if state_key == "is_suspended":
            counts["suspended"] = sum(
                1 for state in states.values() if state.get(state_key) is True
            )
        if state_key == "is_st":
            counts["st"] = sum(
                1 for state in states.values() if state.get(state_key) is True
            )
        return counts

    blocking_reasons = [
        *[f"{item['facet']}_{item['error_type']}" for item in source_errors],
    ]
    if comparison["status"] != "passed":
        blocking_reasons.insert(0, "external_reference_comparison_pending")
    else:
        blocking_reasons.insert(0, "bounded_sample_not_production")
    if comparison["checks"]["suspension_vs_daily"] == "partial":
        blocking_reasons.append("suspension_daily_reference_conflict")
    elif comparison["checks"]["suspension_vs_daily"] == "failed":
        blocking_reasons.append("suspension_daily_reference_failed")
    if resolved_suspension_report:
        blocking_reasons.extend(resolved_suspension_report.get("blocking_reasons") or [])
    blocking_reasons.extend(st_report.get("blocking_reasons") or [])
    blocking_reasons = list(dict.fromkeys(blocking_reasons))

    event_states = (suspension_report.get("states") or {}).values()
    event_state_counts = {
        "suspended_indicated": sum(
            1 for state in event_states if state.get("event_is_suspended") is True
        ),
        "resumed_indicated": sum(
            1 for state in event_states if state.get("event_is_suspended") is False
        ),
        "unknown": sum(
            1 for state in event_states if state.get("event_is_suspended") is None
        ),
    }

    return {
        "stock_code": stock_code,
        "start_date": begin.isoformat(),
        "end_date": finish.isoformat(),
        "target_date_count": len(dates),
        "target_dates_supplied": bool(dates),
        "source_events": source_events,
        "name_history": name_report,
        "suspension_history": suspension_report,
        "suspension_history_resolved": resolved_suspension_report,
        "state_counts": {
            "name_history": state_counts(name_report, "canonical_name"),
            "suspension_event_history": event_state_counts,
            "suspension_history": state_counts(
                resolved_suspension_report or {"states": {}},
                "is_suspended",
            ),
            "st_history": state_counts(st_report, "is_st"),
        },
        "st_history": st_report,
        "comparison": comparison,
        "strict_ready": False,
        "blocking_reasons": blocking_reasons,
        "writes_business_history": False,
    }
def audit_history_state_sources(
    *,
    stock_code: str = "000001.SZ",
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    requester: Requester | None = None,
) -> dict[str, Any]:
    end = _parse_date(end_date, field_name="end_date") if end_date else date.today()
    start = (
        _parse_date(start_date, field_name="start_date")
        if start_date
        else end - timedelta(days=365)
    )
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    request = requester or _post_tushare
    results = [
        _audit_one(
            spec,
            stock_code=stock_code,
            start_date=start,
            end_date=end,
            requester=request,
        )
        for spec in HISTORY_STATE_SOURCE_SPECS
    ]
    blocking: list[str] = []
    for result in results:
        if result["status"] != "passed":
            blocking.append(
                f"{result['facet']}_{result.get('error_type') or result['status']}"
            )
        if result["coverage_status"] == "empty_sample":
            blocking.append(f"{result['facet']}_sample_empty")
        if result["status"] == "passed" and not result["strict_capable"]:
            blocking.append(f"{result['facet']}_requires_reconstruction")
    strict_ready = not blocking and {
        result["facet"] for result in results
    } == set(_REQUIRED_FACETS)
    return {
        "stock_code": stock_code,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "facet_status": {result["facet"]: result for result in results},
        "strict_ready": strict_ready,
        "blocking_reasons": blocking,
        "sample_comparison_required": True,
        "writes_business_history": False,
    }
