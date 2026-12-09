"""A paid rejected owner progress must return safely to the same owner identity."""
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
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_paid_bad_owner_progress_returns_safe_rejection_to_its_original_owner(env,monkeypatch):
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
                deadline=monotonic()+50
                observed=None
                while monotonic()<deadline:
                    state,notebook,case,family,records=snapshot(version)
                    job,=worker.jobs(root,project)
                    marker=(state['head'],job.state,job.stage,tuple(item['head'] for item in records))
                    if marker!=observed:
                        observed=marker
                        deadline=monotonic()+50
                    if job.state in ('completed','blocked','needs_reconciliation'):
                        break
                    await asyncio.sleep(.1)
                state,notebook,case,family,records=snapshot(version)
                job,=worker.jobs(root,project)
                assert job.state=='completed',(job.state,job.reason,Counter(calls),records)
                record,=records
                assert record['state']=='completed' and record['owner_work_id']==identities['owner']
                bad,*accepted=record['steps']
                assert len(accepted)==3 and bad['status']=='rejected' and bad['raw']==bad_progress and bad['receipt'] is None
                assert bad['safe_errors']==expected_errors and bad['result_binding']==identities['bad_result']
                assert [step['status'] for step in accepted]==['accepted']*3
                assert [step['receipt']['output_kind'] for step in accepted]==['task_progress','ask_role','business_decision']
                assert len({step['result_binding'] for step in record['steps']})==4
                assert len({step['ticket'] for step in record['steps']})==4
                for previous,step in zip(record['steps'],accepted):
                    assert step['packet']['parent_step_binding']==previous['result_binding']
                    assert step['receipt']['result_binding']==step['result_binding'] and step['receipt']['application']
                assert accepted[0]['packet']['repair_context']==dict(step_binding=bad['packet']['binding'],
                    result_binding=bad['result_binding'],safe_errors=expected_errors)
                assert all(step['packet']['repair_context'] is None for step in accepted[1:])
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    known=[owner.require_known_result(db,version,identities['owner'],step['packet']['binding']) for step in record['steps']]
                for step,result in zip(record['steps'],known):
                    assert set(result)=={'packet','status','raw','producer','result_binding','safe_errors'}
                    assert result['packet']==step['packet'] and result['raw']==step['raw'] and result['result_binding']==step['result_binding']
                    assert result['status']==step['status'] and result['producer']['ticket']==step['ticket']
                assert known[0]['safe_errors']==expected_errors and all(result['safe_errors'] is None for result in known[1:])
                assert case['claim']==held['claim'] and case['raw']==initial_bad and family==held_family
                assert case['effective_origin']=='owner_continuation' and case['decision']==decision
                assert case['continuation_binding']==accepted[-1]['result_binding'] and case['effective_producer']==accepted[-1]['receipt']['producer']
                assert notebook['work'][independent_id]==independent_before
                assert notebook['work'][target['work_id']]==method_before
                assert state['tasks'][identities['requester']]['state']=='returned'
                assert len([task for task in state['tasks'].values() if task['kind']=='primary'])==3
                assert identities['owner'] not in state['tasks'] and state['tasks'][identities['helper']]['kind']=='assistance'
                assert state['tasks'][identities['helper']]['state']=='returned'
                assert len(owner_inputs)==4 and len(summaries)==1
                with env.ws.connection(readonly=True) as ledger:
                    receipts=[dict(ticket=ticket,result=json.loads(result),purpose=json.loads(grant)['purpose'])
                        for ticket,result,grant in ledger.execute('SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                assert len(receipts)==len({item['ticket'] for item in receipts})==13
                assert all(item['result']['status']=='returned' for item in receipts)
                owner_paid=[item for item in receipts if item['purpose']=='precompute_team:owner_work']
                assert len(owner_paid)==4 and owner_paid[0]['result']['understanding']==bad_progress and owner_paid[0]['ticket']==bad['ticket']
                assert calls.count('owner_work')==4 and calls.count('data')==2
                assert all(calls.count(slot)==1 for slot in ('lead','method','custodian','coordination','repair_coordination','observer','summary'))
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                print('OWNER_STEP_CORRECTION_EVIDENCE '+json.dumps(dict(project=project,version=version,
                    job=job.state,reason=job.reason,calls=dict(Counter(calls)),case_id=identities['case'],
                    owner_work=identities['owner'],owner_step=owner_inputs[0]['binding'],owner_ticket=bad['ticket'],
                    rejected_result=bad['result_binding'],correction_step=accepted[0]['packet']['binding'],
                    safe_errors=bad['safe_errors'],original_hold=family['result']['binding'],
                    method_work=target['work_id'],method_hash=seal(method_before),independent_work=independent_id,
                    owner_results=[step['result_binding'] for step in record['steps']],continuation=case['continuation_binding'],
                    receipts=[dict(ticket=item['ticket'][:12],purpose=item['purpose'],status=item['result']['status']) for item in receipts]),ensure_ascii=False))
                stable=list(calls)
                for _ in range(2):
                    public=(await request('GET')).json()
                    assert public['summary']['next_step']=='wait_material' and not public['can_start'] and not public['can_prepare_plan']
                    assert (await request('POST','/jobs',json=submit)).json()['job_id']==job.job_id
                await asyncio.sleep(.7)
                assert calls==stable
            finally:
                release.set()

    asyncio.run(run())
