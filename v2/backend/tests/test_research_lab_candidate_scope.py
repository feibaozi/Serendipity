from copy import deepcopy
import json
import pytest
from test_research_lab_description_plan import desc
from test_research_lab_candidate_registration import setup_candidate
from app.research_lab.followup import scope_review as scopes,candidate_scope
from app.research_lab.followup import Action
from app.research_lab.followup.candidate_registration import submit_parameters,select_source
from app.research_lab.followup.candidate_portal import source_change_preview
from app.research_lab.chain_budget import ResearchChain,candidate_join_preview
from app.research_lab.planning import canonical,seal
from app.research_lab.dialogue import read_plan,read_runs


@pytest.fixture
def bounded(desc,monkeypatch):
    flow,project,p,source,approval,parent=setup_candidate(desc)
    action=Action(kind='new_experiment',target_question=p['original_text'],reason='Fixed test new scope.',
                  decision_use='Require new confirmation.',method_id=p['method_candidate']).model_dump()
    target=dict(target_hash='a'*64,action=action,current=True,request_hash='fixed',handoff_hash='fixed')
    h=dict(handoff_hash='fixed',provenance=dict(source_hash=seal(source.model_dump())))
    monkeypatch.setattr(scopes,'read_handoff',lambda *a:h)
    monkeypatch.setattr(scopes,'targets',lambda *a:[target])
    monkeypatch.setattr(scopes.proposal_context,'status',lambda *a:dict(review=None,valid=False))
    ResearchChain(flow.ws).create(parent,dict(model_calls=0,tokens=0,cost_micros=0,compute_attempts=3,rounds=2),
        confirmed_by=flow.owner,ttl_seconds=600,mode='live')
    def review(minimum=20.0,maximum=20.0,selected=source):
        body=dict(target_hash=target['target_hash'],dataset_id=selected.dataset_id,round_number=1,
            scope=dict(question_hash=seal(p['original_text']),source_hash=seal(selected.model_dump()),symbols=['X'],tools=['prepare_plan'],
                methods=[dict(method_id=p['method_candidate'],parameters={'lookback_sessions':dict(minimum=minimum,maximum=maximum)})]))
        preview=scopes.prepare(flow.ws.root,parent,approval['approval_id'],body)
        previous=scopes.status(flow.ws.root,parent,approval['approval_id'])['review']
        return scopes.confirm(flow.ws,parent,approval['approval_id'],dict(body,preview_hash=preview['preview_hash'],
            previous_record_hash=previous['record_hash'] if previous else None,confirm_scope=True),operator=flow.owner)
    record=review()
    return flow,project,p,source,review,record,parent


def save(bounded,p=None,scope_hash=None):
    flow,project,original,source,_,record,_=bounded
    p=deepcopy(p or original)
    for slot in ('population','metric'):
        for e in p[slot]['evidence']:e['turn_id']='t1'
    for entries in p['narrative']['evidence'].values():
        for e in entries:e['turn_id']='t1'
    return submit_parameters(flow,project,expected_epoch=0,expected_source_hash=seal(source.model_dump()),
        expected_scope_hash=scope_hash or record['record_hash'],user_text=original['original_text'],understanding=p)


def test_current_scope_saved_into_parameters_and_plan_no_execution(bounded):
    flow,project,_,_,_,record,_=bounded
    result=save(bounded)
    plan=flow.prepare_plan(project,result['proposal_id'],expected_epoch=1)
    assert plan['research_scope_binding']['scope_record_hash']==record['record_hash']
    assert not plan['approved'] and flow.read(project)['status']=='awaiting_confirmation'
    assert read_plan(flow.ws.root,project)['current']
    with flow.ws.connection(readonly=True) as c:
        assert c.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM model_grants').fetchone()[0]==0


@pytest.fixture
def bound_start(bounded,monkeypatch):
    from app.research_lab import execution
    from app.research_lab.followup import candidates,step_handoff
    from app.research_lab.followup.candidate_registration import _registration
    flow,project,_,_,_,review,parent=bounded
    p=review['preview'];binding=p['binding'];chain=binding['chain_id']
    target=dict(scopes.targets()[0],scope_assessment=dict(scope_record_hash=review['record_hash']),action_index=0)
    candidate=_registration(flow,project)['candidate']
    monkeypatch.setattr(candidates,'preview_candidate',lambda *a,**kw:dict(candidate=candidate))
    monkeypatch.setattr(step_handoff,'_selection',lambda *a:(dict(input_hash='fixture'),target))
    step_handoff.handoff(flow.ws,parent,review['approval_id'],
        dict(decision_hash='c'*64,target_hash=binding['target_hash'],confirm_handoff=True),operator=flow.owner)
    preview=candidate_join_preview(flow.ws.root,chain,project)
    ResearchChain(flow.ws).attach_candidate(chain,project,expected_candidate_hash=candidate['candidate_hash'],
        expected_preview_hash=preview['preview_hash'],confirmed_by=flow.owner)
    result=save(bounded)
    plan=flow.prepare_plan(project,result['proposal_id'],expected_epoch=1)
    approval=flow.confirm_plan(project,plan['plan_hash'],expected_epoch=1)
    calls=[]
    def fixed_execute(*args,on_prepared,**kwargs):
        calls.append(True)
        receipt=dict(attempt_id='a'*32,fingerprint='b'*64,
                     inputs={'snapshot.parquet':'c'*64,'resolved.json':'d'*64})
        on_prepared(receipt)
        return dict(receipt,status='succeeded')
    monkeypatch.setattr(execution,'execute',fixed_execute)
    return flow,project,chain,approval,calls


@pytest.mark.parametrize('case,reason',[
    ('round','scope round'),('chain','chain'),('missing_handoff','step handoff'),
    ('wrong_target','step handoff'),('wrong_candidate','step handoff'),('unknown','unknown'),
    ('same_unknown','unknown'),('other_approval','already attempted'),
])
def test_start_rejects_invalid_or_consumed_step(bound_start,case,reason):
    flow,project,chain,approval,calls=bound_start
    aid=approval['approval_id']
    with flow.ws.connection() as conn:
        if case=='missing_handoff':
            conn.execute('DELETE FROM research_step_handoffs')
        if case in ('wrong_target','wrong_candidate'):
            row=json.loads(conn.execute('SELECT document FROM research_step_handoffs').fetchone()[0])
            if case=='wrong_target':row['target_hash']='d'*64
            else:row['candidate_preview']['candidate_hash']='d'*64
            row['record_hash']=seal({k:v for k,v in row.items() if k!='record_hash'})
            conn.execute('UPDATE research_step_handoffs SET record_hash=?,document=?',(row['record_hash'],canonical(row)))
        if case in ('unknown','same_unknown','other_approval'):
            prior=aid if case=='same_unknown' else 'e'*32
            conn.execute('INSERT INTO chain_compute_links VALUES (?,?,?,?)',(chain,prior,project,1))
            if case=='other_approval':
                conn.execute('INSERT INTO flow_v2_starts VALUES (?,?)',(prior,canonical(dict(
                    approval_id=prior,plan_hash='e'*64,status='failed',chain_id=chain,round_number=1))))
    before=flow.ws.db_path.read_bytes()
    with pytest.raises(ValueError,match=reason):
        flow.start(project,aid,chain_id=('f'*32 if case=='chain' else chain),
                   round_number=2 if case=='round' else 1)
    assert not calls and flow.ws.db_path.read_bytes()==before


def test_same_approval_returns_start_receipt_once(bound_start):
    flow,project,chain,approval,calls=bound_start
    aid=approval['approval_id']
    first=flow.start(project,aid,chain_id=chain,round_number=1)
    assert first['status']=='succeeded'
    before=flow.ws.db_path.read_bytes()
    assert flow.start(project,aid,chain_id=chain,round_number=1)==first
    assert len(calls)==1 and flow.ws.db_path.read_bytes()==before
    with flow.ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM chain_compute_links').fetchone()[0]==1


@pytest.mark.parametrize('reason',[None,'handoff_missing','already_attempted','reservation_unknown','chain_unavailable'])
def test_candidate_start_hint_is_readonly(bound_start,reason):
    flow,project,chain,approval,calls=bound_start
    with flow.ws.connection() as conn:
        if reason=='handoff_missing':
            conn.execute('DELETE FROM research_step_handoffs')
        elif reason=='chain_unavailable':
            conn.execute('DELETE FROM chain_members WHERE project_id=?',(project,))
        elif reason in ('already_attempted','reservation_unknown'):
            prior='e'*32
            conn.execute('INSERT INTO chain_compute_links VALUES (?,?,?,?)',(chain,prior,project,1))
            if reason=='already_attempted':
                old=dict(approval,approval_id=prior,plan_hash='e'*64)
                conn.execute('INSERT INTO flow_v2_approvals VALUES (?,?,?,?)',(prior,project,old['plan_hash'],canonical(old)))
                conn.execute('INSERT INTO flow_v2_starts VALUES (?,?)',(prior,canonical(dict(
                    approval_id=prior,plan_hash=old['plan_hash'],status='failed',chain_id=chain,round_number=1))))
    before=flow.ws.db_path.read_bytes()
    result=read_runs(flow.ws.root,project)
    assert result['candidate_start_binding']==dict(chain_id=chain,round_number=1)
    assert result['start_blocker']==reason and result['can_start']==(reason is None)
    assert result['active_approval_id']==approval['approval_id'] and not result['reasons']
    assert not calls and flow.ws.db_path.read_bytes()==before


@pytest.mark.parametrize('change',['parameter','population','method','scope_reference'])
def test_outside_scope_no_parameter_write(bounded,change):
    flow,project,p,_,_,_,_=bounded;p=deepcopy(p);reference=None
    if change=='parameter':p['metric']['value']['lookback_sessions']=10
    elif change=='population':p['population']['value']=['Y']
    elif change=='method':p['method_candidate']='daily_volume_association_v1'
    else:reference='b'*64
    before=flow.ws.db_path.read_bytes()
    with pytest.raises(ValueError):save(bounded,p,reference)
    assert flow.ws.db_path.read_bytes()==before


def test_scope_revision_invalidates_old_parameters_approval_and_get(bounded):
    flow,project,_,_,review,_,_=bounded
    result=save(bounded);plan=flow.prepare_plan(project,result['proposal_id'],expected_epoch=1)
    approval=flow.confirm_plan(project,plan['plan_hash'],expected_epoch=1)
    review(19.0,21.0)  # Even when numeric values still fit, the approval is tied to the reviewed version.
    before=flow.ws.db_path.read_bytes()
    view=read_plan(flow.ws.root,project)
    assert not view['current'] and 'research_scope_changed' in view['reasons']
    assert not view['approval']['is_current'] and before==flow.ws.db_path.read_bytes()
    with pytest.raises(ValueError):flow.execution_contract(project,approval['approval_id'])
    with pytest.raises(ValueError):flow.confirm_plan(project,plan['plan_hash'],expected_epoch=1)
    with pytest.raises(ValueError):flow.prepare_plan(project,result['proposal_id'],expected_epoch=1)


def test_source_change_requires_explicit_new_source_scope(bounded):
    flow,project,p,source,review,_,_=bounded
    result=save(bounded);plan=flow.prepare_plan(project,result['proposal_id'],expected_epoch=1)
    approval=flow.confirm_plan(project,plan['plan_hash'],expected_epoch=1)
    other=source.model_copy(update={'dataset_id':source.dataset_id+'_other'})
    flow.register_dataset(other)
    preview=source_change_preview(flow.ws.root,project,other.dataset_id,1)
    assert 'scope_confirmation' in preview['invalidates']
    select_source(flow,project,expected_epoch=1,dataset_id=other.dataset_id,expected_source_hash=seal(other.model_dump()),
                  expected_preview_hash=preview['preview_hash'])
    assert not candidate_scope.status(flow.ws.root,project)['valid']
    with pytest.raises(ValueError):flow.execution_contract(project,approval['approval_id'])
    with pytest.raises(ValueError):candidate_scope.validate(flow.ws.root,project,p)
    new=review(selected=other)
    assert candidate_scope.validate(flow.ws.root,project,p)['scope_record_hash']==new['record_hash']
    assert flow.read(project)['plan'] is None  # Scope re-review does not restore the old plan.


def test_same_scope_duplicate_confirmation_does_not_invalidate_parameters(bounded):
    flow,project,_,_,_,record,parent=bounded
    p=record['preview'];body=dict(target_hash=p['binding']['target_hash'],dataset_id=p['binding']['dataset_id'],scope=p['scope'],round_number=1,
        preview_hash=p['preview_hash'],previous_record_hash=None,confirm_scope=True)
    save(bounded)
    assert scopes.confirm(flow.ws,parent,record['approval_id'],body,operator=flow.owner)==record
    assert candidate_scope.status(flow.ws.root,project)['valid']


@pytest.mark.parametrize('parameter',['lookback_sessions','threshold','horizon_sessions'])
def test_all_association_numeric_parameters_are_checked(monkeypatch,parameter):
    values=dict(lookback_sessions=20,threshold=2.0,horizon_sessions=5)
    scope=dict(question_hash=seal('Association'),source_hash='a'*64,symbols=['X'],tools=['prepare_plan'],
        methods=[dict(method_id='daily_volume_association_v1',parameters={
            k:dict(minimum=float(v),maximum=float(v)) for k,v in values.items()})])
    monkeypatch.setattr(candidate_scope,'current',lambda *a:dict(scope=scope,scope_record_hash='b'*64,round_number=1))
    p=dict(original_text='Association',population=dict(value=['X']),method_candidate='daily_volume_association_v1',
        signal=dict(value=dict(lookback_sessions=20,threshold=2.0)),outcome=dict(value=dict(horizon_sessions=5)))
    assert candidate_scope.validate(None,'p',p)['scope_record_hash']=='b'*64
    p['outcome' if parameter=='horizon_sessions' else 'signal']['value'][parameter]+=1
    with pytest.raises(ValueError,match='outside reviewed range'):candidate_scope.validate(None,'p',p)
