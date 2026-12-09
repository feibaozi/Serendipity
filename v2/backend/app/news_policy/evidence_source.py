"""Normalized news evidence pointers; source bodies remain in the fact table."""

from __future__ import annotations

from typing import Any

from app.db.connection import get_conn, init_db
from app.evidence.repository import upsert_raw_evidence


def upsert_news_evidence(article: dict[str, Any], *, relation_date: str) -> str:
    source_id = str(article["source_id"])
    news_id = str(article["news_id"])
    pointer = {"source_table": "news_policy_raw_v2", "news_id": news_id,
               "event_date": article.get("event_date"), "available_from": relation_date}
    return upsert_raw_evidence(
        evidence_type="news_policy_article", source_id=source_id,
        source_name=str(article.get("source") or source_id),
        title=str(article.get("title") or ""), summary=str(article.get("summary") or ""),
        published_at=article.get("published_at"), url=article.get("url"),
        related_domain_ids=[], related_themes=[], related_chain_nodes=[], related_stocks=[],
        llm_extract={"method": "news_source_pointer_v1", "source_news_id": news_id, **pointer},
        reliability_score=80.0, raw_payload=pointer,
    )


def find_news_evidence_id(article: dict[str, Any]) -> str | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT evidence_id FROM raw_evidence_v2 WHERE evidence_type='news_policy_article' "
            "AND source_provider=? AND CASE WHEN json_valid(llm_extract_json) "
            "THEN json_extract(llm_extract_json,'$.source_news_id') END=? "
            "ORDER BY created_at DESC LIMIT 1",
            (str(article["source_id"]).split("/", 1)[0], str(article["news_id"])),
        ).fetchone()
        return row["evidence_id"] if row else None
    finally:
        conn.close()
