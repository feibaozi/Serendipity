"""Normal service reassignment preserves the new role's actual advice contract."""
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
from app.research_lab import project_closure, team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_lead_reassigns_stalled_data_to_observer_and_method_receives_actual_advice(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核资料口径、可得性及限制，保留独立成果。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, method_inputs, observer_wires, summaries = [], [], [], []
    chosen = None
    initial_bad = None
    observer_answer = dict(refs=['dataset'], category='design_gap',
        expected='原任务需要有出处的资料口径与可得性说明。',
        observed='当前协作中原数据任务未形成可引用的终态成果，只能核对已审材料摘要。',
        impact='这份流程意见不能提供联动读数，方法角色需保留缺口。',
        disposition='保留原任务失败历史及独立留存意见，将限制交回方法角色和负责人。',
        recognition='后续出现可核成果时再比对它是否满足原最低交付。')
    approach = '从流程预期、实际已得材料和交付缺口逐项核对，避免重复要求同一无效数据回件。'
    decision_use = '若仅有流程缺口就保留方法设计限制；若有新的可核成果再据其出处审阅。'

    def replacement(body):
        nonlocal chosen
        if chosen is None:
            source, = [item for item in body['tasks'] if item['source_task']]
            method, = [item for item in body['tasks'] if item['role'] == 'method' and item['state'] == 'blocked']
            assert source['role'] == 'data' and source['state'] == 'failed'
            chosen = dict(action='replace_task', reason='原数据任务合同补正无进展，改派流程观察职责检查交付缺口并接续方法审阅。',
                new_task=dict(role='observer', goal='核对本次协作中资料交付与原预期的缺口。',
                    completion_criteria='用流程观察合同给出处、实际缺口、影响与重开条件，不提供数据读数。',
                    refs=['dataset'], depends_on=[], approach=approach, decision_use=decision_use),
                redirects=[dict(task_id=method['task_id'], refs=['dataset'])])
        return deepcopy(chosen)

    def send(route, messages, output, *, before_send, build_messages):
        nonlocal initial_bad
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='核资料后审方法，独立留存。', minimum_delivery='资料口径、缺口与独立留存意见。',
                assignments=[dict(task_ref=role, role=role, goal='核资料口径、可得性与限制。',
                    completion_criteria='给出有出处的可答部分和缺口。', refs=['dataset'],
                    depends_on=['data'] if role == 'method' else []) for role in ('data', 'method', 'custodian')])
        elif slot == 'data':
            raw = sample_reply('data', 'dataset')
            raw['limits'][0].update(refs=['LOCAL_INITIAL_BAD_SCOPE'], text='LOCAL_INITIAL_REJECTED_TEXT')
            initial_bad = deepcopy(raw)
        elif slot == 'repair_data':
            assert 'LOCAL_INITIAL_BAD_SCOPE' not in json.dumps(messages)
            assert 'LOCAL_INITIAL_REJECTED_TEXT' not in json.dumps(messages)
            raw = sample_reply('data', 'dataset')
            raw['limits'][0].update(refs=['DIFFERENT_INVALID_SCOPE'], text='仍未修正引用合同。')
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif slot == 'review_stalled':
            raw = replacement(body)
        elif slot == 'repair_stalled_review':
            # Preserve the same lawful reassignment if the current product rejects it.
            raw = replacement(body['evidence'])
        elif slot == 'observer':
            observer_wires.append(deepcopy(messages))
            assert approach in json.dumps(messages, ensure_ascii=False)
            assert decision_use in json.dumps(messages, ensure_ascii=False)
            raw = deepcopy(observer_answer)
        elif slot == 'method':
            method_inputs.append(body)
            raw = sample_reply('method', 'dataset')
            raw.update(reason='接到的是流程观察及限制，尚无可采纳的联动数据观察。',
                       decision_use='保留可设计的部分与数据缺口，由负责人审阅是否继续。')
        else:
            assert slot == 'summary'
            summaries.append(body['evidence'])
            raw = answer(body['evidence'], 'wait_material')
            assert 'plan_selection' not in raw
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
                originals = {item['role']: item for item in state['first_reply']['assignments']}
                successors = [item for item in state['tasks'].values() if item['task_id'] not in {value['task_id'] for value in originals.values()}]
                notebook = dispatch.ws.view(db, state['notebook'])
                history = dispatch._history(db, version)
                source = state['tasks'][originals['data']['task_id']]
                independent = state['tasks'][originals['custodian']['task_id']]
                method = state['tasks'][originals['method']['task_id']]
            with env.ws.connection() as db:
                receipts = [(key, json.loads(result), json.loads(grant)['purpose']) for key, result, grant in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            assert len(successors) == 1, dict(job=job.state, reason=job.reason, calls=Counter(calls),
                                             states={key: item['state'] for key, item in state['tasks'].items()})
            successor, = successors
            assert successor['role'] == 'observer' and successor['state'] == 'returned', dict(job=job.state, reason=job.reason, calls=Counter(calls), successor=successor)
            observer_work = notebook['work'][successor['work_id']]
            assert observer_work['role'] == 'observer' and observer_work['raw']['proposal'] == observer_answer
            assert observer_work['raw']['receipt']['raw'] == observer_answer
            assert observer_work['raw']['proposal']['observed'] == observer_answer['observed']
            assert 'limits' not in observer_work['raw']['proposal'] and 'DataReply' not in observer_wires[0][0]['content']
            assert source['state'] == 'stopped' and source['replaced_by'] == successor['task_id'] and source['work_id'] is None
            failed, = [row['event'] for row in history if row['event'].get('rejected_reply') == initial_bad]
            assert failed['task_id'] == source['task_id'] and failed['work_id'] is None
            assert method['state'] == 'returned' and method['depends_on'] == [successor['task_id']]
            assert len(method_inputs) == 1 and method_inputs[0]['pending_data'] == {}
            assert method_inputs[0]['data'] == dict(observed=None, refs=[], limits=[])
            assert method_inputs[0].get('data_binding') is None
            brief = json.loads(method_inputs[0]['task']['minimum_delivery'])
            assignment = json.loads(brief['assignment'])
            assert assignment['pending_team_replies'] == {successor['task_id']: dict(role='observer', kind='primary',
                work_id=successor['work_id'], reply=observer_answer)}
            assert len(summaries) == 1
            summarized = {item['task_id']: item for item in summaries[0]['items']}
            assert summarized[successor['task_id']]['role'] == 'observer'
            assert summarized[successor['task_id']]['work_id'] == successor['work_id']
            assert summarized[successor['task_id']]['reply'] == observer_answer
            assert summarized[source['task_id']]['state'] == 'stopped' and summarized[source['task_id']]['work_id'] is None
            assert summarized[independent['task_id']]['work_id'] == independent['work_id']
            assert summarized[method['task_id']]['reply']['method_id'] is None and summarized[method['task_id']]['reply']['pilot'] is None
            assert Counter(calls) == Counter({slot: 1 for slot in ('lead', 'data', 'repair_data', 'custodian', 'review_stalled', 'observer', 'method', 'summary')})
            assert len(receipts) == len({key for key, _, _ in receipts}) == 8
            assert all(result['status'] == 'returned' for _, result, _ in receipts)
            observer_receipt, = [result for _, result, purpose in receipts if purpose == 'precompute_team:observer']
            assert observer_receipt['understanding'] == observer_answer
            source_receipt, = [result for _, result, purpose in receipts if purpose == 'precompute_team:data']
            assert source_receipt['understanding'] == initial_bad
            assert job.state == 'completed'
            before = list(calls)
            public = (await request('GET')).json()
            shown = {item['task_id']: item for item in public['tasks']}
            assert shown[successor['task_id']]['role'] == 'observer'
            assert observer_answer['observed'] in shown[successor['task_id']]['opinion']
            assert shown[successor['task_id']]['predecessor_task_id'] == source['task_id']
            assert shown[successor['task_id']]['approach'] == approach and shown[successor['task_id']]['decision_use'] == decision_use
            assert shown[source['task_id']]['replaced_by'] == successor['task_id']
            public_items = {item['task_id']: item for item in public['summary']['items']}
            assert public_items[independent['task_id']]['work_id'] == independent['work_id']
            assert public_items[successor['task_id']]['role'] == 'observer'
            assert public_items[successor['task_id']]['work_id'] == successor['work_id']
            assert calls == before
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
