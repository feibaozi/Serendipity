"""Same-process fixed receipt recovery of a new no-progress work-resume ticket."""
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
from app.research_lab import team_peer_update_review as work_evidence
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('fault',['paid_before_intake','unknown'])
def test_related_work_resume_ticket_recovery_preserves_terminal_and_single_application(env,monkeypatch,fault):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：核目录解释、方法及覆盖边界，独立保留材料。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='e'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    entered={role:Event() for role in ('method','observer')}
    release={role:Event() for role in entered}
    calls,identities,owner_inputs,summaries=[],{},[],[]
    bad=dict(action='stop_affected',reason='LOCAL_BAD_COORDINATION_ONLY',dependencies=[],
        task_order=[],stopped_task_ids=['LOCAL_WRONG_COORDINATION_TASK'])
    hold=dict(hold=True,reason='两项相关核查仍在途，先接实际阶段成果再决定解释依赖。',
        reopen_when='本case相关任务提交有出处的阶段工作。')
    progress=dict(task_progress=dict(summary='已接方法工作，覆盖复核仍在途，保留当前解释未决项。',
        evidence_refs=['dataset'],unresolved='覆盖工作尚未有效交件，解释边界仍待其实际成果。',
        next_action='continue',approach='区分已知方法边界与尚未交付的覆盖事实。',
        decision_use='据相关工作是否到达决定本case下一步安排。',wait_for=None))
    purpose=dict(requirement='解释前需核方法和覆盖两项实际工作。',impact='只影响当前解释，材料留存可以独立继续。')
    decision={}
    parked,interrupted=Event(),Event()
    readbacks=[]

    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='lead':
            raw=dict(initial_answer='解释、方法、覆盖和材料留存分别取证。',minimum_delivery='有据解释、方法与覆盖限制及未决项。',
                assignments=[dict(task_ref=role,role=role,goal='核已审目录的'+role+'边界。',
                    completion_criteria='保留出处、限制和未决项。',refs=['dataset'],depends_on=[])
                    for role in ('data','method','observer','custodian')])
        elif slot=='data':
            current=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            if calls.count(slot)==1:
                identities['requester']=current['task_id']
                for role in entered:
                    task,=[item for item in current['team_tasks'] if item['role']==role]
                    identities[role]=task['task_id']
                raw=dict(coordination_request=dict(kind='dependency',**purpose,
                    related_task_ids=[identities[role] for role in entered],refs=['dataset']))
            else:
                assert calls.count(slot)==2
                for role in entered:
                    received=current['pending_team_replies'][identities[role]]
                    assert received['role']==role and received['kind']=='primary'
                    assert received['work_id']==identities['works'][role]
                origin,=current['coordination_decisions']
                assert origin['owner_work_id']==identities['owner'] and origin['reason_visibility']=='visible'
                assert origin['reason']==decision['reason'] and origin['continuation_binding']
                raw=sample_reply('data','dataset')
                raw['limits'][0]['text']='已接方法与覆盖两项实际意见，目录仍不能替代实际观测。'
        elif slot in entered:
            entered[slot].set()
            assert release[slot].wait(75),'Original related task was not released: '+slot
            raw=sample_reply(slot,'dataset')
        elif slot=='custodian':
            raw=sample_reply('custodian','dataset')
        elif slot=='coordination':
            assert calls.count(slot)==1 and all(gate.wait(10) for gate in entered.values())
            assert not any(gate.is_set() for gate in release.values())
            identities['case']=body['case_id']
            assert body['request']['related_task_ids']==[identities[role] for role in entered]
            raw=deepcopy(bad)
        elif slot=='repair_coordination':
            assert calls.count(slot)==1 and not any(gate.is_set() for gate in release.values())
            assert 'LOCAL_BAD_COORDINATION_ONLY' not in json.dumps(messages)
            assert 'LOCAL_WRONG_COORDINATION_TASK' not in json.dumps(messages)
            raw=deepcopy(hold)
        elif slot=='owner_work':
            assert body['stage_origin']['case_id']==identities['case']
            assert body['terminal_context']['hold_opinion']==dict(reason=hold['reason'],reopen_when=hold['reopen_when'])
            assert 'LOCAL_BAD_COORDINATION_ONLY' not in json.dumps(messages)
            assert body['repair_context'] is None
            tasks={item['task_id']:item for item in body['current_business_request']['tasks']}
            assert tasks[identities['method']]['returned']
            with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                actual_works={}
                for role in entered:
                    task=tasks[identities[role]]
                    if task['returned'] is None:
                        continue
                    wid=task['returned']['work_id']
                    actual=work_evidence.work_record(db,body['version'],task['task_id'],wid)
                    actual_scope=work_evidence.work_scope(db,body['version'],wid)
                    assert dict(kind='related_work',task_id=task['task_id'],work_id=wid,
                        completion_binding=actual['completion']['binding']) in body['input_origins']
                    assert all(body['materials'].get(ref)==value and body['source_versions'].get(ref)==actual_scope['source_versions'][ref]
                        for ref,value in actual_scope['materials'].items())
                    actual_works[role]=dict(task_id=task['task_id'],role=role,work_id=wid,
                        completion_binding=actual['completion']['binding'],
                        work={key:value for key,value in work_evidence.work_projection(db,body['version'],task['task_id'],wid).items() if key!='source_scope'})
            if not owner_inputs:
                identities['owner']=body['owner_work_id']
                assert body['parent_step_binding'] is None and not body['prior_progress']
            else:
                assert body['owner_work_id']==identities['owner'] and body['prior_progress']==[progress['task_progress']]
            owner_inputs.append(deepcopy(body))
            if len(owner_inputs)<=2:
                assert tasks[identities['observer']]['state']=='dispatched' and body['work_resume_context'] is None
                raw=deepcopy(progress)  # Identical legal progress, with no new facts.
            else:
                assert len(owner_inputs)==3 and tasks[identities['observer']]['returned']
                assert body['stage_origin']==owner_inputs[0]['stage_origin'] and body['activation']==identities['activation']
                context=body['work_resume_context']
                assert set(context)=={'from','works','purpose'} and set(context['from'])=={'step_binding','result_binding','status','safe_errors'}
                assert context['from']==identities['no_progress_from'] and context['purpose']==purpose
                assert context['works']==[actual_works['observer']]
                assert body['parent_step_binding']==context['from']['result_binding']
                assert dict(kind='owner_no_progress',owner_work_id=identities['owner'],
                    step_binding=context['from']['step_binding'],result_binding=context['from']['result_binding']) in body['input_origins']
                assert all(body['materials'].get(ref)==value and body['source_versions'].get(ref)==owner_inputs[1]['source_versions'][ref]
                    for ref,value in owner_inputs[1]['materials'].items())
                identities['works']={role:item['work_id'] for role,item in actual_works.items()}
                decision.update(action='revise_dependencies',reason='两项实际阶段意见已到，负责人据其界限安排解释依赖，保留实际观测缺口。',
                    dependencies=[dict(task_id=identities['requester'],depends_on=[identities[role] for role in entered])],
                    task_order=[],stopped_task_ids=[])
                raw=dict(business_decision=deepcopy(decision))
        elif slot=='summary':
            evidence=body['evidence']
            summaries.append(deepcopy(evidence))
            assert len(evidence['items'])==4 and evidence['peer_assistance']==[]
            continuation,=evidence['coordination_decisions']
            assert continuation['decision']==decision and continuation['effective_origin']=='owner_continuation'
            assert continuation['owner_receipt']['owner_work_id']==identities['owner']
            assert continuation['owner_receipt']['producer']['slot']=='owner_work'
            assert all(dict(kind='related_work',task_id=identities[role],work_id=identities['works'][role],
                completion_binding=next(item['completion_binding'] for item in owner_inputs[-1]['input_origins']
                    if item['kind']=='related_work' and item['task_id']==identities[role])) in continuation['input_scope']['input_origins'] for role in entered)
            assert 'LOCAL_BAD_COORDINATION_ONLY' not in json.dumps(messages)
            assert 'LOCAL_WRONG_COORDINATION_TASK' not in json.dumps(messages)
            raw=answer(evidence,'wait_material')
        else:
            raise AssertionError('Unexpected slot in the owner new-work continuation: '+slot)
        if slot=='owner_work' and body['work_resume_context'] is not None and fault=='unknown':
            assert set(raw)=={'business_decision'}
            raise OSError('Fixed unknown original owner related-work resume ticket')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    original_owner=transport._Provider.owner_work
    def after_paid(provider,packet,ticket):
        raw=original_owner(provider,packet,ticket)
        if provider.project==project and packet['work_resume_context'] is not None and fault=='paid_before_intake' and not interrupted.is_set():
            assert set(raw)=={'business_decision'}
            interrupted.set()
            raise worker.review.RoleReceiptPending('Fixed returned owner related-work resume before intake')
        return raw
    monkeypatch.setattr(transport._Provider,'owner_work',after_paid)
    original_known=transport._Provider.known_owner_work
    def read_original(provider,packet,ticket):
        raw=original_known(provider,packet,ticket)
        if provider.project==project and provider.route is None and packet['work_resume_context'] is not None:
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
            pending=owner.pending(db,version,project)
            return state,notebook,case,family,records,pending

    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET')).json()['review_version']
            submit=dict(review_version=version,allow_role_projection=True)
            queued=await request('POST','/jobs',json=submit)
            assert queued.status_code==202
            job_id=queued.json()['job_id']
            try:
                for role in entered:
                    assert await asyncio.to_thread(entered[role].wait,12),(role,calls)
                deadline=monotonic()+25
                held=None
                while monotonic()<deadline:
                    state,notebook,case,family,records,pending=snapshot(version)
                    independent=next((task for task in state['tasks'].values() if task['role']=='custodian'),None)
                    if family and family['status']=='hold' and independent and independent['state']=='returned':
                        held,held_family=deepcopy(case),deepcopy(family)
                        independent_id=independent['work_id']
                        independent_before=deepcopy(notebook['work'][independent_id])
                        break
                    await asyncio.sleep(.05)
                assert held is not None and not records and held['raw']==bad and held_family['result']['raw']==hold
                release['method'].set()
                deadline=monotonic()+25
                stopped=None
                while monotonic()<deadline:
                    state,notebook,case,family,records,pending=snapshot(version)
                    if records and records[0]['state']=='no_progress':
                        stopped=deepcopy(records[0])
                        break
                    await asyncio.sleep(.05)
                assert stopped is not None,(calls,records)
                assert stopped['owner_work_id']==identities['owner'] and len(owner_inputs)==2
                accepted,no_progress=stopped['steps']
                assert accepted['status']=='accepted' and no_progress['status']=='no_progress'
                assert accepted['raw']==no_progress['raw']==progress
                assert accepted['receipt']['application']['kind']=='task_progress' and no_progress['receipt'] is None
                assert no_progress['safe_errors']==dict(issues=[dict(path=[],rule='unchanged_owner_step')])
                assert no_progress['result_binding'] and no_progress['packet']['parent_step_binding']==accepted['result_binding']
                assert stopped['activation']['works']==[dict(task_id=identities['method'],work_id=state['tasks'][identities['method']]['work_id'])]
                assert not pending and state['tasks'][identities['observer']]['state']=='dispatched'
                identities['activation']=deepcopy(stopped['activation'])
                identities['no_progress_from']=dict(step_binding=no_progress['packet']['binding'],
                    result_binding=no_progress['result_binding'],status='no_progress',safe_errors=deepcopy(no_progress['safe_errors']))
                method_id=state['tasks'][identities['method']]['work_id']
                method_before=deepcopy(notebook['work'][method_id])
                stable=list(calls)
                for _ in range(2):
                    assert (await request('GET')).status_code==200
                    assert (await request('POST','/jobs',json=submit)).json()['job_id']==job_id
                await asyncio.sleep(.8)
                assert calls==stable,'No new fact means no blind owner reask'
                release['observer'].set()
                deadline=monotonic()+18
                while monotonic()<deadline:
                    state,notebook,case,family,records,pending=snapshot(version)
                    later=state['tasks'][identities['observer']]
                    if later['state']=='returned':
                        break
                    await asyncio.sleep(.05)
                assert later['state']=='returned' and later['work_id']
                observer_before=deepcopy(notebook['work'][later['work_id']])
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
                state,notebook,case,family,records,pending=snapshot(version)
                job,=worker.jobs(root,project)
                record,=records
                assert record['owner_work_id']==stopped['owner_work_id'] and record['activation']==stopped['activation']
                assert record['stage_origin']==stopped['stage_origin'] and len(record['steps'])==3
                assert record['steps'][:2]==stopped['steps']
                resumed=record['steps'][-1]
                assert {key:value for key,value in resumed['packet'].items() if key not in ('instruction','schema')}==owner_inputs[-1]
                assert resumed['packet']['parent_step_binding']==no_progress['result_binding'] and resumed['packet']['repair_context'] is None
                assert resumed['packet']['work_resume_context']['from']==identities['no_progress_from']
                assert len({step['ticket'] for step in record['steps']})==3
                assert case['claim']==held['claim'] and case['raw']==bad and family==held_family
                assert notebook['work'][method_id]==method_before and notebook['work'][later['work_id']]==observer_before
                assert notebook['work'][independent_id]==independent_before
                assert identities['owner'] not in state['tasks'] and len(state['tasks'])==4
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    rows=dispatch._history(db,version)
                    applied=[row for row in rows if row['event']['op']=='coordination_continuation_decision']
                    case_applied=[row for row in coordination.specialist_rounds.history(db,coordination._subject(version,identities['case']))
                                  if row['event']['op']=='continuation_applied']
                    actual_observer=work_evidence.work_record(db,version,identities['observer'],later['work_id'])
                    known=owner.require_known_result(db,version,identities['owner'],no_progress['packet']['binding'])
                    assert known['status']=='no_progress' and known['raw']==progress and known['result_binding']==no_progress['result_binding']
                assert resumed['packet']['work_resume_context']['works'][0]['completion_binding']==actual_observer['completion']['binding']
                requester=state['tasks'][identities['requester']]
                if fault=='paid_before_intake':
                    assert interrupted.is_set() and job.state=='completed',dict(job=job.state,reason=job.reason,calls=Counter(calls),owner=record)
                    assert record['state']=='completed' and not pending
                    assert resumed['status']=='accepted' and resumed['raw']==dict(business_decision=decision)
                    assert resumed['receipt']['application']==dict(kind='business_decision',binding=applied[0]['binding'])
                    assert resumed['receipt']['producer']['slot']=='owner_work'
                    assert (resumed['packet']['binding'],resumed['ticket'],True) in readbacks
                    assert len(applied)==len(case_applied)==1
                    assert case['effective_origin']=='owner_continuation' and case['decision']==decision
                    assert case['continuation_binding']==resumed['result_binding'] and case['effective_producer']==resumed['receipt']['producer']
                    assert requester['state']=='returned' and requester['depends_on']==[identities[role] for role in entered]
                    assert len(owner_inputs)==3 and len(summaries)==1 and calls.count('data')==2
                else:
                    assert job.state=='needs_reconciliation' and record['state']=='claimed'
                    assert resumed['status']=='claimed' and resumed['raw'] is None and resumed['receipt'] is None and resumed['result_binding'] is None
                    assert record['claim']==resumed['packet'] and record['ticket']==resumed['ticket']
                    assert len(pending)==1 and pending[0]['packet']==resumed['packet'] and pending[0]['ticket']==resumed['ticket']
                    assert not applied and not case_applied and case['status']=='rejected'
                    assert case['effective_origin'] is None and case['continuation_binding'] is None
                    assert requester['state']=='awaiting_coordination' and calls.count('data')==1 and not summaries
                    with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                        with pytest.raises(ValueError):
                            owner.require_known_result(db,version,identities['owner'],resumed['packet']['binding'])
                chain=worker.chain_budget.project_status(root,project)['chain']
                reader=transport._Provider(root,project,version,chain['chain_id'],chain['owner'],None,True,None)
                for step in record['steps'][:2]:
                    assert reader.known_owner_work(step['packet'],step['ticket'])==progress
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
                assert len(receipts)==(12 if fault=='paid_before_intake' else 10)
                assert sum(item['result']['status']=='unknown' for item in receipts)==int(fault=='unknown')
                resumed_paid,=[item for item in receipts if item['ticket']==resumed['ticket']]
                assert resumed_paid['result']['status']==('unknown' if fault=='unknown' else 'returned')
                assert calls.count('owner_work')==3
                assert all(calls.count(role)==1 for role in ('lead','method','observer','custodian','coordination','repair_coordination'))
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                print('OWNER_WORK_RESUME_RECOVERY_EVIDENCE '+json.dumps(dict(project=project,version=version,fault=fault,
                    same_process_engineering=True,job=job.state,reason=job.reason,calls=dict(Counter(calls)),owner_work=identities['owner'],
                    no_progress_step=no_progress['packet']['binding'],no_progress_ticket=no_progress['ticket'],no_progress_result=no_progress['result_binding'],
                    resume_step=resumed['packet']['binding'],resume_ticket=resumed['ticket'],steps=len(record['steps']),
                    method_work=method_id,new_related_work=later['work_id'],new_completion=actual_observer['completion']['binding'],
                    independent_work=independent_id,activation=record['activation'],business_applications=len(applied),case_applications=len(case_applied),
                    summary_publications=len(summaries),readbacks=readbacks,
                    receipts=[dict(ticket=item['ticket'][:12],purpose=item['purpose'],status=item['result']['status']) for item in receipts]),ensure_ascii=False))
            finally:
                for gate in release.values():
                    gate.set()

    asyncio.run(run())
