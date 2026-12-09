import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.data_sources import router
from app.data_sources.published_daily import routed_daily_reader
from app.platform_data.daily_store import initialize, import_daily
from app.platform_data.daily_products import create_daily_product, set_daily_product_production_enabled
from test_stock_evaluation_local import database


@pytest.fixture
def published(tmp_path, monkeypatch):
    path = tmp_path / 'facts.sqlite'
    initialize(path)
    rows = [dict(instrument_id='000001.XSHE', trade_day=day, open=10, high=12,
                 low=9, close=11, volume=volume, amount=None)
            for day, volume in [('2026-09-09', 100), ('2026-09-10', 200)]]
    manifest = dict(symbols=['000001.XSHE'], aliases={'000001': '000001.XSHE',
        '000001.SZ': '000001.XSHE', '000001.XSHE': '000001.XSHE'},
        start='2026-09-01', end='2026-09-30')
    first = import_daily(path, rows, batch_key='first', input_manifest=manifest)
    create_daily_product(path, 'daily', purpose='daily_observation', publication_id=first['id'])
    # Engineering activation in an isolated database, never a production approval.
    set_daily_product_production_enabled(path, 'daily', True)
    monkeypatch.setenv('SERENDIPITY_DAILY_FACTS_DB', str(path))
    return path, rows, manifest


def no_legacy(*args, **kwargs):
    pytest.fail('Selected shared scope must not use legacy SQL, providers or recommendation routing')


def test_explicit_market_aliases_cannot_bypass_selected_scope(published, monkeypatch):
    import json
    from app.data_sources.published_daily import shared_daily_scope
    path, _, manifest = published
    # A product need not list every provider's spelling of the same exchange.
    with sqlite3.connect(path) as conn:
        definition = dict(manifest, aliases={'000001': '000001.XSHE'})
        conn.execute('UPDATE daily_product SET definition=?', (json.dumps(definition),))
    monkeypatch.setattr(router, '_read_local_stock_daily', no_legacy)
    for symbol in ['000001.SZ', '000001.XSHE', 'sz.000001', '000001']:
        assert shared_daily_scope(symbol, '2026-09-01', '2026-09-30')['status'] == 'routed'
        result = router.get_stock_daily(symbol, '2026-09-01', '2026-09-30')
        assert result['ok'] and result['data']['records'][0]['volume'] == 200
    assert shared_daily_scope('000001.SH', '2026-09-01', '2026-09-30') is None


def test_bare_code_resolves_only_unique_declared_market_identity(published, monkeypatch):
    import json
    from app.data_sources.published_daily import shared_daily_scope
    path, _, manifest = published
    with sqlite3.connect(path) as conn:
        definition = dict(manifest, aliases={'000001.SZ': '000001.XSHE'})
        conn.execute('UPDATE daily_product SET definition=?', (json.dumps(definition),))
    monkeypatch.setattr(router, '_read_local_stock_daily', no_legacy)
    result = router.get_stock_daily('000001', '2026-09-01', '2026-09-30')
    assert result['ok'] and result['data']['records'][0]['volume'] == 200
    definition.update(symbols=['000001.XSHE', '000001.XSHG'], aliases={
        '000001.SZ': '000001.XSHE', '000001.SH': '000001.XSHG'})
    with sqlite3.connect(path) as conn:
        conn.execute('UPDATE daily_product SET definition=?', (json.dumps(definition),))
    assert shared_daily_scope('000001', '2026-09-01', '2026-09-30')['status'] == 'blocked'


def test_normal_router_and_missing_records_never_fall_back(published, monkeypatch):
    monkeypatch.setattr(router, '_read_local_stock_daily', no_legacy)
    monkeypatch.setattr(router, 'load_recommended_config', no_legacy)
    for prefer in (True, False):
        result = router.get_stock_daily('000001.SZ', '20260901', '20260930', prefer_history=prefer)
        assert result['ok'] and result['data']['records'][0]['volume'] == 200
    result = router.read_category('stock_daily', symbol='000001.SZ', start_date='2026-09-01', end_date='2026-09-30')
    assert result['ok'] and result['data']['source']['source_id'] == 'qdc/local'
    empty = router.get_stock_daily('000001.SZ', '2026-09-03', '2026-09-03')
    assert empty['ok'] is False and empty['data']['records'] == []
    old = router.read_source('tushare/daily', 'stock_daily', symbol='000001.SZ',
        start_date='2026-09-01', end_date='2026-09-30')
    assert old['ok'] is False and old['error'] == 'old_daily_source_disabled_for_scope'


def test_unconfigured_disabled_and_outside_scopes_keep_their_existing_route(published, monkeypatch):
    path, _, _ = published
    old = {'ok': True, 'data': {'marker': 'uncut'}}
    monkeypatch.setattr(router, '_read_local_stock_daily', lambda *_: old)
    assert router.get_stock_daily('600519.SH', '2026-09-01', '2026-09-30') == old
    assert router.get_stock_daily('000001.SZ', '2026-10-01', '2026-10-30') == old
    set_daily_product_production_enabled(path, 'daily', False)
    assert router.get_stock_daily('000001.SZ', '2026-09-01', '2026-09-30') == old
    monkeypatch.delenv('SERENDIPITY_DAILY_FACTS_DB')
    assert router.get_stock_daily('000001.SZ', '2026-09-01', '2026-09-30') == old


def test_unavailable_configured_store_and_ambiguous_products_fail_closed(published, tmp_path, monkeypatch):
    path, _, _ = published
    monkeypatch.setattr(router, '_read_local_stock_daily', no_legacy)
    monkeypatch.setattr(router, 'load_recommended_config', no_legacy)
    create_daily_product(path, 'overlapping', purpose='daily_observation', publication_id=1)
    set_daily_product_production_enabled(path, 'overlapping', True)
    duplicate = router.get_stock_daily('000001.SZ', '2026-09-01', '2026-09-30')
    assert not duplicate['ok'] and duplicate['error'] == 'ambiguous_daily_product_route'
    monkeypatch.setenv('SERENDIPITY_DAILY_FACTS_DB', str(tmp_path / 'absent.sqlite'))
    absent = router.get_stock_daily('000001.SZ', '2026-09-01', '2026-09-30')
    assert not absent['ok'] and absent['error'] == 'shared_daily_store_unavailable'
    assert not (tmp_path / 'absent.sqlite').exists()


def test_issued_cursor_keeps_old_values_during_current_product_update(published, monkeypatch):
    path, rows, manifest = published
    monkeypatch.setattr(router, 'load_recommended_config', no_legacy)
    first = router.read_category('stock_daily', symbol='000001.SZ',
        start_date='2026-09-01', end_date='2026-09-30', limit=1)
    assert first['data']['records'][0]['volume'] == 200
    token = first['data']['next_cursor']
    assert token and first['data']['truncated']
    changed = import_daily(path, [{**rows[0], 'volume': 999}], batch_key='correction', input_manifest=manifest)
    second = router.read_category('stock_daily', symbol='000001.SZ',
        start_date='2026-09-01', end_date='2026-09-30', limit=1, cursor=token)
    assert second['data']['records'][0]['volume'] == 100
    assert second['data']['publication_id'] == 1
    assert second['data']['next_cursor'] is None
    current = router.get_stock_daily('000001.SZ', '2026-09-01', '2026-09-30')
    assert current['data']['publication_id'] == changed['id']
    assert current['data']['records'][1]['volume'] == 999


def test_bound_request_and_cross_window_are_explicit(published):
    path, rows, manifest = published
    bound = routed_daily_reader('000001.SZ', '2026-09-01', '2026-09-30')
    import_daily(path, [{**rows[0], 'volume': 999}], batch_key='correction', input_manifest=manifest)
    result = bound('000001.SZ', start_date='2026-08-01', end_date='2026-09-30')
    assert result['data']['publication_id'] == 1
    assert 'local_scope_partial' in result['data']['quality_flags']
    assert min(row['trade_day'] for row in result['data']['records']) == '2026-09-09'


def test_normal_evaluation_and_evidence_select_route_without_dependency_override(published, database, monkeypatch):
    from app.api import stocks, evidence
    from app.stock_research import evaluation
    monkeypatch.setattr(evaluation, 'resolve_universe_scope', lambda value: dict(
        status='resolved', trade_date='2026-09-10', universe_snapshot_id=value))
    with sqlite3.connect(database) as conn:
        conn.execute('DROP TABLE stock_daily_v2')
    app = FastAPI()
    app.include_router(stocks.router, prefix='/api/v2')
    app.include_router(evidence.router, prefix='/api/v2')
    with TestClient(app) as client:
        response = client.get('/api/v2/stocks/000001/evaluation', params=dict(
            as_of='2026-09-10T16:00:00+08:00', universe_snapshot_id='fixture-scope'))
        assert response.status_code == 200 and response.json()['ok']
        assert response.json()['data']['profile']['daily_summary']['latest_volume'] == 200
        response = client.get('/api/v2/evidence/facts', params=dict(trade_date='2026-09-10', stock_code='000001.SZ'))
        assert response.status_code == 200 and response.json()['ok']
        assert response.json()['data']['facts']['stock_daily']['rows'][0]['volume'] == 200


def test_coverage_service_does_not_query_old_daily_rows_for_cut_stocks(published, database):
    from app.evidence.facts import get_fact_coverage_summary
    with sqlite3.connect(database) as conn:
        conn.execute('DROP TABLE stock_daily_v2')
    summary = get_fact_coverage_summary(trade_date='2026-09-10', stock_codes=['000001'])
    daily = next(row for row in summary['layers'] if row['key'] == 'stock_daily')
    assert daily['source_ids'] == ['qdc/local']
    assert daily['observed_stock_count'] == 1
    assert daily['status'] == 'partial'


def test_default_coverage_day_uses_active_sources_not_retired_rows(published, database):
    from app.evidence.facts import get_fact_coverage_summary
    # The retired table has this cut stock on September 11, shared facts stop at 10.
    assert get_fact_coverage_summary(stock_codes=['000001'])['trade_date'] == '2026-09-10'
    with sqlite3.connect(database) as conn:
        conn.execute('DROP TABLE stock_daily_v2')
    assert get_fact_coverage_summary(stock_codes=['000001'])['trade_date'] == '2026-09-10'


def test_coverage_keeps_source_choice_between_default_day_and_rows(published, database, monkeypatch):
    from app.evidence import facts
    path, _, _ = published
    original = facts._latest_date
    def disable_after_date(*args, **kwargs):
        day = original(*args, **kwargs)
        set_daily_product_production_enabled(path, 'daily', False)
        return day
    monkeypatch.setattr(facts, '_latest_date', disable_after_date)
    summary = facts.get_fact_coverage_summary(stock_codes=['000001'])
    daily = next(row for row in summary['layers'] if row['key'] == 'stock_daily')
    assert daily['source_ids'] == ['qdc/local']


def test_source_choice_is_not_reopened_mid_evaluation(published, database, monkeypatch):
    from app.stock_research import evaluation
    path, _, _ = published
    set_daily_product_production_enabled(path, 'daily', False)
    monkeypatch.setattr(evaluation, 'resolve_universe_scope', lambda value: dict(
        status='resolved', trade_date='2026-09-10', universe_snapshot_id=value))
    original = evaluation._local_profile
    def activate_after_profile(*args, **kwargs):
        result = original(*args, **kwargs)
        set_daily_product_production_enabled(path, 'daily', True)
        return result
    monkeypatch.setattr(evaluation, '_local_profile', activate_after_profile)
    result = evaluation.evaluate_stock('000001', as_of='2026-09-10T16:00:00+08:00',
                                       universe_snapshot_id='fixture-scope')['data']
    assert result['profile']['daily_summary']['latest_close'] == 10
    assert result['fact_evidence']['facts']['stock_daily']['rows'][0]['close'] == 10


def test_bound_calendar_and_prices_are_readable_without_legacy_calendar_or_universe(published, database, tmp_path):
    from app.platform_data.reference_import import publish_reference_import
    from app.stock_research.evaluation import evaluate_stock
    path, _, _ = published
    reference = tmp_path/'reference.sqlite'
    ref = publish_reference_import(reference, dict(source_root=str(tmp_path/'source'),
        manifest=dict(start='2026-09-01',end='2026-09-30',exchanges={'000001.XSHE':'SZSE'}),
        data=dict(shares=[],factors=[],suspensions=[],calendar=[
            ('SZSE',day,1,1) for day in ('2026-09-09','2026-09-10')])))
    with sqlite3.connect(path) as conn:
        conn.execute('UPDATE daily_product SET reference_path=?,reference_publication_id=?',
                     (str(reference.resolve()),ref['publication_id']))
    with sqlite3.connect(database) as conn:
        conn.execute('DELETE FROM trade_calendar_v2')
    for as_of, day, volume in [('2026-09-10T16:00:00+08:00','2026-09-10',200),
                               ('2026-09-10T10:00:00+08:00','2026-09-09',100)]:
        result = evaluate_stock('000001',as_of=as_of,universe_snapshot_id=None)
        assert result['ok']
        data = result['data']
        assert data['context']['trade_date']==day
        assert data['profile']['daily_summary']['latest_volume']==volume
        assert data['fact_score'] is None and data['research_fit'] is None and data['signal'] is None
        assert data['quality']==dict(status='blocked',missing_inputs=['market_universe_scope_missing'])
    closed_weekend = publish_reference_import(reference, dict(source_root=str(tmp_path/'source'),
        manifest=dict(start='2026-09-01',end='2026-09-30',exchanges={'000001.XSHE':'SZSE'}),
        data=dict(shares=[],factors=[],suspensions=[],calendar=[('SZSE','2026-09-12',0,1)])))
    with sqlite3.connect(path) as conn:
        conn.execute('UPDATE daily_product SET reference_publication_id=?',(closed_weekend['publication_id'],))
    # Friday remains unknown: confirmed Saturday closure cannot establish Thursday as the last open day.
    with pytest.raises(ValueError,match='published_trade_calendar_missing_for_observation_date'):
        evaluate_stock('000001',as_of='2026-09-12T16:00:00+08:00',universe_snapshot_id=None)


def test_legacy_writes_skip_cut_rows_and_keep_unrelated_rows(published, database):
    from app.data_history.stock_daily import upsert_stock_daily_records
    result = upsert_stock_daily_records([
        dict(stock_code='sz.000001', trade_date='2026-09-10', close=99),
        dict(stock_code='600519.SH', trade_date='2026-09-10', close=100)], source_id='fixture/manual')
    assert result['written_count'] == 1
    assert result['skipped'][0]['reason'] == 'old_daily_write_disabled_for_scope'
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT stock_code,close FROM stock_daily_v2 WHERE source_id='fixture/manual'").fetchall() == [('600519', 100)]
