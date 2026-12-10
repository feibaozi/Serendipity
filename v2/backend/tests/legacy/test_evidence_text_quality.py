from fastapi.testclient import TestClient

import sqlite3

from app.evidence.repository import get_evidence_text_quality_summary, upsert_raw_evidence
from app.evidence.text_quality import assess_text_quality
from app.main import app


def test_text_quality_distinguishes_four_levels():
    assert assess_text_quality("news_policy_article", source_article={"content": "正文"})["level"] == "full_text"
    assert assess_text_quality("news_policy_article", evidence_summary="摘要")["level"] == "summary_only"
    assert assess_text_quality("news_policy_article", source_article={"title": "标题"})["level"] == "metadata_only"
    assert assess_text_quality("market_snapshot", evidence_summary="数值") ["level"] == "not_applicable"


def test_text_quality_contract_api_is_read_only():
    response = TestClient(app).get("/api/v2/evidence/text-quality")
    assert response.status_code == 200
    assert "summary" in response.json()["data"]


def test_text_quality_summary_reads_existing_source_fields(tmp_path, monkeypatch):
    db_path = tmp_path / "evidence-text-quality.db"

    def connect():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn

    conn = connect()
    conn.executescript(
        """
        CREATE TABLE raw_evidence_v2 (
            evidence_id TEXT PRIMARY KEY, evidence_type TEXT NOT NULL,
            source_provider TEXT NOT NULL, source_name TEXT, url TEXT,
            title TEXT, summary TEXT, published_at TEXT, fetched_at TEXT NOT NULL,
            content_hash TEXT, related_domain_ids_json TEXT NOT NULL DEFAULT '[]',
            related_themes_json TEXT NOT NULL DEFAULT '[]',
            related_chain_nodes_json TEXT NOT NULL DEFAULT '[]',
            related_stocks_json TEXT NOT NULL DEFAULT '[]',
            llm_extract_json TEXT, reliability_score REAL, created_at TEXT NOT NULL
        );
        CREATE TABLE news_policy_raw_v2 (
            news_id TEXT PRIMARY KEY, published_at TEXT, event_date TEXT,
            title TEXT, summary TEXT, content TEXT, url TEXT, source TEXT,
            source_id TEXT, fetched_at TEXT
        );
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.repository.get_conn", connect)
    monkeypatch.setattr("app.evidence.repository.init_db", lambda: None)
    upsert_raw_evidence(
        evidence_type="news_policy_article",
        source_id="datahubco/news",
        title="摘要新闻",
        summary="摘要内容",
        llm_extract={"source_news_id": "news-summary"},
    )
    conn = connect()
    conn.execute("INSERT INTO news_policy_raw_v2 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 ("news-summary", "2026-09-01", "2026-09-01", "标题", "摘要", "", None, "来源", "datahubco/news", "2026-09-01"))
    conn.commit()
    conn.close()

    result = get_evidence_text_quality_summary(as_of="2026-09-30")
    assert result["summary"]["counts"]["summary_only"] == 1
