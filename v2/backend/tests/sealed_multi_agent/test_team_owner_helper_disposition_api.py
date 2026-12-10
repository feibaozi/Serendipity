"""Fixed lawful helper Hold; a real owner-parent terminal needs a disposition source."""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic
import traceback

import httpx

from app.api import research_lab as api,research_role_transport as transport,research_team_worker as worker,research_team_tools as tools
from app.main import create_app
from app.research_lab import team_consultation as peer,team_dispatch as dispatch,team_owner_work as owner
from app.research_lab import team_rejection as rejection,team_stalled_review as stalled,project_closure
from app.research_lab import team_stalled_work as stalled_work,team_workspace as workspace
from app.research_lab import specialist_rounds
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env,ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_real_owner_helper_hold_reaches_stalled_owner_before_same_request_reassignment(env,monkeypatch):
    root=env.ws.root
    project=env.f.create('银行与科技同窗比较：先请同事核目录解释边界，再确定主任务及资料缺项。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='b'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    calls,lead_inputs,helper_inputs,repair_inputs,stalled_inputs,identities=[],[],[],[],[],{}
    disposition_entered,release_disposition=Event(),Event()
    ask=dict(role='observer',question='题意与目录是否足以证明实际同窗覆盖，应保留哪些解释限制？',
        decision_use='用于本轮主任务及最低交付的证据边界。',refs=['dataset'],continuation=None)
    progress=dict(summary='已核目录说明，实际覆盖仍缺直接依据。',evidence_refs=['dataset'],
        unresolved='目录并非实际观测，当前只能说明解释限制。',next_action='continue',
        approach='先梳理目录支持的字段与研究所需观测的区别。',decision_use='据此给负责人有据的边界意见。',wait_for=None)
    hold=dict(hold=True,reason='本人当前目录解释尚不能解决实际覆盖缺口，请保留原请求由负责人判断后继。',
        reopen_when='负责人形成可共享的不同办法或取得可核新意见后接回。')
    replacement=dict(action='replace_task',reason='保留原暂留，由另一职责复查目录能说明的边界。',
        new_task=dict(role='challenge',goal='独立复查原求助的目录解释与未被观测证实的部分。',
            completion_criteria='给出有出处的解释边界与未知部分。',refs=['dataset'],depends_on=[],
            approach='按目录声明与尚缺观测分别质疑，避免重复原处理步骤。',
            decision_use='帮助原负责人判断其原阶段交付的限制。'),redirects=[])
    peer_answer=dict(status='supported',finding='目录支持解释口径，未证明实际覆盖；应保留该缺项。',refs=['dataset'])
    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])
    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content']);calls.append(slot)
        if slot=='owner_work' and body['stage_origin']['stage']=='lead':
            lead_inputs.append(deepcopy(body))
            if len(lead_inputs)==1:
                identities.update(owner=body['owner_work_id'],ask_step=body['binding'],origin=deepcopy(body['stage_origin']))
                raw=dict(ask_role=deepcopy(ask))
            elif any(item['message'].get('reply') for item in body['peer_messages']):
                raw=dict(business_decision=dict(initial_answer='按原求助的新承办实际意见继续保留解释边界。',
                    minimum_delivery='目录依据与计算前未决材料。',assignments=[dict(task_ref='scope',role='data',
                        goal='核目录与同事意见支持的解释及实际观测缺项。',completion_criteria='保留引用和不能验证的部分。',
                        refs=sorted(body['materials']),depends_on=[])]))
            else:
                assert body['owner_work_id']==identities['owner'] and body['peer_messages']
                assert {item['request_id'] for item in body['peer_messages']}=={identities['rid']}
                raw=dict(task_progress=dict(summary='原请求尚无有效答复，待同一负责人判断本人暂留后的实际后继。',
                    evidence_refs=['dataset'],unresolved='目录并非实际覆盖观测，原协助事项尚待有据处置。',
                    next_action='wait',approach='保留原请求和真实暂留，不由本人另填答案或制造主任务。',
                    decision_use='实际收到同一请求的有效答复后再决定原阶段交付。',
                    wait_for=dict(kind='peer',request_id=identities['rid'])))
        elif slot=='observer':
            task=assignment(body);helper_inputs.append(deepcopy(body))
            assert task['kind']=='assistance' and task['parent_task_id'] is None
            assert task['parent_origin']==dict(kind='owner_stage',owner_work_id=identities['owner'],
                step_binding=identities['ask_step'],stage_origin=identities['origin'])
            identities.setdefault('helper',task['task_id']);identities.setdefault('rid',task['request_id'])
            assert len(helper_inputs)<=2 and task['task_id']==identities['helper']
            assert dispatch.TaskProgress.model_validate(progress).model_dump()==progress
            raw=dict(task_progress=deepcopy(progress))
        elif slot=='repair_observer':
            repair_inputs.append(deepcopy(body))
            assert body['stage']=='task_action' and body['evidence']['kind']=='assistance'
            assert body['evidence']['action_kind']=='task_progress' and body['evidence']['parent_task_id'] is None
            assert body['evidence']['task_id']==identities['helper']
            raw=deepcopy(hold)
        elif slot=='owner_work' and body['stage_origin']['stage']=='stalled_review':
            stalled_inputs.append(deepcopy(body))
            business=body['current_business_request']
            assert business['task_kind']=='assistance' and business['action_kind']=='task_progress'
            assert business['source']['stage']=='task_action' and business['source']['terminal_status']=='hold'
            assert business['minimum_delivery'] is None
            context=business['peer_context']
            assert context['protocol']=='owner_helper_parent_v1' and context['request_id']==identities['rid']
            assert context['helper_task_id']==identities['helper'] and context['parent_ask']['ask_role']==ask
            assert context['parent_origin']==dict(kind='owner_stage',owner_work_id=identities['owner'],
                step_binding=identities['ask_step'],stage_origin=identities['origin'])
            assert context['terminal']['hold_opinion']=={key:hold[key] for key in ('reason','reopen_when')}
            if len(stalled_inputs)==1:
                identities['stalled_owner']=body['owner_work_id']
                raw=dict(task_progress=dict(summary='已读原求助与本人暂留，准备以不同职责保持同一请求接续。',
                    evidence_refs=['dataset'],unresolved='实际覆盖仍未被观测，改派不能代替观测证据。',
                    next_action='continue',approach='先核原求助范围及暂留条件，再由明确新职责复查解释边界。',
                    decision_use='判断同一协助请求后继及共享范围。',wait_for=None))
            else:
                assert len(stalled_inputs)==2 and body['owner_work_id']==identities['stalled_owner']
                disposition_entered.set()
                # The outer test diagnoses inactivity and always releases in
                # finally. A test watchdog must not turn this lawful reply into
                # a transport exception/unknown ticket.
                release_disposition.wait()
                raw=dict(business_decision=deepcopy(replacement))
        elif slot=='challenge':
            task=assignment(body)
            assert task['request_id']==identities['rid'] and task['task_id']!=identities['helper']
            assert task['parent_task_id'] is None and task['parent_origin']==dict(kind='owner_stage',
                owner_work_id=identities['owner'],step_binding=identities['ask_step'],stage_origin=identities['origin'])
            identities['new_helper']=task['task_id']
            raw=deepcopy(peer_answer)
        elif slot=='data':raw=sample_reply('data','dataset')
        elif slot=='owner_work' and body['stage_origin']['stage']=='summary':
            raw=dict(business_decision=answer(body['current_business_request']['evidence'],'wait_material'))
        else:raise AssertionError('Unexpected fixed supplier '+slot)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    def record_database_failure(method):
        def call(provider, *args, **kwargs):
            try:
                return method(provider, *args, **kwargs)
            except sqlite3.OperationalError:
                with (root.parent / 'transport-database-errors.log').open('a', encoding='utf8') as log:
                    traceback.print_exc(file=log)
                raise
        return call
    for method_name in ('owner_work', 'role'):
        monkeypatch.setattr(transport._Provider, method_name,
                           record_database_failure(getattr(transport._Provider, method_name)))
    app=create_app();app.dependency_overrides[api.require_local_operator]=lambda:None
    base=f'/api/v2/research-lab/projects/{project}/team-review'
    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            response=await client.request(method,base+suffix,**kwargs)
            assert response.status_code in (200,202),response.text
            return response.json()
    def snapshot(version):
        with specialist_rounds.read_snapshot(worker.review.context(root,project)[3]) as db:
            state=dispatch.status(db,version)
            current=owner.replay(db,version,identities['owner']) if 'owner' in identities else None
            conversation=peer.view(db,version,identities['rid']) if 'rid' in identities else None
            rows=dispatch._history(db,version)
            terminals=peer.pending_owner_terminals(db,version)
            sources=stalled.pending_sources(db,version)
            return state,current,conversation,rows,terminals,sources
    def activity():
        actual={}
        for path in sorted(root.glob('*.sqlite')):
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
                tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                observed={}
                for table in ('specialist_rounds','model_grants','model_receipts'):
                    if table in tables:
                        observed[table]=db.execute('SELECT count(*),max(rowid) FROM '+table).fetchone()
                if 'model_receipts' in tables:
                    observed['receipt_results']=seal(list(db.execute('SELECT request_key,result FROM model_receipts ORDER BY rowid')))
                actual[path.name]=observed
        return actual
    def diagnostic(stage,observed,state=None,current=None):
        value=dict(stage=stage,activity=observed,calls=list(calls),state=state,owner=current,
            disposition_entered=disposition_entered.is_set(),disposition_released=release_disposition.is_set())
        (root.parent/'owner-helper-disposition-wait-diagnostic.json').write_text(
            json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')
    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET'))['review_version']
            payload=dict(review_version=version,allow_role_projection=True)
            original_job=await request('POST','/jobs',json=payload)
            try:
                deadline,marker=monotonic()+180,None
                while not disposition_entered.is_set():
                    observed=activity()
                    if observed!=marker:marker,deadline=observed,monotonic()+180
                    if monotonic()>=deadline:
                        diagnostic('await_actual_disposition_request',observed)
                        raise AssertionError('No actual journal or receipt progress while awaiting disposition')
                    await asyncio.sleep(.2)
                deadline,marker=monotonic()+180,None
                while True:
                    state,current,conversation,rows,terminals,sources=snapshot(version)
                    if terminals and current['state']=='waiting' and any(
                        any(message['message_id']==terminals[0]['message_id'] for message in step['packet']['peer_messages'])
                        for step in current['steps'] if step['status']=='accepted'):
                        break
                    observed=activity()
                    if observed!=marker:marker,deadline=observed,monotonic()+180
                    if monotonic()>=deadline:
                        diagnostic('await_original_owner_terminal_wait',observed,state,current)
                        raise AssertionError('No actual progress while the original owner has not yet seen its terminal')
                    await asyncio.sleep(.1)
                assert terminals and current['state']=='waiting',calls
                terminal,=terminals
                terminal=deepcopy(terminal)
                helper=deepcopy(state['tasks'][identities['helper']])
                assert helper['state']=='failed' and helper['work_id'] is None
                assert terminal['status']=='hold' and terminal['hold_opinion']=={key:hold[key] for key in ('reason','reopen_when')}
                source=dict(stage=terminal['family']['stage'],request_binding=terminal['family']['request_binding'],
                    terminal_result_binding=terminal['result_binding'],terminal_status=terminal['status'])
                original_owner_steps=deepcopy(current['steps'])
                original_request={key:deepcopy(conversation[key]) for key in ('task_id','parent_origin','parent_task_id',
                    'parent_binding','request','materials','material_versions','request_binding')}
                original_messages=deepcopy(conversation['messages'])
                with closing(sqlite3.connect(worker.review.context(root,project)[3].as_uri()+'?mode=ro',uri=True)) as db:
                    family=rejection.replay(db,version,source['stage'],source['request_binding'])
                    assert family['status']=='hold' and family['result']['raw']==hold
                    assert family['origin']['kind']=='assistance' and family['origin']['action_kind']=='task_progress'
                    assert family['origin']['parent_origin']==helper['parent_origin']
                    original_family=deepcopy(family)
                    actual_terminal=peer.require_repair_terminal(db,version,identities['rid'],terminal['message_id'])
                stable=list(calls)
                await request('GET')
                assert (await request('POST','/jobs',json=payload))['job_id']==original_job['job_id']
                await asyncio.sleep(.6)
                assert calls==stable and not release_disposition.is_set()
                release_disposition.set()
                deadline,marker=monotonic()+180,None
                while True:
                    state,current,conversation,rows,terminals,sources=snapshot(version)
                    job,=worker.jobs(root,project)
                    observed=activity()
                    if observed!=marker:marker,deadline=observed,monotonic()+180
                    if job.state in ('completed','blocked','needs_reconciliation'):break
                    if monotonic()>=deadline:
                        diagnostic('await_normal_job_terminal',observed,state,current)
                        raise AssertionError('No actual journal or receipt progress while awaiting normal completion')
                    await asyncio.sleep(.1)
                assert job.state=='completed',(job.state,job.reason,calls)
                assert len(stalled_inputs)==2 and len(helper_inputs)==2 and len(repair_inputs)==1
                assert current['state']=='completed' and current['steps'][:len(original_owner_steps)]==original_owner_steps
                assert not terminals and not sources
                assert conversation['messages'][:len(original_messages)]==original_messages
                assert {key:conversation[key] for key in original_request}==original_request
                replacement_message,=[item for item in conversation['messages'] if item['op']=='reassignment']
                assert replacement_message['request_id']==identities['rid']
                assert replacement_message['old_helper_task_id']==identities['helper']
                assert replacement_message['new_helper_task_id']==identities['new_helper']
                assert replacement_message['decision']==replacement and conversation['active_task_id']==identities['new_helper']
                assert conversation['answer']['task_id']==identities['new_helper'] and conversation['answer']['reply']==peer_answer
                assert set(conversation['assignees'])=={identities['helper'],identities['new_helper']}
                old=state['tasks'][identities['helper']];new=state['tasks'][identities['new_helper']]
                assert old['state']=='stopped' and old['work_id'] is None and old['binding']==helper['binding']
                assert old['replaced_by']==new['task_id'] and new['predecessor_task_id']==old['task_id']
                assert new['kind']=='assistance' and new['state']=='returned' and new['work_id']==conversation['answer']['work_id']
                assert new['parent_origin']==helper['parent_origin'] and new['parent_task_id'] is None
                assert new['request_id']==identities['rid']
                with closing(sqlite3.connect(worker.review.context(root,project)[3].as_uri()+'?mode=ro',uri=True)) as db:
                    assert rejection.replay(db,version,source['stage'],source['request_binding'])==original_family
                    assert peer.require_repair_terminal(db,version,identities['rid'],terminal['message_id'])==actual_terminal
                    resolution=peer.require_terminal_resolution(db,version,identities['rid'],terminal['message_id'])
                    successor=dispatch.require_assistance_successor(db,version,new['task_id'])
                    assert resolution['application']==dict(kind='assistance_replaced',binding=successor['binding'])
                    assert resolution['control_message_id']==replacement_message['message_id']
                    proof=stalled_work.require_owner_review(db,version,resolution['source_binding'],resolution['owner_result_binding'])
                    assert proof['decision']==replacement and proof['application']==resolution['application']
                    assert proof['receipt']['owner_work_id']==identities['stalled_owner']
                    assert new['creator_application']==successor['binding'] and successor['event']['creator']['effective_origin']=='owner_work'
                    assert successor['event']['creator']['source']==source
                    assert successor['event']['creator']['source_binding']==resolution['source_binding']
                    assert successor['event']['creator']['owner_result_binding']==resolution['owner_result_binding']
                    assert peer.require_assignee(db,version,identities['rid'],old['task_id'],current=False)['origin_kind']=='request'
                    assert peer.require_assignee(db,version,identities['rid'],new['task_id'],current=True)['origin_kind']=='owner_reassignment'
                    notebook=workspace.view(db,state['notebook'])
                    actual_work=notebook['work'][new['work_id']]
                    assert actual_work['raw']['receipt']['raw']==peer_answer
                    control=peer.require_owner_message(db,version,identities['owner'],identities['rid'],replacement_message['message_id'])
                    assert control['kind']=='owner_control' and control['source_scope']==dict(materials={},source_versions={})
                    assert control['producer_scope']==proof['input_scope']
                    assert dict(request_id=identities['rid'],message_id=replacement_message['message_id']) in current['peer_messages']
                new_sent,=[row for row in rows if row['event']['op']=='dispatch' and row['event']['task_id']==new['task_id']]
                new_assignment=json.loads(new_sent['event']['task']['assignment'])
                assert new_assignment['goal']==replacement['new_task']['goal']
                assert new_assignment['completion_criteria']==replacement['new_task']['completion_criteria']
                assert json.loads(new_assignment['assignment'])==dict(replacement['new_task'],reason=replacement['reason'])
                for ref,value in proof['input_scope']['materials'].items():
                    assert new_sent['event']['task']['materials'][ref]==value
                    assert new_sent['event']['source_versions'][ref]==proof['input_scope']['source_versions'][ref]
                assert new['successor_spec']['refs']==['dataset']
                assert any(item['message']['op']=='reassignment' for packet in lead_inputs for item in packet['peer_messages'])
                assert lead_inputs[-1]['peer_messages'][-1]['message']['reply']==peer_answer
                with env.ws.connection(readonly=True) as db:
                    receipts=[dict(ticket=ticket,grant=json.loads(grant),result=json.loads(result)) for ticket,grant,result in
                        db.execute('SELECT r.request_key,g.document,r.result FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
                assert len(receipts)==len({item['ticket'] for item in receipts})
                assert all(item['result']['status']=='returned' for item in receipts)
                actual_ticket=transport.task_ticket(project,version,new_sent['event']['request'])
                actual_paid,=[item for item in receipts if item['ticket']==actual_ticket]
                assert actual_paid['result']['understanding']==peer_answer
                assert actual_paid['grant']['packet_hash']==seal(tools.messages('challenge',new_sent['event']['request']))
                transport.verify_owner_work_completion(root,project,version,job.chain_id,proof['receipt'])
                public=await request('GET')
                assert public['summary']['next_step']=='wait_material' and not public.get('owner_helper_terminals')
                assert not public['can_start'] and not public['can_prepare_plan']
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
                    owner_work_id=identities['owner'],stalled_owner_work_id=identities['stalled_owner'],source=source,
                    helper_task_id=identities['helper'],new_helper_task_id=identities['new_helper'],request_id=identities['rid'],
                    terminal=terminal,actual_terminal=actual_terminal,task_action_family=original_family,
                    original_owner_steps=original_owner_steps,owner=current,original_request=original_request,
                    dispatch_prefix=rows,conversation=conversation,resolution=resolution,successor=successor,stalled_proof=proof,
                    pending_sources=sources,stalled_inputs=stalled_inputs,lead_inputs=lead_inputs,helper_inputs=helper_inputs,
                    repair_inputs=repair_inputs,receipts=receipts,calls=dict(Counter(calls)),unknowns=0,
                    formal_compute=0,real_model_calls=0,fixture_kind='Fixed legal repeated progress/Hold and explicit role-selected replacement; not natural autonomous difficulty')
                (root.parent/'owner-helper-disposition-observation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
                (root.parent/'owner-helper-disposition-current-public.json').write_text(json.dumps(public,ensure_ascii=False,indent=2),encoding='utf8')
                print('OWNER_HELPER_DISPOSITION '+json.dumps(dict(project=project,version=version,job=report['job'],
                    terminal_message=terminal['message_id'],terminal_result=terminal['result_binding'],
                    calls=report['calls'],returned=len(receipts),resolution=resolution),ensure_ascii=False))
            finally:
                release_disposition.set()
    asyncio.run(run())
