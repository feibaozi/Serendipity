from copy import deepcopy
import json
import pytest

from app.api import research_lab as api
from app.research_lab import dialogue
from app.research_lab.planning import canonical
from test_research_lab_flow_v2 import setup,ask
from test_research_lab_dialogue_u2 import env,create,grant,invoke


def closed(f,d):
    source=f._source(d['dataset_id']);source.external_allowed=False
    f.register_dataset(source);f.register_data_facts(d)


def test_closed_external_permission_allows_local_plan_not_model_replay(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch);g,r=ask(f,project,p)
    with f.ws.connection(readonly=True) as conn:
        old=conn.execute('SELECT document,source_hash FROM flow_proposals').fetchone()
        old=tuple(old)
    closed(f,d)
    monkeypatch.setattr('app.research_lab.execution.execute',lambda *a,**k:pytest.fail('no execution'))
    plan=f.prepare_plan(project,r['proposal_id'],expected_epoch=0)
    assert plan['status']=='ready_for_confirmation' and plan['analysis_source_hash']!=plan['source_hash']
    approval=f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    assert not approval['execution_started']
    with pytest.raises(ValueError):f.request_understanding(project,g,'one',simulate=lambda *a:pytest.fail('no model'))
    with f.ws.connection(readonly=True) as conn:
        assert tuple(conn.execute('SELECT document,source_hash FROM flow_proposals').fetchone())==old
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0


@pytest.mark.parametrize('change',['volume_unit','research_allowed','capability','snapshot','receipt'])
def test_closure_does_not_hide_other_changes(tmp_path,monkeypatch,change):
    f,project,p,d=setup(tmp_path,monkeypatch);_,r=ask(f,project,p);closed(f,d)
    if change in ['volume_unit','research_allowed']:
        s=f._source(d['dataset_id']);setattr(s,change,'share' if change=='volume_unit' else False);f.register_dataset(s)
    elif change=='capability':d['version']='different';f.register_data_facts(d)
    elif change=='snapshot':(f.ws.root/'synthetic.parquet').write_bytes(b'invalid')
    else:
        with f.ws.connection() as conn:conn.execute("UPDATE model_receipts SET result='{}'")
    with pytest.raises(ValueError):f.prepare_plan(project,r['proposal_id'],expected_epoch=0)


def test_new_permission_change_after_preview_invalidates_confirmation(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch);_,r=ask(f,project,p);closed(f,d)
    plan=f.prepare_plan(project,r['proposal_id'],expected_epoch=0)
    s=f._source(d['dataset_id']);s.external_allowed=True;f.register_dataset(s);f.register_data_facts(d)
    with pytest.raises(ValueError):f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)


def local(env):
    e=env;project=create(e);g=grant(e,project);r=invoke(e,project,g)
    assert r.status_code==200;closed(e.f,e.d)
    return e,project,r.json()['proposal_id']


def preview(e,project,proposal):
    r=e.client.post(f'/projects/{project}/plan-preview',json=dict(expected_epoch=0,proposal_id=proposal))
    assert r.status_code==200,r.text
    return r.json()


def test_http_preview_and_confirmation_are_distinct_no_execution(env):
    e,project,proposal=local(env);calls=len(e.calls)
    plan=preview(e,project,proposal)
    before=e.ws.db_path.read_bytes()
    view=e.client.get(f'/projects/{project}/plan');assert view.status_code==200
    assert view.json()['current'] and view.json()['approval'] is None
    assert e.ws.db_path.read_bytes()==before
    body=dict(expected_epoch=0,plan_hash=plan['plan_hash'],confirm=True)
    r=e.client.post(f'/projects/{project}/plan-confirmations',json=body)
    assert r.status_code==200,r.text
    assert not r.json()['execution_started']
    assert e.client.post(f'/projects/{project}/plan-confirmations',json=body).json()==r.json()
    assert e.client.get(f'/projects/{project}/plan').json()['approval']['is_current']
    assert len(e.calls)==calls
    with e.ws.connection(readonly=True) as conn:assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0


def test_get_missing_plan_and_workspace_never_initialize(env,tmp_path):
    e=env;project=create(e);before=e.ws.db_path.read_bytes()
    r=e.client.get(f'/projects/{project}/plan')
    assert r.status_code==200 and r.json()['plan'] is None
    assert e.ws.db_path.read_bytes()==before
    e.monkeypatch.setattr(api,'WORKSPACE_ROOT',tmp_path/'absent')
    assert e.client.get(f'/projects/{project}/plan').status_code==404
    assert not (tmp_path/'absent').exists()


def test_stale_plan_read_does_not_repair_or_allow_confirmation(env):
    e,project,proposal=local(env);plan=preview(e,project,proposal)
    s=e.f._source(e.d['dataset_id']);s.external_allowed=True;e.f.register_dataset(s);e.f.register_data_facts(e.d)
    before=e.ws.db_path.read_bytes()
    view=e.client.get(f'/projects/{project}/plan').json()
    assert view['current'] is False and 'source_changed' in view['reasons']
    assert e.ws.db_path.read_bytes()==before
    assert e.client.post(f'/projects/{project}/plan-confirmations',json=dict(expected_epoch=0,plan_hash=plan['plan_hash'],confirm=True)).status_code==409


def test_u3_http_cannot_accept_fake_authority_or_cross_project(env):
    e,project,proposal=local(env);plan=preview(e,project,proposal);other=create(e)
    body=dict(expected_epoch=0,plan_hash=plan['plan_hash'],confirm=True)
    assert e.client.post(f'/projects/{other}/plan-preview',json=dict(expected_epoch=0,proposal_id=proposal)).status_code==409
    assert e.client.post(f'/projects/{project}/plan-confirmations',json=dict(body,confirm=False)).status_code==422
    assert e.client.post(f'/projects/{project}/plan-confirmations',json=dict(body,confirmed_by='model')).status_code==422
    e.monkeypatch.setattr('app.research_lab.flow.getpass.getuser',lambda:'different')
    assert e.client.get(f'/projects/{project}/plan').status_code==403


def test_unresolved_http_plan_cannot_be_confirmed(env):
    e=env;project=create(e)
    e.p['signal']=dict(origin='unresolved',value=None,evidence=[])
    g=grant(e,project);r=invoke(e,project,g);closed(e.f,e.d)
    plan=preview(e,project,r.json()['proposal_id'])
    assert plan['status']=='needs_clarification'
    assert e.client.post(f'/projects/{project}/plan-confirmations',json=dict(expected_epoch=0,
        plan_hash=plan['plan_hash'],confirm=True)).status_code==409


def test_wrong_epoch_hash_and_snapshot_staleness_are_not_repaired(env):
    e,project,proposal=local(env);plan=preview(e,project,proposal)
    for body in [dict(expected_epoch=1,plan_hash=plan['plan_hash'],confirm=True),
                 dict(expected_epoch=0,plan_hash='a'*64,confirm=True)]:
        assert e.client.post(f'/projects/{project}/plan-confirmations',json=body).status_code==409
    (e.ws.root/'input.parquet').write_bytes(b'changed')
    before=e.ws.db_path.read_bytes()
    assert 'snapshot_changed' in e.client.get(f'/projects/{project}/plan').json()['reasons']
    assert before==e.ws.db_path.read_bytes()


def test_existing_confirmation_remains_after_identical_preview(env):
    e,project,proposal=local(env);plan=preview(e,project,proposal)
    body=dict(expected_epoch=0,plan_hash=plan['plan_hash'],confirm=True)
    approved=e.client.post(f'/projects/{project}/plan-confirmations',json=body).json()
    assert preview(e,project,proposal)==plan
    assert e.client.get(f'/projects/{project}').json()['status']=='approved'
    assert e.client.get(f'/projects/{project}/plan').json()['approval']['approval_id']==approved['approval_id']
