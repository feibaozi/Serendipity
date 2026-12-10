from fastapi.testclient import TestClient

from app.main import app
from app.research.service import (
    calculate_basket_returns,
    build_research_event_conclusion_readiness,
    create_research_event_from_theme,
    build_research_tracking_summary,
    build_research_review_summary,
    get_research_event,
    list_research_events,
    preview_research_event_from_theme,
    settle_deferred_research_event,
)


def _fake_daily_reader(symbol, start_date=None, end_date=None, limit=120):
    prices = {
        '000001': [10, 11, 12, 13, 14, 15],
        '600519': [100, 98, 102, 104, 105, 106],
        '000300.SH': [5, 5.1, 5.2, 5.0, 5.3, 5.4],
    }[symbol]
    records = []
    for index, close in enumerate(prices):
        records.append({'date': f'2026-08-0{index + 1}', 'close': close})
    return {'ok': True, 'data': {'records': records, 'source': {'source_id': 'fake/daily'}}, 'error': None}


def _fake_theme_reader(domain_id, theme_id, stock_limit=5, include_stock_scores=False, **kwargs):
    return {
        'ok': True,
        'data': {
            'theme': {
                'theme_id': theme_id,
                'theme_name': 'Demo Theme',
                'stocks': [
                    {'stock_code': '000001', 'stock_name': '平安银行'},
                    {'stock_code': '600519', 'stock_name': '贵州茅台'},
                ],
                'bottleneck_score': {'total_score': 72},
            }
        },
        'error': None,
    }


def test_calculate_basket_returns_equal_weight():
    basket = [
        {'stock_code': '000001', 'stock_name': '平安银行', 'weight': 0.5, 'entry_trade_date': '2026-08-01'},
        {'stock_code': '600519', 'stock_name': '贵州茅台', 'weight': 0.5, 'entry_trade_date': '2026-08-01'},
    ]

    result = calculate_basket_returns(basket, horizons=[1, 3], daily_reader=_fake_daily_reader)

    assert result[0]['horizon_days'] == 1
    assert result[0]['status'] == 'settled'
    assert result[0]['basket_return_pct'] == 4.0
    assert result[0]['benchmark_return_pct'] == 2.0
    assert result[0]['excess_return_pct'] == 2.0
    assert result[1]['basket_return_pct'] == 17.0
    assert result[1]['benchmark_return_pct'] == 0.0
    assert result[1]['excess_return_pct'] == 17.0
    assert result[1]['detail']['settled_count'] == 2
    assert len(result[1]['detail']['curve']) == 4
    assert result[1]['detail']['curve'][-1]['basket_return_pct'] == 17.0
    assert result[1]['detail']['curve'][-1]['excess_return_pct'] == 17.0
    assert result[1]['detail']['stocks'][0]['contribution_pct'] == 15.0
    assert result[1]['detail']['stocks'][1]['contribution_pct'] == 2.0
    assert result[1]['detail']['attribution']['top_contributors'][0]['stock_code'] == '000001'
    assert result[1]['detail']['attribution']['top1_abs_concentration_pct'] == 88.24
    review = result[1]['detail']['review']
    assert review['verdict'] == '显著跑赢基准'
    assert review['method'] == 'equal_weight_basket_vs_hs300_index'
    assert review['structured']['conclusion']['code'] == 'significant_outperformance'
    assert any(rule['rule_id'] == 'significant_outperformance' and rule['status'] == 'hit' for rule in review['rules'])
    assert any(rule['rule_id'] == 'single_stock_driven' and rule['status'] == 'hit' for rule in review['rules'])


def test_create_research_event_from_theme_roundtrip(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'serendipity_v2_research_test.db')
    connection.init_db()

    created = create_research_event_from_theme(
        'demo',
        'leaf',
        stock_limit=2,
        event_time='2026-08-01T09:30:00+00:00',
        horizons=[1, 3],
        benchmark_symbol='000300.SH',
        source_context={
            'source_type': 'daily_brief',
            'brief_date': '2026-08-01',
            'entry_point': 'daily_research_brief',
        },
        theme_reader=_fake_theme_reader,
        daily_reader=_fake_daily_reader,
    )

    assert created['ok'] is True
    event_id = created['data']['event']['research_event_id']
    loaded = get_research_event(event_id)

    assert loaded['ok'] is True
    assert loaded['data']['event']['event_type'] == 'theme_push'
    assert len(loaded['data']['basket']) == 2
    assert loaded['data']['basket'][0]['weight'] == 0.5
    assert loaded['data']['returns'][0]['status'] == 'settled'
    assert loaded['data']['returns'][0]['benchmark_return_pct'] == 2.0
    assert loaded['data']['returns'][0]['excess_return_pct'] == 2.0
    assert loaded['data']['returns'][0]['detail']['curve'][-1]['excess_return_pct'] == 2.0
    assert loaded['data']['returns'][0]['detail']['review']['method'] == 'equal_weight_basket_vs_hs300_index'
    assert loaded['data']['returns'][0]['detail']['attribution']['stocks'][0]['contribution_pct'] is not None


def test_theme_push_can_fill_standard_settlement_horizons(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'serendipity_v2_theme_settlement_test.db')
    connection.init_db()

    def long_daily_reader(symbol, start_date=None, end_date=None, limit=120):
        base = 10.0 if symbol == '000001' else 100.0 if symbol == '600519' else 5.0
        return {
            'ok': True,
            'data': {
                'records': [
                    {'date': f'2026-08-{day:02d}', 'close': base + day / 10}
                    for day in range(1, 32)
                ],
                'source': {'source_id': 'fake/long-daily'},
            },
            'error': None,
        }

    created = create_research_event_from_theme(
        'demo',
        'leaf',
        stock_limit=2,
        event_time='2026-08-01T09:30:00+00:00',
        horizons=[1, 5, 20, 60],
        theme_reader=_fake_theme_reader,
        daily_reader=long_daily_reader,
    )
    event_id = created['data']['event']['research_event_id']
    initial = get_research_event(event_id)
    assert initial['ok'] is True
    assert [row['horizon_days'] for row in initial['data']['returns']] == [1, 5, 20, 60]

    settled = settle_deferred_research_event(
        event_id,
        daily_reader=long_daily_reader,
        benchmark_reader=long_daily_reader,
    )
    assert settled['ok'] is True
    assert settled['data']['settled'] is True
    assert [row['horizon_days'] for row in settled['data']['returns']] == [5, 10, 20]

    loaded = get_research_event(event_id)
    assert [row['horizon_days'] for row in loaded['data']['returns']] == [1, 5, 10, 20, 60]
    assert loaded['data']['event']['metadata']['settlement_status'] == 'settled'


def test_theme_push_persists_source_context(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'serendipity_v2_source_context_test.db')
    connection.init_db()

    created = create_research_event_from_theme(
        'demo',
        'leaf',
        stock_limit=2,
        event_time='2026-08-01T09:30:00+00:00',
        horizons=[1],
        source_context={
            'source_type': 'daily_brief',
            'brief_date': '2026-08-01',
            'entry_point': 'daily_research_brief',
            'verdict': 'watch',
        },
        theme_reader=_fake_theme_reader,
        daily_reader=_fake_daily_reader,
    )

    assert created['ok'] is True
    event_id = created['data']['event']['research_event_id']
    loaded = get_research_event(event_id)
    context = loaded['data']['event']['metadata']['source_context']

    assert context['source_type'] == 'daily_brief'
    assert context['brief_date'] == '2026-08-01'
    assert context['verdict'] == 'watch'


def test_theme_push_preview_is_read_only_and_matches_basket_rules(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'serendipity_v2_preview_test.db')
    connection.init_db()
    preview = preview_research_event_from_theme(
        'demo',
        'leaf',
        stock_limit=2,
        event_time='2026-08-01T09:30:00+00:00',
        source_context={'source_type': 'daily_brief'},
        theme_reader=_fake_theme_reader,
    )

    assert preview['ok'] is True
    data = preview['data']
    assert data['preview_version'] == 'research_event_preview_v1'
    assert data['event']['event_date'] == '2026-08-01'
    assert [row['stock_code'] for row in data['basket']] == ['000001', '600519']
    assert sum(row['weight'] for row in data['basket']) == 1.0
    assert data['policy']['read_only'] is True
    assert data['policy']['writes_performed'] is False
    assert data['policy']['returns_calculated'] is False

    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        assert conn.execute('SELECT COUNT(*) FROM research_event_v2').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM research_basket_v2').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM research_basket_return_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_theme_push_excludes_confirmed_financial_boundary_from_basket(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'serendipity_v2_boundary_preview.db')
    connection.init_db()
    monkeypatch.setattr(
        'app.research.service.list_confirmed_financial_exemption_cells',
        lambda: [{
            'case_id': 'exc-1',
            'stock_code': '000001',
            'report_period': '2026-06-30',
            'field': 'netprofit_yoy',
        }],
    )

    preview = preview_research_event_from_theme(
        'demo',
        'leaf',
        stock_limit=2,
        event_time='2026-08-01T09:30:00+00:00',
        source_context={'source_type': 'daily_brief'},
        theme_reader=_fake_theme_reader,
    )

    assert preview['ok'] is True
    assert [row['stock_code'] for row in preview['data']['basket']] == ['600519']
    assert preview['data']['basket'][0]['weight'] == 1.0
    assert preview['data']['selection_summary']['excluded_exception_count'] == 1
    assert preview['data']['selection_summary']['excluded_exception_stock_codes'] == ['000001']
    assert preview['data']['policy']['excluded_exception_count'] == 1


def test_theme_push_is_idempotent_by_source_and_event_date(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'serendipity_v2_theme_idempotency_test.db')
    connection.init_db()
    payload = {
        'source_type': 'daily_brief',
        'entry_point': 'daily_research_brief',
        'brief_date': '2026-08-01',
    }
    first = create_research_event_from_theme(
        'demo', 'leaf', stock_limit=2, event_time='2026-08-01T09:30:00+00:00',
        horizons=[1], source_context=payload, theme_reader=_fake_theme_reader,
        daily_reader=_fake_daily_reader,
    )
    second = create_research_event_from_theme(
        'demo', 'leaf', stock_limit=2, event_time='2026-08-01T09:30:00+00:00',
        horizons=[1], user_note='重复点击', source_context=payload,
        theme_reader=_fake_theme_reader, daily_reader=_fake_daily_reader,
    )
    assert first['data']['created'] is True
    assert second['data']['already_exists'] is True
    assert second['data']['event']['research_event_id'] == first['data']['event']['research_event_id']

    different_source = create_research_event_from_theme(
        'demo', 'leaf', stock_limit=2, event_time='2026-08-01T09:30:00+00:00',
        horizons=[1], source_context={'source_type': 'theme_push'},
        theme_reader=_fake_theme_reader, daily_reader=_fake_daily_reader,
    )
    assert different_source['data']['event']['research_event_id'] != first['data']['event']['research_event_id']

    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT COUNT(*) FROM research_event_v2').fetchone()[0] == 2
        assert conn.execute('SELECT COUNT(*) FROM research_basket_v2').fetchone()[0] == 4
    finally:
        conn.close()


def test_research_tracking_summary_keeps_partial_and_missing_explicit():
    partial = build_research_tracking_summary([
        {'horizon_days': 5, 'status': 'settled'},
        {'horizon_days': 10, 'status': 'ongoing'},
        {'horizon_days': 20, 'status': 'insufficient_data'},
    ])
    assert partial['status'] == 'partial'
    assert partial['settled_horizons'] == [5]
    assert partial['pending_horizons'] == [10]
    assert partial['insufficient_horizons'] == [20]

    created = build_research_tracking_summary([])
    assert created['status'] == 'created'
    assert created['horizon_status']['5']['status'] == 'missing'


def test_research_event_conclusion_readiness_exposes_evidence_and_horizon_gaps():
    complete_chain = {
        'status': 'complete',
        'available_count': 4,
        'required_count': 4,
        'future_data_used': False,
        'missing_nodes': [],
    }
    settled = [
        {'horizon_days': horizon, 'status': 'settled', 'excess_return_pct': 1.5}
        for horizon in (5, 10, 20)
    ]

    ready = build_research_event_conclusion_readiness(
        decision_chain=complete_chain,
        horizons=settled,
        event_date='2026-08-21',
    )
    assert ready['status'] == 'ready'
    assert ready['label'] == '完整结论可用'
    assert ready['missing_horizons'] == []
    assert ready['decision_evidence_ready'] is True

    partial = build_research_event_conclusion_readiness(
        decision_chain=complete_chain,
        horizons=settled[:1],
        event_date='2026-08-21',
    )
    assert partial['status'] == 'partial'
    assert partial['missing_horizons'] == [10, 20]
    assert 'T+10' in partial['reason']
    assert 'T+20' in partial['next_action']

    insufficient = build_research_event_conclusion_readiness(
        decision_chain=None,
        horizons=[],
        event_date='2026-08-21',
    )
    assert insufficient['status'] == 'insufficient'
    assert insufficient['missing_decision_nodes'] == []
    assert insufficient['missing_horizons'] == [5, 10, 20]

    future_data = build_research_event_conclusion_readiness(
        decision_chain={**complete_chain, 'future_data_used': True},
        horizons=settled,
        event_date='2026-08-21',
    )
    assert future_data['status'] == 'insufficient'
    assert future_data['next_action'] == '移除未来数据引用并重新生成事件日证据。'


def test_research_api_endpoints(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        'create_research_event_from_theme',
        lambda domain_id, theme_id, stock_limit=5, weight_mode='equal', event_time=None, user_note=None, horizons=None, benchmark_symbol=None, benchmark_name=None, source_context=None: {
            'ok': True,
            'data': {'event': {'research_event_id': 're_test', 'domain_id': domain_id, 'theme_id': theme_id}, 'basket': [], 'returns': []},
            'error': None,
        },
    )
    monkeypatch.setattr(
        api_research,
        'preview_research_event_from_theme',
        lambda **kwargs: {
            'ok': True,
            'data': {
                'preview_version': 'research_event_preview_v1',
                'event': {'research_event_id': 're_preview', 'event_date': '2026-08-01'},
                'basket': [],
                'already_exists': False,
            },
            'error': None,
        },
    )
    monkeypatch.setattr(
        api_research,
        'list_research_events',
        lambda limit=20: {'ok': True, 'data': {'events': [{'research_event_id': 're_test'}], 'event_count': 1}, 'error': None},
    )
    monkeypatch.setattr(
        api_research,
        'get_research_event',
        lambda research_event_id: {'ok': True, 'data': {'event': {'research_event_id': research_event_id}, 'basket': [], 'returns': []}, 'error': None},
    )
    client = TestClient(app)

    post_response = client.post('/api/v2/research/theme-push/demo/leaf', json={'stock_limit': 2, 'horizons': [1, 5], 'benchmark_symbol': '000300.SH'})
    preview_response = client.post('/api/v2/research/theme-push-preview/demo/leaf', json={'stock_limit': 2})
    list_response = client.get('/api/v2/research/events')
    detail_response = client.get('/api/v2/research/events/re_test')

    assert post_response.status_code == 200
    assert post_response.json()['data']['event']['research_event_id'] == 're_test'
    assert preview_response.status_code == 200
    assert preview_response.json()['data']['preview_version'] == 'research_event_preview_v1'
    assert list_response.json()['data']['event_count'] == 1
    assert detail_response.json()['data']['event']['research_event_id'] == 're_test'



def test_get_research_event_never_recalculates_or_writes_returns(monkeypatch, tmp_path):
    from app.db import connection
    from app.db.connection import get_conn, init_db
    from app.research import service

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'serendipity_v2_legacy_research_test.db')
    connection.init_db()
    created = create_research_event_from_theme(
        'demo',
        'leaf',
        stock_limit=2,
        event_time='2026-08-01T09:30:00+00:00',
        horizons=[1, 3],
        benchmark_symbol='000300.SH',
        theme_reader=_fake_theme_reader,
        daily_reader=_fake_daily_reader,
    )
    event_id = created['data']['event']['research_event_id']

    init_db()
    conn = get_conn()
    try:
        conn.execute("UPDATE research_basket_return_v2 SET benchmark_return_pct=NULL, excess_return_pct=NULL, detail_json=? WHERE research_event_id=?", ('{"stocks": [], "settled_count": 2, "stock_count": 2}', event_id))
        conn.commit()
    finally:
        conn.close()

    def forbidden(*args, **kwargs):
        raise AssertionError('Reading a research event must not calculate or persist returns')

    monkeypatch.setattr(service, 'calculate_basket_returns', forbidden)
    monkeypatch.setattr(service, '_persist_returns', forbidden)
    monkeypatch.setattr(service, 'init_db', forbidden)
    loaded = service.get_research_event(event_id)

    assert loaded['ok'] is True
    assert loaded['data']['returns'][0]['benchmark_return_pct'] is None
    assert loaded['data']['returns'][0]['excess_return_pct'] is None
    assert 'curve' not in loaded['data']['returns'][0]['detail']
    response = TestClient(app).get(f'/api/v2/research/events/{event_id}')
    assert response.status_code == 200
    assert response.json()['data']['returns'] == loaded['data']['returns']


def test_preview_passes_fixed_observation_cutoff_to_theme_reader():
    from app.db.connection import init_db
    init_db()
    calls = []

    def reader(**kwargs):
        calls.append(kwargs)
        return _fake_theme_reader(**kwargs)

    result = preview_research_event_from_theme('demo', 'leaf', event_time='2026-10-23T16:00:00+08:00', theme_reader=reader)
    assert result['ok'] is True
    assert calls[0]['fact_date'] == '2026-10-23'
    assert calls[0]['review_date'] == '2026-10-23'
    assert calls[0]['analysis_cutoff'] == '2026-10-23T16:00:00+08:00'
    assert calls[0]['include_review_context'] is False


def test_preview_rejects_a_scope_from_another_date_before_reading_theme(monkeypatch):
    from app.research import service
    monkeypatch.setattr(service, 'resolve_universe_scope', lambda _: {
        'status': 'resolved', 'snapshot': {'as_of_date': '2026-10-23'},
    })
    def forbidden(**kwargs):
        raise AssertionError('Mismatched scope must be rejected before loading latest theme inputs')
    result = service.preview_research_event_from_theme('demo', 'leaf',
        event_time='2026-10-27T16:00:00+08:00', universe_snapshot_id='scope-10-23', theme_reader=forbidden)
    assert result['ok'] is False
    assert result['error'] == 'research_event_universe_date_mismatch'



def test_list_research_events_includes_review_summary(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'serendipity_v2_research_list_test.db')
    connection.init_db()
    created = create_research_event_from_theme(
        'demo',
        'leaf',
        stock_limit=2,
        event_time='2026-08-01T09:30:00+00:00',
        horizons=[1, 3, 5],
        benchmark_symbol='000300.SH',
        theme_reader=_fake_theme_reader,
        daily_reader=_fake_daily_reader,
    )
    assert created['ok'] is True

    listed = list_research_events(limit=10)

    assert listed['ok'] is True
    event = listed['data']['events'][0]
    summary = event['review_summary']
    assert summary['version'] == 'research_review_summary_v1'
    assert summary['horizons'][0]['horizon_days'] == 5
    assert summary['horizons'][0]['excess_return_pct'] == 20.0
    assert summary['conclusion']['code'] == 'settlement_incomplete'
    assert summary['basket']['stock_count'] == 2
    assert summary['tracking']['status'] == 'partial'
    assert summary['tracking']['settled_horizons'] == [5]
    assert summary['conclusion_readiness']['status'] == 'partial'
    assert summary['conclusion_readiness']['missing_horizons'] == [10, 20]


def test_research_review_summary_blocks_incomplete_standard_settlement(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'serendipity_v2_review_summary_test.db')
    connection.init_db()
    created = create_research_event_from_theme(
        'demo',
        'leaf',
        stock_limit=2,
        event_time='2026-08-01T09:30:00+00:00',
        horizons=[1, 3, 5],
        benchmark_symbol='000300.SH',
        theme_reader=_fake_theme_reader,
        daily_reader=_fake_daily_reader,
    )
    event_id = created['data']['event']['research_event_id']

    result = build_research_review_summary(event_id)

    assert result['ok'] is True
    data = result['data']
    assert data['version'] == 'research_review_summary_v1'
    assert data['read_only'] is True
    assert [row['horizon_days'] for row in data['horizons']] == [5, 10, 20]
    assert data['horizons'][0]['status'] == 'settled'
    assert data['horizons'][1]['status'] == 'missing'
    assert data['conclusion']['code'] == 'settlement_incomplete'
    assert data['conclusion_readiness']['status'] == 'partial'
    assert data['conclusion_readiness']['missing_horizons'] == [10, 20]
    assert data['quality_status'] == 'insufficient_data'
    assert data['calculation_policy']['unsettled_excluded_from_conclusion'] is True
    assert data['action_context']['event_date'] == '2026-08-01'
    assert data['action_context']['signal_filter'] == {
        'domain_id': 'demo',
        'theme_id': 'leaf',
        'snapshot_date': '2026-08-01',
        'action_label': None,
    }
    assert data['action_context']['contributor_stock_codes'] == ['000001']
    assert '2026-08-01' in data['evidence']['source_dates']
    assert data['evidence']['observation_dates'] == []


def test_research_review_summary_api(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        'build_research_review_summary',
        lambda research_event_id: {
            'ok': True,
            'data': {'version': 'research_review_summary_v1', 'research_event_id': research_event_id},
            'error': None,
        },
    )

    response = TestClient(app).get('/api/v2/research/events/re_test/review-summary')

    assert response.status_code == 200
    assert response.json()['data']['version'] == 'research_review_summary_v1'
