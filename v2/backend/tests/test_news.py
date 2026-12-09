from app.data_history.news import normalize_news_record

import pytest
import sqlite3

from app.data_history.news import get_news_quality, list_news_records, upsert_news_records
from app.db import connection


def test_news_normalization_reads_chinese_url_alias():
    row = normalize_news_record(
        {"公告日期": "20260821", "公告标题": "测试公告", "公告类型": "测试", "网址": "https://example.com/a"},
        source_id="test/news",
    )
    assert row["url"] == "https://example.com/a"


def test_exact_text_merges_sources_and_preserves_first_observation(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "news.db")
    first = {"title": "Solar orders", "summary": "Orders rose", "content": "Full text",
             "published_at": "2026-09-01T09:00:00+08:00", "url": "https://a.test/news"}
    second = {**first, "published_at": "2026-09-01T01:00:00Z", "url": "https://b.test/news"}
    a = upsert_news_records([first], source_id="datahubco/news", fetched_at="2026-09-01T10:00:00+08:00")
    b = upsert_news_records([second], source_id="tushare_relay/news", fetched_at="2026-09-02T10:00:00+08:00")
    assert a["news_ids"] == b["news_ids"]
    rows = list_news_records(source_id="tushare_relay/news")
    assert len(rows) == 1
    assert rows[0]["fetched_at"] == "2026-09-01T10:00:00+08:00"
    assert rows[0]["first_seen_at"] == "2026-09-01T10:00:00+08:00"
    assert {item["url"] for item in rows[0]["source_observations"]} == {first["url"], second["url"]}
    assert get_news_quality()["source_count"] == 2
    upsert_news_records([second], source_id="tushare_relay/news", fetched_at="2026-09-03T10:00:00+08:00")
    row = list_news_records()[0]
    assert len(row["source_observations"]) == 2
    assert row["fetched_at"] == rows[0]["fetched_at"]
    observation = next(item for item in row["source_observations"] if item["source_id"] == "tushare_relay/news")
    assert observation["first_seen_at"] == "2026-09-02T10:00:00+08:00"
    assert observation["last_seen_at"] == "2026-09-03T10:00:00+08:00"


@pytest.mark.parametrize("change", [
    {"content": "Different fact"}, {"summary": "Different summary"}, {"title": "Similar title"},
    {"published_at": "2026-09-02T09:00:00+08:00"}, {"event_date": "2026-08-31"},
    {"stock_code": "000001"},
])
def test_different_fact_fields_do_not_merge(change):
    row = {"title": "Solar", "summary": "Orders", "content": "Full text",
           "published_at": "2026-09-01T09:00:00+08:00"}
    assert normalize_news_record(row, source_id="a")["news_id"] != normalize_news_record(
        {**row, **change}, source_id="b")["news_id"]


@pytest.mark.parametrize("row", [
    {"title": "Title only", "published_at": "2026-09-01"},
    {"title": "Undated", "summary": "Same summary"},
    {"title": "Invalid date", "summary": "Same summary", "published_at": "unknown"},
])
def test_incomplete_identity_does_not_merge_sources(row):
    assert normalize_news_record(row, source_id="a")["news_id"] != normalize_news_record(
        row, source_id="b")["news_id"]


def test_expired_exact_text_cannot_return_through_a_new_source(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "news.db")
    row = {"title": "Solar", "summary": "Unrelated text", "published_at": "2026-09-01"}
    identity = upsert_news_records([row], source_id="a")["news_ids"][0]
    conn = connection.get_conn()
    conn.execute("DELETE FROM news_policy_raw_v2 WHERE news_id=?", (identity,))
    conn.execute("UPDATE news_intake_state_v2 SET lifecycle_status='expired' WHERE news_id=?", (identity,))
    conn.commit()
    assert conn.execute("SELECT COUNT(*) FROM news_source_observation_v2").fetchone()[0] == 0
    conn.close()
    repeated = upsert_news_records([row], source_id="b")
    assert repeated["expired_duplicate_count"] == 1
    assert repeated["news_ids"] == []
    assert list_news_records() == []


def test_source_observation_failure_rolls_back_article(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "news.db")
    connection.init_db()
    conn = connection.get_conn()
    conn.execute("""CREATE TRIGGER reject_observation BEFORE INSERT ON news_source_observation_v2
                    BEGIN SELECT RAISE(ABORT, 'observation write failed'); END""")
    conn.commit()
    conn.close()
    with pytest.raises(sqlite3.IntegrityError, match="observation write failed"):
        upsert_news_records([{"title": "Solar", "summary": "Orders", "published_at": "2026-09-01"}],
                            source_id="a")
    conn = connection.get_conn()
    assert conn.execute("SELECT COUNT(*) FROM news_policy_raw_v2").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM news_intake_state_v2").fetchone()[0] == 0
    conn.close()
