"""Prototype capability discovery must use the normal resident team entry."""
import asyncio
from collections import Counter
from contextlib import closing
import getpass
import json
import sqlite3
from time import monotonic
from threading import Event

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from jsonschema import Draft202012Validator

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import intraday_catalogue, intraday_selection, project_closure, prototype, team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS, TRIAL_DISPATCH_POLICY
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample
from test_team_prototype_core import join_sample
from test_prototype_window import table


def window_sample():
    source = table([('A', 2, 100), ('B', 1, 70), ('A', 1, 10), ('B', 2, 50)]).model_dump()
    rows = [dict(row, baseline=baseline) for row, baseline in zip(source['rows'], [99, None, None, 70], strict=True)]
    return dict(purpose='Check grouped historical mean', decision_use='Detect a boundary mismatch', parent_prototype=None,
        revision_reason='First controlled check', tables=dict(sample=source), output='baseline',
        steps=[dict(id='baseline', operation='group_trailing_window', operator_version='1', inputs=['sample'],
            parameters=dict(by=['group'], order_by='order', column='value', stat='mean', window=1,
                min_periods=1, include_current=False, missing='error', output_column='baseline'))],
        expectation=dict(table=dict(columns=source['columns'] + [dict(name='baseline', dtype='number',
            meaning='trailing mean(value)')], rows=rows), keys=[], order='row',
            comparison=dict(mode='exact', rtol=0.0, atol=0.0)))


@pytest.mark.parametrize('action', ['discover', 'run_sample', 'run_sample_recover', 'run_window', 'wait_window', 'run_join',
    'run_sample_with_catalogue'])
def test_role_discovers_and_uses_synthetic_capabilities(env, monkeypatch, tmp_path, action):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：先核目录和方法能力，保留限制。', env.d['dataset_id'])
    with_catalogue = action == 'run_sample_with_catalogue'
    if with_catalogue:
        monkeypatch.setattr(intraday_catalogue, 'SOURCE_ROOT', tmp_path)
        registry = tmp_path / 'cn_sw_index/index_info/full'
        registry.mkdir(parents=True)
        pq.write_table(pa.table(dict(index_code=['801780.SI'], index_name=['银行'], index_type=['L1'])),
                       registry / 'all.parquet')
        intraday_selection.select(root, project, [('industry_directory', 'all')])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64,
        role_design=action in ('run_window', 'run_join') or with_catalogue)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, discoveries, results = [], [], []
    window = prototype._OPERATORS['group_trailing_window']
    if action == 'wait_window':
        monkeypatch.delitem(prototype._OPERATORS, 'group_trailing_window')
    interrupted = Event()
    if action == 'run_sample_recover':
        from app.api import research_team_tools as tools
        perform = tools._prototype_result

        def stop_before_intake(*args, **kwargs):
            value = perform(*args, **kwargs)
            if not interrupted.is_set():
                interrupted.set()
                raise worker.review.RoleReceiptPending('Controlled stop after original prototype publication before tool intake')
            return value

        monkeypatch.setattr(tools, '_prototype_result', stop_before_intake)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'owner_work' and body['stage_origin']['stage'] == 'lead':
            if action == 'run_join':
                inventory = json.loads(body['materials']['dataset'])['synthetic_tools']
                assert inventory['scope'] == 'synthetic_only' and inventory['formal_execution_authorized'] is False
                assert {'operation': 'keyed_join', 'version': '1'} in inventory['at_authorization']
            if action == 'run_window':
                assert json.loads(body['materials']['dataset'])['dispatch_policy'] == TRIAL_DISPATCH_POLICY
                instruction = body['current_business_request']['instruction']
                assert '角色可自主用自己构造的合成输入和受控原型工具' in instruction
                assert '不得要求专员读明细、计算' not in instruction
                assert '正式研究计算需用户另行审批与启动' in instruction
                assert '全部非 _question 材料键' in instruction
            raw = dict(business_decision=dict(initial_answer='目录核查与留存意见独立推进。', minimum_delivery='目录依据、方法能力和限制。',
                assignments=[dict(task_ref=role, role=role, goal='检查本职责可用能力及其限制。',
                    completion_criteria='有出处地说明能力和仍缺条件。', refs=sorted(body['materials']), depends_on=[])
                    for role in ('data', 'custodian')]))
            if json.loads(body['materials']['dataset']).get('dispatch_policy') == 'method_validation_v1':
                for assignment in raw['business_decision']['assignments']:
                    assignment['method_delivery'] = None
        elif slot == 'data':
            if action == 'run_join' or with_catalogue:
                encoded = messages[0]['content'].split('严格按 JSON Schema 只返回一个 JSON 对象：', 1)[1]
                schema, _ = json.JSONDecoder().raw_decode(encoded)
                validator = Draft202012Validator(schema)
                assert validator.is_valid({'tool_request': {'op': 'prototype_capabilities'}})
                assert validator.is_valid({'tool_request': {'op': 'discover'}}) == with_catalogue
                assert not validator.is_valid({'tool_request': {'op': 'preview_recipe'}})
            if action == 'run_window':
                assert '经受控原型工具试跑、修订或请同事复查' in json.dumps(body, ensure_ascii=False)
                assert 'This task has no assigned intraday catalogue' in messages[0]['content']
                assert '{op:discover' not in messages[0]['content']
            if action == 'wait_window' and calls.count('data') == 2:
                assert 'prototype_capability' in json.dumps(body)
                raw = dict(tool_request=dict(op='prototype_run', prototype=window_sample()))
                return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
            raw = dict(tool_request=dict(op='prototype_capabilities'))
        elif slot == 'tool_data':
            receipt = json.loads(messages[-1]['content'])
            value = receipt['local_tool_receipt']
            assert str(root) not in json.dumps(messages)
            if action == 'run_window':
                assert receipt['evidence_kind'] == ('synthetic_prototype' if discoveries else 'capability_diagnostic')
                assert 'only availability_evidence supports observed' in messages[0]['content']
            if not discoveries:
                discoveries.append(receipt)
                assert value['operators']
                if action == 'wait_window':
                    assert not any(op['operation'] == 'group_trailing_window' for op in value['operators'])
                    assert 'TaskPrototypeWait' in messages[0]['content']
                    ref = receipt['source_ref']
                    raw = dict(task_progress=dict(summary='已核对样例能力目录。', evidence_refs=[ref],
                        unresolved='样例需要分组历史窗口。', next_action='wait', approach='待可用后验证分组边界。',
                        decision_use='按实际差异决定是否修订样例。', wait_for=dict(kind='prototype_capability',
                            catalogue_ref=ref, operation='group_trailing_window', version='1')))
                    return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
                if action.startswith('run_'):
                    if action == 'run_window':
                        assert any(op['operation'] == 'group_trailing_window' for op in value['operators'])
                        spec = window_sample()
                    elif action == 'run_join':
                        join, = [op for op in value['operators'] if op['operation'] == 'keyed_join']
                        assert join['input_count'] == 2
                        spec = join_sample()
                        spec['expectation']['table']['rows'][1]['reference_volume'] = 0
                    else:
                        spec = sample()
                        spec['expectation']['table']['rows'][0]['difference'] = 9.0
                    raw = dict(tool_request=dict(op='prototype_run', prototype=spec))
                    if action == 'run_join' or with_catalogue:
                        encoded = messages[0]['content'].split('严格按 JSON Schema 只返回一个 JSON 对象：', 1)[1]
                        schema, _ = json.JSONDecoder().raw_decode(encoded)
                        validator = Draft202012Validator(schema)
                        assert validator.is_valid(raw)
                        assert not validator.is_valid({'tool_request': {'op': 'prototype_run'}})
                    return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
            else:
                results.append(receipt)
            raw = sample_reply('data', 'dataset')
            if results:
                raw['limits'][0].update(refs=[receipt['source_ref']], text='合成样例实际行为与本角色预期不同；不视为正式观测。')
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        else:
            assert slot == 'owner_work' and body['stage_origin']['stage'] == 'summary'
            raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'wait_material'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base + suffix, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            assert ('intraday_catalogue' in worker.review.context(root, project)[1]) == with_catalogue
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            deadline = monotonic() + 12
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'blocked', 'waiting', 'needs_reconciliation') and not (
                        action == 'run_sample_recover' and job.state == 'needs_reconciliation'):
                    break
                await asyncio.sleep(.025)
            if action == 'wait_window':
                assert job.state == 'waiting', (job.state, job.reason, calls)
                with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                    before = dispatch.status(db, version)
                waiting, = [task for task in before['tasks'].values() if task['role'] == 'data']
                assert waiting['state'] == 'waiting_input' and waiting['progress_binding']
                assert calls.count('custodian') == 1
                monkeypatch.setitem(prototype._OPERATORS, 'an_unrelated_operator', window)
                await asyncio.sleep(.5)
                assert worker.jobs(root, project)[0].state == 'waiting' and calls.count('data') == 1
                monkeypatch.delitem(prototype._OPERATORS, 'an_unrelated_operator')
                monkeypatch.setitem(prototype._OPERATORS, 'group_trailing_window', window)
                deadline = monotonic() + 12
                while monotonic() < deadline:
                    job, = worker.jobs(root, project)
                    if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                        break
                    await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
            selected = [task for task in state['tasks'].values() if task['role'] == 'data']
            assert len(selected) == 1, (job.state, job.reason, calls)
            data, = selected
            independent, = [task for task in state['tasks'].values() if task['role'] == 'custodian']
            assert independent['state'] == 'returned' and calls.count('custodian') == 1
            assert data['state'] == 'returned', (job.state, job.reason, calls, data['state'])
            assert len(discoveries) == 1 and job.state == 'completed'
            assert discoveries[0]['local_tool_receipt']['sample_scope'] == 'synthetic_only'
            assert discoveries[0]['local_tool_receipt']['formal_execution_authorized'] is False
            tool_count = 2 if action.startswith('run_') or action == 'wait_window' else 1
            assert len(results) == tool_count - 1
            if results:
                value = results[0]['local_tool_receipt']
                assert value['status'] == 'mismatched', value
                assert value['sample_scope'] == 'synthetic_only' and value['formal_execution_authorized'] is False
                if action in ('run_window', 'wait_window'):
                    assert [row['baseline'] for row in value['actual_output']['rows']] == [10.0, None, None, 70.0]
                    assert value['differences'][0]['expected'] == 99
                elif action == 'run_join':
                    assert [row['reference_volume'] for row in value['actual_output']['rows']] == [8, None, 8]
                    assert value['differences'][0]['column'] == 'reference_volume'
                else:
                    assert value['actual_output']['rows'][0]['difference'] == 2.0
                    assert value['differences'][0]['expected'] == 9.0
                assert results[0]['source_ref'].startswith('prototype:')
                assert value['usage']['worker_pid']
                panel = (await request('GET')).json()
                public, = [item for item in panel['tasks'] if item['role'] == 'data']
                published, = public['prototypes']
                assert published['source_ref'] == results[0]['source_ref']
                assert published['prototype_hash'] == value['prototype_hash']
                assert published['purpose'] == value['prototype']['purpose']
                assert published['actual'] == value['actual_output']
                assert published['expected'] == value['prototype']['expectation']['table']
                assert published['actual'] != published['expected']
                if action == 'run_sample_recover':
                    assert interrupted.is_set()
                    assert len(list((root / 'prototype-attempts').glob('*/attempt.json'))) == 1
            data_calls = 2 if action == 'wait_window' else 1
            if action == 'wait_window':
                assert data['task_id'] == waiting['task_id'] and data['progress_binding'] == waiting['progress_binding']
                with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                    assert sum(row['event']['op'] == 'wake' for row in dispatch._history(db, version)) == 1
            assert Counter(calls) == Counter(owner_work=2, data=data_calls, tool_data=tool_count, custodian=1)
            with env.ws.connection() as db:
                receipts = list(db.execute('SELECT request_key,result FROM model_receipts'))
            assert len(receipts) == len({row[0] for row in receipts}) == 3 + data_calls + tool_count
            assert all(json.loads(row[1])['status'] == 'returned' for row in receipts)
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            assert not project_closure.status(root, project)['closed']
            before = list(calls)
            assert (await request('GET')).status_code == 200
            assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.5)
            assert calls == before

    asyncio.run(run())
