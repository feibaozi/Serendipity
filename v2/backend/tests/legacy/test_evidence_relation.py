import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.evidence.repository import (
    auto_confirm_rule_direct_relation,
    create_evidence_relation,
    get_evidence_relation,
    get_evidence_relation_context,
    get_evidence_relation_stats,
    list_evidence_relation_review_history,
    list_evidence_relations,
    review_evidence_relation,
    upsert_raw_evidence,
)
from app.evidence import repository as evidence_repository
from app.evidence.semantic_relevance import classify_relation_relevance
from app.main import app


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "relations.db"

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
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.repository.get_conn", connect)
    monkeypatch.setattr("app.evidence.repository.init_db", lambda: None)


def _evidence(monkeypatch, *, title="测试证据", terms=None):
    return upsert_raw_evidence(
        evidence_type="news",
        source_id="test/news",
        title=title,
        summary="summary",
        related_themes=terms or [],
        raw_payload={"title": title},
    )


def test_relation_is_idempotent_and_has_auditable_candidate_status(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    classifications = []

    def classify(**kwargs):
        classifications.append(kwargs)
        relevance_class = "direct" if len(classifications) == 1 else "unmatched"
        return {
            "relevance_class": relevance_class,
            "reason_code": "initial_classification",
            "evidence_terms": [],
            "rule_version": "test_v1",
        }

    monkeypatch.setattr(evidence_repository, "classify_relation_relevance", classify)
    evidence_id = _evidence(monkeypatch, terms=["theme_alpha"])

    first = create_evidence_relation(
        evidence_id=evidence_id,
        target_type="fact",
        target_id=evidence_id,
        relation_type="mentions",
        matched_terms=["alpha", "alpha"],
        confidence=0.8,
    )
    second = create_evidence_relation(
        evidence_id=evidence_id,
        target_type="fact",
        target_id=evidence_id,
        relation_type="mentions",
        matched_terms=["changed"],
        confidence=0.2,
    )

    assert first["relation_id"] == second["relation_id"]
    assert len(classifications) == 1
    assert second["relevance"]["relevance_class"] == "direct"
    assert second["review_status"] == "candidate"
    assert second["matched_terms"] == ["alpha"]
    assert get_evidence_relation(first["relation_id"])["confidence"] == 0.8
    history = list_evidence_relation_review_history(first["relation_id"])
    assert history["history_available"] is True
    assert [event["review_status"] for event in history["events"]] == ["candidate"]


def test_review_and_auto_confirmation_reuse_frozen_relevance(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    calls = []

    def classify(**kwargs):
        calls.append(kwargs)
        return {
            "relevance_class": "direct",
            "reason_code": "first_classification",
            "evidence_terms": ["先进封装"],
            "rule_version": "test_v1",
        }

    monkeypatch.setattr(evidence_repository, "classify_relation_relevance", classify)
    evidence_id = _evidence(monkeypatch, title="先进封装产能扩张")
    relation = create_evidence_relation(
        evidence_id=evidence_id,
        target_type="chain_node",
        target_id="advanced_packaging",
        relation_type="mentions",
        match_method="rule",
        matched_terms=["先进封装"],
    )
    human_review_relation = create_evidence_relation(
        evidence_id=evidence_id,
        target_type="score_factor",
        target_id="theme_score:component",
        relation_type="mentions",
        match_method="human",
        matched_terms=["先进封装"],
    )

    def unexpected_reclassification(**kwargs):
        pytest.fail("frozen relation relevance must not be reclassified")

    monkeypatch.setattr(evidence_repository, "classify_relation_relevance", unexpected_reclassification)
    result = auto_confirm_rule_direct_relation(relation["relation_id"])
    reviewed = review_evidence_relation(
        human_review_relation["relation_id"],
        review_status="confirmed",
    )

    assert result["auto_confirmed"] is True
    assert result["relevance"]["reason_code"] == "first_classification"
    assert reviewed["relevance"]["reason_code"] == "first_classification"
    assert len(calls) == 2


def test_relation_review_confirm_reject_and_supersede(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    first_evidence = _evidence(monkeypatch, title="first")
    second_evidence = _evidence(monkeypatch, title="second")
    first = create_evidence_relation(
        evidence_id=first_evidence,
        target_type="fact",
        target_id=first_evidence,
        relation_type="mentions",
    )
    second = create_evidence_relation(
        evidence_id=second_evidence,
        target_type="fact",
        target_id=second_evidence,
        relation_type="mentions",
    )

    confirmed = review_evidence_relation(first["relation_id"], review_status="confirmed")
    assert confirmed["review_status"] == "confirmed"
    review_evidence_relation(second["relation_id"], review_status="confirmed")
    superseded = review_evidence_relation(
        first["relation_id"],
        review_status="superseded",
        replacement_relation_id=second["relation_id"],
    )
    assert superseded["review_status"] == "superseded"

    rejected = review_evidence_relation(second["relation_id"], review_status="rejected")
    assert rejected["review_status"] == "rejected"
    with pytest.raises(ValueError, match="cannot transition"):
        review_evidence_relation(second["relation_id"], review_status="confirmed")


def test_relation_rejects_unresolvable_targets_and_unbound_llm_proposals(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(monkeypatch)

    with pytest.raises(ValueError, match="cannot be resolved"):
        create_evidence_relation(
            evidence_id=evidence_id,
            target_type="fact",
            target_id="ev_missing",
            relation_type="mentions",
        )
    with pytest.raises(ValueError, match="require task_run_id"):
        create_evidence_relation(
            evidence_id=evidence_id,
            target_type="fact",
            target_id=evidence_id,
            relation_type="mentions",
            match_method="llm_proposal",
        )


def test_relation_api_create_list_and_review(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(monkeypatch)
    client = TestClient(app)
    interpretation_calls = []
    monkeypatch.setattr(
        "app.api.evidence.interpret_confirmed_relation",
        lambda relation_id, **kwargs: interpretation_calls.append((relation_id, kwargs))
        or {"status": "generated", "snapshot_id": "tis_test"},
    )

    response = client.post(
        "/api/v2/evidence/relations",
        json={
            "evidence_id": evidence_id,
            "target_type": "fact",
            "target_id": evidence_id,
            "relation_type": "mentions",
            "confidence": 0.7,
        },
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    relation_id = response.json()["data"]["relation_id"]

    listed = client.get("/api/v2/evidence/relations?review_status=candidate")
    assert listed.json()["data"]["total_count"] == 1
    assert listed.json()["data"]["filters"]["match_method"] is None
    context = client.get(f"/api/v2/evidence/relations/{relation_id}/context")
    assert context.status_code == 200
    assert context.json()["data"]["relation"]["evidence_id"] == evidence_id
    assert context.json()["data"]["evidence"]["title"] == "测试证据"
    reviewed = client.post(
        f"/api/v2/evidence/relations/{relation_id}/review",
        json={"review_status": "confirmed"},
    )
    assert reviewed.json()["data"]["review_status"] == "confirmed"
    assert reviewed.json()["data"]["post_confirmation"] == {
        "status": "succeeded",
        "interpretation_status": "generated",
        "snapshot_id": "tis_test",
        "llm_calls": 1,
        "formal_score_impact": False,
    }
    assert interpretation_calls[0][0] == relation_id
    repeated = client.post(
        f"/api/v2/evidence/relations/{relation_id}/review",
        json={"review_status": "confirmed"},
    )
    assert "post_confirmation" not in repeated.json()["data"]
    assert len(interpretation_calls) == 1
    history = client.get(f"/api/v2/evidence/relations/{relation_id}/review-history")
    assert history.status_code == 200
    assert [event["review_status"] for event in history.json()["data"]["events"]] == ["candidate", "confirmed"]


def test_relation_context_and_match_method_filter(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(monkeypatch)
    relation = create_evidence_relation(
        evidence_id=evidence_id,
        target_type="fact",
        target_id=evidence_id,
        relation_type="mentions",
        match_method="rule",
        matched_terms=["原文片段"],
    )
    assert get_evidence_relation_context(relation["relation_id"])["evidence"]["title"] == "测试证据"
    assert list_evidence_relations(match_method="llm_proposal")["total_count"] == 0
    assert list_evidence_relations(match_method="rule")["total_count"] == 1


def test_semantic_relevance_separates_target_evidence_from_generic_context(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    direct_evidence = _evidence(monkeypatch, title="光伏组件出口政策改善")
    context_evidence = _evidence(monkeypatch, title="A股市场成交额回升")

    direct = create_evidence_relation(
        evidence_id=direct_evidence,
        target_type="domain",
        target_id="solar_pv",
        relation_type="supports",
        matched_terms=["光伏"],
    )
    context = create_evidence_relation(
        evidence_id=context_evidence,
        target_type="domain",
        target_id="solar_pv",
        relation_type="supports",
        matched_terms=["市场"],
    )

    assert direct["relevance"]["relevance_class"] == "direct"
    assert direct["formal_eligible"] is True
    assert context["relevance"]["relevance_class"] == "context"
    assert context["formal_eligible"] is False


def test_stock_name_is_a_target_specific_semantic_term():
    result = classify_relation_relevance(
        relation={
            "target_type": "stock",
            "target_id": "600499",
            "stock_name": "科达制造",
            "matched_terms": ["公司"],
        },
        evidence={"title": "科达制造披露海外订单进展", "summary": "公司订单取得进展。"},
    )

    assert result["relevance_class"] == "direct"
    assert "科达制造" in result["evidence_terms"]


def test_exact_rule_relation_can_be_system_confirmed_but_context_cannot(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    direct_evidence = _evidence(monkeypatch, title="先进封装产能扩张", terms=["advanced_packaging"])
    context_evidence = _evidence(monkeypatch, title="A股市场成交回升", terms=["advanced_packaging"])

    direct = create_evidence_relation(
        evidence_id=direct_evidence,
        target_type="chain_node",
        target_id="advanced_packaging",
        relation_type="mentions",
        match_method="rule",
        matched_terms=["先进封装"],
    )
    context = create_evidence_relation(
        evidence_id=context_evidence,
        target_type="chain_node",
        target_id="advanced_packaging",
        relation_type="mentions",
        match_method="rule",
        matched_terms=["市场"],
    )

    direct_result = auto_confirm_rule_direct_relation(direct["relation_id"])
    context_result = auto_confirm_rule_direct_relation(context["relation_id"])

    assert direct_result["auto_confirmed"] is True
    assert direct_result["relation"]["review_status"] == "confirmed"
    assert direct_result["relation"]["formal_eligible"] is True
    history = list_evidence_relation_review_history(direct["relation_id"])
    assert history["events"][-1]["reviewer_kind"] == "system"
    assert history["events"][-1]["review_reason"] == "rule_canonical_target_term_present"
    assert context_result["auto_confirmed"] is False
    assert context_result["reason_code"] == "relation_not_direct"
    assert get_evidence_relation(context["relation_id"])["review_status"] == "candidate"


def test_relation_stats_and_low_confidence_filter(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    low_evidence = _evidence(monkeypatch, title="低置信度")
    high_evidence = _evidence(monkeypatch, title="高置信度")
    create_evidence_relation(
        evidence_id=low_evidence,
        target_type="fact",
        target_id=low_evidence,
        relation_type="mentions",
        confidence=0.69,
    )
    create_evidence_relation(
        evidence_id=high_evidence,
        target_type="fact",
        target_id=high_evidence,
        relation_type="mentions",
        confidence=0.8,
    )

    stats = get_evidence_relation_stats(target_type="fact", match_method="rule")
    assert stats["total_count"] == 2
    assert stats["low_confidence_count"] == 1
    assert stats["status_counts"] == {"candidate": 2}
    assert stats["target_type_counts"] == {"fact": 2}

    low_rows = list_evidence_relations(
        target_type="fact",
        match_method="rule",
        confidence_lt=0.7,
    )
    assert low_rows["total_count"] == 1
    assert low_rows["relations"][0]["confidence"] == 0.69

    with pytest.raises(ValueError, match="confidence_lt"):
        list_evidence_relations(confidence_lt=1.1)


def test_relation_stats_api_returns_zero_for_empty_scope(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    client = TestClient(app)
    response = client.get("/api/v2/evidence/relations/stats?match_method=llm_proposal")
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["total_count"] == 0
    assert response.json()["data"]["low_confidence_count"] == 0
