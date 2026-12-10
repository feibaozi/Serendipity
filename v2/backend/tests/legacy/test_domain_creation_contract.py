from __future__ import annotations

import yaml


def test_direct_creation_context_normalizes_structured_preferences():
    from app.domains.creation import build_creation_context

    context = build_creation_context(
        origin_type="direct_creation",
        preferences={
            "investment_horizon": "short",
            "horizon_days": [20, 5, 5],
            "tracking_mode": "event_driven",
            "market_scope": "a_share_overseas",
            "focus_factors": ["capital", "policy", "capital"],
            "research_purpose": "theme_discovery",
            "chain_scope": "focus_chain",
            "mapping_preference": "include_reference",
        },
    )

    assert context["mode"] == "direct"
    assert context["origin"] == {"type": "direct_creation"}
    assert context["research_preferences"]["horizon_days"] == [5, 20]
    assert context["research_preferences"]["focus_factors"] == ["capital", "policy"]


def test_creation_context_rejects_invalid_preference():
    import pytest

    from app.domains.creation import build_creation_context

    with pytest.raises(ValueError, match="investment_horizon"):
        build_creation_context(
            origin_type="direct_creation",
            preferences={"investment_horizon": "intraday"},
        )


def test_reverse_creation_context_reads_server_side_candidate_facts(monkeypatch):
    from app.market_discovery import candidates
    from app.domains.creation import build_creation_context

    monkeypatch.setattr(
        candidates,
        "get_candidate_draft",
        lambda candidate_id: {
            "candidate_id": candidate_id,
            "candidate_name": "电网设备扩容",
            "trigger_date": "2026-08-13",
            "status": "approved",
            "candidate_version": 2,
            "candidate_score": 78.5,
            "diffusion_score": 71.0,
            "source_snapshot_ids": ["snapshot-1"],
            "future_data_used": False,
            "candidate": {
                "source_sectors": [{"sector_code": "881001.TI"}],
                "universe_scope_id": "uv2-test",
            },
            "evidence": {"source_refs": [{"table": "sector_anomaly_snapshot_v2"}]},
        },
    )

    context = build_creation_context(
        origin_type="reverse_discovery",
        source_candidate_id="mdc-test",
        preferences={},
    )

    assert context["mode"] == "reverse_discovery"
    assert context["origin"]["candidate_id"] == "mdc-test"
    assert context["origin"]["trigger_date"] == "2026-08-13"
    assert context["source_facts"]["candidate_score"] == 78.5
    assert context["source_facts"]["source_sector_ids"] == ["881001.TI"]


def test_apply_creation_metadata_is_deterministic():
    from app.domains.creation import apply_creation_metadata, build_creation_context

    context = build_creation_context(origin_type="direct_creation", preferences={})
    content = apply_creation_metadata("domain:\n  id: demo_domain\n  name: 示例\n", context)
    parsed = yaml.safe_load(content)

    assert parsed["research_preferences"]["horizon_days"] == [5, 10, 20]
    assert parsed["origin"] == {"type": "direct_creation"}


def test_invalid_yaml_still_returns_validation_issue_with_creation_context():
    from app.domains.configuration import validate_domain_draft
    from app.domains.creation import build_creation_context

    result = validate_domain_draft(
        "demo_domain",
        "domain: [broken",
        "{}",
        creation_context=build_creation_context(origin_type="direct_creation", preferences={}),
    )

    assert result["passed"] is False
    assert result["issues"][0]["code"] == "YAML_PARSE_FAILED"
