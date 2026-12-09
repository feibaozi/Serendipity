"""Same-process engineering receipt recovery, only for a new reopened owner ticket."""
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
from app.research_lab import project_closure, team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_peer_update_review as updates, team_rejection as rejection, specialist_rounds
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('phase', ['initial', 'targeted'])
@pytest.mark.parametrize('fault', ['paid_before_intake', 'unknown'])
def test_reopened_owner_original_ticket_recovery_has_one_successor_and_application(env,monkeypatch,phase,fault):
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
    hold = dict(action='hold',reason='原角色已核第一份覆盖意见；尚待已发出的时点复查判断现有修订稿是否仍可接受。',
        reopen_when='同一原题的时点协助提交合法、有出处的新意见后，由负责人核现有修订稿。')
    revision_decision = {}
    interrupted, parked = Event(), Event()
    readbacks = []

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
                assert current['peer_revision']['prior_submission']['work_id']==identities['old_work']
                assert current['peer_revision']['decision']==revision_decision
                assert current['peer_messages'][identities['observer']['request_id']][-1]['reply']==replies['observer']
                if phase=='initial':
                    assert current['peer_revision']['reopen'] and release['challenge'].is_set()
                    assert current['peer_messages'][identities['challenge']['request_id']][-1]['reply']==replies['challenge']
                else:
                    assert current['peer_revision']['reopen'] is None
                    assert current['peer_messages'][identities['challenge']['request_id']][-1]['op']=='peer_failure'
                    assert replies['challenge']['finding'] not in json.dumps(body,ensure_ascii=False)
                raw = sample_reply('data','dataset')
                raw['limits'][0].update(text='已核实际收到的回信，目录声明仍不能证明实际覆盖；尚无实证的部分保留未知。',
                    refs=['peer:'+identities['observer']['request_id']])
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
            reopened = body['reopen'] is not None
            if fault=='unknown' and reopened:
                assert body['phase']==phase
                raise OSError('Fixed unknown send of the newly reopened owner ticket')
            if body['phase']=='initial' and not reopened and phase=='initial':
                assert len(owner_inputs)==1 and body['revision_decision'] is None
                raw = deepcopy(hold)
            elif body['phase']=='initial':
                assert reopened == (phase=='initial')
                raw = dict(action='request_revision',reason='已返回的协助意见需要原作者核对口径及覆盖限制。',
                    focus='分别核目录声明与实际覆盖，有效回信之外的事项保留未决。',
                    decision_use='据实际新稿决定哪些口径和限制可交付。',refs=sorted(set(body['materials'])-{'_question'}))
                revision_decision.update(deepcopy(raw))
            elif not reopened and phase=='targeted':
                assert len(owner_inputs)==2 and body['revision_decision']==revision_decision
                identities['new_work']=body['new_work_id']
                identities['revision_binding']=body['revision_binding']
                raw = deepcopy(hold)
            else:
                assert body['phase']=='targeted' and body['revision_decision']==revision_decision
                assert body['new_work_id']!=identities['old_work'] and body['revision_binding']
                if phase=='targeted':
                    assert reopened and body['new_work_id']==identities['new_work']
                    assert body['revision_binding']==identities['revision_binding']
                    assert body['new_work']==owner_inputs[1]['new_work']
                raw = dict(action='accept_revision',reason='负责人据真实意见核当前稿件，未证的覆盖限制仍被保留，本次接受不冒充作者已读后到回信。')
            if reopened:
                assert body['held_decision']==hold
                held = owner_inputs[0 if phase=='initial' else 1]
                assert body['reopen']['from']['source']==held['source']
                assert body['reopen']['from']['claim_binding']==held['binding']
                assert [item['request_id'] for item in body['source']['updates']]==[identities[role]['request_id'] for role in release]
                assert [item['request_id'] for item in body['reopen']['facts']['updates']]==[identities['challenge']['request_id']]
        elif slot=='summary':
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'],'wait_material')
        else:
            unexpected.append(dict(slot=slot,body=body))
            raise AssertionError('Unexpected provider slot in the targeted Hold acceptance chain')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    original_review = transport._Provider.review_peer_update
    def after_paid(provider,packet,ticket):
        raw = original_review(provider,packet,ticket)
        if provider.project==project and packet['reopen'] is not None and packet['phase']==phase and fault=='paid_before_intake' and not interrupted.is_set():
            interrupted.set()
            raise worker.review.RoleReceiptPending('Fixed returned reopen owner receipt before local intake')
        return raw
    monkeypatch.setattr(transport._Provider,'review_peer_update',after_paid)
    original_known = transport._Provider.known_peer_update
    def read_original(provider,packet,ticket):
        raw = original_known(provider,packet,ticket)
        if provider.project==project and provider.route is None and packet['reopen'] is not None:
            readbacks.append((packet['binding'],ticket,raw is not None))
        return raw
    monkeypatch.setattr(transport._Provider,'known_peer_update',read_original)
    original_mark = worker._mark
    def mark(work_root,row,state,*args,**kwargs):
        result = original_mark(work_root,row,state,*args,**kwargs)
        if row['project_id']==project and state=='needs_reconciliation':
            parked.set()
        return result
    monkeypatch.setattr(worker,'_mark',mark)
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
                deadline = monotonic()+45
                first_record = None
                while monotonic()<deadline:
                    state,notebook,_,records,_,_ = snapshot(version)
                    if records and records[0]['status']=='hold':
                        first_record = deepcopy(records[0])
                        current_at_hold = state['tasks'][identities['parent']]['work_id']
                        work_at_hold = deepcopy(notebook['work'][current_at_hold])
                        break
                    await asyncio.sleep(.1)
                assert first_record is not None and first_record['raw']==hold and first_record['application'] is None
                assert first_record['phase']==phase and not release['challenge'].is_set()
                assert len(parent_inputs)==(3 if phase=='initial' else 4)
                held_inputs = deepcopy(owner_inputs)
                stable = list(calls)
                assert (await request('GET')).status_code==200
                await asyncio.sleep(.6)
                assert calls==stable,'An unchanged Hold must not cause a blind owner or actor reask'
                release['challenge'].set()
                assert await asyncio.to_thread(parked.wait,45),dict(calls=Counter(calls),owner=owner_inputs)
                deadline = monotonic()+50
                last_progress = None
                while monotonic()<deadline:
                    job, = worker.jobs(root,project)
                    with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                        head = db.execute('SELECT binding FROM specialist_rounds WHERE subject=? ORDER BY seq DESC LIMIT 1',
                            (seal(dispatch._subject(version)),)).fetchone()
                    progress = (head,job.state,job.stage)
                    if progress != last_progress:
                        # Only an actual durable dispatch or job transition extends observation.
                        last_progress = progress
                        deadline = monotonic()+50
                    if fault=='unknown' and job.state=='needs_reconciliation' or fault=='paid_before_intake' and job.state in ('completed','blocked'):
                        break
                    await asyncio.sleep(.15)
                state,notebook,conversations,records,pending,families = snapshot(version)
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    rows = dispatch._history(db,version)
                    requests = [row for row in rows if row['event']['op']=='peer_revision_requested']
                    accepted = [row for row in rows if row['event']['op']=='peer_revision_accepted']
                    workspace = specialist_rounds.history(db,dispatch.ws._subject(state['notebook']))
                    workspace_requests = [row for row in workspace if row['event']['op']=='peer_revision_requested']
                    sources = updates.pending_sources(db,version)
                assert all(conversations[role]['answer']['reply']==replies[role] for role in release)
                assert all(families[role]['status']=='accepted' for role in release)
                assert notebook['work'][identities['old_work']]==before and seal(notebook['work'][identities['old_work']])==old_hash
                assert notebook['work'][current_at_hold]==work_at_hold
                assert notebook['work'][independent_work]
                original, = [item for item in records if item['source']==first_record['source']]
                assert original['claim']==first_record['claim'] and original['raw']==hold and original['ticket']==first_record['ticket']
                assert original['results']==first_record['results']
                # One persisted child of this exact Hold, even after a returned receipt is restored.
                children = [item for item in records if any(entry['packet']['reopen'] is not None and
                    entry['packet']['reopen']['from']['claim_binding']==first_record['claim']['binding'] for entry in item['claims'])]
                child, = children
                reopened_claims = [item for item in child['claims'] if item['packet']['phase']==phase]
                claim, = reopened_claims
                reopened = claim['packet']
                assert reopened['reopen']['from']['hold_result_binding']==first_record['results'][-1]['result_binding']
                assert reopened['held_decision']==hold and reopened['phase']==phase
                assert reopened['new_work_id']==(None if phase=='initial' else current_at_hold)
                if phase=='targeted':
                    assert reopened['revision_decision']==revision_decision
                    assert reopened['revision_binding']==identities['revision_binding']
                assert all(calls.count(slot)==1 for slot in ('lead','observer','challenge','repair_observer','repair_challenge','custodian'))
                assert not unexpected
                parent = state['tasks'][identities['parent']]
                if fault=='paid_before_intake':
                    assert interrupted.is_set() and job.state=='completed',dict(job=job.state,reason=job.reason,calls=Counter(calls),pending=sources)
                    assert (reopened['binding'],claim['ticket'],True) in readbacks
                    assert len(owner_inputs)==3 and len(parent_inputs)==4 and len(summaries)==1
                    assert len(requests)==len(workspace_requests)==len(accepted)==1
                    assert not pending and not sources and child['status']=='accepted'
                    assert accepted[0]['event']['new_work_id']==parent['work_id']
                    assert parent['work_id']!=(identities['old_work'])
                    if phase=='targeted':
                        assert parent['work_id']==current_at_hold
                    assert len(received := child['results'])==(2 if phase=='initial' else 1)
                    assert received[-1]['decision']['action']=='accept_revision'
                else:
                    assert job.state=='needs_reconciliation' and child['status']=='claimed' and child['application'] is None
                    assert not child['results'] and child['source'] in sources and not accepted and not summaries
                    assert len(requests)==len(workspace_requests)==int(phase=='targeted')
                    assert parent['work_id']==current_at_hold
                    assert len(owner_inputs)==len(held_inputs)+1 and len(parent_inputs)==(3 if phase=='initial' else 4)
                before_calls = list(calls)
                for _ in range(2):
                    assert (await request('GET')).status_code==200
                    assert (await request('POST','/jobs',json=dict(review_version=version,allow_role_projection=True))).json()['job_id']==job.job_id
                await asyncio.sleep(.8)
                assert calls==before_calls
                with env.ws.connection() as db:
                    receipts = [dict(ticket=key,slot=json.loads(grant)['purpose'],result=json.loads(result)) for key,result,grant in db.execute(
                        'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                assert len(receipts)==len({item['ticket'] for item in receipts})==len(calls)
                assert sum(item['result']['status']=='unknown' for item in receipts)==int(fault=='unknown')
                reopened_receipt, = [item for item in receipts if item['ticket']==claim['ticket']]
                assert reopened_receipt['result']['status']==('unknown' if fault=='unknown' else 'returned')
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                print('PEER_HOLD_REOPEN_RECOVERY_EVIDENCE '+json.dumps(dict(phase=phase,fault=fault,project=project,version=version,
                    job=job.state,reason=job.reason,same_process_engineering=True,calls=dict(Counter(calls)),old_work=identities['old_work'],
                    current_work=parent['work_id'],independent_work=independent_work,hold_ticket=first_record['ticket'],reopened_ticket=claim['ticket'],
                    reopened_binding=reopened['binding'],children=len(children),revision_requests=len(requests),workspace_requests=len(workspace_requests),
                    accepted_acks=len(accepted),summary_publications=len(summaries),readbacks=readbacks,
                    receipts=[dict(ticket=item['ticket'][:12],slot=item['slot'],status=item['result']['status']) for item in receipts]),ensure_ascii=False))
            finally:
                for gate in release.values():
                    gate.set()

    asyncio.run(run())
