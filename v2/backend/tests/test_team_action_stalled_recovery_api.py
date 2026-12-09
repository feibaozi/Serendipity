"""A primary action's owner decision uses one original ticket across maintenance."""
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
from app.research_lab import project_closure, specialist_rounds, team_dispatch as dispatch
from app.research_lab import team_rejection as rejection, team_stalled_review as stalled
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome', ['paid_before_application', 'unknown'])
def test_action_terminal_owner_original_ticket_recovers_once_or_remains_unknown(env, monkeypatch, outcome):
    root = env.ws.root
    question = '银行与科技盘中联动：先核目录口径，再核登记时点限制。'
    project = env.f.create(question, env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='9' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, originals, revisions, owner_inputs, summaries, reads, identities = [], [], [], [], [], [], {}
    fault, parked = Event(), Event()
    private_marker = 'LOCAL_REJECTED_ACTION_PROGRESS_TEXT'
    owner_decision = None

    def progress(summary, next_action):
        return dict(task_progress=dict(summary=summary, evidence_refs=['dataset'], unresolved='登记时点会否改变可交付范围？',
            next_action=next_action, approach='比较登记时点与事后描述可用性的边界。',
            decision_use='若时点仅限制实时可得性，保留事后可核范围并记录限制。', wait_for=None))

    def send(route, messages, output, *, before_send, build_messages):
        nonlocal owner_decision
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='目录口径和留存边界独立核查。', minimum_delivery='提供口径、时点限制与留存意见。',
                assignments=[dict(task_ref=role, role=role, goal='核查已审目录边界。', completion_criteria='保留出处与未决限制。',
                                  refs=['dataset'], depends_on=[]) for role in ('data', 'custodian')])
        elif slot in ('data', 'custodian'):
            assignment = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities.setdefault(slot, assignment['task_id'])
            if slot == 'custodian':
                raw = sample_reply('custodian', 'dataset')
            elif assignment['task_id'] == identities['data']:
                raw = progress(private_marker, 'advance')
                originals.append(deepcopy(raw))
            else:
                assert outcome == 'paid_before_application' and owner_decision is not None
                visible = json.dumps(messages, ensure_ascii=False)
                assert owner_decision['new_task']['approach'] in visible and owner_decision['new_task']['decision_use'] in visible
                raw = sample_reply('data', 'dataset')
        elif slot == 'repair_data':
            assert body['stage'] == 'task_action' and body['evidence']['action_kind'] == 'task_progress'
            assert private_marker not in json.dumps(messages)
            raw = progress('只换进度说明，原枚举合同仍未纠正。', 'another-invalid-action')
            raw['task_progress']['approach'] = '另一种说明措辞，仍无合法后继动作。'
            revisions.append(deepcopy(raw))
        elif slot == 'review_stalled':
            owner_inputs.append(deepcopy(body))
            assert body['source']['stage'] == 'task_action' and body['task_kind'] == 'primary'
            assert body['action_kind'] == 'task_progress'
            assert private_marker not in json.dumps(messages)
            if outcome == 'unknown':
                raise OSError('Fixed interruption after the action-terminal owner original send began')
            owner_decision = dict(action='replace_task', reason='原进度动作及本人补正均未形成合法推进，保持原题、换具体办法核资料边界。',
                new_task=dict(role='data', goal='先分开核对目录口径与登记时点含义，再列当前可支持的交付范围。',
                    completion_criteria='给确切出处、可答部分与待核条件。', refs=['dataset'], depends_on=[],
                    approach='逐项对照已审字段与时点说明，区分事后描述可用性和实时可得性限制。',
                    decision_use='据核对结果决定哪些口径现在可交付、哪些需后续待审设计。'), redirects=[])
            raw = deepcopy(owner_decision)
        else:
            assert slot == 'summary' and outcome == 'paid_before_application'
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    original_review = transport._Provider.review_stalled

    def returned_before_application(provider, packet, ticket):
        raw = original_review(provider, packet, ticket)
        if provider.project == project and outcome == 'paid_before_application' and not fault.is_set():
            fault.set()
            raise worker.review.RoleReceiptPending('Fixed action-terminal owner returned before replacement intake')
        return raw

    monkeypatch.setattr(transport._Provider, 'review_stalled', returned_before_application)
    original_known = transport._Provider.known_stalled_review

    def observe_read(provider, packet, ticket):
        raw = original_known(provider, packet, ticket)
        if provider.project == project and provider.route is None:
            reads.append((ticket, raw is not None))
        return raw

    monkeypatch.setattr(transport._Provider, 'known_stalled_review', observe_read)
    original_mark = worker._mark

    def observe_park(work_root, row, state, *args, **kwargs):
        result = original_mark(work_root, row, state, *args, **kwargs)
        if row['project_id'] == project and state == 'needs_reconciliation':
            parked.set()
        return result

    monkeypatch.setattr(worker, '_mark', observe_park)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    url = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, url + suffix, **kwargs)

    async def run():
        # One process and one lifespan: the maintenance path is exercised, not a restart.
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            assert await asyncio.to_thread(parked.wait, 15), calls
            deadline = monotonic() + 18
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if outcome == 'unknown' and job.state == 'needs_reconciliation' or outcome == 'paid_before_application' and job.state in ('completed', 'blocked'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                rows = dispatch._history(db, version)
                data, independent = state['tasks'][identities['data']], state['tasks'][identities['custodian']]
                original_sent = next(row['event'] for row in rows if row['event']['op'] == 'dispatch' and row['event']['task_id'] == data['task_id'])
                key = transport.task_ticket(project, version, original_sent['request'])
                family = rejection.replay(db, version, 'task_action', key)
                source = dict(stage='task_action', request_binding=key, terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
                record = stalled.replay(db, version, source)
                notebook = dispatch.ws.view(db, state['notebook'])
                replacements = [row for row in rows if row['event']['op'] == 'task_replaced']
                successors = [task for task in state['tasks'].values() if task.get('predecessor_task_id') == data['task_id']]
                journal = specialist_rounds.history(db, dispatch.ws._subject(state['notebook']))
                items = [row for row in journal if row['event']['op'] == 'add_item' and row['event'].get('predecessor_task_id') == data['task_id']]
            assert family['stage'] == 'task_action' and family['status'] == 'no_progress' and family['application'] is None
            assert family['rejections'][0]['raw'] == originals[0] and family['result']['raw'] == revisions[0]
            assert family['origin']['kind'] == 'primary' and family['origin']['action_kind'] == 'task_progress'
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            assert len(owner_inputs) == 1 and owner_inputs[0]['source'] == source and owner_inputs[0]['task_kind'] == 'primary'
            assert record['claim']['task_kind'] == 'primary' and record['repair_binding'] is None
            assert calls.count('custodian') == calls.count('repair_data') == calls.count('review_stalled') == 1
            if outcome == 'unknown':
                assert job.state == 'needs_reconciliation' and record['status'] == 'claimed' and record['application'] is None
                assert data['state'] == 'failed' and data['work_id'] is None
                assert not replacements and not successors and not items and not summaries
                assert calls.count('data') == 1
            else:
                assert fault.is_set() and job.state == 'completed', (job.state, job.reason, calls)
                assert (record['ticket'], True) in reads and record['status'] == 'accepted'
                assert record['effective_raw'] == record['raw'] == owner_decision
                assert len(replacements) == len(successors) == len(items) == 1
                replaced, successor, item = replacements[0], successors[0], items[0]
                assert record['application'] == dict(kind='task_replaced', binding=replaced['binding'])
                assert replaced['event']['creator']['source'] == source and replaced['event']['item_binding'] == item['binding']
                assert successor['kind'] == 'primary' and successor['state'] == 'returned' and successor['work_id'] in notebook['work']
                assert data['state'] == 'stopped' and data['replaced_by'] == successor['task_id'] and data['work_id'] is None
                assert len(summaries) == 1
                summarized = {entry['task_id']: entry for entry in summaries[0]['items']}
                assert summarized[successor['task_id']]['work_id'] == successor['work_id']
                assert summarized[independent['task_id']]['work_id'] == independent['work_id']
            before = list(calls)
            for _ in range(2):
                public = (await request('GET')).json()
                shown, = public['stalled_reviews']
                assert shown['source'] == source and shown['task_kind'] == 'primary' and shown['status'] == record['status']
                assert shown['successor_task_id'] == (successors[0]['task_id'] if successors else None)
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.8)
            assert calls == before
            with env.ws.connection() as db:
                receipts = [dict(ticket=ticket, result=json.loads(result), slot=json.loads(grant)['purpose']) for ticket, result, grant in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            expected = Counter(lead=1, data=1 if outcome == 'unknown' else 2, custodian=1, repair_data=1, review_stalled=1,
                               **({} if outcome == 'unknown' else dict(summary=1)))
            assert Counter(calls) == expected
            assert len(receipts) == len({item['ticket'] for item in receipts}) == (5 if outcome == 'unknown' else 7)
            owner, = [item for item in receipts if item['slot'] == 'precompute_team:review_stalled']
            assert owner['ticket'] == record['ticket'] and owner['result']['status'] == ('unknown' if outcome == 'unknown' else 'returned')
            assert sum(item['result']['status'] == 'returned' for item in receipts) == (4 if outcome == 'unknown' else 7)
            assert sum(item['result']['status'] == 'unknown' for item in receipts) == int(outcome == 'unknown')
            original, = [item for item in receipts if item['ticket'] == key]
            repair, = [item for item in receipts if item['ticket'] == family['claim_ticket']]
            assert original['result']['understanding'] == originals[0] and repair['result']['understanding'] == revisions[0]
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
