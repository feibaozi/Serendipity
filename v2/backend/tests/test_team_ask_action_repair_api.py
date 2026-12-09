"""A repaired ask must reach its helper through its actual new paid action origin."""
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
from app.research_lab import project_closure, team_consultation as peer, team_dispatch as dispatch, team_workspace as workspace
from app.research_lab import team_rejection as rejection
from app.research_lab.planning import seal
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome', ['normal', 'hold', 'wording_only', 'paid_before_intake', 'unknown', 'rejection_before_family'])
def test_rejected_paid_ask_repairs_author_then_helper_uses_actual_new_paid_origin(env, monkeypatch, outcome):
    root = env.ws.root
    question = '银行与科技盘中联动：核目录覆盖依据，并保留留存意见。'
    project = env.f.create(question, env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, data_inputs, originals, repairs, repair_wires, summaries = [], [], [], [], [], []
    identities = {}
    fault_used, parked = Event(), Event()
    reads = []
    invalid_ref, marker = 'LOCAL_BAD_ASK_REF_8126', 'LOCAL_REJECTED_ASK_QUESTION_4628'
    helper_finding = '目录声明支持身份说明，实际覆盖仍需独立证据。'

    def ask(ref, text):
        return dict(ask_role=dict(role='observer', question=text, decision_use='决定覆盖限制如何交付。', refs=[ref], continuation=None))

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'lead':
            raw = dict(initial_answer='数据口径和留存边界独立核查。', minimum_delivery='覆盖依据、限制及留存意见。',
                assignments=[dict(task_ref=role, role=role, goal='核查已审目录边界。', completion_criteria='保留依据和未决限制。',
                                  refs=['dataset'], depends_on=[]) for role in ('data', 'custodian')])
        elif slot in ('data', 'custodian', 'observer'):
            assignment = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities.setdefault(slot, assignment['task_id'])
            assert identities[slot] == assignment['task_id']
            if slot == 'custodian':
                raw = sample_reply('custodian', 'dataset')
            elif slot == 'observer':
                assert len(repairs) == 1
                identities['request_id'] = assignment['request_id']
                assert assignment['kind'] == 'assistance'
                wire = json.dumps(messages, ensure_ascii=False)
                assert invalid_ref not in wire and marker not in wire and str(root) not in wire
                raw = dict(status='unknown', finding=helper_finding, refs=['dataset'])
            else:
                data_inputs.append(deepcopy(body))
                if len(data_inputs) == 1:
                    raw = ask(invalid_ref, marker)
                    originals.append(deepcopy(raw))
                else:
                    assert len(data_inputs) == 2 and len(repairs) == 1 and 'observer' in calls
                    wire = json.dumps(body, ensure_ascii=False)
                    assert helper_finding in wire and 'peer:' + identities['request_id'] in wire
                    assert invalid_ref not in wire and marker not in wire
                    raw = sample_reply('data', 'dataset')
                    raw['limits'][0].update(refs=['peer:' + identities['request_id']], text=helper_finding)
        elif slot == 'repair_data':
            repairs.append(deepcopy(body))
            repair_wires.append(deepcopy(messages))
            wire = json.dumps(messages, ensure_ascii=False)
            assert invalid_ref not in wire and marker not in wire and str(root) not in wire
            assert body['stage'] == 'task_action' and body['evidence']['action_kind'] == 'ask_role'
            assert any('refs' in issue['path'] for issue in body['safe_errors']['issues'])
            if outcome == 'hold':
                raw = dict(hold=True, reason='本角色需要进一步核对求助范围。', reopen_when='有可核的新证据或不同办法。')
            elif outcome == 'wording_only':
                raw = ask('ANOTHER_UNAPPROVED_ASK_REF', '仅改变提问措辞，未纠正材料引用。')
            elif outcome == 'unknown':
                raise OSError('Controlled interruption of the original ask repair send')
            else:
                raw = ask('dataset', '目录声明能否证明实际覆盖？')
        else:
            assert slot == 'summary'
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    original_repair = transport._Provider.repair_role

    def interrupt_paid_intake(provider, role, packet, ticket):
        raw = original_repair(provider, role, packet, ticket)
        if provider.project == project and outcome == 'paid_before_intake' and not fault_used.is_set():
            fault_used.set()
            raise worker.review.RoleReceiptPending('Controlled fault after paid ask repair, before intake')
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
            raise worker.review.RoleReceiptPending('Controlled fault after rejected ask persisted, before family')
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
                peer_record = peer.view(db, version, identities['request_id']) if 'request_id' in identities else None
                original_sent = next(row['event'] for row in history if row['event']['op'] == 'dispatch'
                                     and row['event']['task_id'] == identities['data'])
                family = rejection.replay(db, version, 'task_action', transport.task_ticket(project, version, original_sent['request']))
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
            # Repaired requests must be authored by repair_data, not the old bad data wire.
            helpers = [item for item in state['tasks'].values() if item['kind'] == 'assistance']
            assert len(repairs) == 1, (job.state, job.reason, data['state'], calls, len(helpers), data_receipts[0][0], independent_work)
            assert family is not None and len(family['claims']) == 1
            assert not [row for row in history if row['event']['op'] == 'checkpoint']
            repair, = [item for item in receipts if item[2] == 'precompute_team:repair_data']
            assert repair[0] == family['claim_ticket']
            if outcome in ('hold', 'wording_only', 'unknown'):
                expected = dict(hold='hold', wording_only='no_progress', unknown='claimed')[outcome]
                assert family['status'] == expected and family['application'] is None
                assert data['state'] == 'failed' and data['work_id'] is None
                assert peer_record is None and not helpers and 'observer' not in calls and 'summary' not in calls
                assert len(notebook['work']) == 1 and not notebook['progress']
                assert job.state == ('needs_reconciliation' if outcome == 'unknown' else 'waiting')
                assert Counter(calls) == Counter(lead=1, data=1, custodian=1, repair_data=1)
                assert repair[1]['status'] == ('unknown' if outcome == 'unknown' else 'returned')
                panel = (await request('GET')).json()
                task_panel = next(item for item in panel['tasks'] if item['task_id'] == data['task_id'])
                assert task_panel['repair']['status'] == expected and task_panel['repair']['attempts'] == 1
                assert task_panel['repair']['claim_binding'] == family['claim']['binding']
                assert marker not in json.dumps(panel) and invalid_ref not in json.dumps(panel)
                before = list(calls)
                for _ in range(2):
                    assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
                    assert (await request('GET')).status_code == 200
                await asyncio.sleep(.8)
                assert calls == before and len(receipts) == len({ticket for ticket, _, _ in receipts}) == 4
                return
            helper, = helpers
            assert helper['task_id'] == identities['observer'] and helper['state'] == 'returned' and helper['work_id']
            assert data['state'] == 'returned' and data['work_id'] and job.state == 'completed'
            assert Counter(calls) == Counter(lead=1, data=2, custodian=1, repair_data=1, observer=1, summary=1)
            assert family['status'] == 'accepted'
            if outcome == 'paid_before_intake':
                assert (family['claim_ticket'], True) in reads
            applied, = [row for row in history if row['event']['op'] == 'ask_role']
            receipt = applied['event']['action_receipt']
            assert receipt == peer_record['action_receipt']
            assert receipt['task_id'] == data['task_id'] and receipt['action_kind'] == 'ask_role'
            assert receipt['repair_binding'] == repairs[0]['binding']
            assert receipt['producer'] == dict(slot='repair_data', ticket=repair[0], wire_hash=seal(repair_wires[0]))
            assert family['application']['application'] == dict(kind='ask_role', binding=peer_record['request_binding'],
                request_id=identities['request_id'], assistance_task_id=helper['task_id'], dispatch_binding=applied['binding'],
                checkpoint_binding=None, progress_binding=None)
            dispatches = [row['event']['request'] for row in history if row['event']['op'] == 'dispatch' and row['event']['task_id'] == data['task_id']]
            assert len(dispatches) == 2 and dispatches[0]['binding'] != dispatches[1]['binding']
            assert receipt['origin_request_binding'] == dispatches[0]['binding'] == peer_record['parent_binding']
            assert [item[0] for item in data_receipts] == [transport.task_ticket(project, version, packet) for packet in dispatches]
            assert peer_record['request'] == ask('dataset', '目录声明能否证明实际覆盖？')['ask_role']
            assert peer_record['task_id'] == helper['task_id'] and peer_record['answer']['work_id'] == helper['work_id']
            assert peer_record['parent_task_id'] == helper['parent_task_id'] == data['task_id']
            assert peer_record['answer']['reply']['finding'] == helper_finding
            message, = data['peer_messages'][identities['request_id']]
            assert message['message_id'] == peer_record['answer']['message_id'] and message['work_id'] == helper['work_id']
            assert 'peer:' + identities['request_id'] in notebook['sources']
            evidence, = summaries
            action, = evidence['action_repairs']
            assert action['receipt'] == receipt and action['application'] == family['application']
            assert action['value'] == peer_record['request'] and 'progress' not in action
            chosen = {item['task_id']: item for item in evidence['items']}
            assert chosen[data['task_id']]['work_id'] == data['work_id']
            assert chosen[independent['task_id']]['work_id'] == independent_work
            assistance, = evidence['peer_assistance']
            assert assistance['work_id'] == helper['work_id'] and assistance['task_id'] == helper['task_id']
            assert len(notebook['work']) == 3 and not notebook['progress']
            before = list(calls)
            for _ in range(2):
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
                assert (await request('GET')).json()['summary']
            await asyncio.sleep(.7)
            assert calls == before
        assert len(receipts) == len({ticket for ticket, _, _ in receipts}) == 7
        assert all(result['status'] == 'returned' for _, result, _ in receipts)

    asyncio.run(run())
