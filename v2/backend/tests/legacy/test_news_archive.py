import gzip
import json
from pathlib import Path

from app.data_history.news import list_news_records, upsert_news_records
from app.data_history.news_archive import archive_news_records, list_news_archive_index, read_archived_news
from app.db import connection
from app.evidence.repository import create_evidence_relation, upsert_raw_evidence


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "news-archive.db")


def _create_candidate_relation(news_id: str, *, title: str, published_at: str, url: str) -> None:
    evidence_id = upsert_raw_evidence(
        evidence_type="news_policy_article",
        source_id="fake/news",
        title=title,
        published_at=published_at,
        url=url,
        llm_extract={"source_news_id": news_id},
    )
    create_evidence_relation(
        evidence_id=evidence_id,
        target_type="domain",
        target_id="solar_pv",
        relation_type="mentions",
        match_method="rule",
        matched_terms=["光伏"],
        confidence=0.8,
        valid_from=published_at[:10],
    )


def test_news_archive_is_compressed_and_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    written = upsert_news_records(
        [
            {
                "published_at": "2026-08-01 09:00:00",
                "title": "归档测试",
                "summary": "摘要",
                "content": "正文",
                "url": "https://example.test/archive",
            }
        ],
        source_id="fake/news",
    )
    _create_candidate_relation(
        written["news_ids"][0],
        title="归档测试",
        published_at="2026-08-01 09:00:00",
        url="https://example.test/archive",
    )

    first = archive_news_records(
        news_ids=[written["news_ids"][0]],
        archive_root=tmp_path / "archive",
    )
    second = archive_news_records(
        news_ids=[written["news_ids"][0]],
        archive_root=tmp_path / "archive",
    )

    archive_file = tmp_path / "archive" / "news" / "2026" / "08" / "2026-08-01.jsonl.gz"
    assert first["status"] == "succeeded"
    assert first["archived_count"] == 1
    assert second["status"] == "unchanged"
    assert second["archived_count"] == 0
    assert archive_file.exists()
    with gzip.open(archive_file, "rt", encoding="utf-8") as handle:
        payload = json.loads(handle.readline())
    assert payload["news_id"] == written["news_ids"][0]
    assert payload["content_hash"].startswith("sha256:")
    assert len(list_news_archive_index(news_id=written["news_ids"][0])) == 1

    restored = read_archived_news(
        news_id=written["news_ids"][0],
        archive_root=tmp_path / "archive",
    )
    assert restored["status"] == "ready"
    assert restored["verified_count"] == 1
    assert restored["records"][0]["record"]["content"] == "正文"
    assert restored["verification_errors"] == []


def test_news_archive_can_be_selected_by_date(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    written = upsert_news_records(
        [
            {"published_at": "2026-08-01", "title": "归档一"},
            {"published_at": "2026-08-02", "title": "归档二"},
        ],
        source_id="fake/news",
    )
    row = next(
        item
        for item in list_news_records(
            start_date="2026-08-01", end_date="2026-08-02", source_id="fake/news", limit=10
        )
        if item["title"] == "归档一"
    )
    _create_candidate_relation(
        row["news_id"],
        title="归档一",
        published_at="2026-08-01",
        url="https://example.test/archive",
    )

    result = archive_news_records(
        start_date="2026-08-01",
        end_date="2026-08-01",
        archive_root=tmp_path / "archive",
    )

    assert result["selected_count"] == 1
    assert result["archived_count"] == 1
    assert result["files"] == ["archive://news/2026/08/2026-08-01.jsonl.gz"]
