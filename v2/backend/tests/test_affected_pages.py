from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from app.evidence.repository import upsert_raw_evidence
from app.knowledge.affected_pages import list_affected_pages
from app.main import app


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "affected-pages.db"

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
        CREATE TRIGGER fixture_direct_relation_relevance
        AFTER INSERT ON evidence_relation_v2
        WHEN NEW.review_status = 'confirmed'
        BEGIN
            INSERT OR REPLACE INTO evidence_relation_relevance_v2
            (relation_id, relevance_class, rule_version, reason_code, evidence_terms_json, evaluated_at)
            VALUES (NEW.relation_id, 'direct', 'relation_relevance_v1', 'fixture_direct', '[]', '2026-09-10T00:00:00+00:00');
        END;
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
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.repository.get_conn", connect)
    monkeypatch.setattr("app.evidence.repository.init_db", lambda: None)
    return connect


def _insert_relation(connect, *, relation_id: str, evidence_id: str, target_type: str, target_id: str, status: str, valid_from: str = "2026-09-01"):
    conn = connect()
    conn.execute(
        """
        INSERT INTO evidence_relation_v2
        (relation_id, evidence_id, target_type, target_id, relation_type,
         match_method, matched_terms_json, confidence, review_status, valid_from, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            relation_id,
            evidence_id,
            target_type,
            target_id,
            "supports",
            "human",
            '["测试"]',
            0.9,
            status,
            valid_from,
            "2026-09-01T09:00:00+08:00",
        ),
    )
    conn.commit()
    conn.close()


def _seed_source(connect):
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
        (
            "news-1",
            "2026-09-01T08:00:00+08:00",
            "2026-09-01",
            "光伏政策样本",
            "原文摘要",
            "原文正文",
            "https://example.test/news-1",
            "测试来源",
            "datahubco/news",
            "2026-09-01T09:00:00+08:00",
        ),
    )
    conn.commit()
    conn.close()
    return evidence_id


def test_affected_pages_groups_confirmed_targets_and_checks_vault(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed_source(connect)
    _insert_relation(connect, relation_id="rel-domain", evidence_id=evidence_id, target_type="domain", target_id="solar_pv", status="confirmed")
    _insert_relation(connect, relation_id="rel-theme", evidence_id=evidence_id, target_type="theme", target_id="solar_theme", status="confirmed")
    _insert_relation(connect, relation_id="rel-stock", evidence_id=evidence_id, target_type="stock", target_id="600000", status="confirmed")
    _insert_relation(connect, relation_id="rel-fact", evidence_id=evidence_id, target_type="fact", target_id=evidence_id, status="confirmed")

    vault = tmp_path / "vault"
    vault.mkdir()
    result = list_affected_pages(relation_id="rel-domain", vault_path=str(vault))

    assert result["status"] == "ready"
    assert result["counts"] == {"confirmed_relations": 4, "page_count": 3, "unmapped_count": 1}
    assert result["source_page"]["path_status"] == "missing"
    assert {item["page_type"] for item in result["pages"]} == {"domain", "theme", "stock"}
    stock_page = next(item for item in result["pages"] if item["page_type"] == "stock")
    assert stock_page["relative_path"] == "02_Knowledge/Stocks/600000.md"
    assert {item["target_type"] for item in result["unmapped_targets"]} == {"fact"}
    assert list(vault.rglob("*.md")) == []

    domain_page = vault / "02_Knowledge" / "Domains" / "solar_pv.md"
    domain_page.parent.mkdir(parents=True)
    domain_page.write_text("# 光伏\n", encoding="utf-8")
    refreshed = list_affected_pages(relation_id="rel-domain", vault_path=str(vault))
    domain = next(item for item in refreshed["pages"] if item["page_type"] == "domain")
    assert domain["path_status"] == "exists"
    assert domain["exists"] is True


def test_affected_pages_blocks_unconfirmed_relation(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed_source(connect)
    _insert_relation(connect, relation_id="rel-candidate", evidence_id=evidence_id, target_type="domain", target_id="solar_pv", status="candidate")

    result = list_affected_pages(relation_id="rel-candidate")

    assert result["status"] == "blocked"
    assert result["pages"] == []
    assert "confirmed" in result["reason"]


def test_affected_pages_api_respects_as_of(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _seed_source(connect)
    _insert_relation(connect, relation_id="rel-future", evidence_id=evidence_id, target_type="domain", target_id="solar_pv", status="confirmed", valid_from="2026-10-01")

    response = TestClient(app).get("/api/v2/evidence/affected-pages?relation_id=rel-future&as_of=2026-09-30")

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["status"] == "empty"
