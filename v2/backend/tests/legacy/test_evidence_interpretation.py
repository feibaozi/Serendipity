import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.evidence.interpretation import (
    interpret_confirmed_relation,
    materialize_missing_confirmed_interpretations,
    normalize_interpretation,
)
from app.evidence.repository import create_evidence_relation, review_evidence_relation, upsert_raw_evidence
from app.evidence import repository as evidence_repository
from app.evidence import interpretation as interpretation_service
from app.main import app


def test_impact_prompt_is_bounded_and_matches_mixed_effect_contract():
    from app.llm.prompts import get_prompt_contract

    contract = get_prompt_contract("impact_mechanism_v1")
    props = contract.output_schema["properties"]
    effect = props["effects"]["items"]["properties"]
    assert effect["direction"]["enum"] == ["positive", "negative"]
    assert effect["impact_strength"]["enum"] == [0, 0.25, 0.5, 0.75, 1]
    assert "cost" not in effect["transmission_stage"]["enum"]
    assert props["effects"]["maxItems"] == 4
    assert props["confirmed_facts"]["maxItems"] == 4
    assert contract.model["max_tokens"] == 6000
    assert contract.prompt_version == "impact_mechanism_v6"
    instructions = contract.system_prompt.split("每个 effect 只能包含", 1)[1].split("features 必须包含", 1)[0]
    assert "direction（positive/negative/neutral/mixed/uncertain 之一）" not in instructions


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "interpretation.db"

    def connect():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    conn = connect()
    conn.executescript(
        """
        CREATE TABLE raw_evidence_v2 (
            evidence_id TEXT PRIMARY KEY,
            evidence_type TEXT NOT NULL,
            source_provider TEXT NOT NULL,
            source_name TEXT,
            url TEXT,
            title TEXT,
            summary TEXT,
            published_at TEXT,
            fetched_at TEXT NOT NULL,
            content_hash TEXT,
            related_domain_ids_json TEXT NOT NULL DEFAULT '[]',
            related_themes_json TEXT NOT NULL DEFAULT '[]',
            related_chain_nodes_json TEXT NOT NULL DEFAULT '[]',
            related_stocks_json TEXT NOT NULL DEFAULT '[]',
            llm_extract_json TEXT,
            reliability_score REAL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE news_object_match_v2 (
            relation_id TEXT, match_result TEXT, processing_status TEXT, decided_at TEXT, schema_version TEXT
        );
        CREATE TABLE news_intake_state_v2 (
            news_id TEXT PRIMARY KEY, first_seen_at TEXT, lifecycle_status TEXT, expired_at TEXT
        );
        CREATE TABLE llm_task_run_v2 (
            task_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_type TEXT NOT NULL,
            domain_id TEXT,
            payload_hash TEXT NOT NULL,
            prompt_version TEXT NOT NULL DEFAULT 'legacy',
            schema_version TEXT NOT NULL DEFAULT 'legacy',
            model TEXT,
            key_slot TEXT,
            selection_reason TEXT,
            status TEXT NOT NULL DEFAULT 'queued',
            latency_ms INTEGER NOT NULL DEFAULT 0,
            error_category TEXT,
            error_text TEXT,
            output_text TEXT,
            output_json TEXT,
            input_hash TEXT,
            output_hash TEXT,
            cache_hit INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            finished_at TEXT
        );
        CREATE TABLE evidence_relation_v2 (
            relation_id TEXT PRIMARY KEY,
            evidence_id TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            relation_type TEXT NOT NULL,
            match_method TEXT NOT NULL,
            matched_terms_json TEXT NOT NULL DEFAULT '[]',
            confidence REAL NOT NULL DEFAULT 0,
            review_status TEXT NOT NULL DEFAULT 'candidate',
            valid_from TEXT,
            valid_to TEXT,
            task_run_id INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY(evidence_id) REFERENCES raw_evidence_v2(evidence_id),
            FOREIGN KEY(task_run_id) REFERENCES llm_task_run_v2(task_run_id)
        );
        CREATE TABLE evidence_relation_relevance_v2 (
            relation_id TEXT PRIMARY KEY,
            relevance_class TEXT NOT NULL,
            rule_version TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            evidence_terms_json TEXT NOT NULL DEFAULT '[]',
            evaluated_at TEXT NOT NULL
        );
        CREATE TABLE evidence_relation_review_event_v2 (
            review_event_id TEXT PRIMARY KEY,
            relation_id TEXT NOT NULL,
            review_status TEXT NOT NULL,
            effective_at TEXT NOT NULL,
            reviewer_kind TEXT NOT NULL,
            review_reason TEXT NOT NULL DEFAULT '',
            replacement_relation_id TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE text_interpretation_snapshot_v2 (
            snapshot_id TEXT PRIMARY KEY,
            relation_id TEXT NOT NULL,
            evidence_id TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            as_of TEXT,
            event_date TEXT,
            feature_json TEXT NOT NULL DEFAULT '{}',
            confidence REAL NOT NULL DEFAULT 0,
            uncertainty REAL NOT NULL DEFAULT 1,
            direction TEXT NOT NULL DEFAULT 'uncertain',
            transmission_stage TEXT NOT NULL DEFAULT 'unknown',
            evidence_quality TEXT NOT NULL DEFAULT 'unknown',
            review_status TEXT NOT NULL DEFAULT 'unreviewed',
            prompt_version TEXT NOT NULL,
            input_hash TEXT NOT NULL,
            output_hash TEXT,
            schema_version TEXT NOT NULL,
            status TEXT NOT NULL,
            source_evidence_ids_json TEXT NOT NULL DEFAULT '[]',
            task_run_id INTEGER,
            error_text TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (relation_id, prompt_version, input_hash),
            FOREIGN KEY (relation_id) REFERENCES evidence_relation_v2(relation_id),
            FOREIGN KEY (evidence_id) REFERENCES raw_evidence_v2(evidence_id),
            FOREIGN KEY (task_run_id) REFERENCES llm_task_run_v2(task_run_id)
        );
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.repository.get_conn", connect)
    monkeypatch.setattr("app.evidence.repository.init_db", lambda: None)
    monkeypatch.setattr("app.evidence.interpretation.get_conn", connect)
    monkeypatch.setattr("app.evidence.interpretation.init_db", lambda: None)
    monkeypatch.setattr(interpretation_service, "_now", lambda: "2026-09-10T11:00:00+00:00")


def _confirmed_relation(monkeypatch):
    evidence_id = upsert_raw_evidence(
        evidence_type="news",
        source_id="test/news",
        title="需求增加",
        summary="行业订单和需求出现积极变化。",
        published_at="2026-09-10",
        raw_payload={"title": "需求增加"},
    )
    conn = evidence_repository.get_conn()
    try:
        conn.execute(
            "UPDATE raw_evidence_v2 SET fetched_at='2026-09-10T09:00:00+08:00' WHERE evidence_id=?",
            (evidence_id,),
        )
        conn.commit()
    finally:
        conn.close()
    relation = create_evidence_relation(
        evidence_id=evidence_id,
        target_type="fact",
        target_id=evidence_id,
        relation_type="supports",
        matched_terms=["需求"],
        confidence=0.9,
    )
    reviewed = review_evidence_relation(relation["relation_id"], review_status="confirmed")
    _set_review_history_time(reviewed["relation_id"], "2026-09-09T01:00:00+00:00")
    return reviewed


def _set_review_history_time(relation_id: str, effective_at: str) -> None:
    conn = evidence_repository.get_conn()
    try:
        conn.execute("UPDATE evidence_relation_relevance_v2 SET evaluated_at=? WHERE relation_id=?",
                     (effective_at, relation_id))
        conn.execute(
            "UPDATE evidence_relation_v2 SET created_at='2026-09-08T00:00:00+00:00' WHERE relation_id=?",
            (relation_id,),
        )
        conn.execute(
            """
            UPDATE evidence_relation_review_event_v2
            SET effective_at='2026-09-08T01:00:00+00:00', created_at='2026-09-08T01:00:00+00:00'
            WHERE relation_id=? AND review_status='candidate'
            """,
            (relation_id,),
        )
        conn.execute(
            """
            UPDATE evidence_relation_review_event_v2
            SET effective_at=?, created_at=?
            WHERE relation_id=? AND review_status!='candidate'
            """,
            (effective_at, effective_at, relation_id),
        )
        conn.commit()
    finally:
        conn.close()


def _fake_llm(monkeypatch, calls, *, first_failure=False, event_identity=None):
    payload = {
        "confirmed_facts": [],
        "mechanism_hypotheses": [{"stage": "demand", "statement": "需求改善可能传导至产业链订单", "evidence_ids": [], "confidence": 0.7}],
        "unknowns_and_risks": [{"statement": "订单持续性仍需后续数据验证", "evidence_ids": []}],
        "effects": [
            {
                "direction": "positive",
                "mechanism": "需求传导",
                "statement": "需求改善可能提升产业链订单",
                "transmission_stage": "demand",
                "impact_scope": "产业链节点",
                "time_horizon": "short",
                "confidence": 0.7,
                "uncertainty": 0.3,
                "evidence_ids": [],
                "hypothesis": True,
            },
            {
                "direction": "negative",
                "mechanism": "供给约束",
                "statement": "供给瓶颈可能压缩后续交付",
                "transmission_stage": "supply",
                "impact_scope": "产业链节点",
                "time_horizon": "medium",
                "confidence": 0.55,
                "uncertainty": 0.45,
                "evidence_ids": [],
                "hypothesis": True,
            },
        ],
        "features": {
            "relevance": 0.9,
            "novelty": 0.6,
            "credibility": 0.8,
            "impact_scope": "fact",
            "persistence": 0.5,
            "direction": "positive",
            "transmission_stage": "demand",
            "evidence_quality": "medium",
            "time_horizon": "short",
        },
        "event_identity": event_identity,
        "confidence": 0.75,
        "uncertainty": 0.25,
    }

    class FakeTask:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FakeRouter:
        def run_task(self, task):
            calls.append(task.kwargs)
            if first_failure and len(calls) == 1:
                return {"status": "failed", "error_text": "temporary failure", "run_id": None}
            source = json.loads(task.kwargs["messages"][-1]["content"].split("\n", 1)[1])["evidence"]
            quote = source["summary"]
            response = {**payload, "confirmed_facts": [
                {"quote": quote, "evidence_ids": [source["evidence_id"]]}
            ]}
            return {"status": "success", "content": json.dumps(response, ensure_ascii=False), "run_id": None}

    monkeypatch.setattr(
        "app.evidence.interpretation.load_shared_router",
        lambda: (FakeTask, lambda: FakeRouter(), lambda value: value),
    )


def test_only_confirmed_relation_can_be_interpreted(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    evidence_id = upsert_raw_evidence(
        evidence_type="news", source_id="test/news", title="候选", summary="候选", raw_payload={}
    )
    relation = create_evidence_relation(
        evidence_id=evidence_id,
        target_type="fact",
        target_id=evidence_id,
        relation_type="mentions",
    )
    with pytest.raises(ValueError, match="only confirmed"):
        interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")


def test_interpretation_rejects_cutoff_before_confirmation(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    relation = _confirmed_relation(monkeypatch)
    _set_review_history_time(relation["relation_id"], "2026-09-20T01:00:00+00:00")

    with pytest.raises(ValueError, match="not historically confirmed.*2026-09-20"):
        interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")


@pytest.mark.parametrize("late_field", ["review", "decision", "publication"])
def test_interpretation_blocks_late_inputs_before_llm(tmp_path, monkeypatch, late_field):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    relation = _confirmed_relation(monkeypatch)
    conn = evidence_repository.get_conn()
    if late_field == "review":
        conn.execute("UPDATE evidence_relation_review_event_v2 SET created_at=? WHERE relation_id=? AND review_status='confirmed'",
                     ("2026-09-10T10:00:00.000001+00:00", relation["relation_id"]))
    elif late_field == "decision":
        conn.execute("UPDATE evidence_relation_relevance_v2 SET evaluated_at=? WHERE relation_id=?",
                     ("2026-09-10T10:00:00.000001+00:00", relation["relation_id"]))
    else:
        conn.execute("UPDATE raw_evidence_v2 SET published_at=? WHERE evidence_id=?",
                     ("2026-09-10T10:00:00.000001+08:00", relation["evidence_id"]))
    conn.commit()
    conn.close()
    with pytest.raises(ValueError):
        interpret_confirmed_relation(
            relation["relation_id"], as_of="2026-09-10", cutoff_at="2026-09-10T10:00:00+00:00",
            source_cutoff_at="2026-09-10T10:00:00+08:00",
        )
    assert calls == []


@pytest.mark.parametrize("late_field", ["review", "decision", "publication"])
def test_batch_discovery_skips_not_yet_visible_inputs_without_reporting_failure(tmp_path, monkeypatch, late_field):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    relation = _confirmed_relation(monkeypatch)
    conn = evidence_repository.get_conn()
    updates = {
        "review": "UPDATE evidence_relation_review_event_v2 SET created_at=? WHERE relation_id=? AND review_status='confirmed'",
        "decision": "UPDATE evidence_relation_relevance_v2 SET evaluated_at=? WHERE relation_id=?",
        "publication": "UPDATE raw_evidence_v2 SET published_at=? WHERE evidence_id=?",
    }
    conn.execute(updates[late_field], ("2026-09-10T10:00:00.000001+00:00",
                                     relation["evidence_id"] if late_field == "publication" else relation["relation_id"]))
    conn.commit()
    conn.close()
    report = materialize_missing_confirmed_interpretations(
        as_of="2026-09-10", cutoff_at="2026-09-10T10:00:00+00:00",
        source_cutoff_at="2026-09-10T10:00:00+00:00",
    )
    assert report["status"] == "normal_empty"
    assert report["llm_calls"] == 0 and calls == []


def test_interpretation_route_forwards_observation_date(monkeypatch):
    from app.api import evidence as evidence_api

    captured = {}
    def listing(**kwargs):
        captured.update(kwargs)
        return {"items": [], "total": 0}
    monkeypatch.setattr(evidence_api, "list_text_interpretations", listing)
    response = evidence_api.evidence_interpretations(
        relation_id=None, target_type=None, target_id=None, as_of="2026-09-10", limit=1, offset=0,
    )
    assert response.ok and captured["as_of"] == "2026-09-10"


def test_interpretation_list_filters_before_count_and_pagination(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    relation = _confirmed_relation(monkeypatch)
    interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    before = interpretation_service.list_text_interpretations(
        as_of="2026-09-10", cutoff_at="2026-09-10T10:00:00+00:00", limit=1,
    )
    after = interpretation_service.list_text_interpretations(
        as_of="2026-09-10", cutoff_at="2026-09-10T12:00:00+00:00", limit=1,
    )
    assert before["total"] == 0 and before["items"] == []
    assert after["total"] == 1 and len(after["items"]) == 1
    assert len(calls) == 1


def test_frozen_interpretation_cannot_be_read_before_actual_creation(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    relation = _confirmed_relation(monkeypatch)
    first = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10",
                                        cutoff_at="2026-09-10T12:00:00+00:00")
    with pytest.raises(ValueError, match="frozen interpretation is not available"):
        interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10",
                                     cutoff_at="2026-09-10T10:00:00+00:00")
    later = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10",
                                        cutoff_at="2026-09-10T12:00:00+00:00")
    assert later["snapshot_id"] == first["snapshot_id"] and later["cache_hit"]
    assert len(calls) == 1


def test_interpretation_is_structured_and_idempotent(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    relation = _confirmed_relation(monkeypatch)

    first = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    second = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")

    assert first["status"] == "generated"
    assert first["snapshot_id"] == second["snapshot_id"]
    assert first["feature_json"]["features"]["direction"] == "positive"
    assert first["feature_json"]["mechanism_hypotheses"][0]["hypothesis"] is True
    assert len(first["feature_json"]["effects"]) == 2
    assert {item["direction"] for item in first["feature_json"]["effects"]} == {"positive", "negative"}
    assert all(item["hypothesis"] is True for item in first["feature_json"]["effects"])
    assert first["confidence"] == 0.75
    assert first["feature_json"]["confirmed_facts"] == [{
        "statement": "行业订单和需求出现积极变化。", "quote": "行业订单和需求出现积极变化。",
        "evidence_ids": [relation["evidence_id"]],
    }]
    assert first["uncertainty"] == 0.25
    assert first["as_of"] == "2026-09-10"
    assert len(calls) == 1


def test_interpretation_reuses_the_first_successful_anchor_on_later_dates(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    relation = _confirmed_relation(monkeypatch)

    first = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    later = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-12")

    assert first["snapshot_id"] == later["snapshot_id"]
    assert later["as_of"] == "2026-09-10"
    assert later["cache_hit"] is True
    assert len(calls) == 1


def test_grounded_event_identity_is_saved_once_and_ungrounded_key_is_not_trusted(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    identity = {
        "subject": "甲公司", "event_date": "2026年9月1日", "material_fact": "签订10亿元订单",
        "quote": "甲公司于2026年9月1日签订10亿元订单。", "event_key": "model_invented_key",
    }
    _fake_llm(monkeypatch, calls, event_identity=identity)
    relation = _confirmed_relation(monkeypatch)
    conn = evidence_repository.get_conn()
    conn.execute("UPDATE raw_evidence_v2 SET summary=? WHERE evidence_id=?",
                 (identity["quote"], relation["evidence_id"]))
    conn.commit()
    conn.close()
    first = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    later = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-12")
    saved = first["feature_json"]["event_identity"]
    assert saved["event_key"] != "model_invented_key"
    assert saved["material_fact"] == identity["material_fact"]
    assert later["feature_json"]["event_identity"] == saved
    assert len(calls) == 1


def test_failed_interpretation_can_resume_later_and_freezes_first_success(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls, first_failure=True)
    relation = _confirmed_relation(monkeypatch)

    failed = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    assert failed["status"] == "failed"
    monkeypatch.setattr(interpretation_service, "_now", lambda: "2026-09-11T10:00:00+00:00")
    retried = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-11")
    later = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-12")

    assert retried["status"] == "generated"
    assert later["snapshot_id"] == retried["snapshot_id"] == failed["snapshot_id"]
    assert later["as_of"] == "2026-09-11"
    assert later["created_at"] == "2026-09-11T10:00:00+00:00"
    assert later["cache_hit"] is True
    assert interpretation_service.list_text_interpretations(
        relation_id=relation["relation_id"], as_of="2026-09-10",
    )["total"] == 0
    assert len(calls) == 2


def test_successful_retry_becomes_visible_only_at_success_time(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls, first_failure=True)
    relation = _confirmed_relation(monkeypatch)
    monkeypatch.setattr(interpretation_service, "_now", lambda: "2026-09-10T09:00:00+00:00")
    failed = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    assert failed["status"] == "failed"

    monkeypatch.setattr(interpretation_service, "_now", lambda: "2026-09-10T10:00:00+00:00")
    generated = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    assert generated["status"] == "generated"
    assert generated["created_at"] == "2026-09-10T10:00:00+00:00"
    before = interpretation_service.list_text_interpretations(
        relation_id=relation["relation_id"], as_of="2026-09-10",
        cutoff_at="2026-09-10T09:30:00+00:00",
    )
    after = interpretation_service.list_text_interpretations(
        relation_id=relation["relation_id"], as_of="2026-09-10",
        cutoff_at="2026-09-10T10:30:00+00:00",
    )
    assert before["total"] == 0
    assert after["total"] == 1
    monkeypatch.setattr(interpretation_service, "_now", lambda: "2026-09-10T11:00:00+00:00")
    repeated = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    assert repeated["created_at"] == generated["created_at"]
    assert len(calls) == 2


def test_daily_interpretation_pass_only_calls_once_per_confirmed_relation(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    relation = _confirmed_relation(monkeypatch)

    first = materialize_missing_confirmed_interpretations(
        as_of="2026-09-10",
    )
    second = materialize_missing_confirmed_interpretations(
        as_of="2026-09-10",
    )

    assert first["status"] == "passed"
    assert first["generated_count"] == 1
    assert first["llm_calls"] == 1
    assert second["status"] == "normal_empty"
    assert second["processed_count"] == 0
    assert len(calls) == 1
    assert relation["relation_id"]


def test_daily_interpretation_exhausts_more_than_one_hundred_and_keeps_failed_work_visible(tmp_path, monkeypatch):
    import app.evidence.interpretation as module
    _setup_db(tmp_path, monkeypatch)
    relation = _confirmed_relation(monkeypatch)
    conn = evidence_repository.get_conn()
    for number in range(102):
        identity = f"extra_{number:03}"
        conn.execute(
            "INSERT INTO evidence_relation_v2 SELECT ?, evidence_id,target_type,target_id,relation_type,"
            "match_method,matched_terms_json,confidence,review_status,valid_from,valid_to,task_run_id,created_at "
            "FROM evidence_relation_v2 WHERE relation_id=?", (identity, relation["relation_id"]))
        conn.execute(
            "INSERT INTO evidence_relation_relevance_v2 SELECT ?, relevance_class,rule_version,reason_code,"
            "evidence_terms_json,evaluated_at FROM evidence_relation_relevance_v2 WHERE relation_id=?",
            (identity, relation["relation_id"]))
        conn.execute(
            "INSERT INTO evidence_relation_review_event_v2 VALUES (?,?,'confirmed','2026-09-09T01:00:00+00:00',"
            "'system','fixture',NULL,'2026-09-09T01:00:00+00:00')", (f"review_{identity}", identity))
    conn.commit()
    conn.close()
    calls = []
    _fake_llm(monkeypatch, calls)
    original = module.interpret_confirmed_relation

    def one_blocked(identity, **kwargs):
        if identity == "extra_050":
            raise ValueError("insufficient source")
        return original(identity, **kwargs)

    monkeypatch.setattr(module, "interpret_confirmed_relation", one_blocked)
    first = materialize_missing_confirmed_interpretations(as_of="2026-09-10")
    assert first["requested_count"] == first["processed_count"] == 103
    assert first["generated_count"] == 102 and first["blocked_count"] == 1
    assert first["status"] == "partial" and len(calls) == 102
    again = materialize_missing_confirmed_interpretations(as_of="2026-09-10")
    assert again["processed_count"] == 1 and again["status"] == "partial"
    assert len(calls) == 102


def test_daily_failed_interpretation_recovers_on_next_day(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    _confirmed_relation(monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls, first_failure=True)
    first = materialize_missing_confirmed_interpretations(as_of="2026-09-10")
    assert first["failed_count"] == 1
    monkeypatch.setattr(interpretation_service, "_now", lambda: "2026-09-11T10:00:00+00:00")
    later = materialize_missing_confirmed_interpretations(as_of="2026-09-11")
    assert later["status"] == "passed" and later["generated_count"] == 1
    assert later["llm_calls"] == 1 and len(calls) == 2
    repeated = materialize_missing_confirmed_interpretations(as_of="2026-09-12")
    assert repeated["status"] == "normal_empty"
    assert repeated["llm_calls"] == 0 and len(calls) == 2


def test_daily_interpretation_uses_review_state_at_observation_date(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    relation = _confirmed_relation(monkeypatch)
    _set_review_history_time(relation["relation_id"], "2026-09-11T09:00:00+00:00")

    result = materialize_missing_confirmed_interpretations(as_of="2026-09-10")

    assert result["status"] == "normal_empty"
    assert result["processed_count"] == 0
    assert calls == []


def test_interpretation_api_lists_and_generates(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    relation = _confirmed_relation(monkeypatch)
    client = TestClient(app)

    created = client.post(
        "/api/v2/evidence/interpretations",
        json={"relation_id": relation["relation_id"], "as_of": "2026-09-10"},
    )
    assert created.status_code == 200
    assert created.json()["data"]["status"] == "generated"

    listed = client.get("/api/v2/evidence/interpretations?relation_id=" + relation["relation_id"])
    assert listed.status_code == 200
    assert listed.json()["data"]["total"] == 1

    detail = client.get("/api/v2/evidence/interpretations/" + created.json()["data"]["snapshot_id"])
    assert detail.status_code == 200
    assert detail.json()["data"]["relation_id"] == relation["relation_id"]


def test_interpretation_api_requires_observation_cutoff(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    relation = _confirmed_relation(monkeypatch)
    client = TestClient(app)

    response = client.post(
        "/api/v2/evidence/interpretations",
        json={"relation_id": relation["relation_id"]},
    )

    assert response.status_code == 422


def test_interpretation_rejects_future_evidence_cutoff(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    evidence_id = upsert_raw_evidence(
        evidence_type="news",
        source_id="test/future-news",
        title="未来证据",
        summary="未来证据不能进入过去样本。",
        published_at="2026-09-14",
        raw_payload={},
    )
    relation = create_evidence_relation(
        evidence_id=evidence_id,
        target_type="fact",
        target_id=evidence_id,
        relation_type="mentions",
    )
    relation = review_evidence_relation(relation["relation_id"], review_status="confirmed")
    _set_review_history_time(relation["relation_id"], "2026-09-09T01:00:00+00:00")

    with pytest.raises(ValueError, match="future evidence"):
        interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")


def test_interpretation_rejects_future_observation_cutoff(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    relation = _confirmed_relation(monkeypatch)

    with pytest.raises(ValueError, match="as_of cannot be in the future"):
        interpret_confirmed_relation(relation["relation_id"], as_of="2099-01-01")


def test_multi_date_interpretation_sampling_endpoint_is_removed(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    relation = _confirmed_relation(monkeypatch)
    client = TestClient(app)

    response = client.post(
        "/api/v2/evidence/interpretations/history-sample",
        json={
            "relation_ids": [relation["relation_id"]],
            "as_of_dates": ["2026-09-10", "2026-09-11"],
        },
    )

    assert response.status_code == 404


def test_interpretation_rejects_final_investment_fields():
    with pytest.raises(ValueError, match="forbidden investment fields"):
        normalize_interpretation(
            {"final_investment_score": 99},
            relation={"target_type": "fact", "target_id": "ev_1"},
            evidence_id="ev_1",
            source_passages=(),
        )


def test_interpretation_requires_top_level_confidence_and_uncertainty():
    payload = {
        "confirmed_facts": [],
        "mechanism_hypotheses": [],
        "unknowns_and_risks": [],
        "features": {},
        "confidence": 0.8,
        "uncertainty": 0.2,
    }
    missing_confidence = dict(payload)
    missing_confidence.pop("confidence")
    with pytest.raises(ValueError, match="confidence"):
        normalize_interpretation(
            missing_confidence,
            relation={"target_type": "fact", "target_id": "ev_1"},
            evidence_id="ev_1",
            source_passages=(),
        )

    out_of_range = dict(payload)
    out_of_range["uncertainty"] = 1.1
    with pytest.raises(ValueError, match="uncertainty"):
        normalize_interpretation(
            out_of_range,
            relation={"target_type": "fact", "target_id": "ev_1"},
            evidence_id="ev_1",
            source_passages=(),
        )


def _fact_payload(facts):
    return {
        "confirmed_facts": facts, "mechanism_hypotheses": [], "unknowns_and_risks": [],
        "effects": [], "features": {}, "confidence": 0.8, "uncertainty": 0.2,
    }


@pytest.mark.parametrize("change", [None, "one_side", "missing_refs", "bool_confidence", "empty_mechanism", "missing_strength", "fabricated_quote"])
def test_mixed_interpretation_requires_explicit_grounded_two_sides(change):
    payload = _fact_payload([])
    payload["features"]["direction"] = "mixed"
    payload["effects"] = [{"direction": direction, "mechanism": direction, "statement": direction + " impact",
        "time_horizon": "short", "confidence": 0.8, "uncertainty": 0.2,
        "impact_strength": 0.75, "quote": "Solar",
        "evidence_ids": ["ev_1"], "hypothesis": True} for direction in ("positive", "negative")]
    if change == "one_side":
        payload["effects"].pop()
    elif change == "missing_refs":
        payload["effects"][0]["evidence_ids"] = []
    elif change == "bool_confidence":
        payload["effects"][0]["confidence"] = True
    elif change == "empty_mechanism":
        payload["effects"][0]["mechanism"] = ""
    elif change == "missing_strength":
        payload["effects"][0].pop("impact_strength")
    elif change == "fabricated_quote":
        payload["effects"][0]["quote"] = "fabricated"
    kwargs = {"relation": {"target_type": "domain", "target_id": "solar_pv"},
              "evidence_id": "ev_1", "source_passages": ("Solar demand and costs change",)}
    if change:
        with pytest.raises(ValueError):
            normalize_interpretation(payload, **kwargs)
    else:
        result = normalize_interpretation(payload, **kwargs)
        assert {effect["direction"] for effect in result["effects"]} == {"positive", "negative"}


@pytest.mark.parametrize("fact", [
    "价格上涨",
    {"quote": "", "evidence_ids": ["ev_1"]},
    {"statement": "利润将改善", "quote": "价格上涨", "evidence_ids": ["ev_1"]},
    {"quote": "价格上涨", "evidence_ids": []},
    {"quote": "价格上涨", "evidence_ids": ["ev_other"]},
    {"quote": "价格上涨", "evidence_ids": ["ev_1", "ev_other"]},
    {"quote": "产量翻倍", "evidence_ids": ["ev_1"]},
    {"quote": "价格上涨\n成本增加", "evidence_ids": ["ev_1"]},
    {"quote": "价格上涨", "evidence_ids": ["ev_1"], "verified": True},
    {"quote": "价" * 501, "evidence_ids": ["ev_1"]},
])
def test_fact_grounding_rejects_missing_inferred_foreign_or_stitched_quotes(fact):
    with pytest.raises(ValueError, match="confirmed_facts"):
        normalize_interpretation(
            _fact_payload([fact]), relation={"target_type": "domain", "target_id": "solar_pv"},
            evidence_id="ev_1", source_passages=("价格上涨", "成本增加", "价" * 501),
        )


def test_fact_extraction_is_not_limited_to_the_matching_quote():
    passages = ("光伏概念反弹", "多晶硅成交均价站上4万元/吨。")
    quote = passages[1]
    fact = {"statement": quote, "quote": quote, "evidence_ids": ["ev_1"]}
    result = normalize_interpretation(
        _fact_payload([{"quote": quote, "evidence_ids": ["ev_1"]}] * 2),
        relation={"target_type": "domain", "target_id": "solar_pv", "matched_terms": [passages[0]]},
        evidence_id="ev_1", source_passages=passages,
    )
    assert result["confirmed_facts"] == [fact]


def test_empty_facts_are_not_fabricated_and_overlong_fact_array_is_rejected():
    kwargs = {"relation": {"target_type": "domain", "target_id": "solar_pv"},
              "evidence_id": "ev_1", "source_passages": ()}
    assert normalize_interpretation(_fact_payload([]), **kwargs)["confirmed_facts"] == []
    with pytest.raises(ValueError, match="at most 12"):
        normalize_interpretation(_fact_payload([{}] * 13), **kwargs)


def test_invalid_facts_fail_before_freezing_and_can_retry_same_date(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    relation = _confirmed_relation(monkeypatch)
    calls = []
    _fake_llm(monkeypatch, calls)
    task_type, make_router, parser = interpretation_service.load_shared_router()

    class InvalidFactRouter:
        def run_task(self, task):
            calls.append(task.kwargs)
            return {"status": "success", "content": json.dumps(_fact_payload([
                {"quote": "利润翻倍", "evidence_ids": [relation["evidence_id"]]}
            ])), "run_id": None}

    monkeypatch.setattr("app.evidence.interpretation.load_shared_router",
                        lambda: (task_type, lambda: InvalidFactRouter(), parser))
    failed = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    assert failed["status"] == "failed"
    assert "one source field" in failed["error_text"]
    monkeypatch.setattr("app.evidence.interpretation.load_shared_router",
                        lambda: (task_type, make_router, parser))
    retried = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-10")
    later = interpret_confirmed_relation(relation["relation_id"], as_of="2026-09-11")
    assert retried["status"] == "generated"
    assert later["snapshot_id"] == retried["snapshot_id"] == failed["snapshot_id"]
    assert later["cache_hit"] is True
    assert len(calls) == 2
