from types import SimpleNamespace

import pytest

from app.data_sources import tushare_relay_client
from app.data_sources import router as data_router
from app.data_sources.router import DataRouteRequest


def _response(payload, *, status_code=200, headers=None):
    return SimpleNamespace(status_code=status_code, headers=headers or {}, json=lambda: payload)


@pytest.mark.parametrize('status,payload', [(200, '404 Not Found!'), (404, {})])
def test_relay_not_found_is_endpoint_failure_not_empty_news(monkeypatch, status, payload):
    monkeypatch.setattr(tushare_relay_client, '_load_project_env', lambda: None)
    monkeypatch.setenv('TUSHARE_RELAY_KEY', 'test-only-key')
    calls = []
    monkeypatch.setattr(tushare_relay_client.requests, 'get',
                        lambda *args, **kwargs: calls.append(1) or _response(payload, status_code=status))
    with pytest.raises(tushare_relay_client.TushareRelayError) as error:
        tushare_relay_client.fetch_tushare_relay_page('anns_d', params={'limit': 1})
    assert error.value.kind == 'endpoint_not_found'
    assert 'anns_d' in str(error.value)
    assert len(calls) == 1


def test_relay_unknown_string_still_rejected():
    with pytest.raises(tushare_relay_client.TushareRelayError) as error:
        tushare_relay_client._parse_page(_response('unexpected'), request_id='test', api_name='news')
    assert error.value.kind == 'invalid_response'


def test_relay_page_uses_header_auth_and_maps_rows(monkeypatch):
    captured = {}

    def fake_get(url, *, params, headers, timeout, proxies=None):
        assert proxies == {'http': None, 'https': None, 'all': None}
        captured.update({"url": url, "params": params, "headers": headers, "timeout": timeout})
        return _response(
            {"code": 0, "count": 1, "data": {"fields": ["title", "content"], "items": [["标题", "摘要"]]}},
            headers={"X-Request-ID": "relay-request-1", "X-Cache": "HIT"},
        )

    monkeypatch.setattr(tushare_relay_client, "_load_project_env", lambda: None)
    monkeypatch.setenv("TUSHARE_RELAY_BASE_URL", "https://relay.example/tushare/pro")
    monkeypatch.setenv("TUSHARE_RELAY_KEY", "relay-secret")
    monkeypatch.setattr(tushare_relay_client.requests, "get", fake_get)

    page = tushare_relay_client.fetch_tushare_relay_page("news", params={"src": "cls", "limit": 5})

    assert page.records() == [{"title": "标题", "content": "摘要"}]
    assert page.request_id == "relay-request-1"
    assert page.cache == "HIT"
    assert captured["url"] == "https://relay.example/tushare/pro/news"
    assert captured["headers"]["X-API-Key"] == "relay-secret"


def test_relay_rate_limit_surfaces_retry_after(monkeypatch):
    monkeypatch.setattr(tushare_relay_client, "_load_project_env", lambda: None)
    monkeypatch.setenv("TUSHARE_RELAY_KEY", "relay-secret")
    monkeypatch.setattr(
        tushare_relay_client.requests,
        "get",
        lambda *args, **kwargs: _response({}, status_code=429, headers={"Retry-After": "12"}),
    )

    with pytest.raises(tushare_relay_client.TushareRelayError) as exc_info:
        tushare_relay_client.fetch_tushare_relay_page("news")

    assert exc_info.value.kind == "rate_limit"
    assert exc_info.value.retry_after == "12"


def test_relay_does_not_retry_known_unavailable_endpoint(monkeypatch):
    monkeypatch.setattr(tushare_relay_client, "_load_project_env", lambda: None)
    monkeypatch.setenv("TUSHARE_RELAY_KEY", "relay-secret")
    calls = []
    monkeypatch.setattr(
        tushare_relay_client.requests,
        "get",
        lambda *args, **kwargs: calls.append(1) or _response({"error": "data_source_unavailable"}, status_code=503),
    )

    with pytest.raises(tushare_relay_client.TushareRelayError) as exc_info:
        tushare_relay_client.fetch_tushare_relay_page("anns_d")

    assert exc_info.value.kind == "unavailable"
    assert len(calls) == 1


def test_router_registers_relay_news_as_summary_candidate(monkeypatch):
    monkeypatch.setattr(
        data_router,
        "fetch_tushare_relay_page",
        lambda api_name, *, params: tushare_relay_client.TushareRelayPage(
            fields=["datetime", "title", "content"],
            items=[["2026-10-02 09:00:00", "Relay 标题", "500 字来源片段"]],
            request_id="relay-route-1",
            api_name=api_name,
            cache="HIT",
            count=1,
        ),
    )

    result = data_router._read_tushare_relay_news(
        DataRouteRequest(category="news_policy", start_date="2026-10-02", end_date="2026-10-02")
    )

    assert result.records[0]["title"] == "Relay 标题"
    assert result.records[0]["summary"] == "500 字来源片段"
    assert result.records[0]["content"] == ""
    assert "summary_only_candidate" in result.quality_flags


def test_relay_news_keeps_provider_pagination_and_uses_raw_row_count(monkeypatch):
    calls = []
    def fetch(api_name, *, params):
        calls.append(params)
        rows = ([["2026-10-27 09:00:00", "First", "Summary"],
                 ["2026-10-27 09:01:00", "", ""]] if params.get('offset', 0) == 0 else
                [["2026-10-27 10:00:00", "Second", "Summary"]])
        return tushare_relay_client.TushareRelayPage(fields=['datetime', 'title', 'content'],
            items=rows, request_id='fixture', api_name=api_name, cache=None, count=len(rows))
    monkeypatch.setattr(data_router, 'fetch_tushare_relay_page', fetch)
    request = DataRouteRequest(category='news_policy', start_date='2026-10-27',
        end_date='2026-10-27', limit=2)
    first = data_router._read_tushare_relay_news(request)
    assert first.next_cursor == '2' and first.truncated
    assert len(first.records) == 1
    second = data_router._read_tushare_relay_news(DataRouteRequest(category='news_policy',
        start_date=request.start_date, end_date=request.end_date, limit=2, cursor=first.next_cursor))
    assert calls[1]['offset'] == 2 and calls[1]['src'] == 'cls'
    assert second.records[0]['title'] == 'Second'
    assert second.next_cursor is None and not second.truncated
    monkeypatch.setattr(data_router, '_audit_meta', lambda *args: {})
    routed_first = data_router.read_source('tushare_relay/news', 'news_policy',
        start_date=request.start_date, end_date=request.end_date, limit=2)
    assert routed_first['ok']
    cursor = routed_first['data']['next_cursor']
    assert cursor == 'source:tushare_relay/news|token:2'
    routed_second = data_router.read_source('tushare_relay/news', 'news_policy',
        start_date=request.start_date, end_date=request.end_date, limit=2, cursor=cursor)
    assert routed_second['ok']
    assert routed_second['data']['records'][0]['title'] == 'Second'
    assert routed_second['data']['next_cursor'] is None


def test_router_reads_each_relay_cctv_date_in_requested_window(monkeypatch):
    calls = []

    def fake_fetch(api_name, *, params):
        calls.append(params["date"])
        return tushare_relay_client.TushareRelayPage(
            fields=["date", "title", "content"],
            items=[[params["date"], f"央视{params['date']}", "片段"]],
            request_id=params["date"],
            api_name=api_name,
            cache=None,
            count=1,
        )

    monkeypatch.setattr(data_router, "fetch_tushare_relay_page", fake_fetch)

    result = data_router._read_tushare_relay_cctv_news(
        DataRouteRequest(category="news_policy", start_date="2026-10-01", end_date="2026-10-03")
    )

    assert calls == ["20261001", "20261002", "20261003"]
    assert len(result.records) == 3
