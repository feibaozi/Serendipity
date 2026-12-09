import json

from fastapi.testclient import TestClient

from app.main import app
from app.db.connection import get_conn, init_db
from app.research.service import build_research_sample_readiness


def _insert_event(conn, event_id, event_date, domain_id='demo'):
    conn.execute(
        """
        INSERT INTO research_event_v2
        (research_event_id, event_time, event_type, domain_id, theme_id, scope_status, status, metadata_json, created_at)
        VALUES (?, ?, 'theme_push', ?, ?, 'resolved', 'active', '{}', ?)
        """,
        (event_id, f'{event_date}T09:30:00+08:00', domain_id, event_id, f'{event_date}T10:00:00+08:00'),
    )


def _insert_settled_return(conn, event_id, horizon):
    detail = {
        'attribution': {
            'stocks': [{'stock_code': '000001', 'contribution_pct': 2.0}],
        },
    }
    conn.execute(
        """
        INSERT INTO research_basket_return_v2
        (research_event_id, horizon_days, calc_date, benchmark_return_pct, status, detail_json, created_at)
        VALUES (?, ?, '2026-08-16', 1.0, 'settled', ?, '2026-08-16T10:00:00+08:00')
        """,
        (event_id, horizon, json.dumps(detail)),
    )


def test_research_sample_readiness_reaches_phase_d_gate(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'sample_ready.db')
    init_db()
    conn = get_conn()
    try:
        for index, event_date in enumerate(('2026-08-01', '2026-08-08', '2026-08-15'), start=1):
            event_id = f're_sample_{index}'
            _insert_event(conn, event_id, event_date)
            for horizon in (5, 10, 20):
                _insert_settled_return(conn, event_id, horizon)
        conn.commit()
    finally:
        conn.close()

    result = build_research_sample_readiness()

    assert result['ok'] is True
    data = result['data']
    assert data['status'] == 'ready'
    assert data['phase_d_ready'] is True
    assert data['event_count'] == 3
    assert data['span_days'] == 15
    assert all(item['settled_event_count'] == 3 for item in data['horizons'])
    assert all(rule['status'] == 'hit' for rule in data['rule_checks'])
    assert data['writes_performed'] is False
    assert data['future_data_used'] is False


def test_research_sample_readiness_marks_insufficient_sample(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'sample_partial.db')
    init_db()
    conn = get_conn()
    try:
        _insert_event(conn, 're_sample_only', '2026-08-14')
        _insert_settled_return(conn, 're_sample_only', 5)
        conn.commit()
    finally:
        conn.close()

    result = build_research_sample_readiness()

    assert result['data']['status'] == 'partial'
    assert result['data']['phase_d_ready'] is False
    assert result['data']['event_count'] == 1
    assert result['data']['horizons'][0]['settled_event_count'] == 1
    assert result['data']['horizons'][1]['settled_event_count'] == 0


def test_research_sample_readiness_exposes_domain_comparison_gate(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'sample_domain_gate.db')
    init_db()
    conn = get_conn()
    try:
        for domain_id in ('domain_a', 'domain_b'):
            for index in range(1, 11):
                event_id = f're_{domain_id}_{index}'
                _insert_event(conn, event_id, f'2026-08-{index:02d}', domain_id=domain_id)
                for horizon in (5, 10, 20):
                    _insert_settled_return(conn, event_id, horizon)
        conn.commit()
    finally:
        conn.close()

    result = build_research_sample_readiness()

    assert result['ok'] is True
    data = result['data']
    assert data['comparison_gate']['ready'] is True
    assert data['comparison_gate']['qualifying_domain_count'] == 2
    assert len(data['domain_readiness']) == 2
    assert all(item['strong_comparison_ready'] is True for item in data['domain_readiness'])
    assert all(item['event_count'] == 10 for item in data['domain_readiness'])


def test_research_sample_readiness_api(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(api_research, 'build_research_sample_readiness', lambda: {
        'ok': True,
        'data': {'status': 'partial', 'phase_d_ready': False},
        'error': None,
    })

    response = TestClient(app).get('/api/v2/research/sample-readiness')

    assert response.status_code == 200
    assert response.json()['data']['status'] == 'partial'
