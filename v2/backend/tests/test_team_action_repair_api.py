"""A rejected paid progress action returns to its author before the task continues."""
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
from app.research_lab import project_closure, team_dispatch as dispatch, team_workspace as workspace, team_rejection as rejection
from app.research_lab.planning import seal
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome', ['normal', 'hold', 'wording_only', 'paid_before_intake', 'unknown', 'rejection_before_family'])
def test_rejected_paid_progress_returns_to_author_then_continues_same_task(env, monkeypatch, outcome):
    root = env.ws.root
    question = '银行与科技盘中联动：先核目录口径，再核登记时点限制。'
    project = env.f.create(question, env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='9' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, data_inputs, originals, repairs, repair_wires, summary_inputs = [], [], [], [], [], []
    identities = {}
    fault_used, parked = Event(), Event()
    reads = []
    marker = 'LOCAL_REJECTED_PROGRESS_TEXT_8916'
    corrected_summary = '目录字段已核，继续核查登记时点的适用边界。'

    def progress(summary, next_action):
        return dict(task_progress=dict(summary=summary, evidence_refs=['dataset'], unresolved='登记时点会否改变可交付范围？',
            next_action=next_action, approach='比较登记时点与事后描述可用性的边界。',
            decision_use='若时点仅限制实时可得性，保留事后可核范围并记录限制。', wait_for=None))

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        owner_stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        slot = owner_stage or slot
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='目录口径和留存边界独立核查。', minimum_delivery='提供口径、时点限制与留存意见。',
                assignments=[dict(task_ref=role, role=role, goal='核查已审目录边界。', completion_criteria='保留出处与未决限制。',
                                  refs=sorted(body['materials']), depends_on=[]) for role in ('data', 'custodian')])
        elif slot in ('data', 'custodian'):
            assignment = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities.setdefault(slot, assignment['task_id'])
            assert identities[slot] == assignment['task_id']
            if slot == 'custodian':
                raw = sample_reply('custodian', 'dataset')
            else:
                data_inputs.append(deepcopy(body))
                if len(data_inputs) == 1:
                    raw = progress(marker, 'advance')  # TaskProgress permits only continue|wait.
                    originals.append(deepcopy(raw))
                else:
                    assert len(data_inputs) == 2 and len(repairs) == 1
                    wire = json.dumps(body, ensure_ascii=False)
                    assert corrected_summary in wire and marker not in wire
                    assert assignment['task_id'] == identities['data']
                    raw = sample_reply('data', 'dataset')
        elif slot == 'repair_data':
            repairs.append(deepcopy(body))
            repair_wires.append(deepcopy(messages))
            wire = json.dumps(messages, ensure_ascii=False)
            assert question in wire and identities['data'] in wire and 'dataset' in wire
            assert marker not in wire and str(root) not in wire
            assert any('next_action' in issue['path'] for issue in body['safe_errors']['issues'])
            assert 'rejected_reply' not in body and 'original_reply' not in body
            if outcome == 'hold':
                raw = dict(hold=True, reason='本角色需继续核对登记时点边界。', reopen_when='有可核的新材料或不同办法。')
            elif outcome == 'wording_only':
                raw = progress('仅换进度说明，未纠正非法枚举。', 'another-invalid-action')
                raw['task_progress']['approach'] = '另一种措辞。'
            elif outcome == 'unknown':
                raise OSError('Controlled transport interruption of the original action repair')
            else:
                raw = progress(corrected_summary, 'continue')
        else:
            assert slot == 'summary'
            evidence = body['current_business_request']['evidence']
            summary_inputs.append(deepcopy(evidence))
            raw = answer(evidence, 'wait_material')
        if owner_stage:
            raw = dict(business_decision=raw)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    original_repair = transport._Provider.repair_role

    def interrupt_paid_intake(provider, role, packet, ticket):
        raw = original_repair(provider, role, packet, ticket)
        if provider.project == project and outcome == 'paid_before_intake' and not fault_used.is_set():
            fault_used.set()
            raise worker.review.RoleReceiptPending('Controlled fault after paid progress repair, before intake')
        return raw

    monkeypatch.setattr(transport._Provider, 'repair_role', interrupt_paid_intake)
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
    original_record = worker.review._record_role_rejection

    def interrupt_before_family(db, project_id, version, role, packet, raw, *, producer=None):
        if project_id == project and outcome == 'rejection_before_family' and role == 'data' and not fault_used.is_set():
            state = dispatch.status(db, version)
            failed = [row['event'] for row in dispatch._history(db, version) if row['event']['op'] == 'collect'
                      and row['event']['task_id'] == packet['task_id']]
            assert state['tasks'][packet['task_id']]['state'] == 'failed'
            assert failed[-1]['rejected_reply'] == originals[0]
            assert rejection.replay(db, version, 'task_action', transport.task_ticket(project_id, version, packet)) is None
            fault_used.set()
            raise worker.review.RoleReceiptPending('Controlled fault after rejected progress persisted, before family')
        return original_record(db, project_id, version, role, packet, raw, producer=producer)

    monkeypatch.setattr(worker.review, '_record_role_rejection', interrupt_before_family)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base + suffix, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            if outcome in ('paid_before_intake', 'rejection_before_family'):
                assert await asyncio.to_thread(parked.wait, 10), calls
                assert fault_used.is_set()
            deadline = monotonic() + 12
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                terminal = ('completed', 'blocked') if outcome in ('paid_before_intake', 'rejection_before_family') else ('completed', 'waiting', 'blocked', 'needs_reconciliation')
                if job.state in terminal:
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                notebook = workspace.view(db, state['notebook'])
                history = dispatch._history(db, version)
                original_sent = next(row['event'] for row in history if row['event']['op'] == 'dispatch'
                                     and row['event']['task_id'] == identities['data'])
                key = transport.task_ticket(project, version, original_sent['request'])
                family = rejection.replay(db, version, 'task_action', key)
            with env.ws.connection() as db:
                receipts = [(row[0], json.loads(row[1]), json.loads(row[2])['purpose']) for row in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            data_receipts = [item for item in receipts if item[2] == 'precompute_team:data']
            assert data_receipts[0][1]['status'] == 'returned' and data_receipts[0][1]['understanding'] == originals[0]
            rejected, = [row['event'] for row in history if row['event'].get('rejected_reply') == originals[0]]
            assert rejected['work_id'] is None and rejected['error']
            data, independent = state['tasks'][identities['data']], state['tasks'][identities['custodian']]
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            independent_work = independent['work_id']
            assert calls.count('custodian') == 1
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            # The original paid action author must receive safe repair before continuing.
            assert len(repairs) == 1, (job.state, job.reason, data['state'], calls, data_receipts[0][0], independent_work)
            assert family is not None and len(family['claims']) == 1
            panel = (await request('GET')).json()
            task_panel = next(item for item in panel['tasks'] if item['task_id'] == data['task_id'])
            repair, = [item for item in receipts if item[2] == 'precompute_team:repair_data']
            assert repair[0] == family['claim_ticket']
            if outcome in ('hold', 'wording_only', 'unknown'):
                expected = dict(hold='hold', wording_only='no_progress', unknown='claimed')[outcome]
                assert family['status'] == task_panel['repair']['status'] == expected
                assert task_panel['repair']['claim_binding'] == family['claim']['binding']
                assert task_panel['repair']['attempts'] == 1
                assert family['application'] is None and not [row for row in history if row['event']['op'] == 'checkpoint']
                assert data['state'] == 'failed' and data['work_id'] is None and len(notebook['work']) == 1
                assert job.state == ('needs_reconciliation' if outcome == 'unknown' else 'waiting')
                assert Counter(calls) == Counter(lead=1, data=1, custodian=1, repair_data=1)
                assert repair[1]['status'] == ('unknown' if outcome == 'unknown' else 'returned')
                assert marker not in json.dumps(panel)
                before = list(calls)
                for _ in range(2):
                    assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
                    assert (await request('GET')).status_code == 200
                await asyncio.sleep(.8)
                assert calls == before and len(receipts) == len({ticket for ticket, _, _ in receipts}) == 4
                return
            assert data['state'] == 'returned' and data['work_id'] in notebook['work'] and job.state == 'completed'
            assert family['status'] == 'accepted' and family['application']['claim_binding'] == family['claim']['binding']
            if outcome == 'paid_before_intake':
                assert (family['claim_ticket'], True) in reads
            assert Counter(calls) == Counter(lead=1, data=2, custodian=1, repair_data=1, summary=1)
            checkpoints = [row for row in history if row['event']['op'] == 'checkpoint']
            checkpoint, = checkpoints
            assert checkpoint['event']['task_id'] == data['task_id']
            assert checkpoint['event']['progress'] == progress(corrected_summary, 'continue')['task_progress']
            assert checkpoint['event']['progress_binding'] in json.dumps(data_inputs[1])
            dispatches = [row['event']['request'] for row in history if row['event']['op'] == 'dispatch'
                          and row['event']['task_id'] == data['task_id']]
            assert len(dispatches) == 2 and dispatches[0]['binding'] != dispatches[1]['binding']
            assert len(data_receipts) == 2 and data_receipts[0][0] != data_receipts[1][0]
            assert [item[0] for item in data_receipts] == [transport.task_ticket(project, version, packet) for packet in dispatches]
            # Corrected progress must retain its actual new paid author, rather than
            # claim the invalid original data wire produced the valid action.
            action_receipt = checkpoint['event']['action_receipt']
            assert action_receipt['task_id'] == data['task_id'] and action_receipt['action_kind'] == 'task_progress'
            assert action_receipt['origin_request_binding'] == dispatches[0]['binding']
            assert action_receipt['repair_binding'] == repairs[0]['binding']
            assert action_receipt['producer'] == dict(slot='repair_data', ticket=repair[0], wire_hash=seal(repair_wires[0]))
            assert family['application']['application'] == dict(kind='checkpoint', binding=checkpoint['binding'],
                                                              progress_binding=checkpoint['event']['progress_binding'])
            assert task_panel['progress_binding'] == checkpoint['event']['progress_binding']
            assert 'progress' not in task_panel
            assert task_panel['progress_repairs'] == [dict(repair_binding=family['claim']['binding'], action_kind='task_progress',
                progress_binding=checkpoint['event']['progress_binding'])]
            note_path = '/tasks/' + data['task_id'] + '/note'
            private = await request('GET', note_path, params={'review_version':version})
            assert private.status_code == 200, private.text
            assert private.headers['cache-control'] == 'no-store'
            assert private.json()['note']['progress'] == checkpoint['event']['progress']
            assert private.json()['note']['binding'] == task_panel['progress_binding']
            assert (await request('GET', note_path, params={'review_version':'0'*64})).status_code == 409
            evidence, = summary_inputs
            action, = evidence['action_repairs']
            assert action['receipt'] == action_receipt and action['application'] == family['application']
            chosen = {item['task_id']: item for item in evidence['items']}
            assert chosen[data['task_id']]['work_id'] == data['work_id']
            assert chosen[independent['task_id']]['work_id'] == independent_work
            assert len(notebook['work']) == 2  # A progress repair creates a note, not a terminal work.
            before = list(calls)
            for _ in range(2):
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
                assert (await request('GET')).json()['summary']
            await asyncio.sleep(.7)
            assert calls == before
        assert len(receipts) == len({ticket for ticket, _, _ in receipts}) == 6
        assert all(result['status'] == 'returned' for _, result, _ in receipts)

    asyncio.run(run())
