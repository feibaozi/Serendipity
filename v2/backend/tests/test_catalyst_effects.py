from __future__ import annotations

from app.catalysts.effects import (
    FORMAL_CATALYST_ORIGIN,
    is_formal_event_visible,
    project_catalyst_event,
)


def _event(*, event_type: str = "policy", event_date: str = "2026-09-01", **features):
    return {
        "event_id": "cevr-test",
        "event_type": event_type,
        "event_date": event_date,
        "published_at": f"{event_date}T09:00:00+08:00",
        "as_of": f"{event_date}T23:59:59+08:00",
        "impact_score": 80.0,
        "freshness_score": 100.0,
        "confidence": 0.9,
        "features": {
            "formal_origin": FORMAL_CATALYST_ORIGIN,
            "evidence_relation_id": "rel-test",
            "base_impact_score": 80.0,
            **features,
        },
    }


def test_state_and_pulse_profiles_decay_at_different_rates():
    policy = project_catalyst_event(_event(event_type="policy"), as_of="2026-09-21")
    order = project_catalyst_event(_event(event_type="order"), as_of="2026-09-21")

    assert policy["effect_status"] == "active"
    assert order["effect_status"] == "active"
    assert policy["effect_kind"] == "state"
    assert order["effect_kind"] == "pulse"
    assert policy["base_impact_score"] == order["base_impact_score"] == 80.0
    assert policy["effective_impact_score"] > order["effective_impact_score"]


def test_future_expired_and_revoked_events_do_not_participate():
    future = project_catalyst_event(_event(event_date="2026-09-21"), as_of="2026-09-20")
    expired = project_catalyst_event(_event(event_type="order", event_date="2026-07-01"), as_of="2026-09-20")
    revoked = project_catalyst_event(
        _event(event_date="2026-09-01", revoked_at="2026-09-10"),
        as_of="2026-09-20",
    )

    assert future["effect_status"] == "not_yet_visible"
    assert expired["effect_status"] == "expired"
    assert revoked["effect_status"] == "revoked"
    assert not is_formal_event_visible(future)
    assert not is_formal_event_visible(expired)
    assert not is_formal_event_visible(revoked)


def test_projection_keeps_the_stored_base_score_unchanged():
    event = _event(event_type="technology")

    one_day = project_catalyst_event(event, as_of="2026-09-02")
    twenty_days = project_catalyst_event(event, as_of="2026-09-21")

    assert event["impact_score"] == 80.0
    assert event["features"]["base_impact_score"] == 80.0
    assert one_day["base_impact_score"] == twenty_days["base_impact_score"] == 80.0
    assert one_day["impact_score"] > twenty_days["impact_score"]
