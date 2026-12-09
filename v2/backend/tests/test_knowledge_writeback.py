from __future__ import annotations

from app.knowledge.knowledge_patch import build_knowledge_patch_preview
from app.knowledge.knowledge_rollback import rollback_knowledge_change_set
from app.knowledge.knowledge_writeback import (
    accept_knowledge_writeback,
    build_knowledge_writeback_preview,
    normalize_writeback_payload,
)

from test_knowledge_patch import _seed, _setup_db


def test_writeback_payload_is_limited_to_user_fields():
    payload = normalize_writeback_payload(
        {
            "aliases": ["组件环节"],
            "relation_edges": [
                {"target_type": "chain_node", "target_id": "inverter", "relation_type": "exposure"}
            ],
            "user_viewpoint": "重点观察订单兑现。",
            "hypotheses": ["需求预期可能先于利润改善。"],
            "review_tags": ["待跟踪"],
        }
    )
    assert payload["aliases"] == ["组件环节"]
    assert payload["relation_edges"][0]["target_type"] == "chain_node"


def test_writeback_preview_is_non_writing_and_accepts_as_one_change_set(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()

    base = build_knowledge_patch_preview(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-10",
    )
    result = build_knowledge_writeback_preview(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-10",
        aliases=["组件环节"],
        user_viewpoint="重点观察订单兑现。",
        hypotheses=["需求预期可能先于利润改善。"],
        review_tags=["待跟踪"],
    )
    assert result["status"] == "previewed"
    assert result["formal_score_impact"] is False
    assert result["change_set_id"].startswith("kb_writeback_")
    operation = next(item for item in result["operations"] if item["operation_type"] == "user_structured_writeback")
    assert "用户结构化研究记录" in operation["content"]
    assert list(vault.rglob("*.md")) == []
    assert len(result["operations"]) == len(base["operations"])

    accepted = accept_knowledge_writeback(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-10",
        change_set_id=result["change_set_id"],
        confirm_write=True,
        aliases=["组件环节"],
        user_viewpoint="重点观察订单兑现。",
        hypotheses=["需求预期可能先于利润改善。"],
        review_tags=["待跟踪"],
    )
    assert accepted["status"] == "accepted"
    page = next(
        path
        for path in vault.rglob("*.md")
        if "用户结构化研究记录" in path.read_text(encoding="utf-8")
    )

    rolled_back = rollback_knowledge_change_set(
        change_set_id=result["change_set_id"],
        vault_path=str(vault),
        confirm_rollback=True,
    )
    assert rolled_back["status"] == "rolled_back"
