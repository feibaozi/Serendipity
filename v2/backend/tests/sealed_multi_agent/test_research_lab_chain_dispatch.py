import getpass
import json
import pytest

from test_research_lab_description_plan import desc
from test_research_lab_dialogue_u2 import ROUTE
from app.research_lab.chain_budget import ResearchChain
from app.research_lab.followup import proposals,proposal_dispatch
from app.research_lab.followup.proposal_dispatch import LiveProposalDispatch
from app.research_lab import execution
from app.research_lab.model_access import ModelAccess
from test_research_lab_chain_budget import FixedProtocol, grant


def setup(desc,monkeypatch,**limits):
    flow,project,pid,_,_=desc
    manager=ResearchChain(flow.ws)
    budget=dict(model_calls=2,tokens=500000,cost_micros=1500000,compute_attempts=1,rounds=2)
    budget.update(limits)
    chain=manager.create(project,budget,confirmed_by=getpass.getuser(),ttl_seconds=600,mode='live')
    monkeypatch.setattr(proposals,'configured_route',lambda:ROUTE)
    handoff=dict(handoff_hash='fixed',provenance=dict(attempt_id='fixed-attempt'),
                 conclusion_type='descriptive_result',evidence=dict(existing_view='stock_volume_distribution'))
    monkeypatch.setattr(proposals,'read_handoff',lambda *a:handoff)
    service=LiveProposalDispatch(flow.ws,project,'fixed-run',live_enabled=True,chain_id=chain,round_number=1)
    return flow,project,pid,manager,chain,service


def permit(service):
    request=proposals.preview(service.workspace.root,service.project,service.approval_id)
    p=service.permit_export(request['request_hash'],getpass.getuser())
    return request,p


def test_proposal_permit_and_grant_share_chain_and_duplicate_never_sends_twice(desc,monkeypatch):
    flow,project,_,manager,chain,service=setup(desc,monkeypatch)
    request,p=permit(service)
    assert request['output_tokens']==ROUTE['max_output']
    assert request['budget_ceiling_micros']==request['reserved_cost_micros']
    wrong=LiveProposalDispatch(flow.ws,project,'fixed-run',chain_id=chain,round_number=2)
    with pytest.raises(ValueError,match='binding mismatch'):
        wrong.authorize_live(request['request_hash'],getpass.getuser(),p)
    unbound=LiveProposalDispatch(flow.ws,project,'fixed-run',live_enabled=True)
    with pytest.raises(ValueError):
        unbound.permit_export(request['request_hash'],getpass.getuser())
    g=service.authorize_live(request['request_hash'],getpass.getuser(),p)
    sent=[]
    def fixed(*args,before_send,**kwargs):
        before_send();sent.append(1)
        return dict(content='{"proposals":[],"decision_reason":"Fixed stop."}',finish_reason='stop',
                    usage=dict(prompt_tokens=20,completion_tokens=10))
    monkeypatch.setattr(proposal_dispatch,'send_once',fixed)
    receipt=service.send(g,getpass.getuser())
    assert service.send(g,getpass.getuser())==receipt and sent==[1]
    assert manager.read(chain)['usage']['model_calls']==1
    with flow.ws.connection(readonly=True) as conn:
        row=json.loads(conn.execute('SELECT document FROM model_grants WHERE grant_id=?',(g,)).fetchone()[0])
        assert row['chain_id']==chain and row['round_number']==1
        assert conn.execute('SELECT chain_id FROM proposal_permit_chains WHERE permit_id=?',(p,)).fetchone()[0]==chain
    with pytest.raises(ValueError):
        unbound.send(g,getpass.getuser())
    assert sent==[1]


@pytest.mark.parametrize('failure',['budget','stopped','unknown'])
def test_proposal_gate_refuses_without_new_transport(desc,monkeypatch,failure):
    flow,project,_,manager,chain,service=setup(desc,monkeypatch,cost_micros=1 if failure=='budget' else 1500000)
    request,p=permit(service)
    g=service.authorize_live(request['request_hash'],getpass.getuser(),p)
    calls=[]
    def fixed(*args,before_send,**kwargs):
        before_send();calls.append(1);raise TimeoutError()
    monkeypatch.setattr(proposal_dispatch,'send_once',fixed)
    if failure=='stopped':manager.stop(chain,'user_stop','fixed pause')
    elif failure=='unknown':
        service.send(g,getpass.getuser())
        assert manager.read(chain)['reason']=='unknown_consumption'
    with pytest.raises(ValueError):
        service.send(g,getpass.getuser())
    assert calls==([1] if failure=='unknown' else [])
    if failure=='budget':
        assert manager.read(chain)['reason']=='budget_exhausted' and not service.access.ledger(g)


def approved(flow,project,pid):
    plan=flow.prepare_plan(project,pid,expected_epoch=0)
    return flow.confirm_plan(project,plan['plan_hash'],expected_epoch=0)['approval_id']


@pytest.mark.parametrize('compute_attempts',[0,1])
def test_team_observation_preserves_explicit_compute_gate(desc,monkeypatch,compute_attempts):
    from app.research_lab.chain_budget import TEAM_OBSERVATION_LIMITS, before_compute

    flow,project,pid,_,_=desc
    manager=ResearchChain(flow.ws)
    chain=manager.create(project,dict(TEAM_OBSERVATION_LIMITS,compute_attempts=compute_attempts),
        confirmed_by=getpass.getuser(),ttl_seconds=600,mode='live',team_authorization='a'*64)
    calls=[]
    monkeypatch.setattr(execution,'execute',lambda *a,**kw:calls.append(1) or dict(status='cancelled'))
    with pytest.raises(ValueError):
        flow.start(project,'0'*32,chain_id=chain,round_number=1)
    approval=approved(flow,project,pid)
    with pytest.raises(ValueError):
        before_compute(flow.ws.root,chain,project,1,approval_id=approval)
    assert calls==[] and manager.read(chain)['usage']['compute_start_records']==0
    if not compute_attempts:
        with pytest.raises(ValueError):
            flow.start(project,approval,chain_id=chain,round_number=1)
        assert calls==[]
        return
    first=flow.start(project,approval,chain_id=chain,round_number=1)
    assert first['status']=='cancelled'
    assert flow.start(project,approval,chain_id=chain,round_number=1)==first
    assert calls==[1] and manager.read(chain)['usage']['compute_start_records']==1


def test_compute_start_reserves_same_transaction_and_reuses_original_record(desc,monkeypatch):
    flow,project,pid,manager,chain,_=setup(desc,monkeypatch)
    approval=approved(flow,project,pid);calls=[]
    monkeypatch.setattr(execution,'execute',lambda *a,**kw:calls.append(1) or dict(status='cancelled'))
    with pytest.raises(ValueError):flow.start(project,approval)
    first=flow.start(project,approval,chain_id=chain,round_number=1)
    manager.stop(chain,'user_stop','Stop after first fixed receipt')
    assert flow.start(project,approval,chain_id=chain,round_number=1)==first
    with pytest.raises(ValueError):
        flow.start(project,approval,chain_id=chain,round_number=2)
    assert calls==[1] and manager.read(chain)['usage']['compute_attempts']==1
    assert manager.read(chain)['usage']['compute_start_records']==1
    assert first['chain_id']==chain and first['status']=='cancelled'


@pytest.mark.parametrize('failure',['budget','stopped','unknown'])
def test_compute_start_gate_does_not_call_worker(desc,monkeypatch,failure):
    flow,project,pid,manager,chain,_=setup(desc,monkeypatch,compute_attempts=0 if failure=='budget' else 1)
    approval=approved(flow,project,pid)
    monkeypatch.setattr(execution,'execute',lambda *a,**kw:pytest.fail('worker must not run'))
    if failure=='stopped':manager.stop(chain,'user_stop','fixed pause')
    elif failure=='unknown':
        access=ModelAccess(flow.ws,ROUTE,live_enabled=True,protocol=FixedProtocol(),chain_id=chain,round_number=1)
        # A fixed unknown receipt in the original live-mode ledger, no actual transport.
        packet=dict(test_case='unknown')
        g=access.authorize(project,packet,approved_by=getpass.getuser(),max_calls=1,max_tokens=500000,
            max_cost_micros=1500000,output_tokens=ROUTE['max_output'],live_authorized=True,external_allowed=True)
        monkeypatch.setattr(FixedProtocol,'send',staticmethod(lambda *a,**kw:(_ for _ in ()).throw(TimeoutError())),raising=False)
        access.invoke(g,packet,'fixed-unknown')
    with pytest.raises(ValueError):
        flow.start(project,approval,chain_id=chain,round_number=1)
    with flow.ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM chain_compute_links').fetchone()[0]==0


def test_stop_after_reservation_before_worker_preserves_failed_original_record(desc,monkeypatch):
    from app.research_lab import chain_budget
    flow,project,pid,manager,chain,_=setup(desc,monkeypatch)
    approval=approved(flow,project,pid)
    original=chain_budget.before_compute
    def stop_before(*args,**kwargs):
        manager.stop(chain,'user_stop','Fixed stop just before worker boundary')
        return original(*args,**kwargs)
    monkeypatch.setattr(chain_budget,'before_compute',stop_before)
    monkeypatch.setattr(execution,'execute',lambda *a,**kw:pytest.fail('worker must not run'))
    result=flow.start(project,approval,chain_id=chain,round_number=1)
    assert result['status']=='failed' and result['error_type']=='ValueError'
    assert flow.start(project,approval,chain_id=chain,round_number=1)==result
    assert manager.read(chain)['usage']['compute_attempts']==1
