"""Offline proof that retired OHLCV scopes cannot collect or refill old facts."""
import pandas as pd
import pytest

from app.data_sources import published_daily, probes
from app.data_sources.models import AuditCategory
from app.data_history import jobs, market_context_source_probe as context_probe
from app.data_history.stock_daily import list_stock_daily_records
from app.market_universe import price_backfill
from test_published_daily_routing import published


@pytest.fixture
def cut_scope(monkeypatch):
    calls = []
    def scope(symbol=None, start_date=None, end_date=None, **kwargs):
        calls.append((symbol, start_date, end_date))
        if symbol is None or '000001' in str(symbol):
            return {'status': 'routed', 'reason': 'shared_daily_scope_requires_split', 'product_id': 'fixture'}
        return None
    monkeypatch.setattr(published_daily, 'shared_daily_scope', scope, raising=False)
    return calls


def test_daily_job_skips_cut_symbol_without_reading_or_writing(monkeypatch, cut_scope):
    calls = []
    writes = []
    original_write = jobs.upsert_stock_daily_records
    def write(records, **kwargs):
        writes.extend(row['stock_code'] for row in records)
        return original_write(records, **kwargs)
    monkeypatch.setattr(jobs, 'upsert_stock_daily_records', write)
    def read(**kwargs):
        calls.append(kwargs['symbol'])
        return {'ok': True, 'data': {'records': [{'stock_code': kwargs['symbol'],
            'trade_date': '2026-12-01', 'close': 10}], 'source': {'source_id': 'fixture/old'}}}
    monkeypatch.setattr(jobs, 'get_stock_daily', read)
    job = jobs.create_stock_daily_job(symbols=['000001', '600519'],
        start_date='2026-11-01', end_date='2026-12-01')
    jobs.execute_stock_daily_job(job['job_id'])
    result = jobs.get_stock_daily_job(job['job_id'])
    assert calls == ['600519']
    assert writes == ['600519']
    assert list_stock_daily_records('000001') == []
    assert len(list_stock_daily_records('600519')) == 1
    assert result['status'] == 'partial'
    assert result['summary']['skipped_symbols'][0]['symbol'] == '000001'
    assert result['summary']['rows_written'] == 1


@pytest.mark.parametrize('provider', ['tushare', 'choice_excel', 'akshare_eastmoney', 'baostock'])
def test_audit_skips_cut_sample_before_any_provider(monkeypatch, cut_scope, provider):
    calls = []
    for handler in ['_probe_tushare', '_probe_choice_excel', '_probe_eastmoney', '_probe_baostock']:
        monkeypatch.setattr(probes, handler, lambda spec: calls.append(spec.provider))
    spec = next(spec for spec in probes.PROBE_SPECS
        if spec.category == AuditCategory.stock_daily and spec.provider == provider)
    result = probes.run_probe(spec)
    assert calls == []
    assert result.status == 'skipped'
    assert result.recommendation == 'disabled'
    assert result.row_count == 0
    assert result.error_type == 'old_daily_scope_skipped'
    assert cut_scope[-1][0] in {'000001', '000001.SZ', 'sz.000001'}


def test_audit_uncut_scope_and_other_categories_continue(monkeypatch):
    monkeypatch.setattr(published_daily, 'shared_daily_scope', lambda *a, **k: None, raising=False)
    expected = object()
    monkeypatch.setattr(probes, '_probe_tushare', lambda spec: expected)
    for category in [AuditCategory.stock_daily, AuditCategory.financial]:
        spec = next(s for s in probes.PROBE_SPECS if s.category == category and s.provider == 'tushare')
        assert probes.run_probe(spec) is expected


@pytest.mark.parametrize('candidate_id', ['tushare/daily', 'akshare_eastmoney/stock_zh_a_hist'])
def test_context_probe_only_requests_uncut_symbols(monkeypatch, cut_scope, candidate_id):
    from types import SimpleNamespace
    calls = []
    def read(*args, **kwargs):
        symbol = kwargs.get('symbol') or kwargs['params']['ts_code']
        calls.append(symbol)
        return pd.DataFrame([{'ts_code': '600519.SH', 'trade_date': '20261201',
            'date': '2026-12-01', 'open': 10, 'close': 11}])
    monkeypatch.setattr(context_probe, 'query_tushare_df', read)
    monkeypatch.setattr(context_probe, '_akshare_module', lambda: SimpleNamespace(stock_zh_a_hist=read))
    candidate = context_probe._CANDIDATES_BY_ID[candidate_id]
    result = context_probe._PROBE_HANDLERS[candidate_id](candidate, ['2026-12-01'], ['000001', '600519'], [])
    assert calls in [['600519.SH'], ['600519']]
    assert result['status'] == 'partial'
    assert result['skipped_symbols'][0]['symbol'] == '000001'


def test_bulk_price_cut_date_never_requests_or_writes(monkeypatch, cut_scope):
    calls = []
    def read(*args):
        calls.append(args)
        return []
    result = price_backfill.materialize_daily_price_snapshot(as_of_date='2026-12-01',
        reader=read, write=True)
    assert calls == []
    assert result['quality_status'] == 'partial'
    assert result['write'] is None
    assert result['source_row_count'] == 0
    assert result['skip_reason'] == 'shared_daily_scope_requires_split'


def test_bulk_price_uncut_date_keeps_fixture_and_write(monkeypatch):
    monkeypatch.setattr(published_daily, 'shared_daily_scope', lambda *a, **k: None, raising=False)
    def read(endpoint, params, fields):
        assert endpoint == 'daily'
        assert params == {'trade_date': '20261201'}
        return [{'ts_code': '600519.SH', 'trade_date': '20261201', 'close': 11}]
    result = price_backfill.materialize_daily_price_snapshot(as_of_date='2026-12-01', reader=read, write=True)
    assert result['write']['written_count'] == 1
    assert len(list_stock_daily_records('600519')) == 1


@pytest.mark.parametrize('candidate_id', ['tushare/daily', 'akshare_eastmoney/stock_zh_a_hist'])
def test_context_entire_cut_scope_does_not_initialize_provider(monkeypatch, cut_scope, candidate_id):
    calls = []
    monkeypatch.setattr(context_probe, 'query_tushare_df', lambda *a, **k: calls.append('tushare'))
    monkeypatch.setattr(context_probe, '_akshare_module', lambda: calls.append('akshare'))
    result = context_probe._PROBE_HANDLERS[candidate_id](context_probe._CANDIDATES_BY_ID[candidate_id],
        ['2026-12-01'], ['000001'], [])
    assert calls == []
    assert result['status'] == 'partial'
    assert result['skipped_symbols'][0]['symbol'] == '000001'


def test_real_product_scope_blocks_overlap_but_keeps_outside_dates(published, monkeypatch):
    calls = []
    def read(*args):
        calls.append(args[1]['trade_date'])
        return []
    overlap = price_backfill.materialize_daily_price_snapshot(as_of_date='2026-09-09', reader=read, write=True)
    outside = price_backfill.materialize_daily_price_snapshot(as_of_date='2026-10-01', reader=read)
    assert overlap['write'] is None
    assert overlap['quality_status'] == 'partial'
    assert outside['as_of_date'] == '2026-10-01'
    assert calls == ['20261001']
    job_calls = []
    def old_read(**kwargs):
        job_calls.append(kwargs['symbol'])
        return {'ok': False, 'error': 'fixture unavailable'}
    monkeypatch.setattr(jobs, 'get_stock_daily', old_read)
    writes = []
    monkeypatch.setattr(jobs, 'upsert_stock_daily_records', lambda *a, **k: writes.append(a))
    job = jobs.create_stock_daily_job(symbols=['000001.SZ'],
        start_date='20260801', end_date='20260930')
    jobs.execute_stock_daily_job(job['job_id'])
    result = jobs.get_stock_daily_job(job['job_id'])
    assert job_calls == []
    assert writes == []
    assert result['status'] == 'partial'
    assert result['summary']['attempts_total'] == 0
    assert result['summary']['skipped_symbols'][0]['route']['partial_window'] is True
    assert list_stock_daily_records('000001') == []


def test_unavailable_configured_metadata_stops_collectors(monkeypatch, tmp_path):
    monkeypatch.setenv('SERENDIPITY_DAILY_FACTS_DB', str(tmp_path / 'absent.sqlite'))
    calls = []
    def read(*args):
        calls.append(args)
        return []
    result = price_backfill.materialize_daily_price_snapshot(as_of_date='2026-12-01', reader=read, write=True)
    assert calls == []
    assert result['skip_reason'] == 'shared_daily_store_unavailable'
    assert not (tmp_path / 'absent.sqlite').exists()
    assert result['write'] is None
