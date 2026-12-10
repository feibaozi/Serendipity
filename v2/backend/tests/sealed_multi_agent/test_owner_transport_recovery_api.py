"""Fixed normal owner transport recovery; leaf health and SDK are fixtures only."""
import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic
import httpx
from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import owner_transport_recovery as recovery, team_owner_work as owners
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_http_owner_local_failure_resumes_same_claim_after_client_exit(env,monkeypatch):
    root=env.ws.root
    project=env.f.create('短期涨跌排序与后续变化如何比较？',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=1200,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls=[];denied=[];health_calls=[];available=False
    def health(route):
        health_calls.append(route)
        return dict(route_hash=seal(route),checked_at_ns=1,accounts=[dict(account='fixture-0',http_status=200,is_available=available)])
    monkeypatch.setattr(recovery,'_probe_accounts',health)
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        purpose=build_messages.__self__.purpose.split(':')[1]
        wire_messages=messages['messages'] if native_request else messages
        body=json.loads(wire_messages[1]['content'])
        stage=body['stage_origin']['stage'] if purpose=='owner_work' else None
        if not denied:
            assert purpose=='owner_work' and stage=='lead'
            denied.append(deepcopy(messages))
            raise ValueError('fixed all accounts unavailable before transport')
        before_send();calls.append([purpose,stage])
        if stage=='lead':
            assert messages==denied[0]
            raw=dict(business_decision=dict(initial_answer='先盘点材料再交候选方法。',minimum_delivery='候选方法与材料边界。',assignments=[dict(task_ref=role,role=role,goal='交职责内候选边界。',completion_criteria='引用材料并保留限制。',refs=sorted(body['materials']),depends_on=['data','custodian'] if role=='method' else [],method_delivery='candidate' if role=='method' else None) for role in ('data','custodian','method')]))
        elif native_request:
            assert purpose=='method_harness'
            # The method role remains an actual native SDK participant. Only
            # its provider response is fixed; it does not run a research trial.
            raw=sample_reply('method','dataset')
            content=json.dumps(raw)
            return dict(content=content,tool_calls=[],
                provider_message=dict(role='assistant',content=content,tool_calls=[]),
                finish_reason='stop',usage=None)
        elif stage=='summary': raw=dict(business_decision=answer(body['current_business_request']['evidence'],'stop_round'))
        else: raw=sample_reply(purpose,'dataset')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    app=create_app();base=f'/api/v2/research-lab/projects/{project}/team-review'
    async def wait(predicate):
        deadline=monotonic()+90
        while monotonic()<deadline:
            job,=worker.jobs(root,project)
            if predicate(job): return job
            await asyncio.sleep(.05)
        raise AssertionError(([j.model_dump() for j in worker.jobs(root,project)],calls))
    async def run():
        nonlocal available
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                version=(await client.get(base)).json()['review_version']
                assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            first=await wait(lambda j:j.state=='needs_reconciliation')
        assert calls==[] and len(denied)==1
        journal=worker.review.context(root,project)[3]
        with closing(sqlite3.connect(journal)) as db:
            candidate,=owners.pending(db,version,project)
            owner_id=candidate['owner_work_id']
            state=owners.replay(db,version,owner_id)
            packet=state['claim'];ticket=state['ticket']
            prefix=db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall()
        with env.ws.connection(readonly=True) as db:
            frozen_receipts=db.execute('SELECT * FROM model_receipts ORDER BY rowid').fetchall()
            frozen_grants=db.execute('SELECT * FROM model_grants ORDER BY rowid').fetchall()
            grant=db.execute('SELECT grant_id FROM chain_model_links WHERE request_key=?',(ticket,)).fetchone()[0]
        payload=dict(review_version=version,owner_work_id=owner_id,step_binding=packet['binding'],original_ticket=ticket,original_grant=grant,request_id='8'*64,reason='Engineering fixture reviewed the exact pre-send failure; request official account health evidence.')
        url=base+'/jobs/'+first.job_id+'/owner-transport-recovery'
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            for invalid in (dict(payload,original_grant='other'),dict(payload,step_binding='f'*64),dict(payload,original_ticket='f'*64),dict(payload,health=dict(is_available=True))):
                assert (await client.post(url,json=invalid)).status_code in (400,409,422)
            assert (await client.post(url,json=payload)).status_code in (400,409)
        with env.ws.connection(readonly=True) as db:
            assert db.execute('SELECT count(*) FROM model_receipts').fetchone()[0]==1
            assert not recovery._exists(db)
        assert worker.jobs(root,project)[0].state=='needs_reconciliation'
        available=True
        # Keep one live resident; intake client itself never starts a second consumer.
        from threading import Event
        released=Event();received=[];original=worker._advance
        def advance(selected_root,row,**options):
            if row['job_id']==first.job_id:
                received.append([row['state'],row['stage']]);assert released.wait(60)
            return original(selected_root,row,**options)
        monkeypatch.setattr(worker,'_advance',advance)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                response=await client.post(url,json=payload)
                assert response.status_code==201,response.text
                saved=response.json()
                assert (await client.post(url,json=payload)).json()==saved
                assert (await client.post(url,json=dict(payload,reason='different'))).status_code in (400,409)
            assert calls==[]
            released.set()
            final=await wait(lambda j:j.state=='completed')
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                public=(await client.get(base)).json()
                assert public['summary_receipt']==final.decision['summary_receipt']
                assert (await client.post(url,json=payload)).json()==saved
        assert received==[['running',first.stage]]
        with env.ws.connection(readonly=True) as db:
            assert db.execute('SELECT * FROM model_receipts ORDER BY rowid LIMIT 1').fetchall()==frozen_receipts
            assert db.execute('SELECT * FROM model_grants ORDER BY rowid LIMIT 1').fetchall()==frozen_grants
            links=db.execute('SELECT grant_id FROM chain_model_links WHERE request_key=?',(ticket,)).fetchall()
            assert len(links)==2 and len({row[0] for row in links})==2 and grant in {row[0] for row in links}
            attempt=recovery.resolve(db,project,ticket,chain=first.chain_id,wire=denied[0])
            assert attempt['result']['status']=='returned' and attempt['pending'] is None
            assert db.execute('SELECT count(*) FROM owner_transport_recovery_sources').fetchone()[0]==1
            assert db.execute('SELECT count(*) FROM owner_transport_recovery_bindings').fetchone()[0]==1
            assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
            assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
        with closing(sqlite3.connect(journal)) as db:
            assert db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid LIMIT ?',(len(prefix),)).fetchall()==prefix
            actual=owners.replay(db,version,owner_id)
            assert actual['steps'][0]['packet']==packet
            assert actual['steps'][0]['ticket']==ticket
            assert actual['steps'][0]['receipt']['producer']['ticket']==ticket
        assert len(calls)==5
        (root/'owner-transport-recovery-proof.json').write_text(json.dumps(dict(kind='fixed_normal_owner_transport_recovery',source=saved,first=first.model_dump(),final=final.model_dump(),calls=calls,received=received,original_ticket=ticket,original_grant=grant,health='fixed_leaf_official_health',manual_engineering_recovery=True,original_records_preserved=True,formal_approvals=0,formal_starts=0,official_model_calls=0),ensure_ascii=False,indent=2),encoding='utf-8')
    asyncio.run(run())
