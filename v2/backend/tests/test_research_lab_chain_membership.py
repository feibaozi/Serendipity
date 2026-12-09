import getpass
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_research_lab_description_plan import desc
from test_research_lab_candidate_registration import setup_candidate,submit
from test_research_lab_dialogue_u2 import ROUTE
from test_research_lab_chain_budget import FixedProtocol,grant,answer
from app.research_lab.chain_budget import ResearchChain
from app.research_lab.model_access import ModelAccess
from app.api import research_lab as api


@pytest.fixture
def env(desc,monkeypatch):
    flow,child,p,source,parent_approval,parent=setup_candidate(desc)
    item=submit(flow,child,p,source,0)
    plan=flow.prepare_plan(child,item['proposal_id'],expected_epoch=1)
    approval=flow.confirm_plan(child,plan['plan_hash'],expected_epoch=1)
    manager=ResearchChain(flow.ws)
    chain=manager.create(parent,dict(model_calls=2,tokens=20000,cost_micros=100000,
        compute_attempts=1,rounds=2),confirmed_by=getpass.getuser(),ttl_seconds=600,mode='simulation')
    access=ModelAccess(flow.ws,ROUTE,protocol=FixedProtocol(),chain_id=chain,round_number=1)
    g,packet=grant(access,parent,1);access.invoke(g,packet,'fixed-known',simulate=answer)
    monkeypatch.setattr(api,'WORKSPACE_ROOT',flow.ws.root)
    monkeypatch.setattr(api,'configured_route',lambda:ROUTE)
    app=FastAPI();app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator]=lambda:None
    return flow,child,parent,manager,chain,plan,approval,parent_approval,TestClient(app),item


def paths(env):
    return '/research-lab/projects/'+env[1]+'/chain'


def review(env):
    response=env[8].post(paths(env)+'/membership-preview',json=dict(chain_id=env[4]))
    assert response.status_code==200,response.text
    return response.json()


def test_join_preserves_ledger_expiry_and_invalidates_prior_approval(env):
    flow,child,parent,m,c,old_plan,old_approval,parent_approval,client,item=env
    before=m.read(c);db=flow.ws.db_path.read_bytes()
    preview=review(env)
    assert db==flow.ws.db_path.read_bytes()
    assert preview['usage']['cost_micros']==25 and preview['parent_project_id']==parent
    body=dict(chain_id=c,candidate_hash=preview['candidate_hash'],preview_hash=preview['preview_hash'],confirm_join=True)
    assert client.post(paths(env)+'/membership',json=dict(body,confirm_join=False)).status_code==422
    first=client.post(paths(env)+'/membership',json=body)
    assert first.status_code==200,first.text
    after=m.read(c)
    assert after['limits']==before['limits'] and after['usage']==before['usage']
    assert after['expires_at']==before['expires_at'] and not after['authorized_to_execute']
    assert client.post(paths(env)+'/membership',json=body).json()==first.json()
    with pytest.raises(ValueError):
        flow.execution_contract(child,parent_approval['approval_id'])
    with pytest.raises(ValueError):
        flow.execution_contract(child,old_approval['approval_id'])
    new=flow.prepare_plan(child,item['proposal_id'],expected_epoch=1)
    assert new['plan_hash']!=old_plan['plan_hash'] and flow.read(child)['status']=='awaiting_confirmation'
    assert new['chain_budget_binding']['chain_id']==c
    db=flow.ws.db_path.read_bytes()
    state=client.get(paths(env)).json()
    assert db==flow.ws.db_path.read_bytes()
    assert state['membership_review']['preview']==preview
    assert state['membership_review']['confirmed_by']==flow.owner
    with flow.ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM chain_member_reviews').fetchone()[0]==1
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0


@pytest.mark.parametrize('changed',['chain','candidate','scope','usage','stop'])
def test_wrong_binding_or_stale_review_never_joins(env,changed):
    flow,child,parent,m,c,_,_,_,client,_=env
    preview=review(env)
    body=dict(chain_id=c,candidate_hash=preview['candidate_hash'],preview_hash=preview['preview_hash'],confirm_join=True)
    if changed=='chain':body['chain_id']='0'*32
    elif changed=='candidate':body['candidate_hash']='0'*64
    elif changed=='scope':
        session=flow.read(child);source=flow._source(session['dataset_id'])
        flow.register_dataset(source.model_copy(update={'volume_unit':'share'}))
    elif changed=='usage':
        access=ModelAccess(flow.ws,ROUTE,protocol=FixedProtocol(),chain_id=c,round_number=1)
        g,p=grant(access,parent,2);access.invoke(g,p,'fixed-second',simulate=answer)
    else:m.stop(c,'user_stop','fixed pause after review')
    before=flow.ws.db_path.read_bytes()
    response=client.post(paths(env)+'/membership',json=body)
    assert response.status_code==409,response.text
    # Constructor schema initialization may occur on explicit writes, but no membership or approvals are added.
    with flow.ws.connection(readonly=True) as conn:
        assert not conn.execute('SELECT 1 FROM chain_members WHERE project_id=?',(child,)).fetchone()
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
