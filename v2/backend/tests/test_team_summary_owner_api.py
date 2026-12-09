"""Normal summary collaboration through the lifespan; only the supplier is fixed."""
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

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_dispatch as dispatch, team_dispatch_summary as summary, team_owner_work as owner
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS


def test_summary_owner_progress_helper_and_current_summary_share_the_normal_scheduler(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技同窗比较：核目录及缺项，负责人审阅后再决定是否具备计划条件。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='c' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    progress_seen, release_ask, helper_seen, release_final = Event(), Event(), Event(), Event()
    calls, packets, identities = [], [], {}
    progress = dict(summary='已核专员的实际目录回件，尚须独立检查解释边界。', evidence_refs=['dataset'],
        unresolved='目录字段不足以直接证明同窗比较已执行。', next_action='continue',
        approach='请观察职责检查材料与结论是否一致。', decision_use='据此汇总可交付部分及未决项。', wait_for=None)
    ask = dict(role='observer', question='已交目录回件能否证明同窗比较已完成？应保留什么限制？',
        decision_use='用于当前汇总的实际依据和最低交付检查。', refs=['dataset'], continuation=None)
    peer_reply = dict(status='supported', finding='目录只提供设计线索；尚无同窗研究观测，不应表示研究已完成。', refs=['dataset'])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'owner_work' and body['stage_origin']['stage'] == 'lead':
            raw = dict(business_decision=dict(initial_answer='先核目录的证据边界。', minimum_delivery='目录依据及计算前的未决项。',
                assignments=[dict(task_ref='scope', role='data', goal='核目录支持的口径及缺项。',
                completion_criteria='提供出处及无法验证的部分。', refs=sorted(body['materials']), depends_on=[])]))
        elif slot == 'data':
            raw = sample_reply('data', 'dataset')
        elif slot == 'owner_work':
            assert body['stage_origin']['stage'] == 'summary' and 'case_id' not in body['stage_origin']
            assert body['terminal_context'] is None
            packets.append(deepcopy(body))
            evidence = body['current_business_request']['evidence']
            assert any(item['role'] == 'data' and item['state'] == 'returned' for item in evidence['items'])
            if len(packets) == 1:
                identities.update(owner=body['owner_work_id'], origin=deepcopy(body['stage_origin']), activation=deepcopy(body['activation']))
                assert body['prior_progress'] == [] and body['peer_messages'] == []
                assert '仅暂停依赖用户答复的工作' in messages[0]['content']
                assert '先用 ask_role' in messages[0]['content']
                raw = dict(task_progress=deepcopy(progress))
            elif len(packets) == 2:
                assert body['owner_work_id'] == identities['owner'] and body['prior_progress'] == [progress]
                identities['ask_step'] = body['binding']
                progress_seen.set()
                assert release_ask.wait(60), 'Summary progress observation never released the actual Ask reply'
                raw = dict(ask_role=deepcopy(ask))
            else:
                assert len(packets) == 3 and body['owner_work_id'] == identities['owner']
                assert body['stage_origin'] == identities['origin'] and body['activation'] == identities['activation']
                assert body['prior_requests'] == [dict(step_binding=identities['ask_step'], ask_role=ask)]
                message, = body['peer_messages']
                assert message['message']['reply'] == peer_reply
                assert json.loads(body['materials']['peer:' + message['request_id']]) == peer_reply
                assert evidence['binding'] != packets[0]['current_business_request']['evidence']['binding']
                assert len(evidence['items']) == 1 and len(evidence['peer_assistance']) == 1
                helper_seen.set()
                assert release_final.wait(60), 'Summary helper observation never released the actual business reply'
                raw = dict(business_decision=answer(evidence, 'wait_material'))
        elif slot == 'observer':
            task = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert task['kind'] == 'assistance' and task['parent_task_id'] is None
            assert task['parent_origin'] == dict(kind='owner_stage', owner_work_id=identities['owner'],
                step_binding=identities['ask_step'], stage_origin=identities['origin'])
            raw = deepcopy(peer_reply)
        else:
            raise AssertionError('Unexpected transport instead of summary owner: ' + slot)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base + suffix, **kwargs)

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3].as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            return dispatch.status(db, version), summary._saved(db, version), owner.records(db, version)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            payload = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=payload)).status_code == 202
            try:
                assert await asyncio.to_thread(progress_seen.wait, 30), calls
                state, saved, records = snapshot(version)
                assert saved is None and state['phase'] == 'primary_assigned'
                current, = [record for record in records if record['stage_origin']['stage'] == 'summary']
                assert current['steps'][0]['receipt']['value'] == progress
                assert len(state['tasks']) == 1 and not (await request('GET')).json()['can_prepare_plan']
                release_ask.set()
                assert await asyncio.to_thread(helper_seen.wait, 35), calls
                state, saved, records = snapshot(version)
                assert saved is None
                helper, = [task for task in state['tasks'].values() if task['kind'] == 'assistance']
                assert helper['state'] == 'returned'
                release_final.set()
                deadline = monotonic() + 45
                while monotonic() < deadline:
                    job, = worker.jobs(root, project)
                    if job.state in ('completed', 'blocked', 'needs_reconciliation', 'waiting'):
                        break
                    await asyncio.sleep(.1)
                assert job.state == 'completed', (job.state, job.reason, calls)
                state, saved, records = snapshot(version)
                current, = [record for record in records if record['stage_origin']['stage'] == 'summary']
                assert current['state'] == 'completed' and len(current['steps']) == 3
                assert all(step['status'] == 'accepted' and step['receipt']['application'] for step in current['steps'])
                assert current['application'] == dict(kind='business_decision', binding=saved['binding'])
                transport.verify_summary_completion(root, project, version, job.chain_id, saved['binding'])
                with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                    for step in current['steps']:
                        assert owner.require_step(db, version, step['packet'], current=False) == step['packet']
                with env.ws.connection(readonly=True) as ledger:
                    receipts = [(ticket, json.loads(result)['status']) for ticket, result in ledger.execute('SELECT request_key,result FROM model_receipts')]
                    assert ledger.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                    assert ledger.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                assert len(receipts) == len({ticket for ticket, _ in receipts}) == 6
                assert all(status == 'returned' for _, status in receipts)
                assert Counter(calls) == Counter(owner_work=4, data=1, observer=1)
                stable = list(calls)
                for _ in range(2):
                    public = (await request('GET')).json()
                    assert public['summary']['next_step'] == 'wait_material' and not public['can_prepare_plan']
                    assert (await request('POST', '/jobs', json=payload)).json()['job_id'] == job.job_id
                await asyncio.sleep(.6)
                assert calls == stable and not project_closure.status(root, project)['closed']
                assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
                print('SUMMARY_OWNER_NORMAL ' + json.dumps(dict(project=project, version=version, owner=current['owner_work_id'],
                    summary=saved['binding'], receipts=receipts, calls=calls, real_model_calls=0, formal_compute=0)))
            finally:
                release_ask.set()
                release_final.set()

    asyncio.run(run())
