import getpass
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_research_lab_proposal_context import case
from app.research_lab.followup import action_history as history, proposals, Action, assess
from app.api import research_lab as api


@pytest.fixture
def env(case, monkeypatch):
    ws,h=case
    h['evidence']['refs']=['result.json#/groups']
    monkeypatch.setattr(history,'read_handoff',lambda *a:h)
    action=Action(kind='review_evidence',target_question='Review existing group counts',
        reason='Counts are already stored',decision_use='Record only descriptive clues',evidence_view='stock_event_groups')
    request=proposals.preview(ws.root,'p','ap')
    receipt=dict(request=request,origin='live_channel',status='validated',semantic_review='not_reviewed',
        raw_response=json.dumps(dict(proposals=[action.model_dump()],decision_reason='Review only')),
        assessment=assess(h,[action]))
    monkeypatch.setattr(proposals,'_read_receipts',lambda *a:[receipt])
    monkeypatch.setattr(api,'WORKSPACE_ROOT',ws.root)
    monkeypatch.setattr(api,'configured_route',lambda:{})
    monkeypatch.setattr(api.dialogue,'open_flow',lambda *a:SimpleNamespace(ws=ws))
    app=FastAPI();app.include_router(api.router)
    app.dependency_overrides[api.require_local_operator]=lambda:None
    return ws,h,receipt,TestClient(app)


def decision(env, **changes):
    ws,_,_,_=env
    panel=history.panel(ws.root,'p','ap');target=panel['targets'][0]
    result=dict(request_hash=target['request_hash'],action_index=0,target_hash=target['target_hash'],
        history_hash=panel['history_hash'],status='completed',question_resolution='unresolved',
        note='Counts read; no independent validation.',remaining_question='Coverage still unknown',
        evidence_refs=['result.json#/groups'],confirm_record=True)
    return dict(result,**changes)


def test_get_and_duplicate_completion(env):
    ws,h,r,client=env;base='/research-lab/projects/p/runs/ap/followup/action-history'
    before=ws.db_path.read_bytes()
    assert client.get(base).json()['entries']==[]
    assert before==ws.db_path.read_bytes()
    body=decision(env)
    response=client.post(base,json=body)
    assert response.status_code==200,response.text
    assert client.post(base,json=body).json()==response.json()
    entry=response.json()['entries'][0]
    assert entry['question_resolution']=='unresolved' and not entry['scientific_validation']
    assert not entry['authorized_to_execute']
    with ws.connection(readonly=True) as c:
        assert c.execute('SELECT count(*) FROM research_action_history').fetchone()[0]==1
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='flow_v2_starts'").fetchone()
    before=ws.db_path.read_bytes();client.get(base)
    assert before==ws.db_path.read_bytes()
    panel=proposals.read_panel(ws.root,'p','ap')
    assert not panel['receipts'][0]['current_assessment']['actions'][0]['can_execute']
    assert panel['receipts'][0]['assessment']['actions'][0]['can_execute']
    assert 'Human action history' in panel['preview']['messages'][1]['content']
    assert 'Coverage still unknown' not in panel['preview']['messages'][1]['content']
    assert panel['preview']['request_hash']!=r['request']['request_hash']


@pytest.mark.parametrize('change', ['source','target','stale_history','wrong_ref','no_ref','unconfirmed','wrong_owner'])
def test_guards(env,change):
    ws,h,_,_=env;body=decision(env)
    operator=getpass.getuser()
    if change=='source':h['handoff_hash']='changed'
    elif change=='target':body['target_hash']='0'*64
    elif change=='stale_history':
        first=decision(env,status='accepted');history.record(ws,'p','ap',first,operator=operator)
    elif change=='wrong_ref':body['evidence_refs']=['private/path']
    elif change=='no_ref':body['evidence_refs']=[]
    elif change=='unconfirmed':body['confirm_record']=False
    else:operator='not-the-owner'
    with pytest.raises((ValueError,PermissionError)):
        history.record(ws,'p','ap',body,operator=operator)


def test_new_question_same_view_is_not_duplicate(env):
    ws,h,r,_=env
    history.record(ws,'p','ap',decision(env),operator=getpass.getuser())
    parsed=json.loads(r['raw_response']);parsed['proposals'][0]['target_question']='A different specific question'
    r['raw_response']=json.dumps(parsed)
    r['assessment']=assess(h,[Action.model_validate(parsed['proposals'][0])])
    assert proposals.read_panel(ws.root,'p','ap')['receipts'][0]['current_assessment']['actions'][0]['can_execute']


def test_action_kind_and_terminal_boundaries(env):
    ws,h,r,_=env
    history.record(ws,'p','ap',decision(env),operator=getpass.getuser())
    with pytest.raises(ValueError,match='terminal'):
        history.record(ws,'p','ap',decision(env,status='accepted'),operator=getpass.getuser())
    parsed=json.loads(r['raw_response']);parsed['proposals'][0]=dict(kind='clarify',
        target_question='What is the intended scope?',reason='Missing intent',decision_use='Await reply')
    r['raw_response']=json.dumps(parsed)
    with pytest.raises(ValueError,match='only an evidenced'):
        history.record(ws,'p','ap',decision(env),operator=getpass.getuser())
    with pytest.raises(ValueError,match='open question'):
        history.record(ws,'p','ap',decision(env,status='needs_clarification',remaining_question=''),operator=getpass.getuser())
