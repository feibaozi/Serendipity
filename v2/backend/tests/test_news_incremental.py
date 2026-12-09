from app.data_history import news_incremental as collector
from app.data_history import datahubco_news_import as importer
from app.data_sources.news_window import NewsWindowResult
from app.db import connection
import pytest


def test_sources_fail_independently_and_share_cutoff(monkeypatch):
    monkeypatch.setattr(collector, "datahubco_news_settings", lambda: {"api_key": "configured"})
    monkeypatch.setattr(collector, "tushare_relay_settings", lambda: {"api_key": "configured"})
    calls = []

    def collect(**kwargs):
        calls.append(kwargs)
        if kwargs["source_id"] == "datahubco/news":
            raise RuntimeError("private upstream details")
        return {"source_id": kwargs["source_id"], "status": "empty", "news_ids": []}

    monkeypatch.setattr(collector, "import_datahubco_news_incremental", collect)
    result = collector.collect_news_incremental(cutoff_at="2026-10-08T12:00:00+08:00")
    assert result["status"] == "partial"
    assert len(calls) == 4
    assert {item["cutoff_at"] for item in calls} == {result["cutoff_at"]}
    assert result["sources"][1]["checkpoint_advanced"] is False
    assert "private" not in str(result)


def test_unconfigured_gateways_are_not_requested(monkeypatch):
    monkeypatch.setattr(collector, "datahubco_news_settings", lambda: {})
    monkeypatch.setattr(collector, "tushare_relay_settings", lambda: {})
    calls = []
    monkeypatch.setattr(collector, "import_datahubco_news_incremental", lambda **kw:
                        calls.append(kw) or {"source_id": kw["source_id"], "status": "empty"})
    assert collector.collect_news_incremental(cutoff_at="2026-10-08T12:00:00+08:00")["status"] == "succeeded"
    assert [item["source_id"] for item in calls] == ["akshare_news/news_cctv"]


def test_multi_source_checkpoint_recovery_and_idempotency(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "news.db")
    connection.init_db()
    monkeypatch.setattr(collector, "datahubco_news_settings", lambda: {"api_key": "configured"})
    monkeypatch.setattr(collector, "tushare_relay_settings", lambda: {"api_key": "configured"})
    calls = []
    failed = True

    def read(start, end, **kwargs):
        source = kwargs["source_id"]
        calls.append(source)
        broken = failed and source == "tushare_relay/news"
        return NewsWindowResult(
            records=[{"title": "Solar", "published_at": f"{start}T09:00:00+08:00"}],
            next_cursor=None, requested_window={"start_date": start, "end_date": end},
            returned_window=None, source_status="partial" if broken else "ready",
            page_count=1, truncated=broken, source_request_id="controlled", source_id=source,
        )

    monkeypatch.setattr(importer, "read_news_window", read)
    cutoff = "2026-10-08T12:00:00+08:00"
    first = collector.collect_news_incremental(cutoff_at=cutoff)
    assert first["status"] == "partial"
    assert importer.get_news_source_checkpoint("tushare_relay/news") is None
    assert importer.get_news_source_checkpoint("datahubco/news") is not None
    calls.clear()
    failed = False
    second = collector.collect_news_incremental(cutoff_at=cutoff)
    assert second["status"] == "succeeded"
    assert set(calls) == {"tushare_relay/news"}
    calls.clear()
    third = collector.collect_news_incremental(cutoff_at=cutoff)
    assert third["status"] == "succeeded" and calls == []
    conn = connection.get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM news_policy_raw_v2").fetchone()[0] == 4
        assert conn.execute("SELECT COUNT(*) FROM news_source_checkpoint_v2").fetchone()[0] == 4
    finally:
        conn.close()


def test_cctv_request_failure_is_not_a_normal_empty(monkeypatch):
    import sys
    from types import SimpleNamespace
    from app.data_sources import router

    def unavailable(**kwargs):
        raise RuntimeError("upstream unavailable")

    monkeypatch.setitem(sys.modules, "akshare", SimpleNamespace(news_cctv=unavailable))
    with pytest.raises(RuntimeError, match="upstream unavailable"):
        router._read_akshare_news_cctv(router.DataRouteRequest(
            category="news_policy", start_date="2026-10-08", end_date="2026-10-08",
        ))


def test_same_source_overlap_preserves_original_fetch_time(monkeypatch, tmp_path):
    from app.data_history.news import upsert_news_records

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "overlap.db")
    row = {"title": "Solar", "published_at": "2026-10-07T09:00:00+08:00", "content": "Original"}
    upsert_news_records([row], source_id="datahubco/news", fetched_at="2026-10-07T10:00:00+08:00")
    upsert_news_records([row], source_id="datahubco/news", fetched_at="2026-10-08T10:00:00+08:00")
    conn = connection.get_conn()
    try:
        assert conn.execute("SELECT fetched_at FROM news_policy_raw_v2").fetchone()[0] == "2026-10-07T10:00:00+08:00"
    finally:
        conn.close()
    upsert_news_records([{**row, "content": "Updated"}], source_id="datahubco/news",
                        fetched_at="2026-10-08T11:00:00+08:00")
    conn = connection.get_conn()
    try:
        rows = conn.execute("SELECT content,fetched_at FROM news_policy_raw_v2 ORDER BY fetched_at").fetchall()
        assert [(item[0], item[1]) for item in rows] == [
            ("Original", "2026-10-07T10:00:00+08:00"), ("Updated", "2026-10-08T11:00:00+08:00")]
    finally:
        conn.close()


def test_relay_endpoint_not_found_preserves_kind_without_leaking_raw_message(monkeypatch):
    from app.data_sources.tushare_relay_client import TushareRelayError

    monkeypatch.setattr(collector, "datahubco_news_settings", lambda: {})
    monkeypatch.setattr(collector, "tushare_relay_settings", lambda: {"api_key": "configured"})

    def collect(**kwargs):
        if kwargs["source_id"] == "tushare_relay/news":
            raise TushareRelayError("secret upstream host 404", kind="endpoint_not_found", retry_after="30")
        return {"source_id": kwargs["source_id"], "status": "empty", "news_ids": []}

    monkeypatch.setattr(collector, "import_datahubco_news_incremental", collect)
    result = collector.collect_news_incremental(cutoff_at="2026-10-08T12:00:00+08:00")
    assert result["status"] == "partial"
    relay_item = next(item for item in result["sources"] if item["source_id"] == "tushare_relay/news")
    assert relay_item["status"] == "failed"
    assert relay_item["errors"] == [{
        "type": "TushareRelayError",
        "kind": "endpoint_not_found",
        "retry_after": "30",
    }]
    assert "secret" not in str(result)

    details = importer._error_details(
        TushareRelayError("endpoint missing", kind="endpoint_not_found", retry_after="15")
    )
    assert details["type"] == "TushareRelayError"
    assert details["kind"] == "endpoint_not_found"
    assert details["retry_after"] == "15"
