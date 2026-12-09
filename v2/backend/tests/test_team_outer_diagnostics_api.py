"""Safe scheduler observations are project scoped and read-only over HTTP."""
import asyncio
import sqlite3

import httpx

from app.api import research_lab as api, research_team_worker as worker
from app.main import create_app
from test_research_lab_data_registration import commit, e


def test_scheduling_diagnostics_are_readonly_scoped_and_do_not_expose_raw_errors(e, monkeypatch):
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', commit(e)['dataset_id'])
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', e.ws.root)
    queue = e.ws.root / 'team-jobs.sqlite'
    app = create_app()

    async def get():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.get(f'/api/v2/research-lab/projects/{project}/team-review/scheduling-diagnostics')

    empty = asyncio.run(get())
    assert empty.status_code == 200 and empty.json() == []
    assert empty.headers['cache-control'] == 'no-store'
    assert not queue.exists()
    with sqlite3.connect(queue) as db:
        db.execute('CREATE TABLE jobs(job_id TEXT PRIMARY KEY,project_id TEXT,review_version TEXT,chain_id TEXT,'
                   'round_number INTEGER,state TEXT,stage TEXT,reason TEXT,plan TEXT,decision TEXT)')
        db.executemany('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)', [
            ('visible', project, 'a'*64, 'chain', 1, 'waiting', 'begin', 'input_wait', None, None),
            ('hidden', 'another-project', 'a'*64, 'chain', 1, 'waiting', 'begin', 'input_wait', None, None)])
    for row in worker._rows(e.ws.root, '1=1'):
        worker._record_wake_diagnostic(e.ws.root, row, 'pending_receipt', ValueError('PRIVATE RAW MATERIAL'))
    before = queue.read_bytes()
    response = asyncio.run(get())
    assert response.status_code == 200
    visible, = response.json()
    assert visible['job_id'] == 'visible' and visible['status'] == 'active'
    assert visible['rule'] == 'wake_source_invalid' and visible['error_type'] == 'ValueError'
    assert 'PRIVATE' not in response.text and 'hidden' not in response.text
    assert queue.read_bytes() == before
    row, = worker._rows(e.ws.root, 'job_id=?', ('visible',))
    worker._record_wake_diagnostic(e.ws.root, row, 'pending_receipt')
    resolved = asyncio.run(get()).json()
    assert resolved[0]['status'] == 'resolved'
    assert resolved[0]['snapshot_hash'] == visible['snapshot_hash']


def test_transport_status_does_not_create_attempts_or_touch_model_ledger(e, monkeypatch):
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', commit(e)['dataset_id'])
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', e.ws.root)
    before = e.ws.db_path.read_bytes()
    app = create_app()

    async def read():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.get(f'/api/v2/research-lab/projects/{project}/team-review/transport-status')

    response = asyncio.run(read())
    assert response.status_code == 200 and response.json() == []
    assert response.headers['cache-control'] == 'no-store'
    assert e.ws.db_path.read_bytes() == before
    assert not (e.ws.root / 'team-jobs.sqlite').exists()
