import sqlite3

import pytest

from app.scheduler import runs
from app.platform_data.daily_store import read_daily
from test_platform_daily_import import source


def make_run(source, store, **changes):
    options = dict(symbols=['600519.SH'], start_date='2026-08-31', end_date='2026-09-01',
        task_names=['qdc_daily_publish'], qdc_daily=dict(source_root=str(source),
            store_path=str(store), volume_unit='lots', amount_unit='unconfirmed',
            unit_evidence='fixture contract'))
    options.update(changes)
    return runs.create_daily_run(**options)


def test_explicit_pipeline_publishes_and_reuses_without_other_tasks(source, tmp_path):
    path = tmp_path / 'facts.sqlite'
    run = make_run(source, path)
    runs.execute_daily_run(run['run_id'])
    result = runs.get_pipeline_run(run['run_id'])
    assert result['status'] == 'succeeded'
    stage = result['summary']['qdc_daily_publish']
    assert stage['inserted'] == 2 and stage['observed_keys'] == 2
    assert stage['source_bytes'] > 0
    rows = read_daily(path, instrument_id='600519.XSHG', start='2026-08-31', end='2026-09-01')
    assert rows[0]['volume'] == 300 and rows[0]['amount'] is None
    runs.execute_daily_run(run['run_id'])
    repeated = runs.retry_daily_run(run['run_id'])
    runs.execute_daily_run(repeated['run_id'])
    assert runs.get_pipeline_run(repeated['run_id'])['summary']['qdc_daily_publish']['reused']
    with sqlite3.connect(path) as conn:
        assert conn.execute('SELECT COUNT(*) FROM daily_publication').fetchone()[0] == 1


def test_missing_month_preserves_previous_publication(source, tmp_path):
    path = tmp_path / 'facts.sqlite'
    first = make_run(source, path)
    runs.execute_daily_run(first['run_id'])
    missing = make_run(source, path, end_date='2026-10-01')
    runs.execute_daily_run(missing['run_id'])
    result = runs.get_pipeline_run(missing['run_id'])
    assert result['status'] == 'partial'
    assert result['summary']['qdc_daily_publish']['missing_months'] == ['2026-10']
    with sqlite3.connect(path) as conn:
        assert conn.execute('SELECT COUNT(*) FROM daily_publication').fetchone()[0] == 1


def test_task_is_opt_in_and_requires_explicit_scope(source, tmp_path):
    assert 'qdc_daily_publish' not in runs.DEFAULT_TASKS
    with pytest.raises(ValueError, match='explicit symbols'):
        make_run(source, tmp_path / 'facts.sqlite', symbols=[])
    run = make_run(source, source / 'forbidden.sqlite')
    with pytest.raises(ValueError, match='outside the read-only'):
        runs.execute_daily_run(run['run_id'])
    assert runs.get_pipeline_run(run['run_id'])['status'] == 'failed'
    assert not (source / 'forbidden.sqlite').exists()


def test_existing_scheduler_api_accepts_typed_shadow_scope(source, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scheduler import router

    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    path = tmp_path / 'api-facts.sqlite'
    response = TestClient(app).post('/api/v2/scheduler/runs', json=dict(
        symbols=['600519.SH'], start_date='2026-08-31', end_date='2026-09-01',
        tasks=['qdc_daily_publish'], qdc_daily=dict(source_root=str(source),
            store_path=str(path), volume_unit='lots', unit_evidence='fixture contract')))
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload['ok'], payload
    run = runs.get_pipeline_run(payload['data']['run_id'])
    assert run['status'] == 'succeeded'
    assert run['summary']['qdc_daily_publish']['observed_keys'] == 2
    assert run['config']['qdc_daily']['amount_unit'] == 'unconfirmed'


def test_api_missing_partition_is_not_success_and_keeps_facts_and_pending(source, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scheduler import router

    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    api = TestClient(app)
    path = tmp_path / 'missing-partition.sqlite'
    payload = dict(symbols=['600519.SH'], start_date='2026-08-31', end_date='2026-09-01',
        tasks=['qdc_daily_publish'], qdc_daily=dict(source_root=str(source),
            store_path=str(path), volume_unit='lots', unit_evidence='fixture contract'))
    response = api.post('/api/v2/scheduler/runs', json=payload)
    assert response.status_code == 200 and response.json()['ok']

    def stored_state():
        with sqlite3.connect(path) as conn:
            return {table: conn.execute(f'SELECT * FROM {table}').fetchall()
                    for table in ('daily_publication', 'daily_revision', 'daily_pending')}

    before = stored_state()
    response = api.post('/api/v2/scheduler/runs', json={**payload, 'end_date': '2026-10-01'})
    assert response.status_code == 200 and response.json()['ok']
    run_id = response.json()['data']['run_id']
    observed = api.get('/api/v2/scheduler/runs/' + run_id)
    assert observed.status_code == 200
    run = observed.json()['data']
    assert run['status'] == 'partial'
    assert run['finished_at'] is not None
    assert run['summary']['pipeline_progress']['status'] == 'partial'
    stage = run['summary']['qdc_daily_publish']
    assert stage['status'] == 'blocked'
    assert stage['missing_months'] == ['2026-10']
    assert stage['previous_publication_preserved'] is True
    assert stored_state() == before
    assert max(row['trade_day'] for row in read_daily(path, instrument_id='600519.XSHG',
        start='2026-08-01', end='2026-10-01')) == '2026-09-01'
