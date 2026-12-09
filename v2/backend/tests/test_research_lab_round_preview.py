from copy import deepcopy
import pytest

from app.research_lab.followup.round_preview import coordinate


def snapshot(kind='review_evidence'):
    action=dict(kind=kind,target_question='Read existing evidence',evidence_view='stock_event_groups',method_id='method')
    return dict(handoff_hash='h',context_hash='c',existing_view='stock_event_groups',history=[],
        targets=[dict(action_key='k',current=True,action=action)],capability_hash='cap',
        budget=dict(state='active',unknown=False,remaining=dict(model_calls=0,tokens=0,cost_micros=0,
            compute_attempts=0,rounds=0)),method_admissions={'method':dict(ready=True,blockers=[])})


def test_completed_is_not_resolved_or_automatic_stop():
    s=snapshot();s['history']=[dict(action_key='k',status='completed',
        question_resolution='insufficient_evidence',remaining_question='Coverage still unknown')]
    before=deepcopy(s);r=coordinate(s)
    assert s==before
    assert r['decision']=='stop_no_pending_actions' and r['round_stop_preview']
    assert r['unresolved_questions'][0]['remaining_question']=='Coverage still unknown'
    for flag in ('research_problem_solved','authorized_to_execute','automatic_next_round','chain_state_changed','external_allowed'):
        assert r[flag] is False


def test_scoped_answer_does_not_erase_remaining_question():
    s=snapshot();s['history']=[dict(action_key='k',status='completed',
        question_resolution='answered_within_scope',remaining_question='Broader validation is still absent')]
    assert coordinate(s)['unresolved_questions'][0]['remaining_question']=='Broader validation is still absent'


@pytest.mark.parametrize('state',['active','expired','stopped','unbound','scope_changed'])
def test_free_read_does_not_require_model_or_compute_budget(state):
    s=snapshot();s['budget']['state']=state;s['budget']['unknown']=True
    assert coordinate(s)['decision']=='read_existing_evidence'


def test_clarification_and_deferral_need_user_not_model():
    s=snapshot('clarify')
    assert coordinate(s)['decision']=='wait_for_user'
    s=snapshot();s['history']=[dict(action_key='k',status='deferred',question_resolution='unresolved',remaining_question='Await scope')]
    assert coordinate(s)['decision']=='wait_for_user'


def test_new_experiment_checks_action_specific_resources():
    s=snapshot('new_experiment');r=coordinate(s)
    assert r['decision']=='blocked' and 'no_compute_capacity' in r['actions'][0]['blockers']
    s['budget']['remaining']['compute_attempts']=1
    r=coordinate(s)
    assert r['decision']=='wait_for_new_plan' and not r['authorized_to_execute']
    assert 'human_approval' in r['actions'][0]['required_confirmations']
    s['budget']['unknown']=True
    assert 'unknown_consumption' in coordinate(s)['actions'][0]['blockers']


def test_methods_and_sources_do_not_pass_on_budget_alone():
    s=snapshot('new_experiment');s['budget']['remaining']['compute_attempts']=1
    s['method_admissions']['method']=dict(ready=False,blockers=['missing_fields'])
    assert 'method_not_ready' in coordinate(s)['actions'][0]['blockers']
    s['method_admissions']={}
    assert 'method_not_supported' in coordinate(s)['actions'][0]['blockers']
    s['targets'][0]['current']=False
    assert coordinate(s)['actions'][0]['blockers']==['source_or_context_changed']


@pytest.mark.parametrize('state',['expired','stopped','unbound','scope_changed'])
def test_new_experiment_obeys_chain_state(state):
    s=snapshot('new_experiment');s['budget']['remaining']['compute_attempts']=1
    s['budget']['state']=state
    result=coordinate(s)
    assert result['decision']=='blocked' and 'chain_'+state in result['actions'][0]['blockers']


def test_hash_changes_and_different_action_not_suppressed():
    s=snapshot();old=coordinate(s)
    s['history']=[dict(action_key='another',status='completed',question_resolution='unresolved',remaining_question='Different problem')]
    r=coordinate(s)
    assert r['decision']=='read_existing_evidence' and r['decision_hash']!=old['decision_hash']
    s['budget']['remaining']['tokens']=100
    assert coordinate(s)['input_hash']!=r['input_hash']


def test_get_uses_existing_readers_without_initialization(monkeypatch,env):
    from app.research_lab import followup,dialogue,data_catalogue,chain_budget
    ws,h,_,client=env
    monkeypatch.setattr(followup,'read_handoff',lambda *a:h)
    monkeypatch.setattr(dialogue,'read_dialogue',lambda *a:dict(dataset_id='dataset'))
    monkeypatch.setattr(data_catalogue,'read_capability',lambda *a:dict(method_admissions=[]))
    monkeypatch.setattr(chain_budget,'project_status',lambda *a:dict(chain=None))
    before=ws.db_path.read_bytes()
    response=client.get('/research-lab/projects/p/runs/ap/followup/round-preview')
    assert response.status_code==200,response.text
    assert response.json()['decision']=='read_existing_evidence'
    assert ws.db_path.read_bytes()==before


# Only synthetic fixtures from the existing action-history tests are reused.
from test_research_lab_action_history import env,case
