from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.knowledge.vault_lint import scan_vault
from app.main import app


def _write_root_files(vault):
    for name in ("README.md", "SCHEMA.md", "index.md", "log.md"):
        (vault / name).write_text("# test\n", encoding="utf-8")


def _write_db(tmp_path, monkeypatch, evidence_id="ev-1", relation_id="rel-1"):
    project_root = tmp_path / "project"
    db_dir = project_root / "data"
    db_dir.mkdir(parents=True)
    db_path = db_dir / "serendipity_v2.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE raw_evidence_v2 (evidence_id TEXT PRIMARY KEY, evidence_type TEXT NOT NULL DEFAULT 'policy');
        CREATE TABLE news_object_match_v2 (relation_id TEXT, processing_status TEXT, match_result TEXT);
        CREATE TABLE evidence_relation_v2 (
            relation_id TEXT PRIMARY KEY,
            evidence_id TEXT NOT NULL,
            review_status TEXT NOT NULL
        );
        CREATE TABLE evidence_relation_relevance_v2 (
            relation_id TEXT PRIMARY KEY,
            relevance_class TEXT NOT NULL,
            rule_version TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            evidence_terms_json TEXT NOT NULL DEFAULT '[]',
            evaluated_at TEXT NOT NULL
        );
        """
    )
    conn.execute("INSERT INTO raw_evidence_v2 (evidence_id) VALUES (?)", (evidence_id,))
    conn.execute("INSERT INTO evidence_relation_v2 VALUES (?, ?, 'confirmed')", (relation_id, evidence_id))
    conn.execute(
        "INSERT INTO evidence_relation_relevance_v2 VALUES (?, 'direct', 'relation_relevance_v1', 'fixture_direct', '[]', '2026-09-10T00:00:00+00:00')",
        (relation_id,),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.knowledge.vault_lint.get_project_root", lambda: project_root)

    def connect():
        return sqlite3.connect(db_path)

    return connect


def _write_source(vault, *, evidence_id="ev-1", relation_id="rel-1", doc_id="source_ev-1"):
    source = vault / "01_Sources" / "Policy" / "2026" / "09" / "source.md"
    source.parent.mkdir(parents=True)
    source.write_text(
        "\n".join(
            [
                "---",
                f"doc_id: {doc_id}",
                "doc_type: source",
                f"evidence_id: {evidence_id}",
                f"relation_id: {relation_id}",
                "relation_status: confirmed",
                "source_id: test-source",
                "quality_status: summary_only",
                "sync_status: exported",
                "event_date: 2026-09-01",
                "---",
                "# 来源样本",
                "",
                "正文",
            ]
        ),
        encoding="utf-8",
    )
    return source


def test_vault_lint_passes_valid_source_and_does_not_write(tmp_path, monkeypatch):
    connect = _write_db(tmp_path, monkeypatch)
    vault = tmp_path / "vault"
    vault.mkdir()
    _write_root_files(vault)
    (vault / "01_Sources").mkdir()
    (vault / "01_Sources" / "README.md").write_text("# sources\n", encoding="utf-8")
    (vault / "index.md").write_text("[来源](01_Sources/README.md)\n", encoding="utf-8")
    source = _write_source(vault)
    before = source.read_text(encoding="utf-8")

    result = scan_vault(vault_path=str(vault), as_of="2026-09-10")

    assert result["status"] == "passed"
    assert result["read_only"] is True
    assert result["summary"]["source_page_count"] == 1
    assert result["summary"]["error_count"] == 0
    assert source.read_text(encoding="utf-8") == before


def test_vault_lint_reports_broken_link_and_duplicate_doc_id(tmp_path, monkeypatch):
    _write_db(tmp_path, monkeypatch)
    vault = tmp_path / "vault"
    vault.mkdir()
    _write_root_files(vault)
    (vault / "index.md").write_text("[失效链接](missing.md)\n", encoding="utf-8")
    _write_source(vault)
    duplicate = vault / "02_Knowledge" / "Domains" / "duplicate.md"
    duplicate.parent.mkdir(parents=True)
    duplicate.write_text("---\ndoc_id: source_ev-1\n---\n# duplicate\n", encoding="utf-8")

    result = scan_vault(vault_path=str(vault))
    categories = {item["category"] for item in result["findings"]}

    assert result["status"] == "blocked"
    assert "broken_link" in categories
    assert "duplicate_doc_id" in categories


def test_vault_lint_reports_missing_source_evidence(tmp_path, monkeypatch):
    _write_db(tmp_path, monkeypatch, evidence_id="ev-real", relation_id="rel-real")
    vault = tmp_path / "vault"
    vault.mkdir()
    _write_root_files(vault)
    _write_source(vault, evidence_id="ev-missing", relation_id="rel-missing")

    result = scan_vault(vault_path=str(vault))
    categories = {item["category"] for item in result["findings"]}

    assert result["status"] == "blocked"
    assert "source_evidence_missing" in categories
    assert "source_relation_missing" in categories


def test_vault_lint_validates_knowledge_root_markers(tmp_path, monkeypatch):
    _write_db(tmp_path, monkeypatch)
    vault = tmp_path / "vault"
    vault.mkdir()
    _write_root_files(vault)
    source = _write_source(vault)
    source_link = source.relative_to(vault).as_posix()
    (vault / "index.md").write_text(
        f"<!-- serendipity:index:ev-1 -->\n[ev-1]({source_link})\n",
        encoding="utf-8",
    )
    (vault / "log.md").write_text(
        f"<!-- serendipity:log:ev-1 -->\n- relation `rel-1` · evidence `ev-1` · [{source_link}]({source_link})\n",
        encoding="utf-8",
    )

    result = scan_vault(vault_path=str(vault))

    assert result["status"] == "passed"
    assert result["summary"]["root_evidence_marker_count"] == 2

    (vault / "log.md").write_text(
        "<!-- serendipity:log:ev-missing -->\n- relation `rel-missing`\n",
        encoding="utf-8",
    )
    broken = scan_vault(vault_path=str(vault))
    categories = {item["category"] for item in broken["findings"]}
    assert broken["status"] == "blocked"
    assert "root_evidence_missing" in categories
    assert "root_relation_missing" in categories


def test_vault_lint_accepts_frozen_indirect_news_knowledge(tmp_path, monkeypatch):
    connect = _write_db(tmp_path, monkeypatch)
    conn = connect()
    conn.execute("UPDATE raw_evidence_v2 SET evidence_type='news_policy_article'")
    conn.execute("INSERT INTO news_object_match_v2 VALUES ('rel-1', 'succeeded', 'indirect')")
    conn.execute("DELETE FROM evidence_relation_relevance_v2")
    conn.commit()
    conn.close()
    vault = tmp_path / "vault"
    vault.mkdir()
    _write_root_files(vault)
    _write_source(vault)
    card = vault / "02_Knowledge" / "card.md"
    card.parent.mkdir(parents=True)
    card.write_text("---\ndoc_id: indirect-card\ndoc_type: knowledge_summary_proposal\nrelation_id: rel-1\n---\n# Card\n",
                    encoding="utf-8")
    result = scan_vault(vault_path=str(vault))
    assert "stale_knowledge_summary_relation" not in {item["category"] for item in result["findings"]}
    assert "evidence_database_unavailable" not in {item["category"] for item in result["findings"]}


def test_vault_lint_excludes_review_archives_and_accepts_confirmed_context_relations(tmp_path, monkeypatch):
    connect = _write_db(tmp_path, monkeypatch)
    conn = connect()
    conn.execute(
        "UPDATE evidence_relation_relevance_v2 SET relevance_class='context' WHERE relation_id='rel-1'"
    )
    conn.commit()
    conn.close()
    vault = tmp_path / "vault"
    vault.mkdir()
    _write_root_files(vault)
    source = _write_source(vault)
    (vault / "log.md").write_text("- relation `rel-1`\n", encoding="utf-8")
    card = vault / "02_Knowledge" / "KnowledgeCards" / "Domains" / "solar_pv__rel-1.md"
    card.parent.mkdir(parents=True)
    card.write_text(
        "---\ndoc_id: summary-rel-1\ndoc_type: knowledge_summary_proposal\nrelation_id: rel-1\n---\n"
        "# Summary\n",
        encoding="utf-8",
    )
    snapshot = vault / "05_Review" / "Snapshots" / "kb-change" / "copy.md"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text(
        "---\ndoc_id: source_ev-1\nevidence_id: ev-1\n---\n[bad](missing.md)\n",
        encoding="utf-8",
    )

    result = scan_vault(vault_path=str(vault))
    categories = {item["category"] for item in result["findings"]}

    assert "source_relation_missing" not in categories
    assert "root_relation_missing" not in categories
    assert "broken_link" not in categories
    assert "duplicate_doc_id" not in categories
    assert "stale_knowledge_summary_relation" in categories
    assert result["summary"]["review_archive_file_count"] == 1
    assert result["summary"]["source_page_count"] == 1
    assert source.is_file()


def test_vault_lint_api_requires_absolute_existing_vault(tmp_path):
    response = TestClient(app).get("/api/v2/evidence/vault-lint", params={"vault_path": str(tmp_path / "missing")})

    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert "existing directory" in response.json()["error"]
