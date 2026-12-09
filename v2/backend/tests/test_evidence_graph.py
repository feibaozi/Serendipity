from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from app.evidence.repository import (
    create_evidence_relation,
    list_evidence_graph,
    upsert_raw_evidence,
)
from app.main import app


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "evidence-graph.db"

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
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.repository.get_conn", connect)
    monkeypatch.setattr("app.evidence.repository.init_db", lambda: None)
    return connect


def _evidence(*, title: str, source_news_id: str):
    return upsert_raw_evidence(
        evidence_type="news_policy_article",
        source_id="datahubco/news",
        title=title,
        summary=f"{title}摘要",
        published_at="2026-09-01T08:00:00+08:00",
        llm_extract={"source_news_id": source_news_id},
    )


def test_graph_returns_edges_and_lightweight_source_without_body(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(title="光伏政策", source_news_id="news-1")
    conn = connect()
    conn.execute(
        "INSERT INTO news_policy_raw_v2 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "news-1",
            "2026-09-01T08:00:00+08:00",
            "2026-09-01",
            "光伏政策",
            "原文摘要",
            "这是一段不应直接进入图谱响应的正文。",
            "https://example.test/news-1",
            "测试来源",
            "datahubco/news",
            "2026-09-01T09:00:00+08:00",
        ),
    )
    conn.commit()
    conn.close()
    create_evidence_relation(
        evidence_id=evidence_id,
        target_type="domain",
        target_id="solar_pv",
        relation_type="supports",
        confidence=0.9,
        valid_from="2026-09-01",
    )
    create_evidence_relation(
        evidence_id=evidence_id,
        target_type="chain_node",
        target_id="pv_power_conversion_storage",
        relation_type="demand",
        confidence=0.8,
        valid_from="2026-09-01",
    )

    result = list_evidence_graph(as_of="2026-09-30")

    assert result["total_count"] == 2
    assert result["edge_count"] == 2
    assert {node["node_id"] for node in result["nodes"]} == {
        "domain:solar_pv",
        "chain_node:pv_power_conversion_storage",
        f"evidence:{evidence_id}",
    }
    assert result["records"][0]["source_article"]["title"] == "光伏政策"
    assert "content" not in result["records"][0]["source_article"]
    assert result["records"][0]["text_quality"]["level"] == "full_text"
    assert result["temporal_policy"] == "as_of_strict"


def test_graph_excludes_future_validity_and_reports_truncation(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(title="未来资料", source_news_id="news-2")
    create_evidence_relation(
        evidence_id=evidence_id,
        target_type="domain",
        target_id="solar_pv",
        relation_type="mentions",
        valid_from="2026-10-04",
    )

    result = list_evidence_graph(as_of="2026-10-03")

    assert result["total_count"] == 0
    assert result["edge_count"] == 0
    assert result["nodes"] == []
    assert result["truncated"] is False


def test_graph_api_returns_read_only_contract(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(title="接口证据", source_news_id="news-3")
    create_evidence_relation(
        evidence_id=evidence_id,
        target_type="domain",
        target_id="solar_pv",
        relation_type="supports",
        valid_from="2026-09-01",
    )

    response = TestClient(app).get("/api/v2/evidence/graph?as_of=2026-09-30")

    assert response.status_code == 200
    assert response.json()["ok"] is True
    data = response.json()["data"]
    assert data["edge_count"] == 1
    assert data["records"][0]["evidence"]["title"] == "接口证据"
