from __future__ import annotations

import json

from app.shared.llm.task_router import LLMTask

from app.knowledge.knowledge_summary import (
    accept_knowledge_summary_patch,
    accept_knowledge_summary_patch_batch,
    build_knowledge_summary_patch_batch_preview,
    build_knowledge_summary_patch_preview,
    generate_knowledge_summary_proposal,
    normalize_knowledge_summary,
)
from app.knowledge.change_set_repository import get_knowledge_change_set
from app.knowledge.knowledge_rollback import rollback_knowledge_change_set
from app.main import app
from fastapi.testclient import TestClient

from test_knowledge_patch import _add_second_relation, _seed, _setup_db


def _add_summary_table(connect):
    conn = connect()
    conn.executescript(
        """
        CREATE TABLE knowledge_summary_proposal_v2 (
            proposal_id TEXT PRIMARY KEY,
            relation_id TEXT NOT NULL,
            evidence_id TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            as_of TEXT NOT NULL,
            proposal_json TEXT NOT NULL DEFAULT '{}',
            input_hash TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            schema_version TEXT NOT NULL,
            status TEXT NOT NULL,
            task_run_id INTEGER,
            error_text TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (relation_id, as_of, input_hash)
        );
        """
    )
    conn.commit()
    conn.close()


def _fake_llm(monkeypatch, evidence_id: str = "ev-1"):
    calls = []

    class FakeRouter:
        def run_task(self, task):
            calls.append(task)
            return {
                "status": "success",
                "run_id": 17,
                "content": json.dumps(
                    {
                        "summary": "政策信息明确支持光伏对象的相关需求，但范围仍需结合后续订单验证。",
                        "mechanism": "政策通过需求预期传导至产业链订单和盈利预期。",
                        "supporting_facts": [{"statement": "原文摘要", "evidence_ids": [evidence_id]}],
                        "constraints": [{"statement": "尚未观察到订单兑现与利润数据。", "evidence_ids": [evidence_id]}],
                        "unknowns": [{"statement": "执行细则和持续时间仍待确认。", "evidence_ids": [evidence_id]}],
                        "research_questions": [{"question": "后续订单和价格是否出现同步变化？", "evidence_ids": [evidence_id]}],
                    },
                    ensure_ascii=False,
                ),
            }

    monkeypatch.setattr(
        "app.knowledge.knowledge_summary.load_shared_router",
        lambda: (LLMTask, lambda: FakeRouter(), lambda category: category),
    )
    monkeypatch.setattr(
        "app.knowledge.knowledge_summary.interpret_confirmed_relation",
        lambda relation_id, as_of: {
            "status": "generated",
            "snapshot_id": "tis-fixture",
            "feature_json": {
                "confirmed_facts": [{"statement": "政策事实", "evidence_ids": ["ev-1"]}],
                "effects": [{"direction": "positive", "statement": "可能支持需求", "evidence_ids": ["ev-1"]}],
            },
        },
    )
    return calls


def test_knowledge_summary_normalization_rejects_formal_score():
    try:
        normalize_knowledge_summary(
            {
                "summary": "摘要",
                "mechanism": "机制",
                "supporting_facts": [{"statement": "依据", "evidence_ids": ["ev-1"]}],
                "constraints": [],
                "unknowns": [],
                "research_questions": [],
                "final_investment_score": 90,
            },
            evidence_id="ev-1",
        )
    except ValueError as exc:
        assert "forbidden" in str(exc)
    else:
        raise AssertionError("formal score must be rejected")


def test_knowledge_summary_is_cached_and_patch_uses_same_change_set(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    _add_summary_table(connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.get_conn", connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.init_db", lambda: None)
    calls = _fake_llm(monkeypatch, evidence_id=evidence_id)
    vault = tmp_path / "vault"
    vault.mkdir()

    first = generate_knowledge_summary_proposal("rel-domain", vault_path=str(vault), as_of="2026-09-10")
    second = generate_knowledge_summary_proposal("rel-domain", vault_path=str(vault), as_of="2026-09-11")
    assert first["status"] == "generated"
    assert second["cache_hit"] is True
    assert second["proposal_id"] == first["proposal_id"]
    assert len(calls) == 1
    assert first["formal_score_impact"] is False

    preview = build_knowledge_summary_patch_preview(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-10",
    )
    assert preview["status"] == "previewed"
    assert preview["knowledge_summary"]["proposal_id"] == first["proposal_id"]
    assert sum(item["operation_type"] == "knowledge_summary_proposal" for item in preview["operations"]) == 1
    assert preview["formal_score_impact"] is False
    assert preview["operations"][-1]["path"].startswith("02_Knowledge/KnowledgeCards/Domains/")
    assert list(vault.rglob("*.md")) == []

    # The summary operation uses the same underlying change-set writer.
    accepted = accept_knowledge_summary_patch(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-10",
        change_set_id=preview["change_set_id"],
        confirm_write=True,
    )
    assert accepted["status"] == "accepted"
    assert any("KnowledgeCards/Domains" in path for path in accepted["written_paths"])

    later_preview = build_knowledge_summary_patch_preview(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-11",
    )
    summary_operation = next(
        item for item in later_preview["operations"] if item["operation_type"] == "knowledge_summary_proposal"
    )
    assert later_preview["status"] == "previewed"
    assert summary_operation["action"] == "unchanged"
    assert "as_of: 2026-09-10" in summary_operation["content"]
    assert len(calls) == 1


def test_changed_summary_updates_only_last_accepted_system_page_and_rolls_back(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    _add_summary_table(connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.get_conn", connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.init_db", lambda: None)
    calls = _fake_llm(monkeypatch, evidence_id=evidence_id)
    feature = {
        "confirmed_facts": [{"statement": "政策事实", "evidence_ids": ["ev-1"]}],
        "effects": [{"direction": "positive", "statement": "可能支持需求", "evidence_ids": ["ev-1"]}],
    }
    monkeypatch.setattr(
        "app.knowledge.knowledge_summary.interpret_confirmed_relation",
        lambda relation_id, as_of: {"status": "generated", "feature_json": feature},
    )
    vault = tmp_path / "vault"
    vault.mkdir()

    first = build_knowledge_summary_patch_preview(
        relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-10"
    )
    accepted = accept_knowledge_summary_patch(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-10",
        change_set_id=first["change_set_id"],
        confirm_write=True,
    )
    summary_path = vault / next(
        item["path"] for item in first["operations"] if item["operation_type"] == "knowledge_summary_proposal"
    )
    old_content = summary_path.read_text(encoding="utf-8")

    feature["effects"] = [{"direction": "negative", "statement": "新增约束", "evidence_ids": ["ev-1"]}]
    revised = build_knowledge_summary_patch_preview(
        relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-11"
    )
    summary_operation = next(
        item for item in revised["operations"] if item["operation_type"] == "knowledge_summary_proposal"
    )
    assert revised["status"] == "previewed"
    assert summary_operation["action"] == "update"
    assert len(calls) == 2
    assert "existing_knowledge_page" in calls[-1].messages[1]["content"]
    assert "政策信息明确支持光伏对象的相关需求" in calls[-1].messages[1]["content"]

    updated = accept_knowledge_summary_patch(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-11",
        change_set_id=revised["change_set_id"],
        confirm_write=True,
    )
    assert updated["status"] == "accepted"
    assert summary_path.read_text(encoding="utf-8") != old_content
    rollback = rollback_knowledge_change_set(
        change_set_id=revised["change_set_id"],
        vault_path=str(vault),
        confirm_rollback=True,
    )
    assert rollback["status"] == "rolled_back"
    assert summary_path.read_text(encoding="utf-8") == old_content

    manual_note = "\n\n用户补充的研究笔记。\n"
    summary_path.write_text(old_content + manual_note, encoding="utf-8")
    feature["effects"] = [{"direction": "positive", "statement": "新增验证条件", "evidence_ids": ["ev-1"]}]
    protected = build_knowledge_summary_patch_preview(
        relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-12"
    )
    protected_operation = next(
        item for item in protected["operations"] if item["operation_type"] == "knowledge_summary_proposal"
    )
    assert protected["status"] == "conflicted"
    assert protected_operation["action"] == "conflict"
    assert manual_note in summary_path.read_text(encoding="utf-8")
    assert manual_note not in calls[-1].messages[1]["content"]


def test_knowledge_summary_patch_api_returns_structured_proposal(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    _add_summary_table(connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.get_conn", connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.init_db", lambda: None)
    _fake_llm(monkeypatch, evidence_id=evidence_id)
    vault = tmp_path / "vault"
    vault.mkdir()

    response = TestClient(app).post(
        "/api/v2/evidence/knowledge-summary-patch-preview",
        json={"relation_id": "rel-domain", "vault_path": str(vault), "as_of": "2026-09-10"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["data"]["knowledge_summary"]["proposal"]["research_questions"]
    stored = get_knowledge_change_set(body["data"]["change_set_id"], include_operations=True)
    assert stored is not None
    assert any(item["operation_type"] == "knowledge_summary_proposal" for item in stored["operations"])


def test_batch_knowledge_summaries_share_one_change_set_and_cache(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    _add_second_relation(connect, evidence_id)
    _add_summary_table(connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.get_conn", connect)
    monkeypatch.setattr("app.knowledge.knowledge_summary.init_db", lambda: None)
    calls = _fake_llm(monkeypatch, evidence_id=evidence_id)
    vault = tmp_path / "vault"
    vault.mkdir()

    first = build_knowledge_summary_patch_batch_preview(
        relation_ids=["rel-domain", "rel-chain"],
        vault_path=str(vault),
        as_of="2026-09-10",
    )
    assert first["status"] == "previewed"
    assert first["knowledge_summaries"]["summary_count"] == 2
    assert sum(item["operation_type"] == "knowledge_summary_proposal" for item in first["operations"]) == 2
    assert len(calls) == 2

    second = build_knowledge_summary_patch_batch_preview(
        relation_ids=["rel-chain", "rel-domain"],
        vault_path=str(vault),
        as_of="2026-09-10",
    )
    assert second["change_set_id"] == first["change_set_id"]
    assert len(calls) == 2

    accepted = accept_knowledge_summary_patch_batch(
        relation_ids=["rel-domain", "rel-chain"],
        vault_path=str(vault),
        as_of="2026-09-10",
        change_set_id=first["change_set_id"],
        confirm_write=True,
    )
    assert accepted["status"] == "accepted"
    assert sum("KnowledgeCards/" in path for path in accepted["written_paths"]) == 2
