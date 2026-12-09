from functools import partial
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.evidence.facts import get_fact_evidence
from app.platform_data.valuation_import import publish_valuation_import, read_valuation_day
from test_fact_evidence import _setup_db
from test_platform_valuation_import import source, prepare, valuation, write_rows


def test_fixed_publication_replaces_old_valuation_sql(source, tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    path = tmp_path / 'published.sqlite'
    first = publish_valuation_import(path, prepare(source))
    write_rows(source, [valuation(close=1500.)])
    second = publish_valuation_import(path, prepare(source))
    # Dropping the old table proves the injected domain never queries it.
    with sqlite3.connect(tmp_path / 'facts.db') as conn:
        conn.execute('DROP TABLE stock_valuation_daily_v2')
    reader = partial(read_valuation_day, path, first['publication_id'])
    result = get_fact_evidence('20260901', '600519.SH', published_valuation_reader=reader)
    layer = result['facts']['valuation']
    assert layer['publication_id'] == first['publication_id']
    assert layer['status'] == 'partial'
    assert layer['missing_fields'] == ['turnover_rate']
    assert layer['time_mode'] == 'current_revision_for_retrospective_use'
    assert layer['limitations']
    row = layer['rows'][0]
    assert (row['close'], row['pe_ttm'], row['pb']) == (1400., -4., None)
    assert (row['total_mv'], row['circ_mv'], row['value_unit']) == (10000., 8000., 'yuan')
    assert '事后' in result['source_policy']
    newer = get_fact_evidence('2026-09-01', '600519.SH',
        published_valuation_reader=partial(read_valuation_day, path, second['publication_id']))
    assert newer['facts']['valuation']['rows'][0]['close'] == 1500
    missing = get_fact_evidence('2026-09-02', '600519.SH', published_valuation_reader=reader)
    assert missing['facts']['valuation']['status'] == 'missing'
    assert missing['facts']['valuation']['rows'] == []


def test_valuation_requires_explicit_security_and_day(source, tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    reader = lambda symbol, day: pytest.fail('Do not infer valuation selection')
    with pytest.raises(ValueError, match='explicit stock code and trade date'):
        get_fact_evidence('2026-09-01', published_valuation_reader=reader)
    with pytest.raises(ValueError, match='explicit stock code and trade date'):
        get_fact_evidence(stock_code='600519.SH', published_valuation_reader=reader)


def test_other_currency_is_never_labelled_yuan(source, tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    path = tmp_path / 'published.sqlite'
    first = publish_valuation_import(path, prepare(source))
    def reader(symbol, day):
        result = read_valuation_day(path, first['publication_id'], symbol, day)
        result['units']['market_cap'] = 'USD'
        return result
    with pytest.raises(ValueError, match='capitalization unit must be yuan'):
        get_fact_evidence('2026-09-01', '600519.SH', published_valuation_reader=reader)


def test_normal_http_reads_fixed_valuation_publication(source, tmp_path, monkeypatch):
    from app.api import evidence
    _setup_db(tmp_path, monkeypatch)
    path = tmp_path / 'published.sqlite'
    first = publish_valuation_import(path, prepare(source))
    reader = partial(read_valuation_day, path, first['publication_id'])
    app = FastAPI()
    app.include_router(evidence.router, prefix='/api/v2')
    assert evidence.fact_valuation_reader() is None
    app.dependency_overrides[evidence.fact_valuation_reader] = lambda: reader
    response = TestClient(app).get('/api/v2/evidence/facts', params={
        'trade_date': '2026-09-01', 'stock_code': '600519.SH'})
    assert response.status_code == 200
    assert response.json()['ok'] is True
    layer = response.json()['data']['facts']['valuation']
    assert layer['publication_id'] == first['publication_id']
    assert layer['rows'][0]['close'] == 1400
    assert layer['rows'][0]['value_unit'] == 'yuan'
    assert layer['status'] == 'partial'
