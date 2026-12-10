from types import SimpleNamespace

import pytest

from app.data_sources import datahubco_news_client
from app.data_sources import router as data_router
from app.data_sources.router import DataRouteRequest


def _response(payload, *, status_code=200, headers=None):
    return SimpleNamespace(
        status_code=status_code,
        headers=headers or {},
        json=lambda: payload,
    )


def test_datahubco_page_maps_fields_and_items(monkeypatch):
    captured = {}

    def fake_get(url, *, params, headers, timeout, proxies=None):
        assert proxies == {'http': None, 'https': None, 'all': None}
        captured.update({"url": url, "params": params, "headers": headers, "timeout": timeout})
        return _response(
            {
                "code": 0,
                "data": {
                    "fields": ["title", "content", "pub_time"],
                    "items": [["Headline", "Body", "20260926 09:00:00"]],
                },
                "count": 1,
            },
            headers={"X-Request-Id": "gateway-request-1", "X-Data-Source": "cache"},
        )

    monkeypatch.setattr(datahubco_news_client, "_load_project_env", lambda: None)
    monkeypatch.setenv("DATAHUBCO_NEWS_BASE_URL", "https://gateway.example")
    monkeypatch.setenv("DATAHUBCO_NEWS_API_KEY", "secret-key")
    monkeypatch.setattr(datahubco_news_client.requests, "get", fake_get)

    page = datahubco_news_client.fetch_datahubco_page(
        "news",
        params={"start_date": "20260926", "end_date": "20260926", "limit": 5},
    )

    assert page.records() == [{"title": "Headline", "content": "Body", "pub_time": "20260926 09:00:00"}]
    assert captured["url"] == "https://gateway.example/news"
    assert captured["headers"]["X-API-Key"] == "secret-key"
    assert captured["timeout"] == 30
    assert page.request_id == "gateway-request-1"
    assert page.count == 1


def test_datahubco_empty_items_are_a_success(monkeypatch):
    monkeypatch.setattr(datahubco_news_client, "_load_project_env", lambda: None)
    monkeypatch.setenv("DATAHUBCO_NEWS_BASE_URL", "https://gateway.example")
    monkeypatch.setenv("DATAHUBCO_NEWS_API_KEY", "secret-key")
    monkeypatch.setattr(
        datahubco_news_client.requests,
        "get",
        lambda *args, **kwargs: _response({"code": 0, "data": {"fields": ["title"], "items": []}}),
    )

    page = datahubco_news_client.fetch_datahubco_page("major_news", params={"limit": 5})

    assert page.records() == []


def test_datahubco_permission_error_does_not_expose_key(monkeypatch):
    monkeypatch.setattr(datahubco_news_client, "_load_project_env", lambda: None)
    monkeypatch.setenv("DATAHUBCO_NEWS_BASE_URL", "https://gateway.example")
    monkeypatch.setenv("DATAHUBCO_NEWS_API_KEY", "secret-key")
    monkeypatch.setattr(
        datahubco_news_client.requests,
        "get",
        lambda *args, **kwargs: _response({}, status_code=403),
    )

    with pytest.raises(datahubco_news_client.DatahubcoNewsError) as exc_info:
        datahubco_news_client.fetch_datahubco_page("news")

    assert exc_info.value.kind == "permission"
    assert "secret-key" not in str(exc_info.value)


def test_datahubco_retries_503_then_returns_page(monkeypatch):
    monkeypatch.setattr(datahubco_news_client, "_load_project_env", lambda: None)
    monkeypatch.setenv("DATAHUBCO_NEWS_BASE_URL", "https://gateway.example")
    monkeypatch.setenv("DATAHUBCO_NEWS_API_KEY", "secret-key")
    responses = iter(
        [
            _response({"error": "upstream_pool_exhausted"}, status_code=503),
            _response({"error": "upstream_pool_exhausted"}, status_code=503),
            _response({"code": 0, "data": {"fields": ["title"], "items": [["Recovered"]]}}),
        ]
    )
    calls = []
    monkeypatch.setattr(
        datahubco_news_client.requests,
        "get",
        lambda *args, **kwargs: calls.append(kwargs) or next(responses),
    )
    monkeypatch.setattr(datahubco_news_client.time, "sleep", lambda _: None)

    page = datahubco_news_client.fetch_datahubco_page("anns_d", params={"ann_date": "20260914"})

    assert page.records() == [{"title": "Recovered"}]
    assert len(calls) == 3


def test_datahubco_503_retry_limit_is_bounded(monkeypatch):
    monkeypatch.setattr(datahubco_news_client, "_load_project_env", lambda: None)
    monkeypatch.setenv("DATAHUBCO_NEWS_BASE_URL", "https://gateway.example")
    monkeypatch.setenv("DATAHUBCO_NEWS_API_KEY", "secret-key")
    calls = []
    monkeypatch.setattr(
        datahubco_news_client.requests,
        "get",
        lambda *args, **kwargs: calls.append(kwargs)
        or _response({"error": "upstream_pool_exhausted"}, status_code=503),
    )
    monkeypatch.setattr(datahubco_news_client.time, "sleep", lambda _: None)

    with pytest.raises(datahubco_news_client.DatahubcoNewsError) as exc_info:
        datahubco_news_client.fetch_datahubco_page("anns_d", params={"ann_date": "20260914"})

    assert exc_info.value.kind == "unavailable"
    assert len(calls) == 3


def test_datahubco_disabled_503_is_not_retried(monkeypatch):
    monkeypatch.setattr(datahubco_news_client, "_load_project_env", lambda: None)
    monkeypatch.setenv("DATAHUBCO_NEWS_BASE_URL", "https://gateway.example")
    monkeypatch.setenv("DATAHUBCO_NEWS_API_KEY", "secret-key")
    calls = []
    monkeypatch.setattr(
        datahubco_news_client.requests,
        "get",
        lambda *args, **kwargs: calls.append(kwargs)
        or _response({"error": "data_source_unavailable"}, status_code=503),
    )
    monkeypatch.setattr(datahubco_news_client.time, "sleep", lambda _: None)

    with pytest.raises(datahubco_news_client.DatahubcoNewsError) as exc_info:
        datahubco_news_client.fetch_datahubco_page("cctv_news", params={"date": "20260914"})

    assert exc_info.value.kind == "unavailable"
    assert len(calls) == 1


def test_router_datahubco_news_normalizes_and_returns_provider_cursor(monkeypatch):
    captured = {}

    def fake_fetch(api_name, params):
        captured.update({"api_name": api_name, "params": params})
        return datahubco_news_client.DatahubcoPage(
            fields=["title", "content", "pub_time", "src"],
            items=[
                ["A", "Body A", "20260926 09:00:00", "wire"],
                ["B", "Body B", "20260926 10:00:00", "wire"],
            ],
            request_id="req-1",
            source="gateway",
            cache="HIT",
            count=3,
        )

    monkeypatch.setattr(
        data_router,
        "fetch_datahubco_page",
        fake_fetch,
    )

    result = data_router._read_datahubco_news(
        DataRouteRequest(
            category="news_policy",
            start_date="2026-09-26",
            end_date="2026-09-26",
            limit=2,
        )
    )

    assert [row["title"] for row in result.records] == ["A", "B"]
    assert result.records[0]["summary"] == "Body A"
    assert result.records[0]["content"] == ""
    assert result.records[0]["event_date"] == "2026-09-26"
    assert result.next_cursor == "2"
    assert result.truncated is True
    assert "datahubco_gateway" in result.quality_flags
    assert captured["api_name"] == "news"
    assert "fields" not in captured["params"]


def test_router_cctv_news_preserves_full_body(monkeypatch):
    import sys
    from types import SimpleNamespace

    import pandas as pd

    monkeypatch.setitem(
        sys.modules,
        "akshare",
        SimpleNamespace(
            news_cctv=lambda date: pd.DataFrame(
                [{"date": "20260926", "title": "完整正文新闻", "content": "这是可以完整读取的央视新闻正文。"}]
            )
        ),
    )

    result = data_router._read_akshare_news_cctv(
        DataRouteRequest(category="news_policy", start_date="2026-09-26", end_date="2026-09-26")
    )

    assert result.records[0]["summary"] == ""
    assert result.records[0]["content"] == "这是可以完整读取的央视新闻正文。"


def test_router_datahubco_research_report_uses_report_date(monkeypatch):
    captured = {}

    def fake_fetch(api_name, params):
        captured.update({"api_name": api_name, "params": params})
        return datahubco_news_client.DatahubcoPage(
            fields=["trade_date", "title"],
            items=[["20250930", "Research note"]],
            request_id="req-report",
            source="gateway",
            cache="MISS",
            count=1,
        )

    monkeypatch.setattr(data_router, "fetch_datahubco_page", fake_fetch)

    result = data_router._read_datahubco_research_report(
        DataRouteRequest(
            category="news_policy",
            symbol="600519.SH",
            start_date="2025-09-30",
            end_date="2025-10-01",
            limit=5,
        )
    )

    assert result.records[0]["title"] == "Research note"
    assert captured["api_name"] == "research_report"
    assert captured["params"]["ts_code"] == "600519.SH"
    assert captured["params"]["report_date"] == "20250930"
    assert "start_date" not in captured["params"]
    assert "end_date" not in captured["params"]
    assert "fields" not in captured["params"]
