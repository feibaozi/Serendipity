"""A real late helper work wakes the same summary owner after no_progress.

The delay and replies are fixed engineering fixtures, not autonomous research.
"""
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
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_late_actual_helper_work_returns_no_progress_to_the_same_summary_owner(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技同窗比较：负责人核实际目录证据与独立复查意见，再提交当前汇总。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='d'*64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    helper_entered, release_helper = Event(), Event()
    calls, packets, identity = [], [], {}
    continuation = dict(summary='已核目录，继续等待独立意见并检查当前汇总条件。', evidence_refs=['dataset'],
        unresolved='尚缺独立解释边界的回复。', next_action='continue', approach='接回观察职责的实际意见后重核。',
        decision_use='据此判断当前最低交付和材料缺项。', wait_for=None)
    ask = dict(role='observer', question='目录是否足以证明同窗比较已完成？',
        decision_use='用独立回复核当前汇总的依据及计算前缺项。', refs=['dataset'], continuation=continuation)
    waiting_progress = dict(continuation, summary='已登记独立协助，核对当前主任务提交范围。',
        approach='核实原交件对应的任务标识与证据范围。', decision_use='避免把未完成的独立核查计入已交成果。')
    peer_reply = dict(status='supported', finding='目录不能证明已执行研究，应保留计算前缺项。', refs=['dataset'])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'owner_work' and body['stage_origin']['stage'] == 'lead':
            raw = dict(business_decision=dict(initial_answer='先核实际登记材料及解释边界。', minimum_delivery='登记依据与未验证的部分。',
                assignments=[dict(task_ref='scope', role='data', goal='核目录能支持的口径与缺项。',
                    completion_criteria='说明实际依据及无法证实的结论。', refs=sorted(body['materials']), depends_on=[])]))
        elif slot == 'data':
            raw = sample_reply('data', 'dataset')
        elif slot == 'observer':
            task = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert task['parent_origin']['owner_work_id'] == identity['owner']
            identity['helper'] = task['task_id']
            helper_entered.set()
            assert release_helper.wait(60), 'Late helper was not released after durable no_progress'
            raw = deepcopy(peer_reply)
        else:
            assert slot == 'owner_work' and body['stage_origin']['stage'] == 'summary'
            packets.append(deepcopy(body))
            if len(packets) == 1:
                identity.update(owner=body['owner_work_id'], origin=deepcopy(body['stage_origin']), activation=deepcopy(body['activation']))
                raw = dict(ask_role=deepcopy(ask))
            elif len(packets) == 2:
                assert helper_entered.wait(25), 'The helper did not reach its actual send'
                raw = dict(task_progress=deepcopy(waiting_progress))
            elif len(packets) in (3, 4):
                assert helper_entered.wait(25), 'The helper did not reach its actual send'
                assert not release_helper.is_set() and body['work_resume_context'] is None
                if len(packets) == 4:
                    assert body['repair_context']['safe_errors']['issues']
                # A legal Summary is premature while its real helper is still in flight.
                raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'wait_material'))
            else:
                assert len(packets) == 5 and release_helper.is_set()
                assert body['owner_work_id'] == identity['owner'] and body['stage_origin'] == identity['origin']
                assert body['activation'] == identity['activation'] and body['parent_step_binding'] == identity['np_result']
                context = body['work_resume_context']
                assert context['from']['step_binding'] == identity['np_step']
                assert context['from']['result_binding'] == identity['np_result'] and context['from']['status'] == 'no_progress'
                fact, = context['works']
                with closing(sqlite3.connect(worker.review.context(root, project)[3].as_uri()+'?mode=ro', uri=True)) as db:
                    from app.research_lab.team_peer_update_review import work_record
                    actual = work_record(db, body['version'], identity['helper'], fact['work_id'])
                    identity.update(helper_work=actual['work']['id'], completion=actual['completion']['binding'])
                assert fact['task_id'] == identity['helper'] and fact['work_id'] == identity['helper_work']
                assert fact['completion_binding'] == identity['completion']
                use, = context['purpose']['work_uses']
                assert use['kind'] == 'assistance' and use['decision_use'] == ask['decision_use']
                assert use['parent_origin']['owner_work_id'] == identity['owner']
                assert context['purpose']['minimum_delivery'] == body['minimum_delivery']
                message, = body['peer_messages']
                assert message['message']['reply'] == peer_reply
                assert json.loads(body['materials']['peer:'+message['request_id']]) == peer_reply
                raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'wait_material'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base+suffix, **kwargs)

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3].as_uri()+'?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            records = owner.records(db, version)
            current, = [record for record in records if record['stage_origin']['stage'] == 'summary']
            return dispatch.status(db, version), summary._saved(db, version), current

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            payload = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=payload)).status_code == 202
            try:
                assert await asyncio.to_thread(helper_entered.wait, 30), calls
                deadline = monotonic()+30
                while monotonic() < deadline:
                    state, saved, current = snapshot(version)
                    if current['state'] == 'no_progress':
                        break
                    await asyncio.sleep(.1)
                assert current['state'] == 'no_progress' and saved is None, (current['state'], calls)
                assert [step['status'] for step in current['steps']] == ['accepted','accepted','rejected','no_progress']
                np_step = deepcopy(current['steps'][-1])
                identity.update(np_step=np_step['packet']['binding'], np_result=np_step['result_binding'])
                with closing(sqlite3.connect(worker.review.context(root, project)[3].as_uri()+'?mode=ro', uri=True)) as db:
                    assert owner.pending(db, version, project) == [] and db.total_changes == 0
                stable = list(calls)
                await asyncio.sleep(.3)
                assert calls == stable
                # The final supplier checks the exact committed work, never a guessed ID.
                release_helper.set()
                deadline = monotonic()+50
                while monotonic() < deadline:
                    state, saved, current = snapshot(version)
                    job, = worker.jobs(root, project)
                    if job.state in ('completed','blocked','needs_reconciliation'):
                        break
                    await asyncio.sleep(.1)
                assert job.state == 'completed', (job.state, job.reason, calls)
                assert saved is not None and current['state'] == 'completed' and len(current['steps']) == 5
                assert current['steps'][3] == np_step and current['steps'][-1]['status'] == 'accepted'
                assert current['application'] == dict(kind='business_decision', binding=saved['binding'])
                transport.verify_summary_completion(root, project, version, job.chain_id, saved['binding'])
                stable = list(calls)
                for _ in range(2):
                    assert (await request('GET')).json()['summary']['next_step'] == 'wait_material'
                    assert (await request('POST', '/jobs', json=payload)).json()['job_id'] == job.job_id
                await asyncio.sleep(.6)
                assert calls == stable and Counter(calls) == Counter(owner_work=6, data=1, observer=1)
                with env.ws.connection(readonly=True) as db:
                    receipts = [(ticket,json.loads(result)['status']) for ticket,result in db.execute('SELECT request_key,result FROM model_receipts')]
                    assert len(receipts) == len({ticket for ticket,_ in receipts}) == 8
                    assert all(status == 'returned' for _,status in receipts)
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                assert not project_closure.status(root, project)['closed']
                assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
                print('SUMMARY_OWNER_NEW_WORK_RESUME '+json.dumps(dict(project=project, version=version,
                    owner=current['owner_work_id'], np_result=identity['np_result'], helper_work=identity['helper_work'],
                    summary=saved['binding'], calls=calls, receipts=receipts, real_model_calls=0, formal_compute=0)))
            finally:
                release_helper.set()

    asyncio.run(run())
