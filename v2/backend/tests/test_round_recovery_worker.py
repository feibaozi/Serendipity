"""Normal restart retains waiting primary work and original peer tickets."""
import asyncio
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic
import httpx
import pytest
from app.api import research_role_transport as transport, research_team_worker as worker
from app.api import research_team_round as review
from app.main import create_app
from app.research_lab import team_dispatch as dispatch, team_research_rounds as rounds
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('paid_state', ['returned', 'unknown'])
def test_restart_preserves_waiting_main_and_original_assistance_ticket(env, monkeypatch, paid_state):
    e = env
    project = e.client.post('/projects', json={'original_text': e.p['original_text']}).json()['project_id']
    assert invoke(e, project, grant(e, project, quote(e, project))).status_code == 200
    alignment = e.client.get('/projects/'+project+'/intent-alignment').json()
    confirmed = e.client.post('/projects/'+project+'/intent-confirmations', json=dict(
        expected_epoch=0, **alignment['proposal'], minimum_delivery='Coverage boundary.', confirm_intent=True))
    assert confirmed.status_code == 200, confirmed.text
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode='live', team_authorization='a'*64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, 'configured_route', lambda: deepcopy(ROUTE))
    fault, restarted = Event(), Event()
    calls, passes = [], []
    marker = 'Peer confirms catalogue coverage is unknown.'

    def sender(route, messages, output, *, before_send, build_messages, native_request=False):
        assert not native_request
        before_send()
        purpose = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(purpose)
        if purpose == 'owner_work':
            if body['stage_origin']['stage'] == 'lead':
                raw = dict(business_decision=dict(initial_answer='Check scope.', minimum_delivery='Coverage boundary.',
                    assignments=[dict(task_ref='coverage', role='data', goal='Report coverage.',
                        completion_criteria='Use peer evidence.', refs=sorted(body['materials']), depends_on=[], method_delivery=None)]))
            else:
                raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'stop_round'))
        elif purpose == 'data':
            if calls.count('data') == 1:
                raw = dict(ask_role=dict(role='observer', question='Can the catalogue establish coverage?',
                    decision_use='State coverage limitations from the peer reply.', refs=['_question'], continuation=None))
            else:
                assert restarted.is_set() and marker in json.dumps(body)
                raw = sample_reply('data', '_question')
        else:
            assert purpose == 'observer' and calls.count('observer') == 1
            if paid_state == 'unknown':
                raise OSError('Fixed transport loss after original send; never resend.')
            raw = dict(status='unknown', finding=marker, refs=['_question'])
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    original_role = transport._Provider.role
    def interrupted_role(provider, role, packet):
        try:
            raw = original_role(provider, role, packet)
        except review.RoleReceiptPending:
            if role == 'observer' and not restarted.is_set(): fault.set()
            raise
        if role == 'observer' and not restarted.is_set():
            fault.set()
            raise review.RoleReceiptPending('Fixed crash after paid peer return, before local intake.')
        return raw
    monkeypatch.setattr(transport._Provider, 'role', interrupted_role)
    original_consume = worker._consume_job
    def consume(root, job_id, **options):
        # Suspend further consumers until the first actual app lifecycle closes.
        if fault.is_set() and not restarted.is_set(): return False
        return original_consume(root, job_id, **options)
    monkeypatch.setattr(worker, '_consume_job', consume)
    original_maintain = worker._maintain
    def maintain(*args, **options):
        result = original_maintain(*args, **options)
        if restarted.is_set(): passes.append(True)
        return result
    monkeypatch.setattr(worker, '_maintain', maintain)
    base = '/api/v2/research-lab/projects/'+project+'/team-review'

    async def wait(predicate):
        deadline = monotonic()+35
        while monotonic()<deadline:
            if predicate(): return
            await asyncio.sleep(.025)
        raise AssertionError(dict(calls=calls, jobs=[j.model_dump() for j in worker.jobs(e.ws.root,project)]))

    def snapshot(path, version):
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True) as db:
            state = dispatch.status(db,version)
            events = dispatch._history(db,version)
            current, = rounds.rounds(db,version,project).values()
        with e.ws.connection(readonly=True) as db:
            paid = db.execute('SELECT grant_id,request_key,result FROM model_receipts ORDER BY rowid').fetchall()
        return state, events, current, paid

    async def run():
        app = create_app()
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                panel = await client.get(base)
                version = panel.json()['review_version']
                queued = await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))
                assert queued.status_code == 202, queued.text
            await wait(lambda: fault.is_set() and worker.jobs(e.ws.root,project)[0].state != 'running')
        path = e.ws.root/('team-review-'+version+'.sqlite')
        before, prefix, current, paid_before = snapshot(path,version)
        main, = [t for t in before['tasks'].values() if t['kind']=='primary']
        helper, = [t for t in before['tasks'].values() if t['kind']=='assistance']
        assert main['state']=='waiting_input' and helper['state']=='dispatched'
        assert current['replies']=={} and current['ready_binding'] is None
        request = dispatch._sent(prefix, helper['task_id'])['request']
        ticket = transport.task_ticket(project,version,request)
        original_paid, = [r for r in paid_before if r[1]==ticket]
        assert json.loads(original_paid[2])['status']==paid_state
        calls_before = list(calls)
        restarted.set()
        app = create_app()
        async with app.router.lifespan_context(app):
            if paid_state == 'returned':
                await wait(lambda: worker.jobs(e.ws.root,project)[0].state=='completed')
            else:
                await wait(lambda: len(passes)>=2)
            after, events, current, paid_after = snapshot(path,version)
        assert events[:len(prefix)] == prefix
        assert [r for r in paid_after if r[1]==ticket] == [original_paid]
        assert calls.count('observer')==1
        proof = dict(paid_state=paid_state, ticket=ticket, calls_before=calls_before, calls_after=calls,
            jobs=[j.model_dump() for j in worker.jobs(e.ws.root,project)], round=current,
            tasks={k:dict(kind=t['kind'],state=t['state']) for k,t in after['tasks'].items()},
            peer_dispatches=sum(r['event'].get('op')=='dispatch' and r['event'].get('task_id')==helper['task_id'] for r in events))
        (e.ws.root.parent/'recovery-proof.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
        assert proof['peer_dispatches']==1, proof
        if paid_state == 'returned':
            assert after['tasks'][main['task_id']]['state']=='returned', proof
            assert after['tasks'][helper['task_id']]['state']=='returned', proof
            assert set(current['replies'])=={main['task_id']}, proof
            assert current['ready_binding'] is not None and current['review']['phase']=='applied', proof
            assert calls==['owner_work','data','observer','data','owner_work'], proof
        else:
            assert calls==calls_before and paid_after==paid_before, proof
            assert after['tasks'][main['task_id']]['state']=='waiting_input', proof
            assert after['tasks'][helper['task_id']]['state']=='dispatched', proof
            assert current['ready_binding'] is None and current['review'] is None, proof
    asyncio.run(run())


def test_owner_application_failure_rolls_back_and_restarts_the_same_paid_action(env, monkeypatch):
    from app.research_lab import team_owner_work as owner
    e = env
    project = e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    confirmed=e.client.post('/projects/'+project+'/intent-confirmations',json=dict(
        expected_epoch=0,**alignment['proposal'],minimum_delivery='Coverage boundary.',confirm_intent=True))
    assert confirmed.status_code==200,confirmed.text
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=1200,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    fault,restarted=Event(),Event()
    saved,calls={},[]
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        assert not native_request
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='data':raw=sample_reply('data','_question')
        elif body['stage_origin']['stage']=='lead':
            raw=dict(business_decision=dict(initial_answer='Check scope.',minimum_delivery='Coverage boundary.',
                assignments=[dict(task_ref='coverage',role='data',goal='Report coverage.',
                    completion_criteria='State limits.',refs=sorted(body['materials']),depends_on=[],method_delivery=None)]))
        else:
            raw=dict(business_decision=answer(body['current_business_request']['evidence'],'stop_round'))
            saved['raw']=raw
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    real_receive,real_apply=owner.receive,owner.record_application
    def receive(db,version,work_id,**options):
        state=owner.replay(db,version,work_id)
        if state['claim']['stage_origin']['stage']=='summary' and not restarted.is_set():
            saved.update(owner_work_id=work_id,packet=state['claim'],
                prefix=db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall())
        return real_receive(db,version,work_id,**options)
    def apply(db,version,work_id,**options):
        result=real_apply(db,version,work_id,**options)
        if work_id==saved.get('owner_work_id') and not restarted.is_set():
            fault.set()
            raise RuntimeError('Fixed interruption after actual application, before transaction commit.')
        return result
    monkeypatch.setattr(owner,'receive',receive)
    monkeypatch.setattr(owner,'record_application',apply)
    real_consume=worker._consume_job
    def consume(root,job_id,**options):
        if fault.is_set() and not restarted.is_set():return False
        return real_consume(root,job_id,**options)
    monkeypatch.setattr(worker,'_consume_job',consume)
    base='/api/v2/research-lab/projects/'+project+'/team-review'
    async def wait(predicate):
        deadline=monotonic()+35
        while monotonic()<deadline:
            if predicate():return
            await asyncio.sleep(.025)
        raise AssertionError(dict(calls=calls,jobs=[j.model_dump() for j in worker.jobs(e.ws.root,project)]))
    async def run():
        app=create_app()
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                panel=await client.get(base)
                version=panel.json()['review_version']
                queued=await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))
                assert queued.status_code==202,queued.text
            await wait(lambda:fault.is_set() and worker.jobs(e.ws.root,project)[0].state!='running')
        path=e.ws.root/('team-review-'+version+'.sqlite')
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
            assert db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall()==saved['prefix']
            state=owner.replay(db,version,saved['owner_work_id'])
            assert state['state']=='claimed' and state['steps'][-1]['raw'] is None
            current,=rounds.rounds(db,version,project).values()
            assert current['review'] is None
        with e.ws.connection(readonly=True) as db:
            paid_before=db.execute('SELECT grant_id,request_key,result FROM model_receipts ORDER BY rowid').fetchall()
            original_ledger={table:db.execute('SELECT * FROM '+table+' ORDER BY rowid').fetchall()
                for table in ('model_receipts','model_grants','chain_model_links')}
        ticket=owner.ticket(saved['packet'])
        paid,=[r for r in paid_before if r[1]==ticket]
        assert json.loads(paid[2])['status']=='returned'
        calls_before=list(calls)
        restarted.set()
        app=create_app()
        async with app.router.lifespan_context(app):
            await wait(lambda:worker.jobs(e.ws.root,project)[0].state=='completed')
        with e.ws.connection(readonly=True) as db:
            assert db.execute('SELECT grant_id,request_key,result FROM model_receipts ORDER BY rowid').fetchall()==paid_before
            assert {table:db.execute('SELECT * FROM '+table+' ORDER BY rowid').fetchall()
                for table in original_ledger}==original_ledger
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
            state=owner.replay(db,version,saved['owner_work_id'])
            events=owner.history(db,version,saved['owner_work_id'])
            current,=rounds.rounds(db,version,project).values()
        assert calls==calls_before==['owner_work','data','owner_work']
        assert state['state']=='completed' and len(state['steps'])==1
        assert state['steps'][0]['packet']==saved['packet'] and state['steps'][0]['raw']==saved['raw']
        assert sum(r['event']['op']=='application' for r in events)==1
        assert current['review']['phase']=='applied'
        (e.ws.root.parent/'owner-atomic-recovery-proof.json').write_text(json.dumps(dict(
            original_ticket=ticket,calls=calls,owner_work_id=saved['owner_work_id'],
            journal_prefix_count=len(saved['prefix']),round=current,steps=state['steps']),indent=2),encoding='utf-8')
    asyncio.run(run())
