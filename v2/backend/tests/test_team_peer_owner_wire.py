"""A late peer reply receives sustained owner work before the author is revised."""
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
from app.research_lab import project_closure, team_dispatch as dispatch
from app.research_lab import team_peer_update_work as peer_owner
from app.research_lab import team_owner_work as owner, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_first_peer_review_wire_declares_continuous_owner_actions_without_an_invalid_reply(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技同窗比较：核目录及缺项，保留解释边界和未决项。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='d'*64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    entered, release = Event(), Event()
    calls, data_inputs, reviews, identities = [], [], [], {}
    progress = dict(summary='已向观察职责核实目录解释边界，先保留本人可核的材料限制。',
        evidence_refs=['dataset'], unresolved='同事尚未返回，实际覆盖仍缺依据。', next_action='continue',
        approach='先提交现有材料能支持的限制，后续回信另按真实来源处理。',
        decision_use='区分当前可交付内容与仍需等待的事实。', wait_for=None)
    peer_reply = dict(status='supported', finding='目录声明仅能支持口径说明，不能证明同窗比较已有实际观测。', refs=['dataset'])
    owner_progress = dict(summary='已接确切晚到回信，先核它对原稿限制的影响。', evidence_refs=['dataset'],
        unresolved='需独立复查目录与实际观测的证据边界。', next_action='continue',
        approach='请闲置质疑职责核对解释，再集中决定原作者复核范围。',
        decision_use='决定原稿哪些解释应维持、哪些应由原作者修订。', wait_for=None)
    owner_question = '晚到的目录回信是否足以改变原稿的实际观测缺口？'
    owner_use = '明确原作者局部复核的范围及不得扩大声称的部分。'
    owner_helper_reply = dict(status='supported',finding='应由原作者核对新回信的解释影响；目录意见仍不能代替实际观测。',refs=['dataset'])

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'owner_work' and body['stage_origin']['stage'] == 'lead':
            raw = dict(business_decision=dict(initial_answer='目录口径核查与独立材料留存并行。',
                minimum_delivery='有据解释、缺项及未决条件。', assignments=[dict(task_ref=role, role=role,
                    goal='核目录支持的'+role+'边界。', completion_criteria='提交实际依据及无法验证的部分。',
                    refs=sorted(body['materials']), depends_on=[]) for role in ('data','custodian')]))
        elif slot == 'data':
            task = assignment(body)
            identities['parent'] = task['task_id']
            data_inputs.append(deepcopy(body))
            if len(data_inputs) == 1:
                raw = dict(ask_role=dict(role='observer', question='目录能否证明同窗比较已有实际观测？',
                    decision_use='决定当前解释中必须保留的材料边界。', refs=['dataset'], continuation=deepcopy(progress)))
            elif len(data_inputs) == 2:
                assert not task['peer_messages'] or all(not values for values in task['peer_messages'].values())
                assert peer_reply['finding'] not in json.dumps(body, ensure_ascii=False)
                raw = sample_reply('data','dataset')
                raw['limits'][0]['text'] = '观察同事尚未返回，当前只提交目录可支持的限制。'
            else:
                assert len(data_inputs) == 3 and task['peer_revision']
                assert task['peer_messages'][identities['request']][-1]['reply'] == peer_reply
                assert task['peer_revision']['decision']==identities['request_decision']
                assert task['peer_revision']['producer']['slot']=='owner_work'
                assert json.loads(body['materials']['peer:'+identities['owner_request']])==owner_helper_reply
                raw = sample_reply('data','dataset')
                raw['limits'][0].update(text='已核实际回信；目录仍不能证明比较有实际观测。',
                    refs=['peer:'+identities['request'],'peer:'+identities['owner_request']])
        elif slot == 'custodian':
            raw = sample_reply('custodian','dataset')
        elif slot == 'observer':
            task = assignment(body)
            identities.update(helper=task['task_id'], request=task['request_id'])
            entered.set()
            assert release.wait(60), 'Actual observer response was not released after the old work submission'
            raw = deepcopy(peer_reply)
        elif slot == 'owner_work' and body['stage_origin']['stage']=='peer_update_review':
            schema = json.loads(messages[0]['content'].rsplit('\nJSON Schema: ',1)[1])
            business=body['current_business_request']
            if business['phase']=='initial':
                initial=[item for item in reviews if item['body']['current_business_request']['phase']=='initial']
                if not initial:
                    identities.update(peer_owner=body['owner_work_id'],peer_origin=deepcopy(body['stage_origin']),
                        peer_activation=deepcopy(body['activation']))
                    assert body['prior_progress']==[] and body['peer_messages']==[]
                    raw=dict(task_progress=deepcopy(owner_progress))
                elif len(initial)==1:
                    assert body['owner_work_id']==identities['peer_owner'] and body['prior_progress']==[owner_progress]
                    identities['owner_ask_step']=body['binding']
                    raw=dict(ask_role=dict(role='challenge',question=owner_question,decision_use=owner_use,
                        refs=sorted(body['materials']),continuation=None))
                else:
                    assert len(initial)==2 and body['owner_work_id']==identities['peer_owner']
                    message,=body['peer_messages']
                    assert message['message']['reply']==owner_helper_reply
                    assert message['owner_step_binding']==identities['owner_ask_step']
                    assert body['prior_requests'][0]['ask_role']['question']==owner_question
                    assert body['prior_requests'][0]['ask_role']['decision_use']==owner_use
                    assert json.loads(body['materials']['peer:'+identities['owner_request']])==owner_helper_reply
                    identities['request_decision']=dict(action='request_revision',reason='有效回信晚于原交件，结合独立复查请原作者核其解释影响。',
                        focus='区分目录说明与实际观测缺口，核实两份同事意见是否改变原限制。',
                        decision_use='据此决定本题当前可交付内容及仍未决条件。',
                        refs=sorted(ref for ref in body['materials'] if ref!='_question'))
                    raw=dict(business_decision=deepcopy(identities['request_decision']))
                assert body['stage_origin']==identities['peer_origin'] and body['activation']==identities['peer_activation']
            else:
                assert business['phase']=='targeted' and business['new_work_id']!=identities['old_work']
                assert body['owner_work_id']!=identities['peer_owner'] and not body['prior_progress']
                assert business['revision_decision']==identities['request_decision']
                raw=dict(business_decision=dict(action='accept_revision',reason='新稿已按真实回信核对解释边界，并保留实际观测缺口。'))
            reviews.append(dict(body=deepcopy(body),schema=schema,raw=deepcopy(raw)))
        elif slot=='challenge':
            task=assignment(body)
            assert task['kind']=='assistance' and task['parent_task_id'] is None
            assert task['parent_origin']==dict(kind='owner_stage',owner_work_id=identities['peer_owner'],
                step_binding=identities['owner_ask_step'],stage_origin=identities['peer_origin'])
            assert owner_question in json.dumps(body,ensure_ascii=False) and owner_use in json.dumps(body,ensure_ascii=False)
            identities.update(owner_helper=task['task_id'],owner_request=task['request_id'])
            raw=deepcopy(owner_helper_reply)
        elif slot == 'owner_work' and body['stage_origin']['stage'] == 'summary':
            raw = dict(business_decision=answer(body['current_business_request']['evidence'],'wait_material'))
        else:
            raise AssertionError('Unexpected producer in the legal peer wire probe: '+slot)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda:None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            response = await client.request(method,base+suffix,**kwargs)
            assert response.status_code in (200,202),response.text
            return response.json()

    def snapshot(version):
        path = worker.review.context(root,project)[3]
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            state = dispatch.status(db,version)
            return state,workspace.view(db,state['notebook']),owner.records(db,version)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET'))['review_version']
            payload = dict(review_version=version,allow_role_projection=True)
            await request('POST','/jobs',json=payload)
            try:
                assert await asyncio.to_thread(entered.wait,30),calls
                deadline = monotonic()+30
                while monotonic()<deadline:
                    state,notebook,_ = snapshot(version)
                    parent = state['tasks'][identities['parent']]
                    independent = next(task for task in state['tasks'].values() if task['role']=='custodian')
                    if parent['state']==independent['state']=='returned':
                        break
                    await asyncio.sleep(.1)
                assert parent['state']==independent['state']=='returned',state
                assert state['tasks'][identities['helper']]['state']=='dispatched'
                identities['old_work'] = parent['work_id']
                old = deepcopy(notebook['work'][parent['work_id']])
                independent_work = deepcopy(notebook['work'][independent['work_id']])
                assert not json.loads(old['packet']['assignment'])['peer_messages'] or all(
                    not values for values in json.loads(old['packet']['assignment'])['peer_messages'].values())
                release.set()
                deadline,marker = monotonic()+50,None
                while monotonic()<deadline:
                    state,notebook,owners = snapshot(version)
                    job, = worker.jobs(root,project)
                    observed = (state['head'],job.state,job.stage,tuple(item['head'] for item in owners))
                    if observed!=marker:
                        marker,deadline = observed,monotonic()+50
                    if job.state in ('completed','blocked','needs_reconciliation'):
                        break
                    await asyncio.sleep(.1)
                assert job.state=='completed',(job.state,job.reason,calls)
                assert [item['body']['current_business_request']['phase'] for item in reviews]==['initial']*3+['targeted']
                first = reviews[0]
                initial_business=first['body']['current_business_request']
                source=initial_business['source']
                assert source['old_work_id']==identities['old_work'] and len(source['updates'])==1
                assert source['updates'][0]['request_id']==identities['request']
                assert all(item['body']['current_business_request']['source']==source for item in reviews)
                assert len({item['body']['current_business_request']['source_binding'] for item in reviews[:3]})==1
                assert reviews[-1]['body']['current_business_request']['source_binding']!=initial_business['source_binding']
                assert notebook['work'][identities['old_work']]==old
                assert notebook['work'][independent['work_id']]==independent_work
                assert state['tasks'][identities['parent']]['work_id']!=identities['old_work']
                helper=state['tasks'][identities['owner_helper']]
                assert helper['kind']=='assistance' and helper['role']=='challenge' and helper['state']=='returned'
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    peer_owners=[item for item in owner.records(db,version) if item['stage_origin']['stage']=='peer_update_review']
                    assert len(peer_owners)==2 and all(item['state']=='completed' for item in peer_owners)
                    completed=[]
                    for peer_record in peer_owners:
                        final=peer_record['steps'][-1]
                        receipt=owner.require_result(db,version,peer_record['owner_work_id'],final['packet']['binding'])
                        source_binding=final['packet']['activation']['source_binding']
                        actual=peer_owner.require_owner_review(db,version,source_binding,receipt['application']['binding'])
                        assert actual['receipt']==receipt and actual['producer']==receipt['producer']
                        assert actual['decision']==receipt['value'] and actual['effective_origin']=='owner_work'
                        assert actual['source_snapshot']['binding']==source_binding
                        assert actual['input_scope']=={key:final['packet'][key] for key in ('materials','source_versions','input_origins')}
                        completed.append(dict(source_binding=source_binding,result_binding=actual['result_binding'],receipt=receipt))
                    assert sorted(len(item['steps']) for item in peer_owners)==[1,3]
                    assert all(step['status']=='accepted' and step['receipt']['application'] for item in peer_owners for step in item['steps'])
                with env.ws.connection(readonly=True) as db:
                    receipts = [dict(ticket=ticket,result=json.loads(result)) for ticket,result in db.execute(
                        'SELECT request_key,result FROM model_receipts ORDER BY rowid')]
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
                assert len(receipts)==len({item['ticket'] for item in receipts})
                assert all(item['result']['status']=='returned' for item in receipts)
                assert Counter(calls)==Counter(owner_work=6,data=3,custodian=1,observer=1,challenge=1)
                ticket = owner.ticket(first['body'])
                paid, = [item for item in receipts if item['ticket']==ticket]
                assert paid['result']['understanding']==first['raw']
                public = await request('GET')
                (root.parent/'peer-owner-current-public.json').write_text(json.dumps(public,ensure_ascii=False,indent=2),encoding='utf8')
                assert public['summary']['next_step']=='wait_material' and not public['can_start'] and not public['can_prepare_plan']
                assert not public['pending_peer_updates']
                transport.verify_summary_completion(root,project,version,job.chain_id,public['summary_receipt'])
                stable=list(calls)
                for _ in range(2):
                    assert (await request('GET'))['summary_receipt']==public['summary_receipt']
                    assert (await request('POST','/jobs',json=payload))['job_id']==job.job_id
                await asyncio.sleep(.6)
                assert calls==stable
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                report = dict(project=project,version=version,job=dict(state=job.state,reason=job.reason),
                    old_work=identities['old_work'],new_work=state['tasks'][identities['parent']]['work_id'],
                    source=source,first_peer_ticket=ticket,first_peer_raw=first['raw'],owner_applications=completed,
                    first_peer_schema=first['schema'],calls=dict(Counter(calls)),receipts=receipts,
                    actual_model_calls=0,formal_compute=0,continuous_owner_chain=True)
                (root.parent/'peer-owner-wire-observation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
                print('PEER_OWNER_WIRE '+json.dumps({key:value for key,value in report.items() if key not in ('receipts','first_peer_schema')},ensure_ascii=False))
                # Both distinct review phases must actually declare the three
                # legal owner wrappers and their own phase-specific business.
                for item in (first,reviews[-1]):
                    schema=item['schema']
                    definitions=schema['$defs']
                    def resolve(node):
                        while '$ref' in node:
                            node=definitions[node['$ref'].split('/')[-1]]
                        return node
                    alternatives=[resolve(value) for value in schema['oneOf']]
                    declared={key for value in alternatives for key in value['properties']}
                    assert declared=={'task_progress','ask_role','business_decision'}
                    business_model,=[resolve(value['properties']['business_decision']) for value in alternatives if 'business_decision' in value['properties']]
                    actions={resolve(value)['properties']['action']['const'] for value in business_model['oneOf']}
                    expected={'maintain','request_revision','hold'} if item is first else {'accept_revision','request_revision','hold'}
                    assert actions==expected
            finally:
                release.set()

    asyncio.run(run())
