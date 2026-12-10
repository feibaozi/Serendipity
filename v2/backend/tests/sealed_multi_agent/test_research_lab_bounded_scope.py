from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.research_lab.planning import seal
from app.research_lab.followup.bounded_scope import ResearchScope, assess


def case():
    scope = dict(question_hash='a'*64, source_hash='b'*64, symbols=['S1', 'S2'],
        tools=['read_evidence', 'ask_user', 'prepare_plan'], methods=[dict(
            method_id='daily_volume_association_v1', parameters={'threshold':dict(minimum=1.0, maximum=3.0)})])
    request = dict(question_hash='a'*64, source_hash='b'*64, symbols=['S1'],
        tool='prepare_plan', method=dict(method_id='daily_volume_association_v1',
            parameters={'threshold':dict(minimum=2.0, maximum=2.0)}))
    budget = dict(state='active', unknown=False, used_rounds=[], limits=dict(rounds=1),
                  remaining=dict(compute_attempts=1, rounds=1))
    return scope, request, dict(expected_scope_hash=seal(scope),budget=budget,round_number=1,method_ready=True)


def test_in_scope_is_only_handoff_not_execution():
    s,r,k=case(); before=deepcopy((s,r,k)); result=assess(s,r,**k)
    assert result['state']=='await_user_choice' and result['destination']=='candidate_review'
    assert (s,r,k)==before
    assert 'human_approval' in result['required_confirmations']
    for key in ('authorized_to_execute','automatic_next_round','external_allowed','ledger_changed','research_problem_solved'):
        assert result[key] is False


@pytest.mark.parametrize('change,blocker',[
    ('question','question_hash_changed'),('source','source_hash_changed'),
    ('population','population_out_of_scope'),('tool','tool_out_of_scope'),
    ('method','method_out_of_scope'),('parameter','parameter_out_of_scope'),
    ('parameter_set','parameter_set_changed'),('scope','scope_review_changed')])
def test_scope_cannot_expand(change,blocker):
    s,r,k=case()
    if change in ('question','source'): r[change+'_hash']='c'*64
    elif change=='population':r['symbols']=['S3']
    elif change=='tool':s['tools']=['read_evidence']; k['expected_scope_hash']=seal(s)
    elif change=='method':r['method']['method_id']='daily_metric_description_v1'
    elif change=='parameter':r['method']['parameters']['threshold']=dict(minimum=4.0,maximum=4.0)
    elif change=='parameter_set':r['method']['parameters']={}
    else:k['expected_scope_hash']='d'*64
    result=assess(s,r,**k)
    assert blocker in result['blockers'] and result['destination'] is None


@pytest.mark.parametrize('state',['expired','stopped','unbound','scope_changed'])
def test_inactive_chain_does_not_become_execution_permission(state):
    s,r,k=case();k['budget']['state']=state
    assert 'chain_'+state in assess(s,r,**k)['blockers']


def test_unknown_capacity_and_method_guards():
    s,r,k=case();k['budget'].update(unknown=True,remaining=dict(compute_attempts=0,rounds=0));k['method_ready']=False
    assert set(assess(s,r,**k)['blockers'])=={'unknown_consumption','no_compute_capacity','no_round_capacity','method_not_ready'}
    k['budget']['used_rounds']=[1]
    assert 'no_round_capacity' not in assess(s,r,**k)['blockers']


def test_round_identifier_cannot_expand_chain_limit():
    s,r,k=case();k['round_number']=2
    assert 'round_out_of_scope' in assess(s,r,**k)['blockers']


@pytest.mark.parametrize('tool',['read_evidence','ask_user'])
def test_local_read_and_clarify_do_not_spend_expired_model_budget(tool):
    s,r,k=case();r.update(tool=tool,method=None)
    k['budget'].update(state='expired',unknown=True,remaining={},used_rounds=[])
    assert assess(s,r,**k)['state']=='await_user_choice'
    r['source_hash']='e'*64
    assert assess(s,r,**k)['state']=='blocked'


@pytest.mark.parametrize('state',['pending','unknown','failed','cancelled','succeeded'])
def test_recovery_only_inspects_original_attempt(state):
    s,r,k=case();result=assess(s,r,**k,attempt_state=state)
    assert result['state']=='inspect_existing_attempt' and not result['can_handoff']
    assert result['destination']=='existing_run'
    assert not result['authorized_to_execute']


def test_invalid_contracts_rejected_and_decisions_bound():
    s,r,k=case();first=assess(s,r,**k)
    r['method']['parameters']['threshold']=dict(minimum=1.0,maximum=1.0)
    assert assess(s,r,**k)['decision_hash']!=first['decision_hash']
    r['method']['parameters']['threshold']=dict(minimum=1.0,maximum=2.0)
    with pytest.raises(ValidationError):assess(s,r,**k)
    s['symbols'].append('S1')
    with pytest.raises(ValidationError):ResearchScope.model_validate(s)
    with pytest.raises(ValueError):assess(*case()[:2],**dict(case()[2],round_number=0))
