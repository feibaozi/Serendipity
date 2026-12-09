import pytest

from app.evidence import formal_text_input


def _item(*, target_type="domain", target_id="solar_pv", quality_status="complete"):
    return {
        "target_type": target_type,
        "target_id": target_id,
        "score": 62.5,
        "signed_intensity": 0.25,
        "positive_pressure": 0.25,
        "negative_pressure": 0.0,
        "gross_pressure": 0.25,
        "net_pressure": 0.25,
        "conflict_ratio": 0.0,
        "directional_state": "positive_dominant",
        "unresolved_direction_count": 0,
        "quality_status": quality_status,
        "missing_inputs": [] if quality_status == "complete" else ["confidence"],
        "factor_averages": {"relevance": 0.8},
        "direction_distribution": {"positive": 1},
        "transmission_stage_distribution": {"demand": 1},
        "relation_count": 1,
        "snapshot_count": 1,
        "source_snapshot_ids": ["snap_1"],
        "evidence_ids": ["ev_1"],
        "components": [{"relation_id": "rel_1"}],
    }


def test_build_text_formal_input_exposes_non_formal_contract(monkeypatch):
    monkeypatch.setattr(
        formal_text_input,
        "calculate_text_evidence_scores",
        lambda **_: {
            "score_version": "text_evidence_score_v4",
            "rule": {"time_decay": "deterministic"},
            "items": [_item()],
        },
    )

    result = formal_text_input.build_text_formal_input(
        as_of="2026-09-10",
        target_type="domain",
        target_id="solar_pv",
    )

    assert result["input_contract_version"] == "text_formal_input_v2"
    assert result["status"] == "ready"
    assert result["propagation_mode"] == "deterministic_anchor_decay"
    assert result["calculation_rule"]["time_decay"] == "deterministic"
    assert result["formal_score_impact"] is False
    assert result["score_input_status"] == "preview_only"
    assert result["llm_calls"] == 0
    assert result["writes_performed"] is False
    assert result["read_only"] is True
    assert result["consumer_policy"] == "knowledge_read_only"


def test_knowledge_contract_rejects_removed_persistence_option():
    with pytest.raises(TypeError, match="persist"):
        formal_text_input.build_text_formal_input(
            as_of="2026-09-10", target_type="domain", target_id="solar_pv", persist=True,
        )




def test_build_text_formal_input_returns_empty_without_fabricating_zero(monkeypatch):
    monkeypatch.setattr(
        formal_text_input,
        "calculate_text_evidence_scores",
        lambda **_: {"items": []},
    )

    result = formal_text_input.build_text_formal_input(
        as_of="2026-09-10",
        target_type="stock",
        target_id="600499.SH",
    )

    assert result["status"] == "empty"
    assert "score" not in result
    assert result["target_id"] == "600499"
    assert result["formal_score_impact"] is False
    assert result["llm_calls"] == 0










