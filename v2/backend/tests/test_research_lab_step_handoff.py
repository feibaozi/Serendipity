from concurrent.futures import ThreadPoolExecutor
import getpass
import json

import pytest

from test_research_lab_action_history import env,case
from app.research_lab.followup import action_history as history, step_handoff as step
from app.research_lab.followup.round_preview import coordinate


@pytest.fixture
def setup(env,monkeypatch):
    ws,h,receipt,client=env
    resources=dict(state='active',unknown=False,remaining=dict(compute_attempts=1,model_calls=0,tokens=0,cost_micros=0,rounds=0))
    def preview(*args):
        state=history.panel(ws.root,'p','ap')
        return coordinate(dict(handoff_hash=h['handoff_hash'],context_hash=None,history=state['entries'],
            targets=state['targets'],existing_view=h['evidence']['existing_view'],budget=resources,
            method_admissions={'daily_volume_association_v1':dict(ready=True,blockers=[])}))
    monkeypatch.setattr(step,'read_preview',preview)
    # These existing tests cover navigation, not the separately tested scope gate.
    monkeypatch.setattr(step.scope_review,'status',lambda *a:dict(review=None,valid=False))
    monkeypatch.setattr(step.scope_review,'gate',lambda *a:dict(can_handoff=True,scope_record_hash='fixture'))
    return ws,h,receipt,client,resources


def selection(setup,index=0):
    ws=setup[0];p=step.panel(ws.root,'p','ap')
    return dict(decision_hash=p['preview']['decision_hash'],target_hash=p['options'][index]['target_hash'],confirm_handoff=True)


def change_kind(receipt,kind):
    value=json.loads(receipt['raw_response'])
    a=value['proposals'][0];a['kind']=kind;a['evidence_view']=None
    a['method_id']='daily_volume_association_v1' if kind=='new_experiment' else None
    receipt['raw_response']=json.dumps(value)


def test_get_and_exactly_one_read_handoff(setup):
    ws,h,r,client,_=setup;base='/research-lab/projects/p/runs/ap/followup/step-handoffs'
    before=ws.db_path.read_bytes()
    assert client.get(base).json()['handoffs']==[]
    body=selection(setup)
    assert before==ws.db_path.read_bytes()
    response=client.post(base,json=body)
    assert response.status_code==200,response.text
    assert client.post(base,json=body).json()==response.json()
    record=response.json()['handoffs'][0]['record']
    assert record['destination']['kind']=='existing_result'
    for flag in ('action_completed','candidate_registered','plan_approved','authorized_to_execute','external_allowed','automatic_next_round'):
        assert record[flag] is False
    assert history.panel(ws.root,'p','ap')['entries']==[]
    with ws.connection(readonly=True) as c:
        assert c.execute('SELECT count(*) FROM research_step_handoffs').fetchone()[0]==1
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='next_plan_candidates'").fetchone()
    before=ws.db_path.read_bytes();client.get(base)
    assert ws.db_path.read_bytes()==before


def test_concurrent_duplicate_is_one_record(setup):
    ws=setup[0];body=selection(setup)
    def send():return step.handoff(ws,'p','ap',body,operator=getpass.getuser())
    with ThreadPoolExecutor(2) as pool:
        first,second=list(pool.map(lambda _:send(),range(2)))
    assert first==second
    assert len(step.panel(ws.root,'p','ap')['handoffs'])==1


@pytest.mark.parametrize('change',['fingerprint','target','source','budget','unconfirmed','completed','owner'])
def test_stale_or_illegal_selection_does_not_write(setup,change):
    ws,h,r,_,resources=setup;body=selection(setup);operator=getpass.getuser()
    if change=='fingerprint':body['decision_hash']='0'*64
    elif change=='target':body['target_hash']='0'*64
    elif change=='source':h['handoff_hash']='changed'
    elif change=='budget':resources['remaining']['tokens']=10
    elif change=='unconfirmed':body['confirm_handoff']=False
    elif change=='completed':
        from test_research_lab_action_history import decision
        history.record(ws,'p','ap',decision(setup[:4]),operator=operator)
    else:operator='other-user'
    before=ws.db_path.read_bytes()
    with pytest.raises((ValueError,PermissionError)):
        step.handoff(ws,'p','ap',body,operator=operator)
    assert before==ws.db_path.read_bytes()


def test_clarification_only_navigates(setup):
    ws,h,r,_,_=setup;change_kind(r,'clarify')
    record=step.handoff(ws,'p','ap',selection(setup),operator=getpass.getuser())
    assert record['destination']['kind']=='manual_dialogue'
    assert not record['destination']['auto_fill'] and not record['destination']['auto_send']
    assert history.panel(ws.root,'p','ap')['entries']==[]


def test_candidate_uses_existing_preview_without_registration(setup,monkeypatch):
    from app.research_lab.followup import candidates
    ws,h,r,_,resources=setup;change_kind(r,'new_experiment');calls=[]
    card=dict(candidate_hash='a'*64,question='A new bounded question',method_candidate='daily_volume_association_v1',
        approval_id=None,execution_spec=None,authorized_to_execute=False)
    def prepare(*args,**kwargs):calls.append((args,kwargs));return dict(candidate=card)
    monkeypatch.setattr(candidates,'preview_candidate',prepare)
    resources['remaining']['compute_attempts']=0
    assert step.panel(ws.root,'p','ap')['options']==[] and not calls
    resources['remaining']['compute_attempts']=1
    body=selection(setup)
    record=step.handoff(ws,'p','ap',body,operator=getpass.getuser())
    assert record['candidate_preview']==card and record['destination']['kind']=='candidate_review'
    assert calls[0][1]['expected_handoff_hash']==h['handoff_hash']
    assert step.handoff(ws,'p','ap',body,operator=getpass.getuser())==record and len(calls)==1


def test_one_choice_per_decision(setup):
    ws,h,r,_,_=setup
    value=json.loads(r['raw_response']);second=dict(value['proposals'][0],kind='clarify',
        target_question='Clarify a different scope',evidence_view=None,method_id=None)
    value['proposals'].append(second);r['raw_response']=json.dumps(value)
    first=selection(setup,0);other=selection(setup,1)
    step.handoff(ws,'p','ap',first,operator=getpass.getuser())
    with pytest.raises(ValueError,match='different action'):
        step.handoff(ws,'p','ap',other,operator=getpass.getuser())
    h['handoff_hash']='different-source'
    assert step.panel(ws.root,'p','ap')['handoffs'][0]['current'] is False
