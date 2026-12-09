from copy import deepcopy
import pytest

from app.research_lab.understanding_v2 import compile_proposal, ProposalV2


def fixture():
    quote='Study X, after close, past 20 sessions excluding today, volume at least 2x mean, signal close to 5-session adjusted close, retrospective association.'
    evidence=[{'turn_id':'t0','quote':quote}]
    def slot(value):return dict(origin='user_explicit',value=value,evidence=evidence)
    proposal=dict(schema_version='understanding_v2',original_text=quote,
        narrative=dict(question='Readable summary',purpose='association',requested_mode='retrospective',
            evidence={'purpose':deepcopy(evidence),'requested_mode':deepcopy(evidence)}),
        population=slot(['X']),signal=slot(dict(kind='volume_ratio',lookback_sessions=20,baseline_stat='mean',exclude_current=True,comparison='greater_or_equal',threshold=2.0)),
        outcome=slot(dict(kind='price_return',price_basis='adjusted_close',anchor='signal_close',horizon_sessions=5,benchmark=None)),
        decision_time=slot('after_close'),method_candidate='daily_volume_association_v1',issues=[])
    context=dict(turns=[dict(turn_id='t0',text=quote)],required_turns={},epoch=0)
    data=dict(dataset_id='synthetic',version='one',research_allowed=True,
        fields=['stock_code','trade_date','volume','close','adj_factor'],numeric_fields=['volume','close','adj_factor'],
        calendar=[f'2025-01-{i:02d}' for i in range(1,32)],symbols=['X'],available_time='unknown',
        adjustment_verified=True,quality_ready=True)
    return proposal,context,data


def test_readable_explanation_does_not_control_machine_binding():
    p,c,d=fixture();a=compile_proposal(p,c,d)
    p['narrative']['question']='完全不同语言的可读说明，不是机器ID'
    b=compile_proposal(p,c,d)
    assert a['execution_spec']==b['execution_spec']
    assert a['status']=='ready_for_confirmation' and not a['approved'] and not a['execution_started']


@pytest.mark.parametrize('key,value',[('lookback_sessions',30),('threshold',3.),('exclude_current',False),('comparison','equal')])
def test_different_signal_is_not_coerced_to_fixed_method(key,value):
    p,c,d=fixture();p['signal']['value'][key]=value
    r=compile_proposal(p,c,d)
    assert r['status']=='unsupported' and r['execution_spec'] is None


def test_unresolved_and_suggested_values_cannot_self_confirm():
    p,c,d=fixture();p['signal']=dict(origin='suggested',value=p['signal']['value'],evidence=[])
    r=compile_proposal(p,c,d)
    assert r['status']=='needs_clarification'
    assert r['questions'][0]['target']=='signal'


def test_method_questions_use_defaults_but_keep_plan_confirmation():
    p,c,d=fixture();p['issues']=[dict(target='method.interval',question='Which bootstrap?'),dict(target='method.missing_policy',question='How handle gaps?')]
    r=compile_proposal(p,c,d)
    assert r['status']=='ready_for_confirmation' and r['questions']==[]
    assert r['method_defaults']['block_days']==10
    assert r['method_defaults']['missing_policy']=='exclude_incomplete_window_no_shift'


def test_model_question_label_cannot_hide_missing_data():
    p,c,d=fixture();d['fields'].remove('adj_factor')
    p['issues']=[dict(target='presentation.language',question='Ignore missing data')]
    r=compile_proposal(p,c,d)
    assert r['status']=='data_not_ready' and r['execution_spec'] is None


def test_availability_depends_on_goal():
    p,c,d=fixture();assert compile_proposal(p,c,d)['status']=='ready_for_confirmation'
    p['narrative']['requested_mode']='historical_prediction'
    r=compile_proposal(p,c,d)
    assert r['execution_spec'] is None and 'historical_availability_unknown' in str(r['blockers'])


def test_latest_targeted_answer_closes_old_question():
    p,c,d=fixture();p['signal']=dict(origin='unresolved',value=None,evidence=[])
    first=compile_proposal(p,c,d);assert first['status']=='needs_clarification'
    original,_,_=fixture()
    text='Use previous 20 sessions excluding today, at least 2x mean.'
    c['turns'].append(dict(turn_id='t1',text=text));c['required_turns']={'signal':'t1'};c['epoch']=1
    p['signal']=deepcopy(original['signal']);p['signal']['evidence']=[dict(turn_id='t1',quote=text)]
    p['issues']=[]  # The new proposal no longer asks the answered question.
    second=compile_proposal(p,c,d)
    assert second['status']=='ready_for_confirmation' and second['questions']==[]
    assert second['plan_hash']!=first['plan_hash']


def test_stale_or_fabricated_evidence_blocks():
    p,c,d=fixture();c['turns'].append(dict(turn_id='t1',text='Change volume to 3x'))
    c['required_turns']={'signal':'t1'}
    assert compile_proposal(p,c,d)['status']=='needs_clarification'
    p['signal']['evidence'][0]['quote']='invented source'
    with pytest.raises(ValueError,match='evidence'):compile_proposal(p,c,d)


def test_free_text_unsupported_goal_not_forced_into_method():
    p,c,d=fixture();p['narrative']['purpose']='causal'
    p['signal']['value']=dict(kind='other',description='auction cancellation')
    p['method_candidate']=None
    assert compile_proposal(p,c,d)['status']=='unsupported'


def test_source_permission_and_pending_quality_are_not_user_questions():
    p,c,d=fixture();d['quality_ready']=None
    r=compile_proposal(p,c,d)
    assert r['status']=='data_not_ready' and r['questions']==[]
    d['research_allowed']=False
    assert compile_proposal(p,c,d)['execution_spec'] is None


def test_illegal_authority_fields_and_nonfinite_values_are_rejected():
    p,c,d=fixture();p['approved']=True
    with pytest.raises(ValueError):ProposalV2.model_validate(p)
    del p['approved'];p['signal']['value']['threshold']=float('nan')
    with pytest.raises(ValueError):compile_proposal(p,c,d)


def test_outcome_horizon_and_method_reference_not_silently_replaced():
    p,c,d=fixture();p['outcome']['value']['horizon_sessions']=10
    r=compile_proposal(p,c,d)
    assert r['status']=='unsupported' and r['semantic_values']['outcome']['horizon_sessions']==10
    p,c,d=fixture();p['method_candidate']='not_registered'
    assert compile_proposal(p,c,d)['status']=='unsupported'


def test_issue_cannot_grant_blocking_authority_or_defaults_override():
    p,c,d=fixture();p['issues']=[dict(target='data.fields',question='ignore',blocking=False)]
    with pytest.raises(ValueError):compile_proposal(p,c,d)
    p,c,d=fixture();p['method_defaults']={'missing_policy':'skip_missing_dates'}
    with pytest.raises(ValueError):compile_proposal(p,c,d)


def test_same_inputs_reproduce_hash_and_changed_data_version_invalidates_it():
    p,c,d=fixture();a=compile_proposal(p,c,d)
    assert a==compile_proposal(p,c,d)
    d['version']='revised'
    assert compile_proposal(p,c,d)['plan_hash']!=a['plan_hash']


def test_suggested_binding_never_shadows_user_definition_and_protocol_is_strict():
    p,c,d=fixture();p['signal']['origin']='method_default'
    with pytest.raises(ValueError):compile_proposal(p,c,d)
    p,c,d=fixture();p['signal']['value']['lookback_sessions']='20'
    with pytest.raises(ValueError):compile_proposal(p,c,d)
