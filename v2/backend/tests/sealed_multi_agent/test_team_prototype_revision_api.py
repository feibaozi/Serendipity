"""Fixed role choices revise a real synthetic prototype, then ask for peer review."""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import os
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_tools as tools
from app.api import research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, prototype_runner, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample


def test_role_revises_mismatched_sample_then_peer_reviews_exact_v2_and_parent_submits(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：先核查比较口径和方法能力，保留资料限制。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='5' * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, role_inputs, tool_receipts, specs, summaries, helper_inputs = [], [], [], [], [], []
    identities = {}
    finding = 'v2 交换输入后得到负差值，仅支持此合成样例的减法方向，不代表市场联动观测。'

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        owner_stage = body.get('stage_origin', {}).get('stage') if slot == 'owner_work' else None
        if owner_stage == 'lead':
            raw = dict(initial_answer='先核方法样例与资料边界。', minimum_delivery='说明样例方法能力和实际资料缺口。',
                assignments=[dict(task_ref=role, role=role, goal=goal, completion_criteria='以证据说明能力及限制。',
                    refs=sorted(body['materials']), depends_on=[]) for role, goal in
                    [('data', '核查比较方向及方法样例'), ('custodian', '核查资料留存边界')]])
        elif slot == 'data':
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities['parent'] = current['task_id']
            role_inputs.append(deepcopy(body))
            if len(role_inputs) == 1:
                raw = dict(tool_request=dict(op='prototype_capabilities'))
            else:
                assert len(role_inputs) == 2 and len(helper_inputs) == 1
                reply = current['peer_replies'][identities['request']]
                assert reply['reply']['finding'] == finding and reply['work_id']
                assert reply['reply']['refs'] == [tool_receipts[2]['source_ref']]
                assert json.loads(body['materials'][tool_receipts[1]['source_ref']]) == tool_receipts[1]['local_tool_receipt']
                assert json.loads(body['materials'][tool_receipts[2]['source_ref']]) == tool_receipts[2]['local_tool_receipt']
                raw = sample_reply('data', 'dataset')
                raw['limits'].append(dict(kind='missing', refs=[reply['ref'], tool_receipts[2]['source_ref']],
                    text=finding, recheck='取得获准真实数据并由用户审批正式方案后再核实际联动。'))
        elif slot == 'tool_data':
            receipt = json.loads(messages[-1]['content'])
            tool_receipts.append(deepcopy(receipt))
            value = receipt['local_tool_receipt']
            assert str(root) not in json.dumps(messages, ensure_ascii=False)
            if len(tool_receipts) == 1:
                assert value['operators'] and value['sample_scope'] == 'synthetic_only'
                # This is an explicit fixed engineering role choice, not a live default.
                spec = sample()
                spec['purpose'] = '检查有方向的差值样例。'
                spec['decision_use'] = '决定是否需另设输入区分减法与无方向距离。'
                spec['expectation']['table']['rows'][0]['difference'] = 9.0
                specs.append(deepcopy(spec))
                raw = dict(tool_request=dict(op='prototype_run', prototype=spec))
            elif len(tool_receipts) == 2:
                assert value['status'] == 'mismatched' and value['actual_output']['rows'][0]['difference'] == 2.0
                assert value['differences'][0]['expected'] == 9.0
                spec = sample()
                spec['purpose'] = '用交换输入的样例区分有方向减法和绝对距离。'
                spec['decision_use'] = '负值保留方向；若仍为正值则不能采用方向解释。'
                spec['parent_prototype'] = receipt['source_ref']
                spec['revision_reason'] = 'v1 实际差值为2而预期9；交换左右输入使有方向减法与绝对距离产生不同答案。'
                spec['tables']['sample']['rows'][0] = dict(left=1.0, right=3.0)
                spec['expectation']['table']['rows'][0] = dict(left=1.0, right=3.0, difference=-2.0)
                specs.append(deepcopy(spec))
                raw = dict(tool_request=dict(op='prototype_run', prototype=spec))
            else:
                assert len(tool_receipts) == 3 and value['status'] == 'matched'
                assert value['actual_output']['rows'][0]['difference'] == -2.0
                raw = dict(ask_role=dict(role='observer', question='请复查指定v2交换输入样例是否支持差值方向；不得当作真实观测。',
                    decision_use='若v2不能区分方向则继续修订样例；通过也只交付设计限制。',
                    refs=[receipt['source_ref']], continuation=None))
        elif slot == 'observer':
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            helper_inputs.append(deepcopy(body))
            assert current['kind'] == 'assistance'
            identities['helper'], identities['request'] = current['task_id'], current['request_id']
            brief = json.loads(body['minimum_delivery'])
            requested = brief['peer_request']
            assert requested['refs'] == [tool_receipts[2]['source_ref']]
            actual = json.loads(body['materials'][requested['refs'][0]])
            assert actual['prototype'] == specs[1] and actual['actual_output']['rows'][0]['difference'] == -2.0
            assert actual['prototype']['parent_prototype'] == tool_receipts[1]['source_ref']
            assert actual['execution']['kind'] == 'executed'
            raw = dict(status='supported', finding=finding, refs=requested['refs'])
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        else:
            assert owner_stage == 'summary'
            evidence = body['current_business_request']['evidence']
            summaries.append(deepcopy(evidence))
            raw = answer(evidence, 'wait_material')
        if owner_stage:
            if owner_stage == 'lead' and json.loads(body['materials']['dataset']).get('dispatch_policy') == 'method_validation_v1':
                for assignment in raw['assignments']:
                    assignment['method_delivery'] = None
            raw = dict(business_decision=raw)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base + suffix, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            question, initial_materials, version, path = worker.review.context(root, project)
            initial_materials = deepcopy(initial_materials)
            assert 'intraday_catalogue' not in initial_materials
            assert (await request('GET')).json()['review_version'] == version
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            deadline = monotonic() + 60
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'blocked', 'waiting', 'needs_reconciliation'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(path)) as db:
                state = dispatch.status(db, version)
                rows = dispatch._history(db, version)
                notebook = workspace.view(db, state['notebook'])
                data = state['tasks'][identities['parent']]
                independent, = [task for task in state['tasks'].values() if task['role'] == 'custodian']
                first_sent = next(row['event'] for row in rows if row['event']['op'] == 'dispatch' and row['event']['task_id'] == data['task_id'])
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            assert data['state'] == 'returned' and len(helper_inputs) == 1 and job.state == 'completed', (
                job.state, job.reason, calls, data['state'], [item['local_tool_receipt'].get('status') for item in tool_receipts])
            with closing(sqlite3.connect(path)) as db:
                tool_history = tools.consumed_history(db, version, data['task_id'], first_sent['request']['binding'], 2)
            assert Counter(calls) == Counter(owner_work=2, data=2, tool_data=3, observer=1, custodian=1)
            assert [row['request']['intent']['op'] for row in tool_history] == ['prototype_capabilities', 'prototype_run', 'prototype_run']
            assert [row['result'] for row in tool_history] == [item['local_tool_receipt'] for item in tool_receipts]
            first, second = [item['local_tool_receipt'] for item in tool_receipts[1:]]
            assert first['prototype'] == specs[0] and second['prototype'] == specs[1]
            assert first['prototype']['tables'] != second['prototype']['tables']
            assert first['actual_output'] != second['actual_output']
            assert first['status'] == 'mismatched' and second['status'] == 'matched'
            assert second['prototype']['parent_prototype'] == tool_receipts[1]['source_ref']
            assert tool_receipts[1]['source_ref'] != tool_receipts[2]['source_ref']
            for result in (first, second):
                assert result['sample_scope'] == 'synthetic_only' and result['formal_execution_authorized'] is False
                assert result['usage']['worker_pid'] != os.getpid() and result['usage']['elapsed_ms'] > 0
                actual = prototype_runner.read(root / 'prototype-attempts' / result['execution']['attempt_id'], result['prototype'])
                assert actual['status'] == 'succeeded' and actual['result']['actual_output'] == result['actual_output']
            assert first['execution']['attempt_id'] != second['execution']['attempt_id']
            with closing(sqlite3.connect(path)) as db:
                output = peer.view(db, version, identities['request'])
            assert output['origin_tool_turn'] == 2 and output['request']['refs'] == [tool_receipts[2]['source_ref']]
            assert output['answer']['task_id'] == identities['helper'] and output['answer']['reply']['finding'] == finding
            assert worker.review.context(root, project)[:3] == (question, initial_materials, version)
            assert {ref: notebook['sources'][ref] for ref in initial_materials} == initial_materials
            evidence, = summaries
            assert len(evidence['items']) == 2 and len(evidence['peer_assistance']) == 1
            assert {item['task_id']: item['work_id'] for item in evidence['items']}[data['task_id']] == data['work_id']
            with env.ws.connection() as db:
                receipts = [(row[0], json.loads(row[1])) for row in db.execute('SELECT request_key,result FROM model_receipts ORDER BY rowid')]
                assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
            assert len(receipts) == len({ticket for ticket, _ in receipts}) == 9
            assert all(raw['status'] == 'returned' for _, raw in receipts)
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            assert not project_closure.status(root, project)['closed']
            public = (await request('GET')).json()
            transport.verify_summary_completion(root, project, version, job.chain_id, public['summary_receipt'])
            before = list(calls)
            for _ in range(2):
                assert (await request('GET')).json()['summary']
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.6)
            assert calls == before

    asyncio.run(run())
