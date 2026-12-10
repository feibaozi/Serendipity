from copy import deepcopy
import json

import pytest

from app.research_lab.planning import canonical
from test_research_lab_flow_v2 import setup,ask


def prepared(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch)
    _,r=ask(f,project,p)
    plan=f.prepare_plan(project,r['proposal_id'],expected_epoch=0)
    return f,project,p,d,r,plan


def confirmed(tmp_path,monkeypatch):
    f,project,p,d,r,plan=prepared(tmp_path,monkeypatch)
    approval=f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    return f,project,p,d,r,plan,approval


def test_confirmation_binds_budget_without_start_and_is_idempotent(tmp_path,monkeypatch):
    monkeypatch.setattr('app.research_lab.execution.execute',lambda *a,**k:pytest.fail('no calculation'))
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    assert plan['execution_budget']==dict(seconds=120,memory_bytes=2*1024**3,output_bytes=256*1024**2,
        threads=1,max_attempts=1,model_calls_allowed=0,external_payloads_allowed=False)
    assert approval==f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    assert approval['confirmed_by']=='fixture-owner' and not approval['execution_started']
    assert not (f.ws.root/'runs').exists()


def test_handoff_read_is_pure_and_fixed(tmp_path,monkeypatch):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    before=f.ws.db_path.read_bytes()
    c=f.execution_contract(project,approval['approval_id'])
    assert c==f.execution_contract(project,approval['approval_id'])
    assert f.ws.db_path.read_bytes()==before
    assert c['entrypoint']=='app.research_lab.execution.execute'
    assert c['timeout_seconds']==120 and c['model_calls_allowed']==0
    assert c['plan_hash']==plan['plan_hash'] and not c['execution_started']


def test_explicit_start_calls_existing_service_once_with_fixed_arguments(tmp_path,monkeypatch):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    calls=[]
    def fixed(snapshot,spec,root,*,timeout_seconds):
        calls.append((snapshot,spec,root,timeout_seconds))
        return dict(status='succeeded',attempt_id='fixed-no-worker',calculation_calls=0)
    monkeypatch.setattr('app.research_lab.execution.execute',fixed)
    result=f.start(project,approval['approval_id'])
    assert result['status']=='succeeded' and len(calls)==1
    assert f.start(project,approval['approval_id'])==result and len(calls)==1
    assert calls[0][1]==plan['execution_spec'] and calls[0][3]==120
    assert calls[0][2]==str(f.ws.root/'runs')


@pytest.mark.parametrize('state',['failed','cancelled'])
def test_terminal_failure_or_cancel_does_not_retry(tmp_path,monkeypatch,state):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    calls=[]
    monkeypatch.setattr('app.research_lab.execution.execute',lambda *a,**k:calls.append(1) or dict(status=state,attempt_id='fixed'))
    result=f.start(project,approval['approval_id'])
    assert result['status']==state
    assert f.start(project,approval['approval_id'])==result and len(calls)==1


def test_dispatch_exception_is_recorded_and_never_retried(tmp_path,monkeypatch):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    calls=[]
    def fail(*a,**k):calls.append(1);raise RuntimeError('fixed failure')
    monkeypatch.setattr('app.research_lab.execution.execute',fail)
    result=f.start(project,approval['approval_id'])
    assert result['status']=='failed' and result['error_type']=='RuntimeError'
    assert f.start(project,approval['approval_id'])==result and len(calls)==1


def test_crash_reservation_is_not_implicitly_recovered(tmp_path,monkeypatch):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    def crash(*a,**k):raise KeyboardInterrupt('simulated stop')
    monkeypatch.setattr('app.research_lab.execution.execute',crash)
    with pytest.raises(KeyboardInterrupt):f.start(project,approval['approval_id'])
    monkeypatch.setattr('app.research_lab.execution.execute',lambda *a,**k:pytest.fail('must not retry'))
    assert f.start(project,approval['approval_id'])['status']=='dispatching'


def test_user_change_invalidates_old_confirmation(tmp_path,monkeypatch):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    f.answer(project,'Change threshold to 3x',expected_epoch=0,targets=['signal'])
    with pytest.raises(ValueError):f.execution_contract(project,approval['approval_id'])
    with pytest.raises(ValueError):f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)


def test_new_same_epoch_proposal_invalidates_approval(tmp_path,monkeypatch):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    p['issues']=[dict(target='outcome',question='Confirm outcome?')]
    _,other=ask(f,project,p,key='new-proposal')
    f.prepare_plan(project,other['proposal_id'],expected_epoch=0)
    with pytest.raises(ValueError):f.execution_contract(project,approval['approval_id'])


@pytest.mark.parametrize('change',['capability','source','snapshot','code'])
def test_binding_changes_invalidate_approval(tmp_path,monkeypatch,change):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    if change=='capability':
        d['version']='changed';f.register_data_facts(d)
    elif change=='source':
        source=f._source(d['dataset_id']);source.research_allowed=False;f.register_dataset(source)
    elif change=='snapshot':
        (f.ws.root/'synthetic.parquet').write_bytes(b'changed')
    else:
        monkeypatch.setattr('app.research_lab.flow_v2.execution_code_ref',lambda:'changed')
    with pytest.raises(ValueError):f.start(project,approval['approval_id'])


def test_fake_cross_project_and_owner_are_rejected(tmp_path,monkeypatch):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    other=f.create(p['original_text'],d['dataset_id'])
    for proj,aid in [(project,'invented'),(other,approval['approval_id'])]:
        with pytest.raises(ValueError):f.start(proj,aid)
    f.owner='other-user'
    with pytest.raises(PermissionError):f.execution_contract(project,approval['approval_id'])


@pytest.mark.parametrize('kind',['unresolved','unsupported','data_not_ready'])
def test_nonready_plan_cannot_be_confirmed(tmp_path,monkeypatch,kind):
    f,project,p,d=setup(tmp_path,monkeypatch)
    if kind=='unresolved':p['signal']=dict(origin='unresolved',value=None,evidence=[])
    if kind=='unsupported':p['signal']['value']['threshold']=3.0
    if kind=='data_not_ready':d['quality_ready']=False;f.register_data_facts(d)
    _,r=ask(f,project,p);plan=f.prepare_plan(project,r['proposal_id'],expected_epoch=0)
    with pytest.raises(ValueError):f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)


def test_plan_integrity_and_budget_tampering_are_rejected(tmp_path,monkeypatch):
    f,project,p,d,r,plan,approval=confirmed(tmp_path,monkeypatch)
    changed=deepcopy(plan);changed['execution_budget']['seconds']=121
    with f.ws.connection() as conn:
        conn.execute('UPDATE flow_v2_plans SET document=? WHERE project_id=? AND plan_hash=?',
            (canonical(changed),project,plan['plan_hash']))
    with pytest.raises(ValueError):f.execution_contract(project,approval['approval_id'])


def test_unapproved_and_injected_authority_or_parameters_are_rejected(tmp_path,monkeypatch):
    f,project,p,d,r,plan=prepared(tmp_path,monkeypatch)
    with pytest.raises(ValueError):f.start(project,'missing')
    with pytest.raises(ValueError):f.confirm_plan(project,'fake',expected_epoch=0)
    with pytest.raises(TypeError):f.confirm_plan(project,plan['plan_hash'],expected_epoch=0,confirmed_by='model')
    approval=f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    with pytest.raises(TypeError):f.start(project,approval['approval_id'],timeout_seconds=999)
    with pytest.raises(TypeError):f.start(project,approval['approval_id'],snapshot='outside.parquet')
