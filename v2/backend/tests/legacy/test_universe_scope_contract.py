from __future__ import annotations

import sqlite3
from pathlib import Path
import pytest

from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_universe.scope import resolve_universe_scope, resolve_universe_scope_for_trade_date
from app.research.service import create_research_event_from_theme, get_research_event
from app.themes.snapshots import list_theme_score_snapshots, persist_theme_score_snapshot


@pytest.fixture(autouse=True)
def isolated_score_configuration(monkeypatch):
    monkeypatch.setattr('app.themes.configuration.score_configuration_hash', lambda domain_id, node_id: 'fixture-config')


def _seed_snapshot(snapshot_id: str, rule_version: str = 'v1.0', rule_id: str = 'TRADABLE_A') -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             status, member_count, excluded_count, insufficient_data_count,
             quality_status, state_quality_status)
            VALUES (?, ?, ?, 'A_SHARE', '2026-08-01',
                    '2026-08-01T10:00:00+00:00', 'completed', 2, 0, 0,
                    'verified', 'verified')
            """,
            (snapshot_id, rule_id, rule_version),
        )
        conn.commit()
    finally:
        conn.close()


def _theme_reader(domain_id, theme_id, stock_limit=5, include_stock_scores=False, **kwargs):
    return {
        'ok': True,
        'data': {
            'theme': {
                'theme_id': theme_id,
                'theme_name': 'Scope Theme',
                'stocks': [{'stock_code': '000001', 'stock_name': 'One Bank'}],
                'bottleneck_score': {'total_score': 72},
            }
        },
        'error': None,
    }


def _daily_reader(symbol, start_date=None, end_date=None, limit=120):
    closes = [10, 11, 12]
    return {
        'ok': True,
        'data': {
            'records': [
                {'date': f'2026-08-0{index + 1}', 'close': close}
                for index, close in enumerate(closes)
            ],
            'source': {'source_id': 'fake/daily'},
        },
        'error': None,
    }


def test_scope_resolver_is_explicit_and_never_falls_back(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'scope.db')
    init_db()
    assert resolve_universe_scope(None)['status'] == 'scope_missing'
    assert resolve_universe_scope('missing-snapshot')['status'] == 'scope_not_found'

    init_db()
    _seed_snapshot('uv-scope-a')
    scope = resolve_universe_scope('uv-scope-a')
    assert scope['status'] == 'resolved'
    assert scope['snapshot']['as_of_date'] == '2026-08-01'
    assert scope['is_strict'] is True


def test_scope_resolver_for_trade_date_uses_exact_backtest_snapshot(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'scope-by-date.db')
    init_db()
    _seed_snapshot('uv-scope-date', rule_id='BACKTEST_A')

    scope = resolve_universe_scope_for_trade_date('2026-08-01')

    assert scope['status'] == 'resolved'
    assert scope['resolution_mode'] == 'exact_trade_date'
    assert scope['trade_date'] == '2026-08-01'
    assert scope['universe_snapshot_id'] == 'uv-scope-date'
    assert scope['is_strict'] is True


def test_theme_scores_are_separated_by_universe_scope(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'theme-scope.db')
    init_db()
    _seed_snapshot('uv-scope-a')
    _seed_snapshot('uv-scope-b', rule_version='v1.1')
    theme = {'theme_id': 'leaf', 'theme_name': 'Scope Theme'}
    score = {
        'total_score': 70,
        'source_quality': {'config_hash': 'fixture-config'},
        'score_type': 'theme_mainline',
        'score_version': 'theme_mainline_dynamic_v3',
        'score_schema_version': 'score_v2_protocol_v1',
        'as_of': '2026-08-01T10:00:00+00:00',
    }

    first = persist_theme_score_snapshot('demo', theme, score, 'uv-scope-a')
    second = persist_theme_score_snapshot('demo', theme, score, 'uv-scope-b')
    assert first['universe_snapshot_id'] == 'uv-scope-a'
    assert second['universe_snapshot_id'] == 'uv-scope-b'
    assert first['snapshot_id'] != second['snapshot_id']
    assert list_theme_score_snapshots('demo', 'leaf', universe_snapshot_id='uv-scope-a')['snapshot_count'] == 1
    assert list_theme_score_snapshots('demo', 'leaf', universe_snapshot_id='uv-scope-b')['snapshot_count'] == 1
    assert list_theme_score_snapshots('demo', 'leaf')['scope_status'] == 'scope_missing'
    assert list_theme_score_snapshots('demo', 'leaf')['snapshot_count'] == 0


def test_research_scope_is_persisted_across_event_basket_and_returns(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'research-scope.db')
    init_db()
    _seed_snapshot('uv-scope-a')

    created = create_research_event_from_theme(
        'demo',
        'leaf',
        stock_limit=1,
        event_time='2026-08-01T09:30:00+00:00',
        horizons=[1],
        benchmark_symbol=None,
        universe_snapshot_id='uv-scope-a',
        theme_reader=_theme_reader,
        daily_reader=_daily_reader,
    )
    assert created['ok'] is True
    assert created['data']['event']['scope_status'] == 'resolved'
    assert created['data']['event']['universe_snapshot_id'] == 'uv-scope-a'

    loaded = get_research_event(created['data']['event']['research_event_id'])
    assert loaded['data']['event']['universe_snapshot_id'] == 'uv-scope-a'
    assert loaded['data']['event']['universe_scope']['snapshot']['as_of_date'] == '2026-08-01'
    assert loaded['data']['basket'][0]['universe_snapshot_id'] == 'uv-scope-a'
    assert loaded['data']['returns'][0]['universe_snapshot_id'] == 'uv-scope-a'


def test_scope_endpoint_exposes_missing_scope(monkeypatch, tmp_path: Path):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'scope-api.db')
    response = TestClient(app).get('/api/v2/universe/scope')
    assert response.status_code == 200
    assert response.json()['data']['status'] == 'scope_missing'


def test_legacy_theme_snapshot_unique_constraint_is_migrated(monkeypatch, tmp_path: Path):
    db_path = tmp_path / 'legacy-theme-scope.db'
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: db_path)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE theme_score_snapshot_v2 (
            snapshot_id TEXT PRIMARY KEY,
            domain_id TEXT NOT NULL,
            theme_id TEXT NOT NULL,
            theme_name TEXT,
            score_type TEXT NOT NULL DEFAULT 'theme_mainline',
            score_version TEXT NOT NULL,
            score_schema_version TEXT NOT NULL DEFAULT 'score_v2_protocol_v1',
            snapshot_date TEXT NOT NULL,
            as_of TEXT NOT NULL,
            total_score REAL NOT NULL,
            rating TEXT,
            score_json TEXT NOT NULL DEFAULT '{}',
            source_quality_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(domain_id, theme_id, score_version, snapshot_date)
        )
        """
    )
    conn.execute(
        """
        INSERT INTO theme_score_snapshot_v2
        (snapshot_id, domain_id, theme_id, theme_name, score_type, score_version,
         score_schema_version, snapshot_date, as_of, total_score, rating, score_json,
         source_quality_json, created_at, updated_at)
        VALUES ('legacy-row', 'demo', 'legacy', 'Legacy', 'theme_mainline',
                'theme_mainline_dynamic_v0', 'score_v2_protocol_v1', '2026-08-01',
                '2026-08-01T10:00:00+00:00', 55, 'watch', '{}', '{}',
                '2026-08-01T10:00:00+00:00', '2026-08-01T10:00:00+00:00')
        """
    )
    conn.commit()
    conn.close()

    init_db()
    conn = get_conn()
    try:
        columns = {row[1] for row in conn.execute('PRAGMA table_info(theme_score_snapshot_v2)').fetchall()}
        unique_indexes = []
        for index in conn.execute('PRAGMA index_list(theme_score_snapshot_v2)').fetchall():
            if bool(index[2]):
                unique_indexes.append(
                    tuple(row[2] for row in conn.execute(f'PRAGMA index_info({index[1]})').fetchall())
                )
        legacy_row = conn.execute(
            "SELECT snapshot_id, scope_status, universe_snapshot_id FROM theme_score_snapshot_v2 WHERE snapshot_id=?",
            ('legacy-row',),
        ).fetchone()
    finally:
        conn.close()

    assert {'universe_snapshot_id', 'scope_status'} <= columns
    assert ('domain_id', 'theme_id', 'score_version', 'snapshot_date', 'universe_snapshot_id') in unique_indexes
    assert tuple(legacy_row) == ('legacy-row', 'scope_missing', None)

    _seed_snapshot('uv-legacy-a')
    _seed_snapshot('uv-legacy-b', rule_version='v1.1')
    theme = {'theme_id': 'legacy', 'theme_name': 'Legacy'}
    score = {
        'total_score': 61,
        'source_quality': {'config_hash': 'fixture-config'},
        'score_type': 'theme_mainline',
        'score_version': 'theme_mainline_dynamic_v3',
        'score_schema_version': 'score_v2_protocol_v1',
        'as_of': '2026-08-01T10:00:00+00:00',
    }
    first = persist_theme_score_snapshot('demo', theme, score, 'uv-legacy-a')
    second = persist_theme_score_snapshot('demo', theme, score, 'uv-legacy-b')
    assert first['snapshot_id'] != second['snapshot_id']



