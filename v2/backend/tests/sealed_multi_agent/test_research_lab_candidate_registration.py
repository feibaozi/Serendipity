import json
from copy import deepcopy

import pytest

from test_research_lab_description_plan import desc, proposal
from app.research_lab.followup.candidates import _compile
from app.research_lab.followup.candidate_registration import register, submit_parameters, select_source
from app.research_lab.planning import seal
from app.research_lab.followup.candidate_portal import source_change_preview


@pytest.fixture(autouse=True)
def existing_parameter_tests_scope(monkeypatch):
    from app.research_lab.followup import candidate_scope
    monkeypatch.setattr(candidate_scope,'validate',lambda *a:dict(scope_record_hash='f'*64))


def setup_candidate(desc):
    flow,parent,pid,p,preview=desc
    old_plan=flow.prepare_plan(parent,pid,expected_epoch=0)
    old_approval=flow.confirm_plan(parent,old_plan['plan_hash'],expected_epoch=0)
    h=dict(handoff_hash='fixed',provenance=dict(attempt_id='fixed',source_hash='old',snapshot_sha256='old'),
           evidence=dict(existing_view='stock_volume_distribution'))
    r=dict(status='validated',origin='fixed_fixture',request=dict(project_id=parent,
        approval_id=old_approval['approval_id'],attempt_id='fixed',handoff_hash='fixed',request_hash='fixed'),
        raw_response=json.dumps(dict(proposals=[dict(kind='new_experiment',target_question=p['original_text'],
          reason='Fixed test new scope.',decision_use='Require new confirmation.',
          method_id=p['method_candidate'])],decision_reason='Fixed test only.')))
    c=_compile(h,r,0,reviewed_by=flow.owner)['candidate']
    source=flow._source(flow.read(parent)['dataset_id'])
    result=register(flow,c,expected_hash=c['candidate_hash'],dataset_id=source.dataset_id,
                    expected_source_hash=seal(source.model_dump()))
    assert register(flow,c,expected_hash=c['candidate_hash'],dataset_id=source.dataset_id,
                    expected_source_hash=seal(source.model_dump()))==result
    return flow,result['project_id'],p,source,old_approval,parent


def submit(flow,project,p,source,epoch):
    manual=json.loads(json.dumps(p).replace('"t0"','"t1"'))
    return submit_parameters(flow,project,expected_epoch=epoch,expected_source_hash=seal(source.model_dump()),expected_scope_hash='f'*64,
                             user_text=p['original_text'],understanding=manual)


def test_new_plan_uses_existing_compiler_and_never_old_approval(desc):
    flow,project,p,source,old,parent=setup_candidate(desc)
    assert project!=parent and flow.read(project)['plan'] is None
    item=submit(flow,project,p,source,0)
    plan=flow.prepare_plan(project,item['proposal_id'],expected_epoch=1)
    assert plan['status']=='ready_for_confirmation' and not plan['approved']
    assert plan['understanding_provenance']['origin']=='human_candidate_parameters_v1'
    assert plan['execution_budget']['max_attempts']==1
    with pytest.raises(ValueError):
        flow.execution_contract(project,old['approval_id'])
    approval=flow.confirm_plan(project,plan['plan_hash'],expected_epoch=1)
    assert approval['approval_id']!=old['approval_id'] and not approval['execution_started']
    assert flow.read(parent)['status']=='approved'
    with flow.ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM model_grants').fetchone()[0]==0
    assert not source.external_allowed


def test_parameter_change_invalidates_approved_plan(desc):
    flow,project,p,source,_,_=setup_candidate(desc)
    item=submit(flow,project,p,source,0)
    plan=flow.prepare_plan(project,item['proposal_id'],expected_epoch=1)
    approval=flow.confirm_plan(project,plan['plan_hash'],expected_epoch=1)
    changed=deepcopy(p);changed['metric']['value']['lookback_sessions']=10
    item=submit(flow,project,changed,source,1)
    assert flow.read(project)['plan'] is None
    with pytest.raises(ValueError):
        flow.execution_contract(project,approval['approval_id'])
    new=flow.prepare_plan(project,item['proposal_id'],expected_epoch=2)
    assert new['plan_hash']!=plan['plan_hash'] and not new['approved']
    assert new['status']!='ready_for_confirmation'  # unsupported setting is not silently reset


def test_source_change_requires_parameters_preview_and_new_confirmation(desc):
    flow,project,p,source,_,_=setup_candidate(desc)
    item=submit(flow,project,p,source,0)
    plan=flow.prepare_plan(project,item['proposal_id'],expected_epoch=1)
    approval=flow.confirm_plan(project,plan['plan_hash'],expected_epoch=1)
    new_source=source.model_copy(update={'dataset_id':source.dataset_id+'_new'})
    flow.register_dataset(new_source)
    reviewed=source_change_preview(flow.ws.root,project,new_source.dataset_id,1)
    select_source(flow,project,expected_epoch=1,dataset_id=new_source.dataset_id,
                  expected_source_hash=seal(new_source.model_dump()),expected_preview_hash=reviewed['preview_hash'])
    assert flow.read(project)['dataset_id']==new_source.dataset_id
    assert flow.read(project)['plan'] is None and flow.read(project)['proposal_id'] is None
    with pytest.raises(ValueError):
        flow.execution_contract(project,approval['approval_id'])
    with pytest.raises(ValueError):
        select_source(flow,project,expected_epoch=2,dataset_id=source.dataset_id,expected_source_hash='wrong',
                      expected_preview_hash='wrong')
    with pytest.raises(ValueError):
        submit(flow,project,p,source,2)


def test_fabricated_quote_rejected_without_parameter_write(desc):
    flow,project,p,source,_,_=setup_candidate(desc)
    bad=deepcopy(p);bad['metric']['evidence'][0]['quote']='invented'
    before=flow.ws.db_path.read_bytes()
    with pytest.raises(ValueError):
        submit(flow,project,bad,source,0)
    assert flow.ws.db_path.read_bytes()==before


def test_budget_change_requires_new_plan_and_approval(desc,monkeypatch):
    from app.research_lab import flow_v2
    flow,project,p,source,_,_=setup_candidate(desc)
    item=submit(flow,project,p,source,0)
    plan=flow.prepare_plan(project,item['proposal_id'],expected_epoch=1)
    approval=flow.confirm_plan(project,plan['plan_hash'],expected_epoch=1)
    budget=dict(plan['execution_budget'],seconds=90)
    monkeypatch.setattr(flow_v2,'execution_budget',lambda:budget)
    with pytest.raises(ValueError):
        flow.execution_contract(project,approval['approval_id'])
    new=flow.prepare_plan(project,item['proposal_id'],expected_epoch=1)
    assert new['plan_hash']!=plan['plan_hash'] and flow.read(project)['status']=='awaiting_confirmation'
    assert new['execution_budget']['seconds']==90
