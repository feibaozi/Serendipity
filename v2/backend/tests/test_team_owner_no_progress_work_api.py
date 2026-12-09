"""A stopped owner resumes only when another actual related task delivers work."""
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
from app.research_lab import project_closure, team_coordination as coordination, team_dispatch as dispatch
from app.research_lab import team_owner_work as owner, team_rejection as rejection
from app.research_lab import team_peer_update_review as work_evidence
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_second_actual_related_work_returns_no_progress_to_the_same_owner(env,monkeypatch):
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
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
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
                deadline=monotonic()+50
                observed=None
                while monotonic()<deadline:
                    state,notebook,case,family,records,pending=snapshot(version)
                    job,=worker.jobs(root,project)
                    marker=(state['head'],job.state,job.stage,tuple(item['head'] for item in records))
                    if marker!=observed:
                        observed=marker
                        deadline=monotonic()+50
                    if job.state in ('completed','blocked','needs_reconciliation'):
                        break
                    await asyncio.sleep(.1)
                state,notebook,case,family,records,pending=snapshot(version)
                job,=worker.jobs(root,project)
                assert job.state=='completed',(job.state,job.reason,Counter(calls),records)
                record,=records
                assert record['state']=='completed' and record['owner_work_id']==stopped['owner_work_id'] and not pending
                assert record['activation']==stopped['activation'] and record['stage_origin']==stopped['stage_origin']
                assert len(record['steps'])==3 and record['steps'][:2]==stopped['steps']
                resumed=record['steps'][-1]
                assert resumed['status']=='accepted' and resumed['raw']==dict(business_decision=decision)
                assert {key:value for key,value in resumed['packet'].items() if key not in ('instruction','schema')}==owner_inputs[-1]
                assert resumed['packet']['parent_step_binding']==no_progress['result_binding']
                assert resumed['packet']['repair_context'] is None
                assert resumed['receipt']['application']['kind']=='business_decision' and resumed['receipt']['producer']['slot']=='owner_work'
                assert len({step['ticket'] for step in record['steps']})==3 and len({step['result_binding'] for step in record['steps']})==3
                assert case['claim']==held['claim'] and case['raw']==bad and family==held_family
                assert case['effective_origin']=='owner_continuation' and case['decision']==decision
                assert case['continuation_binding']==resumed['result_binding'] and case['effective_producer']==resumed['receipt']['producer']
                assert notebook['work'][method_id]==method_before and notebook['work'][later['work_id']]==observer_before
                assert notebook['work'][independent_id]==independent_before
                requester=state['tasks'][identities['requester']]
                assert requester['state']=='returned' and requester['depends_on']==[identities[role] for role in entered]
                assert identities['owner'] not in state['tasks'] and len(state['tasks'])==4
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    for step in record['steps']:
                        assert owner.require_step(db,version,step['packet'],current=False)==step['packet']
                    actual_observer=work_evidence.work_record(db,version,identities['observer'],later['work_id'])
                assert owner_inputs[-1]['work_resume_context']['works'][0]['completion_binding']==actual_observer['completion']['binding']
                chain=worker.chain_budget.project_status(root,project)['chain']
                reader=transport._Provider(root,project,version,chain['chain_id'],chain['owner'],None,True,None)
                for step in record['steps'][:2]:
                    assert reader.known_owner_work(step['packet'],step['ticket'])==progress
                assert len(owner_inputs)==3 and len(summaries)==1
                with env.ws.connection(readonly=True) as ledger:
                    receipts=[dict(ticket=ticket,result=json.loads(result),purpose=json.loads(grant)['purpose'])
                        for ticket,result,grant in ledger.execute('SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                assert len(receipts)==len({item['ticket'] for item in receipts})==12
                assert all(item['result']['status']=='returned' for item in receipts)
                assert calls.count('owner_work')==3 and calls.count('data')==2
                assert all(calls.count(role)==1 for role in ('lead','method','observer','custodian','coordination','repair_coordination','summary'))
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                print('OWNER_NO_PROGRESS_WORK_RESUME_EVIDENCE '+json.dumps(dict(project=project,version=version,
                    job=job.state,reason=job.reason,calls=dict(Counter(calls)),case_id=identities['case'],
                    owner_work=identities['owner'],no_progress_step=no_progress['packet']['binding'],no_progress_result=no_progress['result_binding'],
                    activation_work=method_id,new_related_work=later['work_id'],new_related_hash=seal(observer_before),
                    original_hold=family['result']['binding'],independent_work=independent_id,
                    resume_step=resumed['packet']['binding'],resume_result=resumed['result_binding'],continuation=case['continuation_binding'],
                    new_completion=actual_observer['completion']['binding'],requester_work=requester['work_id'],
                    receipts=[dict(ticket=item['ticket'][:12],purpose=item['purpose'],status=item['result']['status']) for item in receipts]),ensure_ascii=False))
                stable=list(calls)
                for _ in range(2):
                    public=(await request('GET')).json()
                    assert public['summary']['next_step']=='wait_material' and not public['can_start'] and not public['can_prepare_plan']
                    assert (await request('POST','/jobs',json=submit)).json()['job_id']==job.job_id
                await asyncio.sleep(.7)
                assert calls==stable
            finally:
                for gate in release.values():
                    gate.set()

    asyncio.run(run())
