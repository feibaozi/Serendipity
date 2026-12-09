from app.platform_data.daily_reader import stock_daily_reader
from app.platform_data.daily_store import initialize, import_daily


def test_bound_reader_keeps_publication_and_reports_missing_scope(tmp_path):
    path = tmp_path / 'facts.sqlite'
    initialize(path)
    row = dict(instrument_id='600519.XSHG', trade_day='2026-09-01',
               open=10, high=12, low=9, close=11, volume=100, amount=1100)
    manifest = dict(aliases={'600519.SH': '600519.XSHG'}, start='2026-09-01', end='2026-09-30')
    first = import_daily(path, [row], batch_key='first', input_manifest=manifest)
    reader = stock_daily_reader(path, first['id'])
    import_daily(path, [{**row, 'volume': 200}], batch_key='changed', input_manifest=manifest)
    result = reader('600519.SH', start_date='20260901', end_date='20260930')
    assert result['ok'] and result['data']['records'][0]['volume'] == 100
    assert reader('unknown')['error'] == 'local_daily_missing'
    assert reader('600519.SH', start_date='20260801')['data']['quality_flags'] == ['local_scope_partial']


def test_stock_profile_uses_published_daily_values(tmp_path, monkeypatch):
    from app.stock_research import profile
    monkeypatch.setattr(profile, '_financial_boundary_summary', lambda symbol: {'is_boundary': False})
    path = tmp_path / 'facts.sqlite'
    initialize(path)
    row = dict(instrument_id='600519.XSHG', trade_day='2026-09-01',
               open=10, high=12, low=9, close=11, volume=100, amount=None)
    manifest = dict(aliases={'600519': '600519.XSHG'}, start='2026-09-01', end='2026-09-30')
    publication = import_daily(path, [row], batch_key='profile', input_manifest=manifest)
    reader = stock_daily_reader(path, publication['id'])
    empty = lambda **kwargs: {'ok': False, 'data': {'records': []}, 'error': 'not_in_scope'}
    result = profile.build_stock_profile('600519', as_of_date='2026-09-30',
        daily_reader=reader, basic_reader=empty, financial_reader=empty)
    assert result['data']['daily_summary']['recent_rows'][0]['volume'] == 100
    assert result['data']['daily_summary']['latest_close'] == 11
    historical = next(item for item in result['data']['source_summary'] if item['label'] == 'historical_quote')
    assert historical['source_id'] == 'qdc/local'


def test_stock_profile_http_uses_daily_dependency(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import stocks
    from app.stock_research import profile
    monkeypatch.setattr(profile, '_financial_boundary_summary', lambda symbol: {'is_boundary': False})
    path = tmp_path / 'facts.sqlite'
    initialize(path)
    row = dict(instrument_id='600519.XSHG', trade_day='2026-09-01',
               open=10, high=12, low=9, close=11, volume=100, amount=None)
    manifest = dict(aliases={'600519': '600519.XSHG'}, start='2026-09-01', end='2026-09-30')
    publication = import_daily(path, [row], batch_key='http', input_manifest=manifest)
    reader = stock_daily_reader(path, publication['id'])
    empty = lambda **kwargs: {'ok': False, 'data': {'records': []}, 'error': 'not_in_scope'}

    def build(symbol, lookback_days, daily_reader):
        return profile.build_stock_profile(symbol, lookback_days=lookback_days,
            as_of_date='2026-09-30', daily_reader=daily_reader, basic_reader=empty,
            financial_reader=empty)

    monkeypatch.setattr(stocks, 'build_stock_profile', build)
    app = FastAPI()
    app.include_router(stocks.router, prefix='/api/v2')
    app.dependency_overrides[stocks.profile_daily_reader] = lambda: reader
    response = TestClient(app).get('/api/v2/stocks/600519/profile')
    assert response.status_code == 200
    assert response.json()['data']['daily_summary']['recent_rows'][0]['volume'] == 100
