"""Same-owner stall reasoning, a real pause, and later assistance through the worker."""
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
from app.research_lab import project_closure, team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_owner_work as owner
from app.research_lab import team_owner_stall as stall, team_dispatch_summary as summary
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_real_helper_reply_reaches_a_stalled_lead_without_fabricating_work_or_a_failure(env, monkeypatch):
    root=env.ws.root
    project=env.f.create('银行与科技同窗比较：先核目录解释和证据缺项，再确定主任务。',env.d['dataset_id'])
    chain=ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='e'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    entered,release,stall_entered,allow_b=Event(),Event(),Event(),Event()
    calls,inputs,identities=[],[],{}
    progress=dict(summary='已向观察职责核实目录边界，当前尚未取得实际观测。',evidence_refs=['dataset'],
        unresolved='目录不能证明同窗覆盖，尚需核其解释限制。',next_action='continue',
        approach='等待实际观察意见，再确定应派发的主任务。',decision_use='据此确定最低交付及任务完成判据。',wait_for=None)
    ask=dict(role='observer',question='题意与目录能否证明实际同窗覆盖，应保留哪些解释限制？',
        decision_use='据答复确定后续主任务及最低交付。',refs=['dataset'],continuation=deepcopy(progress))
    reply=dict(status='supported',finding='题意与目录仅提供研究设计线索，尚不能证明实际覆盖；主任务应保留此缺项。',refs=['dataset'])
    method_b=dict(summary='原等待表述重复，改用逐项区分题意与目录证据的方式梳理最低交付。',
        evidence_refs=['dataset'],unresolved='尚无实际覆盖记录，不能把设计线索当研究观测。',next_action='continue',
        approach='先列已知与缺口，明确后续主任务应验证的边界。',
        decision_use='据该梳理判断现在能否完成派工，或应明确暂留。',wait_for=None)
    pause_value={}

    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='owner_work' and body['stage_origin']['stage']=='summary':
            raw=dict(business_decision=answer(body['current_business_request']['evidence'],'wait_material'))
        elif slot=='owner_work':
            assert body['stage_origin']['stage']=='lead' and body['minimum_delivery'] is None
            inputs.append(deepcopy(body))
            if len(inputs)==1:
                identities.update(owner=body['owner_work_id'],origin=deepcopy(body['stage_origin']),ask_step=body['binding'])
                raw=dict(ask_role=deepcopy(ask))
            elif len(inputs)<=3:
                assert body['owner_work_id']==identities['owner'] and not body['peer_messages']
                assert body['prior_requests']==[dict(step_binding=identities['ask_step'],ask_role=ask)]
                # Both are legal TaskProgress values. The exact second one is
                # objectively repeated; no malformed field or fake data is used.
                raw=dict(task_progress=deepcopy(progress))
            else:
                context=body['stall_context']
                if len(inputs)==4:
                    identities['root_np_result']=context['source']['result_binding']
                assert context['source']==dict(owner_work_id=identities['owner'],
                    step_binding=inputs[2]['binding'],result_binding=identities['root_np_result'])
                assert body['owner_work_id']==identities['owner'] and body['stage_origin']==identities['origin']
                assert body['work_resume_context'] is None
                if len(inputs)==4:
                    identities.update(case=context['case_id'],first_read=context['read_binding'],first_basis=context['basis_binding'])
                    assert not release.is_set() and body['peer_messages']==[]
                    assert context['read_from']['result_binding']==identities['root_np_result']
                    stall_entered.set()
                    assert allow_b.wait(60),'Initial stall claim was not inspected before the fixed method B reply'
                    raw=dict(task_progress=deepcopy(method_b))
                elif len(inputs)==5:
                    assert not release.is_set() and context['case_id']==identities['case']
                    assert context['read_binding']==identities['first_read']
                    assert body['peer_messages']==[]
                    raw=dict(task_progress=deepcopy(method_b))
                elif len(inputs)==6:
                    assert not release.is_set() and body['peer_messages']==[]
                    assert context['case_id']==identities['case'] and context['read_binding']!=identities['first_read']
                    assert context['basis_binding']!=identities['first_basis']
                    assert inputs[3]['binding'] in json.dumps(context['basis'])
                    identities['pause_step']=body['binding']
                    pause_value.update(action='pause',reason='办法B的梳理仍不足以确定主任务，改为明确保存已知、缺口与等待条件。',
                        known=[dict(text='现有题意和目录只能提供研究设计线索，尚无实际覆盖观测。',refs=['dataset'])],
                        gaps=['实际覆盖仍未知，最低交付与主任务尚未形成。'],
                        attempted_steps=[item['binding'] for item in inputs[:5]],
                        reopen_when='本人原观察协助请求的合法回信实际返回后，核对是否足以继续确定主任务。',
                        wait_for=dict(kind='peer',request_id=identities['request']),user_need=None)
                    raw=dict(stall_disposition=deepcopy(pause_value))
                else:
                    assert len(inputs)==7 and context['case_id']==identities['case']
                    message,=body['peer_messages']
                    assert message['message']['reply']==reply
                    assert message['request_id']==identities['request']
                    assert message['message_id'] in json.dumps(context['basis'])
                    raw=dict(business_decision=dict(initial_answer='结合实际观察回信核实目录解释边界，仍保留覆盖缺口。',
                        minimum_delivery='目录依据、解释限制与计算前未决条件。',assignments=[dict(task_ref='scope',role='data',
                            goal='核目录与观察意见支持的解释及仍缺实际观测的部分。',
                            completion_criteria='交有据说明，保留无法验证的覆盖条件。',refs=sorted(body['materials']),depends_on=[])]))
        elif slot=='observer':
            task=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert task['kind']=='assistance' and task['parent_task_id'] is None
            assert task['parent_origin']==dict(kind='owner_stage',owner_work_id=identities['owner'],
                step_binding=identities['ask_step'],stage_origin=identities['origin'])
            identities.update(helper=task['task_id'],request=task['request_id'])
            entered.set()
            assert release.wait(120), 'The actual sent helper was not released after the real pause was inspected'
            raw=deepcopy(reply)
        elif slot=='data':
            task=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert task['kind']=='primary' and json.loads(body['materials']['peer:'+identities['request']])==reply
            identities['primary']=task['task_id']
            raw=sample_reply('data','dataset')
        else:
            raise AssertionError('Unexpected producer in the same-owner stall lifecycle: '+slot)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    app=create_app()
    app.dependency_overrides[api.require_local_operator]=lambda:None
    base=f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            result=await client.request(method,base+suffix,**kwargs)
            assert result.status_code in (200,202),result.text
            return result.json()

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root,project)[3].as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            state=dispatch.status(db,version)
            current=owner.replay(db,version,identities['owner'])
            conversation=peer.view(db,version,identities['request']) if 'request' in identities else None
            known=owner.require_known_result(db,version,current['owner_work_id'],current['steps'][-1]['packet']['binding']) if current['steps'] and current['steps'][-1]['status']!='claimed' else None
            return state,current,conversation,known

    def receipts():
        with env.ws.connection(readonly=True) as db:
            return [dict(ticket=ticket,purpose=json.loads(grant)['purpose'],result=json.loads(result))
                for ticket,grant,result in db.execute('SELECT r.request_key,g.document,r.result FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]

    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET'))['review_version']
            payload=dict(review_version=version,allow_role_projection=True)
            original_job=await request('POST','/jobs',json=payload)
            try:
                assert await asyncio.to_thread(entered.wait,30),calls
                assert await asyncio.to_thread(stall_entered.wait,35),calls
                state,current,conversation,_=snapshot(version)
                assert len(current['steps'])==4 and current['steps'][3]['status']=='claimed'
                assert [item['status'] for item in current['steps'][:3]]==['accepted','accepted','no_progress']
                original=deepcopy(current['steps'][2])
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    root_known=owner.require_known_result(db,version,identities['owner'],original['packet']['binding'])
                assert root_known['raw']==dict(task_progress=progress) and root_known['status']=='no_progress'
                assert root_known['result_binding']==identities['root_np_result']
                assert root_known['safe_errors']==dict(issues=[dict(path=[],rule='unchanged_owner_step')])
                assert state['phase']=='preparing' and state['primary_publication'] is None
                assert all(item['kind']=='assistance' for item in state['tasks'].values())
                assert state['tasks'][identities['helper']]['state']=='dispatched' and not conversation['messages']
                assert not release.is_set() and not current['peer_messages']
                before=receipts()
                first_tickets={owner.ticket(item['packet']) for item in current['steps'][:3]}
                assert len(first_tickets)==3
                assert all(item['result']['status']=='returned' for item in before if item['ticket'] in first_tickets)
                assert next(item for item in before if item['ticket']==owner.ticket(original['packet']))['result']['understanding']==root_known['raw']
                # A fourth real claim exists before the first actual helper fact.
                # It is not a fake work-resume or a second owner identity.
                assert inputs[3]['stall_context']['case_id']==identities['case']
                assert inputs[3]['peer_messages']==[] and inputs[3]['work_resume_context'] is None
                stable=list(calls)
                await request('GET')
                assert (await request('POST','/jobs',json=payload))['job_id']==original_job['job_id']
                await asyncio.sleep(.5)
                assert calls==stable
                allow_b.set()
                deadline=monotonic()+40
                while monotonic()<deadline:
                    state,current,conversation,_=snapshot(version)
                    if current['state']=='paused':
                        break
                    await asyncio.sleep(.1)
                assert current['state']=='paused' and len(current['steps'])==6,current
                assert [item['status'] for item in current['steps']]==['accepted','accepted','no_progress','accepted','no_progress','accepted']
                assert current['steps'][2]==original
                method_b_attempt=deepcopy(current['steps'][3])
                second_np=deepcopy(current['steps'][4])
                assert method_b_attempt['raw']==second_np['raw']==dict(task_progress=method_b)
                assert second_np['safe_errors']==dict(issues=[dict(path=[],rule='unchanged_owner_step')])
                assert inputs[5]['stall_context']['case_id']==identities['case']
                assert inputs[5]['stall_context']['source']==inputs[3]['stall_context']['source']
                assert inputs[5]['stall_context']['read_from']['result_binding']==second_np['result_binding']
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    paused=stall.require_disposition(db,version,identities['owner'],identities['pause_step'])
                    assert summary._saved(db,version) is None
                paused=deepcopy(paused)
                assert paused['receipt']['value']==pause_value
                assert paused['receipt']['application']==dict(kind='stall_disposition',binding=paused['row']['binding'])
                assert paused['scope']=={key:inputs[5][key] for key in ('materials','source_versions','input_origins')}
                assert state['phase']=='preparing' and state['primary_publication'] is None
                assert not any(item['kind']=='primary' for item in state['tasks'].values())
                assert not release.is_set() and not conversation['messages']
                public_pause=await request('GET')
                (root.parent/'owner-stall-paused-public.json').write_text(json.dumps(public_pause,ensure_ascii=False,indent=2),encoding='utf8')
                assert public_pause['phase']=='preparing' and public_pause['summary'] is None
                assert not public_pause['can_start'] and not public_pause['can_prepare_plan']
                assert not project_closure.status(root,project)['closed']
                stable=list(calls)
                for _ in range(2):
                    await request('GET')
                    assert (await request('POST','/jobs',json=payload))['job_id']==original_job['job_id']
                await asyncio.sleep(.8)
                assert calls==stable, 'Pause must consume the producing packet basis instead of immediately rereading its old proposals'
                release.set()
                deadline,marker=monotonic()+50,None
                while monotonic()<deadline:
                    state,current,conversation,_=snapshot(version)
                    job,=worker.jobs(root,project)
                    observed=(state['head'],current['head'],job.state,job.stage)
                    if observed!=marker:
                        marker,deadline=observed,monotonic()+50
                    if job.state in ('completed','blocked','needs_reconciliation'):
                        break
                    await asyncio.sleep(.1)
                assert job.state=='completed',(job.state,job.reason,calls,current)
                assert current['state']=='completed' and len(current['steps'])==7
                assert current['steps'][2]==original and current['steps'][3]==method_b_attempt and current['steps'][4]==second_np
                assert conversation['answer']['reply']==reply
                message,=current['peer_messages']
                assert message==dict(request_id=identities['request'],message_id=conversation['answer']['message_id'])
                assert inputs[6]['stall_context']['case_id']==identities['case']
                assert inputs[6]['stall_context']['source']==inputs[3]['stall_context']['source']
                for index,step in enumerate(current['steps']):
                    assert step['packet']['parent_step_binding']==(current['steps'][index-1]['result_binding'] if index else None)
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    assert stall.require_disposition(db,version,identities['owner'],identities['pause_step'])==paused
                    for step in current['steps']:
                        assert owner.require_step(db,version,step['packet'],current=False)==step['packet']
                actual=receipts()
                assert len(actual)==len({item['ticket'] for item in actual})==10
                assert all(item['result']['status']=='returned' for item in actual)
                assert Counter(calls)==Counter(owner_work=8,observer=1,data=1)
                assert state['phase']=='primary_assigned' and state['tasks'][identities['primary']]['state']=='returned'
                public=await request('GET')
                (root.parent/'owner-stall-current-public.json').write_text(json.dumps(public,ensure_ascii=False,indent=2),encoding='utf8')
                assert public['summary']['next_step']=='wait_material' and not public['can_prepare_plan'] and not public['can_start']
                transport.verify_summary_completion(root,project,version,job.chain_id,public['summary_receipt'])
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                with env.ws.connection(readonly=True) as db:
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
                stable=list(calls)
                await request('GET')
                assert (await request('POST','/jobs',json=payload))['job_id']==original_job['job_id']
                await asyncio.sleep(.6)
                assert calls==stable
                report=dict(project=project,version=version,job=dict(job_id=job.job_id,state=job.state,reason=job.reason),
                    owner_work_id=current['owner_work_id'],stage_origin=current['stage_origin'],case_id=identities['case'],
                    no_progress_step=original['packet']['binding'],no_progress_result=original['result_binding'],
                    known_no_progress=root_known,method_b=method_b_attempt,second_np=second_np,paused=paused,
                    new_message=message,actual_helper_answer=conversation['answer'],receipts=actual,
                    calls=dict(Counter(calls)),owner_claim_count=len(current['steps']),
                    first_disposition_claim_before_any_new_observation=True,real_model_calls=0,formal_compute=0)
                (root.parent/'owner-stall-observation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
                print('OWNER_STALL '+json.dumps({key:value for key,value in report.items() if key not in (
                    'known_no_progress','method_b','second_np','paused','actual_helper_answer','receipts')},ensure_ascii=False))
            finally:
                allow_b.set()
                release.set()

    asyncio.run(run())
