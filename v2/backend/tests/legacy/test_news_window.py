from pathlib import Path

from app.data_sources import news_window
from app.data_history.news import upsert_news_records
from app.db import connection


def test_saturated_out_of_window_page_is_not_complete_empty(monkeypatch):
    monkeypatch.setattr(news_window, "read_source", lambda *args, **kwargs: {
        "ok": True, "data": {
            "records": [{"title": "Later", "published_at": "2026-10-08"}],
            "returned_count": 1,
        },
    })
    result = news_window.read_news_window(
        "2026-10-07", source_id="tushare_relay/news", page_size=1, prefer_history=False,
    )
    assert result.records == []
    assert result.source_status == "partial" and result.truncated
    assert "provider_pagination_unavailable" in result.quality_flags


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "news-window.db")


def _local_rows() -> list[dict]:
    return [
        {"published_at": "2026-08-01 09:00:00", "title": "窗口内 1", "url": "https://example.test/1"},
        {"published_at": "2026-08-02 09:00:00", "title": "窗口内 2", "url": "https://example.test/2"},
        {"published_at": "2026-08-03 09:00:00", "title": "窗口内 3", "url": "https://example.test/3"},
        {"published_at": "2026-08-04 09:00:00", "title": "窗口内 4", "url": "https://example.test/4"},
    ]


def test_local_history_is_date_safe_and_cursor_paginates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_news_records(
        _local_rows(), source_id="fake/news", fetched_at="2026-08-04T10:00:00+08:00"
    )
    monkeypatch.setattr(
        news_window,
        "read_category",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("source fallback")),
    )

    first = news_window.read_news_window("2026-08-01", "2026-08-04", page_size=2)
    second = news_window.read_news_window("2026-08-01", "2026-08-04", cursor=first.next_cursor, page_size=2)

    assert first.source_status == "ready"
    assert first.truncated is True
    assert first.next_cursor == "offset:2"
    assert [row["title"] for row in first.records] == ["窗口内 4", "窗口内 3"]
    assert [row["title"] for row in second.records] == ["窗口内 2", "窗口内 1"]
    assert second.next_cursor is None
    assert second.quality_flags == ["historical_local"]


def test_provider_rows_are_filtered_by_requested_window(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        news_window,
        "read_category",
        lambda category, **kwargs: {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/news"},
                "returned_count": 3,
                "records": [
                    {"published_at": "2026-08-01", "event_date": "2026-08-20", "title": "目标日已预告未来事件"},
                    {"published_at": "2026-08-02", "event_date": "2026-08-01", "title": "未来发布记录"},
                    {"event_date": "2026-08-01", "title": "只有事实日期"},
                ],
            },
        },
    )

    result = news_window.read_news_window("2026-08-01", "2026-08-01", page_size=3, prefer_history=False)

    assert result.source_status == "partial"
    assert [row["title"] for row in result.records] == ["目标日已预告未来事件"]
    assert result.quality_flags == ["out_of_window_excluded", "provider_pagination_unavailable"]
    assert result.excluded_future_count == 2


def test_provider_empty_and_unsupported_are_distinct(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        news_window,
        "read_source",
        lambda *args, **kwargs: {
            "ok": False,
            "data": {"attempted_sources": [{"status": "degraded", "error": "empty_result"}]},
            "error": "Provider returned no records: fake/news",
        },
    )
    empty = news_window.read_news_window("2026-08-01", source_id="fake/news", prefer_history=False)
    assert empty.source_status == "empty"
    assert "source_empty" in empty.quality_flags

    monkeypatch.setattr(
        news_window,
        "read_source",
        lambda *args, **kwargs: {
            "ok": False,
            "data": {"attempted_sources": [{"status": "skipped", "error": "provider_not_implemented"}]},
            "error": "Provider is not implemented: missing/news",
        },
    )
    unsupported = news_window.read_news_window("2026-08-01", source_id="missing/news", prefer_history=False)
    assert unsupported.source_status == "unsupported"
    assert "source_unsupported" in unsupported.quality_flags


def test_external_cursor_is_pinned_to_the_original_source(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    calls = []

    def first_page(category, **kwargs):
        calls.append(("category", kwargs.get("cursor")))
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/news"},
                "returned_count": 2,
                "next_cursor": "source:fake/news|offset:2",
                "truncated": True,
                "records": [{"published_at": "2026-08-01", "title": "第一页"}],
            },
        }

    def second_page(source_id, category, **kwargs):
        calls.append((source_id, kwargs.get("cursor")))
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/news"},
                "returned_count": 1,
                "records": [{"published_at": "2026-08-01", "title": "第二页"}],
            },
        }

    monkeypatch.setattr(news_window, "read_category", first_page)
    monkeypatch.setattr(news_window, "read_source", second_page)

    first = news_window.read_news_window("2026-08-01", prefer_history=False, page_size=1)
    second = news_window.read_news_window("2026-08-01", cursor=first.next_cursor, prefer_history=False, page_size=1)

    assert first.next_cursor == "source:fake/news|offset:2"
    assert second.records[0]["title"] == "第二页"
    assert calls == [("category", None), ("fake/news", "source:fake/news|offset:2")]


def test_window_rejects_ranges_that_are_too_wide(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    try:
        news_window.read_news_window("2026-08-01", "2026-09-01")
    except ValueError as exc:
        assert "31" in str(exc)
    else:
        raise AssertionError("wide news window should be rejected")
