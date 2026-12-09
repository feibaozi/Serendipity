"""A peer owner's actual repair Hold reopens from its paid family receipt."""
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
from app.research_lab import team_peer_update_review as updates, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_repaired_initial_hold_reopens_from_exact_family_result_and_finishes_revision(env,monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：分别核目录覆盖与登记时点，保留原题及独立留存。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    release = {role:Event() for role in ('observer','challenge')}
    entered = {role:Event() for role in release}
    identities,calls,parent_inputs,owner_inputs,summaries,unexpected = {},[],[],[],[],[]
    replies = dict(observer=dict(status='supported',finding='目录声明说明分类口径，仍不能证明实际覆盖。',refs=['dataset']),
        challenge=dict(status='supported',finding='登记时点只约束何时可知；事后口径与实时可得性应分别核验。',refs=['dataset']))
    hold = dict(action='hold',reason='覆盖回信已核，尚待已发出的时点复查再判断原成果的影响。',
        reopen_when='同一原题的时点协助提交合法、有出处的新意见。')
    bad_owner = dict(action='request_revision',reason='LOCAL_BAD_OWNER_REASON',focus='核真实覆盖回信对原成果的影响。',
        decision_use='决定原成果覆盖限制是否需要调整。',refs=['LOCAL_BAD_OWNER_REF'])
    revision_decision = {}

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='lead':
            raw = dict(initial_answer='资料口径与独立留存并行，数据角色分别核必要协助。',minimum_delivery='口径、覆盖及时点限制的可核意见。',
                assignments=[dict(task_ref=role,role=role,goal='核已审资料及明确缺口。',completion_criteria='保留出处和未决项。',
                    refs=['dataset'],depends_on=[]) for role in ('data','custodian')])
        elif slot=='custodian':
            raw = sample_reply('custodian','dataset')
        elif slot=='data':
            current = assignment(body)
            parent_inputs.append(deepcopy(body))
            identities['parent'] = current['task_id']
            if len(parent_inputs)==1:
                raw = dict(ask_role=dict(role='observer',question='目录声明能证明实际覆盖吗？',decision_use='决定覆盖限制。',refs=['dataset'],continuation=None))
            elif len(parent_inputs)==2:
                assert current['peer_messages'][identities['observer']['request_id']][-1]['op']=='peer_failure'
                raw = dict(ask_role=dict(role='challenge',question='登记时点对事后口径与实时可得性分别有何限制？',
                    decision_use='决定时点限制是否改变原成果表述。',refs=['dataset'],continuation=None))
            elif len(parent_inputs)==3:
                assert all(current['peer_messages'][identities[role]['request_id']][-1]['op']=='peer_failure' for role in release)
                assert not any(replies[role]['finding'] in json.dumps(body,ensure_ascii=False) for role in release)
                raw = sample_reply('data','dataset')
                raw['limits'][0]['text']='两项协助尚无有效回件，先保留资料可支持的口径及覆盖和时点未决。'
            else:
                assert len(parent_inputs)==4 and current['peer_revision']
                assert current['peer_revision']['reopen']['from']['source']==owner_inputs[0]['source']
                assert current['peer_revision']['prior_submission']['work_id']==identities['old_work']
                assert current['peer_revision']['decision']==revision_decision
                assert 'LOCAL_BAD_OWNER_' not in json.dumps(messages)
                assert all(current['peer_messages'][identities[role]['request_id']][-1]['reply']==replies[role] for role in release)
                raw = sample_reply('data','dataset')
                raw['limits'][0].update(text='已结合覆盖与时点两份真实回信复核，仍保留实际覆盖未证的限制。',
                    refs=['peer:'+identities[role]['request_id'] for role in release])
        elif slot in release:
            current = assignment(body)
            identities[slot] = dict(task_id=current['task_id'],request_id=current['request_id'])
            assert current['kind']=='assistance'
            raw = dict(status='supported',finding='LOCAL_REJECTED_'+slot,refs=['LOCAL_UNAPPROVED_'+slot])
        elif slot in ('repair_observer','repair_challenge'):
            role = slot.removeprefix('repair_')
            assert body['stage']=='assistance' and body['evidence']['request_id']==identities[role]['request_id']
            assert 'LOCAL_REJECTED_' not in json.dumps(messages) and 'LOCAL_UNAPPROVED_' not in json.dumps(messages)
            entered[role].set()
            assert release[role].wait(70),'The already sent repair was not released by its actual ordering gate'
            raw = deepcopy(replies[role])
        elif slot=='review_peer_update':
            owner_inputs.append(deepcopy(body))
            assert body['source']['task_id']==identities['parent'] and body['source']['old_work_id']==identities['old_work']
            if len(owner_inputs)==1:
                assert body['phase']=='initial'
                assert body['held_decision'] is None and body['revision_decision'] is None
                assert [item['request_id'] for item in body['source']['updates']]==[identities['observer']['request_id']]
                raw = deepcopy(bad_owner)
            elif len(owner_inputs)==2:
                assert body['phase']=='initial' and body['new_work_id'] is None
                assert body['revision_decision'] is None
                assert body['held_decision']==hold
                assert body['reopen']['from']['source']==owner_inputs[0]['source']
                assert body['reopen']['from']['claim_binding']==owner_inputs[0]['binding']
                assert body['reopen']['from']['repair_binding']==identities['owner_repair_binding']
                assert body['reopen']['from']['hold_result_binding']==identities['owner_hold_result']
                assert 'LOCAL_BAD_OWNER_' not in json.dumps(messages)
                assert [item['request_id'] for item in body['source']['updates']]==[identities[role]['request_id'] for role in release]
                assert [item['request_id'] for item in body['reopen']['facts']['updates']]==[identities['challenge']['request_id']]
                raw = dict(action='request_revision',reason='第二份已发协助现在有合法新回信，需原角色集中核对两者对原成果的影响。',
                    focus='分清目录声明、实际覆盖与登记时点，保留材料仍不能证明的部分。',
                    decision_use='据局部复核决定当前口径和限制怎样交付。',refs=sorted(set(body['materials'])-{'_question'}))
                revision_decision.update(deepcopy(raw))
            else:
                assert len(owner_inputs)==3 and body['phase']=='targeted'
                assert body['source']==owner_inputs[1]['source'] and body['new_work_id']!=identities['old_work']
                assert body['new_work']['work_id']==body['new_work_id'] and body['revision_binding']
                assert body['held_decision'] is None and body['revision_decision']==revision_decision
                assert 'LOCAL_BAD_OWNER_' not in json.dumps(messages)
                raw = dict(action='accept_revision',reason='原角色实际新稿已结合两份确切回信核对，保留尚缺覆盖实证的限制，可汇总。')
        elif slot=='repair_peer_update_review':
            assert body['stage']=='peer_update_review' and body['request_binding']==owner_inputs[0]['binding']
            assert body['evidence']['source']==owner_inputs[0]['source'] and body['evidence']['phase']=='initial'
            assert body['evidence']['new_work_id'] is None and body['evidence']['revision_decision'] is None
            assert 'LOCAL_BAD_OWNER_' not in json.dumps(messages)
            identities['owner_repair_binding']=body['binding']
            raw = deepcopy(hold)
        elif slot=='summary':
            summaries.append(deepcopy(body['evidence']))
            assert 'LOCAL_BAD_OWNER_' not in json.dumps(messages)
            raw = answer(body['evidence'],'wait_material')
        else:
            unexpected.append(dict(slot=slot,body=body))
            raise AssertionError('No summary or future owner-response schema is authored before reopened-review intake exists')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda:None
    url = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            return await client.request(method,url+suffix,**kwargs)

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
            state = dispatch.status(db,version)
            notebook = dispatch.ws.view(db,state['notebook'])
            conversations = {role:peer.view(db,version,item['request_id']) for role,item in identities.items() if role in release}
            records = updates.records(db,version)
            pending = dispatch.pending_peer_updates(db,version)
            families = {}
            for role,item in identities.items():
                if role not in release:
                    continue
                sent = next(row['event'] for row in dispatch._history(db,version) if row['event']['op']=='dispatch' and row['event']['task_id']==item['task_id'])
                key = transport.task_ticket(project,version,sent['request'])
                families[role] = rejection.replay(db,version,'assistance',key)
            return state,notebook,conversations,records,pending,families

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            assert (await request('POST','/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            try:
                for role in release:
                    assert await asyncio.to_thread(entered[role].wait,15),dict(role=role,calls=Counter(calls))
                deadline = monotonic()+12
                before = None
                while monotonic()<deadline:
                    state,notebook,_,_,_,_ = snapshot(version)
                    parent = state['tasks'].get(identities.get('parent'))
                    independent = next((item for item in state['tasks'].values() if item['role']=='custodian'),None)
                    if parent and independent and parent['state']==independent['state']=='returned':
                        before = deepcopy(notebook['work'][parent['work_id']])
                        independent_work = independent['work_id']
                        break
                    await asyncio.sleep(.025)
                assert before is not None and len(parent_inputs)==3
                identities['old_work'] = parent['work_id']
                old_hash = seal(before)
                release['observer'].set()
                deadline = monotonic()+35
                first_record = None
                owner_family = None
                while monotonic()<deadline:
                    _,_,_,records,_,_ = snapshot(version)
                    if records and records[0]['status']=='rejected':
                        with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                            candidate = rejection.replay(db,version,'peer_update_review',records[0]['claim']['binding'])
                        if candidate and candidate['status']=='hold':
                            first_record = deepcopy(records[0])
                            owner_family = deepcopy(candidate)
                            break
                    await asyncio.sleep(.025)
                assert first_record is not None and first_record['raw']==bad_owner and first_record['application'] is None
                assert first_record['repair_binding'] is None and first_record['effective_raw']==bad_owner
                assert owner_family['result']['raw']==hold and owner_family['result']['producer']['slot']=='repair_peer_update_review'
                assert owner_family['claim']['binding']==identities['owner_repair_binding']
                identities['owner_hold_result']=owner_family['result']['binding']
                assert len(owner_inputs)==1 and not release['challenge'].is_set()
                assert calls.count('repair_peer_update_review')==1 and not summaries
                stable = list(calls)
                for _ in range(2):
                    assert (await request('GET')).status_code==200
                    assert (await request('POST','/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
                await asyncio.sleep(.8)
                assert calls==stable,'Unchanged held work must not cause blind lead reasks'
                release['challenge'].set()
                deadline = monotonic()+50
                last_progress = None
                while monotonic()<deadline:
                    state,notebook,conversations,records,pending,families = snapshot(version)
                    job, = worker.jobs(root,project)
                    progress = (state['head'], job.state, job.stage)
                    if progress != last_progress:
                        # Observe continued durable work instead of timing out
                        # an entire multi-step chain while it still advances.
                        last_progress = progress
                        deadline = monotonic()+50
                    if job.state in ('completed','blocked','needs_reconciliation'):
                        break
                    await asyncio.sleep(.025)
                assert all(conversations[role]['answer']['reply']==replies[role] for role in release)
                assert all(families[role]['status']=='accepted' for role in release)
                assert notebook['work'][identities['old_work']]==before and seal(notebook['work'][identities['old_work']])==old_hash
                assert notebook['work'][independent_work]
                assert records[0]['claim']==first_record['claim'] and records[0]['raw']==bad_owner
                assert records[0]['status']=='rejected' and records[0]['application'] is None
                assert records[0]['results']==first_record['results']
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    final_owner_family = rejection.replay(db,version,'peer_update_review',first_record['claim']['binding'])
                    assert not updates.pending_sources(db,version)
                assert final_owner_family==owner_family,'A continued repair Hold remains its unchanged original family'
                new_message = conversations['challenge']['answer']['message_id']
                assert job.state=='completed',dict(job=job.state,reason=job.reason,calls=Counter(calls),records=records,pending=pending)
                assert len(owner_inputs)==3 and not pending
                assert any(item['message_id']==new_message for item in owner_inputs[1]['source']['updates'])
                with env.ws.connection() as db:
                    receipts = [dict(ticket=key,slot=json.loads(grant)['purpose'],result=json.loads(result)) for key,result,grant in db.execute(
                        'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                assert len(receipts)==len({item['ticket'] for item in receipts})
                assert all(item['result']['status']=='returned' for item in receipts)
                assert all(calls.count(slot)==1 for slot in ('observer','challenge','repair_observer','repair_challenge','custodian'))
                assert not unexpected
                assert len(receipts)==15 and len(parent_inputs)==4 and calls.count('review_peer_update')==3 and calls.count('summary')==1
                assert calls.count('repair_peer_update_review')==1
                assert any(item['ticket']==first_record['producer']['ticket'] for item in receipts)
                assert any(item['ticket']==owner_family['result']['producer']['ticket'] for item in receipts)
                assert len(summaries)==1 and not summaries[0]['pending_peer_updates']
                current_work = state['tasks'][identities['parent']]['work_id']
                assert current_work!=identities['old_work'] and notebook['work'][current_work]
                latest, = [item for item in records if item['source']==owner_inputs[1]['source']]
                requested,accepted = latest['results']
                assert requested['decision']==revision_decision and accepted['decision']['action']=='accept_revision'
                assert requested['application']['kind']=='peer_revision_requested' and accepted['application']['kind']=='peer_revision_accepted'
                assert accepted['packet']['new_work_id']==current_work
                assert requested['packet']['reopen']['from']['repair_binding']==identities['owner_repair_binding']
                assert requested['packet']['reopen']['from']['hold_result_binding']==owner_family['result']['binding']
                assert requested['producer']['slot']=='review_peer_update' and requested['producer']['ticket']!=owner_family['result']['producer']['ticket']
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                evidence = dict(project=project,version=version,job=job.state,reason=job.reason,calls=dict(Counter(calls)),
                    old_work=identities['old_work'],old_work_hash=old_hash,independent_work=independent_work,
                    held_source=first_record['source'],hold_ticket=first_record['ticket'],new_message=new_message,
                    repair_hold_binding=owner_family['claim']['binding'],repair_hold_result=owner_family['result']['binding'],
                    repair_hold_ticket=owner_family['result']['producer']['ticket'],original_owner_status=first_record['status'],
                    pending_sources=pending,owner_replies=len(owner_inputs),
                    receipts=[dict(ticket=item['ticket'][:12],slot=item['slot'],status=item['result']['status']) for item in receipts])
                print('PEER_REPAIRED_HOLD_REOPEN_EVIDENCE '+json.dumps(evidence,ensure_ascii=False))
                before_calls = list(calls)
                for _ in range(2):
                    public = (await request('GET')).json()
                    assert not public['pending_peer_updates'] and public['summary']['next_step']=='wait_material'
                    assert not public['can_start'] and not public['can_prepare_plan']
                    assert (await request('POST','/jobs',json=dict(review_version=version,allow_role_projection=True))).json()['job_id']==job.job_id
                await asyncio.sleep(.6)
                assert calls==before_calls
            finally:
                for gate in release.values():
                    gate.set()

    asyncio.run(run())
