import sqlite3

from app.evidence.repository import (
    get_evidence_relation_context,
    get_evidence_relation_stats,
    list_evidence_relations,
)


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "relation_history.db"

    def connect():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn

    conn = connect()
    conn.executescript(
        """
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
            created_at TEXT NOT NULL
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
        INSERT INTO evidence_relation_v2 VALUES
        ('rel-audited','ev-audited','fact','ev-audited','mentions','rule','[]',0.8,'rejected','2026-09-08',NULL,NULL,'2026-09-08T10:00:00+00:00'),
        ('rel-legacy','ev-legacy','fact','ev-legacy','mentions','rule','[]',0.8,'confirmed','2026-09-08',NULL,NULL,'2026-09-08T10:00:00+00:00');
        INSERT INTO evidence_relation_review_event_v2 VALUES
        ('rrev-candidate','rel-audited','candidate','2026-09-08T10:00:00+00:00','system','created',NULL,'2026-09-08T10:00:00+00:00'),
        ('rrev-confirmed','rel-audited','confirmed','2026-09-08T11:00:00+00:00','human','confirmed',NULL,'2026-09-08T11:00:00+00:00'),
        ('rrev-rejected','rel-audited','rejected','2026-09-10T01:00:00+00:00','human','rejected',NULL,'2026-09-10T01:00:00+00:00');
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.repository.get_conn", connect)
    monkeypatch.setattr("app.evidence.repository.init_db", lambda: None)


def test_strict_as_of_uses_audit_history_and_preserves_pre_revocation_visibility(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    before_rejection = list_evidence_relations(as_of="2026-09-09", review_status="confirmed")
    after_rejection = list_evidence_relations(as_of="2026-09-10", review_status="confirmed")

    assert [item["relation_id"] for item in before_rejection["relations"]] == ["rel-audited"]
    assert after_rejection["relations"] == []
    assert before_rejection["temporal_policy"] == "audit_event_strict"
    assert before_rejection["history_missing_count"] == 1


def test_strict_context_never_infers_history_from_current_projection(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    context = get_evidence_relation_context("rel-legacy", as_of="2026-09-09")

    assert context is not None
    assert context["relation"]["review_status"] == "history_missing"
    assert context["relation"]["review_history_available"] is False


def test_historical_stats_use_audit_projection_not_current_status(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    before_rejection = get_evidence_relation_stats(as_of="2026-09-09")
    after_rejection = get_evidence_relation_stats(as_of="2026-09-10")

    assert before_rejection["status_counts"] == {"confirmed": 1}
    assert after_rejection["status_counts"] == {"rejected": 1}
    assert before_rejection["temporal_policy"] == "audit_event_strict"
