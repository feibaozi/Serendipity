import sqlite3

from app.platform_data.daily_store import initialize, import_daily
from app.platform_data.daily_products import create_daily_product
from app.platform_data.daily_reader import stock_daily_reader, stock_daily_product_reader
from test_stock_evaluation_local import database


def record(day='2026-09-10', volume=100, amount=None):
    return dict(instrument_id='000001.XSHE', trade_day=day,
        open=10, high=12, low=9, close=11, volume=volume, amount=amount)


def first_product(tmp_path):
    path = tmp_path / 'current.sqlite'
    initialize(path)
    manifest = dict(symbols=['000001.XSHE'], aliases={'000001': '000001.XSHE',
        '000001.SZ': '000001.XSHE', '000001.XSHE': '000001.XSHE'},
        start='2026-09-01', end='2026-09-30', mapping_version='qdc-daily-v1',
        source_units={'volume': 'shares', 'amount': 'unconfirmed'},
        limitations=['initial_source_unit_unknown'], files=[{'path': 'initial-only-evidence'}])
    first = import_daily(path, [record('2026-09-09'), record()], batch_key='initial', input_manifest=manifest)
    create_daily_product(path, 'workbench', purpose='workbench', publication_id=first['id'])
    return path, first, manifest


def correction(path, *, volume=200, amount=2000, key='correction'):
    return import_daily(path, [record(volume=volume, amount=amount)], batch_key=key,
        input_manifest=dict(symbols=['000001.XSHE'], aliases={'000001.XSHE': '000001.XSHE'},
                            start='2026-09-10', end='2026-09-10'))


def test_current_keeps_product_selection_while_fixed_reader_keeps_old_values(tmp_path):
    path, first, _ = first_product(tmp_path)
    current = stock_daily_product_reader(path, 'workbench')
    fixed = stock_daily_reader(path, first['id'])
    assert current('000001')['data']['publication_id'] == first['id']
    unrelated = import_daily(path, [dict(record(), instrument_id='600519.XSHG')],
        batch_key='unrelated', input_manifest=dict(symbols=['600519.XSHG'],
            aliases={'600519': '600519.XSHG'}, start='2026-09-10', end='2026-09-10'))
    assert current('000001')['data']['publication_id'] != unrelated['id']
    changed = correction(path)
    result = current('000001')['data']
    assert result['publication_id'] == changed['id']
    assert len(result['records']) == 2
    assert result['records'][0]['volume'] == 200
    assert result['records'][1]['volume'] == 100
    assert result['value_units']['amount'] == 'yuan'
    assert 'initial_source_unit_unknown' not in result['limitations']
    assert result['product']['product_id'] == 'workbench'
    assert result['product']['production_enabled'] is False
    assert fixed('000001')['data']['records'][0]['volume'] == 100
    unchanged = current('000001', start_date='2026-09-09', end_date='2026-09-09')['data']
    assert unchanged['publication_id'] == changed['id']
    assert unchanged['records'][0]['publication_id'] == changed['id']
    assert unchanged['records'][0]['fact_publication_id'] == first['id']


def test_one_current_request_does_not_mix_a_concurrent_publication(tmp_path, monkeypatch):
    from app.platform_data import daily_reader
    path, first, _ = first_product(tmp_path)
    current = stock_daily_product_reader(path, 'workbench')
    original = daily_reader.read_daily
    published = []
    def publish_during_read(*args, **kwargs):
        if not published:
            published.append(correction(path)['id'])
        return original(*args, **kwargs)
    monkeypatch.setattr(daily_reader, 'read_daily', publish_during_read)
    old = current('000001')['data']
    assert old['publication_id'] == first['id']
    assert old['records'][0]['volume'] == 100
    new = current('000001')['data']
    assert new['publication_id'] == published[0]
    assert new['records'][0]['volume'] == 200


def test_normal_http_advances_without_restart_and_never_reads_old_daily_sql(database, tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import stocks, evidence
    from app.stock_research import evaluation
    path, first, _ = first_product(tmp_path)
    current = stock_daily_product_reader(path, 'workbench')
    monkeypatch.setattr(evaluation, 'resolve_universe_scope', lambda identity: dict(
        status='resolved', trade_date='2026-09-10', universe_snapshot_id=identity))
    with sqlite3.connect(database) as conn:
        conn.execute('DROP TABLE stock_daily_v2')
    app = FastAPI()
    app.include_router(stocks.router, prefix='/api/v2')
    app.include_router(evidence.router, prefix='/api/v2')
    app.dependency_overrides[stocks.evaluation_daily_reader] = lambda: current
    app.dependency_overrides[evidence.fact_daily_reader] = lambda: current
    with TestClient(app) as client:
        def read_pair():
            response = client.get('/api/v2/stocks/000001/evaluation', params=dict(
                as_of='2026-09-10T16:00:00+08:00', universe_snapshot_id='fixture-scope'))
            assert response.status_code == 200 and response.json()['ok']
            evaluation_data = response.json()['data']
            response = client.get('/api/v2/evidence/facts', params=dict(
                trade_date='2026-09-10', stock_code='000001.SZ'))
            assert response.status_code == 200 and response.json()['ok']
            return evaluation_data, response.json()['data']['facts']['stock_daily']
        before, before_facts = read_pair()
        assert before_facts['publication_id'] == first['id']
        changed = correction(path)
        after, after_facts = read_pair()
    assert before['profile']['daily_summary']['latest_volume'] == 100
    assert after['profile']['daily_summary']['latest_volume'] == 200
    assert after_facts['publication_id'] == changed['id']
    assert after['fact_evidence']['facts']['stock_daily']['publication_id'] == changed['id']
    assert after['fact_evidence']['facts']['stock_daily']['rows'][0]['volume'] == 200
