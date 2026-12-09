from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from app.evidence.repository import upsert_raw_evidence
from app.knowledge.knowledge_patch import (
    accept_knowledge_patch,
    accept_knowledge_patch_batch,
    build_knowledge_patch_batch_preview,
    build_knowledge_patch_preview,
    reject_knowledge_patch,
)
from app.knowledge.knowledge_rollback import rollback_knowledge_change_set
from app.knowledge.change_set_repository import get_knowledge_change_set, register_knowledge_change_set
from app.knowledge.obsidian_source import build_obsidian_source_preview
from app.main import app


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "knowledge-patch.db"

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
            FOREIGN KEY(evidence_id) REFERENCES raw_evidence_v2(evidence_id)
        );
        CREATE TABLE evidence_relation_relevance_v2 (
            relation_id TEXT PRIMARY KEY,
            relevance_class TEXT NOT NULL,
            rule_version TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            evidence_terms_json TEXT NOT NULL DEFAULT '[]',
            evaluated_at TEXT NOT NULL
        );
        CREATE TABLE news_object_match_v2 (
            relation_id TEXT PRIMARY KEY,
            processing_status TEXT NOT NULL,
            match_result TEXT NOT NULL,
            schema_version TEXT NOT NULL,
            decided_at TEXT NOT NULL
        );
        CREATE TRIGGER fixture_frozen_news_match
        AFTER INSERT ON evidence_relation_v2
        BEGIN
            INSERT INTO news_object_match_v2 VALUES
            (NEW.relation_id, 'succeeded', 'direct', 'news_object_match_schema_v1', NEW.created_at);
        END;
        CREATE TRIGGER fixture_direct_relation_relevance
        AFTER INSERT ON evidence_relation_v2
        WHEN NEW.review_status = 'confirmed'
        BEGIN
            INSERT OR REPLACE INTO evidence_relation_relevance_v2
            (relation_id, relevance_class, rule_version, reason_code, evidence_terms_json, evaluated_at)
            VALUES (NEW.relation_id, 'direct', 'relation_relevance_v1', 'fixture_direct', '[]', '2026-09-10T00:00:00+00:00');
        END;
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
        CREATE TABLE news_policy_raw_v2 (
            news_id TEXT PRIMARY KEY,
            published_at TEXT,
            event_date TEXT,
            title TEXT,
            summary TEXT,
            content TEXT,
            url TEXT,
            source TEXT,
            source_id TEXT,
            fetched_at TEXT
        );
        CREATE TABLE news_intake_state_v2 (
            news_id TEXT PRIMARY KEY,
            source_id TEXT NOT NULL,
            first_seen_at TEXT NOT NULL,
            lifecycle_status TEXT NOT NULL DEFAULT 'active',
            expired_at TEXT,
            content_hash TEXT
        );
        CREATE TRIGGER fixture_news_intake
        AFTER INSERT ON news_policy_raw_v2
        BEGIN
            INSERT INTO news_intake_state_v2(news_id, source_id, first_seen_at)
            VALUES (NEW.news_id, COALESCE(NEW.source_id, 'fixture'), NEW.fetched_at);
        END;
        CREATE TABLE knowledge_change_set_v2 (
            change_set_id TEXT PRIMARY KEY,
            relation_id TEXT NOT NULL,
            evidence_id TEXT,
            vault_path TEXT NOT NULL,
            as_of TEXT,
            status TEXT NOT NULL,
            base_fingerprint TEXT NOT NULL,
            operation_count INTEGER NOT NULL DEFAULT 0,
            manifest_path TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            decided_at TEXT
        );
        CREATE TABLE knowledge_change_scope_v2 (
            change_set_id TEXT PRIMARY KEY,
            scope_type TEXT NOT NULL,
            relation_ids_json TEXT NOT NULL DEFAULT '[]',
            evidence_ids_json TEXT NOT NULL DEFAULT '[]',
            FOREIGN KEY(change_set_id) REFERENCES knowledge_change_set_v2(change_set_id)
        );
        CREATE TABLE knowledge_change_operation_v2 (
            change_set_id TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            operation_type TEXT NOT NULL,
            action TEXT NOT NULL,
            path TEXT NOT NULL,
            base_sha256 TEXT,
            proposed_sha256 TEXT,
            decision TEXT NOT NULL DEFAULT 'pending',
            PRIMARY KEY (change_set_id, operation_id),
            FOREIGN KEY(change_set_id) REFERENCES knowledge_change_set_v2(change_set_id)
        );
        CREATE TABLE knowledge_change_snapshot_v2 (
            change_set_id TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            snapshot_path TEXT,
            original_exists INTEGER NOT NULL DEFAULT 0,
            original_sha256 TEXT,
            accepted_sha256 TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (change_set_id, operation_id),
            FOREIGN KEY(change_set_id, operation_id)
                REFERENCES knowledge_change_operation_v2(change_set_id, operation_id)
        );
        CREATE TABLE knowledge_change_rollback_v2 (
            rollback_id TEXT PRIMARY KEY,
            change_set_id TEXT NOT NULL UNIQUE,
            vault_path TEXT NOT NULL,
            status TEXT NOT NULL,
            manifest_path TEXT,
            error_text TEXT NOT NULL DEFAULT '',
            requested_at TEXT NOT NULL,
            completed_at TEXT,
            FOREIGN KEY(change_set_id) REFERENCES knowledge_change_set_v2(change_set_id)
        );
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.repository.get_conn", connect)
    monkeypatch.setattr("app.evidence.repository.init_db", lambda: None)
    monkeypatch.setattr("app.knowledge.change_set_repository.get_conn", connect)
    monkeypatch.setattr("app.knowledge.change_set_repository.init_db", lambda: None)
    monkeypatch.setattr("app.knowledge.knowledge_rollback.get_conn", connect)
    monkeypatch.setattr("app.knowledge.knowledge_rollback.init_db", lambda: None)
    return connect


def _seed(connect, status="confirmed"):
    evidence_id = upsert_raw_evidence(
        evidence_type="news_policy_article",
        source_id="datahubco/news",
        title="光伏政策样本",
        summary="来源摘要",
        published_at="2026-09-01T08:00:00+08:00",
        llm_extract={"source_news_id": "news-1"},
    )
    conn = connect()
    conn.execute(
        "INSERT INTO news_policy_raw_v2 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("news-1", "2026-09-01T08:00:00+08:00", "2026-09-01", "光伏政策样本", "原文摘要", "原文正文", "https://example.test/news-1", "测试来源", "datahubco/news", "2026-09-01T09:00:00+08:00"),
    )
    conn.execute(
        """
        INSERT INTO evidence_relation_v2
        (relation_id, evidence_id, target_type, target_id, relation_type,
         match_method, matched_terms_json, confidence, review_status, valid_from, created_at)
        VALUES ('rel-domain', ?, 'domain', 'solar_pv', 'supports', 'human', '[\"光伏\"]', 0.9, ?, '2026-09-01', '2026-09-01T09:00:00+08:00')
        """,
        (evidence_id, status),
    )
    conn.execute(
        """
        INSERT INTO evidence_relation_review_event_v2
        (review_event_id, relation_id, review_status, effective_at, reviewer_kind, review_reason, created_at)
        VALUES ('review-rel-domain', 'rel-domain', ?, '2026-09-01T01:00:00+00:00', 'human', 'fixture', '2026-09-01T01:00:00+00:00')
        """,
        (status,),
    )
    conn.commit()
    conn.close()
    return evidence_id


def _add_second_relation(connect, evidence_id, status="confirmed"):
    conn = connect()
    conn.execute(
        """
        INSERT INTO evidence_relation_v2
        (relation_id, evidence_id, target_type, target_id, relation_type,
         match_method, matched_terms_json, confidence, review_status, valid_from, created_at)
        VALUES ('rel-chain', ?, 'chain_node', 'inverter', 'supports', 'human', '[\"逆变器\"]', 0.8, ?, '2026-09-01', '2026-09-01T09:00:00+08:00')
        """,
        (evidence_id, status),
    )
    conn.execute(
        """
        INSERT INTO evidence_relation_review_event_v2
        (review_event_id, relation_id, review_status, effective_at, reviewer_kind, review_reason, created_at)
        VALUES ('review-rel-chain', 'rel-chain', ?, '2026-09-01T01:00:00+00:00', 'human', 'fixture', '2026-09-01T01:00:00+00:00')
        """,
        (status,),
    )
    conn.commit()
    conn.close()


def test_knowledge_patch_preview_is_deterministic_and_non_writing(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()

    result = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-10")

    assert result["status"] == "previewed"
    assert result["preview_only"] is True
    assert result["write_performed"] is False
    assert result["change_set_id"].startswith("kb_change_")
    assert result["evidence_id"] == evidence_id
    assert {item["operation_type"] for item in result["operations"]} == {
        "source_page_sync",
        "knowledge_page_link",
        "vault_index_update",
        "vault_log_append",
    }
    assert result["counts"]["create_count"] == 3
    assert result["counts"]["link_proposal_count"] == 1
    assert result["counts"]["root_document_update_count"] == 2
    assert list(vault.rglob("*.md")) == []


def test_knowledge_patch_batch_merges_one_source_and_two_targets(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    _add_second_relation(connect, evidence_id)
    vault = tmp_path / "vault"
    vault.mkdir()

    result = build_knowledge_patch_batch_preview(
        relation_ids=["rel-domain", "rel-chain"],
        vault_path=str(vault),
        as_of="2026-09-10",
    )

    assert result["status"] == "previewed"
    assert result["scope_type"] == "relation_batch"
    assert result["relation_ids"] == ["rel-chain", "rel-domain"]
    assert result["evidence_ids"] == [evidence_id]
    assert result["counts"]["relation_count"] == 2
    assert result["counts"]["evidence_count"] == 1
    assert sum(item["operation_type"] == "source_page_sync" for item in result["operations"]) == 1
    assert sum(item["operation_type"] == "knowledge_page_link" for item in result["operations"]) == 2
    assert sum(item["operation_type"] == "vault_index_update" for item in result["operations"]) == 1
    assert sum(item["operation_type"] == "vault_log_append" for item in result["operations"]) == 1
    assert list(vault.rglob("*.md")) == []


def test_knowledge_patch_batch_accepts_and_rolls_back_as_one_set(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    _add_second_relation(connect, evidence_id)
    vault = tmp_path / "vault"
    vault.mkdir()

    preview = build_knowledge_patch_batch_preview(
        relation_ids=["rel-domain", "rel-chain"],
        vault_path=str(vault),
        as_of="2026-09-10",
    )
    result = accept_knowledge_patch_batch(
        relation_ids=["rel-domain", "rel-chain"],
        vault_path=str(vault),
        as_of="2026-09-10",
        change_set_id=preview["change_set_id"],
        confirm_write=True,
    )

    assert result["status"] == "accepted"
    assert result["write_performed"] is True
    assert len(result["written_paths"]) == 5
    stored = get_knowledge_change_set(preview["change_set_id"], include_operations=True)
    assert stored is not None
    assert stored["scope_type"] == "relation_batch"
    assert stored["relation_ids"] == ["rel-chain", "rel-domain"]
    assert stored["evidence_ids"] == [evidence_id]

    rollback = rollback_knowledge_change_set(
        change_set_id=preview["change_set_id"],
        vault_path=str(vault),
        confirm_rollback=True,
    )
    assert rollback["status"] == "rolled_back"
    assert list(vault.rglob("01_Sources/**/*.md")) == []


def test_knowledge_patch_resolves_stock_knowledge_page(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    conn = connect()
    conn.execute(
        "UPDATE evidence_relation_v2 SET target_type = 'stock', target_id = '600000' WHERE relation_id = 'rel-domain'"
    )
    conn.commit()
    conn.close()
    vault = tmp_path / "vault"
    vault.mkdir()

    result = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-10")

    assert result["status"] == "previewed"
    stock_operations = [
        item for item in result["operations"] if item["operation_type"] == "knowledge_page_link"
    ]
    assert len(stock_operations) == 1
    assert stock_operations[0]["path"] == "02_Knowledge/Stocks/600000.md"
    assert stock_operations[0]["target_type"] == "stock"


def test_knowledge_patch_marks_existing_source_conflict(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()
    preview = build_obsidian_source_preview(relation_id="rel-domain", as_of="2026-09-10")
    target = vault / preview["relative_path"]
    target.parent.mkdir(parents=True)
    target.write_text("# 用户已经编辑的内容\n", encoding="utf-8")

    result = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-10")

    assert result["status"] == "conflicted"
    assert result["counts"]["conflict_count"] == 1
    assert result["conflicts"][0]["path"] == preview["relative_path"]
    assert target.read_text(encoding="utf-8") == "# 用户已经编辑的内容\n"


def test_knowledge_patch_blocks_unconfirmed_relation(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect, status="candidate")
    vault = tmp_path / "vault"
    vault.mkdir()

    result = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault))

    assert result["status"] == "blocked"
    assert result["operations"] == []


def test_knowledge_patch_api(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()

    response = TestClient(app).post(
        "/api/v2/evidence/knowledge-patch-preview",
        json={"relation_id": "rel-domain", "vault_path": str(vault)},
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["status"] == "previewed"

    queue = TestClient(app).get("/api/v2/evidence/knowledge-change-sets?status=previewed")
    assert queue.status_code == 200
    assert queue.json()["data"]["total"] == 1
    assert queue.json()["data"]["items"][0]["relation_id"] == "rel-domain"


def test_knowledge_patch_batch_api(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    _add_second_relation(connect, evidence_id)
    vault = tmp_path / "vault"
    vault.mkdir()

    response = TestClient(app).post(
        "/api/v2/evidence/knowledge-batch-patch-preview",
        json={
            "relation_ids": ["rel-domain", "rel-chain"],
            "vault_path": str(vault),
            "as_of": "2026-09-10",
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["scope_type"] == "relation_batch"
    assert response.json()["data"]["counts"]["relation_count"] == 2
    queue = TestClient(app).get("/api/v2/evidence/knowledge-change-sets?status=previewed")
    assert queue.status_code == 200
    assert queue.json()["data"]["items"][0]["scope_type"] == "relation_batch"


def test_knowledge_patch_accept_api(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()
    preview = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault))

    response = TestClient(app).post(
        "/api/v2/evidence/knowledge-patch-accept",
        json={
            "relation_id": "rel-domain",
            "vault_path": str(vault),
            "change_set_id": preview["change_set_id"],
            "confirm_write": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["status"] == "accepted"
    assert response.json()["data"]["write_performed"] is True
    stored = get_knowledge_change_set(preview["change_set_id"], include_operations=True)
    assert stored is not None
    assert stored["status"] == "accepted"
    assert all("content" not in operation for operation in stored["operations"])


def test_knowledge_patch_rollback_api(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()
    preview = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault))

    accepted = TestClient(app).post(
        "/api/v2/evidence/knowledge-patch-accept",
        json={
            "relation_id": "rel-domain",
            "vault_path": str(vault),
            "change_set_id": preview["change_set_id"],
            "confirm_write": True,
        },
    )
    assert accepted.status_code == 200
    assert accepted.json()["data"]["status"] == "accepted"

    rolled_back = TestClient(app).post(
        "/api/v2/evidence/knowledge-patch-rollback",
        json={
            "change_set_id": preview["change_set_id"],
            "vault_path": str(vault),
            "confirm_rollback": True,
        },
    )
    assert rolled_back.status_code == 200
    assert rolled_back.json()["data"]["status"] == "rolled_back"


def test_knowledge_patch_accept_writes_pages_and_manifest(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()

    preview = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault), as_of="2026-09-10")
    result = accept_knowledge_patch(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-10",
        change_set_id=preview["change_set_id"],
        confirm_write=True,
    )

    assert result["status"] == "accepted"
    assert result["write_performed"] is True
    assert len(result["written_paths"]) == 4
    assert result["snapshot_paths"] == []
    conn = connect()
    assert conn.execute(
        "SELECT COUNT(*) FROM knowledge_change_snapshot_v2 WHERE change_set_id=?",
        (preview["change_set_id"],),
    ).fetchone()[0] == 4
    conn.close()
    assert (vault / preview["operations"][0]["path"]).is_file()
    domain_page = vault / "02_Knowledge" / "Domains" / "solar_pv.md"
    assert domain_page.is_file()
    assert "## 证据索引" in domain_page.read_text(encoding="utf-8")
    assert (vault / "index.md").is_file()
    assert evidence_id in (vault / "index.md").read_text(encoding="utf-8")
    assert (vault / "log.md").is_file()
    assert "rel-domain" in (vault / "log.md").read_text(encoding="utf-8")
    manifest = vault / result["manifest_path"]
    assert manifest.is_file()
    assert "status: accepted" in manifest.read_text(encoding="utf-8")

    repeated = accept_knowledge_patch(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of="2026-09-10",
        change_set_id=preview["change_set_id"],
        confirm_write=True,
    )
    assert repeated["status"] == "accepted"
    assert repeated["write_performed"] is False
    assert repeated["rollback_available"] is True


def test_knowledge_patch_reject_only_writes_audit_manifest(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()

    preview = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault))
    result = reject_knowledge_patch(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of=None,
        change_set_id=preview["change_set_id"],
    )

    assert result["status"] == "rejected"
    assert result["write_performed"] is False
    assert list(vault.rglob("01_Sources/**/*.md")) == []
    assert (vault / result["manifest_path"]).is_file()
    stored = get_knowledge_change_set(preview["change_set_id"], include_operations=True)
    assert stored is not None
    assert stored["status"] == "rejected"
    assert all(operation["decision"] == "rejected" for operation in stored["operations"])


def test_knowledge_patch_rollback_restores_existing_page_and_deletes_created_page(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()
    domain_page = vault / "02_Knowledge" / "Domains" / "solar_pv.md"
    domain_page.parent.mkdir(parents=True)
    original = "# 用户已有领域页\n\n## 证据索引\n"
    domain_page.write_text(original, encoding="utf-8")

    preview = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault))
    assert preview["status"] == "previewed"
    result = accept_knowledge_patch(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of=None,
        change_set_id=preview["change_set_id"],
        confirm_write=True,
    )
    rollback = rollback_knowledge_change_set(
        change_set_id=preview["change_set_id"],
        vault_path=str(vault),
        confirm_rollback=True,
    )

    assert result["status"] == "accepted"
    assert rollback["status"] == "rolled_back"
    assert domain_page.read_text(encoding="utf-8") == original
    assert list((vault / "01_Sources").rglob("*.md")) == []
    assert (vault / rollback["manifest_path"]).is_file()
    again = rollback_knowledge_change_set(
        change_set_id=preview["change_set_id"],
        vault_path=str(vault),
        confirm_rollback=True,
    )
    assert again["status"] == "rolled_back"
    assert again["idempotent"] is True


def test_knowledge_patch_rollback_refuses_user_modified_page(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()
    preview = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault))
    accept_knowledge_patch(
        relation_id="rel-domain",
        vault_path=str(vault),
        as_of=None,
        change_set_id=preview["change_set_id"],
        confirm_write=True,
    )
    domain_page = vault / "02_Knowledge" / "Domains" / "solar_pv.md"
    domain_page.write_text("# 用户后来修改\n", encoding="utf-8")

    rollback = rollback_knowledge_change_set(
        change_set_id=preview["change_set_id"],
        vault_path=str(vault),
        confirm_rollback=True,
    )

    assert rollback["status"] == "rollback_conflicted"
    assert rollback["write_performed"] is False
    assert domain_page.read_text(encoding="utf-8") == "# 用户后来修改\n"
    assert list((vault / "01_Sources").rglob("*.md"))


def test_knowledge_patch_accept_rejects_stale_preview(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    _seed(connect)
    vault = tmp_path / "vault"
    vault.mkdir()

    preview = build_knowledge_patch_preview(relation_id="rel-domain", vault_path=str(vault))
    register_knowledge_change_set(preview, str(vault))
    domain_page = vault / "02_Knowledge" / "Domains" / "solar_pv.md"
    domain_page.parent.mkdir(parents=True)
    domain_page.write_text("# 人工修改\n", encoding="utf-8")

    try:
        accept_knowledge_patch(
            relation_id="rel-domain",
            vault_path=str(vault),
            as_of=None,
            change_set_id=preview["change_set_id"],
            confirm_write=True,
        )
    except ValueError as exc:
        assert "已过期" in str(exc)
    else:
        raise AssertionError("stale preview must be rejected")
    stored = get_knowledge_change_set(preview["change_set_id"])
    assert stored is not None
    assert stored["status"] == "expired"
    assert not list(vault.rglob("01_Sources/**/*.md"))
    assert domain_page.read_text(encoding="utf-8") == "# 人工修改\n"
