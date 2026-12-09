"""Q01-Q14: explicitly derived contract fixtures and synthetic controls."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.research_lab.understanding_v2 import compile_proposal
from test_research_lab_understanding_v2 import fixture

AUDIT = Path(__file__).resolve().parents[2] / 'docs/audits/2026-11-16-research-lab-v2-understanding-cases'
LIVE = json.loads((AUDIT / 'live-results.json').read_text(encoding='utf-8'))
DATA = json.loads((AUDIT / 'synthetic-data-facts.json').read_text(encoding='utf-8'))['data']


@pytest.mark.parametrize('qid,cid,status,questions', [
    ('Q01','U01','ready_for_confirmation',set()),
    ('Q02','U02','needs_clarification',{'signal'}),
    ('Q03','U02-F','ready_for_confirmation',set()),
    ('Q04','U03','needs_clarification',{'outcome','decision_time'}),
    ('Q05','U03-F','ready_for_confirmation',set()),
    ('Q06','U04','unsupported',{'signal','outcome'}),
    ('Q07','U05','unsupported',{'signal'}),
    ('Q08','U06','unsupported',{'signal','outcome','decision_time'}),
], ids=lambda v: v if isinstance(v,str) and v.startswith('Q') else None)
def test_derived_receipt_question_closure(qid,cid,status,questions):
    row = next(row for row in LIVE['records'] if row['case_id']==cid)
    proposal = deepcopy(row['record']['receipt']['understanding'])
    context = deepcopy(row['dispatch']['packet']['context'])
    # Program-only derived fixture, not a new-model receipt or runtime compatibility path.
    turn = context['turns'][-1] if cid=='U03-F' else context['turns'][0]
    proposal['narrative']['evidence'] = {
        key:[dict(turn_id=turn['turn_id'],quote=turn['text'])]
        for key in ['purpose','requested_mode']}
    result = compile_proposal(proposal,context,deepcopy(DATA))
    assert result['status']==status
    assert result['plan_hash']!=row['record']['compiled']['plan_hash']
    assert {q['target'] for q in result['questions']}==questions
    assert result['understanding_state']==('needs_clarification' if questions else 'clear')
    assert not result['approved'] and not result['execution_started']
    if questions:
        assert result['execution_spec'] is None
        assert all(i['disposition']=='await_user_definition' for i in result['issues']
                   if i['target'] in questions)
    if cid.endswith('-F'):
        for target,turn in context['required_turns'].items():
            assert any(e['turn_id']==turn for e in proposal[target]['evidence'])
    expected=deepcopy(row['record']['receipt']['understanding'])
    expected['narrative']['evidence']=deepcopy(proposal['narrative']['evidence'])
    assert proposal==expected


def test_Q09_clear_other_without_current_question_is_only_unsupported():
    p,c,d=fixture()
    p['signal']['value']=dict(kind='other',description='Explicit alternative definition')
    result=compile_proposal(p,c,d)
    assert result['status']=='unsupported'
    assert result['understanding_state']=='clear' and result['questions']==[]


def test_Q10_current_questions_survive_typed_candidate_and_are_not_duplicated():
    p,c,d=fixture()
    c['turns'].append(dict(turn_id='t1',text=c['turns'][0]['text']))
    c['required_turns']={'signal':'t1'}
    p['signal']['evidence']=[dict(turn_id='t1',quote=c['turns'][1]['text'])]
    p['issues']=[dict(target='signal',question='Confirm comparison operator?'),
                 dict(target='signal',question='Confirm threshold?'),
                 dict(target='signal',question='Confirm threshold?')]
    result=compile_proposal(p,c,d)
    assert result['status']=='needs_clarification'
    assert result['semantic_values']['signal']==p['signal']['value']
    assert result['questions']==p['issues'][:2]
    assert result['execution_spec'] is None and result['method_binding'] is None
    assert result['plan_hash']!=compile_proposal(dict(p,issues=[]),c,d)['plan_hash']


def test_Q11_removing_questions_cannot_bypass_required_user_turn():
    p,c,d=fixture()
    c['turns'].append(dict(turn_id='t1',text='Use another threshold'))
    c['required_turns']={'signal':'t1'}
    result=compile_proposal(p,c,d)
    assert result['status']=='needs_clarification'
    assert result['execution_spec'] is None


def test_Q12_nonbusiness_issues_do_not_override_data_or_permission_checks():
    p,c,d=fixture()
    p['issues']=[dict(target=t,question='Check independently') for t in
                 ['data.fields','method.interval','extension.event_filter','presentation.language']]
    assert compile_proposal(p,c,d)['status']=='ready_for_confirmation'
    d['quality_ready']=False
    result=compile_proposal(p,c,d)
    assert result['status']=='data_not_ready' and result['questions']==[]
    d['research_allowed']=False
    assert any(b['layer']=='permission' for b in compile_proposal(p,c,d)['blockers'])


def test_Q13_fabricated_evidence_and_illegal_authority_remain_rejected():
    p,c,d=fixture()
    p['signal']['evidence']=[dict(turn_id='t0',quote='Invented')]
    with pytest.raises(ValueError,match='evidence'):compile_proposal(p,c,d)
    p,c,d=fixture();p['approved']=True
    with pytest.raises(ValueError):compile_proposal(p,c,d)


def test_Q14_outside_method_parameters_are_not_coerced():
    p,c,d=fixture();p['signal']['value']['threshold']=3.0
    result=compile_proposal(p,c,d)
    assert result['status']=='unsupported'
    assert result['semantic_values']['signal']['threshold']==3.0
    assert result['execution_spec'] is None
