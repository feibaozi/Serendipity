import json

import pytest
import requests

from app.data_sources import tushare_client as client


def response(items=(), fields=("id",), status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps({"code": 0, "data": {
        "fields": list(fields), "items": list(items)}}).encode()
    result._content_consumed = True
    return result


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(client, "_load_project_env", lambda: None)
    monkeypatch.setattr(requests, "post", lambda *a, **kw: pytest.fail("unexpected POST"))
    for key, value in {
        "DATAHUBCO_NEWS_BASE_URL": "https://basic.example/pro",
        "DATAHUBCO_NEWS_API_KEY": "basic-secret",
        "TUSHARE_RELAY_BASE_URL": "https://relay.example/pro",
        "TUSHARE_RELAY_KEY": "relay-secret",
        "TUSHARE_API_URL": "https://post.example",
        "TUSHARE_PROXY_TOKEN": "post-secret",
        "TUSHARE_OFFICIAL_TOKEN": "official-secret",
        "TUSHARE_FALLBACK_API_URL": "https://official.example",
    }.items():
        monkeypatch.setenv(key, value)


def test_route_order_and_credentials(monkeypatch):
    calls = []
    def get(session, url, **kwargs):
        calls.append((url, kwargs["headers"]["X-API-Key"]))
        assert session.trust_env is False
        assert kwargs["allow_redirects"] is False
        return response(status=401)
    def post(url, **kwargs):
        calls.append((url, kwargs["json"]["token"]))
        return response([[7]]) if "official" in url else response(status=401)
    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(requests, "post", post)
    result = client.query_tushare_df("daily", params={"limit": 1}, fields="id")
    assert calls == [
        ("https://basic.example/pro/daily", "basic-secret"),
        ("https://relay.example/pro/daily", "relay-secret"),
        ("https://post.example/daily", "post-secret"),
        ("https://official.example/daily", "official-secret"),
    ]
    assert result["id"].tolist() == [7]
    assert result.attrs["source_id"] == "tushare_official/daily"


def test_gateway_preserves_7000_window_and_offset(monkeypatch):
    calls = []
    def get(session, url, **kwargs):
        params = kwargs["params"]
        calls.append((params["limit"], params["offset"]))
        start = params["offset"]
        return response([[n] for n in range(start, start + params["limit"])])
    monkeypatch.setattr(requests.Session, "get", get)
    result = client.query_tushare_df("daily", params={"limit": 7000, "offset": 300}, fields="id")
    assert calls == [(5000, 300), (2000, 5300)]
    assert result["id"].tolist() == list(range(300, 7300))
    assert result.attrs["source_id"] == "datahubco/daily"


def test_no_limit_reads_through_short_pages_to_empty(monkeypatch):
    replies = iter([response([[1]]), response([[2]]), response()])
    offsets = []
    def get(session, url, **kwargs):
        offsets.append(kwargs["params"]["offset"])
        return next(replies)
    monkeypatch.setattr(requests.Session, "get", get)
    result = client.query_tushare_df("stock_basic", params={"list_status": "L"}, fields="id")
    assert result["id"].tolist() == [1, 2]
    assert offsets == [0, 1, 2]


def test_failed_partial_gateway_is_discarded_before_next_route(monkeypatch):
    calls = []
    def get(session, url, **kwargs):
        offset = kwargs["params"]["offset"]
        calls.append((url, offset))
        if "basic" in url:
            return response([[1]]) if offset == 0 else response(status=403)
        return response([[9]]) if offset == 0 else response()
    monkeypatch.setattr(requests.Session, "get", get)
    result = client.query_tushare_df("daily", fields="id")
    assert result["id"].tolist() == [9]
    assert result.attrs["source_id"] == "tushare_relay/daily"
    assert calls[-2:] == [("https://relay.example/pro/daily", 0), ("https://relay.example/pro/daily", 1)]


def test_gateway_secrets_are_redacted():
    assert client.redact_tushare_error("basic-secret relay-secret post-secret official-secret") == "[REDACTED] [REDACTED] [REDACTED] [REDACTED]"


def test_strict_quant_fallback_restarts_whole_read(monkeypatch):
    from app.data_sources import tushare_quant as quant
    monkeypatch.setattr(quant, "checkpoint_path", lambda *a, **kw: None)
    calls = []
    def get(session, url, **kwargs):
        offset = kwargs["params"]["offset"]
        calls.append((url, offset))
        if "basic" in url:
            return response([[1]]) if offset == 0 else response(status=401)
        return response([[9]]) if offset == 0 else response()
    monkeypatch.setattr(requests.Session, "get", get)
    result = quant.query_quant_df("daily", params={"trade_date": "20261027"}, fields="id")
    assert result["id"].tolist() == [9]
    assert result.attrs["source_id"] == "tushare_relay/daily"
    assert result.attrs["pagination_complete"] is True


def test_successful_empty_quant_is_not_a_source_failure(monkeypatch):
    from app.data_sources import tushare_quant as quant
    monkeypatch.setattr(quant, "checkpoint_path", lambda *a, **kw: None)
    calls = []
    def get(session, url, **kwargs):
        calls.append(url)
        return response()
    monkeypatch.setattr(requests.Session, "get", get)
    result = quant.query_quant_df("suspend_d", params={"trade_date": "20261027"}, fields="id")
    assert result.empty
    assert calls == ["https://basic.example/pro/suspend_d"]


def test_strict_quant_keeps_actual_source_in_persistable_records(monkeypatch):
    from app.data_sources import tushare_quant as quant
    monkeypatch.setattr(quant, "checkpoint_path", lambda *a, **kw: None)
    replies = iter([response([[1]]), response()])
    monkeypatch.setattr(requests.Session, "get", lambda *a, **kw: next(replies))
    frame = quant.query_quant_df("daily", params={"trade_date": "20261027"}, fields="id")
    assert quant.quant_records(frame) == [{"id": 1, "_source": {
        "source_id": "datahubco/daily", "transport": "gateway_get_v1"}}]


def test_quant_skips_unconfigured_providers(monkeypatch):
    monkeypatch.delenv("DATAHUBCO_NEWS_API_KEY")
    monkeypatch.delenv("TUSHARE_RELAY_KEY")
    monkeypatch.delenv("TUSHARE_OFFICIAL_TOKEN")
    assert [route["source"] for route in client.tushare_routes()] == ["tushare_proxy"]


def test_public_paginated_fallback_does_not_mix_providers(monkeypatch):
    def get(session, url, **kwargs):
        offset = kwargs["params"]["offset"]
        if "basic" in url:
            return response([[1], [2]]) if offset == 0 else response(status=401)
        return response([[8], [9]]) if offset == 0 else response()
    monkeypatch.setattr(requests.Session, "get", get)
    result = client.query_tushare_df_paginated("daily", fields="id", page_size=2, strict_complete=True)
    assert result["id"].tolist() == [8, 9]
    assert result.attrs["source_id"] == "tushare_relay/daily"


def test_real_market_routes_are_accepted_historical_quote_sources():
    from app.data_history.stock_daily import ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES
    for name in ("datahubco", "tushare_relay", "tushare_proxy", "tushare_official"):
        assert f"{name}/daily" in ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES


def test_price_materialization_records_actual_provider(monkeypatch):
    import pandas as pd
    from app.market_universe import price_backfill
    frame = pd.DataFrame([{'ts_code': '000001.SZ', 'trade_date': '20261027', 'close': 12}])
    frame.attrs = {'source_id': 'datahubco/daily', 'transport': 'gateway_get_v1'}
    monkeypatch.setattr(price_backfill, 'query_quant_df', lambda *a, **kw: frame)
    saved = []
    monkeypatch.setattr(price_backfill, 'upsert_stock_daily_records', lambda rows, **kw: saved.append(kw) or {})
    result = price_backfill.materialize_daily_price_snapshot(as_of_date='2026-10-27', write=True)
    assert result['source_id'] == saved[0]['source_id'] == 'datahubco/daily'
    assert saved[0]['data_version'] == 'gateway_get_v1'


def test_basic_refresh_records_actual_provider_after_all_states_are_read(monkeypatch):
    import pandas as pd
    from app.market_universe import daily_update
    def read(*a, **kw):
        state = kw['params']['list_status']
        frame = pd.DataFrame([{'ts_code': '000001.SZ', 'list_status': state}]) if state == 'L' else pd.DataFrame()
        frame.attrs = {'source_id': 'datahubco/stock_basic', 'transport': 'gateway_get_v1'}
        return frame
    monkeypatch.setattr(daily_update, 'query_quant_df', read)
    saved = []
    def save(rows, **kw):
        saved.append(kw)
        return {'written_count': len(rows), 'skipped_count': 0}
    monkeypatch.setattr(daily_update, 'upsert_stock_basic_records', save)
    monkeypatch.setattr(daily_update, 'refresh_stock_master', lambda **kw: {})
    result = daily_update._refresh_basic(source_run_id='route-test')
    assert result['source_ids'] == ['datahubco/stock_basic']
    assert saved[0]['source_id'] == 'datahubco/stock_basic'


def test_post_paginated_short_page_is_not_end_of_data(monkeypatch):
    monkeypatch.delenv("DATAHUBCO_NEWS_API_KEY")
    monkeypatch.delenv("TUSHARE_RELAY_KEY")
    replies = iter([response([[1]]), response([[2]]), response()])
    offsets = []
    def post(url, **kwargs):
        offsets.append(kwargs['json']['params']['offset'])
        return next(replies)
    monkeypatch.setattr(requests, 'post', post)
    result = client.query_tushare_df_paginated('daily', fields='id', page_size=3, strict_complete=True)
    assert result['id'].tolist() == [1, 2]
    assert offsets == [0, 1, 2]


def test_generic_projection_can_contain_identical_rows(monkeypatch):
    replies = iter([response([[1], [1]]), response()])
    monkeypatch.setattr(requests.Session, 'get', lambda *a, **kw: next(replies))
    frame = client.query_tushare_df('fina_indicator', params={'ts_code': '000001.SZ'}, fields='id')
    assert frame['id'].tolist() == [1, 1]


def test_quality_scan_recognizes_new_source_without_snapshot():
    from app.data_history.stock_daily import upsert_stock_daily_records
    from app.market_universe.daily_update import get_daily_update_quality
    upsert_stock_daily_records([{'stock_code': '000001', 'trade_date': '2026-10-27', 'close': 12}],
        source_id='datahubco/daily', quality_status='passed')
    assert get_daily_update_quality(as_of_date='2026-10-27')['daily_price']['stock_count'] == 1


@pytest.mark.parametrize('source', ['datahubco/daily', 'tushare_proxy/daily', 'tushare_official/daily'])
def test_new_market_sources_keep_tushare_amount_units(source):
    from app.market_discovery.capital import _source_amount_to_cny
    assert _source_amount_to_cny(2, source, 'stock_daily') == 2000
