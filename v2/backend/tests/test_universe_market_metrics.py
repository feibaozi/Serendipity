from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.stock_daily import upsert_stock_daily_records
from app.db import connection
from app.db.connection import get_conn, init_db
from app.main import app
from app.market_universe.derived_market import (
    build_universe_market_metric,
    get_universe_market_metric,
)


def _seed_universe(snapshot_id: str, codes: list[str], rule_version: str = 'v1.0') -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             status, member_count, excluded_count, insufficient_data_count,
             quality_status, state_quality_status)
            VALUES (?, 'TRADABLE_A', ?, 'A_SHARE', '2026-08-01',
                    '2026-08-01T17:00:00+00:00', 'completed', ?, 0, 0,
                    'verified', 'verified')
            """,
            (snapshot_id, rule_version, len(codes)),
        )
        for code in codes:
            conn.execute(
                """
                INSERT INTO market_universe_member_v2
                (snapshot_id, entity_id, stock_code, canonical_name, is_included,
                 is_tradable, eligibility_status, inclusion_reason, quality_status,
                 state_quality_status)
                VALUES (?, ?, ?, ?, 1, 1, 'included', 'test member', 'verified', 'verified')
                """,
                (snapshot_id, f'entity-{snapshot_id}-{code}', code, f'Name {code}'),
            )
        conn.commit()
    finally:
        conn.close()


def _seed_daily() -> None:
    upsert_stock_daily_records(
        [
            {'trade_date': '2026-08-01', 'stock_code': '000001', 'pct_change': 10.0, 'amount': 100.0},
            {'trade_date': '2026-08-01', 'stock_code': '000002', 'pct_change': -1.0, 'amount': 200.0},
            {'trade_date': '2026-08-01', 'stock_code': '000004', 'pct_change': 0.0, 'amount': 300.0},
        ],
        source_id='fake/daily',
        quality_status='passed',
        fetched_at='2026-08-01T17:30:00+00:00',
    )


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'universe-metrics.db')
    init_db()


def test_universe_market_metric_is_scope_bound_and_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_universe('scope-a', ['000001', '000002', '000003'])
    _seed_universe('scope-b', ['000001', '000004'], rule_version='v1.1')
    _seed_daily()

    first = build_universe_market_metric('scope-a')
    second = build_universe_market_metric('scope-a')
    other = build_universe_market_metric('scope-b')

    assert first['ok'] is True
    assert second['ok'] is True
    assert other['ok'] is True
    metric = first['data']
    assert metric['universe_snapshot_id'] == 'scope-a'
    assert metric['member_count'] == 3
    assert metric['observed_count'] == 2
    assert metric['missing_count'] == 1
    assert metric['coverage_pct'] == 66.6667
    assert metric['up_count'] == 1
    assert metric['down_count'] == 1
    assert metric['limit_up_proxy_count'] == 1
    assert metric['total_amount'] == 300.0
    assert metric['quality_status'] == 'partial'
    assert metric['features']['derivation']['limit_up_proxy_count'].startswith('pct_change >= 9.8')
    assert metric['metric_snapshot_id'] == second['data']['metric_snapshot_id']
    assert other['data']['universe_snapshot_id'] == 'scope-b'
    assert other['data']['flat_count'] == 1

    conn = get_conn()
    try:
        row_count = conn.execute('SELECT COUNT(*) AS count FROM universe_market_metric_daily_v2').fetchone()['count']
    finally:
        conn.close()
    assert row_count == 2
    assert get_universe_market_metric('scope-a')['data']['universe_snapshot_id'] == 'scope-a'
    assert get_universe_market_metric(None)['ok'] is False
    assert get_universe_market_metric(None)['data']['universe_scope']['status'] == 'scope_missing'


def test_universe_market_metric_api_requires_explicit_scope(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_universe('scope-api', ['000001'])
    _seed_daily()
    client = TestClient(app)

    missing = client.get('/api/v2/universe/market-metrics')
    built = client.post('/api/v2/universe/market-metrics/build', json={'universe_snapshot_id': 'scope-api'})
    read = client.get('/api/v2/universe/market-metrics?universe_snapshot_id=scope-api')

    assert missing.status_code == 200
    assert missing.json()['ok'] is False
    assert missing.json()['data']['universe_scope']['status'] == 'scope_missing'
    assert built.status_code == 200
    assert built.json()['data']['universe_snapshot_id'] == 'scope-api'
    assert built.json()['data']['observed_count'] == 1
    assert read.status_code == 200
    assert read.json()['data']['features']['up_count'] == 1
