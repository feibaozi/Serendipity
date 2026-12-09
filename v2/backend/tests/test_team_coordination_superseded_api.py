"""A second real case supersedes a paid first decision before its local intake."""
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
from app.research_lab import project_closure, team_coordination as coordination, team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_paid_original_case_is_archived_after_second_case_stops_requester(env, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：核查目录口径、边界与材料留存。", env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='2' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    paid, fault_used = Event(), Event()
    calls, cases, identities, original_raw, readonly_tickets, summary_bindings = [], {}, {}, [], [], []
    late_marker = 'LOCAL_PAID_LATE_COORDINATION_REASON_3841'

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'lead':
            raw = dict(initial_answer='各分支先独立核查。', minimum_delivery='目录口径、边界与留存意见。',
                assignments=[dict(task_ref=role, role=role, goal=goal, completion_criteria='保留证据和未决项。',
                    refs=['dataset'], depends_on=[]) for role, goal in
                    [('data', '核查目录解释'), ('observer', '核查解释的交付边界'), ('custodian', '核查材料留存')]])
        elif slot in ('data', 'observer'):
            current = assignment(body)
            identities[slot] = current['task_id']
            if slot == 'data':
                target, = [item for item in current['team_tasks'] if item['role'] == 'observer']
                raw = dict(coordination_request=dict(kind='dependency', requirement='解释需先看边界意见。',
                    impact='只影响解释分支。', related_task_ids=[target['task_id']], refs=['dataset']))
            elif calls.count('observer') == 1:
                assert paid.wait(20), 'First original coordination never reached paid boundary'
                owner, = [item for item in current['team_tasks'] if item['role'] == 'data']
                raw = dict(coordination_request=dict(kind='no_progress', requirement='解释分支当前缺口无法补足，请统筹暂留该分支。',
                    impact='边界及留存仍可独立提交。', related_task_ids=[owner['task_id']], refs=['dataset']))
            else:
                raw = sample_reply('observer', 'dataset')
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif slot == 'coordination':
            role = body['requester']['role']
            cases[role] = body['case_id']
            if role == 'data':
                raw = dict(action='revise_dependencies', reason=late_marker,
                    dependencies=[dict(task_id=body['requester']['task_id'], depends_on=body['request']['related_task_ids'])],
                    task_order=[], stopped_task_ids=[])
                original_raw.append(raw)
            else:
                assert role == 'observer' and paid.is_set()
                raw = dict(action='stop_affected', reason='解释分支暂留，其余工作按原任务继续。',
                    dependencies=[], task_order=[], stopped_task_ids=body['request']['related_task_ids'])
        else:
            assert slot == 'summary'
            evidence = body['evidence']
            summary_bindings.append(evidence['binding'])
            assert len(evidence['coordination_decisions']) == 1
            superseded, = evidence['coordination_superseded']
            assert superseded['case_id'] == cases['data']
            assert late_marker not in json.dumps(evidence)
            raw = answer(evidence, 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    coordinate = transport._Provider.coordinate

    def interrupt_after_paid(provider, packet, ticket):
        raw = coordinate(provider, packet, ticket)
        if packet['requester']['role'] == 'data' and not fault_used.is_set():
            with env.ws.connection(readonly=True) as db:
                result, = db.execute('SELECT result FROM model_receipts WHERE request_key=?', (ticket,)).fetchone()
            result = json.loads(result)
            assert result['status'] == 'returned' and result['understanding'] == raw
            fault_used.set()
            paid.set()
            raise worker.review.RoleReceiptPending('Fixed fault after paid original case, before local intake')
        return raw

    monkeypatch.setattr(transport._Provider, 'coordinate', interrupt_after_paid)
    known = transport._Provider.known_coordination

    def observe_known(provider, packet, ticket):
        raw = known(provider, packet, ticket)
        if provider.route is None and packet['requester']['role'] == 'data' and raw is not None:
            readonly_tickets.append(ticket)
        return raw

    monkeypatch.setattr(transport._Provider, 'known_coordination', observe_known)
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
                if job.state == 'completed' and cases.get('data'):
                    with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                        record = coordination.replay(db, version, cases['data'])
                        state = dispatch.status(db, version)
                    if record['status'] == 'rejected' and readonly_tickets:
                        break
                await asyncio.sleep(.025)
            else:
                raise AssertionError((job.state, job.reason, calls, cases, readonly_tickets))
            assert fault_used.is_set() and record['superseded']
            assert record['raw'] == original_raw[0] and record['repair_binding'] is None
            assert state['tasks'][identities['data']]['state'] == 'stopped'
            assert len(set(cases.values())) == 2
            original_ticket = transport.coordination_ticket(project, version, record['claim'])
            assert set(readonly_tickets) == {original_ticket}
            assert calls.count('data') == 1 and calls.count('observer') == 2
            assert calls.count('coordination') == 2 and calls.count('summary') == 1
            assert len(calls) == 8
            reviewed = (await request('GET', base)).json()
            assert reviewed['summary_version'] == summary_bindings[0]
            before = list(calls)
            for _ in range(3):
                refreshed = (await request('GET', base)).json()
                assert refreshed['summary_version'] == reviewed['summary_version']
                assert refreshed['summary'] == reviewed['summary']
                assert (await request('POST', base + '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.7)
            assert calls == before
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute('SELECT request_key,result FROM model_receipts')]
        assert len(receipts) == len({key for key, _ in receipts}) == 8
        assert all(result['status'] == 'returned' for _, result in receipts)
        assert not project_closure.status(root, project)['closed']
        assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
