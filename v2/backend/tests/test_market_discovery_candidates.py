from __future__ import annotations

from pathlib import Path
import json

from app.db import connection
from app.db.connection import init_db
from app.market_discovery.candidates import (
    create_candidate_from_snapshot,
    create_candidate_from_snapshots,
    list_candidate_drafts,
)
from app.market_discovery.snapshots import persist_sector_anomaly_snapshot
from app.market_discovery.collaboration import (
    get_candidate_collaboration,
    govern_candidate,
    run_candidate_chat,
)
from app.market_discovery.candidate_validation import validate_candidate, validate_candidate_payload


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market-discovery-candidates.db")
    init_db()


def _snapshot(*, anomaly_score: float, capital_score: float | None = 68.0) -> dict:
    return {
        "trade_date": "2026-08-21",
        "sector_id": "sector-1",
        "sector_type": "concept",
        "sector_code": "BK001",
        "sector_name": "新能源板块",
        "profile_id": "market_confirmation",
        "anomaly_score": anomaly_score,
        "capital_score": capital_score,
        "cause_confidence": 65.0,
        "quality_status": "partial",
        "missing_items": [],
        "source_refs": [{"table": "sector_daily_v2", "trade_dates": ["2026-08-21"]}],
        "attribution": {
            "rule_version": "sector_attribution_rule_v1",
            "domain_matches": [
                {
                    "domain_id": "domain-a",
                    "domain_name": "新能源领域",
                    "match_type": "stock_overlap",
                    "nodes": [{"node_id": "node-battery", "name": "电池", "stock_overlap": ["000001"]}],
                }
            ],
            "evidence": [{"evidence_type": "news", "news_id": "news-1", "event_date": "2026-08-21", "stock_code": "000001"}],
            "missing_items": [],
        },
        "attribution_input_summary": {
            "target_member_count": 10,
            "linked_stock_count": 1,
            "mapped_domain_count": 1,
            "mapped_node_count": 1,
        },
        "future_data_used": False,
    }


def test_candidate_draft_is_idempotent_and_keeps_mapping(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    stored = persist_sector_anomaly_snapshot(_snapshot(anomaly_score=72), sector_id="sector-1")

    first = create_candidate_from_snapshot(stored["snapshot_id"])
    second = create_candidate_from_snapshot(stored["snapshot_id"])

    assert first["status"] == "draft"
    assert first["candidate_type"] == "candidate_theme"
    assert first["candidate_score"] is not None
    assert first["diffusion_score"] is not None
    assert first["write_action"] == "inserted"
    assert second["write_action"] == "updated"
    listed = list_candidate_drafts(trigger_date="2026-08-21")
    assert listed["count"] == 1
    assert listed["candidates"][0]["candidate"]["domain_matches"][0]["domain_id"] == "domain-a"
    assert listed["candidates"][0]["future_data_used"] is False


def test_candidate_below_signal_threshold_is_not_written(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    stored = persist_sector_anomaly_snapshot(_snapshot(anomaly_score=40, capital_score=None), sector_id="sector-1")

    result = create_candidate_from_snapshot(stored["snapshot_id"])

    assert result["status"] == "blocked"
    assert result["writes_performed"] is False
    assert "signal_score_below_candidate_threshold" in result["blocking_reasons"]
    assert list_candidate_drafts()["count"] == 0


def test_joint_candidate_merges_same_day_snapshots_idempotently(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first_snapshot = _snapshot(anomaly_score=72, capital_score=68)
    second_snapshot = _snapshot(anomaly_score=64, capital_score=62)
    second_snapshot.update(
        {
            "sector_id": "sector-2",
            "sector_code": "BK002",
            "sector_name": "液冷板块",
        }
    )
    first = persist_sector_anomaly_snapshot(first_snapshot, sector_id="sector-1")
    second = persist_sector_anomaly_snapshot(second_snapshot, sector_id="sector-2")

    result = create_candidate_from_snapshots([second["snapshot_id"], first["snapshot_id"]])
    repeated = create_candidate_from_snapshots([first["snapshot_id"], second["snapshot_id"]])

    assert result["status"] == "draft"
    assert result["candidate"]["candidate_mode"] == "joint"
    assert result["candidate"]["source_snapshot_ids"] == sorted([first["snapshot_id"], second["snapshot_id"]])
    assert len(result["candidate"]["diffusion_view"]["layers"]) == 4
    assert result["write_action"] == "inserted"
    assert repeated["write_action"] == "updated"
    assert list_candidate_drafts(trigger_date="2026-08-21")["count"] == 1


def test_joint_candidate_rejects_mixed_trade_dates_without_write(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first_snapshot = _snapshot(anomaly_score=72)
    second_snapshot = _snapshot(anomaly_score=72)
    second_snapshot["trade_date"] = "2026-08-22"
    first = persist_sector_anomaly_snapshot(first_snapshot, sector_id="sector-1")
    second = persist_sector_anomaly_snapshot(second_snapshot, sector_id="sector-2")

    result = create_candidate_from_snapshots([first["snapshot_id"], second["snapshot_id"]])

    assert result["status"] == "blocked"
    assert result["writes_performed"] is False
    assert "source_snapshot_trade_date_mismatch" in result["blocking_reasons"]
    assert list_candidate_drafts()["count"] == 0


class _FakeLLMTask:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class _FakeRouter:
    def __init__(self, content):
        self.content = content
        self.calls = []

    def run_task(self, task):
        self.calls.append(task)
        return {
            "status": "success",
            "content": self.content,
            "model": "fake-model",
            "key_slot": "agnes_primary",
            "selection_reason": "test",
        }


def _candidate_for_collaboration(monkeypatch, tmp_path, sector_id="sector-1"):
    _use_temp_db(monkeypatch, tmp_path)
    stored = persist_sector_anomaly_snapshot(_snapshot(anomaly_score=72), sector_id=sector_id)
    result = create_candidate_from_snapshot(stored["snapshot_id"])
    return result, stored


def test_candidate_collaboration_persists_turns_and_revisions(monkeypatch, tmp_path):
    result, stored = _candidate_for_collaboration(monkeypatch, tmp_path)
    source_ids = [stored["snapshot_id"]]
    proposed_chain = result["candidate"]["proposed_chain"]
    router = _FakeRouter(json.dumps({
        "candidate_type": "candidate_theme",
        "candidate_name": "新能源联合观察候选",
        "source_snapshot_ids": source_ids,
        "unknowns": ["待核验产业链位置"],
        "proposed_chain": proposed_chain,
    }, ensure_ascii=False))
    monkeypatch.setattr(
        "app.market_discovery.collaboration.load_shared_router",
        lambda: (_FakeLLMTask, lambda: router, lambda category: category),
    )

    first = run_candidate_chat(result["candidate_id"], "把候选名称改得更清晰，并保留待核验项")
    router.content = json.dumps({
        "candidate_type": "candidate_theme",
        "candidate_name": "新能源二次修订候选",
        "source_snapshot_ids": source_ids,
        "unknowns": ["待核验产业链位置"],
        "proposed_chain": proposed_chain,
    }, ensure_ascii=False)
    second = run_candidate_chat(result["candidate_id"], "继续保留来源证据，不增加未经确认的股票")

    assert first["status"] == "success"
    assert second["status"] == "success"
    assert len(router.calls) == 2
    collaboration = get_candidate_collaboration(result["candidate_id"])
    assert collaboration is not None
    assert collaboration["candidate"]["status"] == "in_review"
    assert collaboration["candidate"]["candidate_version"] == 3
    assert len(collaboration["messages"]) == 4
    assert len(collaboration["revisions"]) == 3
    assert len(collaboration["governance_events"]) == 2
    assert collaboration["validation"]["status"] == "passed"
    assert [item["revision_no"] for item in collaboration["revision_diffs"]] == [2, 1]
    assert collaboration["revision_diffs"][0]["compared_to_revision_no"] == 1
    assert "candidate_name" in [item["field"] for item in collaboration["revision_diffs"][0]["changed_fields"]]


def test_approved_candidate_with_missing_chain_can_enter_repair_mode(monkeypatch, tmp_path):
    result, stored = _candidate_for_collaboration(monkeypatch, tmp_path)
    payload = dict(result["candidate"])
    payload.pop("proposed_chain", None)
    conn = connection.get_conn()
    try:
        conn.execute(
            "UPDATE market_discovery_candidate_v2 SET candidate_json=? WHERE candidate_id=?",
            (json.dumps(payload, ensure_ascii=False), result["candidate_id"]),
        )
        conn.commit()
    finally:
        conn.close()
    approved = govern_candidate(result["candidate_id"], "approve")
    assert approved["to_status"] == "approved"
    source_ids = [stored["snapshot_id"]]
    router = _FakeRouter(json.dumps({
        "candidate_type": "candidate_theme",
        "candidate_name": "新能源产业链补全候选",
        "source_snapshot_ids": source_ids,
        "unknowns": ["待核验供给数据"],
        "proposed_chain": result["candidate"]["proposed_chain"],
    }, ensure_ascii=False))
    monkeypatch.setattr(
        "app.market_discovery.collaboration.load_shared_router",
        lambda: (_FakeLLMTask, lambda: router, lambda category: category),
    )

    repaired = run_candidate_chat(result["candidate_id"], "请补充完整 proposed_chain.layers，保留现有来源和评分。")

    assert repaired["status"] == "success"
    collaboration = get_candidate_collaboration(result["candidate_id"])
    assert collaboration is not None
    assert collaboration["candidate"]["status"] == "in_review"
    assert collaboration["candidate"]["candidate"]["proposed_chain"]["layers"]


def test_candidate_collaboration_blocks_invalid_llm_revision_but_keeps_user_message(monkeypatch, tmp_path):
    result, _ = _candidate_for_collaboration(monkeypatch, tmp_path)
    router = _FakeRouter(json.dumps({
        "candidate_type": "candidate_theme",
        "candidate_name": "不完整候选",
        "source_snapshot_ids": [],
        "unknowns": [],
    }, ensure_ascii=False))
    monkeypatch.setattr(
        "app.market_discovery.collaboration.load_shared_router",
        lambda: (_FakeLLMTask, lambda: router, lambda category: category),
    )

    response = run_candidate_chat(result["candidate_id"], "尝试修改候选")
    collaboration = get_candidate_collaboration(result["candidate_id"])

    assert response["status"] == "blocked"
    assert response["validation"]["reason"] == "source_snapshot_ids_changed"
    assert collaboration is not None
    assert collaboration["candidate"]["status"] == "draft"
    assert collaboration["candidate"]["candidate_version"] == 1
    assert len(collaboration["messages"]) == 1
    assert collaboration["revisions"] == []


def test_candidate_structure_validation_blocks_protected_field_change(monkeypatch, tmp_path):
    result, _ = _candidate_for_collaboration(monkeypatch, tmp_path)
    baseline = validate_candidate(result["candidate_id"])
    assert baseline is not None
    assert baseline["status"] == "passed"
    assert baseline["revision_diffs"] == []

    changed = dict(result["candidate"])
    changed["related_stock_codes"] = ["999999"]
    validation = validate_candidate_payload(result, changed)

    assert validation["status"] == "blocked"
    assert validation["immutable_fields_preserved"] is False
    assert any(item["field"] == "related_stock_codes" for item in validation["errors"])

    malformed = dict(result["candidate"])
    malformed["proposed_chain"] = {"nodes": [{}]}
    chain_validation = validate_candidate_payload(result, malformed)
    assert chain_validation["status"] == "blocked"
    assert any(item["code"] == "chain_layers_not_list" for item in chain_validation["errors"])


def test_candidate_governance_records_approve_and_reject_reason(monkeypatch, tmp_path):
    result, _ = _candidate_for_collaboration(monkeypatch, tmp_path)
    approved = govern_candidate(result["candidate_id"], "approve")

    assert approved["status"] == "success"
    assert approved["to_status"] == "approved"
    assert get_candidate_collaboration(result["candidate_id"])["candidate"]["status"] == "approved"

    result2, stored2 = _candidate_for_collaboration(monkeypatch, tmp_path, sector_id="sector-2")
    rejected = govern_candidate(result2["candidate_id"], "reject", "产业链映射证据不足")

    assert rejected["status"] == "success"
    assert rejected["to_status"] == "rejected"
    assert rejected["reason"] == "产业链映射证据不足"
    assert stored2["snapshot_id"]
