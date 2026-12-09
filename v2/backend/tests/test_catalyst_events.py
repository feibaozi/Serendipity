from pathlib import Path

from fastapi.testclient import TestClient

from app.catalysts import service as catalyst_service
from app.catalysts.effects import FORMAL_CATALYST_ORIGIN
from app.catalysts.repository import (
    get_catalyst_event_quality,
    list_catalyst_events,
    persist_catalyst_events,
)
from app.db import connection
from app.db.connection import get_conn
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "catalyst.db")


def _seed_confirmed_relation() -> None:
    connection.init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO raw_evidence_v2
            (evidence_id, evidence_type, source_provider, fetched_at, created_at)
            VALUES ('ev-repository-test', 'news', 'test', '2026-08-14T00:00:00+00:00', '2026-08-14T00:00:00+00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO evidence_relation_v2
            (relation_id, evidence_id, target_type, target_id, relation_type, match_method,
             matched_terms_json, confidence, review_status, created_at)
            VALUES ('rel-repository-test', 'ev-repository-test', 'fact', 'ev-repository-test', 'mentions',
                    'human', '[]', 1, 'confirmed', '2026-08-14T00:00:00+00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO evidence_relation_review_event_v2
            (review_event_id, relation_id, review_status, effective_at, reviewer_kind, review_reason, created_at)
            VALUES ('rrev-repository-test', 'rel-repository-test', 'confirmed', '2026-08-14T00:00:00+00:00',
                    'human', 'fixture', '2026-08-14T00:00:00+00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO evidence_relation_relevance_v2
            (relation_id, relevance_class, rule_version, reason_code, evidence_terms_json, evaluated_at)
            VALUES ('rel-repository-test', 'direct', 'relation_relevance_v1', 'fixture_direct', '[]', '2026-08-14T00:00:00+00:00')
            """
        )
        conn.commit()
    finally:
        conn.close()


def _relation_map(_domain_id: str):
    return {
        "domain_id": "solar_pv",
        "domain_terms": ["光伏"],
        "nodes": [
            {
                "node_id": "liquid_cooling",
                "name": "液冷系统",
                "terms": ["液冷系统", "液冷"],
                "stock_codes": ["300750"],
                "stock_names": [],
            }
        ],
    }


def _record():
    return {
        "published_at": "2026-08-14 09:30:00",
        "event_date": "2026-08-14",
        "title": "光伏液冷系统获得重大订单，政策支持产业升级",
        "summary": "公司公告签署订单。",
        "url": "https://example.test/news/1",
        "source": "公告",
        "source_id": "fake/news",
        "stock_code": "300750.SZ",
        "stock_name": "示例公司",
        "news_id": "news-1",
    }


def _formal_event() -> dict:
    return {
        "event_id": "cevr-repository-test",
        "news_id": "news-1",
        "event_date": "2026-08-14",
        "event_time": "2026-08-14T09:30:00+08:00",
        "as_of": "2026-08-15T23:59:59+08:00",
        "published_at": "2026-08-14T09:30:00+08:00",
        "event_type": "policy",
        "direction": "positive",
        "impact_scope": "theme",
        "impact_score": 83.0,
        "freshness_score": 100.0,
        "confidence": 88.0,
        "domain_id": "solar_pv",
        "theme_id": "liquid_cooling",
        "chain_node_id": "liquid_cooling",
        "stock_code": "300750",
        "stock_name": "示例公司",
        "title": "光伏液冷系统获得重大订单，政策支持产业升级",
        "summary": "公司公告签署订单。",
        "source": "公告",
        "source_id": "fake/news",
        "url": "https://example.test/news/1",
        "matched_terms": ["光伏", "液冷"],
        "evidence_refs": [{"type": "evidence_relation_v2", "relation_id": "rel-repository-test"}],
        "features": {
            "formal_origin": FORMAL_CATALYST_ORIGIN,
            "evidence_relation_id": "rel-repository-test",
            "base_impact_score": 83.0,
        },
        "quality_status": "passed",
    }


def test_news_relation_matching_is_deterministic(monkeypatch):
    monkeypatch.setattr(catalyst_service, "_domain_relation_map", _relation_map)
    relations = catalyst_service.match_news_relations(_record(), domain_id="solar_pv")

    assert len(relations) == 1
    assert relations[0]["domain_id"] == "solar_pv"
    assert relations[0]["theme_id"] == "liquid_cooling"
    assert relations[0]["chain_node_id"] == "liquid_cooling"


def test_domain_relation_matching_skips_unrelated_news(monkeypatch):
    monkeypatch.setattr(catalyst_service, "_domain_relation_map", _relation_map)
    record = {
        **_record(),
        "title": "宏观市场日常资讯",
        "summary": "与该领域无关。",
        "stock_code": None,
    }

    relations = catalyst_service.match_news_relations(record, domain_id="solar_pv")

    assert relations == []


def test_risk_language_has_priority_over_generic_policy_terms(monkeypatch):
    event_type, _ = catalyst_service._event_type("监管处罚导致公司业绩下滑")
    direction, _, _ = catalyst_service._direction("监管处罚导致公司业绩下滑")

    assert event_type == "risk"
    assert direction == "negative"


def test_catalyst_repository_is_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_confirmed_relation()
    event = _formal_event()

    first = persist_catalyst_events([event])
    second = persist_catalyst_events([event])
    rows = list_catalyst_events(domain_id="solar_pv")
    quality = get_catalyst_event_quality(domain_id="solar_pv")

    assert first["written_count"] == 1
    assert second["written_count"] == 1
    assert len(rows) == 1
    assert quality["row_count"] == 1
    assert quality["theme_count"] == 1
    assert rows[0]["base_impact_score"] == 83.0
    assert rows[0]["effective_impact_score"] <= 83.0


def test_catalyst_repository_hides_legacy_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    persist_catalyst_events([_formal_event()])
    conn = get_conn()
    try:
        conn.execute("UPDATE catalyst_event_v2 SET features_json='{}' WHERE event_id=?", ("cevr-repository-test",))
        conn.commit()
    finally:
        conn.close()

    assert list_catalyst_events(domain_id="solar_pv", as_of="2026-08-15") == []
    assert get_catalyst_event_quality(domain_id="solar_pv")["row_count"] == 0


def test_catalyst_visibility_tracks_relation_review_history(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_confirmed_relation()
    persist_catalyst_events([_formal_event()])
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO evidence_relation_review_event_v2
            (review_event_id, relation_id, review_status, effective_at, reviewer_kind, review_reason, created_at)
            VALUES ('rrev-repository-rejected', 'rel-repository-test', 'rejected',
                    '2026-08-16T00:00:00+00:00', 'human', 'source retracted', '2026-08-16T00:00:00+00:00')
            """
        )
        conn.execute(
            "UPDATE evidence_relation_v2 SET review_status='rejected' WHERE relation_id='rel-repository-test'"
        )
        conn.commit()
    finally:
        conn.close()

    before_rejection = list_catalyst_events(domain_id="solar_pv", as_of="2026-08-15")
    after_rejection = list_catalyst_events(domain_id="solar_pv", as_of="2026-08-17")

    assert len(before_rejection) == 1
    assert before_rejection[0]["features"]["relation_review_event_id"] == "rrev-repository-test"
    assert after_rejection == []


def test_saved_news_catalyst_exits_old_score_and_quality_counts(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_confirmed_relation()
    persist_catalyst_events([_formal_event()])
    conn = get_conn()
    conn.execute("UPDATE raw_evidence_v2 SET evidence_type='news_policy_article' WHERE evidence_id='ev-repository-test'")
    conn.commit()
    conn.close()
    assert list_catalyst_events(domain_id="solar_pv", as_of="2026-08-15") == []
    assert get_catalyst_event_quality(domain_id="solar_pv")["row_count"] == 0


def test_raw_news_materialization_endpoint_is_removed(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    materialized = client.post("/api/v2/news-policy/catalysts/materialize?domain_id=solar_pv&as_of=2026-08-15")

    assert materialized.status_code == 404
    assert not hasattr(catalyst_service, "build_catalyst_events")
