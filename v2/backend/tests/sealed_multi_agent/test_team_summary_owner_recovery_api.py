"""Same-process recovery only at the new summary owner's final business ticket."""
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
from app.research_lab import project_closure, specialist_rounds, team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary, team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('fault',['paid_before_intake','unknown'])
def test_summary_business_original_ticket_recovers_or_stays_unknown_without_new_capture(env,monkeypatch,fault):
    root=env.ws.root
    project=env.f.create('银行与科技同窗比较：保留目录依据及缺项，由负责人复查后汇总。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='d'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    fault_seen,release_fault,parked=Event(),Event(),Event()
    calls,packets,identities,readbacks=[],[],{},[]
    progress=dict(summary='已读实际目录阶段成果。',evidence_refs=['dataset'],unresolved='实际同窗研究尚未执行。',
        next_action='continue',approach='先请观察职责复查解释限制再汇总。',decision_use='决定采纳和最低交付表述。',wait_for=None)
    ask=dict(role='observer',question='现有目录回件能否证明研究完成，应保留哪些限制？',
        decision_use='用于本人最终汇总的依据和缺项判断。',refs=['dataset'],continuation=None)
    helper_reply=dict(status='supported',finding='目录只有设计线索，未提供实际同窗研究观测。',refs=['dataset'])

    def target(packet):
        return packet['stage_origin']['stage']=='summary' and bool(packet['peer_messages'])
    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='owner_work' and body['stage_origin']['stage']=='lead':
            raw=dict(business_decision=dict(initial_answer='先核目录的实际解释范围。',minimum_delivery='依据与研究前缺项。',
                assignments=[dict(task_ref='basis',role='data',goal='核目录身份及无法证明的部分。',
                    completion_criteria='保留材料出处和实际覆盖缺项。',refs=sorted(body['materials']),depends_on=[])]))
        elif slot=='data':
            raw=sample_reply('data','dataset')
        elif slot=='observer':
            task=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert task['kind']=='assistance' and task['parent_origin']['owner_work_id']==identities['owner']
            identities['helper']=task['task_id']
            raw=deepcopy(helper_reply)
        elif slot=='owner_work':
            assert body['stage_origin']['stage']=='summary'
            packets.append(deepcopy(body))
            identities['owner']=body['owner_work_id']
            if not body['prior_progress']:
                assert len(packets)==1
                raw=dict(task_progress=deepcopy(progress))
            elif not body['peer_messages']:
                assert len(packets)==2 and body['prior_progress']==[progress]
                raw=dict(ask_role=deepcopy(ask))
            else:
                assert len(packets)==3 and body['peer_messages'][0]['message']['reply']==helper_reply
                raw=dict(business_decision=answer(body['current_business_request']['evidence'],'wait_material'))
                identities['raw']=deepcopy(raw)
                if fault=='unknown':
                    fault_seen.set()
                    assert release_fault.wait(60),'Unknown business observation did not release its original transport'
                    raise OSError('Fixed original summary owner business transport unknown')
        else:
            raise AssertionError('Legacy or unexpected summary recovery slot '+slot)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    original_send=transport._Provider.owner_work
    def business_paid(provider,packet,ticket):
        if target(packet):
            identities.update(packet=deepcopy(packet),ticket=ticket,issued=packet['current_business_request']['issued_binding'])
        raw=original_send(provider,packet,ticket)
        if target(packet) and fault=='paid_before_intake' and not fault_seen.is_set():
            fault_seen.set()
            assert release_fault.wait(60),'Paid business observation did not release the original intake interruption'
            raise worker.review.RoleReceiptPending('Fixed summary owner business paid before intake')
        return raw
    monkeypatch.setattr(transport._Provider,'owner_work',business_paid)
    original_known=transport._Provider.known_owner_work
    def known(provider,packet,ticket):
        raw=original_known(provider,packet,ticket)
        if provider.route is None:readbacks.append((ticket,raw is not None))
        return raw
    monkeypatch.setattr(transport._Provider,'known_owner_work',known)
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
        path=worker.review.context(root,project)[3]
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            state=dispatch.status(db,version)
            records=owner.records(db,version)
            issued=specialist_rounds.history(db,['team_summary_evidence',version])
            return state,dispatch.ws.view(db,state['notebook']),summary._saved(db,version),records,issued
    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET')).json()['review_version']
            payload=dict(review_version=version,allow_role_projection=True)
            assert (await request('POST','/jobs',json=payload)).status_code==202
            try:
                assert await asyncio.to_thread(fault_seen.wait,40),Counter(calls)
                state,notebook,saved,records,issued=snapshot(version)
                assert saved is None and not (await request('GET')).json()['can_prepare_plan']
                summary_owner,=[record for record in records if record['stage_origin']['stage']=='summary']
                assert summary_owner['state']=='claimed' and len(summary_owner['steps'])==3
                assert summary_owner['steps'][-1]['packet']==identities['packet']
                assert [step['status'] for step in summary_owner['steps']]==['accepted','accepted','claimed']
                helper=state['tasks'][identities['helper']]
                assert helper['state']=='returned'
                helper_work=deepcopy(notebook['work'][helper['work_id']])
                previous_steps=deepcopy(summary_owner['steps'][:2])
                primary_work=deepcopy(notebook['work'][next(job['work_id'] for job in state['tasks'].values() if job['kind']=='primary')])
                initial_publication=deepcopy(state['primary_publication'])
                issued_before=deepcopy(issued)
                release_fault.set()
                deadline,previous=monotonic()+40,None
                while monotonic()<deadline:
                    job,=worker.jobs(root,project)
                    marker=(job.state,job.stage,len(calls))
                    if marker!=previous:previous,deadline=marker,monotonic()+40
                    if (fault=='paid_before_intake' and job.state=='completed') or (fault=='unknown' and job.state=='needs_reconciliation'):break
                    await asyncio.sleep(.1)
                state,notebook,saved,records,issued=snapshot(version)
                current,=[record for record in records if record['stage_origin']['stage']=='summary']
                assert state['primary_publication']==initial_publication
                assert current['steps'][:2]==previous_steps
                assert notebook['work'][helper['work_id']]==helper_work
                assert primary_work in notebook['work'].values()
                assert len(current['steps'])==3 and current['steps'][-1]['packet']==identities['packet']
                if fault=='paid_before_intake':
                    assert parked.is_set() and job.state=='completed',(job.state,job.reason)
                    assert saved is not None and current['state']=='completed'
                    final=current['steps'][-1]
                    assert final['status']=='accepted' and final['receipt']['producer']['ticket']==identities['ticket']
                    assert final['receipt']['application']==dict(kind='business_decision',binding=saved['binding'])
                    assert saved['event']['issued_binding']==identities['issued']
                    assert saved['event']['owner_result_binding']==final['result_binding']
                    assert any(ticket==identities['ticket'] and paid for ticket,paid in readbacks)
                    transport.verify_summary_completion(root,project,version,job.chain_id,saved['binding'])
                else:
                    assert job.state=='needs_reconciliation' and saved is None,(job.state,job.reason)
                    assert current['state']=='claimed' and current['steps'][-1]['status']=='claimed'
                    assert issued==issued_before,'Unknown original business ticket cannot create a new capture'
                    reader=transport._Provider(root,project,version,job.chain_id,getpass.getuser(),None,True)
                    for step in previous_steps:
                        assert reader.known_owner_work(step['packet'],step['ticket'])==step['raw']
                stable=list(calls)
                before=deepcopy(snapshot(version))
                for _ in range(2):
                    assert (await request('GET')).status_code==200
                    assert (await request('POST','/jobs',json=payload)).json()['job_id']==job.job_id
                await asyncio.sleep(.8)
                assert calls==stable and snapshot(version)==before
                assert Counter(calls)==Counter(owner_work=4,data=1,observer=1)
                with env.ws.connection(readonly=True) as ledger:
                    receipts=[dict(ticket=ticket,status=json.loads(result)['status'],raw=json.loads(result).get('understanding'))
                        for ticket,result in ledger.execute('SELECT request_key,result FROM model_receipts ORDER BY rowid')]
                    assert ledger.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                    assert ledger.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
                assert len(receipts)==len({item['ticket'] for item in receipts})==6
                original,=[item for item in receipts if item['ticket']==identities['ticket']]
                if fault=='paid_before_intake':
                    assert all(item['status']=='returned' for item in receipts) and original['raw']==identities['raw']
                else:assert Counter(item['status'] for item in receipts)==Counter(returned=5,unknown=1)
                assert not project_closure.status(root,project)['closed']
                assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                print('SUMMARY_OWNER_BUSINESS_RECOVERY '+json.dumps(dict(fault=fault,job=job.state,owner=current['owner_work_id'],
                    ticket=identities['ticket'],issued=identities['issued'],packet=identities['packet']['binding'],
                    result=current['steps'][-1]['result_binding'],saved=saved['binding'] if saved else None,
                    helper_work=helper['work_id'],receipts=receipts,readbacks=readbacks,same_process_engineering_fault=True,
                    actual_external_calls=0,formal_compute=0),ensure_ascii=False))
            finally:release_fault.set()
    asyncio.run(run())
