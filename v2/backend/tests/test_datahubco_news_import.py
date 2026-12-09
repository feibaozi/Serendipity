from datetime import datetime, timezone

import pytest

from app.data_history import datahubco_news_import as importer
from app.data_sources.news_window import NewsWindowResult
from app.db import connection


def _window(*, rows, status, cursor=None, request_id="nw-test", flags=None, truncated=None):
    return NewsWindowResult(
        records=rows,
        next_cursor=cursor,
        requested_window={"start_date": "2026-09-10", "end_date": "2026-09-10"},
        returned_window={"start_date": "2026-09-10", "end_date": "2026-09-10"} if rows else None,
        source_status=status,
        page_count=1,
        truncated=bool(cursor) if truncated is None else truncated,
        source_request_id=request_id,
        source_id="datahubco/news",
        quality_flags=flags or [],
    )


def test_datahubco_import_paginates_and_defers_archive(monkeypatch):
    calls = []
    pages = iter(
        [
            _window(
                rows=[{"title": "第一条", "published_at": "2026-09-10 09:00:00", "url": "https://x/1"}],
                status="partial",
                cursor="source:datahubco/news|offset:100",
                request_id="page-1",
            ),
            _window(
                rows=[{"title": "第二条", "published_at": "2026-09-10 10:00:00", "url": "https://x/2"}],
                status="ready",
                request_id="page-2",
            ),
        ]
    )

    def read_window(*args, **kwargs):
        calls.append((args, kwargs))
        return next(pages)

    writes = []
    monkeypatch.setattr(importer, "read_news_window", read_window)
    monkeypatch.setattr(
        importer,
        "upsert_news_records",
        lambda records, **kwargs: writes.append((records, kwargs)) or {
            "source_id": kwargs["source_id"],
            "written_count": len(records),
            "news_ids": [f"news-{idx}" for idx, _ in enumerate(records)],
        },
    )
    result = importer.import_datahubco_news(start_date="20260910", end_date="2026-09-10")

    assert result["status"] == "succeeded"
    assert result["page_count"] == 2
    assert result["received_count"] == 2
    assert result["deduped_count"] == 2
    assert result["write"]["written_count"] == 2
    assert len(result["page_audit"]) == 2
    assert result["day_audit"][0]["pages"] == 2
    assert result["archive"]["status"] == "deferred_until_linkage"
    assert calls[0][1]["source_id"] == "datahubco/news"
    assert calls[0][1]["prefer_history"] is False
    assert calls[1][1]["cursor"] == "source:datahubco/news|offset:100"
    assert writes[0][1]["data_version"] == "news_source_import_v1"


def test_page_safety_limit_reports_partial_reason(monkeypatch):
    monkeypatch.setattr(importer, "read_news_window", lambda *args, **kwargs: _window(
        rows=[{"title": "Actual page", "published_at": "2026-09-10T09:00:00+08:00"}],
        status="partial", cursor="source:datahubco/news|offset:100",
    ))
    monkeypatch.setattr(importer, "upsert_news_records", lambda records, **kwargs:
                        {"written_count": len(records), "news_ids": ["one"]})
    result = importer.import_datahubco_news(start_date="2026-09-10", max_pages_per_date=1)
    assert result["status"] == "partial"
    assert result["write"]["written_count"] == 1
    assert result["errors"][0]["type"] == "PaginationLimitExceeded"


def test_datahubco_import_keeps_empty_day_as_success(monkeypatch):
    monkeypatch.setattr(
        importer,
        "read_news_window",
        lambda *args, **kwargs: _window(rows=[], status="empty", request_id="empty-day"),
    )
    monkeypatch.setattr(
        importer,
        "upsert_news_records",
        lambda records, **kwargs: {"written_count": 0, "news_ids": []},
    )

    result = importer.import_datahubco_news(start_date="2026-09-10")

    assert result["status"] == "empty"
    assert result["errors"] == []
    assert result["day_audit"] == [{
        "date": "2026-09-10",
        "status": "empty",
        "pages": 1,
        "row_count": 0,
        "admitted_count": 0,
        "cutoff_excluded_count": 0,
        "error": None,
        "resolution_flags": [],
    }]


def test_import_excludes_same_day_news_without_backdating_first_seen(monkeypatch):
    rows = [
        {"title": "截止前", "published_at": "2026-09-10 09:00:00", "url": "https://x/before"},
        {"title": "截止后", "published_at": "2026-09-10 10:00:00", "url": "https://x/after"},
    ]
    monkeypatch.setattr(
        importer,
        "read_news_window",
        lambda *args, **kwargs: _window(rows=rows, status="ready"),
    )
    writes = []
    monkeypatch.setattr(
        importer,
        "upsert_news_records",
        lambda records, **kwargs: writes.append((records, kwargs)) or {
            "written_count": len(records),
            "news_ids": ["news-before"],
        },
    )

    result = importer.import_datahubco_news(
        start_date="2026-09-10",
        cutoff_at="2026-09-10T09:30:00+08:00",
    )

    assert result["status"] == "succeeded"
    assert result["source_received_count"] == 2
    assert result["received_count"] == result["deduped_count"] == 1
    assert result["cutoff_excluded_count"] == 1
    assert result["day_audit"][0]["admitted_count"] == 1
    assert result["day_audit"][0]["cutoff_excluded_count"] == 1
    assert [row["title"] for row in writes[0][0]] == ["截止前"]
    assert "fetched_at" not in writes[0][1]


def test_datahubco_import_resolves_empty_terminal_page(monkeypatch):
    pages = iter(
        [
            _window(
                rows=[{"title": "页满新闻", "published_at": "2026-09-10 09:00:00", "url": "https://x/full"}],
                status="partial",
                cursor="source:datahubco/news|token:100",
            ),
            _window(rows=[], status="empty"),
        ]
    )
    monkeypatch.setattr(importer, "read_news_window", lambda *args, **kwargs: next(pages))
    monkeypatch.setattr(
        importer,
        "upsert_news_records",
        lambda records, **kwargs: {"written_count": len(records), "news_ids": ["news-full"]},
    )
    result = importer.import_datahubco_news(start_date="2026-09-10")

    assert result["status"] == "succeeded"
    assert result["day_audit"][0]["status"] == "ready"
    assert result["day_audit"][0]["resolution_flags"] == ["pagination_exhausted_empty_tail"]


def test_datahubco_import_records_provider_failure(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("upstream_pool_exhausted")

    monkeypatch.setattr(importer, "read_news_window", fail)
    monkeypatch.setattr(
        importer,
        "upsert_news_records",
        lambda records, **kwargs: {"written_count": 0, "news_ids": []},
    )

    result = importer.import_datahubco_news(start_date="2026-09-10")

    assert result["status"] == "failed"
    assert result["day_audit"][0]["status"] == "failed"
    assert result["errors"][0]["message"] == "upstream_pool_exhausted"


def test_datahubco_import_rejects_large_window():
    try:
        importer.import_datahubco_news(start_date="2026-08-01", end_date="2026-09-10")
    except ValueError as exc:
        assert "31" in str(exc)
    else:
        raise AssertionError("expected bounded import window")


def test_datahubco_import_keeps_large_result_unarchived_until_linkage(monkeypatch):
    rows = [
        {
            "title": f"批量新闻-{index}",
            "published_at": "2026-09-10 09:00:00",
            "url": f"https://x/{index}",
        }
        for index in range(5001)
    ]
    monkeypatch.setattr(
        importer,
        "read_news_window",
        lambda *args, **kwargs: _window(rows=rows, status="ready", request_id="large-page"),
    )
    monkeypatch.setattr(
        importer,
        "upsert_news_records",
        lambda records, **kwargs: {
            "written_count": len(records),
            "news_ids": [f"news-{index}" for index, _ in enumerate(records)],
        },
    )
    result = importer.import_datahubco_news(start_date="2026-09-10")

    assert result["status"] == "succeeded"
    assert result["archive"]["status"] == "deferred_until_linkage"
    assert result["archive"]["archived_count"] == 0


def test_datahubco_import_does_not_treat_truncated_empty_page_as_complete(monkeypatch):
    monkeypatch.setattr(
        importer,
        "read_news_window",
        lambda *args, **kwargs: _window(
            rows=[], status="partial", truncated=True, flags=["provider_pagination_unavailable"]
        ),
    )
    monkeypatch.setattr(
        importer,
        "upsert_news_records",
        lambda records, **kwargs: {"written_count": 0, "news_ids": []},
    )

    result = importer.import_datahubco_news(start_date="2026-09-10")

    assert result["status"] == "failed"
    assert result["day_audit"][0]["status"] == "partial"
    assert result["errors"][0]["type"] == "PaginationCursorMissing"


@pytest.mark.parametrize('partial', [False, True])
def test_incremental_scope_is_durable_before_checkpoint(monkeypatch, partial):
    order = []
    monkeypatch.setattr(importer, 'get_news_source_checkpoint', lambda _: None)
    monkeypatch.setattr(importer, 'import_datahubco_news', lambda **kwargs: {
        'status': 'partial' if partial else 'succeeded', 'received_count': 1,
        'source_received_count': 1, 'write': {'written_count': 1, 'news_ids': ['article']}})
    monkeypatch.setattr(importer, 'advance_news_source_checkpoint',
        lambda source, cutoff: order.append('checkpoint') or cutoff)
    result = importer.import_datahubco_news_incremental(
        cutoff_at='2026-09-11T12:00:00+08:00',
        on_news_ids=lambda ids: order.append(('saved', ids)))
    assert order == ([('saved', ['article'])] if partial else [('saved', ['article']), 'checkpoint'])
    assert result['news_ids'] == ['article']


def test_incremental_scope_save_failure_does_not_advance_checkpoint(monkeypatch):
    monkeypatch.setattr(importer, 'get_news_source_checkpoint', lambda _: None)
    monkeypatch.setattr(importer, 'import_datahubco_news', lambda **kwargs: {
        'status': 'succeeded', 'write': {'news_ids': ['article']}})
    monkeypatch.setattr(importer, 'advance_news_source_checkpoint',
        lambda *args: pytest.fail('No watermark without durable scope'))
    def interrupted(ids):
        raise RuntimeError('scope save interrupted')
    with pytest.raises(RuntimeError, match='scope save interrupted'):
        importer.import_datahubco_news_incremental(
            cutoff_at='2026-09-11T12:00:00+08:00', on_news_ids=interrupted)


def test_incremental_import_collects_only_target_day_and_records_deferred_gap(monkeypatch):
    windows = []
    advanced = []
    monkeypatch.setattr(
        importer,
        "get_news_source_checkpoint",
        lambda source_id: "2026-09-10T10:00:00+00:00",
    )

    def import_window(*, start_date, end_date, cutoff_at, source_id):
        windows.append((start_date, end_date))
        assert cutoff_at == "2026-09-11T04:00:00+00:00"
        return {
            "status": "succeeded",
            "received_count": 2,
            "source_received_count": 2,
            "cutoff_excluded_count": 0,
            "write": {"written_count": 2, "news_ids": ["a", "b"]},
            "page_count": 1,
            "day_audit": [],
            "errors": [],
        }

    monkeypatch.setattr(importer, "import_datahubco_news", import_window)
    monkeypatch.setattr(
        importer,
        "advance_news_source_checkpoint",
        lambda source_id, cutoff: advanced.append((source_id, cutoff)) or cutoff,
    )

    result = importer.import_datahubco_news_incremental(cutoff_at="2026-09-11T12:00:00+08:00")

    assert windows == [("2026-09-11", "2026-09-11")]
    assert result['collection_scope'] == 'target_day_only'
    assert result['deferred_history']['from_exclusive'] == '2026-09-10T10:00:00+00:00'
    assert result['deferred_history']['to_exclusive'] == '2026-09-10T16:00:00+00:00'
    assert result["checkpoint_advanced"] is True
    assert result["received_count"] == 2
    assert result["source_received_count"] == 2
    assert advanced[0][0] == importer.DATAHUBCO_NEWS_SOURCE_ID


def test_incremental_import_does_not_advance_on_partial_chunk(monkeypatch):
    monkeypatch.setattr(importer, "get_news_source_checkpoint", lambda _: None)
    monkeypatch.setattr(
        importer,
        "import_datahubco_news",
        lambda **_: {
            "status": "partial",
            "received_count": 1,
            "write": {"written_count": 1, "news_ids": ["a"]},
            "page_count": 1,
            "day_audit": [],
            "errors": [{"type": "PaginationCursorMissing"}],
        },
    )
    advances = []
    monkeypatch.setattr(
        importer,
        "advance_news_source_checkpoint",
        lambda *args: advances.append(args),
    )

    result = importer.import_datahubco_news_incremental(cutoff_at="2026-09-11T12:00:00+08:00")

    assert result["status"] == "partial"
    assert result["checkpoint_advanced"] is False
    assert advances == []


def test_normalization_skip_keeps_incremental_checkpoint_unadvanced(monkeypatch):
    monkeypatch.setattr(importer, "get_news_source_checkpoint", lambda _: None)
    monkeypatch.setattr(
        importer,
        "read_news_window",
        lambda *args, **kwargs: _window(
            rows=[{"published_at": "2026-09-10T09:00:00+08:00"}],
            status="ready",
        ),
    )
    monkeypatch.setattr(
        importer,
        "upsert_news_records",
        lambda records, **kwargs: {
            "written_count": 0,
            "news_ids": [],
            "skipped_count": 1,
            "skipped": [{"index": "0", "reason": "news record is missing title, summary and content"}],
        },
    )
    advances = []
    monkeypatch.setattr(
        importer,
        "advance_news_source_checkpoint",
        lambda *args: advances.append(args),
    )

    result = importer.import_datahubco_news_incremental(cutoff_at="2026-09-11T12:00:00+08:00")

    assert result["status"] == "partial"
    assert result["checkpoint_advanced"] is False
    assert advances == []
    assert result["chunks"][0]["errors"][0]["type"] == "NewsNormalizationSkipped"


def test_complete_empty_incremental_window_advances_checkpoint(monkeypatch):
    monkeypatch.setattr(importer, "get_news_source_checkpoint", lambda _: None)
    monkeypatch.setattr(
        importer,
        "import_datahubco_news",
        lambda **_: {
            "status": "empty",
            "received_count": 0,
            "write": {"written_count": 0, "news_ids": []},
            "page_count": 1,
            "day_audit": [],
            "errors": [],
        },
    )
    advances = []
    monkeypatch.setattr(
        importer,
        "advance_news_source_checkpoint",
        lambda source_id, cutoff: advances.append((source_id, cutoff)) or cutoff,
    )

    result = importer.import_datahubco_news_incremental(cutoff_at="2026-09-11T12:00:00+08:00")

    assert result["status"] == "empty"
    assert result["checkpoint_advanced"] is True
    assert len(advances) == 1


def test_historical_import_preserves_actual_first_seen_and_cutoff_precision(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "import.db")
    connection.init_db()
    monkeypatch.setattr(
        importer, "read_news_window",
        lambda *args, **kwargs: _window(
            rows=[{"title": "Solar demand", "published_at": "2026-09-10T09:00:00+08:00",
                   "url": "https://example.org/solar"}], status="ready",
        ),
    )
    cutoff = "2026-09-10T10:00:00.123456+08:00"
    before = datetime.now(timezone.utc).replace(microsecond=0)
    first = importer.import_datahubco_news_incremental(cutoff_at=cutoff)
    after = datetime.now(timezone.utc)
    assert first["checkpoint_after"] == "2026-09-10T02:00:00.123456+00:00"
    conn = connection.get_conn()
    try:
        initial = conn.execute(
            "SELECT first_seen_at FROM news_intake_state_v2"
        ).fetchone()[0]
        fetched = conn.execute("SELECT fetched_at FROM news_policy_raw_v2").fetchone()[0]
    finally:
        conn.close()
    assert before <= datetime.fromisoformat(initial) <= after
    assert datetime.fromisoformat(fetched) == datetime.fromisoformat(initial)
    importer.import_datahubco_news_incremental(cutoff_at=cutoff)
    conn = connection.get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM news_policy_raw_v2").fetchone()[0] == 1
        assert conn.execute("SELECT first_seen_at FROM news_intake_state_v2").fetchone()[0] == initial
    finally:
        conn.close()
