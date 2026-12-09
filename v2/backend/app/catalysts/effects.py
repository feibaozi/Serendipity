from __future__ import annotations

from copy import deepcopy
from datetime import date
from math import pow
from typing import Any


FORMAL_CATALYST_ORIGIN = "confirmed_evidence_relation_v1"
CATALYST_EFFECT_VERSION = "catalyst_effect_v1"


EFFECT_PROFILES: dict[str, dict[str, Any]] = {
    "policy": {
        "profile_id": "policy_state_v1",
        "effect_kind": "state",
        "half_life_days": 60,
        "max_age_days": 180,
    },
    "technology": {
        "profile_id": "technology_state_v1",
        "effect_kind": "state",
        "half_life_days": 45,
        "max_age_days": 150,
    },
    "supply_disruption": {
        "profile_id": "supply_disruption_state_v1",
        "effect_kind": "state",
        "half_life_days": 30,
        "max_age_days": 90,
    },
    "order": {
        "profile_id": "order_pulse_v1",
        "effect_kind": "pulse",
        "half_life_days": 14,
        "max_age_days": 45,
    },
    "earnings": {
        "profile_id": "earnings_pulse_v1",
        "effect_kind": "pulse",
        "half_life_days": 21,
        "max_age_days": 60,
    },
    "price": {
        "profile_id": "price_pulse_v1",
        "effect_kind": "pulse",
        "half_life_days": 10,
        "max_age_days": 30,
    },
    "capital": {
        "profile_id": "capital_pulse_v1",
        "effect_kind": "pulse",
        "half_life_days": 10,
        "max_age_days": 30,
    },
    "risk": {
        "profile_id": "risk_pulse_v1",
        "effect_kind": "pulse",
        "half_life_days": 21,
        "max_age_days": 60,
    },
    "unknown": {
        "profile_id": "unknown_pulse_v1",
        "effect_kind": "pulse",
        "half_life_days": 7,
        "max_age_days": 21,
    },
}


def _date_text(value: Any) -> str | None:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        try:
            return date.fromisoformat(raw[:10]).isoformat()
        except ValueError:
            return None
    if len(raw) == 8 and raw.isdigit():
        try:
            return date(int(raw[:4]), int(raw[4:6]), int(raw[6:])).isoformat()
        except ValueError:
            return None
    return None


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _features(event: dict[str, Any]) -> dict[str, Any]:
    value = event.get("features")
    return dict(value) if isinstance(value, dict) else {}


def build_effect_profile(event_type: str | None) -> dict[str, Any]:
    """Return the deterministic lifecycle profile for a catalyst event type."""

    key = str(event_type or "unknown").strip().lower()
    profile = EFFECT_PROFILES.get(key, EFFECT_PROFILES["unknown"])
    return {**profile, "event_type": key if key in EFFECT_PROFILES else "unknown", "effect_version": CATALYST_EFFECT_VERSION}


def is_formal_event(event: dict[str, Any]) -> bool:
    features = _features(event)
    return (
        features.get("formal_origin") == FORMAL_CATALYST_ORIGIN
        and bool(str(features.get("evidence_relation_id") or "").strip())
    )


def _visibility_status(event: dict[str, Any], as_of: str, profile: dict[str, Any]) -> tuple[str, int]:
    features = _features(event)
    event_date = _date_text(event.get("event_date"))
    published_date = _date_text(event.get("published_at"))
    first_visible_date = _date_text(event.get("as_of"))
    valid_from = _date_text(features.get("valid_from"))
    valid_to = _date_text(features.get("valid_to"))
    revoked_at = _date_text(features.get("revoked_at"))

    if any(value and value > as_of for value in (event_date, published_date, first_visible_date, valid_from)):
        return "not_yet_visible", 0
    if revoked_at and revoked_at <= as_of:
        return "revoked", 0
    if valid_to and valid_to < as_of:
        return "expired", 0
    if not event_date:
        return "invalid_event_date", 0

    age_days = max(0, (date.fromisoformat(as_of) - date.fromisoformat(event_date)).days)
    if age_days > int(profile["max_age_days"]):
        return "expired", age_days
    return "active", age_days


def project_catalyst_event(event: dict[str, Any], *, as_of: str) -> dict[str, Any]:
    """Project a formal event into its effective impact at one observation date.

    Stored values remain immutable source facts.  Consumers receive ``impact_score``
    as the projected effective score and can inspect ``base_impact_score`` alongside
    lifecycle fields for explanation.
    """

    target_date = _date_text(as_of)
    if not target_date:
        raise ValueError("as_of must be an ISO date")

    item = deepcopy(event)
    features = _features(item)
    profile = build_effect_profile(str(item.get("event_type") or "unknown"))
    status, age_days = _visibility_status(item, target_date, profile)
    base_impact = _number(features.get("base_impact_score"), _number(item.get("impact_score")))
    time_decay = 0.0
    if status == "active":
        time_decay = pow(0.5, age_days / float(profile["half_life_days"]))
    effective_impact = round(max(0.0, min(100.0, base_impact * time_decay)), 4)

    features.update({
        "effect_version": CATALYST_EFFECT_VERSION,
        "effect_profile_id": profile["profile_id"],
        "effect_kind": profile["effect_kind"],
        "effect_half_life_days": profile["half_life_days"],
        "effect_max_age_days": profile["max_age_days"],
        "base_impact_score": base_impact,
    })
    item["features"] = features
    item["base_impact_score"] = round(base_impact, 4)
    item["effective_impact_score"] = effective_impact
    item["impact_score"] = effective_impact
    item["time_decay"] = round(time_decay, 6)
    item["effect_age_days"] = age_days
    item["effect_status"] = status
    item["effect_profile"] = profile["profile_id"]
    item["effect_kind"] = profile["effect_kind"]
    item["freshness_score"] = round(time_decay * 100.0, 4)
    return item


def is_formal_event_visible(event: dict[str, Any]) -> bool:
    return is_formal_event(event) and str(event.get("effect_status") or "") == "active"


__all__ = [
    "CATALYST_EFFECT_VERSION",
    "EFFECT_PROFILES",
    "FORMAL_CATALYST_ORIGIN",
    "build_effect_profile",
    "is_formal_event",
    "is_formal_event_visible",
    "project_catalyst_event",
]
