import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_research_lab_description_plan import desc
from test_research_lab_chain_dispatch import setup, approved
from test_research_lab_dialogue_u2 import ROUTE
from app.api import research_lab as api
from app.research_lab.followup import proposals, proposal_dispatch
from app.research_lab import execution
from app.research_lab.chain_budget import ResearchChain,project_status,check_binding
import getpass


def client_for(flow,service,monkeypatch):
    monkeypatch.setattr(api,'WORKSPACE_ROOT',flow.ws.root)
    monkeypatch.setattr(api,'configured_route',lambda:ROUTE)
    app=FastAPI();app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator]=lambda:None
    app.dependency_overrides[api.proposal_live_service]=lambda:service
    return TestClient(app)


def test_live_api_binding_on_every_step_and_duplicate(desc,monkeypatch):
    flow,project,_,manager,chain,service=setup(desc,monkeypatch)
    client=client_for(flow,service,monkeypatch)
    path=f'/research-lab/projects/{project}/runs/fixed-run/followup/proposals'
    request=proposals.preview(flow.ws.root,project,'fixed-run')
    body=dict(request_hash=request['request_hash'],chain_id=chain,round_number=1)
    assert client.post(path+'/live/permit',json=dict(request_hash=request['request_hash'])).status_code==409
    assert client.post(path+'/live/permit',json=dict(request_hash=request['request_hash'],chain_id=chain)).status_code==422
    assert client.post(path+'/live/permit',json=dict(body,chain_id='0'*32)).status_code==409
    assert client.post(path+'/live/permit',json=dict(body,round_number=3)).status_code==409
    for _ in range(2):
        result=client.post(path+'/live/permit',json=body)
        assert result.status_code==200,result.text
    assert result.json()['live_dispatch']['permit_binding']==dict(chain_id=chain,round_number=1)
    assert client.post(path+'/live/confirm',json=dict(body,round_number=2)).status_code==409
    for _ in range(2):
        result=client.post(path+'/live/confirm',json=body)
        assert result.status_code==200,result.text
    assert result.json()['live_dispatch']['grant_binding']==dict(chain_id=chain,round_number=1)
    calls=[]
    def fixed(*args,before_send,**kwargs):
        before_send();calls.append(1)
        return dict(content='{"proposals":[],"decision_reason":"Fixed response only."}',finish_reason='stop',
                    usage=dict(prompt_tokens=20,completion_tokens=10))
    monkeypatch.setattr(proposal_dispatch,'send_once',fixed)
    assert client.post(path+'/live/send',json=dict(body,round_number=2)).status_code==409
    assert client.post(path+'/live/send',json=dict(request_hash=request['request_hash'])).status_code==409
    for _ in range(2):
        result=client.post(path+'/live/send',json=body)
        assert result.status_code==200,result.text
    assert calls==[1] and manager.read(chain)['usage']['model_calls']==1


@pytest.mark.parametrize('reason',['user_stop','unknown_consumption'])
def test_api_gate_cannot_be_bypassed_after_binding(desc,monkeypatch,reason):
    flow,project,_,manager,chain,service=setup(desc,monkeypatch)
    client=client_for(flow,service,monkeypatch)
    path=f'/research-lab/projects/{project}/runs/fixed-run/followup/proposals'
    body=dict(request_hash=proposals.preview(flow.ws.root,project,'fixed-run')['request_hash'],
              chain_id=chain,round_number=1)
    assert client.post(path+'/live/permit',json=body).status_code==200
    manager.stop(chain,reason,'Fixed stop receipt')
    assert client.post(path+'/live/confirm',json=body).status_code==409
    assert client.post(path+'/live/revoke',json=body).status_code==200


def test_compute_api_exact_binding_and_duplicate(desc,monkeypatch):
    flow,project,pid,manager,chain,service=setup(desc,monkeypatch)
    client=client_for(flow,service,monkeypatch)
    approval=approved(flow,project,pid)
    path=f'/research-lab/projects/{project}/start'
    body=dict(approval_id=approval,confirm_start=True,chain_id=chain,round_number=1)
    assert client.post(path,json=dict(approval_id=approval,confirm_start=True)).status_code==409
    assert client.post(path,json=dict(body,chain_id='0'*32)).status_code==409
    assert client.post(path,json=dict(body,round_number=3)).status_code==409
    # The out-of-range refusal stops the chain; explicit fresh test state is not used to bypass it.
    assert manager.read(chain)['reason']=='budget_exhausted'
    monkeypatch.setattr(execution,'execute',lambda *a,**kw:pytest.fail('stopped chain must not execute'))
    assert client.post(path,json=body).status_code==409


def test_compute_api_success_binding_is_saved_and_reused(desc,monkeypatch):
    flow,project,pid,manager,chain,service=setup(desc,monkeypatch)
    client=client_for(flow,service,monkeypatch);approval=approved(flow,project,pid);calls=[]
    monkeypatch.setattr(execution,'execute',lambda *a,**kw:calls.append(1) or dict(status='cancelled'))
    path=f'/research-lab/projects/{project}/start'
    body=dict(approval_id=approval,confirm_start=True,chain_id=chain,round_number=1)
    first=client.post(path,json=body)
    assert first.status_code==200,first.text
    assert first.json()['chain_binding']==dict(chain_id=chain,round_number=1)
    assert client.post(path,json=body).json()==first.json()
    assert client.post(path,json=dict(body,round_number=2)).status_code==409
    assert calls==[1] and manager.read(chain)['usage']['compute_attempts']==1


def test_pending_child_cannot_reset_parent_limits(desc):
    from test_research_lab_candidate_registration import setup_candidate
    flow,child,_,_,_,parent=setup_candidate(desc)
    manager=ResearchChain(flow.ws)
    limits=dict(model_calls=1,tokens=20000,cost_micros=50000,compute_attempts=1,rounds=1)
    chain=manager.create(parent,limits,confirmed_by=getpass.getuser(),ttl_seconds=600,mode='live')
    status=project_status(flow.ws.root,child)
    assert status['chain'] is None and status['membership_required'] and status['parent_chain_id']==chain
    with pytest.raises(ValueError,match='join'):
        check_binding(flow.ws.root,child,None,None)
    with pytest.raises(ValueError,match='join'):
        manager.create(child,limits,confirmed_by=getpass.getuser(),ttl_seconds=600,mode='live')
