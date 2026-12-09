from copy import deepcopy
import json

import pytest

from app.research_lab.understanding_v2 import compile_proposal
from app.research_lab.understanding_v2_channel import PROMPT, PROTOCOL
from test_research_lab_understanding_v2 import fixture
from test_research_lab_flow_v2 import setup, ask


def intent_fixture():
    p,c,d=fixture()
    p['narrative']['evidence']={
        'purpose':deepcopy(p['population']['evidence']),
        'requested_mode':deepcopy(p['population']['evidence'])}
    return p,c,d


@pytest.mark.parametrize('key,target',[
    ('purpose','narrative.purpose'),('requested_mode','narrative.requested_mode')])
def test_unknown_intent_is_clarification_not_unsupported(key,target):
    p,c,d=intent_fixture()
    p['narrative'][key]='unresolved';p['narrative']['evidence'][key]=[]
    r=compile_proposal(p,c,d)
    assert r['status']=='needs_clarification'
    assert target in {q['target'] for q in r['questions']}
    assert r['execution_spec'] is None
    assert not any(b['layer']=='method' for b in r['blockers'])


def test_both_unknown_preserve_question_and_do_not_default():
    p,c,d=intent_fixture()
    for key in ['purpose','requested_mode']:
        p['narrative'][key]='unresolved';p['narrative']['evidence'][key]=[]
    p['issues']=[dict(target='narrative.purpose',question='Which research goal?')]
    r=compile_proposal(p,c,d)
    assert r['status']=='needs_clarification'
    assert {q['target'] for q in r['questions']}=={'narrative.purpose','narrative.requested_mode'}
    assert r['questions'][0]['question']=='Which research goal?'
    assert r['method_binding'] is None and not r['approved'] and not r['execution_started']


@pytest.mark.parametrize('purpose',['description','prediction','trading','causal'])
def test_explicit_unsupported_goal_is_never_rewritten(purpose):
    p,c,d=intent_fixture();p['narrative']['purpose']=purpose
    r=compile_proposal(p,c,d)
    assert r['status']=='unsupported' and r['execution_spec'] is None
    assert any(b['code']=='unsupported_purpose' for b in r['blockers'])


def test_explicit_historical_prediction_retains_data_boundary():
    p,c,d=intent_fixture();p['narrative']['requested_mode']='historical_prediction'
    r=compile_proposal(p,c,d)
    assert r['status']=='unsupported'
    assert any(b['code']=='historical_availability_unknown' for b in r['blockers'])


def test_current_intent_question_blocks_even_when_value_is_known():
    p,c,d=intent_fixture()
    p['issues']=[dict(target='narrative.purpose',question='Confirm goal?')]
    r=compile_proposal(p,c,d)
    assert r['status']=='needs_clarification'
    assert r['questions']==p['issues']
    assert r['issues'][0]['disposition']=='await_user_definition'


def test_new_user_intent_closes_but_stale_intent_still_blocks():
    p,c,d=intent_fixture()
    c['turns'].append(dict(turn_id='t1',text='Retrospective association only, after close, no trading.'))
    c['required_turns']={'narrative.purpose':'t1','narrative.requested_mode':'t1'}
    assert compile_proposal(p,c,d)['status']=='needs_clarification'
    for key in ['purpose','requested_mode']:
        p['narrative']['evidence'][key]=[dict(turn_id='t1',quote=c['turns'][1]['text'])]
    r=compile_proposal(p,c,d)
    assert r['status']=='ready_for_confirmation' and r['questions']==[]
    assert not r['approved'] and not r['execution_started']


@pytest.mark.parametrize('bad',['missing','empty','fake','unknown_with_evidence','extra_key'])
def test_intent_evidence_is_required_and_strict(bad):
    p,c,d=intent_fixture()
    if bad=='missing':del p['narrative']['evidence']
    if bad=='empty':p['narrative']['evidence']['purpose']=[]
    if bad=='fake':p['narrative']['evidence']['purpose'][0]['quote']='Invented'
    if bad=='unknown_with_evidence':p['narrative']['purpose']='unresolved'
    if bad=='extra_key':p['narrative']['evidence']['approval']=[]
    with pytest.raises(ValueError):compile_proposal(p,c,d)


def test_same_call_adapter_checks_intent_sources_before_acceptance():
    p,c,d=intent_fixture()
    packet=dict(protocol_version='understanding_v2',original_text=p['original_text'],
        data_catalog=dict(fields=d['fields'],availability='unknown',units={},coverage={},limitations=[]),
        capability_ref='0'*64,context=c,previous_understanding=None)
    parsed=PROTOCOL.parse_response(json.dumps(p),packet)['narrative']
    assert all(parsed[k]==v for k,v in p['narrative'].items())
    p['narrative']['evidence']['purpose'][0]['quote']='Invented'
    with pytest.raises(ValueError):PROTOCOL.parse_response(json.dumps(p),packet)


def test_prompt_defines_unknown_and_nontrading_time_roles():
    assert 'narrative.purpose' in PROMPT and 'narrative.requested_mode' in PROMPT
    assert '只有用户提出交易或执行验证' in PROMPT
    assert '观测' in PROMPT and '识别' in PROMPT and '结果' in PROMPT


def test_previous_format_is_not_silently_upgraded():
    p,c,d=intent_fixture()
    del p['narrative']['evidence']
    with pytest.raises(ValueError):compile_proposal(p,c,d)


def test_coordinator_binds_intent_answer_and_never_starts(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch)
    for key in ['purpose','requested_mode']:
        p['narrative'][key]='unresolved';p['narrative']['evidence'][key]=[]
    _,r=ask(f,project,p)
    assert f.prepare_plan(project,r['proposal_id'],expected_epoch=0)['status']=='needs_clarification'
    text='Retrospective association only, after close, no trading.'
    targets=['narrative.purpose','narrative.requested_mode']
    f.answer(project,text,expected_epoch=0,targets=targets)
    p['narrative'].update(purpose='association',requested_mode='retrospective')
    for key in ['purpose','requested_mode']:
        p['narrative']['evidence'][key]=[dict(turn_id='t1',quote=text)]
    _,r=ask(f,project,p,key='clarified-intent')
    plan=f.prepare_plan(project,r['proposal_id'],expected_epoch=1)
    assert plan['status']=='ready_for_confirmation' and not plan['approved']
    assert f.packet(project)['context']['required_turns']=={t:'t1' for t in targets}
