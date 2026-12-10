"""A role action's real no-progress family must reach the lead as task_action."""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_task_action_no_progress_reaches_its_lead_without_becoming_a_primary_final(env, monkeypatch):
    root = env.ws.root
    question = '银行与科技盘中联动：先核目录口径，再核登记时点限制。'
    project = env.f.create(question, env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='9' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, originals, revisions, owner_inputs, identities = [], [], [], [], {}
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
                # A future real successor may answer; the test never creates one locally.
                assert owner_decision is not None
                visible = json.dumps(messages, ensure_ascii=False)
                assert owner_decision['new_task']['approach'] in visible
                raw = sample_reply('data', 'dataset')
        elif slot == 'repair_data':
            assert body['stage'] == 'task_action' and body['evidence']['action_kind'] == 'task_progress'
            assert body['evidence']['task_id'] == identities['data']
            assert private_marker not in json.dumps(messages) and str(root) not in json.dumps(messages)
            assert any('next_action' in issue['path'] for issue in body['safe_errors']['issues'])
            raw = progress('只换进度说明，原枚举合同仍未纠正。', 'another-invalid-action')
            raw['task_progress']['approach'] = '另一种说明措辞，仍无合法后继动作。'
            revisions.append(deepcopy(raw))
        elif slot == 'review_stalled':
            owner_inputs.append(deepcopy(body))
            assert body['source']['stage'] == 'task_action', 'A rejected action cannot be relabelled as a primary final'
            assert body['task_kind'] == 'primary'
            source, = [item for item in body['tasks'] if item['source_task']]
            assert source['task_id'] == identities['data'] and source['state'] == 'failed'
            owner_decision = dict(action='replace_task', reason='原进度动作及本人补正均未形成合法推进，保持原题、换具体办法核资料边界。',
                new_task=dict(role='data', goal='先分开核对目录口径与登记时点含义，再列当前可支持的交付范围。',
                    completion_criteria='给确切出处、可答部分与待核条件。', refs=['dataset'], depends_on=[],
                    approach='逐项对照已审字段与时点说明，区分事后描述可用性和实时可得性限制。',
                    decision_use='据核对结果决定哪些口径现在可交付、哪些需后续待审设计。'), redirects=[])
            raw = deepcopy(owner_decision)
        elif slot == 'repair_stalled_review':
            assert owner_decision is not None and body['evidence']['source']['stage'] == 'task_action'
            raw = deepcopy(owner_decision)  # Never replace the author's choice with stop to fit an old schema.
        else:
            assert slot == 'summary'
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    url = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, url + suffix, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            assert (await request('POST', '/jobs', json=dict(review_version=version, allow_role_projection=True))).status_code == 202
            deadline = monotonic() + 20
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('waiting', 'completed', 'blocked', 'needs_reconciliation'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                history = dispatch._history(db, version)
                data, independent = state['tasks'][identities['data']], state['tasks'][identities['custodian']]
                original_sent = next(row['event'] for row in history if row['event']['op'] == 'dispatch' and row['event']['task_id'] == data['task_id'])
                family_key = transport.task_ticket(project, version, original_sent['request'])
                family = rejection.replay(db, version, 'task_action', family_key)
                failed, = [row['event'] for row in history if row['event'].get('rejected_reply') == originals[0]]
                notebook = dispatch.ws.view(db, state['notebook'])
            with env.ws.connection() as db:
                receipts = [dict(ticket=key, result=json.loads(result), slot=json.loads(grant)['purpose']) for key, result, grant in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert family['status'] == 'no_progress' and family['stage'] == 'task_action'
            assert family['origin']['kind'] == 'primary' and family['origin']['action_kind'] == 'task_progress'
            assert family['request_binding'] == family_key and len(family['claims']) == 1
            assert family['rejections'][0]['raw'] == originals[0] and family['result']['raw'] == revisions[0]
            assert failed['task_id'] == data['task_id'] and failed['work_id'] is None
            assert family['application'] is None
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            original_paid, = [item for item in receipts if item['ticket'] == family_key]
            repair_paid, = [item for item in receipts if item['ticket'] == family['claim_ticket']]
            assert original_paid['result']['status'] == repair_paid['result']['status'] == 'returned'
            assert original_paid['result']['understanding'] == originals[0] and repair_paid['result']['understanding'] == revisions[0]
            assert calls.count('custodian') == calls.count('repair_data') == 1
            assert len(receipts) == len({item['ticket'] for item in receipts})
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            if not owner_inputs:
                # These are pre-fix observations, not a limit on future lawful owner/successor calls.
                assert data['state'] == 'failed' and data['work_id'] is None
                assert Counter(calls) == Counter(lead=1, data=1, custodian=1, repair_data=1)
                assert len(receipts) == 4 and all(item['result']['status'] == 'returned' for item in receipts)
                assert not any(row['event']['op'] in ('checkpoint', 'task_replaced') for row in history)
            source = dict(stage='task_action', request_binding=family_key,
                terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
            assert owner_inputs, dict(job=job.state, reason=job.reason, calls=dict(Counter(calls)), source=source,
                failed_task=data['task_id'], original_ticket=family_key, repair_ticket=family['claim_ticket'],
                independent_work=independent['work_id'])
            assert owner_inputs[0]['source'] == source
            successors = [item for item in state['tasks'].values() if item.get('predecessor_task_id') == data['task_id']]
            successor, = successors
            assert data['state'] == 'stopped' and data['replaced_by'] == successor['task_id']
            assert successor['kind'] == 'primary' and successor['state'] == 'returned'
            assert successor['work_id'] in notebook['work'] and data['work_id'] is None
            assert successor['creator']['source'] == source
            assert job.state == 'completed' and calls.count('review_stalled') == calls.count('summary') == 1
            assert calls.count('data') == 2 and 'repair_stalled_review' not in calls
            assert len(receipts) == 7 and all(item['result']['status'] == 'returned' for item in receipts)
            before = list(calls)
            public = (await request('GET')).json()
            shown, = public['stalled_reviews']
            assert shown['task_kind'] == 'primary' and shown['source'] == source
            assert shown['successor_task_id'] == successor['task_id']
            assert public['summary']['next_step'] == 'wait_material'
            assert (await request('POST', '/jobs', json=dict(review_version=version,allow_role_projection=True))).json()['job_id'] == job.job_id
            await asyncio.sleep(.5)
            assert calls == before

    asyncio.run(run())
