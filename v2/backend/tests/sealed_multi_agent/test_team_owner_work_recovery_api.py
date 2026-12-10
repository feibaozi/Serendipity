"""Same-process fixed transport interruptions at each new owner-work output step."""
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
from app.research_lab import project_closure, team_coordination as coordination, team_dispatch as dispatch
from app.research_lab import team_rejection as rejection
from app.research_lab import team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('output_kind', ['task_progress', 'ask_role', 'business_decision'])
@pytest.mark.parametrize('fault', ['paid_before_intake', 'unknown'])
def test_owner_step_original_receipt_recovery_is_single_application(env, monkeypatch, output_kind, fault):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核目录解释与方法边界，并独立保留材料意见。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='c' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    method_entered, release_method = Event(), Event()
    calls, identities, owner_inputs, repair_inputs, future_owner_inputs, summaries = [], {}, [], [], [], []
    bad_owner = dict(action='stop_affected', reason='LOCAL_BAD_OWNER_STAGE_RAW', dependencies=[],
                     task_order=[], stopped_task_ids=['LOCAL_UNREGISTERED_OWNER_TARGET'])
    hold = dict(hold=True, reason='相关方法任务仍在途，需先核它实际交付的边界，再决定本案依赖。',
                reopen_when='本案 related_task_ids 中的方法任务实际提交阶段成果。')
    progress = dict(summary='已接回本案方法任务实际阶段成果，继续核对依赖与解释边界。',evidence_refs=['dataset'],
        unresolved='仍须区分目录口径与实际覆盖，才能决定本案解释安排。',next_action='continue',
        approach='先记录方法任务真实交付，再向观察职责复查证据边界。',
        decision_use='决定当前解释是否等待方法成果以及仍需保留哪些限制。',wait_for=None)
    helper_reply = dict(status='supported',finding='目录口径与方法边界意见不能证明实际覆盖；解释须保留此限制。',refs=['dataset'])
    owner_ask = dict(role='observer',question='目录和方法阶段意见能证明实际覆盖吗？',
        decision_use='决定本案解释的证据边界与缺口表述。',refs=['dataset'],continuation=None)
    owner_decision = {}
    parked, interrupted = Event(), Event()
    readbacks = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'lead' and calls.count(slot) == 1:
            raw = dict(initial_answer='目录解释、方法边界与材料留存独立启动。', minimum_delivery='有据解释、方法适用范围及未决项。',
                assignments=[dict(task_ref=role, role=role, goal='核已审目录的' + role + '边界。',
                    completion_criteria='保留实际依据、限制和未决项。', refs=['dataset'], depends_on=[])
                    for role in ('data', 'method', 'custodian')])
        elif slot == 'data' and calls.count(slot) == 1:
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            target, = [task for task in current['team_tasks'] if task['role'] == 'method']
            identities.update(requester=current['task_id'], target=target['task_id'])
            raw = dict(coordination_request=dict(kind='dependency', requirement='解释目录之前需要已派方法任务的适用边界。',
                impact='只影响当前解释采用何种依据，独立材料留存继续。', related_task_ids=[target['task_id']], refs=['dataset']))
        elif slot=='data':
            assert calls.count(slot)==2
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            decision, = current['coordination_decisions']
            assert decision['owner_work_id']==identities['owner_work'] and decision['reason_visibility']=='outside_task_scope'
            assert 'reason' not in decision and helper_reply['finding'] not in json.dumps(body,ensure_ascii=False)
            assert current['pending_team_replies'][identities['target']]['work_id']
            raw = sample_reply('data','dataset')
            raw['limits'][0]['text']='已接实际方法阶段成果；目录与方法意见仍不能替代实际覆盖证据。'
        elif slot == 'method':
            method_entered.set()
            assert release_method.wait(60), 'The already sent method task was not released'
            raw = sample_reply('method', 'dataset')
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif slot == 'coordination' and calls.count(slot) == 1:
            assert method_entered.wait(10) and not release_method.is_set()
            assert body['request']['related_task_ids'] == [identities['target']]
            owner_inputs.append(deepcopy(body))
            raw = deepcopy(bad_owner)
        elif slot == 'repair_coordination' and calls.count(slot) == 1:
            assert body['stage'] == 'coordination' and body['evidence']['case_id'] == owner_inputs[0]['case_id']
            assert body['evidence']['request']['related_task_ids'] == [identities['target']]
            assert 'LOCAL_BAD_OWNER_STAGE_RAW' not in json.dumps(messages)
            assert 'LOCAL_UNREGISTERED_OWNER_TARGET' not in json.dumps(messages)
            assert not release_method.is_set()
            repair_inputs.append(deepcopy(body))
            raw = deepcopy(hold)
        elif slot=='owner_work':
            assert 'LOCAL_BAD_OWNER_STAGE_RAW' not in json.dumps(messages)
            assert 'LOCAL_UNREGISTERED_OWNER_TARGET' not in json.dumps(messages)
            assert body['stage_origin']['case_id']==owner_inputs[0]['case_id']
            assert body['stage_origin']['request_binding']==owner_inputs[0]['origin_request_binding']
            assert any(item['task_id']==identities['target'] and item['returned'] for item in body['current_business_request']['tasks'])
            future_owner_inputs.append(deepcopy(body))
            identities['owner_work']=body['owner_work_id']
            if len(future_owner_inputs)==1:
                assert body['parent_step_binding'] is None and not body['prior_progress'] and not body['peer_messages']
                assert body['terminal_context']['status']=='hold'
                assert body['terminal_context']['hold_opinion']==dict(reason=hold['reason'],reopen_when=hold['reopen_when'])
                assert dict(path=['stopped_task_ids',0],rule='task_identity') in body['terminal_context']['safe_errors']['issues']
                assert body['prior_requests']==[]
                raw = dict(task_progress=deepcopy(progress))
            elif len(future_owner_inputs)==2:
                assert body['prior_progress']==[progress] and body['parent_step_binding']
                assert body['prior_requests']==[]
                raw = dict(ask_role=deepcopy(owner_ask))
                identities['owner_ask_step']=body['binding']
            else:
                assert len(future_owner_inputs)==3 and body['prior_progress']==[progress]
                message, = body['peer_messages']
                assert message['message']['reply']==helper_reply and message['message']['task_id']==identities['helper']
                assert message['owner_step_binding']==identities['owner_ask_step']
                assert body['prior_requests']==[dict(step_binding=identities['owner_ask_step'],ask_role=owner_ask)]
                assert 'peer:'+identities['request_id'] in body['materials']
                raw = dict(business_decision=dict(action='revise_dependencies',
                    reason='负责人结合观察回信确认：解释接实际方法阶段成果，并保留目录不能证明实际覆盖的限制。',
                    dependencies=[dict(task_id=identities['requester'],depends_on=[identities['target']])],
                    task_order=[],stopped_task_ids=[]))
                owner_decision.update(deepcopy(raw['business_decision']))
        elif slot=='observer':
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert current['kind']=='assistance' and current['parent_task_id'] is None
            assert current['parent_origin']==dict(kind='owner_stage',owner_work_id=identities['owner_work'],
                step_binding=identities['owner_ask_step'],stage_origin=future_owner_inputs[1]['stage_origin'])
            identities.update(helper=current['task_id'],request_id=current['request_id'])
            raw = deepcopy(helper_reply)
        elif slot=='summary':
            summaries.append(deepcopy(body['evidence']))
            assert len(body['evidence']['items'])==3 and len(body['evidence']['peer_assistance'])==1
            continuation, = body['evidence']['coordination_decisions']
            assert continuation['effective_origin']=='owner_continuation'
            assert continuation['owner_receipt']['producer']['slot']=='owner_work'
            assert continuation['decision']==owner_decision and continuation['input_scope_fingerprint']
            assert continuation['input_scope']['materials']['peer:'+identities['request_id']]
            raw = answer(body['evidence'],'wait_material')
        else:
            raise AssertionError('Unexpected slot in the durable owner-stage integration: '+slot)
        if slot=='owner_work' and set(raw)=={output_kind} and fault=='unknown':
            raise OSError('Fixed unknown original owner step: '+output_kind)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    original_owner = transport._Provider.owner_work
    def after_paid(provider,packet,ticket):
        raw = original_owner(provider,packet,ticket)
        if provider.project==project and set(raw)=={output_kind} and fault=='paid_before_intake' and not interrupted.is_set():
            interrupted.set()
            raise worker.review.RoleReceiptPending('Fixed returned owner-work step before intake: '+output_kind)
        return raw
    monkeypatch.setattr(transport._Provider,'owner_work',after_paid)
    original_known = transport._Provider.known_owner_work
    def read_original(provider,packet,ticket):
        raw = original_known(provider,packet,ticket)
        if provider.project==project and provider.route is None:
            readbacks.append((packet['binding'],ticket,raw is not None))
        return raw
    monkeypatch.setattr(transport._Provider,'known_owner_work',read_original)
    original_mark = worker._mark
    def track_park(work_root,row,state,*args,**kwargs):
        result = original_mark(work_root,row,state,*args,**kwargs)
        if row['project_id']==project and state=='needs_reconciliation':
            parked.set()
        return result
    monkeypatch.setattr(worker,'_mark',track_park)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base + suffix, **kwargs)

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            state = dispatch.status(db, version)
            notebook = dispatch.ws.view(db, state['notebook'])
            if not state['coordinations']:
                return state, notebook, None, None
            case_id, = state['coordinations']
            record = coordination.replay(db, version, case_id)
            family = rejection.replay(db, version, 'coordination', record['claim']['binding']) if record and record['claim'] else None
            return state, notebook, record, family

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            try:
                assert await asyncio.to_thread(method_entered.wait, 12), calls
                deadline = monotonic() + 25
                held = None
                while monotonic() < deadline:
                    state, notebook, record, family = snapshot(version)
                    independent = next((task for task in state['tasks'].values() if task['role'] == 'custodian'), None)
                    if family and family['status'] == 'hold' and independent and independent['state'] == 'returned':
                        held = deepcopy(record)
                        held_family = deepcopy(family)
                        independent_id = independent['work_id']
                        independent_before = deepcopy(notebook['work'][independent_id])
                        break
                    await asyncio.sleep(.05)
                assert held is not None, (calls, record, family)
                assert held['status'] == 'rejected' and held['raw'] == bad_owner
                assert held_family['result']['raw'] == hold and held['repair_binding'] is None
                assert state['tasks'][identities['target']]['state'] == 'dispatched'
                assert state['tasks'][identities['target']]['role'] == 'method'
                assert len(repair_inputs) == 1 and not future_owner_inputs
                stable = list(calls)
                queued_id, = [job.job_id for job in worker.jobs(root, project)]
                for _ in range(2):
                    assert (await request('GET')).status_code == 200
                    assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == queued_id
                await asyncio.sleep(.8)
                assert calls == stable, 'Unchanged held coordination must not reask its owner'
                release_method.set()
                deadline = monotonic() + 18
                while monotonic() < deadline:
                    state, notebook, record, family = snapshot(version)
                    target = state['tasks'][identities['target']]
                    if target['state'] == 'returned':
                        break
                    await asyncio.sleep(.05)
                assert target['state'] == 'returned' and target['work_id'], (calls, state)
                method_work = deepcopy(notebook['work'][target['work_id']])
                assert await asyncio.to_thread(parked.wait,45),dict(calls=Counter(calls),output_kind=output_kind,fault=fault)
                # Only actual durable owner/dispatch progress renews the observation window.
                deadline = monotonic()+50
                observed = None
                while monotonic()<deadline:
                    job, = worker.jobs(root,project)
                    with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                        dispatch_head = db.execute('SELECT binding FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                            (seal(dispatch._subject(version)),)).fetchone()
                        owner_head = db.execute('SELECT binding FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                            (seal(owner._subject(version,identities['owner_work'])),)).fetchone()
                    marker = (dispatch_head,owner_head,job.state,job.stage)
                    if marker!=observed:
                        observed=marker
                        deadline=monotonic()+50
                    if fault=='unknown' and job.state=='needs_reconciliation' or fault=='paid_before_intake' and job.state in ('completed','blocked'):
                        break
                    await asyncio.sleep(.15)
                state,notebook,record,family = snapshot(version)
                job, = worker.jobs(root,project)
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    owner_records = owner.records(db,version)
                    rows = dispatch._history(db,version)
                    application_rows = [row for row in rows if row['event']['op']=='coordination_continuation_decision']
                    case_rows = [row for row in coordination.specialist_rounds.history(db,coordination._subject(version,record['case_id']))
                                 if row['event']['op']=='continuation_applied']
                    from app.research_lab import team_consultation as peer
                    requests = []
                    for text, in db.execute('SELECT body FROM specialist_rounds WHERE seq=1 ORDER BY rowid'):
                        body=json.loads(text)
                        if body['decision']['subject'][:2]==['team_peer_request_v1',version]:
                            requests.append(peer.view(db,version,body['decision']['subject'][2]))
                assert record['claim']==held['claim'] and record['raw']==bad_owner and family==held_family
                assert record['repair_binding'] is None
                assert notebook['work'][independent_id]==independent_before
                assert notebook['work'][target['work_id']]==method_work
                assert len([task for task in state['tasks'].values() if task['kind']=='primary'])==3
                assert identities['owner_work'] not in state['tasks']
                owner_record, = owner_records
                steps = owner_record['steps']
                kinds = ['task_progress','ask_role','business_decision']
                target_index = kinds.index(output_kind)
                target_step = steps[target_index]
                assert {key:value for key,value in target_step['packet'].items() if key not in ('instruction','schema')}==future_owner_inputs[target_index]
                assert len({item['packet']['binding'] for item in steps})==len(steps)
                assert len({item['ticket'] for item in steps})==len(steps)
                assert all(calls.count(slot)==1 for slot in ('lead','method','custodian','coordination','repair_coordination'))
                assert len(owner_inputs)==len(repair_inputs)==1
                if fault=='paid_before_intake':
                    assert interrupted.is_set() and job.state=='completed',dict(job=job.state,reason=job.reason,calls=Counter(calls),owner=owner_record)
                    assert len(steps)==len(future_owner_inputs)==3 and calls.count('owner_work')==3
                    assert (target_step['packet']['binding'],target_step['ticket'],True) in readbacks
                    assert [item['receipt']['output_kind'] for item in steps]==kinds
                    assert all(item['status']=='accepted' and item['receipt']['application'] for item in steps)
                    assert [item['receipt']['application']['kind'] for item in steps]==kinds
                    assert len(requests)==1 and requests[0]['parent_origin']['step_binding']==steps[1]['packet']['binding']
                    assert requests[0]['answer']['reply']==helper_reply
                    assert len([item for item in requests[0]['messages'] if item['op']=='answer'])==1
                    assert calls.count('observer')==1 and state['tasks'][identities['helper']]['state']=='returned'
                    assert len(application_rows)==len(case_rows)==1
                    assert application_rows[0]['binding']==steps[2]['receipt']['application']['binding']
                    assert record['effective_origin']=='owner_continuation' and record['decision']==owner_decision
                    assert record['effective_producer']==steps[2]['receipt']['producer']
                    assert record['continuation_binding']==steps[2]['receipt']['result_binding']
                    assert state['tasks'][identities['requester']]['state']=='returned'
                    assert len(summaries)==1 and calls.count('data')==2
                else:
                    assert job.state=='needs_reconciliation' and owner_record['state']=='claimed'
                    assert len(steps)==len(future_owner_inputs)==target_index+1 and calls.count('owner_work')==target_index+1
                    assert target_step['status']=='claimed' and target_step['raw'] is None and target_step['receipt'] is None
                    assert owner_record['claim']==target_step['packet'] and owner_record['ticket']==target_step['ticket']
                    assert [item['receipt']['output_kind'] for item in steps[:-1]]==kinds[:target_index]
                    assert all(item['receipt']['application'] for item in steps[:-1])
                    assert not application_rows and not case_rows and record['continuation_binding'] is None
                    assert record['effective_origin'] is None and record['status']=='rejected'
                    assert not summaries and calls.count('data')==1
                    assert state['tasks'][identities['requester']]['state']=='awaiting_coordination'
                    if output_kind=='business_decision':
                        assert len(requests)==1 and requests[0]['answer']['reply']==helper_reply
                        assert state['tasks'][identities['helper']]['state']=='returned' and calls.count('observer')==1
                    else:
                        assert not requests and 'helper' not in identities and calls.count('observer')==0
                stable = list(calls)
                for _ in range(2):
                    assert (await request('GET')).status_code==200
                    assert (await request('POST','/jobs',json=submit)).json()['job_id']==job.job_id
                await asyncio.sleep(.8)
                assert calls==stable
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    again, = owner.records(db,version)
                    assert again==owner_record
                with env.ws.connection(readonly=True) as ledger:
                    receipts = [dict(ticket=ticket,result=json.loads(result),purpose=json.loads(grant)['purpose'])
                        for ticket,result,grant in ledger.execute('SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                assert len(receipts)==len({item['ticket'] for item in receipts})==len(calls)
                assert sum(item['result']['status']=='unknown' for item in receipts)==int(fault=='unknown')
                target_receipt, = [item for item in receipts if item['ticket']==target_step['ticket']]
                assert target_receipt['result']['status']==('unknown' if fault=='unknown' else 'returned')
                assert len(receipts)==(12 if fault=='paid_before_intake' else (7,8,10)[target_index])
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                print('OWNER_WORK_RECOVERY_EVIDENCE '+json.dumps(dict(project=project,version=version,
                    output_kind=output_kind,fault=fault,same_process_engineering=True,job=job.state,reason=job.reason,
                    calls=dict(Counter(calls)),original_claim=held['claim']['binding'],repair_hold_result=held_family['result']['binding'],
                    owner_work=identities['owner_work'],target_step=target_step['packet']['binding'],target_ticket=target_step['ticket'],
                    steps=len(steps),applications=[step['receipt']['application'] if step['receipt'] else None for step in steps],
                    helper_registrations=len(requests),business_applications=len(application_rows),case_applications=len(case_rows),
                    method_work=target['work_id'],method_work_hash=seal(method_work),independent_work=independent_id,
                    helper_work=state['tasks'][identities['helper']]['work_id'] if 'helper' in identities else None,
                    readbacks=readbacks,summary_publications=len(summaries),
                    receipts=[dict(ticket=item['ticket'][:12],purpose=item['purpose'],status=item['result']['status']) for item in receipts]),ensure_ascii=False))
            finally:
                release_method.set()

    asyncio.run(run())
