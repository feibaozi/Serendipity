"""Fixed legal progress repetition; actual action Hold and bare lead decision wire.

This is an intentional engineering protocol fixture, not autonomous research.
The earlier unexecuted out-of-scope-reference draft was never run.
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
from app.research_lab import project_closure, team_dispatch as dispatch, team_owner_work as owner
from app.research_lab import team_rejection as rejection, team_stalled_work as stalled_owner, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_first_stalled_review_wire_declares_continuous_owner_actions_after_a_real_terminal(env, monkeypatch):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：核登记目录口径，保留限制与独立材料意见。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    review_entered,release_review=Event(),Event()
    calls,inputs,identities,originals,data_inputs,method_inputs=[],[],{},[],[],[]
    progress=dict(summary='已核目录说明，实际覆盖仍缺直接依据。',evidence_refs=['dataset'],
        unresolved='尚无实际覆盖观测，需保留解释限制。',next_action='continue',
        approach='先梳理目录支持的口径，再确定未决材料。',decision_use='用于形成有据口径和缺项交付。',wait_for=None)
    hold=dict(hold=True,reason='重复进度没有增加已核依据或不同办法，暂留该动作，请负责人决定此分支如何处置。',
        reopen_when='取得可核的新依据或明确不同的接续安排后再处理。')
    owner_progress=dict(summary='已接原角色合法动作的停滞事实，先核可换的核对办法。',evidence_refs=['dataset'],
        unresolved='原目录核查尚无正式成果，需明确后继与未派方法任务的接续。',next_action='continue',
        approach='先请独立观察职责核证据边界，再由本人明确后继任务和必要重连。',
        decision_use='据此决定是否以及怎样安排新任务，并保留原停滞记录。',wait_for=None)
    owner_question='在只有目录及原动作停滞时，接续核对任务应保留哪些证据边界？'
    owner_use='用于明确新任务办法及未派方法任务应接收的实际成果。'
    helper_reply=dict(status='supported',finding='目录只能支持解释边界；新核对须区分目录声明与实际观测，并把缺口交方法任务保留。',refs=['dataset'])
    replacement={}

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='owner_work' and body['stage_origin']['stage']=='lead':
            raw=dict(business_decision=dict(initial_answer='目录口径与材料留存独立核查。',
                minimum_delivery='有据口径、适用限制及独立留存意见。',assignments=[dict(task_ref=role,role=role,
                    goal='核已审目录支持的'+role+'边界。',completion_criteria='保留实际依据和未决项。',
                    refs=['dataset'],depends_on=['data'] if role=='method' else []) for role in ('data','method','custodian')]))
        elif slot=='data':
            task=assignment(body)
            data_inputs.append(deepcopy(body))
            if len(data_inputs)<=2:
                identities.setdefault('data',task['task_id'])
                assert task['task_id']==identities['data']
                assert dispatch.TaskProgress.model_validate(progress).model_dump()==progress
                if len(data_inputs)==2:
                    assert task['progress']==progress and task['progress_binding']
                raw=dict(task_progress=deepcopy(progress))
                originals.append(deepcopy(raw))
            else:
                assert len(data_inputs)==3 and task['task_id']!=identities['data']
                identities['successor']=task['task_id']
                assert task['predecessor_task_id']==identities['data'] and task['creator_application']
                assert task['successor_spec']==replacement['new_task'] and task['successor_spec']['refs']==['dataset']
                assert json.loads(body['materials']['peer:'+identities['request']])==helper_reply
                assert replacement['new_task']['approach'] in json.dumps(body,ensure_ascii=False)
                assert replacement['new_task']['decision_use'] in json.dumps(body,ensure_ascii=False)
                assert set(inputs[-1]['body']['materials'])<=body['materials'].keys()
                assert all(body['materials'][ref]==value for ref,value in inputs[-1]['body']['materials'].items())
                raw=sample_reply('data','dataset')
                raw['limits'][0].update(text='依目录与实际观察回信核对解释边界，实际观测仍缺。',refs=['dataset','peer:'+identities['request']])
        elif slot=='custodian':
            identities['custodian']=assignment(body)['task_id']
            raw=sample_reply('custodian','dataset')
        elif slot=='repair_data':
            assert body['stage']=='task_action' and body['evidence']['task_id']==identities['data']
            assert body['evidence']['kind']=='primary' and body['evidence']['action_kind']=='task_progress'
            assert body['safe_errors']['issues']==[dict(path=[],rule='contract_rule')]
            raw=deepcopy(hold)
        elif slot=='owner_work' and body['stage_origin']['stage']=='stalled_review':
            business=body['current_business_request']
            assert business['source']['stage']=='task_action' and business['source']['terminal_status']=='hold'
            assert business['task_kind']=='primary' and business['action_kind']=='task_progress'
            task,=[item for item in business['tasks'] if item['source_task']]
            assert task['task_id']==identities['data'] and task['state']=='failed' and task['returned'] is None
            schema=json.loads(messages[0]['content'].rsplit('\nJSON Schema: ',1)[1])
            if not inputs:
                identities.update(owner=body['owner_work_id'],origin=deepcopy(body['stage_origin']),activation=deepcopy(body['activation']))
                raw=dict(task_progress=deepcopy(owner_progress))
            elif len(inputs)==1:
                assert body['owner_work_id']==identities['owner'] and body['prior_progress']==[owner_progress]
                identities['ask_step']=body['binding']
                raw=dict(ask_role=dict(role='observer',question=owner_question,decision_use=owner_use,refs=['dataset'],continuation=None))
            else:
                assert len(inputs)==2 and body['owner_work_id']==identities['owner']
                message,=body['peer_messages']
                assert message['message']['reply']==helper_reply and message['request_id']==identities['request']
                assert body['prior_requests'][0]['ask_role']['question']==owner_question
                method,=[item for item in business['tasks'] if item['role']=='method']
                assert method['state']=='blocked' and method['request_binding'] is None
                identities['method']=method['task_id']
                replacement.update(action='replace_task',reason='保留原动作和独立成果，明确新核对办法，并让未派方法任务接新成果。',
                    new_task=dict(role='data',goal='分开核对目录声明与实际观测缺口。',completion_criteria='交可核解释、引用与尚未验证部分。',
                        refs=['dataset'],depends_on=[],approach='按已知目录字段和研究所需观测分别核对，避免把目录存在当观测已到。',
                        decision_use='为方法任务提供能回答的部分及仍须保留的限制。'),
                    redirects=[dict(task_id=method['task_id'],refs=['dataset'])])
                raw=dict(business_decision=deepcopy(replacement))
            assert body['stage_origin']==identities['origin'] and body['activation']==identities['activation']
            inputs.append(dict(body=deepcopy(body),schema=schema,raw=deepcopy(raw)))
            if len(inputs)==1:
                review_entered.set()
                assert release_review.wait(60),'Initial fixed owner progress was not released after checking independent work'
        elif slot=='observer':
            task=assignment(body)
            assert task['kind']=='assistance' and task['parent_task_id'] is None
            assert task['parent_origin']==dict(kind='owner_stage',owner_work_id=identities['owner'],
                step_binding=identities['ask_step'],stage_origin=identities['origin'])
            identities.update(helper=task['task_id'],request=task['request_id'])
            raw=deepcopy(helper_reply)
        elif slot=='method':
            method_inputs.append(deepcopy(body))
            task=body['task']
            current=assignment(task)
            assert current['task_id']==identities['method']
            assert set(current['pending_team_replies'])=={identities['successor']}
            parent=current['pending_team_replies'][identities['successor']]
            assert parent['work_id'] and parent['kind']=='primary' and parent['role']=='data'
            identities['successor_work']=parent['work_id']
            assert body['pending_data'][identities['successor']]['work_id']==parent['work_id']
            assert json.loads(task['materials']['peer:'+identities['request']])==helper_reply
            raw=sample_reply('method','dataset')
        elif slot=='owner_work' and body['stage_origin']['stage']=='summary':
            evidence=body['current_business_request']['evidence']
            stopped=next(item for item in evidence['items'] if item['task_id']==identities['data'])
            independent=next(item for item in evidence['items'] if item['task_id']==identities['custodian'])
            assert stopped['state']=='stopped' and stopped['work_id'] is None
            assert independent['state']=='returned' and independent['work_id']
            new=next(item for item in evidence['items'] if item['task_id']==identities['successor'])
            assert new['work_id']==identities['successor_work'] and new['state']=='returned'
            review,=evidence['stalled_reviews']
            assert review['decision']==replacement and review['effective_origin']=='owner_work'
            raw=dict(business_decision=answer(evidence,'wait_material'))
        else:
            raise AssertionError('Unexpected producer before the stalled-owner protocol exists: '+slot)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    app=create_app()
    app.dependency_overrides[api.require_local_operator]=lambda:None
    base=f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            response=await client.request(method,base+suffix,**kwargs)
            assert response.status_code in (200,202),response.text
            return response.json()

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root,project)[3].as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            state=dispatch.status(db,version)
            return state,workspace.view(db,state['notebook']),owner.records(db,version)

    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET'))['review_version']
            payload=dict(review_version=version,allow_role_projection=True)
            await request('POST','/jobs',json=payload)
            try:
                assert await asyncio.to_thread(review_entered.wait,35),calls
                deadline=monotonic()+20
                while monotonic()<deadline:
                    state,notebook,_=snapshot(version)
                    independent=state['tasks'][identities['custodian']]
                    if independent['state']=='returned':
                        break
                    await asyncio.sleep(.1)
                assert independent['state']=='returned'
                independent_work=deepcopy(notebook['work'][independent['work_id']])
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    source=inputs[0]['body']['current_business_request']['source']
                    family=rejection.replay(db,version,source['stage'],source['request_binding'])
                assert family['status']=='hold' and family['result']['raw']==hold
                assert source['terminal_result_binding']==family['result']['binding']
                assert family['stage']=='task_action' and family['origin']['kind']=='primary'
                assert family['origin']['action_kind']=='task_progress'
                assert originals==[dict(task_progress=progress)]*2
                assert family['rejections'][0]['raw']==originals[1]
                assert dispatch.TaskProgress.model_validate(family['rejections'][0]['raw']['task_progress']).model_dump()==progress
                original_family=deepcopy(family)
                release_review.set()
                deadline,marker=monotonic()+50,None
                while monotonic()<deadline:
                    state,notebook,owners=snapshot(version)
                    job,=worker.jobs(root,project)
                    observed=(state['head'],job.state,job.stage,tuple(item['head'] for item in owners))
                    if marker!=observed:
                        marker,deadline=observed,monotonic()+50
                    if job.state in ('completed','blocked','needs_reconciliation'):
                        break
                    await asyncio.sleep(.1)
                assert job.state=='completed',(job.state,job.reason,calls)
                assert len(inputs)==3
                first=inputs[0]
                final_input=inputs[-1]['body']
                assert state['tasks'][identities['data']]['state']=='stopped'
                assert notebook['work'][independent['work_id']]==independent_work
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    assert rejection.replay(db,version,source['stage'],source['request_binding'])==original_family
                    current_owner=owner.replay(db,version,identities['owner'])
                    assert current_owner['state']=='completed' and len(current_owner['steps'])==3
                    assert [item['receipt']['output_kind'] for item in current_owner['steps']]==['task_progress','ask_role','business_decision']
                    receipt=owner.require_result(db,version,identities['owner'],final_input['binding'])
                    source_binding=final_input['activation']['source_binding']
                    record=stalled_owner.require_owner_review(db,version,source_binding,receipt['application']['binding'])
                    successor_row=dispatch.require_successor(db,version,identities['successor'])
                    for step in current_owner['steps']:
                        assert owner.require_step(db,version,step['packet'],current=False)==step['packet']
                    rows=dispatch._history(db,version)
                sent=[row for row in rows if row['event']['op']=='dispatch' and row['event']['task_id']==identities['data']]
                checkpoints=[row for row in rows if row['event']['op']=='checkpoint' and row['event']['task_id']==identities['data']]
                failed=[row for row in rows if row['event']['op']=='collect' and row['event']['task_id']==identities['data']
                    and row['event'].get('rejected_reply')==dict(task_progress=progress)]
                assert len(sent)==2 and sent[0]['event']['request']['binding']!=sent[1]['event']['request']['binding']
                assert len(checkpoints)==len(failed)==1
                assert checkpoints[0]['event']['binding']==sent[0]['event']['request']['binding']
                assert failed[0]['event']['binding']==sent[1]['event']['request']['binding']
                assert family['origin']['request_binding']==sent[1]['event']['request']['binding']
                assert source['request_binding']==transport.task_ticket(project,version,sent[1]['event']['request'])
                assert record['decision']==replacement and record['producer']['slot']=='owner_work'
                assert record['receipt']==receipt and record['effective_origin']=='owner_work'
                assert record['application']['kind']=='task_replaced'
                assert record['input_scope']=={key:final_input[key] for key in ('materials','source_versions','input_origins')}
                assert record['source_snapshot']['binding']==source_binding
                assert all(item['body']['activation']==identities['activation'] for item in inputs)
                successor=state['tasks'][identities['successor']]
                old=state['tasks'][identities['data']]
                method=state['tasks'][identities['method']]
                assert successor['predecessor_task_id']==identities['data'] and old['replaced_by']==successor['task_id']
                assert successor['state']==method['state']=='returned'
                assert successor['work_id']==identities['successor_work']
                assert method['depends_on']==[successor['task_id']] and len(method_inputs)==1
                assert successor['refs']==replacement['new_task']['refs']==['dataset']
                assert successor['input_scope']==record['input_scope']
                assert successor['creator']==dict(effective_origin='owner_work',source=source,source_binding=source_binding,
                    owner_result_binding=record['result_binding'],producer=receipt['producer'])
                assert successor['creator_application']==successor_row['binding']==record['application']['binding']
                item=notebook['items']['task/'+successor['task_id']]
                assert item['refs']==['dataset'] and set(item['scope_refs'])==set(record['input_scope']['materials'])
                original_tasks=state['first_reply']['assignments']
                assert all('peer:'+identities['request'] not in assignment['refs'] for assignment in original_tasks)
                assert next(task for task in original_tasks if task['role']=='method')['depends_on']==[identities['data']]
                helper_ref='peer:'+identities['request']
                assert json.loads(record['input_scope']['materials'][helper_ref])==helper_reply
                new_work=notebook['work'][successor['work_id']]
                assert all(new_work['packet']['materials'][ref]==value for ref,value in record['input_scope']['materials'].items())
                assert all(new_work['packet']['material_versions'][ref]==stamp for ref,stamp in record['input_scope']['source_versions'].items())
                with env.ws.connection(readonly=True) as db:
                    receipts=[dict(ticket=ticket,purpose=json.loads(grant)['purpose'],result=json.loads(result))
                        for ticket,grant,result in db.execute('SELECT r.request_key,g.document,r.result FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
                assert len(receipts)==len({item['ticket'] for item in receipts})==12
                assert all(item['result']['status']=='returned' for item in receipts)
                assert Counter(calls)==Counter(owner_work=5,data=3,custodian=1,repair_data=1,observer=1,method=1)
                ticket=owner.ticket(first['body'])
                paid,=[item for item in receipts if item['ticket']==ticket]
                assert paid['result']['understanding']==first['raw']
                source_paid,=[item for item in receipts if item['ticket']==source['request_binding']]
                assert source_paid['result']['understanding']==dict(task_progress=progress)
                hold_paid,=[item for item in receipts if item['ticket']==family['claim_ticket']]
                assert hold_paid['result']['understanding']==hold
                public=await request('GET')
                assert public['summary']['next_step']=='wait_material' and not public['can_start'] and not public['can_prepare_plan']
                shown,=public['stalled_reviews']
                assert shown['origin']['kind']=='owner_work' and shown['origin']['source_binding']==source_binding
                assert shown['origin']['owner_result_binding']==record['result_binding']
                assert shown['decision']==replacement and shown['successor_task_id']==identities['successor']
                transport.verify_summary_completion(root,project,version,job.chain_id,public['summary_receipt'])
                stable=list(calls)
                for _ in range(2):
                    assert (await request('GET'))['summary_receipt']==public['summary_receipt']
                    assert (await request('POST','/jobs',json=payload))['job_id']==job.job_id
                await asyncio.sleep(.6)
                assert calls==stable
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                report=dict(project=project,version=version,job=dict(job_id=job.job_id,state=job.state,stage=job.stage,reason=job.reason),
                    terminal_source=source,terminal_family=family,first_review_packet=first['body'],first_review_schema=first['schema'],
                    first_review_ticket=ticket,first_review_raw=first['raw'],actual_review=record,independent_work_id=independent['work_id'],
                    calls=dict(Counter(calls)),receipts=receipts,source_paid=source_paid,hold_paid=hold_paid,
                    data_request_bindings=[item['event']['request']['binding'] for item in sent],
                    real_model_calls=0,formal_compute=0,fixture_kind='Fixed legal same-progress business rejection; not natural autonomous difficulty',
                    continuous_owner_chain=True,owner_receipt=receipt,successor_application=successor_row['binding'])
                (root.parent/'stalled-owner-wire-observation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
                (root.parent/'stalled-owner-current-public.json').write_text(json.dumps(public,ensure_ascii=False,indent=2),encoding='utf8')
                print('STALLED_OWNER_WIRE '+json.dumps({key:report[key] for key in ('project','version','job','terminal_source','first_review_ticket','first_review_raw','independent_work_id','calls','real_model_calls','formal_compute')},ensure_ascii=False))
                definitions=first['schema'].get('$defs',{})
                declared=set()
                for alternative in first['schema'].get('oneOf',first['schema'].get('anyOf',[])):
                    node=definitions[alternative['$ref'].split('/')[-1]] if '$ref' in alternative else alternative
                    declared.update(node.get('properties',{}))
                assert declared=={'task_progress','ask_role','business_decision'}
                assert 'peer:'+identities['request'] in inputs[-1]['schema']['$defs']['SuccessorTask']['properties']['refs']['items']['enum']
            finally:
                release_review.set()

    asyncio.run(run())
