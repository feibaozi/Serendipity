import json

import pytest
import requests

from app.data_sources import tushare_quant as client
from app.data_sources.tushare_relay_client import TushareRelayError


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(client, 'tushare_routes', lambda: [{
        'base_url': 'https://relay.example/pro', 'api_key': 'secret', 'timeout': 10,
        'source': 'tushare_relay', 'protocol': 'get'}])
    monkeypatch.setattr(client, 'sleep', lambda _: None)


def reply(items=(), fields=('id',), status=200, code=0):
    result = requests.Response()
    result.status_code = status
    result.headers['X-Request-ID'] = 'test-request'
    result._content = json.dumps({'code': code, 'data': {'fields': list(fields), 'items': list(items)}}).encode()
    result._content_consumed = True
    return result


def run(**kwargs):
    return client.query_quant_df('daily', params={'trade_date': '20261023'},
                                      fields='id', **kwargs)


def test_short_pages_continue_until_empty_with_real_source(monkeypatch):
    pages = iter([reply([[1]]), reply([[2]]), reply()])
    calls = []
    def get(self, url, **kwargs):
        calls.append((url, kwargs))
        return next(pages)
    monkeypatch.setattr(requests.Session, 'get', get)
    frame = run(page_size=3, identity_fields=('id',))
    assert frame['id'].tolist() == [1, 2]
    assert frame.attrs['source_id'] == 'tushare_relay/daily'
    assert frame.attrs['pagination_complete'] is True
    assert [c[1]['params']['offset'] for c in calls] == [0, 1, 2]
    assert all(c[1]['headers']['X-API-Key'] == 'secret' for c in calls)
    assert all(c[1]['allow_redirects'] is False for c in calls)
    assert all(c[1]['proxies'] == {'http': None, 'https': None, 'all': None} for c in calls)


@pytest.mark.parametrize('status', [301, 401, 403])
def test_http_failure_does_not_retry_or_return_partial(monkeypatch, status):
    pages = iter([reply([[1]]), reply(status=status)])
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: next(pages))
    with pytest.raises(TushareRelayError, match=f'HTTP {status}'):
        run()


def test_upstream_limit_has_rate_limit_kind(monkeypatch):
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: reply(code=40203))
    with pytest.raises(TushareRelayError) as exc:
        run()
    assert exc.value.kind == 'rate_limit'


def test_repeated_page_rejected(monkeypatch):
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: reply([[1]]))
    with pytest.raises(TushareRelayError, match='repeated page'):
        run()


def test_page_cap_is_not_completion(monkeypatch):
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: reply([[1]]))
    with pytest.raises(TushareRelayError, match='page cap'):
        run(max_pages=1)


def test_overlapping_pages_rejected_not_deduplicated(monkeypatch):
    pages = iter([reply([[1],[2]]), reply([[2],[3]])])
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: next(pages))
    with pytest.raises(TushareRelayError, match='repeated row identity'):
        run(identity_fields=('id',))


@pytest.mark.parametrize('fields,items', [(['other'], [[1]]), (['id'], [[1,2]]), (['id','id'], [[1,2]])])
def test_bad_fields_or_rows_fail(monkeypatch, fields, items):
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: reply(items, fields))
    with pytest.raises(TushareRelayError):
        run()


def test_successful_empty_page_keeps_schema(monkeypatch):
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: reply(fields=[]))
    frame = run()
    assert frame.empty
    assert list(frame.columns) == ['id']


def test_news_cannot_use_quant_adapter(monkeypatch):
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: pytest.fail('must not request'))
    with pytest.raises(ValueError, match='Unsupported'):
        client.query_quant_df('news', params={'src': 'cls'}, fields='title')


def test_limit_events_use_strict_pagination(monkeypatch):
    pages = iter([reply([['000001.SZ', '20261023', 'Z']], ['ts_code', 'trade_date', 'limit']), reply()])
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: next(pages))
    frame = client.query_quant_df('limit_list_d', params={'trade_date': '20261023'},
        fields='ts_code,trade_date,limit', identity_fields=('ts_code', 'trade_date', 'limit'))
    assert len(frame) == 1
    assert frame.attrs['source_id'] == 'tushare_relay/limit_list_d'
    assert frame.attrs['pagination_complete']


def test_missing_business_scope_rejected():
    with pytest.raises(ValueError, match='business scope'):
        client.query_quant_df('daily', params={}, fields='ts_code')


def test_environment_proxy_is_not_used(monkeypatch):
    monkeypatch.setenv('HTTPS_PROXY', 'http://127.0.0.1:7897')
    monkeypatch.setenv('ALL_PROXY', 'http://127.0.0.1:7897')
    captured = []
    def send(session, request, **kwargs):
        captured.append(kwargs['proxies'])
        return reply()
    monkeypatch.setattr(requests.Session, 'send', send)
    assert run().empty
    assert len(captured) == 1
    assert requests.utils.select_proxy('https://relay.example/pro/daily', captured[0]) is None


def test_transport_failure_reports_offset_without_credential(monkeypatch):
    calls = []
    def get(*args, **kwargs):
        calls.append(kwargs['params']['offset'])
        if len(calls) == 1:
            return reply([[1]])
        raise requests.ConnectionError('secret')
    monkeypatch.setattr(requests.Session, 'get', get)
    with pytest.raises(TushareRelayError, match='offset=1') as exc:
        run()
    assert 'secret' not in str(exc.value)
    assert calls == [0, 1, 1, 1]
