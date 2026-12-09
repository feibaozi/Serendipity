import pytest

from app.platform_data.board_import import publish_board_import
from app.platform_data.board_reader import PublishedBoardReader
from app.market_discovery.readiness import get_market_discovery_readiness
from test_platform_board_import import prepared


def test_existing_readiness_consumes_published_system_and_joins_members(tmp_path, prepared):
    prepared['data']['dc_member'].append(dict(
        ts_code='BK0145.DC', trade_date='2026-11-04', con_code='000001.SZ'))
    path = tmp_path / 'boards.sqlite'
    publication = publish_board_import(path, prepared)
    calls = []

    def stocks(members, day):
        calls.append((members, day))
        return [dict(symbol='600519.SH', trade_day=day, close=100)]

    reader = PublishedBoardReader(path, publication['publication_id'], stock_rows_reader=stocks)
    result = get_market_discovery_readiness('20261104', sector_code='BK0145.DC',
                                            sector_source_id='eastmoney',
                                            published_reader=reader)
    observed = result['sectors'][0]['observation']
    assert observed['system'] == 'eastmoney'
    assert observed['pct_change'] == 3.21
    assert observed['directory_pct_change'] == -1.46
    assert observed['observed_member_count'] == 2
    assert observed['matched_member_count'] == 1
    assert observed['unmatched_member_count'] == 1
    assert observed['expected_member_count'] is None
    assert result['can_compute_base_anomaly'] is False
    assert result['status'] == 'partial'
    assert result['blocking_reasons'] == []
    assert 'historical_member_completeness_unknown' in result['warnings']
    assert calls == [(['000001.SZ', '600519.SH'], '2026-11-04')]
    with pytest.raises(ValueError, match='classification differs'):
        reader('2026-11-04', sector_source_id='choice/sector')


def test_missing_members_keep_price_observation_readable(tmp_path, prepared):
    prepared['data']['dc_member'] = []
    path = tmp_path / 'boards.sqlite'
    publication = publish_board_import(path, prepared)
    reader = PublishedBoardReader(path, publication['publication_id'],
                                  stock_rows_reader=lambda members, day: [])
    observed = reader.observations('2026-11-04')[0]
    assert observed['price_readable'] is True
    assert observed['member_status'] == 'unknown'
    assert observed['expected_member_count'] is None
    assert reader('2026-11-04')['can_compute_base_anomaly'] is False
    assert reader('2026-11-04')['status'] == 'partial'


def test_selected_board_includes_member_level_daily_observations(tmp_path, prepared):
    prepared['data']['dc_member'].append(dict(
        ts_code='BK0145.DC', trade_date='2026-11-04', con_code='000001.SZ'))
    path = tmp_path / 'boards.sqlite'
    publication = publish_board_import(path, prepared)
    reader = PublishedBoardReader(
        path, publication['publication_id'],
        stock_rows_reader=lambda members, day: [dict(
            symbol='600519.SH', trade_day=day, close=1500, volume=100)],
    )
    readiness = reader('2026-11-04', sector_code='BK0145.DC')
    observation = readiness['sectors'][0]['observation']
    assert observation['expected_member_count'] is None
    assert observation['matched_member_count'] == 1
    assert observation['unmatched_member_count'] == 1
    by_symbol = {row['symbol']: row for row in observation['member_observations']}
    assert by_symbol['600519.SH']['status'] == 'observed'
    assert by_symbol['600519.SH']['daily']['close'] == 1500
    assert by_symbol['000001.SZ']['status'] == 'unmatched'
    assert by_symbol['000001.SZ']['trade_date'] == '2026-11-04'
    assert by_symbol['000001.SZ']['missing_fields'] == ['daily_record']


def test_normal_readiness_http_uses_same_reader(tmp_path, prepared):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import market_discovery
    path = tmp_path / 'boards.sqlite'
    publication = publish_board_import(path, prepared)
    reader = PublishedBoardReader(path, publication['publication_id'],
                                  stock_rows_reader=lambda members, day: [])
    app = FastAPI()
    app.include_router(market_discovery.router, prefix='/api/v2')
    app.dependency_overrides[market_discovery.published_board_reader] = lambda: reader
    response = TestClient(app).get('/api/v2/market-discovery/readiness', params={
        'trade_date': '2026-11-04', 'sector_source_id': 'eastmoney', 'sector_code': 'BK0145.DC'})
    assert response.status_code == 200
    data = response.json()['data']
    assert data['sector_scope']['sector_source_id'] == 'eastmoney'
    assert data['sectors'][0]['observation']['pct_change'] == 3.21
    assert data['can_compute_base_anomaly'] is False
