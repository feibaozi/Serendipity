"""Normal maintenance repairs the local gap after failed collect but before family record."""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_failed_collect_before_family_record_is_recovered_without_repeating_role(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核查目录字段的口径限制。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, bad_raw, task_ids, gap_snapshot = [], [], [], []
    interrupted = Event()
    marker = 'LOCAL_GAP_BAD_ROLE_4829'

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'lead':
            raw = dict(initial_answer='先核目录。', minimum_delivery='资料边界和限制。',
                assignments=[dict(task_ref='scope', role='data', goal='核目录字段。',
                    completion_criteria='保留来源与未决项。', refs=['dataset'], depends_on=[])])
        elif slot == 'data':
            task_ids.append(json.loads(json.loads(body['minimum_delivery'])['assignment'])['task_id'])
            raw = sample_reply('data', 'dataset')
            raw['limits'][0].update(refs=['LOCAL_UNAPPROVED_GAP_REF'], text=marker)
            bad_raw.append(raw)
        elif slot == 'repair_data':
            assert interrupted.is_set()
            assert marker not in json.dumps(messages) and 'LOCAL_UNAPPROVED_GAP_REF' not in json.dumps(messages)
            raw = sample_reply('data', 'dataset')
        else:
            assert slot == 'summary'
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    record = worker.review._record_role_rejection

    def interrupt_record(db, selected, version, role, packet, raw, *, producer=None):
        if selected == project and role == 'data' and raw == bad_raw[0] and not interrupted.is_set():
            task = dispatch.status(db, version)['tasks'][packet['task_id']]
            ticket = transport.task_ticket(project, version, packet)
            assert task['state'] == 'failed' and task.get('work_id') is None
            assert rejection.replay(db, version, 'primary', ticket) is None
            with env.ws.connection(readonly=True) as ledger:
                result, = ledger.execute('SELECT result FROM model_receipts WHERE request_key=?', (ticket,)).fetchone()
            result = json.loads(result)
            assert result['status'] == 'returned' and result['understanding'] == raw
            gap_snapshot.append((task['state'], ticket, raw))
            interrupted.set()
            raise worker.review.RoleReceiptPending('Fixed local failure after rejected collect, before family record')
        return record(db, selected, version, role, packet, raw, producer=producer)

    monkeypatch.setattr(worker.review, '_record_role_rejection', interrupt_record)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, path, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET', base)).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            response = await request('POST', base + '/jobs', json=submit)
            assert response.status_code == 202, response.text
            deadline = monotonic() + 15
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state == 'completed':
                    break
                await asyncio.sleep(.025)
            else:
                raise AssertionError((job.state, job.reason, calls, gap_snapshot))
            assert interrupted.is_set() and len(gap_snapshot) == 1
            assert calls == ['lead', 'data', 'repair_data', 'summary']
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                family = rejection.replay(db, version, 'primary', gap_snapshot[0][1])
                state = dispatch.status(db, version)
                events = dispatch._history(db, version)
            assert family['status'] == 'accepted' and len(family['claims']) == len(family['rejections']) == 1
            assert family['rejections'][0]['raw'] == bad_raw[0]
            assert state['tasks'][task_ids[0]]['state'] == 'returned'
            assert sum(row['event']['op'] == 'repair_success' for row in events) == 1
            reviewed = (await request('GET', base)).json()
            before = list(calls)
            for _ in range(3):
                assert (await request('GET', base)).json()['summary'] == reviewed['summary']
                assert (await request('POST', base + '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.7)
            assert calls == before
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute('SELECT request_key,result FROM model_receipts')]
        assert len(receipts) == len({key for key, _ in receipts}) == 4
        assert all(result['status'] == 'returned' for _, result in receipts)
        assert not project_closure.status(root, project)['closed']
        assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
