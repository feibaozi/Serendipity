from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from app.main import app
from app.api import research as research_api
from app.research import service


def _preview() -> dict:
    return {
        'preview_id': 'rep_0123456789abcdef01234567',
        'domain_id': 'demo',
        'universe_snapshot_id': 'scope-1',
        'theme_id': 'theme-a',
        'theme_name': 'Theme A',
        'stock_code': '000001.SZ',
        'stock_name': 'Example Co',
        'event_date': '2026-08-04',
        'status': 'active',
        'lifecycle': {
            'first_signal_date': '2026-08-04',
            'last_signal_date': '2026-08-05',
            'active_days': 2,
            'current_streak': 2,
            'reentry_count': 0,
            'current_action_label': 'candidate',
            'peak_action_label': 'candidate',
        },
        'score_range': {'theme_score_min': 62, 'theme_score_max': 73},
        'timeline': [{'trade_date': '2026-08-04', 'action_label': 'candidate'}],
        'evidence': {'source_ids': ['fixture'], 'quality_statuses': ['partial'], 'future_data_used': False},
    }


def test_confirmed_historical_preview_is_idempotent_and_defers_returns(monkeypatch, tmp_path):
    db_path = tmp_path / 'research.sqlite'

    def connect():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn

    conn = connect()
    conn.executescript(
        '''
        CREATE TABLE research_event_v2 (
            research_event_id TEXT PRIMARY KEY,
            event_time TEXT,
            event_type TEXT,
            domain_id TEXT,
            theme_id TEXT,
            chain_node_id TEXT,
            universe_snapshot_id TEXT,
            scope_status TEXT,
            source_score_record_key TEXT,
            user_note TEXT,
            status TEXT,
            metadata_json TEXT,
            created_at TEXT
        );
        CREATE TABLE research_basket_v2 (
            research_event_id TEXT,
            universe_snapshot_id TEXT,
            stock_code TEXT,
            stock_name TEXT,
            weight REAL,
            entry_trade_date TEXT,
            entry_price REAL,
            selection_reason_json TEXT,
            created_at TEXT,
            PRIMARY KEY (research_event_id, stock_code)
        );
        CREATE TABLE research_basket_return_v2 (
            research_event_id TEXT,
            universe_snapshot_id TEXT,
            horizon_days INTEGER,
            calc_date TEXT,
            basket_return_pct REAL,
            benchmark_return_pct REAL,
            excess_return_pct REAL,
            max_drawdown_pct REAL,
            status TEXT,
            detail_json TEXT,
            created_at TEXT
        );
        '''
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(service, 'get_conn', connect)
    monkeypatch.setattr(service, 'init_db', lambda: None)
    monkeypatch.setattr(
        service,
        'resolve_universe_scope',
        lambda snapshot_id: {
            'status': 'resolved',
            'universe_snapshot_id': snapshot_id,
            'is_strict': True,
        },
    )

    first = service.create_research_event_from_historical_preview(_preview())
    second = service.create_research_event_from_historical_preview(_preview())

    assert first['ok'] is True
    assert first['data']['created'] is True
    assert first['data']['already_exists'] is False
    assert first['data']['returns'] == []
    assert second['ok'] is True
    assert second['data']['created'] is False
    assert second['data']['already_exists'] is True
    assert second['data']['returns'] == []

    conn = connect()
    assert conn.execute('SELECT COUNT(*) FROM research_event_v2').fetchone()[0] == 1
    assert conn.execute('SELECT COUNT(*) FROM research_basket_v2').fetchone()[0] == 1
    assert conn.execute('SELECT COUNT(*) FROM research_basket_return_v2').fetchone()[0] == 0
    metadata = conn.execute('SELECT metadata_json FROM research_event_v2').fetchone()[0]
    assert 'returns_deferred' in metadata
    conn.close()


def test_lagged_historical_preview_uses_timeline_date_and_distinct_identity(monkeypatch, tmp_path):
    db_path = tmp_path / 'lagged.sqlite'

    def connect():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn

    conn = connect()
    conn.executescript(
        '''
        CREATE TABLE research_event_v2 (
            research_event_id TEXT PRIMARY KEY, event_time TEXT, event_type TEXT,
            domain_id TEXT, theme_id TEXT, chain_node_id TEXT,
            universe_snapshot_id TEXT, scope_status TEXT, source_score_record_key TEXT,
            user_note TEXT, status TEXT, metadata_json TEXT, created_at TEXT
        );
        CREATE TABLE research_basket_v2 (
            research_event_id TEXT, universe_snapshot_id TEXT, stock_code TEXT,
            stock_name TEXT, weight REAL, entry_trade_date TEXT, entry_price REAL,
            selection_reason_json TEXT, created_at TEXT,
            PRIMARY KEY (research_event_id, stock_code)
        );
        CREATE TABLE research_basket_return_v2 (
            research_event_id TEXT, universe_snapshot_id TEXT, horizon_days INTEGER,
            calc_date TEXT, basket_return_pct REAL, benchmark_return_pct REAL,
            excess_return_pct REAL, max_drawdown_pct REAL, status TEXT,
            detail_json TEXT, created_at TEXT
        );
        '''
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(service, 'get_conn', connect)
    monkeypatch.setattr(service, 'init_db', lambda: None)
    monkeypatch.setattr(
        service,
        'resolve_universe_scope',
        lambda snapshot_id: {'status': 'resolved', 'universe_snapshot_id': snapshot_id, 'is_strict': True},
    )

    preview = _preview()
    preview['timeline'] = [
        {'trade_date': '2026-08-04', 'action_label': 'track'},
        {'trade_date': '2026-08-05', 'action_label': 'research'},
    ]
    result = service.create_research_event_from_historical_preview(
        preview,
        recognition_mode='lagged',
        recognition_date='2026-08-05',
    )

    assert result['ok'] is True
    assert result['data']['created'] is True
    assert result['data']['recognition_mode'] == 'lagged'
    assert result['data']['recognition_date'] == '2026-08-05'
    assert result['data']['event']['event_time'].startswith('2026-08-05T09:30:00')
    assert result['data']['basket'][0]['entry_trade_date'] == '2026-08-05'
    metadata = result['data']['event']['metadata']
    assert metadata['historical_first_signal_date'] == '2026-08-04'
    assert metadata['historical_recognition_date'] == '2026-08-05'
    assert metadata['historical_recognition_mode'] == 'lagged'
    assert metadata['historical_lag_days'] == 1

    first_signal = service.create_research_event_from_historical_preview(preview)
    assert first_signal['ok'] is True
    assert first_signal['data']['event']['research_event_id'] != result['data']['event']['research_event_id']

    invalid = service.create_research_event_from_historical_preview(
        preview,
        recognition_mode='lagged',
        recognition_date='2026-08-06',
    )
    assert invalid['ok'] is False
    assert 'timeline' in invalid['error']

def test_confirmation_api_uses_formal_materialized_replay(monkeypatch):
    preview = _preview()
    replay = {
        'domain_id': 'demo',
        'universe_snapshot_id': 'scope-1',
        'formal_materialization_confirmed': True,
        'materialization_readiness': {'status': 'passed'},
    }
    calls: list[dict] = []

    monkeypatch.setattr(research_api, 'replay_historical_materialized_analysis', lambda **kwargs: replay)
    monkeypatch.setattr(
        research_api,
        'build_historical_research_event_linkage',
        lambda replay_result, limit: {'events': [preview]},
    )

    def confirm(preview_result, *, user_note=None):
        calls.append({'preview': preview_result, 'user_note': user_note})
        return {
            'ok': True,
            'data': {
                'event': {'research_event_id': 're_0123456789abcdef01234567'},
                'basket': [],
                'returns': [],
                'preview_id': preview_result['preview_id'],
                'created': True,
                'already_exists': False,
            },
            'error': None,
        }

    monkeypatch.setattr(research_api, 'create_research_event_from_historical_preview', confirm)
    response = TestClient(app).post(
        '/api/v2/research/historical-preview/confirm',
        json={
            'start_date': '2026-08-03',
            'end_date': '2026-08-06',
            'domain_id': 'demo',
            'universe_snapshot_id': 'scope-1',
            'preview_id': preview['preview_id'],
            'mode': 'partial',
            'user_note': 'manual confirmation',
        },
    )

    assert response.status_code == 200
    assert response.json()['ok'] is True
    assert calls[0]['preview']['preview_id'] == preview['preview_id']
    assert calls[0]['user_note'] == 'manual confirmation'


def test_confirmation_api_blocks_without_formal_materialization(monkeypatch):
    monkeypatch.setattr(
        research_api,
        'replay_historical_materialized_analysis',
        lambda **kwargs: {
            'formal_materialization_confirmed': False,
            'materialization_readiness': {
                'status': 'partial',
                'blocking_reasons': ['historical_analysis_materialization_coverage_incomplete'],
            },
        },
    )

    response = TestClient(app).post(
        '/api/v2/research/historical-preview/confirm',
        json={
            'start_date': '2026-08-03',
            'end_date': '2026-08-06',
            'domain_id': 'demo',
            'universe_snapshot_id': 'scope-1',
            'preview_id': 'rep_0123456789abcdef01234567',
            'mode': 'partial',
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload['ok'] is False
    assert payload['data']['status'] == 'partial'
    assert '正式物化覆盖不完整' in payload['error']


def test_historical_settlement_writes_t5_t10_t20_and_is_idempotent(monkeypatch, tmp_path):
    db_path = tmp_path / 'settlement.sqlite'

    def connect():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn

    conn = connect()
    conn.executescript(
        '''
        CREATE TABLE research_event_v2 (
            research_event_id TEXT PRIMARY KEY, event_time TEXT, event_type TEXT,
            domain_id TEXT, theme_id TEXT, chain_node_id TEXT,
            universe_snapshot_id TEXT, scope_status TEXT, source_score_record_key TEXT,
            user_note TEXT, status TEXT, metadata_json TEXT, created_at TEXT
        );
        CREATE TABLE research_basket_v2 (
            research_event_id TEXT, universe_snapshot_id TEXT, stock_code TEXT,
            stock_name TEXT, weight REAL, entry_trade_date TEXT, entry_price REAL,
            selection_reason_json TEXT, created_at TEXT,
            PRIMARY KEY (research_event_id, stock_code)
        );
        CREATE TABLE research_basket_return_v2 (
            research_event_id TEXT, universe_snapshot_id TEXT, horizon_days INTEGER,
            calc_date TEXT, basket_return_pct REAL, benchmark_return_pct REAL,
            excess_return_pct REAL, max_drawdown_pct REAL, status TEXT,
            detail_json TEXT, created_at TEXT,
            PRIMARY KEY (research_event_id, horizon_days, calc_date)
        );
        '''
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(service, 'get_conn', connect)
    monkeypatch.setattr(service, 'init_db', lambda: None)
    monkeypatch.setattr(
        service,
        'resolve_universe_scope',
        lambda snapshot_id: {'status': 'resolved', 'universe_snapshot_id': snapshot_id, 'is_strict': True},
    )

    created = service.create_research_event_from_historical_preview(_preview())
    event_id = created['data']['event']['research_event_id']

    def daily_reader(**kwargs):
        rows = [
            {'trade_date': f'202608{day:02d}', 'close': 100 + day}
            for day in range(4, 26)
        ]
        return {'ok': True, 'data': {'records': rows}}

    first = service.settle_deferred_research_event(
        event_id,
        daily_reader=daily_reader,
        benchmark_reader=daily_reader,
    )
    # A retry can leave an older calculation row in the fact table. The read
    # model must still expose the newest row for each horizon.
    conn = connect()
    conn.execute(
        '''
        INSERT INTO research_basket_return_v2
        (research_event_id, universe_snapshot_id, horizon_days, calc_date,
         basket_return_pct, benchmark_return_pct, excess_return_pct, max_drawdown_pct,
         status, detail_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        (event_id, 'scope-1', 5, '2026-08-01', -99, -1, -98, -99, 'ongoing', '{}', '2026-08-01T09:00:00'),
    )
    conn.commit()
    conn.close()
    latest_detail = service.get_research_event(event_id)
    latest_t5 = next(row for row in latest_detail['data']['returns'] if row['horizon_days'] == 5)
    assert latest_t5['status'] == 'settled'
    assert latest_t5['calc_date'] == first['data']['returns'][0]['calc_date']

    second = service.settle_deferred_research_event(
        event_id,
        daily_reader=daily_reader,
        benchmark_reader=daily_reader,
    )

    assert first['ok'] is True
    assert first['data']['settled'] is True
    assert [row['horizon_days'] for row in first['data']['returns']] == [5, 10, 20]
    assert second['ok'] is True
    assert second['data']['already_settled'] is True
    conn = connect()
    assert conn.execute('SELECT COUNT(*) FROM research_basket_return_v2').fetchone()[0] == 4
    assert '"returns_deferred": false' in conn.execute('SELECT metadata_json FROM research_event_v2').fetchone()[0]
    conn.close()


def test_settlement_api_uses_fixed_historical_horizons(monkeypatch):
    calls: list[tuple[str, list[int]]] = []

    def settle(event_id, *, horizons):
        calls.append((event_id, horizons))
        return {
            'ok': True,
            'data': {
                'event': {'research_event_id': event_id},
                'basket': [],
                'returns': [],
                'settled': False,
                'already_settled': False,
                'horizons': horizons,
            },
            'error': None,
        }

    monkeypatch.setattr(research_api, 'settle_deferred_research_event', settle)
    response = TestClient(app).post(
        '/api/v2/research/events/re_abc/settle',
        json={'horizons': [5, 10, 20]},
    )

    assert response.status_code == 200
    assert response.json()['ok'] is True
    assert calls == [('re_abc', [5, 10, 20])]
