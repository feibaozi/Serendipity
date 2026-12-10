from copy import deepcopy
import math

import pytest
import yaml

from test_domain_configuration import _draft


@pytest.mark.parametrize("value", [math.nan, math.inf, True, "0.2"])
def test_weights_must_be_finite_real_numbers(value):
    from app.domains.configuration import SCORING_OVERRIDES_V2_KEYS, validate_domain_draft

    content, chain = _draft()
    config = yaml.safe_load(content)
    config["scoring_overrides_v2"] = {
        section: {key: 1 / len(keys) for key in keys}
        for section, keys in SCORING_OVERRIDES_V2_KEYS.items()
    }
    config["scoring_overrides_v2"]["mainline_components_v3"]["industrial_logic"] = value
    result = validate_domain_draft("demo_domain", yaml.safe_dump(config), chain)
    assert "SCORING_OVERRIDES_V2_VALUE_INVALID" in {i["code"] for i in result["issues"]}


def test_missing_weights_rejected_without_creation_metadata():
    from app.domains.configuration import validate_domain_draft

    content, chain = _draft()
    config = yaml.safe_load(content)
    config.pop("scoring_overrides_v2", None)
    result = validate_domain_draft("demo_domain", yaml.safe_dump(config), chain)
    assert "SCORING_OVERRIDES_V2_MISSING" in {i["code"] for i in result["issues"]}


def test_retired_weights_rejected_even_beside_valid_current_weights():
    from app.domains.configuration import validate_domain_draft

    content, chain = _draft()
    config = yaml.safe_load(content)
    config["scoring_overrides"] = {"theme_hot": {"weight_catalyst": 0.25}}
    result = validate_domain_draft("demo_domain", yaml.safe_dump(config), chain)
    assert "SCORING_OVERRIDES_RETIRED" in {i["code"] for i in result["issues"]}


@pytest.fixture
def current_domain(monkeypatch):
    from app.object_graph import service

    monkeypatch.setattr(service, "domain_context", lambda domain: ([{"node_id": "leaf"}], "current-hash"))


def test_score_context_freezes_configuration_and_rejects_stale_result(current_domain):
    from app.themes.configuration import validate_score_configuration, stamp_score_configuration

    score = {"score_version": "current", "source_quality": {"quality_status": "partial"}}
    stamped = stamp_score_configuration(score, "current-hash")
    assert stamped["source_quality"] == {"quality_status": "partial", "config_hash": "current-hash"}
    validate_score_configuration("demo", "leaf", stamped, version="current")
    stale = deepcopy(stamped)
    stale["source_quality"]["config_hash"] = "old-hash"
    with pytest.raises(ValueError, match="configuration_changed"):
        validate_score_configuration("demo", "leaf", stale, version="current")


@pytest.mark.parametrize("score,node,error", [
    ({"score_version": "old", "source_quality": {"config_hash": "current-hash"}}, "leaf", "score_version_mismatch"),
    ({"score_version": "current"}, "leaf", "score_configuration_missing"),
    ({"score_version": "current", "source_quality": {"config_hash": "current-hash"}}, "removed", "research_node_not_found"),
])
def test_score_configuration_has_no_legacy_fallback(current_domain, score, node, error):
    from app.themes.configuration import validate_score_configuration

    with pytest.raises(ValueError, match=error):
        validate_score_configuration("demo", node, score, version="current")


def test_stage_preserves_input_configuration_and_observation_time():
    from app.themes.stages import compute_theme_stage

    history = [{"snapshot_date": "2026-09-10", "as_of": "2026-09-10T16:00:00+08:00",
                "total_score": 65, "source_quality": {"config_hash": "frozen-hash"}}]
    stage = compute_theme_stage(history, as_of="2026-09-10")
    assert stage["source_quality"]["config_hash"] == "frozen-hash"
    assert stage["as_of"] == history[0]["as_of"]


def test_generation_prompt_only_contains_current_weight_contract():
    from app.domains.wizard import _load_prompt_helpers
    _load_prompt_helpers()
    from app.shared.llm.prompts.domain_wizard import SYSTEM_PROMPT

    assert "weight_catalyst" not in SYSTEM_PROMPT
    assert "\nscoring_overrides:\n" not in SYSTEM_PROMPT
    assert "mainline_components_v3" in SYSTEM_PROMPT


def test_real_configuration_hash_flows_through_all_three_writers(tmp_path, monkeypatch):
    from app.domains import catalog
    from app.db.connection import get_conn
    from app.themes.service import get_theme_detail
    from app.themes.snapshots import persist_theme_score_snapshot
    from app.themes.stages import compute_theme_stage, persist_theme_stage_snapshot
    from app.themes.opportunities import list_chain_opportunities, persist_chain_opportunity_snapshot

    config_dir = tmp_path / "config" / "domains"
    chain_dir = tmp_path / "config" / "chains"
    config_dir.mkdir(parents=True)
    chain_dir.mkdir(parents=True)
    content, chain = _draft()
    config_path = config_dir / "demo_domain.yaml"
    config_path.write_text(content, encoding="utf-8")
    (chain_dir / "demo_domain.json").write_text(chain, encoding="utf-8")
    monkeypatch.setattr(catalog, "get_project_root", lambda: tmp_path)
    from app.themes import service
    monkeypatch.setattr(service, "get_fact_coverage_summary", lambda **_: {"trade_date": "2026-09-10"})
    detail = get_theme_detail("demo_domain", "demo_domain_detail_0_0", include_review_context=False)
    theme = detail["data"]["theme"]
    saved_theme = persist_theme_score_snapshot("demo_domain", theme)
    stage = compute_theme_stage([saved_theme])
    saved_stage = persist_theme_stage_snapshot("demo_domain", theme["theme_id"], "Test", stage,
                                              score_version=theme["mainline_score"]["score_version"])
    opportunity = list_chain_opportunities("demo_domain", as_of="2026-09-10")["opportunities"][0]
    saved_node = persist_chain_opportunity_snapshot("demo_domain", opportunity)
    hashes = {row["source_quality"]["config_hash"] for row in (saved_theme, saved_stage, saved_node)}
    assert len(hashes) == 1
    assert all(row["source_quality"].get("quality_status") != "passed" for row in (saved_theme, saved_stage))
    config_path.write_text(content + "\n# changed research configuration\n", encoding="utf-8")
    from app.themes.snapshots import list_theme_score_snapshots, list_theme_score_history_as_of
    from app.themes.stages import list_theme_stage_snapshots
    from app.themes.opportunities import list_chain_opportunity_snapshots

    assert list_theme_score_snapshots("demo_domain", theme["theme_id"])["snapshots"] == []
    assert list_theme_score_history_as_of("demo_domain", theme["theme_id"])["snapshots"] == []
    assert list_theme_stage_snapshots("demo_domain", theme["theme_id"])["snapshots"] == []
    assert list_chain_opportunity_snapshots("demo_domain", opportunity["node_id"])["snapshots"] == []
    for save in (
        lambda: persist_theme_score_snapshot("demo_domain", theme),
        lambda: persist_theme_stage_snapshot("demo_domain", theme["theme_id"], "Test", stage,
                                             score_version=theme["mainline_score"]["score_version"]),
        lambda: persist_chain_opportunity_snapshot("demo_domain", opportunity),
    ):
        with pytest.raises(ValueError, match="configuration_changed"):
            save()
    conn = get_conn()
    try:
        for table in ("theme_score_snapshot_v2", "theme_stage_snapshot_v2", "chain_opportunity_snapshot_v2"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 1
    finally:
        conn.close()


def test_stage_does_not_consume_future_or_mixed_configuration_history():
    from app.themes.stages import compute_theme_stage

    def row(day, score, fingerprint):
        return {"snapshot_date": day, "as_of": day + "T16:00:00+08:00", "total_score": score,
                "source_quality": {"config_hash": fingerprint}}
    stage = compute_theme_stage([row("2026-09-10", 65, "current"), row("2026-09-11", 99, "future")],
                                as_of="2026-09-10")
    assert stage["source_quality"]["config_hash"] == "current"
    assert stage["as_of"] == "2026-09-10T16:00:00+08:00"
    assert len(stage["evidence_refs"]) == 1
    with pytest.raises(ValueError, match="mixed_score_configuration"):
        compute_theme_stage([row("2026-09-09", 60, "old"), row("2026-09-10", 65, "current")])


@pytest.mark.parametrize("reader", ["list_theme_score_snapshots", "list_theme_score_history_as_of"])
@pytest.mark.parametrize("version", [None, "theme_mainline_dynamic_v0"])
def test_operational_history_rejects_retired_or_unbounded_version(current_domain, reader, version):
    from app.themes import snapshots

    with pytest.raises(ValueError, match="score_version_mismatch"):
        getattr(snapshots, reader)("demo", "leaf", score_version=version)
