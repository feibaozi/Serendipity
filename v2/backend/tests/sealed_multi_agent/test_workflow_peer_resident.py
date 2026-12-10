"""Current resident direct help without a redundant null continuation field."""
import asyncio
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import chain_budget, team_dispatch
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('tool_first', [False, True])
def test_current_direct_help_omits_null_continuation_and_returns_to_original_role(env, monkeypatch, tool_first):
    root = env.ws.root
    question = '银行与科技盘中联动：先核对目录覆盖和时点限制。'
    project = env.f.create(question, env.d['dataset_id'])
    chain_budget.ResearchChain(env.ws).create(project, chain_budget.TEAM_OBSERVATION_LIMITS,
        confirmed_by=getpass.getuser(), ttl_seconds=600, mode='live', team_authorization='e' * 64,
        role_design=True)
    assert chain_budget.project_status(root, project)['chain']['dispatch_policy'] == chain_budget.RESEARCH_CONTINUATION_POLICY
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, parent_inputs, helper_inputs, owner_reviews = [], [], [], []
    tool_receipts = []
    finding = '目录已经登记，尚无报价观测，实际覆盖仍未知。'
    ask = dict(role='observer', question='目录声明能否证明实际报价覆盖？',
               decision_use='根据答复决定必须保留哪些资料限制。', refs=['dataset'])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot, stage])
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='先核对资料边界。',
                minimum_delivery='提交资料依据及覆盖限制。', assignments=[dict(task_ref='scope', role='data',
                    goal='核对目录覆盖与可用时点。', completion_criteria='交可核查意见与未决项。',
                    refs=sorted(body['materials']), depends_on=[], method_delivery=None)]))
        elif slot == 'data':
            parent_inputs.append(deepcopy(body))
            if len(parent_inputs) == 1:
                assert set(body['materials']) == {'_question', 'dataset'}
                raw = dict(tool_request=dict(op='prototype_capabilities')) if tool_first else dict(ask_role=deepcopy(ask))
            else:
                assert len(parent_inputs) == 2
                material_refs = [ref for ref in body['materials'] if ref.startswith('peer:')]
                peer_ref, = material_refs
                assert json.loads(body['materials'][peer_ref])['finding'] == finding
                assignment = json.loads(json.loads(body['minimum_delivery'])['assignment'])
                request_id = peer_ref.removeprefix('peer:')
                assert assignment['peer_replies'][request_id]['ref'] == peer_ref
                assert assignment['peer_replies'][request_id]['work_id']
                raw = sample_reply('data', 'dataset')
                raw['limits'].append(dict(kind='missing', refs=[peer_ref], text='依据同事回信保留覆盖未知。',
                                         recheck='取得获准报价后核查覆盖。'))
        elif slot == 'tool_data':
            assert tool_first
            receipt = json.loads(messages[-1]['content'])
            assert receipt['local_tool_receipt']['operation'] == 'prototype_capabilities'
            assert receipt['local_tool_receipt']['operators']
            tool_receipts.append(receipt)
            raw = dict(ask_role=deepcopy(ask))
        elif slot == 'observer':
            helper_inputs.append(deepcopy(body))
            assert ask['question'] in json.dumps(body, ensure_ascii=False)
            helper_refs = {'_question', 'dataset'}
            if tool_first:
                helper_refs.add(tool_receipts[0]['source_ref'])
            assert set(body['materials']) == helper_refs
            assert body['materials']['_question'] == question
            raw = dict(status='unknown', finding=finding, refs=['dataset'])
        else:
            assert stage == 'summary', (slot, stage)
            evidence = body['current_business_request']['evidence']
            item, = evidence['items']
            assert item['role'] == 'data' and item['state'] == 'returned'
            assert any(limit['text'] == '依据同事回信保留覆盖未知。' for limit in item['reply']['limits'])
            owner_reviews.append(deepcopy(evidence))
            raw = dict(business_decision=answer(evidence, 'wait_material'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def run():
        base = f'/api/v2/research-lab/projects/{project}/team-review'
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                version = (await client.get(base)).json()['review_version']
                queued = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert queued.status_code == 202, queued.text
            deadline = monotonic() + 60
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                    break
                await asyncio.sleep(.05)
            assert job.state == 'completed', (job.model_dump(), calls)
            expected = [['owner_work', 'lead'], ['data', None]]
            if tool_first:
                expected.append(['tool_data', None])
            assert calls == expected + [['observer', None], ['data', None], ['owner_work', 'summary']]
            before = deepcopy(calls)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                public = await client.get(base)
                assert public.status_code == 200 and public.json()['state'] == 'summarized'
                assert (await client.post(base + '/jobs', json=dict(review_version=version,
                    allow_role_projection=True))).json()['job_id'] == job.job_id
            assert calls == before
            with sqlite3.connect(worker.review.context(root, project)[3]) as db:
                state = team_dispatch.status(db, version)
                events = [json.loads(row[0])['event']
                          for row in db.execute('select body from specialist_rounds order by rowid')]
            requests, = [event for event in events if event.get('op') == 'ask']
            assert requests['request'] == dict(ask, continuation=None)
            assert requests['origin_tool_turn'] == (0 if tool_first else None)
            dispatches = [event for event in events if event.get('op') == 'dispatch']
            assert len(dispatches) == 3
            for dispatched in dispatches:
                assert dispatched['request']['manifest']['peer_request_protocol'] == 'peer_context_binding_v1'
            main, = [task for task in state['tasks'].values() if task['kind'] == 'primary']
            helper, = [task for task in state['tasks'].values() if task['kind'] == 'assistance']
            assert helper['parent_task_id'] == main['task_id'] and helper['state'] == 'returned'
            peer = main['peer_replies'][helper['request_id']]
            assert peer['work_id'] == helper['work_id'] and peer['assistance_task_id'] == helper['task_id']
            public_item, = public.json()['summary']['items']
            assert public_item['work_id'] == main['work_id']
            assert public_item['task_id'] == main['task_id'] and public_item['outcome'] == 'adopt'
            with env.ws.connection(readonly=True) as db:
                receipts = list(db.execute('select request_key,result from model_receipts'))
                assert len(receipts) == (6 if tool_first else 5)
                assert all(json.loads(raw)['status'] == 'returned' for _, raw in receipts)
                paid_asks = [json.loads(json.loads(raw)['content']) for _, raw in receipts
                             if 'ask_role' in json.loads(json.loads(raw)['content'])]
                assert paid_asks == [dict(ask_role=ask)]
                for table in ('flow_v2_approvals', 'flow_v2_starts'):
                    assert db.execute('select count(*) from ' + table).fetchone()[0] == 0
            proof = dict(kind='fixed_provider_current_direct_help', tool_first=tool_first, calls=calls, ask=ask,
                         effective_request=requests, paid_original_asks=paid_asks, tool_receipts=tool_receipts,
                         parent_inputs=parent_inputs, helper_inputs=helper_inputs, owner_review=owner_reviews,
                         job=job.model_dump(), public=public.json(), actual_official_calls=0,
                         formal_approvals=0, formal_starts=0, prototype_runs=0)
            (root / 'workflow-peer-proof.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding='utf-8')

    asyncio.run(run())
