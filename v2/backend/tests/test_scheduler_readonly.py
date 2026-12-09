import sqlite3

import psutil
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.scheduler import router
from app.db import connection
from app.scheduler import runs, runtime
from app.scheduler.reading import read_rows


def client():
    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    return TestClient(app)


def snapshot():
    with sqlite3.connect(connection.get_v2_db_path()) as conn:
        return '\n'.join(conn.iterdump())


def forbid(*args, **kwargs):
    raise AssertionError('Read attempted initialization, repair or execution')


def protect_reads(monkeypatch):
    for module in (runs, runtime):
        monkeypatch.setattr(module, 'init_db', forbid)
        monkeypatch.setattr(module, 'get_conn', forbid)
    monkeypatch.setattr(runs, 'recover_stale_pipeline_runs', forbid)
    monkeypatch.setattr('app.api.scheduler.execute_daily_run', forbid)


@pytest.mark.parametrize('owner_status', ['dead', 'unknown', 'alive'])
def test_scheduler_gets_do_not_repair_or_initialize(monkeypatch, owner_status):
    run = runs.create_daily_run(symbols=[], task_names=['quality_summary'])
    before = snapshot()
    monkeypatch.setattr(runs, '_process_owner_status', lambda owner: owner_status)
    protect_reads(monkeypatch)
    api = client()
    for path in ('status', 'runtime', 'runs', 'runs/' + run['run_id']):
        response = api.get('/api/v2/scheduler/' + path)
        assert response.status_code == 200, response.text
    data = api.get('/api/v2/scheduler/runs/' + run['run_id']).json()['data']
    assert data['status'] == 'queued'
    assert data['owner_observation'] == owner_status
    assert bool(data['observation_notice']) == (owner_status != 'alive')
    assert snapshot() == before


def test_empty_database_reads_do_not_create_file(monkeypatch):
    protect_reads(monkeypatch)
    api = client()
    for path in ('status', 'runtime', 'runs'):
        assert api.get('/api/v2/scheduler/' + path).status_code == 200
    assert runs.get_pipeline_run('missing') is None
    assert runtime.get_runtime_state()['initialized'] is False
    assert not connection.get_v2_db_path().exists()


def test_unknown_owner_is_not_recovered_or_retried(monkeypatch):
    run = runs.create_daily_run(symbols=[], task_names=['quality_summary'])
    monkeypatch.setattr(runs, '_process_owner_status', lambda owner: 'unknown')
    assert runs.recover_stale_pipeline_runs() == 0
    with pytest.raises(ValueError, match='active'):
        runs.retry_daily_run(run['run_id'])
    assert runs.get_pipeline_run(run['run_id'])['status'] == 'queued'


def test_explicit_retry_recovers_confirmed_dead_without_executing(monkeypatch):
    run = runs.create_daily_run(symbols=[], task_names=['quality_summary'])
    monkeypatch.setattr(runs, '_process_owner_status', lambda owner: 'dead')
    monkeypatch.setattr(runs, 'execute_daily_run', forbid)
    new = runs.retry_daily_run(run['run_id'])
    assert runs.get_pipeline_run(run['run_id'])['status'] == 'failed'
    assert new['run_id'] != run['run_id']
    assert new['task_names'] == run['task_names']
    assert new['status'] == 'queued'


@pytest.mark.parametrize('owner', [None, {}, {'pid': True}, {'pid': 123},
    {'pid': 123, 'created_at': 'NaN'}, {'pid': 123, 'created_at': -1}])
def test_incomplete_owner_is_unknown(owner):
    assert runs._process_owner_status(owner) == 'unknown'


def test_confirmed_process_exit(monkeypatch):
    def missing(pid):
        raise psutil.NoSuchProcess(pid)
    monkeypatch.setattr(psutil, 'Process', missing)
    assert runs._process_owner_status({'pid': 123, 'created_at': 1}) == 'dead'


def test_read_connection_rejects_writes():
    connection.init_db()
    with pytest.raises(sqlite3.OperationalError, match='readonly'):
        read_rows('pipeline_run_v2', 'DELETE FROM pipeline_run_v2')
