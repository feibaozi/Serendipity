from __future__ import annotations

import json
from pathlib import Path

from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_discovery.attribution import build_attribution_context, calculate_sector_attribution
from app.market_universe.sectors import upsert_sector_membership_records


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market-discovery-attribution.db")
    init_db()


def _seed_member_and_evidence() -> None:
    upsert_sector_membership_records(
        [
            {
                "sector_type": "concept",
                "sector_code": "BK001",
                "sector_name": "新能源板块",
                "stock_code": "000001",
                "as_of_date": "2026-08-21",
            }
        ],
        source_id="test/membership",
        quality_status="verified",
    )
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2
                (news_id, published_at, event_date, title, summary, source,
                 source_id, fetched_at, quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "news-1",
                "2026-08-21T09:00:00+08:00",
                "2026-08-21",
                "新能源电池获支持",
                "产业订单增长，项目进入量产。",
                "新闻源A",
                "news-source-a",
                "2026-08-21T10:00:00+08:00",
                "passed",
            ),
        )
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2
                (news_id, published_at, event_date, title, summary, source,
                 source_id, fetched_at, quality_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "news-future",
                "2026-08-22T09:00:00+08:00",
                "2026-08-21",
                "新能源行业后续公告",
                "该消息在目标日之后发布。",
                "新闻源B",
                "news-source-b",
                "2026-08-22T10:00:00+08:00",
                "passed",
            ),
        )
        conn.execute(
            """
            INSERT INTO catalyst_event_v2
                (event_id, news_id, event_date, as_of, published_at,
                 event_type, direction, impact_scope, impact_score,
                 freshness_score, confidence, domain_id, chain_node_id,
                  stock_code, title, summary, source, source_id, features_json,
                  quality_status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "catalyst-1",
                "news-1",
                "2026-08-21",
                "2026-08-21T09:30:00+08:00",
                "2026-08-21T09:00:00+08:00",
                "order",
                "positive",
                "sector",
                80.0,
                90.0,
                85.0,
                "domain-a",
                "node-battery",
                "000001",
                "电池订单落地",
                "订单签约并进入量产。",
                "催化源B",
                "catalyst-source-b",
                json.dumps({
                    "formal_origin": "confirmed_evidence_relation_v1",
                    "evidence_relation_id": "rel-attribution-catalyst",
                    "base_impact_score": 80.0,
                }),
                "verified",
                "2026-08-21T10:00:00+08:00",
                "2026-08-21T10:00:00+08:00",
            ),
        )
        conn.execute(
            """
            INSERT INTO raw_evidence_v2
            (evidence_id, evidence_type, source_provider, fetched_at, created_at)
            VALUES ('ev-attribution-catalyst', 'news', 'test',
                    '2026-08-21T08:00:00+08:00', '2026-08-21T08:00:00+08:00')
            """
        )
        conn.execute(
            """
            INSERT INTO evidence_relation_v2
            (relation_id, evidence_id, target_type, target_id, relation_type, match_method,
             matched_terms_json, confidence, review_status, created_at)
            VALUES ('rel-attribution-catalyst', 'ev-attribution-catalyst', 'fact',
                    'ev-attribution-catalyst', 'mentions', 'human', '[]', 1, 'confirmed',
                    '2026-08-21T08:00:00+08:00')
            """
        )
        conn.execute(
            """
            INSERT INTO evidence_relation_review_event_v2
            (review_event_id, relation_id, review_status, effective_at, reviewer_kind,
             review_reason, created_at)
            VALUES ('rrev-attribution-catalyst', 'rel-attribution-catalyst', 'confirmed',
                    '2026-08-21T08:00:00+08:00', 'human', 'fixture',
                    '2026-08-21T08:00:00+08:00')
            """
        )
        conn.commit()
    finally:
        conn.close()


def test_attribution_maps_existing_domain_and_excludes_future_evidence(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_member_and_evidence()
    monkeypatch.setattr(
        "app.market_discovery.attribution._domain_relations",
        lambda: [
            {
                "domain_id": "domain-a",
                "domain_name": "新能源领域",
                "terms": ["新能源"],
                "nodes": [
                    {
                        "node_id": "node-battery",
                        "name": "电池",
                        "terms": ["电池"],
                        "stock_codes": ["000001"],
                    }
                ],
            }
        ],
    )

    context = build_attribution_context("2026-08-21")
    assert len(context["news"]) == 1
    result = calculate_sector_attribution(
        "2026-08-21",
        sector_type="concept",
        sector_code="BK001",
        sector_name="新能源板块",
        context=context,
    )

    assert result["status"] == "passed"
    assert result["cause_confidence"] is not None
    assert result["input_summary"]["evidence_count"] == 2
    assert result["input_summary"]["mapped_domain_count"] == 1
    assert result["future_data_used"] is False
    assert all(item["news_id"] != "news-future" for item in result["evidence"])


def test_attribution_without_target_date_evidence_is_blocked(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_sector_membership_records(
        [
            {
                "sector_type": "concept",
                "sector_code": "BK002",
                "sector_name": "无证据板块",
                "stock_code": "000002",
                "as_of_date": "2026-08-21",
            }
        ],
        source_id="test/membership",
        quality_status="verified",
    )

    result = calculate_sector_attribution(
        "2026-08-21",
        sector_type="concept",
        sector_code="BK002",
        sector_name="无证据板块",
        context={"news": [], "catalysts": [], "domains": []},
    )

    assert result["status"] == "blocked"
    assert result["cause_confidence"] is None
    assert "target_date_news_or_catalyst_evidence_missing" in result["missing_items"]
    assert result["future_data_used"] is False
