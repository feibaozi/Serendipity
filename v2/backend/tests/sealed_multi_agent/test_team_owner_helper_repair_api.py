"""Fixed legal owner-helper progress; a known business failure must reach its author."""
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

from app.api import research_lab as api,research_role_transport as transport,research_team_worker as worker,research_team_tools as tools
from app.main import create_app
from app.research_lab import project_closure,team_consultation as peer,team_dispatch as dispatch
from app.research_lab import team_owner_work as owner,team_rejection as rejection,team_workspace as workspace
from app.research_lab import team_action_repair as action_repair,specialist_rounds
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env,ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_owner_helper_legal_progress_failure_returns_to_its_author_while_owner_waits_for_same_request(env,monkeypatch):
    root=env.ws.root
    project=env.f.create('银行与科技同窗比较：先请同事核目录解释边界，再确定主任务及资料缺项。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='b'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    calls,owners,helpers,repairs,identities=[],[],[],[],{}
    repair_entered,release_repair=Event(),Event()
    ask=dict(role='observer',question='题意与目录是否足以证明实际同窗覆盖，应保留哪些解释限制？',
        decision_use='用于本轮主任务及最低交付的证据边界。',refs=['dataset'],continuation=None)
    progress=dict(summary='已核目录说明，实际覆盖仍缺直接依据。',evidence_refs=['dataset'],
        unresolved='目录并非实际观测，当前只能说明解释限制。',next_action='continue',
        approach='先梳理目录支持的字段与研究所需观测的区别。',decision_use='据此给负责人有据的边界意见。',wait_for=None)
    corrected=dict(summary='原进度重复，改为逐项列明目录能支持与不能支持的说明后交件。',evidence_refs=['dataset'],
        unresolved='实际覆盖仍无直接观测，不改变该缺口。',next_action='continue',
        approach='按目录声明与实际观测分别核对，只提交解释边界，不重复等待。',
        decision_use='给负责人明确可用说明与未决条件，支持其自行确定主任务。',wait_for=None)
    final_reply=dict(status='supported',finding='题意与目录仅提供设计线索，不能证明实际覆盖；应保留该缺项并另核实际观测。',refs=['dataset'])

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='owner_work' and body['stage_origin']['stage']=='lead':
            owners.append(deepcopy(body))
            if len(owners)==1:
                identities.update(owner=body['owner_work_id'],origin=deepcopy(body['stage_origin']),ask_step=body['binding'])
                raw=dict(ask_role=deepcopy(ask))
            elif len(owners)==2:
                message,=body['peer_messages']
                assert message['request_id']==identities['request'] and message['message']['op']=='failure'
                assert message['owner_step_binding']==identities['ask_step']
                identities['failure_message']=message['message_id']
                identities['failure_projection']=deepcopy(message)
                raw=dict(task_progress=dict(summary='已收该协助步骤的已知失败，等待原协助者按原请求补正。',evidence_refs=['dataset'],
                    unresolved='同一请求尚无有效PeerAnswer，不能据此跳到业务决定。',next_action='wait',
                    approach='接回原协助步骤的本人补正和实际答复，不改题、不换角色代答。',
                    decision_use='待同一请求有效回信后再确定主任务。',wait_for=dict(kind='peer',request_id=identities['request'])))
            else:
                assert len(owners)==3 and body['owner_work_id']==identities['owner']
                message=body['peer_messages'][-1]
                assert message['request_id']==identities['request'] and message['message']['reply']==final_reply
                raw=dict(business_decision=dict(initial_answer='按同一协助请求的实际回信保留解释边界。',
                    minimum_delivery='目录依据与计算前未决材料。',assignments=[dict(task_ref='scope',role='data',
                        goal='核目录与同事意见支持的解释及实际观测缺项。',completion_criteria='保留引用和不能验证的部分。',
                        refs=sorted(body['materials']),depends_on=[])]))
        elif slot=='observer':
            task=assignment(body)
            assert task['kind']=='assistance' and task['parent_task_id'] is None
            assert task['parent_origin']==dict(kind='owner_stage',owner_work_id=identities['owner'],
                step_binding=identities['ask_step'],stage_origin=identities['origin'])
            identities.setdefault('helper',task['task_id'])
            identities.setdefault('request',task['request_id'])
            assert task['task_id']==identities['helper'] and task['request_id']==identities['request']
            helpers.append(deepcopy(body))
            if len(helpers)<=2:
                assert dispatch.TaskProgress.model_validate(progress).model_dump()==progress
                if len(helpers)==2:
                    assert task['progress']==progress and task['progress_binding']
                raw=dict(task_progress=deepcopy(progress))
            else:
                assert len(helpers)==3
                assert task['progress']==corrected
                # A normal final PeerAnswer on the original helper's new role
                # step; do not relabel this supplier reply as a repair answer.
                raw=deepcopy(final_reply)
        elif slot=='repair_observer':
            repairs.append(deepcopy(body))
            assert body['stage']=='task_action' and body['evidence']['action_kind']=='task_progress'
            assert body['evidence']['task_id']==identities['helper'] and body['evidence']['kind']=='assistance'
            assert body['evidence']['protocol']=='team_role_origin_v2'
            assert body['evidence']['parent_origin']==dict(kind='owner_stage',owner_work_id=identities['owner'],
                step_binding=identities['ask_step'],stage_origin=identities['origin'])
            assert body['evidence']['parent_task_id'] is None
            repair_entered.set()
            assert release_repair.wait(60),'The actual action repair was not released after inspecting the original owner wait'
            raw=dict(task_progress=deepcopy(corrected))
        elif slot=='data':
            raw=sample_reply('data','dataset')
        elif slot=='owner_work' and body['stage_origin']['stage']=='summary':
            raw=dict(business_decision=answer(body['current_business_request']['evidence'],'wait_material'))
        else:
            raise AssertionError('Unexpected producer in the owner-helper repair probe: '+slot)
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
            rows=dispatch._history(db,version)
            return state,current,conversation,rows

    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET'))['review_version']
            payload=dict(review_version=version,allow_role_projection=True)
            original_job=await request('POST','/jobs',json=payload)
            try:
                assert await asyncio.to_thread(repair_entered.wait,35),calls
                deadline=monotonic()+35
                while monotonic()<deadline:
                    state,current,conversation,rows=snapshot(version)
                    if len(current['steps'])>=2 and current['steps'][1]['status']=='accepted':
                        break
                    await asyncio.sleep(.1)
                assert len(current['steps'])==2 and current['steps'][1]['status']=='accepted',calls
                waiting=deepcopy(current['steps'][1])
                assert waiting['receipt']['value']['wait_for']==dict(kind='peer',request_id=identities['request'])
                assert waiting['packet']['peer_messages']==[identities['failure_projection']]
                assert waiting['packet']['peer_messages'][0]['message_id']==identities['failure_message']
                helper=state['tasks'][identities['helper']]
                assert helper['state']=='failed' and helper['work_id'] is None
                original_failure,=[item for item in conversation['messages'] if item['op']=='failure']
                original_failure=deepcopy(original_failure)
                assert original_failure['protocol']=='owner_helper_failure_v2'
                assert original_failure['failure_code']=='helper_reply_rejected'
                original_failed,=[row for row in rows if row['event']['op']=='collect' and row['event']['task_id']==helper['task_id']
                    and row['event'].get('rejected_reply')==dict(task_progress=progress)]
                original_failed=deepcopy(original_failed)
                original_scope={key:deepcopy(waiting['packet'][key]) for key in ('materials','source_versions','input_origins')}
                stable=list(calls)
                await request('GET')
                assert (await request('POST','/jobs',json=payload))['job_id']==original_job['job_id']
                await asyncio.sleep(.6)
                assert calls==stable and not release_repair.is_set()
                release_repair.set()
                deadline,marker=monotonic()+50,None
                while monotonic()<deadline:
                    state,current,conversation,rows=snapshot(version)
                    job,=worker.jobs(root,project)
                    observed=(state['head'],current['head'],job.state,job.stage)
                    if observed!=marker:
                        marker,deadline=observed,monotonic()+50
                    if job.state in ('completed','blocked','needs_reconciliation'):
                        break
                    await asyncio.sleep(.1)
                assert job.state=='completed',(job.state,job.reason,calls)
                helper=state['tasks'][identities['helper']]
                assert helper['state']=='returned' and helper['work_id']
                assert len(helpers)==3 and len(repairs)==1 and len(owners)==3
                assert current['state']=='completed' and current['steps'][1]==waiting
                assert owners[2]['peer_messages'][0]==identities['failure_projection']
                assert conversation['messages'][0]==original_failure
                assert conversation['answer']['reply']==final_reply and conversation['answer']['task_id']==helper['task_id']
                assert conversation['answer']['work_id']==helper['work_id']
                sent=[row for row in rows if row['event']['op']=='dispatch' and row['event']['task_id']==helper['task_id']]
                checkpoint=[row for row in rows if row['event']['op']=='checkpoint' and row['event']['task_id']==helper['task_id']]
                failed=[row for row in rows if row['event']['op']=='collect' and row['event']['task_id']==helper['task_id']
                    and row['event'].get('rejected_reply')==dict(task_progress=progress)]
                assert len(sent)==3 and len({item['event']['request']['binding'] for item in sent})==3
                assert len(checkpoint)==2 and failed==[original_failed]
                assert checkpoint[0]['event']['binding']==sent[0]['event']['request']['binding']
                assert checkpoint[1]['event']['progress']==corrected
                assert failed[0]['event']['binding']==sent[1]['event']['request']['binding']
                assert dispatch.TaskProgress.model_validate(failed[0]['event']['rejected_reply']['task_progress']).model_dump()==progress
                assert original_failure['binding']==sent[1]['event']['request']['binding']
                assert original_failure['message_id']==identities['failure_message']
                origin_ticket=transport.task_ticket(project,version,sent[1]['event']['request'])
                action_receipt=checkpoint[1]['event']['action_receipt']
                assert action_receipt['task_id']==helper['task_id'] and action_receipt['action_kind']=='task_progress'
                assert action_receipt['origin_ticket']==origin_ticket and action_receipt['producer']['slot']=='repair_observer'
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    family=rejection.replay(db,version,'task_action',origin_ticket)
                    assert family['status']=='accepted' and family['result']['raw']==dict(task_progress=corrected)
                    assert family['origin']['protocol']=='team_role_origin_v2'
                    assert family['origin']['parent_origin']==helper['parent_origin'] and family['origin']['parent_task_id'] is None
                    application=action_repair.require_application(db,version,action_receipt,corrected)
                    assert application['application']==dict(kind='checkpoint',binding=checkpoint[1]['binding'],
                        progress_binding=checkpoint[1]['event']['progress_binding'])
                    notebook=workspace.view(db,state['notebook'])
                    work=notebook['work'][helper['work_id']]
                    assert work['raw']['receipt']['raw']==final_reply and work['raw']['proposal']==final_reply
                    assert work['raw']['request_binding']==sent[2]['event']['request']['binding']
                    assert work['raw']['wire_hash']==seal(sent[2]['event']['request']['messages'])
                    assert owner.require_step(db,version,waiting['packet'],current=False)==waiting['packet']
                    assert owner.require_input_scope(db,version,waiting['packet'])==original_scope
                    progress_row,=[row for row in specialist_rounds.history(db,workspace._subject(state['notebook']))
                        if row['binding']==checkpoint[1]['event']['progress_binding']]
                    assert progress_row['event']['action_receipt']==action_receipt and progress_row['event']['progress']==corrected
                begin,=[row for row in rows if row['event']['op']=='action_repair_begin'
                    and row['event']['task_id']==helper['task_id']]
                final_collect,=[row for row in rows if row['event']['op']=='collect' and row['event'].get('work_id')==helper['work_id']]
                ordering=[next(index for index,row in enumerate(rows) if row['binding']==item['binding'])
                    for item in (original_failed,begin,checkpoint[1],sent[2],final_collect)]
                assert ordering==sorted(ordering) and len(set(ordering))==5
                with env.ws.connection(readonly=True) as db:
                    receipts=[dict(ticket=ticket,purpose=json.loads(grant)['purpose'],grant=json.loads(grant),result=json.loads(result))
                        for ticket,grant,result in db.execute('SELECT r.request_key,g.document,r.result FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
                assert len(receipts)==len({item['ticket'] for item in receipts})==9
                assert all(item['result']['status']=='returned' for item in receipts)
                assert Counter(calls)==Counter(owner_work=4,observer=3,repair_observer=1,data=1)
                source_paid,=[item for item in receipts if item['ticket']==origin_ticket]
                assert source_paid['result']['understanding']==dict(task_progress=progress)
                actual_wire=tools.messages('observer',sent[1]['event']['request'])
                assert source_paid['grant']['packet_hash']==seal(actual_wire)
                repair_paid,=[item for item in receipts if item['ticket']==action_receipt['producer']['ticket']]
                assert repair_paid['purpose']=='precompute_team:repair_observer'
                assert repair_paid['result']['understanding']==dict(task_progress=corrected)
                final_ticket=transport.task_ticket(project,version,sent[2]['event']['request'])
                final_paid,=[item for item in receipts if item['ticket']==final_ticket]
                assert final_paid['purpose']=='precompute_team:observer' and final_paid['result']['understanding']==final_reply
                assert final_ticket!=repair_paid['ticket']!=origin_ticket
                assert final_paid['grant']['packet_hash']==seal(tools.messages('observer',sent[2]['event']['request']))
                transport.verify_action_repair_completion(root,project,version,job.chain_id,action_receipt,corrected)
                public=await request('GET')
                (root.parent/'owner-helper-repair-current-public.json').write_text(json.dumps(public,ensure_ascii=False,indent=2),encoding='utf8')
                assert public['summary']['next_step']=='wait_material' and not public['can_start'] and not public['can_prepare_plan']
                transport.verify_summary_completion(root,project,version,job.chain_id,public['summary_receipt'])
                stable=list(calls)
                for _ in range(2):
                    assert (await request('GET'))['summary_receipt']==public['summary_receipt']
                    assert (await request('POST','/jobs',json=payload))['job_id']==original_job['job_id']
                await asyncio.sleep(.6)
                assert calls==stable
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                report=dict(project=project,version=version,job=dict(job_id=job.job_id,state=job.state,reason=job.reason),
                    owner_work_id=identities['owner'],helper_task_id=helper['task_id'],parent_origin=helper['parent_origin'],
                    request_id=identities['request'],failure=original_failure,failed_collect=original_failed,origin_ticket=origin_ticket,
                    source_paid=source_paid,task_action_family=family,action_receipt=action_receipt,action_application=application,
                    repair_paid=repair_paid,final_paid=final_paid,actual_final_message=conversation['answer'],owner_wait_step=waiting,
                    dispatch_prefix=rows,actual_peer_packet=sent[1]['event']['peer_packet'],actual_failed_step_wire=actual_wire,
                    receipts=receipts,calls=dict(Counter(calls)),repair_call_count=len(repairs),real_model_calls=0,formal_compute=0,
                    fixture_kind='Fixed legal same-progress business rejection on an actual owner-stage helper; not natural autonomous difficulty')
                (root.parent/'owner-helper-repair-observation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
                print('OWNER_HELPER_REPAIR '+json.dumps({key:report[key] for key in ('project','version','job','owner_work_id','helper_task_id','parent_origin','request_id','origin_ticket','calls','repair_call_count','real_model_calls','formal_compute')},ensure_ascii=False))
            finally:
                release_repair.set()

    asyncio.run(run())
