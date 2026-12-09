from __future__ import annotations

import pytest

from app.knowledge.affected_pages import list_affected_pages
from app.knowledge.knowledge_summary import (
    accept_knowledge_summary_patch,
    build_knowledge_summary_patch_preview,
    validate_supporting_facts,
)
from app.knowledge.obsidian_source import build_obsidian_source_preview
from test_knowledge_patch import _seed, _setup_db
from test_knowledge_summary import _add_summary_table, _fake_llm


def test_knowledge_facts_require_source_not_model_hypotheses():
    validate_supporting_facts({"supporting_facts": [{"statement": "硅料价格上涨"}]}, source_text="当日硅料价格上涨，后续需求未知。")
    with pytest.raises(ValueError, match="contiguous source"):
        validate_supporting_facts({"supporting_facts": [{"statement": "利润将改善"}]}, source_text="硅料价格上涨")


@pytest.mark.parametrize("target_type,target_id", [("domain", "solar_pv"), ("market", "CN_A_SHARE")])
def test_background_reference_can_be_accepted_without_impact_interpretation(tmp_path, monkeypatch, target_type, target_id):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    _add_summary_table(connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.get_conn", connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.init_db", lambda: None)
    calls = _fake_llm(monkeypatch, evidence_id=evidence_id)

    def forbidden_interpretation(*args, **kwargs):
        raise AssertionError("background must not enter the impact-scoring interpretation path")

    monkeypatch.setattr("app.knowledge.knowledge_summary.interpret_confirmed_relation", forbidden_interpretation)
    with connect() as conn:
        conn.execute("UPDATE news_object_match_v2 SET match_result='background'")
        conn.execute("UPDATE evidence_relation_v2 SET target_type=?, target_id=?", (target_type, target_id))
    vault = tmp_path / "vault"
    vault.mkdir()
    preview = build_knowledge_summary_patch_preview(
        relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-10"
    )
    assert preview["status"] == "previewed"
    assert preview["formal_score_impact"] is False
    assert preview["knowledge_summary"]["proposal"]["supporting_facts"] == [
        {"statement": "光伏", "evidence_ids": [evidence_id]}
    ]
    assert not list(vault.rglob("*.md"))
    assert "background_reference_only" in calls[0].messages[1]["content"]
    accepted = accept_knowledge_summary_patch(
        relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-10",
        change_set_id=preview["change_set_id"], confirm_write=True,
    )
    assert accepted["status"] == "accepted"
    assert len(list((vault / "01_Sources").rglob("*.md"))) == 1
    if target_type == "market":
        assert (vault / "02_Knowledge/Markets/CN_A_SHARE.md").is_file()
    repeated = build_knowledge_summary_patch_preview(
        relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-11"
    )
    assert repeated["status"] == "previewed"
    assert len(calls) == 1
    assert all(op["action"] in {"unchanged", "link_present"} for op in repeated["operations"])


def test_daily_selection_filters_knowledge_without_losing_later_pages(monkeypatch):
    from app.knowledge import daily_update

    def page(**kwargs):
        if kwargs["offset"] == 0:
            return {"relations": [{"relation_id": "unmatched", "review_status": "confirmed"}] * 5000,
                    "total_count": 5001}
        return {"relations": [{"relation_id": "background", "review_status": "confirmed",
                               "relevance": {"relevance_class": "background"}}], "total_count": 5001}

    monkeypatch.setattr(daily_update, "list_evidence_relations", page)
    assert daily_update._relation_ids("2026-09-10")["relation_ids"] == ["background"]


def test_historical_source_and_pages_use_historical_review(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    with connect() as conn:
        conn.execute("UPDATE evidence_relation_v2 SET review_status='rejected'")
        conn.execute("""
            INSERT INTO evidence_relation_review_event_v2
            (review_event_id, relation_id, review_status, effective_at, reviewer_kind, review_reason, created_at)
            VALUES ('later-rejection', 'rel-domain', 'rejected', '2026-09-11T01:00:00+00:00',
                    'human', 'later review', '2026-09-11T01:00:00+00:00')
        """)
    assert build_obsidian_source_preview(relation_id="rel-domain", as_of="2026-09-10")["preview_only"]
    assert list_affected_pages(relation_id="rel-domain", as_of="2026-09-10")["status"] == "ready"
    assert list_affected_pages(relation_id="rel-domain", as_of="2026-09-11")["status"] == "blocked"
    with pytest.raises(ValueError, match="only confirmed"):
        build_obsidian_source_preview(relation_id="rel-domain", as_of="2026-09-11")


def test_unmatched_relation_cannot_enter_knowledge(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    with connect() as conn:
        conn.execute("DELETE FROM news_object_match_v2")
    assert list_affected_pages(relation_id="rel-domain", as_of="2026-09-10")["status"] == "blocked"
    with pytest.raises(ValueError, match="only confirmed"):
        build_obsidian_source_preview(relation_id="rel-domain", as_of="2026-09-10")
