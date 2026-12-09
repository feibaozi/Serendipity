"""One authenticated HTTP submission, real journal and process restart, offline reviewer."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import httpx
import pytest

from app.api import research_team_inbox as inbox
from app.api import research_team_followup as follow
from test_research_lab_data_registration import e
from test_research_team_followup import setup_task


def form(e, monkeypatch, step):
    (root, project), scope, _, _ = setup_task(e, step)
    monkeypatch.setattr(inbox.api, 'WORKSPACE_ROOT', root)
    from app.main import create_app
    app = create_app()
    path = f'/api/v2/research-lab/projects/{project}/team-review/inbox'
    def request(method, body=None, *, project_path=path, headers=None):
        async def call():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=('127.0.0.1', 9000)),
                                         base_url='http://localhost') as client:
                return await client.request(method, project_path, json=body, headers=headers)
        return asyncio.run(call())
    if step == 'ask_user':
        branch, material = 'method', dict(ref='user_answer', value='Use consecutive calendar days.')
    else:
        query = dict(version=scope['expected_version'], summary=scope['expected_summary'],
                     decision=scope['expected_decision'], branch='data')
        url = path+'/dataset-option?'
        option = request('GET', project_path=url+str(httpx.QueryParams(query))).json()
        assert option['dataset_id'] == e.f.read(project)['dataset_id']
        assert request('GET', project_path=url+str(httpx.QueryParams(query | dict(branch='method')))).json() is None
        branch, material = 'data', dict(ref='dataset', preview_hash=option['preview_hash'])
    return root, project, scope, request, dict(**scope, branch=branch, material=material, allow_local_review=True)


@pytest.mark.parametrize('failure', ['wrong_receipt', 'timeout'])
def test_local_lead_failure_keeps_branch_and_distinguishes_outcome(e, failure):
    (root, project), scope, _, _ = setup_task(e, 'ask_user')
    inbox.submit(root, project, inbox.Supplement(
        **scope, branch='method', material=dict(ref='user_answer', value='Use observed days.'),
        allow_local_review=True, allow_local_lead=True))
    calls = []

    def reviewer(role, ticket, packet):
        calls.append(role)
        if role == 'method':
            return dict(outcome='maintain', reason='Unit checked.', ref=packet['ref'])
        if failure == 'timeout':
            raise TimeoutError()
        return dict(specialist_receipt='other', next_step='wait_material',
                    outcome='unresolved', reason='Not the bound receipt.')

    if failure == 'timeout':
        with pytest.raises(TimeoutError):
            inbox.consume_wake(root, local_review=reviewer)
    else:
        assert inbox.consume_wake(root, local_review=reviewer)
    row, = inbox.status(root, project, True)
    assert row['state'] == 'returned' and row['receipt']
    expected = 'claimed' if failure == 'timeout' else 'blocked'
    assert row['local_lead']['state'] == expected
    assert '负责人' in row['message']
    # Reconcile the queue only; neither the valid branch nor the claimed lead is sent again.
    inbox.consume_wake(root, local_review=reviewer)
    assert not inbox.consume_wake(root, local_review=reviewer)
    assert inbox.status(root, project, True) == [row]
    assert calls == ['method', 'lead']


@pytest.mark.parametrize('step,allow_lead', [('ask_user', False), ('wait_material', False),
                                            ('ask_user', True), ('wait_material', True)])
def test_one_post_detached_consumer_and_no_duplicate(e, monkeypatch, step, allow_lead):
    root, project, scope, req, body = form(e, monkeypatch, step)
    if allow_lead:
        body['allow_local_lead'] = True
    assert req('GET').json() == [] and not (root/'team-inbox.sqlite').exists()
    posted = req('POST', body)
    assert posted.status_code == 202, posted.text
    assert posted.json()['state'] == 'pending'
    assert posted.json()['local_only'] and not posted.json()['external_allowed']
    pending, = req('GET').json()
    assert pending['state'] == 'pending' and '尚未安装离线审阅器' in pending['message']
    assert [pending[k] for k in ('version','summary','decision','branch','ref')] == [
        scope['expected_version'],scope['expected_summary'],scope['expected_decision'],body['branch'],body['material']['ref']]
    assert 'value' not in pending and 'packet' not in pending
    script = """
import asyncio, json, sys
from pathlib import Path
from threading import Event
from app.api import research_lab
from app.main import create_app
from app.research_lab import execution, model_channel
def forbidden(*a, **kw): raise AssertionError('no real channel or computation')
model_channel.send_once = execution.execute = forbidden
root, branch, lead = sys.argv[1:]
research_lab.WORKSPACE_ROOT = Path(root)
done = Event()
def local(role, ticket, packet):
    assert not packet['external_allowed'] and not packet['authorized_to_execute']
    if role == 'lead':
        assert lead == '1' and packet['affected_branch'] == branch
        changed = packet['branches'][branch]['followup']
        assert changed['receipt'] == packet['specialist_receipt'] and changed['reply']['outcome'] == 'unresolved'
        assert all('followup' not in b for r,b in packet['branches'].items() if r != branch)
        print(json.dumps([role, ticket, changed['receipt']]))
        done.set()
        return dict(outcome='maintain', next_step='recommend_plan_review', reason=changed['value'],
                    specialist_receipt=changed['receipt'])
    assert role == branch
    print(json.dumps([role, ticket, packet['ref']]))
    if lead == '0': done.set()
    return dict(outcome='unresolved', reason='Local fixture: further evidence required.', ref=packet['ref'])
async def detached():
    app = create_app()
    app.state.local_team_reviewer = local
    async with app.router.lifespan_context(app):
        assert await asyncio.to_thread(done.wait, 8)
asyncio.run(detached())
"""
    child = subprocess.run([sys.executable, '-B', '-c', script, str(root), body['branch'], str(int(allow_lead))],
                           cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=60)
    assert child.returncode == 0, child.stderr
    trace = [json.loads(line) for line in child.stdout.splitlines()]
    assert [line[0] for line in trace] == [body['branch']] + (['lead'] if allow_lead else [])
    role, ticket, ref = trace[0]
    work, = follow.next_work(root, project, **scope)
    assert (role, ticket, ref) == (body['branch'], work['ticket'], body['material']['ref'])
    returned, = req('GET').json()
    assert returned['wake'] == posted.json()['wake'] and returned['state'] == 'returned'
    assert returned['receipt'] == work['receipt'] and '不是负责人结论' in returned['message']
    disposition = returned['local_lead']
    if allow_lead:
        assert trace[1][1:] == [work['lead']['ticket'], work['receipt']]
        assert disposition == dict(state='returned', receipt=work['lead']['receipt'],
            specialist_receipt=work['receipt'], outcome='maintain', next_step='recommend_plan_review')
        assert work['packet']['value'] not in json.dumps(returned, ensure_ascii=False)
        with e.ws.connection(readonly=True) as db:
            for table in ('flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts', 'model_receipts'):
                assert db.execute('SELECT count(*) FROM '+table).fetchone()[0] == 0
    else:
        assert disposition['state'] == 'not_authorized' and work['lead']['state'] == 'awaiting_authorization'
    assert req('POST', body | dict(allow_local_lead=not allow_lead)).status_code == 409
    assert req('POST', body).json()['wake'] == returned['wake']
    assert not inbox.consume_wake(root, local_review=lambda *_: pytest.fail('duplicate'))


def test_reject_cross_scope_owner_and_unverified_material(e, monkeypatch):
    root, project, scope, req, body = form(e, monkeypatch, 'wait_material')
    assert req('POST', body, headers={'origin':'https://elsewhere.invalid'}).status_code == 403
    for bad, status in [(dict(allow_local_review=False), 422), (dict(external_allowed=True), 422),
                        (dict(expected_decision='a'*64),409), (dict(expected_summary='b'*64),409),
                        (dict(expected_version='c'*64),409), (dict(branch='method'),409),
                        (dict(material=dict(ref='dataset', value='trust me')),422),
                        (dict(material=dict(ref='dataset', preview_hash='0'*64)),409)]:
        assert req('POST', body | bad).status_code == status
    other = e.f.create('Unrelated project', e.f.read(project)['dataset_id'])
    assert req('POST', body, project_path=f'/api/v2/research-lab/projects/{other}/team-review/inbox').status_code == 409
    assert follow.next_work(root, project, **scope) == []
    with e.ws.connection() as db:
        db.execute('UPDATE flow_sessions SET owner=? WHERE project_id=?', ('different-owner', project))
    assert req('POST', body).status_code == 403
    assert req('GET').status_code == 403
    assert not (root/'team-inbox.sqlite').exists()


def test_atomic_intake_and_racing_wakes(e, monkeypatch):
    root, project, scope, req, body = form(e, monkeypatch, 'ask_user')
    path = root/'team-inbox.sqlite'
    with closing(sqlite3.connect(path)) as db:
        db.execute('CREATE TABLE wakes(no_such_columns TEXT)')
    assert req('POST', body).status_code == 409
    assert not follow.next_work(root, project, **scope)
    with closing(sqlite3.connect(path)) as db:
        db.execute('DROP TABLE wakes')
    assert req('POST', body).status_code == 202
    calls = []
    def local(role, ticket, packet):
        calls.append(ticket)
        return dict(outcome='maintain', reason='Fixed local review.', ref=packet['ref'])
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: inbox.consume_wake(root, local_review=local), range(2)))
    assert len(calls) == 1 and req('GET').json()[0]['state'] == 'returned'


def test_refresh_drops_previous_version_and_consumer_rechecks(e, monkeypatch):
    root, project, scope, req, body = form(e, monkeypatch, 'wait_material')
    assert req('POST', body).status_code == 202
    assert req('GET').json()[0]['version'] == scope['expected_version']
    with e.ws.connection() as db:
        session = json.loads(db.execute('SELECT document FROM flow_sessions WHERE project_id=?',
                                        (project,)).fetchone()[0])
        session['epoch'] += 1
        db.execute('UPDATE flow_sessions SET document=? WHERE project_id=?', (json.dumps(session), project))
    assert req('GET').json() == []
    query = httpx.QueryParams(version=scope['expected_version'], summary=scope['expected_summary'],
                              decision=scope['expected_decision'], branch='data')
    path = f'/api/v2/research-lab/projects/{project}/team-review/inbox/dataset-option?{query}'
    assert req('GET', project_path=path).json() is None
    never = lambda *_: pytest.fail('stale material reached reviewer')
    assert inbox.consume_wake(root, local_review=never)
    assert not inbox.consume_wake(root, local_review=never)
