"""Same-process fixed failures on the new initial owner/helper/publication path."""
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
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner, project_closure
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('phase',['initial_progress','helper','final_dispatch'])
@pytest.mark.parametrize('fault',['paid_before_intake','unknown'])
def test_initial_owner_original_receipts_are_recovered_without_duplicate_publication(env,monkeypatch,phase,fault):
    root=env.ws.root
    project=env.f.create('银行与科技同窗比较：先复查合成目录解释，再据真实意见明确任务。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='e'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    calls,packets,identities,readbacks=[],[],{},[]
    fault_seen,parked=Event(),Event()
    progress=dict(summary='已读原题及合成目录。',evidence_refs=['dataset'],unresolved='实际覆盖未验证。',
        next_action='continue',approach='先请观察职责核解释边界，再据回信派工。',decision_use='明确主任务及完成判据。',wait_for=None)
    ask=dict(role='observer',question='目录能否证明实际覆盖，应保留哪些限制？',decision_use='据此明确主任务完成判据。',refs=['dataset'],continuation=None)
    helper_reply=dict(status='supported',finding='目录只支持设计解释，不能作为覆盖观测。',refs=['dataset'])
    decision={}

    def selected(slot,packet):
        return ((phase=='helper' and slot=='observer') or
            (slot=='owner_work' and ((phase=='initial_progress' and packet['parent_step_binding'] is None) or
            (phase=='final_dispatch' and bool(packet['peer_messages'])))))

    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='owner_work':
            packets.append(deepcopy(body))
            identities['owner']=body['owner_work_id']
            if body['parent_step_binding'] is None:
                assert len(packets)==1 and body['terminal_context'] is None
                raw=dict(task_progress=deepcopy(progress))
            elif not body['peer_messages']:
                assert len(packets)==2 and body['prior_progress']==[progress]
                identities['ask_step']=body['binding']
                raw=dict(ask_role=deepcopy(ask))
            else:
                assert len(packets)==3 and body['prior_requests']==[dict(step_binding=identities['ask_step'],ask_role=ask)]
                message,=body['peer_messages']
                assert message['message']['reply']==helper_reply
                decision.update(initial_answer='材料只支持身份解释，实际覆盖仍缺。',minimum_delivery='材料依据与未决项。',
                    assignments=[dict(task_ref='basis',role='data',goal='结合已审目录与复查意见核身份和限制。',
                        completion_criteria='保留实际依据及覆盖缺项。',refs=sorted(body['materials']),depends_on=[])])
                raw=dict(business_decision=deepcopy(decision))
        elif slot=='observer':
            assignment=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert assignment['kind']=='assistance' and assignment['parent_task_id'] is None
            identities.update(helper=assignment['task_id'],request_id=assignment['request_id'])
            raw=deepcopy(helper_reply)
        elif slot=='data':
            assert decision and len(packets)==3
            raw=sample_reply('data','dataset')
        elif slot=='summary':
            assert body['evidence']['lead_owner_receipt']['value']==decision
            raw=answer(body['evidence'],'wait_material')
        else:
            raise AssertionError('Unexpected initial recovery slot '+slot)
        if selected(slot,body) and fault=='unknown':
            fault_seen.set()
            raise OSError('Fixed initial-stage original transport unknown: '+phase)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    original_owner=transport._Provider.owner_work
    original_role=transport._Provider.role
    def after_owner(provider,packet,ticket):
        raw=original_owner(provider,packet,ticket)
        if selected('owner_work',packet) and fault=='paid_before_intake' and not fault_seen.is_set():
            identities.update(fault_ticket=ticket,fault_binding=packet['binding'])
            fault_seen.set()
            raise worker.review.RoleReceiptPending('Fixed initial owner paid before intake: '+phase)
        return raw
    def after_role(provider,role,packet):
        raw=original_role(provider,role,packet)
        if phase=='helper' and role=='observer' and fault=='paid_before_intake' and not fault_seen.is_set():
            identities.update(fault_ticket=transport.task_ticket(project,provider.version,packet),fault_binding=packet['binding'])
            fault_seen.set()
            raise worker.review.RoleReceiptPending('Fixed helper paid before intake')
        return raw
    monkeypatch.setattr(transport._Provider,'owner_work',after_owner)
    monkeypatch.setattr(transport._Provider,'role',after_role)
    original_owner_known=transport._Provider.known_owner_work
    original_role_known=transport._Provider.known_reply
    def owner_known(provider,packet,ticket):
        raw=original_owner_known(provider,packet,ticket)
        if provider.route is None:readbacks.append((ticket,raw is not None,'owner_work'))
        return raw
    def role_known(provider,slot,ticket,packet):
        raw=original_role_known(provider,slot,ticket,packet)
        if provider.route is None:readbacks.append((ticket,raw is not None,slot))
        return raw
    monkeypatch.setattr(transport._Provider,'known_owner_work',owner_known)
    monkeypatch.setattr(transport._Provider,'known_reply',role_known)
    original_mark=worker._mark
    def mark(workroot,row,state,*args,**kwargs):
        result=original_mark(workroot,row,state,*args,**kwargs)
        if row['project_id']==project and state=='needs_reconciliation':parked.set()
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
            return state,dispatch.ws.view(db,state['notebook']),owner.records(db,version),dispatch._history(db,version)
    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET')).json()['review_version']
            payload=dict(review_version=version,allow_role_projection=True)
            assert (await request('POST','/jobs',json=payload)).status_code==202
            assert await asyncio.to_thread(fault_seen.wait,25),Counter(calls)
            deadline,previous=monotonic()+30,None
            while monotonic()<deadline:
                job,=worker.jobs(root,project)
                state,notebook,records,rows=snapshot(version)
                marker=(job.state,job.stage,state['head'],tuple(record['head'] for record in records))
                if marker!=previous:previous,deadline=marker,monotonic()+30
                if fault=='paid_before_intake' and job.state=='completed':break
                if fault=='unknown' and job.state in ('needs_reconciliation','waiting','blocked','completed'):break
                await asyncio.sleep(.1)
            record,=records
            publications=[row for row in rows if row['event']['op']=='primary_publication']
            helper_jobs=[task for task in state['tasks'].values() if task['kind']=='assistance']
            if fault=='paid_before_intake':
                assert parked.is_set() and job.state=='completed',(job.state,job.reason,Counter(calls))
                assert len(publications)==1 and record['state']=='completed' and len(record['steps'])==3
                assert all(step['status']=='accepted' and step['receipt']['application'] for step in record['steps'])
                assert len(helper_jobs)==1 and helper_jobs[0]['state']=='returned'
                assert any(ticket==identities['fault_ticket'] and success for ticket,success,_ in readbacks),readbacks
                assert Counter(calls)==Counter(owner_work=3,observer=1,data=1,summary=1)
                assert len([row for row in rows if row['event']['op']=='collect' and row['event']['task_id']==helper_jobs[0]['task_id']])==1
            else:
                assert job.state=='needs_reconciliation',(job.state,job.reason,Counter(calls))
                assert not publications and 'data' not in calls and 'summary' not in calls
                expected={'initial_progress':1,'helper':2,'final_dispatch':3}[phase]
                assert len(record['steps'])==expected
                if phase=='helper':
                    assert len(helper_jobs)==1 and helper_jobs[0]['state']=='dispatched'
                    assert record['state']=='waiting'
                elif phase=='final_dispatch':
                    assert len(helper_jobs)==1 and helper_jobs[0]['state']=='returned'
                else:assert not helper_jobs
            before=deepcopy((rows,notebook,records))
            stable=list(calls)
            for _ in range(2):
                assert (await request('GET')).status_code==200
                assert (await request('POST','/jobs',json=payload)).json()['job_id']==job.job_id
            await asyncio.sleep(.8)
            assert calls==stable
            assert snapshot(version)[0]['primary_publication']==state['primary_publication']
            after=snapshot(version)
            assert (after[3],after[1],after[2])==before
            with env.ws.connection(readonly=True) as ledger:
                receipts=[dict(ticket=ticket,status=json.loads(result)['status'],purpose=json.loads(grant)['purpose'])
                    for ticket,result,grant in ledger.execute('SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert len(receipts)==len({item['ticket'] for item in receipts})==len(calls)
            if fault=='paid_before_intake':assert all(item['status']=='returned' for item in receipts)
            else:assert Counter(item['status'] for item in receipts)['unknown']==1
            assert not project_closure.status(root,project)['closed']
            assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
            print('LEAD_INITIAL_RECOVERY_EVIDENCE '+json.dumps(dict(phase=phase,fault=fault,job=job.state,
                steps=len(record['steps']),publication=publications[0]['binding'] if publications else None,
                helper_work=helper_jobs[0].get('work_id') if helper_jobs else None,receipts=receipts,readbacks=readbacks,
                same_process_engineering_fault=True,actual_external_calls=0,formal_compute=0),ensure_ascii=False))
    asyncio.run(run())
