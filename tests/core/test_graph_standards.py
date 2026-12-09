def test_build_generation_standard_text_exposes_reusable_constraints():
    from core.graph.standards import DEFAULT_GRANULARITY_PROFILE, build_generation_standard_text

    text = build_generation_standard_text(DEFAULT_GRANULARITY_PROFILE)

    assert DEFAULT_GRANULARITY_PROFILE.name in text
    assert "12-36" in text
    assert "3" in text


def test_assess_chain_granularity_carries_profile_metadata():
    from core.graph.granularity import assess_chain_granularity
    from core.graph.standards import DEFAULT_GRANULARITY_PROFILE

    result = assess_chain_granularity({
        "chain_id": "demo",
        "chain_name": "demo",
        "nodes": [
            {"id": "a", "name": "a"},
            {"id": "b", "name": "b", "parent": "a"},
            {"id": "c", "name": "c", "parent": "b"},
        ],
    }, profile=DEFAULT_GRANULARITY_PROFILE)

    assert result["metrics"]["profile_name"] == DEFAULT_GRANULARITY_PROFILE.name
    assert result["status"] in {"error", "warning"}
