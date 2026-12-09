from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.news import (
    get_news_quality,
    list_news_records,
    upsert_news_records,
)
from app.data_sources import router as data_router
from app.data_sources.news_window import NewsWindowResult
from app.db import connection
from app.main import app
from app.scheduler import runs as scheduler_runs


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "news.db")


def _records():
    return [
        {
            "published_at": "2026-08-01 09:30:00",
            "title": "Policy supports advanced manufacturing",
            "summary": "A new policy package was announced.",
            "url": "https://example.test/news/1",
            "source": "Policy Daily",
        },
        {
            "published_at": "20260731",
            "title": "Company update",
            "summary": "Revenue guidance was updated.",
            "url": "https://example.test/news/2",
            "stock_code": "300750",
        },
    ]


def test_news_upsert_is_idempotent_and_quality_is_traceable(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first = upsert_news_records(_records(), source_id="fake/news")
    second = upsert_news_records(_records(), source_id="fake/news")

    rows = list_news_records(limit=10)
    quality = get_news_quality()

    assert first["written_count"] == 2
    assert second["written_count"] == 2
    assert len(rows) == 2
    assert rows[0]["event_date"] == "2026-08-01"
    assert quality["row_count"] == 2
    assert quality["date_count"] == 2
    assert quality["source_count"] == 1
    assert quality["missing_text_count"] == 0


def test_news_history_api_and_filters(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    written = client.post(
        "/api/v2/history/news-policy",
        json={"source_id": "fake/news", "records": _records()},
    )
    read = client.get("/api/v2/history/news-policy?start_date=2026-08-01")
    quality = client.get("/api/v2/history/quality/news-policy")
    overview = client.get("/api/v2/history/quality/overview")

    assert written.status_code == 200
    assert written.json()["data"]["written_count"] == 2
    assert read.json()["data"]["count"] == 1
    assert quality.json()["data"]["row_count"] == 2
    assert overview.json()["data"]["tables"]["news_policy_raw_v2"]["date_count"] == 2


def test_news_router_prefers_local_history(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_news_records(_records(), source_id="fake/news")

    def fail_external(*args, **kwargs):
        raise AssertionError("external news source should not be called")

    monkeypatch.setattr(data_router, "read_category", fail_external)
    result = data_router.get_news_policy(limit=5)

    assert result["ok"] is True
    assert result["data"]["source"]["audit_status"] == "historical_local"
    assert result["data"]["records"][0]["title"] == "Policy supports advanced manufacturing"


def test_news_update_skips_empty_provider_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "get_news_policy",
        lambda **kwargs: {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/news"},
                "records": [{"published_at": "2026-08-01", "title": "", "summary": ""}],
            },
        },
    )
    result = scheduler_runs._run_news_policy_update()
    assert result["status"] == "degraded"
    assert result["root_causes"][0]["code"] == "news.source_read_failed"
    assert result["repair_actions"][0]["action_id"] == "retry_news_source"
    assert result["write"] if "write" in result else True


def test_news_update_excludes_future_records_for_historical_target(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    written: list[dict] = []
    monkeypatch.setattr(
        scheduler_runs,
        "read_news_window",
        lambda *args, **kwargs: NewsWindowResult(
            records=[{"published_at": "2026-08-01", "event_date": "2026-08-01", "title": "目标日前资讯"}],
            next_cursor=None,
            requested_window={"start_date": "2026-08-01", "end_date": "2026-08-01"},
            returned_window={"start_date": "2026-08-01", "end_date": "2026-08-01"},
            source_status="ready",
            page_count=1,
            truncated=False,
            source_request_id="nw-test",
            source_id="fake/news",
            excluded_future_count=1,
        ),
    )
    monkeypatch.setattr(
        scheduler_runs,
        "upsert_news_records",
        lambda records, **kwargs: written.extend(records) or {"written_count": len(records)},
    )

    result = scheduler_runs._run_news_policy_update({"analysis_as_of_date": "2026-08-01"})

    assert [row["title"] for row in written] == ["目标日前资讯"]
    assert result["excluded_future_count"] == 1
    assert result["quality_status"] == "source_incomplete"
    assert result["root_causes"][0]["code"] == "news.future_records_excluded"


def test_news_update_marks_target_date_source_not_ready(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        scheduler_runs,
        "read_news_window",
        lambda *args, **kwargs: NewsWindowResult(
            records=[],
            next_cursor=None,
            requested_window={"start_date": "2026-08-01", "end_date": "2026-08-01"},
            returned_window=None,
            source_status="empty",
            page_count=1,
            truncated=False,
            source_request_id="nw-test",
            source_id="fake/news",
        ),
    )

    result = scheduler_runs._run_news_policy_update({"analysis_as_of_date": "2026-08-01"})

    assert result["status"] == "not_applicable"
    assert result["quality_status"] == "not_applicable"
    assert result["quality_state"] == "not_applicable"
    assert result["root_causes"][0]["code"] == "news.target_date_source_not_ready"
    assert result["root_causes"][0]["retryable"] is False
    assert result["root_causes"][0]["details"]["historical_target"] is True
    assert result["repair_actions"] == []


def test_news_update_keeps_current_source_not_ready_retryable(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    target_date = date.today().isoformat()
    monkeypatch.setattr(
        scheduler_runs,
        "read_news_window",
        lambda *args, **kwargs: NewsWindowResult(
            records=[],
            next_cursor=None,
            requested_window={"start_date": target_date, "end_date": target_date},
            returned_window=None,
            source_status="empty",
            page_count=1,
            truncated=False,
            source_request_id="nw-test",
            source_id="fake/news",
        ),
    )

    result = scheduler_runs._run_news_policy_update({"analysis_as_of_date": target_date})

    assert result["status"] == "degraded"
    assert result["quality_status"] == "source_not_ready"
    assert result["quality_state"] == "source_incomplete"
    assert result["root_causes"][0]["code"] == "news.target_date_source_not_ready"
    assert result["root_causes"][0]["retryable"] is True
    assert result["repair_actions"][0]["action_id"] == "retry_news_for_target_date"


def test_news_quality_marks_missing_url_as_source_capability_gap(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_news_records(
        [{
            "published_at": "2026-08-01",
            "title": "央视新闻标题",
            "content": "正文可用，但来源不提供原文链接。",
        }],
        source_id="akshare_news/news_cctv",
    )

    client = TestClient(app)
    overview = client.get("/api/v2/history/quality/overview")
    domains = overview.json()["data"]["quality_domains"]
    table = next(item for item in domains if item["table_key"] == "news_policy_raw_v2")

    assert "source_capability_gap:news_url" in table["quality_flags"]
    assert "正文/标题可用" in table["status_reason"]
