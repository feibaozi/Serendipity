"""Normal-entry red: a paid primary refs rejection must return to that exact author.

Current missing behavior is automatic task repair, not an unpaid/unknown model call.
The proposed repair_data slot is the next contract's spelling, not a live fallback.
"""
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
from app.research_lab import project_closure, team_dispatch as dispatch, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_paid_primary_refs_rejection_returns_to_its_author_and_keeps_independent_work(env, monkeypatch):
    root = env.ws.root
    question = '银行与科技盘中联动：先核查登记目录的口径及限制。'
    minimum_delivery = '提交目录口径、限制与材料留存意见。'
    project = env.f.create(question, env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='6' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, originals, repairs, summary_inputs, identities = [], [], [], [], {}
    invalid_ref = 'LOCAL_UNAPPROVED_PRIMARY_REF_6023'
    private_marker = 'LOCAL_REJECTED_PRIMARY_TEXT_3718'

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'lead':
            raw = dict(initial_answer='先独立核查目录与留存范围。', minimum_delivery=minimum_delivery,
                assignments=[dict(task_ref=ref, role=role, goal=goal, completion_criteria='保留依据与未决事项。',
                                  refs=['dataset'], depends_on=[])
                             for ref, role, goal in (('scope', 'data', '核查目录口径与资料边界'),
                                                     ('archive', 'custodian', '核查材料留存范围'))])
        elif slot in ('data', 'custodian'):
            brief = json.loads(body['minimum_delivery'])
            assignment = json.loads(brief['assignment'])
            identities[slot] = assignment['task_id']
            raw = sample_reply(slot, 'dataset')
            if slot == 'data':
                raw['limits'][0].update(refs=[invalid_ref], text=private_marker)
                originals.append(deepcopy(raw))
        elif slot == 'repair_data':
            repairs.append(deepcopy(body))
            wire = json.dumps(messages, ensure_ascii=False)
            assert question in wire and minimum_delivery in wire
            assert identities['data'] in wire and 'dataset' in wire
            assert invalid_ref not in wire and private_marker not in wire and str(root) not in wire
            assert 'rejected_reply' not in body and 'original_reply' not in body
            assert any('refs' in issue['path'] for issue in body['safe_errors']['issues'])
            raw = sample_reply('data', 'dataset')
        else:
            assert slot == 'summary'
            summary_inputs.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    route_base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, path, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET', route_base)).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            queued = await request('POST', route_base + '/jobs', json=submit)
            assert queued.status_code == 202, queued.text
            deadline = monotonic() + 12
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'waiting', 'blocked', 'needs_reconciliation'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as journal:
                state = dispatch.status(journal, version)
                notebook = workspace.view(journal, state['notebook'])
                events = dispatch._history(journal, version)
            with env.ws.connection() as db:
                receipts = [(row[0], json.loads(row[1]), json.loads(row[2])['purpose']) for row in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r '
                    'JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            original, = [entry for entry in receipts if entry[2] == 'precompute_team:data']
            assert original[1]['status'] == 'returned' and json.loads(original[1]['content']) == originals[0]
            data = state['tasks'][identities['data']]
            independent = state['tasks'][identities['custodian']]
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            independent_work = independent['work_id']
            assert calls.count('data') == calls.count('custodian') == 1
            assert any(row['event'].get('rejected_reply') == originals[0] for row in events)
            # This is the missing normal transition: the supplier already returned
            # a paid reply and the independent branch has a real successful work.
            assert data['state'] == 'returned', (job.state, job.reason, data['state'], data.get('error'), calls,
                                                original[0], independent_work)
            assert job.state == 'completed' and len(repairs) == 1
            assert Counter(calls) == Counter(lead=1, data=1, custodian=1, repair_data=1, summary=1)
            assert calls[0] == 'lead' and calls[-1] == 'summary'
            evidence, = summary_inputs
            accepted = {item['task_id']: item for item in evidence['items']}
            assert accepted[identities['data']]['state'] == 'returned'
            assert accepted[identities['data']]['work_id'] == data['work_id']
            assert accepted[identities['custodian']]['work_id'] == independent_work
            assert notebook['work'][independent_work]['raw']['proposal']['disposition'] == 'retain'
            panel = (await request('GET', route_base)).json()
            chosen = {item['task_id']: item for item in panel['summary']['items']}
            assert chosen[identities['data']]['work_id'] == data['work_id']
            assert chosen[identities['custodian']]['work_id'] == independent_work
            before = list(calls)
            for _ in range(2):
                assert (await request('POST', route_base + '/jobs', json=submit)).json()['job_id'] == job.job_id
                assert (await request('GET', route_base)).status_code == 200
            await asyncio.sleep(.7)
            assert calls == before
        assert len(receipts) == len({ticket for ticket, _, _ in receipts}) == 5
        assert all(result['status'] == 'returned' for _, result, _ in receipts)
        assert not project_closure.status(root, project)['closed']
        assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
