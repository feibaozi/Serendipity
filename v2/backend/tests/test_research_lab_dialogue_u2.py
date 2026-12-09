import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace

import httpx
import pandas as pd
from fastapi import FastAPI
import pytest

from app.api import research_lab as api
from app.research_lab import dialogue
from app.research_lab.flow_v2 import ResearchFlowV2
from app.research_lab.planning import ResearchWorkspace,DatasetCapability,digest
from app.research_lab.understanding_v2_channel import PROTOCOL
from test_research_lab_understanding_v2 import fixture

ROUTE=dict(model='deepseek-flash',endpoint='https://api.deepseek.com/v1',max_output=393216,
    input_price='1',output_price='3',extra_params={'thinking':{'type':'enabled'}},key_env='FIXTURE_ONLY')
PREFIX='/api/v2/research-lab'


@pytest.fixture
def env(tmp_path,monkeypatch):
    monkeypatch.setattr('app.research_lab.flow.getpass.getuser',lambda:'fixture-owner')
    monkeypatch.setattr('app.research_lab.dialogue.getpass.getuser',lambda:'fixture-owner')
    monkeypatch.setattr(api,'WORKSPACE_ROOT',tmp_path/'workspace')
    monkeypatch.setattr(api,'configured_route',lambda:deepcopy(ROUTE))
    p,c,d=fixture();ws=ResearchWorkspace(api.WORKSPACE_ROOT)
    path=ws.root/'input.parquet'
    pd.DataFrame([dict(stock_code='X',trade_date=day,volume=100.,close=10.,adj_factor=1.) for day in d['calendar']]).to_parquet(path)
    f=ResearchFlowV2(ws,ROUTE)
    f.register_dataset(DatasetCapability(dataset_id=d['dataset_id'],snapshot=path.name,sha256=digest(path),
        symbols=d['symbols'],calendar=d['calendar'],available_time='unknown',volume_unit='lot',
        adjustment='close_times_factor',external_allowed=True))
    f.register_data_facts(d)
    calls=[]
    def transport(route,packet,output_tokens,*,before_send):
        calls.append(deepcopy(packet));before_send()
        return dict(content=json.dumps(p),finish_reason='stop',model='fixed-transport-only',
                    usage={'prompt_tokens':50,'completion_tokens':80})
    monkeypatch.setattr(PROTOCOL,'send',transport)
    app=FastAPI();app.include_router(api.router,prefix='/api/v2')
    def request(method,path,**kwargs):
        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('127.0.0.1',5555)),base_url='http://127.0.0.1') as client:
                return await client.request(method,PREFIX+path,**kwargs)
        return asyncio.run(run())
    client=SimpleNamespace(get=lambda path,**kw:request('GET',path,**kw),post=lambda path,**kw:request('POST',path,**kw))
    return SimpleNamespace(client=client,f=f,ws=ws,p=p,d=d,calls=calls,monkeypatch=monkeypatch)


def create(e):
    r=e.client.post('/projects',json=dict(original_text=e.p['original_text'],dataset_id=e.d['dataset_id']))
    assert r.status_code==200,r.text
    return r.json()['project_id']


def quote(e,project):
    r=e.client.post(f'/projects/{project}/understanding-preview',json={'expected_epoch':0})
    assert r.status_code==200,r.text
    return r.json()


def grant(e,project,q=None):
    q=q or quote(e,project)
    r=e.client.post(f'/projects/{project}/understanding-grants',json=dict(expected_epoch=0,
        preview_hash=q['preview_hash'],confirm_external=True,confirm_cost=True))
    assert r.status_code==200,r.text
    return r.json()['grant_id']


def invoke(e,project,g,key='a'*32):
    return e.client.post(f'/projects/{project}/understanding',json=dict(expected_epoch=0,grant_id=g,request_key=key))


def test_fixed_transport_flow_is_not_plan_or_execution_approval(env):
    e=env;project=create(e);q=quote(e,project)
    assert q['output_tokens']==ROUTE['max_output'] and q['max_calls']==1
    assert q['external_payload']['original_text']==e.p['original_text']
    assert 'observations' not in q['external_payload'] and not e.calls
    g=grant(e,project,q);assert not e.calls
    result=invoke(e,project,g);assert result.status_code==200,result.text
    assert result.json()['status']=='returned' and len(e.calls)==1
    detail=e.client.get('/projects/'+project).json()
    assert detail['status']=='proposal_ready' and detail['proposal']['is_current'] is True
    assert len(detail['receipts'])==1 and 'content' not in detail['receipts'][0]
    with e.ws.connection(readonly=True) as conn:
        for table in ['flow_v2_plans','flow_v2_approvals','flow_v2_starts']:
            assert conn.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
        row=json.loads(conn.execute('SELECT document FROM model_grants').fetchone()[0])
        assert row['mode']=='live' and row['max_calls']==1 and row['external_allowed'] is True
        assert row['max_cost_micros']==q['reserved_cost_micros']
    (e.ws.root.parent/'fixed-walkthrough.json').write_text(json.dumps(dict(
        test_only=True,actual_external_calls=0,actual_model_tokens=0,actual_model_cost=0,
        preview=q,grant=row,response=result.json(),detail=detail,
        plans=0,approvals=0,starts=0),ensure_ascii=False,indent=2),encoding='utf-8')


def test_gets_are_readonly_and_missing_store_is_not_initialized(env,tmp_path):
    e=env;project=create(e);before=e.ws.db_path.read_bytes()
    assert e.client.get('/datasets').status_code==200
    assert e.client.get('/projects/'+project).status_code==200
    assert e.ws.db_path.read_bytes()==before
    e.monkeypatch.setattr(api,'WORKSPACE_ROOT',tmp_path/'missing')
    assert e.client.get('/datasets').json()==dict(initialized=False,items=[])
    assert e.client.post('/projects',json=dict(original_text='Study',dataset_id='x')).status_code==409
    assert not (tmp_path/'missing').exists()


@pytest.mark.parametrize('field',['confirm_external','confirm_cost'])
def test_both_consents_required(env,field):
    e=env;project=create(e);q=quote(e,project)
    payload=dict(expected_epoch=0,preview_hash=q['preview_hash'],confirm_external=True,confirm_cost=True)
    payload[field]=False
    assert e.client.post(f'/projects/{project}/understanding-grants',json=payload).status_code==422
    assert not e.calls


@pytest.mark.parametrize('flag',['external_allowed','research_allowed'])
def test_source_permission_cannot_be_overridden(env,flag):
    e=env;project=create(e);source=e.f._source(e.d['dataset_id']);setattr(source,flag,False);e.f.register_dataset(source)
    facts=deepcopy(e.d);facts['research_allowed']=source.research_allowed;e.f.register_data_facts(facts)
    q=quote(e,project)
    assert q['authorization_available'] is False
    assert e.client.post(f'/projects/{project}/understanding-grants',json=dict(expected_epoch=0,
        preview_hash=q['preview_hash'],confirm_external=True,confirm_cost=True)).status_code==409
    assert not e.calls


def test_unknown_price_refuses_authorization(env):
    e=env;project=create(e);route=deepcopy(ROUTE);route['input_price']=None
    e.monkeypatch.setattr(api,'configured_route',lambda:route)
    q=quote(e,project);assert q['reserved_cost_micros'] is None and not q['authorization_available']
    assert e.client.post(f'/projects/{project}/understanding-grants',json=dict(expected_epoch=0,
        preview_hash=q['preview_hash'],confirm_external=True,confirm_cost=True)).status_code==409


def test_followup_transmits_questions_and_answer_without_previous_card(env):
    from app.research_lab.understanding_v2_channel import V2Protocol, messages

    env.p['issues'] = [dict(target='signal', question='Which threshold should be used?')]
    project = create(env)
    assert invoke(env, project, grant(env, project)).status_code == 200
    reply = 'Use the clarified threshold'
    assert env.client.post(f'/projects/{project}/answers', json=dict(
        expected_epoch=0, text=reply, targets=['signal'])).status_code == 200
    packet = env.f.packet(project)
    outgoing = json.loads(messages(packet)[1]['content'])
    assert outgoing['context']['turns'][-1]['text'] == reply
    assert outgoing['previous_questions'] == env.p.get('issues', [])
    assert outgoing['previous_understanding'] is None and 'narrative' not in outgoing
    with pytest.raises(ValueError, match='question-only'):
        V2Protocol.send({}, dict(packet, previous_understanding=env.p), 1, before_send=lambda: pytest.fail())


def test_stale_quote_and_dialogue_epoch_are_rejected(env):
    e=env;project=create(e);q=quote(e,project)
    r=e.client.post(f'/projects/{project}/answers',json=dict(expected_epoch=0,text='Change threshold',targets=['signal']))
    assert r.status_code==200
    assert e.client.post(f'/projects/{project}/understanding-grants',json=dict(expected_epoch=0,
        preview_hash=q['preview_hash'],confirm_external=True,confirm_cost=True)).status_code==409
    assert not e.calls


def test_same_request_is_reused_but_new_request_exhausts_grant(env):
    e=env;project=create(e);g=grant(e,project)
    a=invoke(e,project,g);b=invoke(e,project,g)
    assert a.status_code==b.status_code==200 and a.json()['proposal_id']==b.json()['proposal_id']
    assert len(e.calls)==1
    assert invoke(e,project,g,'b'*32).status_code==409 and len(e.calls)==1


def test_cross_project_and_owner_are_rejected(env):
    e=env;project=create(e);other=create(e);g=grant(e,project)
    assert invoke(e,other,g).status_code==409 and not e.calls
    e.monkeypatch.setattr('app.research_lab.flow.getpass.getuser',lambda:'other-owner')
    assert e.client.get('/projects/'+project).status_code==403
    assert invoke(e,project,g).status_code==403 and not e.calls


def test_revoke_expiry_and_source_change_block_send(env):
    e=env;project=create(e);g=grant(e,project)
    assert e.client.post(f'/projects/{project}/understanding-grants/{g}/revoke',json={}).status_code==200
    assert invoke(e,project,g).status_code==409 and not e.calls
    g=grant(e,project)
    with e.ws.connection() as conn:
        row=json.loads(conn.execute('SELECT document FROM model_grants WHERE grant_id=?',(g,)).fetchone()[0])
        row['expires_at']=0
        conn.execute('UPDATE model_grants SET document=? WHERE grant_id=?',(json.dumps(row),g))
    assert invoke(e,project,g).status_code==409 and not e.calls
    g=grant(e,project);d=deepcopy(e.d);d['version']='changed';e.f.register_data_facts(d)
    assert invoke(e,project,g).status_code==409 and not e.calls


@pytest.mark.parametrize('failure',['transport','format'])
def test_failure_retains_receipt_and_does_not_retry_or_create_proposal(env,failure):
    e=env;project=create(e);g=grant(e,project)
    def fixed(route,packet,output_tokens,*,before_send):
        e.calls.append(packet);before_send()
        if failure=='transport':raise RuntimeError('fixed error')
        return dict(content='not json',finish_reason='stop',model='fixed',usage={'prompt_tokens':50,'completion_tokens':3})
    e.monkeypatch.setattr(PROTOCOL,'send',fixed)
    r=invoke(e,project,g);assert r.status_code==200 and r.json()['status']!='returned'
    assert invoke(e,project,g).json()==r.json() and len(e.calls)==1
    assert e.client.get('/projects/'+project).json()['proposal'] is None
    assert len(e.client.get('/projects/'+project).json()['receipts'])==1


def test_before_send_rechecks_changes_while_waiting(env):
    e=env;project=create(e);g=grant(e,project)
    def fixed(route,packet,output_tokens,*,before_send):
        e.calls.append(packet)
        e.f.answer(project,'Changed while queued',expected_epoch=0,targets=['signal'])
        before_send();pytest.fail('guard must have blocked')
    e.monkeypatch.setattr(PROTOCOL,'send',fixed)
    r=invoke(e,project,g)
    assert r.status_code==200 and r.json()['status']=='unknown'
    assert len(e.calls)==1 and e.client.get('/projects/'+project).json()['proposal'] is None


def test_client_cannot_inject_model_answer_permissions_or_route(env):
    e=env;project=create(e)
    for extra in ['understanding','simulate','route','approved_by','snapshot']:
        r=e.client.post(f'/projects/{project}/understanding',json=dict(expected_epoch=0,grant_id='a'*32,
            request_key='b'*32,**{extra:'forbidden'}))
        assert r.status_code==422
    assert not e.calls
    assert e.client.post('/projects',json=dict(original_text='Study',dataset_id='synthetic'),
        headers={'Origin':'https://example.com'}).status_code==403


@pytest.mark.parametrize('change',['route','prompt'])
def test_channel_or_prompt_change_invalidates_existing_grant(env,change):
    e=env;project=create(e);g=grant(e,project)
    if change=='route':
        route=deepcopy(ROUTE);route['output_price']='4'
        e.monkeypatch.setattr(api,'configured_route',lambda:route)
    else:
        e.monkeypatch.setattr(type(PROTOCOL),'prompt',property(lambda _: 'new frozen prompt'))
    assert invoke(e,project,g).status_code==409 and not e.calls


def test_non_json_and_unregistered_source_do_not_send(env):
    e=env
    assert e.client.post('/projects',content='{}',headers={'Content-Type':'text/plain'}).status_code==415
    assert e.client.post('/projects',json=dict(original_text='Study',dataset_id='unregistered')).status_code==409
    assert not e.calls
