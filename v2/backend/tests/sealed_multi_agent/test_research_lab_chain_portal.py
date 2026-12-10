import getpass
import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_research_lab_description_plan import desc
from test_research_lab_dialogue_u2 import ROUTE
from test_research_lab_chain_budget import context, grant, answer
from app.api import research_lab as api


def client_for(flow,monkeypatch):
    monkeypatch.setattr(api,'WORKSPACE_ROOT',flow.ws.root)
    monkeypatch.setattr(api,'configured_route',lambda:ROUTE)
    app=FastAPI();app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator]=lambda:None
    return TestClient(app)


def test_create_chain_confirmation_scope_and_get_readonly(desc,monkeypatch):
    flow,project,_,_,_=desc
    client=client_for(flow,monkeypatch);path='/research-lab/projects/'+project+'/chain'
    before=flow.ws.db_path.read_bytes()
    empty=client.get(path).json()
    assert empty['chain'] is None and before==flow.ws.db_path.read_bytes()
    limits=dict(model_calls=2,tokens=20000,cost_micros=50000,compute_attempts=1,rounds=2)
    body=dict(scope_hash=empty['scope_hash'],limits=limits,ttl_seconds=600,confirm_limits=True)
    assert client.post(path,json=dict(body,confirm_limits=False)).status_code==422
    assert client.post(path,json=dict(body,scope_hash='f'*64)).status_code==409
    result=client.post(path,json=body)
    assert result.status_code==200,result.text
    chain=result.json()['chain']
    assert chain['limits']==limits and not chain['authorized_to_execute']
    assert chain['dispatch_integration']=='explicit_binding_required'
    assert client.post(path,json=body).status_code==409
    before=flow.ws.db_path.read_bytes()
    assert client.get(path).json()['chain']==chain
    assert before==flow.ws.db_path.read_bytes()
    with flow.ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM model_grants').fetchone()[0]==0


def test_stop_resume_preserve_actual_ledger_and_expiry(desc,monkeypatch):
    flow,project,manager,chain,access=context(desc)
    g,p=grant(access,project,1)
    access.invoke(g,p,'fixed',simulate=answer)
    client=client_for(flow,monkeypatch);path='/research-lab/projects/'+project+'/chain'
    original=client.get(path).json()['chain']
    stop=dict(state_hash=original['state_hash'],reason='user_stop',detail='Explicit fixed pause.',confirm_stop=True)
    assert client.post(path+'/stop',json=dict(stop,state_hash='0'*64)).status_code==409
    stopped=client.post(path+'/stop',json=stop).json()['chain']
    assert stopped['resume_blockers']==[]
    body=dict(state_hash=stopped['state_hash'],resolution='User confirms original remaining limits.',confirm_resume=True)
    response=client.post(path+'/resume',json=body)
    assert response.status_code==200,response.text
    resumed=response.json()['chain']
    assert resumed['limits']==original['limits'] and resumed['usage']==original['usage']
    assert resumed['expires_at']==original['expires_at']
    assert len(resumed['history'])==2 and resumed['usage']['model_calls']==1
    assert client.post(path+'/resume',json=body).status_code==409
    assert len(access.ledger(g))==1


@pytest.mark.parametrize('reason',['unknown_consumption','goal_answered','scope_changed'])
def test_resume_cannot_bypass_unknown_or_strong_stop(desc,monkeypatch,reason):
    flow,project,manager,chain,access=context(desc)
    if reason=='unknown_consumption':
        g,p=grant(access,project,1)
        def timeout(*args):raise TimeoutError()
        access.invoke(g,p,'fixed-timeout',simulate=timeout)
    else:
        manager.stop(chain,reason,'Explicit fixed stop evidence.')
    client=client_for(flow,monkeypatch);path='/research-lab/projects/'+project+'/chain'
    state=client.get(path).json()['chain']
    assert state['resume_blockers']
    before=flow.ws.db_path.read_bytes()
    response=client.post(path+'/resume',json=dict(state_hash=state['state_hash'],
        resolution='Do not accept this bypass.',confirm_resume=True))
    assert response.status_code==409
    assert before==flow.ws.db_path.read_bytes()
    assert client.get(path).json()['chain']['usage']==state['usage']


def test_expired_chain_get_only_projects_state_without_repair(desc,monkeypatch):
    flow,project,manager,chain,_=context(desc)
    with flow.ws.connection() as conn:
        row=conn.execute('SELECT document FROM research_chains WHERE chain_id=?',(chain,)).fetchone()
        document=json.loads(row['document']);document['expires_at']=0
        conn.execute('UPDATE research_chains SET document=? WHERE chain_id=?',(json.dumps(document),chain))
    client=client_for(flow,monkeypatch)
    before=flow.ws.db_path.read_bytes()
    result=client.get('/research-lab/projects/'+project+'/chain').json()['chain']
    assert result['state']=='active' and result['effective_state']=='expired'
    assert 'expired' in result['resume_blockers'] and not result['history']
    assert before==flow.ws.db_path.read_bytes()
