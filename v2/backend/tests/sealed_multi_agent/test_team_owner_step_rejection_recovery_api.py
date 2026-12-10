"""Same-process fixed recovery of the new owner correction ticket only."""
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
from app.research_lab import team_owner_work as owner, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('fault', ['paid_before_intake', 'unknown'])
def test_owner_correction_original_receipt_recovery_keeps_rejection_and_single_application(env,monkeypatch,fault):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：核目录与方法解释边界，独立保留材料意见。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='d'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    entered,release=Event(),Event()
    calls,identities,owner_inputs,summaries=[],{},[],[]
    initial_bad=dict(action='stop_affected',reason='LOCAL_BAD_COORDINATION_REASON',dependencies=[],
        task_order=[],stopped_task_ids=['LOCAL_BAD_COORDINATION_TASK'])
    hold=dict(hold=True,reason='相关方法仍在途，先等实际阶段依据再安排本case。',
        reopen_when='本case相关方法任务提交合法阶段成果。')
    bad_progress=dict(task_progress=dict(summary='LOCAL_BAD_OWNER_PROGRESS_RAW',evidence_refs=['dataset'],
        unresolved='需要核实际方法成果与目录口径的边界。',next_action='LOCAL_INVALID_OWNER_NEXT_ACTION',
        approach='先核具体材料，再决定是否应向同事求助。',decision_use='决定同题原case依赖及限制。',wait_for=None))
    good_progress=dict(summary='已接本case方法实际成果，先核目录口径和覆盖界限。',evidence_refs=['dataset'],
        unresolved='目录与方法意见仍不能证明实际覆盖，须决定怎样保留解释边界。',next_action='continue',
        approach='先记录已核限制，再点名同事复查证据边界。',decision_use='据此安排本case依赖及交付限制。',wait_for=None)
    expected_errors=dict(issues=[dict(path=['task_progress','next_action'],rule='schema_validation')])
    ask=dict(role='observer',question='目录和方法意见能否证明实际覆盖？',
        decision_use='决定本case解释的证据边界和未决项。',refs=['dataset'],continuation=None)
    peer_answer=dict(status='supported',finding='目录与方法意见只支持口径解释；实际覆盖仍应标未证。',refs=['dataset'])
    decision={}
    parked,interrupted=Event(),Event()
    readbacks=[]

    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='lead':
            raw=dict(initial_answer='目录、方法与留存独立取证。',minimum_delivery='有据的解释边界、方法限制及未决项。',
                assignments=[dict(task_ref=role,role=role,goal='核已审目录的'+role+'边界。',
                    completion_criteria='保留出处、限制和未知。',refs=['dataset'],depends_on=[])
                    for role in ('data','method','custodian')])
        elif slot=='data':
            current=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            if calls.count(slot)==1:
                related,=[task for task in current['team_tasks'] if task['role']=='method']
                identities.update(requester=current['task_id'],target=related['task_id'])
                raw=dict(coordination_request=dict(kind='dependency',requirement='解释前需核已派方法任务的适用边界。',
                    impact='只影响当前解释，材料留存可独立完成。',related_task_ids=[related['task_id']],refs=['dataset']))
            else:
                assert calls.count(slot)==2
                origin,=current['coordination_decisions']
                assert origin['owner_work_id']==identities['owner'] and origin['reason_visibility']=='outside_task_scope'
                assert 'reason' not in origin and peer_answer['finding'] not in json.dumps(body,ensure_ascii=False)
                assert current['pending_team_replies'][identities['target']]['work_id']
                raw=sample_reply('data','dataset')
        elif slot=='method':
            entered.set()
            assert release.wait(60),'Held method task was not released'
            raw=sample_reply('method','dataset')
        elif slot=='custodian':
            raw=sample_reply('custodian','dataset')
        elif slot=='coordination':
            assert calls.count(slot)==1 and entered.wait(10) and not release.is_set()
            identities['case']=body['case_id']
            raw=deepcopy(initial_bad)
        elif slot=='repair_coordination':
            assert calls.count(slot)==1 and not release.is_set()
            assert 'LOCAL_BAD_COORDINATION_' not in json.dumps(messages)
            raw=deepcopy(hold)
        elif slot=='owner_work':
            assert body['stage_origin']['case_id']==identities['case']
            assert body['terminal_context']['hold_opinion']==dict(reason=hold['reason'],reopen_when=hold['reopen_when'])
            assert 'LOCAL_BAD_COORDINATION_' not in json.dumps(messages)
            assert any(task['task_id']==identities['target'] and task['returned'] for task in body['current_business_request']['tasks'])
            owner_inputs.append(deepcopy(body))
            if len(owner_inputs)==1:
                identities['owner']=body['owner_work_id']
                assert body['parent_step_binding'] is None and body['repair_context'] is None
                raw=deepcopy(bad_progress)
            else:
                assert body['owner_work_id']==identities['owner'] and body['stage_origin']==owner_inputs[0]['stage_origin']
                assert 'LOCAL_BAD_OWNER_PROGRESS_RAW' not in json.dumps(messages)
                assert 'LOCAL_INVALID_OWNER_NEXT_ACTION' not in json.dumps(messages)
                assert all(body['materials'].get(ref)==value and body['source_versions'].get(ref)==owner_inputs[0]['source_versions'][ref]
                    for ref,value in owner_inputs[0]['materials'].items())
                if len(owner_inputs)==2:
                    repair=body['repair_context']
                    assert set(repair)=={'step_binding','result_binding','safe_errors'}
                    assert repair['step_binding']==owner_inputs[0]['binding']
                    assert repair['safe_errors']==expected_errors
                    assert body['parent_step_binding']==repair['result_binding'] and body['parent_step_binding']!=repair['step_binding']
                    assert dict(kind='owner_rejection',owner_work_id=identities['owner'],
                        step_binding=repair['step_binding'],result_binding=repair['result_binding']) in body['input_origins']
                    wire_schema=json.loads(messages[0]['content'].rsplit('\nJSON Schema: ',1)[1])
                    assert set(wire_schema['$defs']['TaskProgress']['properties']['next_action']['enum'])=={'continue','wait'}
                    identities['bad_result']=repair['result_binding']
                    raw=dict(task_progress=deepcopy(good_progress))
                elif len(owner_inputs)==3:
                    assert body['repair_context'] is None and body['parent_step_binding']!=identities['bad_result']
                    assert body['prior_progress']==[good_progress] and body['prior_requests']==[]
                    identities['ask_step']=body['binding']
                    raw=dict(ask_role=deepcopy(ask))
                else:
                    assert len(owner_inputs)==4 and body['repair_context'] is None
                    assert body['prior_progress']==[good_progress]
                    assert body['prior_requests']==[dict(step_binding=identities['ask_step'],ask_role=ask)]
                    message,=body['peer_messages']
                    assert message['owner_step_binding']==identities['ask_step'] and message['message']['reply']==peer_answer
                    assert message['message']['task_id']==identities['helper']
                    assert 'peer:'+identities['request'] in body['materials']
                    decision.update(action='revise_dependencies',reason='负责人结合真实同事意见核当前case：接实际方法成果，保留实际覆盖未证。',
                        dependencies=[dict(task_id=identities['requester'],depends_on=[identities['target']])],task_order=[],stopped_task_ids=[])
                    raw=dict(business_decision=deepcopy(decision))
        elif slot=='observer':
            current=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert current['kind']=='assistance' and current['parent_task_id'] is None
            assert current['parent_origin']==dict(kind='owner_stage',owner_work_id=identities['owner'],
                step_binding=identities['ask_step'],stage_origin=owner_inputs[0]['stage_origin'])
            identities.update(helper=current['task_id'],request=current['request_id'])
            raw=deepcopy(peer_answer)
        elif slot=='summary':
            evidence=body['evidence']
            summaries.append(deepcopy(evidence))
            continuation,=evidence['coordination_decisions']
            assert continuation['decision']==decision and continuation['effective_origin']=='owner_continuation'
            assert continuation['owner_receipt']['producer']['slot']=='owner_work'
            assert continuation['input_scope']['materials']['peer:'+identities['request']]
            assert 'LOCAL_BAD_OWNER_PROGRESS_RAW' not in json.dumps(messages)
            assert 'LOCAL_INVALID_OWNER_NEXT_ACTION' not in json.dumps(messages)
            assert len(evidence['items'])==3 and len(evidence['peer_assistance'])==1
            raw=answer(evidence,'wait_material')
        else:
            raise AssertionError('Unexpected slot in the owner-step correction chain: '+slot)
        if slot=='owner_work' and body['repair_context'] is not None and fault=='unknown':
            assert raw=={'task_progress':good_progress}
            raise OSError('Fixed unknown original owner correction ticket')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    original_owner=transport._Provider.owner_work
    def after_paid(provider,packet,ticket):
        raw=original_owner(provider,packet,ticket)
        if provider.project==project and packet['repair_context'] is not None and fault=='paid_before_intake' and not interrupted.is_set():
            assert raw=={'task_progress':good_progress}
            interrupted.set()
            raise worker.review.RoleReceiptPending('Fixed returned original owner correction before intake')
        return raw
    monkeypatch.setattr(transport._Provider,'owner_work',after_paid)
    original_known=transport._Provider.known_owner_work
    def read_original(provider,packet,ticket):
        raw=original_known(provider,packet,ticket)
        if provider.project==project and provider.route is None and packet['repair_context'] is not None:
            readbacks.append((packet['binding'],ticket,raw is not None))
        return raw
    monkeypatch.setattr(transport._Provider,'known_owner_work',read_original)
    original_mark=worker._mark
    def mark(work_root,row,state,*args,**kwargs):
        result=original_mark(work_root,row,state,*args,**kwargs)
        if row['project_id']==project and state=='needs_reconciliation':
            parked.set()
        return result
    monkeypatch.setattr(worker,'_mark',mark)
    app=create_app()
    app.dependency_overrides[api.require_local_operator]=lambda:None
    base=f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            return await client.request(method,base+suffix,**kwargs)

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
            state=dispatch.status(db,version)
            notebook=dispatch.ws.view(db,state['notebook'])
            case=coordination.replay(db,version,identities['case']) if 'case' in identities else None
            family=rejection.replay(db,version,'coordination',case['claim']['binding']) if case and case['claim'] else None
            records=owner.records(db,version)
            return state,notebook,case,family,records

    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET')).json()['review_version']
            submit=dict(review_version=version,allow_role_projection=True)
            assert (await request('POST','/jobs',json=submit)).status_code==202
            try:
                assert await asyncio.to_thread(entered.wait,12),calls
                deadline=monotonic()+25
                held=None
                while monotonic()<deadline:
                    state,notebook,case,family,records=snapshot(version)
                    independent=next((task for task in state['tasks'].values() if task['role']=='custodian'),None)
                    if family and family['status']=='hold' and independent and independent['state']=='returned':
                        held,held_family=deepcopy(case),deepcopy(family)
                        independent_id=independent['work_id']
                        independent_before=deepcopy(notebook['work'][independent_id])
                        break
                    await asyncio.sleep(.05)
                assert held is not None and not records
                assert held['raw']==initial_bad and held_family['result']['raw']==hold
                release.set()
                deadline=monotonic()+18
                while monotonic()<deadline:
                    state,notebook,case,family,records=snapshot(version)
                    target=state['tasks'][identities['target']]
                    if target['state']=='returned':
                        break
                    await asyncio.sleep(.05)
                assert target['state']=='returned' and target['work_id']
                method_before=deepcopy(notebook['work'][target['work_id']])
                assert await asyncio.to_thread(parked.wait,45),dict(calls=Counter(calls),fault=fault)
                deadline=monotonic()+50
                observed=None
                while monotonic()<deadline:
                    job,=worker.jobs(root,project)
                    with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                        dispatch_head=db.execute('SELECT binding FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                            (seal(dispatch._subject(version)),)).fetchone()
                        owner_head=db.execute('SELECT binding FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                            (seal(owner._subject(version,identities['owner'])),)).fetchone()
                    marker=(dispatch_head,owner_head,job.state,job.stage)
                    if marker!=observed:
                        observed=marker
                        deadline=monotonic()+50
                    if fault=='unknown' and job.state=='needs_reconciliation' or fault=='paid_before_intake' and job.state in ('completed','blocked'):
                        break
                    await asyncio.sleep(.15)
                state,notebook,case,family,records=snapshot(version)
                job,=worker.jobs(root,project)
                record,=records
                bad,correction,*later=record['steps']
                assert bad['status']=='rejected' and bad['raw']==bad_progress and bad['receipt'] is None
                assert bad['safe_errors']==expected_errors and bad['result_binding']==identities['bad_result']
                assert correction['packet']['repair_context']==dict(step_binding=bad['packet']['binding'],
                    result_binding=bad['result_binding'],safe_errors=expected_errors)
                assert correction['packet']['parent_step_binding']==bad['result_binding']
                assert {key:value for key,value in correction['packet'].items() if key not in ('instruction','schema')}==owner_inputs[1]
                assert len([step for step in record['steps'] if step['packet']['repair_context'] is not None])==1
                assert len({step['ticket'] for step in record['steps']})==len(record['steps'])
                assert case['claim']==held['claim'] and case['raw']==initial_bad and family==held_family
                assert case['repair_binding'] is None
                assert notebook['work'][independent_id]==independent_before
                assert notebook['work'][target['work_id']]==method_before
                assert len([task for task in state['tasks'].values() if task['kind']=='primary'])==3
                assert identities['owner'] not in state['tasks']
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    original_known_result=owner.require_known_result(db,version,identities['owner'],bad['packet']['binding'])
                    assert set(original_known_result)=={'packet','status','raw','producer','result_binding','safe_errors'}
                    assert original_known_result['raw']==bad_progress and original_known_result['result_binding']==bad['result_binding']
                    assert original_known_result['safe_errors']==expected_errors
                    rows=dispatch._history(db,version)
                    applied=[row for row in rows if row['event']['op']=='coordination_continuation_decision']
                    case_applied=[row for row in coordination.specialist_rounds.history(db,coordination._subject(version,identities['case']))
                                  if row['event']['op']=='continuation_applied']
                    from app.research_lab import team_consultation as peer
                    requests=[]
                    for text, in db.execute('SELECT body FROM specialist_rounds WHERE seq=1 ORDER BY rowid'):
                        body=json.loads(text)
                        if body['decision']['subject'][:2]==['team_peer_request_v1',version]:
                            requests.append(peer.view(db,version,body['decision']['subject'][2]))
                if fault=='paid_before_intake':
                    assert interrupted.is_set() and job.state=='completed',dict(job=job.state,reason=job.reason,calls=Counter(calls),owner=record)
                    assert record['state']=='completed' and len(record['steps'])==len(owner_inputs)==4
                    assert correction['status']=='accepted' and correction['receipt']['value']==good_progress
                    assert correction['receipt']['application']==dict(kind='task_progress',binding=correction['result_binding'])
                    assert (correction['packet']['binding'],correction['ticket'],True) in readbacks
                    accepted=[correction,*later]
                    assert [step['receipt']['output_kind'] for step in accepted]==['task_progress','ask_role','business_decision']
                    assert all(step['status']=='accepted' and step['receipt']['application'] for step in accepted)
                    for previous,step in zip(record['steps'],accepted):
                        assert step['packet']['parent_step_binding']==previous['result_binding']
                        assert step['receipt']['result_binding']==step['result_binding']
                    assert all(step['packet']['repair_context'] is None for step in later)
                    assert len(requests)==1 and requests[0]['answer']['reply']==peer_answer
                    assert len([message for message in requests[0]['messages'] if message['op']=='answer'])==1
                    assert calls.count('observer')==1 and state['tasks'][identities['helper']]['state']=='returned'
                    assert len(applied)==len(case_applied)==1
                    assert case['effective_origin']=='owner_continuation' and case['decision']==decision
                    assert case['continuation_binding']==accepted[-1]['result_binding']
                    assert case['effective_producer']==accepted[-1]['receipt']['producer']
                    assert state['tasks'][identities['requester']]['state']=='returned' and len(summaries)==1
                    assert calls.count('owner_work')==4 and calls.count('data')==2
                else:
                    assert job.state=='needs_reconciliation' and record['state']=='claimed'
                    assert correction['status']=='claimed' and correction['raw'] is None and correction['receipt'] is None
                    assert correction['result_binding'] is None and not later and len(owner_inputs)==2
                    assert record['claim']==correction['packet'] and record['ticket']==correction['ticket']
                    assert not requests and 'helper' not in identities and not applied and not case_applied and not summaries
                    assert case['status']=='rejected' and case['effective_origin'] is None and case['continuation_binding'] is None
                    assert state['tasks'][identities['requester']]['state']=='awaiting_coordination'
                    assert calls.count('owner_work')==2 and calls.count('data')==1 and calls.count('observer')==0
                    with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                        with pytest.raises(ValueError):
                            owner.require_known_result(db,version,identities['owner'],correction['packet']['binding'])
                assert all(calls.count(slot)==1 for slot in ('lead','method','custodian','coordination','repair_coordination'))
                stable=list(calls)
                for _ in range(2):
                    assert (await request('GET')).status_code==200
                    assert (await request('POST','/jobs',json=submit)).json()['job_id']==job.job_id
                await asyncio.sleep(.8)
                assert calls==stable
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    again,=owner.records(db,version)
                    assert again==record
                with env.ws.connection(readonly=True) as ledger:
                    receipts=[dict(ticket=ticket,result=json.loads(result),purpose=json.loads(grant)['purpose'])
                        for ticket,result,grant in ledger.execute('SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                assert len(receipts)==len({item['ticket'] for item in receipts})==len(calls)
                assert sum(item['result']['status']=='unknown' for item in receipts)==int(fault=='unknown')
                assert len(receipts)==(13 if fault=='paid_before_intake' else 8)
                corrected_paid,=[item for item in receipts if item['ticket']==correction['ticket']]
                assert corrected_paid['result']['status']==('unknown' if fault=='unknown' else 'returned')
                original_paid,=[item for item in receipts if item['ticket']==bad['ticket']]
                assert original_paid['result']['status']=='returned' and original_paid['result']['understanding']==bad_progress
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                print('OWNER_CORRECTION_RECOVERY_EVIDENCE '+json.dumps(dict(project=project,version=version,
                    fault=fault,same_process_engineering=True,job=job.state,reason=job.reason,calls=dict(Counter(calls)),
                    owner_work=identities['owner'],original_step=bad['packet']['binding'],original_ticket=bad['ticket'],
                    rejected_result=bad['result_binding'],correction_step=correction['packet']['binding'],correction_ticket=correction['ticket'],
                    steps=len(record['steps']),progress_applications=int(correction['receipt'] is not None),helper_registrations=len(requests),
                    business_applications=len(applied),case_applications=len(case_applied),summary_publications=len(summaries),
                    method_work=target['work_id'],method_hash=seal(method_before),independent_work=independent_id,readbacks=readbacks,
                    receipts=[dict(ticket=item['ticket'][:12],purpose=item['purpose'],status=item['result']['status']) for item in receipts]),ensure_ascii=False))
            finally:
                release.set()

    asyncio.run(run())
