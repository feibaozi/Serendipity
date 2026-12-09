from functools import partial

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import evidence
from app.platform_data.financial_import import publish_financial_import, read_financial_period
from test_platform_financial_import import source, prepare, source_row, write_rows


def application():
    app = FastAPI()
    app.include_router(evidence.router, prefix='/api/v2')
    return app


def test_unconfigured_is_explicitly_unavailable():
    response = TestClient(application()).get('/api/v2/evidence/financial-disclosure',
        params=dict(stock_code='920306.BJ', report_period='2026-09-30'))
    assert response.status_code == 200
    assert response.json()['ok'] is False
    assert response.json()['data']['status'] == 'unavailable'
    assert 'not configured' in response.json()['error']


def test_http_uses_fixed_publication_with_independent_fields(source, tmp_path):
    path = tmp_path / 'fixed.sqlite'
    old = publish_financial_import(path, prepare(source))
    reader = partial(read_financial_period, path, old['publication_id'])
    write_rows(source, [source_row(ROEJQ=99.)])
    publish_financial_import(path, prepare(source))
    app = application()
    app.dependency_overrides[evidence.financial_disclosure_reader] = lambda: reader
    before = path.read_bytes()
    response = TestClient(app).get('/api/v2/evidence/financial-disclosure',
        params=dict(stock_code='920306.BJ', report_period='2026-09-30'))
    assert response.status_code == 200 and response.json()['ok'] is True
    found = response.json()['data']
    assert found['publication_id'] == old['publication_id'] and found['weighted_roe_pct'] == 7.5
    assert found['total_operating_revenue_yoy_pct'] == 28.
    assert found['currency'] == 'CNY' and found['consolidation_scope'] == 'unknown'
    assert found['disclosure_precision'] == 'date'
    assert found['listed_at_report_date'] is False
    assert found['time_mode'] == 'current_source_revision'
    assert 'roe' not in found and 'or_yoy' not in found
    assert path.read_bytes() == before


def test_http_requires_explicit_period_and_valid_scope(source, tmp_path):
    path = tmp_path / 'fixed.sqlite'
    pub = publish_financial_import(path, prepare(source))
    app = application()
    app.dependency_overrides[evidence.financial_disclosure_reader] = lambda: partial(read_financial_period, path, pub['publication_id'])
    client = TestClient(app)
    assert client.get('/api/v2/evidence/financial-disclosure', params={'stock_code':'920306.BJ'}).status_code == 422
    for params in [dict(stock_code='920306.BJ', report_period='2026-02-30'),
                   dict(stock_code='688845.SH', report_period='2026-09-30')]:
        result = client.get('/api/v2/evidence/financial-disclosure', params=params)
        assert result.status_code == 200 and result.json()['ok'] is False
