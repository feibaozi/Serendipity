import json

import pytest
import requests

from app.data_sources import tushare_client as client


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(client, '_load_project_env', lambda: None)
    monkeypatch.delenv('DATAHUBCO_NEWS_API_KEY', raising=False)
    monkeypatch.delenv('TUSHARE_RELAY_KEY', raising=False)
    monkeypatch.setenv('TUSHARE_PROXY_TOKEN', 'proxy-secret')
    monkeypatch.setenv('TUSHARE_API_URL', 'https://proxy.example')
    monkeypatch.delenv('TUSHARE_OFFICIAL_TOKEN', raising=False)


def response(status=200, payload=None):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(payload).encode()
    result._content_consumed = True
    return result


@pytest.mark.parametrize('status', [401, 403, 429, 500, 503])
def test_http_failure_is_not_empty_data(monkeypatch, status):
    monkeypatch.setattr(requests, 'post', lambda *a, **kw: response(status, {'detail': 'proxy-secret'}))
    with pytest.raises(RuntimeError, match=f'HTTP {status}') as error:
        client.query_tushare_df('daily', params={'trade_date': '20261023'})
    assert 'proxy-secret' not in str(error.value)


def test_failed_second_page_does_not_return_partial_history(monkeypatch):
    replies = iter([response(payload={'code': 0, 'data': {'fields': ['id'], 'items': [[1], [2]]}}),
                    response(401, {})])
    monkeypatch.setattr(requests, 'post', lambda *a, **kw: next(replies))
    with pytest.raises(RuntimeError, match='HTTP 401'):
        client.query_tushare_df_paginated('daily', page_size=2, strict_complete=True)


def test_http_failure_prevents_price_materialization(monkeypatch):
    from app.market_universe import price_backfill
    monkeypatch.setattr(requests, 'post', lambda *a, **kw: response(401, {}))
    monkeypatch.setattr(requests.Session, 'post', lambda *a, **kw: response(401, {}))
    def no_write(*args, **kwargs):
        pytest.fail('failed source must not write a daily price slice')
    monkeypatch.setattr(price_backfill, 'upsert_stock_daily_records', no_write)
    with pytest.raises(RuntimeError, match='source failure:.*HTTP 401'):
        price_backfill.materialize_daily_price_snapshot(
            as_of_date='2026-10-23', write=True, max_retries=0)
