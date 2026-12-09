from app.api import market_discovery, research
from app.db import connection
from app.market_discovery import readiness as market_discovery_readiness
from app.platform_data.board_import import publish_board_import
from app.platform_data.daily_store import import_daily, initialize
from test_platform_board_import import prepared


def test_default_market_discovery_readiness_keeps_choice_reader(monkeypatch):
    class ChoicePathReached(Exception):
        pass

    published_calls = []

    def published_reader(*args, **kwargs):
        published_calls.append((args, kwargs))

    def resolve_choice_source(source_id):
        assert source_id is None
        raise ChoicePathReached

    monkeypatch.setattr(
        market_discovery_readiness, "resolve_business_sector_source", resolve_choice_source
    )
    try:
        market_discovery_readiness.get_market_discovery_readiness(
            "2026-11-04", published_reader=published_reader
        )
    except ChoicePathReached:
        pass
    else:
        raise AssertionError("default readiness did not continue through the Choice path")
    assert published_calls == []


def test_explicit_eastmoney_readiness_uses_published_reader():
    expected = {"source": "eastmoney"}
    calls = []

    def published_reader(trade_date, **kwargs):
        calls.append((trade_date, kwargs))
        return expected

    result = market_discovery_readiness.get_market_discovery_readiness(
        "2026-11-04", sector_source_id="eastmoney", published_reader=published_reader
    )
    assert result is expected
    assert calls == [("2026-11-04", {
        "sector_type": "all", "sector_code": None, "sector_source_id": "eastmoney"
    })]


def test_normal_app_routes_read_configured_published_board_and_member_daily(
    tmp_path, monkeypatch, prepared
):
    prepared['data']['dc_member'].append(dict(
        ts_code='BK0145.DC', trade_date='2026-11-04', con_code='000001.SZ'))
    board_path = tmp_path / 'boards.sqlite'
    board_publication = publish_board_import(board_path, prepared)
    daily_path = tmp_path / 'members.sqlite'
    initialize(daily_path)
    import_daily(daily_path, [dict(
        instrument_id='600519.XSHG', trade_day='2026-11-04',
        open=1500, high=1510, low=1490, close=1505, volume=1000, amount=2000,
    )], batch_key='board-runtime-members')

    monkeypatch.setenv('SERENDIPITY_BOARD_FACTS_DB', str(board_path))
    monkeypatch.setenv('SERENDIPITY_DAILY_FACTS_DB', str(daily_path))
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'brief.sqlite')
    connection.init_db()

    readiness = market_discovery.market_discovery_readiness(
        trade_date='2026-11-04', sector_type='all', sector_source_id='eastmoney',
        sector_code='BK0145.DC', published_reader=market_discovery.published_board_reader())
    payload = readiness.data
    observation = payload['sectors'][0]['observation']
    assert payload['sector_scope']['sector_source_id'] == 'eastmoney'
    assert payload['status'] == 'partial'
    assert payload['blocking_reasons'] == []
    assert observation['publication_id'] == board_publication['publication_id']
    assert observation['matched_member_count'] == 1
    assert observation['unmatched_member_count'] == 1
    details = {row['symbol']: row for row in observation['member_observations']}
    assert details['600519.SH']['daily']['close'] == 1505
    assert details['000001.SZ']['status'] == 'unmatched'

    brief = research.daily_research_brief(
        trade_date='2026-11-04', domain_id=None, limit=8, as_of=None,
        text_as_of=None, universe_snapshot_id=None,
        published_board_reader=research.brief_board_reader())
    assert brief.ok
    brief_observation = brief.data['market']['sector_observations'][0]
    assert brief_observation['pct_change'] == 3.21
    assert brief_observation['directory_pct_change'] == -1.46
    assert brief_observation['observed_member_count'] == 2
    assert brief_observation['expected_member_count'] is None
