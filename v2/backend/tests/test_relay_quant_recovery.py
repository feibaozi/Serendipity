import json
from unittest.mock import Mock

import pytest
import requests

from app.data_sources import tushare_quant as client
from app.data_sources import relay_quant_checkpoint as checkpoints
from app.data_sources.tushare_relay_client import TushareRelayError
from test_tushare_quant import reply


@pytest.fixture
def transport(monkeypatch, tmp_path):
    session = Mock()
    monkeypatch.setattr(requests, 'Session', lambda: session)
    monkeypatch.setattr(requests, 'get', lambda *args, **kwargs: session.get(*args, **kwargs))
    monkeypatch.setattr(client, 'tushare_routes', lambda: [{
        'base_url': 'https://relay.example/pro', 'api_key': 'secret', 'timeout': 10,
        'source': 'tushare_relay', 'protocol': 'get'}])
    monkeypatch.setattr(client, 'sleep', Mock(), raising=False)
    return session


def read(**kwargs):
    return client.query_quant_df('daily', params={'trade_date': '20260102'},
        fields='id', identity_fields=('id',), **kwargs)


def offsets(session):
    return [c.kwargs['params']['offset'] for c in session.get.call_args_list]


def test_failed_page_retries_without_repeating_successful_page(transport):
    transport.get.side_effect = [reply([[1]]), requests.ReadTimeout('secret'), reply([[2]]), reply()]
    result = read()
    assert result['id'].tolist() == [1, 2]
    assert offsets(transport) == [0, 1, 1, 2]
    assert transport.trust_env is False
    transport.close.assert_called_once()


def test_exhausted_historical_read_resumes_only_validated_pages(transport):
    transport.get.side_effect = [reply([[1]])] + [requests.ConnectionError('secret')] * 3
    with pytest.raises(TushareRelayError, match='offset=1') as error:
        read()
    assert 'secret' not in str(error.value)
    assert offsets(transport) == [0, 1, 1, 1]
    transport.get.reset_mock(side_effect=True)
    transport.get.side_effect = [reply([[2]]), reply()]
    result = read()
    assert offsets(transport) == [1, 2]
    assert result['id'].tolist() == [1, 2]
    assert result.attrs['resumed_pages'] == 1
    transport.get.reset_mock(side_effect=True)
    transport.get.side_effect = [reply([[3]]), reply()]
    assert read()['id'].tolist() == [3]
    assert offsets(transport) == [0, 1]


def test_live_master_does_not_resume_an_old_partial_directory(transport):
    def master():
        return client.query_quant_df('stock_basic', params={'list_status': 'L'}, fields='id')
    transport.get.side_effect = [reply([[1]])] + [requests.ReadTimeout()] * 3
    with pytest.raises(TushareRelayError):
        master()
    transport.get.reset_mock(side_effect=True)
    transport.get.side_effect = [reply([[2]]), reply()]
    assert master()['id'].tolist() == [2]
    assert offsets(transport) == [0, 1]


@pytest.mark.parametrize('status', [429, 502, 503, 504])
def test_transient_http_failure_is_bounded(transport, status):
    transport.get.side_effect = [reply(status=status)] * 3
    with pytest.raises(TushareRelayError, match=f'HTTP {status}'):
        read()
    assert transport.get.call_count == 3


@pytest.mark.parametrize('status', [301, 400, 401, 403, 404, 500])
def test_permanent_http_failure_never_retries(transport, status):
    transport.get.return_value = reply(status=status)
    with pytest.raises(TushareRelayError, match=f'HTTP {status}'):
        read()
    assert transport.get.call_count == 1


def test_long_retry_after_leaves_checkpoint_without_sleeping(transport, monkeypatch):
    limited = reply(status=429)
    limited.headers['Retry-After'] = '3600'
    transport.get.return_value = limited
    with pytest.raises(TushareRelayError):
        read()
    assert transport.get.call_count == 1
    client.sleep.assert_not_called()


def test_provider_rate_limit_can_recover(transport):
    transport.get.side_effect = [reply(code=40203), reply([[1]]), reply()]
    assert read()['id'].tolist() == [1]
    assert offsets(transport) == [0, 0, 1]


def test_resume_revalidates_row_identity_and_discards_bad_prefix(transport):
    transport.get.side_effect = [reply([[1]])] + [requests.ConnectionError()] * 3
    with pytest.raises(TushareRelayError):
        read()
    transport.get.reset_mock(side_effect=True)
    transport.get.side_effect = [reply([[1]])]
    with pytest.raises(TushareRelayError, match='repeated'):
        read()
    transport.get.reset_mock(side_effect=True)
    transport.get.side_effect = [reply([[2]]), reply()]
    assert read()['id'].tolist() == [2]
    assert offsets(transport) == [0, 1]


def test_changed_scope_never_reuses_a_checkpoint(transport):
    transport.get.side_effect = [reply([[1]])] + [requests.ConnectionError()] * 3
    with pytest.raises(TushareRelayError):
        read()
    transport.get.reset_mock(side_effect=True)
    transport.get.side_effect = [reply([[2]]), reply()]
    frame = client.query_quant_df('daily', params={'trade_date': '20260105'}, fields='id')
    assert frame['id'].tolist() == [2]
    assert offsets(transport) == [0, 1]


def test_expired_and_corrupt_checkpoints_are_not_consumed(transport, monkeypatch):
    now = checkpoints.time()
    monkeypatch.setattr(checkpoints, 'time', lambda: now)
    transport.get.side_effect = [reply([[1]])] + [requests.ConnectionError()] * 3
    with pytest.raises(TushareRelayError):
        read()
    path = checkpoints.checkpoint_path('daily', {'trade_date': '20260102'}, client.tushare_routes()[0],
        fields=['id'], page_size=500, max_pages=100, identity_fields=('id',))
    assert path.exists() and 'secret' not in path.read_text(encoding='utf-8')
    monkeypatch.setattr(checkpoints, 'time', lambda: now + 1801)
    transport.get.reset_mock(side_effect=True)
    transport.get.side_effect = [reply([[2]]), reply()]
    assert read()['id'].tolist() == [2]
    assert offsets(transport) == [0, 1]
    path.write_text('{broken', encoding='utf-8')
    transport.get.reset_mock(side_effect=True)
    transport.get.side_effect = [reply([[3]]), reply()]
    assert read()['id'].tolist() == [3]
    assert offsets(transport) == [0, 1]


def test_checkpoint_key_pins_provider_credential_and_contract(transport):
    cfg = client.tushare_routes()[0]
    query = {'trade_date': '20260102'}
    first = checkpoints.checkpoint_path('daily', query, cfg, fields=['id'], page_size=100)
    assert first != checkpoints.checkpoint_path('daily', query, {**cfg, 'api_key': 'different'}, fields=['id'], page_size=100)
    assert first != checkpoints.checkpoint_path('daily', query, cfg, fields=['id'], page_size=500)
    assert first != checkpoints.checkpoint_path('daily_basic', query, cfg, fields=['id'], page_size=100)
    assert checkpoints.checkpoint_path('daily', {'trade_date': '29990101'}, cfg) is None


def test_tls_errors_are_not_retried(transport):
    transport.get.side_effect = requests.exceptions.SSLError('secret')
    with pytest.raises(TushareRelayError):
        read()
    assert transport.get.call_count == 1


@pytest.mark.parametrize('reason', ['data_source_unavailable', 'unknown_api'])
def test_unconfigured_503_is_not_retried(transport, reason):
    response = reply(status=503)
    response._content = json.dumps({'error': reason}).encode()
    transport.get.return_value = response
    with pytest.raises(TushareRelayError, match='HTTP 503'):
        read()
    assert transport.get.call_count == 1


def test_interrupted_response_body_retries_same_page(transport):
    transport.get.side_effect = [requests.exceptions.ChunkedEncodingError('secret'), reply()]
    assert read().empty
    assert offsets(transport) == [0, 0]
