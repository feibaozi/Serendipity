"""All Ollama HTTP traffic is served by MockTransport. Never probe the host."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import getpass
import json
from threading import Event
import time

import httpx
import pytest

from app.api import research_team_local_reviewer as local, research_team_challenge as k4
from app.api import research_team_inbox as inbox, research_team_worker as worker, research_team_round as rounds
from app.main import create_app
from app.research_lab.planning import seal
from test_research_lab_data_registration import e
from test_research_role_transport import chain
from test_research_team_challenge import case, register, CLAIM
from test_research_team_followup import setup_task
from test_research_team_worker import Receipts

DIGEST = 'a'*64
TICKET = 'b'*64
FLAGS = dict(external_allowed=False, authorized_to_execute=False)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail('unmocked HTTP forbidden')
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setenv('HTTPS_PROXY','http://proxy.invalid:9999')
    monkeypatch.setenv('HTTP_PROXY','http://proxy.invalid:9999')
    monkeypatch.setenv('OLLAMA_HOST','https://foreign.invalid')
    monkeypatch.setenv('RESEARCH_TEAM_LOCAL_OLLAMA','verified-offline-single')
    monkeypatch.setenv('RESEARCH_TEAM_LOCAL_OLLAMA_DIGEST',DIGEST)
    monkeypatch.setattr(local,'_ram_ok',lambda: True)


def service(chat):
    calls = []
    async def handle(req):
        calls.append((req.method, req.url.path))
        assert req.url.scheme == 'http' and req.url.host == '127.0.0.1' and req.url.port == 11434
        assert 'authorization' not in req.headers
        if req.url.path == '/api/status':
            return httpx.Response(200,json={'cloud':{'disabled':True,'source':'config'}})
        if req.url.path == '/api/ps':
            return httpx.Response(200,json={'models':[dict(name=local._MODEL,model=local._MODEL,
                                                           context_length=32768,digest=DIGEST)]})
        assert req.method=='POST' and req.url.path=='/api/chat'
        body=json.loads(req.content)
        assert set(body)=={'model','messages','stream','think','options','format'}
        assert body['model']==local._MODEL and body['stream'] is body['think'] is False
        assert body['options']==dict(temperature=0,num_ctx=32768,num_predict=3072)
        result=chat(body)
        if asyncio.iscoroutine(result):
            result=await result
        if isinstance(result,httpx.Response):
            return result
        return httpx.Response(200,json=dict(done=True,done_reason='stop',model=local._MODEL,
            message=dict(role='assistant',content=json.dumps(result))))
    return local.configured_reviewer(transport=httpx.MockTransport(handle)),calls


def followup(role):
    p=dict(FLAGS,branch=role,ref='dataset',specialist_receipt='c'*64)
    return seal(['local_team_followup_lead' if role=='lead' else 'local_team_followup',p]),p


@pytest.mark.parametrize('role,stage,contract', [
    ('data',None,'Review'),('lead',None,'LeadReview'),
    ('method','targeted_review','Finding'),('lead','targeted_review','Disposition')])
def test_structured_chat(role,stage,contract):
    ticket,p=followup(role)
    if stage:
        p.update(stage=stage,affected_branch='method')
        ticket=TICKET
    def fixed(b):
        assert b['format']['title']==contract
        assert json.loads(b['messages'][1]['content'])['ticket']==ticket
        system=b['messages'][0]['content']
        expected={'data':{'K2'},'method':{'K3','K5'},'lead':{'K5'}}[role]
        assert {name for name in local.SKILLS if name+'：' in system}==expected
        reply=dict(outcome='maintain',reason='Checked the cited scope.')
        if role=='lead':
            reply.update(specialist_receipt=p['specialist_receipt'],next_step='wait_material')
            if stage:
                reply['condition']='Wait for the field dictionary.'
        elif stage:
            reply.update(ticket=ticket,outcome='unresolved')
        else:
            reply['ref']=p['ref']
        return reply
    reviewer,calls=service(fixed)
    assert reviewer(role,ticket,p)['reason']=='Checked the cited scope.'
    assert calls==[('GET','/api/status'),('GET','/api/ps'),('POST','/api/chat')]


def test_k4_frozen_messages_through_existing_receipt_and_choice_contract(case):
    args, scope, lead, _=case
    ticket=register(case,'count')['ticket']
    bound=dict(**scope,parent_receipt=lead['receipt'],ticket=ticket)
    authorized=k4.authorize_local(*args,**bound,confirmed_by=getpass.getuser())
    req=k4.claim_local(*args,**bound,authorized_ticket=authorized)['request']
    def fixed(b):
        if b['format']['title']=='Challenge':
            assert b['messages']==req['messages']
            return dict(claim_ref='claim',quote=CLAIM,refs=['claim','observation'],verdict='withdraw',
                basis=dict(ref='observation',quote='Table A: 17 rows recorded.'),reason='Bound observation contradicts claim.')
        fields=b['format']['properties']
        return dict(binding=fields['binding']['const'],work_id=fields['work_id']['const'],
                    outcome='adopt',reason='Withdraw this claim only.')
    reviewer,calls=service(fixed)
    raw=reviewer('challenge',ticket,dict(req,stage='independent_challenge'))
    review=k4.collect(*args,**bound,binding=req['binding'],raw=raw)
    choice=reviewer('lead',TICKET,dict(FLAGS,stage='independent_disposition',review=review))
    assert k4.dispose(*args,**bound,choice=choice)['outcome']=='adopt'
    assert calls.count(('POST','/api/chat'))==2


@pytest.mark.parametrize('fault',['off','digest','ram','cloud','old_server','cold','context','other_digest','redirect'])
def test_no_install_or_no_admission(monkeypatch,fault):
    calls=[]
    def http(r):
        calls.append(r.url.path)
        if fault=='redirect':
            return httpx.Response(307,headers={'location':'https://foreign.invalid/'})
        if r.url.path=='/api/status':
            if fault=='old_server':
                return httpx.Response(404)
            return httpx.Response(200,json={'cloud':dict(disabled=fault!='cloud',source='env')})
        assert r.url.path=='/api/ps'
        return httpx.Response(200,json=dict(models=[] if fault=='cold' else [
            dict(name=local._MODEL,model=local._MODEL,digest=TICKET if fault=='other_digest' else DIGEST,
                 context_length=4096 if fault=='context' else 32768)]))
    if fault=='off':
        monkeypatch.delenv('RESEARCH_TEAM_LOCAL_OLLAMA')
    if fault=='digest':
        monkeypatch.setenv('RESEARCH_TEAM_LOCAL_OLLAMA_DIGEST','')
    if fault=='ram':
        monkeypatch.setattr(local,'_ram_ok',lambda:False)
    reviewer=local.configured_reviewer(transport=httpx.MockTransport(http))
    assert reviewer is None if fault in ('off','digest') else not reviewer.ready()
    assert '/api/chat' not in calls
    if fault in ('off','digest','ram'):
        assert not calls


@pytest.mark.parametrize('fault',['redirect','foreign_ref','unsafe','oversized','misbound'])
def test_reject_without_retry(fault):
    def fixed(body):
        if fault=='redirect':
            return httpx.Response(307,headers={'Location':'http://foreign.invalid/'})
        return dict(outcome='maintain',reason='Changed.',ref='foreign')
    reviewer,calls=service(fixed)
    ticket,p=followup('data')
    if fault=='unsafe':
        p['external_allowed']=True
    if fault=='oversized':
        p['value']='x'*32768
        ticket=seal(['local_team_followup',p])
    if fault=='misbound':
        ticket=TICKET
    with pytest.raises((ValueError,RuntimeError)):
        reviewer('data',ticket,p)
    assert calls.count(('POST','/api/chat'))==int(fault in ('redirect','foreign_ref'))
    if fault=='redirect':
        assert reviewer.uncertain.is_set() and not reviewer.ready()


def test_stalled_local_http_does_not_block_authorized_team_job_or_shutdown(e,monkeypatch):
    (root,project),scope,_,_=setup_task(e,'ask_user')
    monkeypatch.setattr(inbox.api,'WORKSPACE_ROOT',root)
    body=inbox.Supplement(**scope,branch='method',material=dict(ref='user_answer',value='Use observed days.'),
                          allow_local_review=True)
    inbox.submit(root,project,body)
    started,cancelled=Event(),Event()
    async def stalled(_):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
    reviewer,calls=service(stalled)
    monkeypatch.setattr(local,'configured_reviewer',lambda:reviewer)
    other=e.f.create('合成课题：哪些分组可描述？',e.f.read(project)['dataset_id'])
    chain(e,other)
    fixed=Receipts(False,None)
    fixed.chain=worker.chain_budget.project_status(root,other)['chain']['chain_id']
    monkeypatch.setattr(worker,'team_provider',lambda *args,**kwargs:fixed)
    version=rounds.context(root,other)[2]
    async def run():
        app=create_app()
        async with app.router.lifespan_context(app):
            assert await asyncio.to_thread(started.wait,6)
            worker.enqueue(root,other,version,lambda **kw:fixed)
            for _ in range(100):
                if worker.jobs(root,other)[0].state=='completed':
                    break
                await asyncio.sleep(.05)
            assert worker.jobs(root,other)[0].state=='completed' and not cancelled.is_set()
            before=time.monotonic()
        assert cancelled.is_set() and time.monotonic()-before<3
    asyncio.run(run())
    assert calls.count(('POST','/api/chat'))==1
    assert inbox.status(root,project,False)[0]['state']=='claimed'
    never=lambda *_:pytest.fail('replayed after shutdown')
    inbox.consume_wake(root,local_review=never)
    assert not inbox.consume_wake(root,local_review=never)


def test_resource_pressure_leaves_original_wake_pending(e,monkeypatch):
    (root,project),scope,_,_=setup_task(e,'ask_user')
    monkeypatch.setattr(inbox.api,'WORKSPACE_ROOT',root)
    inbox.submit(root,project,inbox.Supplement(**scope,branch='method',allow_local_review=True,
        material=dict(ref='user_answer',value='Use observed days.')))
    reviewer,calls=service(lambda *_:pytest.fail('no inference'))
    checked=Event()
    def pressure():
        checked.set()
        return False
    monkeypatch.setattr(local,'_ram_ok',pressure)
    monkeypatch.setattr(local,'configured_reviewer',lambda:reviewer)
    async def run():
        app=create_app()
        async with app.router.lifespan_context(app):
            assert await asyncio.to_thread(checked.wait,3)
    asyncio.run(run())
    assert not calls
    row,=inbox.status(root,project,False)
    assert row['state']=='pending' and row['receipt'] is None


def test_dedicated_consumer_carries_server_side_challenge_reader(monkeypatch):
    captured=Event()
    reviewer,_=service(lambda *_:pytest.fail('no inference'))
    monkeypatch.setattr(local,'configured_reviewer',lambda:reviewer)
    monkeypatch.setattr(worker,'consume_one',lambda *_:False)
    index=lambda _:None
    seen=[]
    def inbox_tick(_,*,local_review,challenge_index=None):
        if local_review is not None:
            seen.append((local_review,challenge_index))
            captured.set()
        return False
    monkeypatch.setattr(inbox,'consume_wake',inbox_tick)
    async def run():
        app=create_app()
        app.state.local_team_challenge_index=index
        async with app.router.lifespan_context(app):
            assert await asyncio.to_thread(captured.wait,3)
    asyncio.run(run())
    assert seen and all(pair==(reviewer,index) for pair in seen)


def test_one_inference_slot_across_local_tickets():
    entered, release, second=Event(),Event(),Event()
    async def chat(_):
        entered.set()
        assert await asyncio.to_thread(release.wait,5)
        return dict(outcome='maintain',reason='Checked.',ref='dataset')
    reviewer,calls=service(chat)
    def run(n):
        _,p=followup('data')
        p['resume']=str(n)
        if n:
            second.set()
        return reviewer('data',seal(['local_team_followup',p]),p)
    with ThreadPoolExecutor(2) as pool:
        a=pool.submit(run,0)
        assert entered.wait(3)
        b=pool.submit(run,1)
        assert second.wait(3) and calls.count(('POST','/api/chat'))==1
        release.set()
        assert a.result()==b.result()
    assert calls.count(('POST','/api/chat'))==2
