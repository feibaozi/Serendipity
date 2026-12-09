from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from app.evidence.repository import upsert_raw_evidence
from app.knowledge.obsidian_source import build_obsidian_source_preview, export_obsidian_source
from app.main import app


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "obsidian-source-preview.db"

    def connect():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    from app.db import connection
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: db_path)
    connection.init_db()
    conn = connect()
    conn.executescript(
        """
        CREATE TRIGGER fixture_frozen_news_match
        AFTER INSERT ON evidence_relation_v2
        BEGIN
            INSERT INTO news_object_match_v2
            (news_id, target_type, target_id, processing_status, match_result, relation_id,
             input_hash, text_level, decided_at, model, prompt_version, schema_version, updated_at)
            VALUES (
                COALESCE((SELECT json_extract(llm_extract_json, '$.source_news_id')
                          FROM raw_evidence_v2 WHERE evidence_id=NEW.evidence_id), NEW.evidence_id),
                NEW.target_type, NEW.target_id, 'succeeded', 'direct', NEW.relation_id,
                'fixture-input', 'full_text', NEW.created_at, 'fixture', 'fixture',
                'news_object_match_schema_v1', NEW.created_at);
            INSERT INTO evidence_relation_review_event_v2
            (review_event_id, relation_id, review_status, effective_at, reviewer_kind, created_at)
            VALUES (NEW.relation_id, NEW.relation_id, NEW.review_status, NEW.created_at, 'human', NEW.created_at);
        END;
        CREATE TRIGGER fixture_direct_relation_relevance
        AFTER INSERT ON evidence_relation_v2
        WHEN NEW.review_status = 'confirmed'
        BEGIN
            INSERT OR REPLACE INTO evidence_relation_relevance_v2
            (relation_id, relevance_class, rule_version, reason_code, evidence_terms_json, evaluated_at)
            VALUES (NEW.relation_id, 'direct', 'relation_relevance_v1', 'fixture_direct', '[]', '2026-09-10T00:00:00+00:00');
        END;
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.repository.get_conn", connect)
    monkeypatch.setattr("app.evidence.repository.init_db", lambda: None)
    return connect


def _evidence(*, title: str, source_news_id: str | None = None):
    return upsert_raw_evidence(
        evidence_type="news_policy_article",
        source_id="datahubco/news",
        title=title,
        summary=f"{title}摘要",
        published_at="2026-09-10T08:00:00+08:00",
        llm_extract={"source_news_id": source_news_id} if source_news_id else {},
    )


def _insert_relation(connect, *, relation_id: str, evidence_id: str, status: str):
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
            "domain",
            "solar_pv",
            "supports",
            "human",
            '["光伏"]',
            0.95,
            status,
            "2026-09-10",
            "2026-09-10T09:00:00+08:00",
        ),
    )
    conn.commit()
    conn.close()


def _insert_article(connect, *, news_id: str, content: str, summary: str = "摘要"):
    from app.data_history.news import normalize_news_record, write_normalized_news_records

    row = normalize_news_record(
        {"published_at": "2026-09-10T08:00:00+08:00", "event_date": "2026-09-10",
         "title": "光伏政策支持", "summary": summary, "content": content,
         "url": "https://example.test/source", "source": "测试来源"},
        source_id="datahubco/news", fetched_at="2026-09-10T09:00:00+08:00",
    )
    # The fixture supplies the material identity referenced by its evidence.
    # Intake observations and lifecycle are written by the real transaction step.
    row["news_id"] = news_id
    with connect() as conn:
        write_normalized_news_records(conn, [row])


def test_full_text_preview_is_stable_and_read_only(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = upsert_raw_evidence(
        evidence_type="news_policy_article",
        source_id="datahubco/news",
        title="光伏政策支持",
        summary="光伏政策支持摘要",
        published_at="2026-09-10T08:00:00+08:00",
        related_themes=["theme_alpha", "None"],
        related_chain_nodes=["chain_alpha", "null"],
        llm_extract={"source_news_id": "news-full"},
    )
    _insert_article(connect, news_id="news-full", content="这是已保存的政策原文。")
    _insert_relation(connect, relation_id="rel-confirmed", evidence_id=evidence_id, status="confirmed")

    before = connect().execute("SELECT COUNT(*) FROM catalyst_event_v2").fetchone()[0]
    preview = build_obsidian_source_preview(relation_id="rel-confirmed", as_of="2026-09-10")
    after = connect().execute("SELECT COUNT(*) FROM catalyst_event_v2").fetchone()[0]

    assert preview["preview_only"] is True
    assert preview["write_performed"] is False
    assert preview["doc_id"] == f"source_{evidence_id}"
    assert preview["relative_path"].startswith("01_Sources/News/2026/09/")
    assert preview["frontmatter"]["relation_status"] == "confirmed"
    assert preview["frontmatter"]["theme_ids"] == ["theme_alpha"]
    assert preview["frontmatter"]["chain_node_ids"] == ["chain_alpha"]
    assert preview["text_quality"]["level"] == "full_text"
    assert "这是已保存的政策原文。" in preview["markdown"]
    assert "source_id:" in preview["markdown"]
    assert before == after == 0


def test_candidate_relation_cannot_generate_source_preview(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(title="候选政策", source_news_id="news-candidate")
    _insert_article(connect, news_id="news-candidate", content="候选正文")
    _insert_relation(connect, relation_id="rel-candidate", evidence_id=evidence_id, status="candidate")

    response = TestClient(app).get(
        "/api/v2/evidence/obsidian-source-preview?relation_id=rel-candidate"
    )

    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert "only confirmed" in response.json()["error"]


def test_summary_only_preview_does_not_promote_summary_to_body(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(title="摘要级政策", source_news_id="news-summary")
    _insert_article(connect, news_id="news-summary", content="", summary="只有摘要，没有正文")
    _insert_relation(connect, relation_id="rel-summary", evidence_id=evidence_id, status="confirmed")

    preview = build_obsidian_source_preview(relation_id="rel-summary", as_of="2026-09-10")

    assert preview["text_quality"]["level"] == "summary_only"
    assert "只有摘要，没有正文" in preview["markdown"]
    assert "当前来源未提供可读取的独立正文；本页不将摘要伪装为原文。" in preview["markdown"]


def test_future_source_is_not_visible_at_historical_cutoff(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(title="未来政策", source_news_id="news-future")
    _insert_article(connect, news_id="news-future", content="未来正文")
    _insert_relation(connect, relation_id="rel-future", evidence_id=evidence_id, status="confirmed")
    conn = connect()
    conn.execute(
        "UPDATE news_policy_raw_v2 SET published_at=?, event_date=? WHERE news_id=?",
        ("2026-09-11T08:00:00+08:00", "2026-09-11", "news-future"),
    )
    conn.commit()
    conn.close()

    response = TestClient(app).get(
        "/api/v2/evidence/obsidian-source-preview?relation_id=rel-future&as_of=2026-09-10"
    )

    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert "not visible" in response.json()["error"]


def test_export_is_idempotent_and_protects_manual_changes(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(title="可导出政策", source_news_id="news-export")
    _insert_article(connect, news_id="news-export", content="可导出的正文")
    _insert_relation(connect, relation_id="rel-export", evidence_id=evidence_id, status="confirmed")
    vault = tmp_path / "vault"
    vault.mkdir()

    first = export_obsidian_source(relation_id="rel-export", vault_path=str(vault))
    second = export_obsidian_source(relation_id="rel-export", vault_path=str(vault))
    target = vault / first["relative_path"]

    assert first["export_status"] == "created"
    assert first["preview_only"] is False
    assert first["write_performed"] is True
    assert first["frontmatter"]["sync_status"] == "exported"
    assert target.exists()
    assert second["export_status"] == "unchanged"
    assert second["write_performed"] is False

    target.write_text("人工修改", encoding="utf-8")
    conflict = TestClient(app).post(
        "/api/v2/evidence/obsidian-source-export",
        json={"relation_id": "rel-export", "vault_path": str(vault)},
    )
    assert conflict.status_code == 200
    assert conflict.json()["ok"] is False
    assert "different content" in conflict.json()["error"]

    updated = export_obsidian_source(relation_id="rel-export", vault_path=str(vault), overwrite=True)
    assert updated["export_status"] == "updated"
    assert updated["write_performed"] is True
    assert "可导出的正文" in target.read_text(encoding="utf-8")


def test_qdc_preview_keeps_version_metadata_and_unspecified_body(tmp_path, monkeypatch):
    from app.platform_data.news_import import initialize_news_intake, ingest_news
    connect = _setup_db(tmp_path, monkeypatch)
    with connect() as conn:
        initialize_news_intake(conn)
        ingest_news(conn, [dict(news_id='qdc-fixed', title='固定材料', body='供应方提供的正文片段。',
            source='fixture', publish_time='2026-09-10', publish_precision='day',
            available_time='2026-09-11', available_rule='next_day')],
            observed_at='2026-09-11T08:00:00+08:00', historical_backfill=True)
        news_id = conn.execute('SELECT news_id FROM qdc_news_current').fetchone()[0]
    evidence = _evidence(title='固定材料', source_news_id=news_id)
    _insert_relation(connect, relation_id='rel-qdc', evidence_id=evidence, status='confirmed')
    preview = build_obsidian_source_preview(relation_id='rel-qdc')
    assert preview['frontmatter']['publish_precision'] == 'day'
    assert preview['frontmatter']['published_at'] is None
    assert preview['frontmatter']['source_published_time'] == '2026-09-10'
    assert preview['frontmatter']['available_time'] == '2026-09-11'
    assert preview['frontmatter']['body_completeness'] == 'unspecified'
    assert preview['text_quality']['level'] == 'body_available'
    assert '完整性未确认' in preview['markdown']
    assert '供应方提供的正文片段。' in preview['markdown']
    assert preview['write_performed'] is False
    with connect() as conn:
        ingest_news(conn, [dict(news_id='qdc-fixed', title='固定材料', body='供应方提供的正文片段。',
            source='fixture', publish_time='2026-09-10T10:00:00+08:00', publish_precision='second',
            available_time='2026-09-11', available_rule='next_day')],
            observed_at='2026-09-12T08:00:00+08:00', historical_backfill=True)
        current = conn.execute('SELECT news_id FROM qdc_news_current').fetchone()[0]
    assert current != news_id
    historical = build_obsidian_source_preview(relation_id='rel-qdc')
    assert historical['frontmatter']['publish_precision'] == 'day'
    assert historical['frontmatter']['published_at'] is None
    import pytest
    with pytest.raises(ValueError, match='not visible'):
        build_obsidian_source_preview(relation_id='rel-qdc', as_of='2026-09-10')


def test_export_requires_an_absolute_existing_vault(tmp_path, monkeypatch):
    connect = _setup_db(tmp_path, monkeypatch)
    evidence_id = _evidence(title="路径校验", source_news_id="news-path")
    _insert_article(connect, news_id="news-path", content="正文")
    _insert_relation(connect, relation_id="rel-path", evidence_id=evidence_id, status="confirmed")

    response = TestClient(app).post(
        "/api/v2/evidence/obsidian-source-export",
        json={"relation_id": "rel-path", "vault_path": "relative-vault"},
    )

    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert "absolute path" in response.json()["error"]
