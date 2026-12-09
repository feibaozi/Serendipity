from types import SimpleNamespace

import pytest

from app.data_sources.tushare_relay_client import TushareRelayPage
from app.news_policy import tushare_relay_announcements as announcements


class _PdfResponse:
    headers = {"Content-Length": "20"}

    def raise_for_status(self):
        return None

    def iter_content(self, *, chunk_size):
        assert chunk_size > 0
        yield b"%PDF-test-content"


class _PdfPage:
    def extract_text(self):
        return "官方公告完整正文"


def test_import_relay_announcement_full_text_writes_existing_news_fact_table(monkeypatch):
    page = TushareRelayPage(
        fields=["ann_date", "ts_code", "name", "title", "url"],
        items=[["20260930", "600519.SH", "贵州茅台", "公告标题", "https://static.cninfo.com.cn/a.pdf"]],
        request_id="relay-test",
        api_name="anns_d",
        cache=None,
        count=1,
    )
    captured = {}
    monkeypatch.setattr(announcements, "fetch_tushare_relay_page", lambda *_args, **_kwargs: page)
    monkeypatch.setattr(announcements.requests, "get", lambda *_args, **_kwargs: _PdfResponse())
    monkeypatch.setattr(announcements, "PdfReader", lambda *_args: SimpleNamespace(pages=[_PdfPage()]))
    monkeypatch.setattr(
        announcements,
        "upsert_news_records",
        lambda records, **kwargs: captured.update({"records": records, "kwargs": kwargs})
        or {"written_count": len(records), "news_ids": ["news-1"]},
    )

    result = announcements.import_relay_announcement_full_text(ann_date="2026-09-30", limit=1)

    assert result["full_text_count"] == 1
    assert result["failed_count"] == 0
    assert captured["kwargs"]["source_id"] == "tushare_relay/anns_d_pdf"
    assert captured["kwargs"]["quality_status"] == "full_text"
    assert captured["records"][0]["content"] == "官方公告完整正文"
    assert captured["records"][0]["event_date"] == "20260930"
    assert captured["records"][0]["stock_code"] == "600519.SH"
    assert captured["records"][0]["stock_name"] == "贵州茅台"


def test_fetch_cninfo_pdf_text_rejects_non_official_url():
    with pytest.raises(announcements.RelayAnnouncementTextError, match="official CNInfo"):
        announcements.fetch_cninfo_pdf_text("https://example.com/not-an-announcement.pdf")


def test_cninfo_http_metadata_url_is_upgraded_to_https():
    assert (
        announcements._validate_cninfo_url("http://static.cninfo.com.cn/a.pdf")
        == "https://static.cninfo.com.cn/a.pdf"
    )
