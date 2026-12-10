from copy import deepcopy

import pytest

from app.evidence.event_identity import grounded_event_identity
from app.evidence.text_scores import _target_score


def _identity(fact="签订10亿元订单", subject="甲公司", event_date="2026年9月1日"):
    quote = f"{subject}于{event_date}{fact}。"
    return grounded_event_identity(
        dict(subject=subject, event_date=event_date, material_fact=fact, quote=quote), quote
    )


def _row(identity, relation_id, direction="positive", date="2026-09-01", decay=1.0):
    return {
        "relation_id": relation_id, "snapshot_id": f"snapshot_{relation_id}",
        "target_type": "domain", "target_id": "test_domain", "as_of": date,
        "direction": direction, "transmission_stage": "demand", "event_identity": identity,
        "decay_anchor_date": date, "effective_weight": decay,
        "signed_intensity": -0.8 if direction == "negative" else 0.8,
        "factor_values": {"relevance": 0.9}, "missing_inputs": [],
        "source_evidence_ids": [f"evidence_{relation_id}"],
    }


def test_event_identity_rejects_ungrounded_or_missing_date():
    identity = _identity()
    assert grounded_event_identity(identity, "另一则新闻") is None
    assert grounded_event_identity({**identity, "subject": "乙公司"}, identity["quote"]) is None
    assert grounded_event_identity({**identity, "event_date": ""}, identity["quote"]) is None
    assert grounded_event_identity(
        {**identity, "event_date": "9月1日"}, identity["quote"]
    ) is None
    assert grounded_event_identity(None, "") is None
    invalid_quote = "甲公司于2026年2月30日签订10亿元订单。"
    assert grounded_event_identity(dict(
        subject="甲公司", event_date="2026年2月30日", material_fact="签订10亿元订单", quote=invalid_quote,
    ), invalid_quote) is None


def test_reprint_does_not_increase_pressure_or_restart_decay_and_keeps_sources():
    original = _row(_identity(), "original", decay=0.5)
    reference = _target_score([deepcopy(original)], as_of="2026-09-08")
    result = _target_score([
        _row(_identity(), "reprint", date="2026-09-08"), original,
    ], as_of="2026-09-08")
    assert result["score"] == reference["score"]
    assert result["event_count"] == 1
    assert result["snapshot_count"] == 2
    assert result["duplicate_component_count"] == 1
    assert result["evidence_ids"] == ["evidence_original", "evidence_reprint"]
    assert result["components"][0]["duplicate_of_relation_id"] == "original"


@pytest.mark.parametrize("identity", [
    _identity(fact="签订20亿元订单"), _identity(subject="乙公司"), _identity(event_date="2026年9月2日"),
    _identity(event_date="2025年9月1日"),
])
def test_material_changes_are_distinct_events(identity):
    result = _target_score([
        _row(_identity(), "first"), _row(identity, "second"),
    ], as_of="2026-09-01")
    assert result["event_count"] == 2
    assert result["duplicate_component_count"] == 0


def test_opposite_direction_is_preserved_within_same_event():
    result = _target_score([
        _row(_identity(), "positive"), _row(_identity(), "negative", direction="negative"),
        _row(_identity(), "positive_reprint"),
    ], as_of="2026-09-01")
    assert result["event_count"] == 1
    assert result["positive_pressure"] == result["negative_pressure"] == 0.8
    assert result["directional_state"] == "balanced_conflict"
    assert result["counted_component_count"] == 2
    assert result["duplicate_component_count"] == 1


def test_unknown_identity_does_not_merge_by_direction():
    result = _target_score([
        _row(None, "first"), _row(None, "second"),
    ], as_of="2026-09-01")
    assert result["event_count"] == 2
    assert result["duplicate_component_count"] == 0


def test_later_same_day_duplicate_does_not_replace_first_interpretation():
    original = _row(_identity(), "z_original")
    original["interpretation_created_at"] = "2026-09-01T01:00:00+00:00"
    duplicate = _row(_identity(), "a_later")
    duplicate["interpretation_created_at"] = "2026-09-01T02:00:00+00:00"
    duplicate["signed_intensity"] = 1.0
    result = _target_score([duplicate, original], as_of="2026-09-01")
    assert result["positive_pressure"] == 0.8
    assert result["components"][0]["duplicate_of_relation_id"] == "z_original"
