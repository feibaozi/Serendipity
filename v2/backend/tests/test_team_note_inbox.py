"""Exercise the real current assignment, checkpoint, fresh application wake and data wire."""
import asyncio
from contextlib import closing
from copy import deepcopy

import getpass
import json

import sqlite3

import httpx
import pytest
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from app.main import create_app
from app.api import research_team_worker as worker,research_role_transport as tr
from app.research_lab import team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS

def test_interrupted_peer_receipt_and_explicit_inbox_ack(env,monkeypatch):
    e=env
    project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    aligned=e.client.get('/projects/'+project+'/intent-alignment').json()
    assert e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,**aligned['proposal'],
        minimum_delivery='Report current metadata scope.',confirm_intent=True)).status_code==200
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=600,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(tr.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls=[]; packets=[]
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send()
        purpose=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(purpose)
        if purpose=='owner_work':
            if body['stage_origin']['stage']=='lead':
                raw=dict(business_decision=dict(initial_answer='Inspect metadata.',minimum_delivery=body['current_business_request']['minimum_delivery'],
                    assignments=[dict(task_ref='source',role='data',goal='Report metadata scope.',completion_criteria='Scope and limitations.',refs=sorted(body['material_directory']),depends_on=[],method_delivery=None)]))
            else:raw=dict(business_decision=answer(body['current_business_request']['evidence'],'stop_round'))
        elif purpose=='observer':
            raw=dict(status='supported',finding='Only question wording was supplied.',refs=['_question'])
        elif purpose=='data':
            packets.append(body)
            step=len(packets)
            if step==1:
                raw=dict(ask_role=dict(role='observer',question='What is the evidence limit?',decision_use='Report scope.',refs=['_question'],continuation=None))
            elif step in (2,3):
                assignment=json.loads(json.loads(body['minimum_delivery'])['assignment'])
                message,=assignment['task_inbox_v1']
                assert assignment['task_inbox_v1'][message]==('unread' if step==2 else 'read')
                assert 'inbox_updates' in messages[0]['content']
                raw=dict(task_progress=dict(summary='Read the peer reply.',unresolved='Submit scope.',next_action='continue',
                    evidence_refs=['_question'],inbox_updates={message:'read' if step==2 else 'handled'}))
            else:
                assignment=json.loads(json.loads(body['minimum_delivery'])['assignment'])
                assert list(assignment['task_inbox_v1'].values())==['handled']
                raw=sample_reply('data','_question',e.p['original_text'])
        else:raise AssertionError(purpose)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(tr.model_channel,'send_once',sender)
    base=f'/api/v2/research-lab/projects/{project}/team-review'
    def counts():
        with e.ws.connection(readonly=True) as db:return tuple(db.execute('select (select count(*) from model_grants),(select count(*) from model_receipts)').fetchone())
    async def run():
        from app.research_lab import team_note_inbox as inbox,team_consultation as peer
        from threading import Event
        parked=Event(); resumed=Event(); known={}
        receive=worker.review._receive_project_role
        def interrupt(db,root,proj,version,role,packet,raw,*,producer=None):
            if role=='observer' and not resumed.is_set():
                known.update(packet=deepcopy(packet),raw=deepcopy(raw),producer=deepcopy(producer));parked.set()
                raise worker.PlatformExecutionBlocked('role_receipt_binding_invalid')
            return receive(db,root,proj,version,role,packet,raw,producer=producer)
        monkeypatch.setattr(worker.review,'_receive_project_role',interrupt)
        def app_client(app):
            return httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1')
        app=create_app()
        async with app.router.lifespan_context(app),app_client(app) as client:
            ver=(await client.get(base)).json()['review_version']
            assert (await client.post(base+'/jobs',json=dict(review_version=ver,allow_role_projection=True))).status_code==202
            for _ in range(600):
                if parked.is_set():break
                await asyncio.sleep(.05)
            assert parked.is_set(),(calls,worker.jobs(e.ws.root,project))
        assert calls==['owner_work','data','observer']
        path=worker.review.context(e.ws.root,project)[3]
        with closing(sqlite3.connect(path)) as db:
            state=dispatch.status(db,ver)
            parent,= [k for k,v in state['tasks'].items() if v['kind']=='primary']
            helper,= [k for k,v in state['tasks'].items() if v['kind']=='assistance']
            assert inbox.for_task(db,ver,parent,'data')==[]
        resumed.set()
        app=create_app()
        async with app.router.lifespan_context(app),app_client(app) as client:
            for _ in range(800):
                jobs=worker.jobs(e.ws.root,project)
                if jobs and jobs[0].state=='completed':break
                await asyncio.sleep(.05)
            else:pytest.fail(str((calls,jobs)))
            response=await client.get(base+'/tasks/'+parent+'/note',params={'review_version':ver})
            assert response.status_code==200,response.text
            notice,=response.json()['inbox']
            assert notice['origin_task_id']==notice['recipient_task_id']==parent and notice['state']=='handled'
            assert calls==['owner_work','data','observer','data','data','data','owner_work']
            with closing(sqlite3.connect(path)) as db,db:
                before=counts()
                rows_before=dispatch._history(db,ver)
                receive(db,e.ws.root,project,ver,'observer',**known)
                peer.publish_answer(db,ver,helper)
                assert dispatch._history(db,ver)==rows_before
                assert counts()==before
                assert inbox.for_task(db,ver,parent,'data')==[notice]
                assert not inbox.for_task(db,ver,helper,'observer')
                events=[r['event'] for r in dispatch._history(db,ver)]
                assert len([e for e in events if e['op']=='peer_reply'])==1
                assert len([e for e in events if e['op']=='checkpoint'])==2
    asyncio.run(run())

def test_late_evidence_only_notifies_current_explicit_successor():
    # Projection fixture only. Exercise chronology independently of the
    # service test's genuine direct receipt/transaction above.
    from app.research_lab import specialist_rounds,team_note_inbox as inbox
    with closing(sqlite3.connect(':memory:')) as db,db:
        specialist_rounds.initialize(db)
        def append(event):
            dispatch._append(db,'v',dispatch._history(db,'v'),event)
        def message(key,ref):
            append(dict(op='peer_reply',task_id='original',request_id='first-question',
                message_id=key,ref=ref,source_binding='sealed-source' if ref else None))
        def replace(old,new):
            append(dict(op='task_replaced',task_id=old,assignment=dict(task_id=new,role='data')))
        message('prior','old-source')
        replace('original','intermediate')
        message('middle','middle-source')
        replace('intermediate','current')
        message('late','private-origin-reference')
        message('without-source',None)
        old=inbox.for_task(db,'v','original','data')
        assert [r['message_id'] for r in old]==['prior','middle','late','without-source']
        assert [r['message_id'] for r in inbox.for_task(db,'v','intermediate','data')]==['middle']
        notice,=inbox.for_task(db,'v','current','data')
        assert notice==dict(message_id='late',request_id='first-question',origin_task_id='original',
            recipient_task_id='current',kind='peer_reply',source_ref=None,state='unread')
        assert not inbox.for_task(db,'v','unrelated','data')
        with pytest.raises(ValueError,match='another role'):
            inbox.for_task(db,'v','current','method')

