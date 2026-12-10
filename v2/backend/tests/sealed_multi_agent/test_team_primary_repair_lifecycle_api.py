"""Normal primary repair pause and receipt recovery; only the final supplier is fixed."""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome', ['hold', 'wording_only', 'paid_before_intake', 'unknown'])
def test_primary_repair_lifecycle_keeps_unique_tickets_and_independent_work(env, monkeypatch, outcome):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：先核查登记目录的口径及限制。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='6' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, originals, reads = [], [], []
    fault_used, parked = Event(), Event()
    bad_ref, marker = 'LOCAL_UNAPPROVED_PRIMARY_REF', 'LOCAL_REJECTED_PRIMARY_TEXT'

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        owner_stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        slot = owner_stage or slot
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='目录与留存各自核查。', minimum_delivery='目录口径、限制和留存意见。',
                assignments=[dict(task_ref=role, role=role, goal='核查登记范围', completion_criteria='保留依据和限制',
                                  refs=sorted(body['materials']), depends_on=[]) for role in ('data', 'custodian')])
        elif slot in ('data', 'custodian'):
            raw = sample_reply(slot, 'dataset')
            if slot == 'data':
                raw['limits'][0].update(refs=[bad_ref], text=marker)
                originals.append(deepcopy(raw))
        elif slot == 'repair_data':
            wire = json.dumps(messages, ensure_ascii=False)
            assert bad_ref not in wire and marker not in wire
            assert any('refs' in issue['path'] for issue in body['safe_errors']['issues'])
            if outcome == 'unknown':
                raise OSError('Controlled interruption after original repair send began')
            if outcome == 'hold':
                raw = dict(hold=True, reason='原角色需要继续核对当前边界', reopen_when='有新的可核材料或不同办法')
            elif outcome == 'wording_only':
                raw = sample_reply('data', 'dataset')
                raw['limits'][0].update(refs=['ANOTHER_UNKNOWN_REF'], text='换一种说明但未纠正引用', recheck='同一问题换一种说法')
            else:
                raw = sample_reply('data', 'dataset')
        else:
            assert slot == 'summary'
            raw = answer(body['current_business_request']['evidence'], 'wait_material')
        if owner_stage:
            raw = dict(business_decision=raw)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    original_repair = transport._Provider.repair_role

    def paid_before_intake(provider, role, packet, ticket):
        raw = original_repair(provider, role, packet, ticket)
        if provider.project == project and outcome == 'paid_before_intake' and not fault_used.is_set():
            fault_used.set()
            raise worker.review.RoleReceiptPending('Controlled fault after paid repair, before local intake')
        return raw

    monkeypatch.setattr(transport._Provider, 'repair_role', paid_before_intake)
    original_mark = worker._mark

    def observe_mark(work_root, row, state, *args, **kwargs):
        result = original_mark(work_root, row, state, *args, **kwargs)
        if row['project_id'] == project and state == 'needs_reconciliation':
            parked.set()
        return result

    monkeypatch.setattr(worker, '_mark', observe_mark)
    original_known = transport._Provider.known_role_repair

    def observe_read(provider, role, packet, ticket):
        raw = original_known(provider, role, packet, ticket)
        if provider.project == project and provider.route is None:
            reads.append((ticket, raw is not None))
        return raw

    monkeypatch.setattr(transport._Provider, 'known_role_repair', observe_read)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    url = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, url + suffix, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            if outcome == 'paid_before_intake':
                assert await asyncio.to_thread(parked.wait, 10), calls
                assert fault_used.is_set()
            deadline = monotonic() + 12
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                terminal = ('completed', 'blocked') if outcome == 'paid_before_intake' else ('completed', 'waiting', 'blocked', 'needs_reconciliation')
                if job.state in terminal:
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                data = next(task for task in state['tasks'].values() if task['role'] == 'data')
                independent = next(task for task in state['tasks'].values() if task['role'] == 'custodian')
                sent = next(row['event'] for row in dispatch._history(db, version)
                            if row['event']['op'] == 'dispatch' and row['event']['task_id'] == data['task_id'])
                key = transport.task_ticket(project, version, sent['request'])
                family = rejection.replay(db, version, 'primary', key)
            assert independent['state'] == 'returned' and independent['work_id']
            assert family is not None and len(family['claims']) == 1
            assert calls.count('data') == calls.count('custodian') == calls.count('repair_data') == 1
            panel = (await request('GET')).json()
            task_panel = next(task for task in panel['tasks'] if task['task_id'] == data['task_id'])
            if outcome == 'paid_before_intake':
                assert job.state == 'completed' and family['status'] == 'accepted', (job.state, job.reason, calls)
                assert data['state'] == 'returned' and data['work_id']
                assert task_panel['repair']['status'] == 'accepted'
                assert task_panel['repair']['attempts'] == 1
                assert task_panel['repair']['claim_binding'] == family['claim']['binding']
                assert (family['claim_ticket'], True) in reads
                assert Counter(calls) == Counter(lead=1, data=1, custodian=1, repair_data=1, summary=1)
            else:
                expected = dict(hold='hold', wording_only='no_progress', unknown='claimed')[outcome]
                assert family['status'] == task_panel['repair']['status'] == expected
                assert job.state == ('needs_reconciliation' if outcome == 'unknown' else 'waiting'), (job.state, job.reason, calls)
                assert data['state'] == 'failed' and 'summary' not in calls
                assert marker not in json.dumps(panel) and bad_ref not in json.dumps(panel)
            before = list(calls)
            for _ in range(2):
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
                assert (await request('GET')).status_code == 200
            await asyncio.sleep(.8)
            assert calls == before
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1]), json.loads(row[2])['purpose']) for row in db.execute(
                'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
        repair, = [receipt for receipt in receipts if receipt[2] == 'precompute_team:repair_data']
        original, = [receipt for receipt in receipts if receipt[2] == 'precompute_team:data']
        assert original[1]['status'] == 'returned' and json.loads(original[1]['content']) == originals[0]
        assert repair[0] == family['claim_ticket']
        assert repair[1]['status'] == ('unknown' if outcome == 'unknown' else 'returned')
        assert len(receipts) == len({ticket for ticket, _, _ in receipts}) == (5 if outcome == 'paid_before_intake' else 4)
        assert not project_closure.status(root, project)['closed']
        assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
