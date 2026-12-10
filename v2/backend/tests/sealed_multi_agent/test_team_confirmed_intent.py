"""Confirmed intent intake cannot turn an answered task back into a user gate."""
from copy import deepcopy

import pytest

from app.research_lab.team_confirmed_intent import (
    ConfirmedIntentRejected, require_new_question, unanswered_questions,
)


def case(*, outcome='adopt', answered=False):
    packet = dict(items=[dict(task_id='clarification-task', work_id='returned-work', role='clarification',
        state='returned', reply=dict(ambiguity=dict(question='Use cross-sectional ranking?')))])
    summary = dict(next_step='ask_user', items=[dict(task_id='clarification-task', work_id='returned-work',
        role='clarification', outcome=outcome)])
    scopes = []
    if answered:
        packet['user_clarifications'] = [dict(binding='confirmed-binding', summary_receipt='earlier-summary',
            question='Use cross-sectional ranking?', answer='Yes, use cross-sectional ranking.')]
        scopes = [dict(binding='confirmed-binding', task_id='clarification-task', work_id='returned-work',
            question='Use cross-sectional ranking?')]
    return packet, summary, scopes


def test_adopted_unanswered_question_is_a_real_intake_option():
    packet, summary, scopes = case()
    frozen = deepcopy((packet, summary, scopes))
    assert unanswered_questions(packet, summary, answered=scopes) == [dict(
        task_id='clarification-task', work_id='returned-work', question='Use cross-sectional ranking?')]
    require_new_question(packet, summary, answered=scopes)
    assert (packet, summary, scopes) == frozen


@pytest.mark.parametrize('outcome', ['unresolved', 'maintain'])
def test_question_not_adopted_does_not_create_an_intent_gate(outcome):
    packet, summary, scopes = case(outcome=outcome)
    assert unanswered_questions(packet, summary, answered=scopes) == []
    with pytest.raises(ConfirmedIntentRejected) as failure:
        require_new_question(packet, summary, answered=scopes)
    assert failure.value.issues == [dict(path=['next_step'], rule='unanswered_adopted_question_required')]


def test_exact_previously_answered_origin_cannot_be_asked_again():
    packet, summary, scopes = case(answered=True)
    assert unanswered_questions(packet, summary, answered=scopes) == []
    with pytest.raises(ConfirmedIntentRejected):
        require_new_question(packet, summary, answered=scopes)


@pytest.mark.parametrize('field,value', [('task_id', 'different-task'), ('work_id', 'different-work'),
                                      ('question', 'A different material intent?')])
def test_different_legitimate_question_origin_remains_eligible(field, value):
    packet, summary, scopes = case(answered=True)
    if field == 'question':
        packet['items'][0]['reply']['ambiguity']['question'] = value
    else:
        packet['items'][0][field] = value
        summary['items'][0][field] = value
    assert len(unanswered_questions(packet, summary, answered=scopes)) == 1
    require_new_question(packet, summary, answered=scopes)


@pytest.mark.parametrize('state', ['failed', 'blocked', 'dispatched'])
def test_only_returned_work_can_supply_a_question(state):
    packet, summary, scopes = case()
    packet['items'][0]['state'] = state
    with pytest.raises(ConfirmedIntentRejected):
        require_new_question(packet, summary, answered=scopes)


@pytest.mark.parametrize('question', [None, '', '   '])
def test_question_must_be_concrete(question):
    packet, summary, scopes = case()
    packet['items'][0]['reply']['ambiguity']['question'] = question
    with pytest.raises(ConfirmedIntentRejected):
        require_new_question(packet, summary, answered=scopes)


def test_choice_cannot_name_another_work():
    packet, summary, scopes = case()
    summary['items'][0]['work_id'] = 'wrong-work'
    with pytest.raises(ValueError, match='exact returned role work'):
        unanswered_questions(packet, summary, answered=scopes)


def test_method_clarify_is_not_an_authenticated_clarification_option():
    packet, summary, scopes = case()
    packet['items'][0].update(role='method', reply=dict(disposition='clarify', reason='Need scope choice'))
    summary['items'][0]['role'] = 'method'
    with pytest.raises(ConfirmedIntentRejected):
        require_new_question(packet, summary, answered=scopes)


@pytest.mark.parametrize('fault', ['binding', 'question', 'missing_scope', 'duplicate_scope', 'duplicate_fact'])
def test_resolved_scope_must_cover_the_exact_confirmed_packet_facts(fault):
    packet, summary, scopes = case(answered=True)
    if fault in ('binding', 'question'):
        scopes[0][fault] = 'changed'
    elif fault == 'missing_scope':
        scopes.clear()
    elif fault == 'duplicate_scope':
        scopes.append(deepcopy(scopes[0]))
    else:
        packet['user_clarifications'].append(deepcopy(packet['user_clarifications'][0]))
    with pytest.raises(ValueError):
        unanswered_questions(packet, summary, answered=scopes)


def test_resolved_scope_cannot_be_injected_without_a_packet_fact():
    packet, summary, scopes = case(answered=True)
    packet.pop('user_clarifications')
    with pytest.raises(ValueError, match='differs from its confirmed packet fact'):
        unanswered_questions(packet, summary, answered=scopes)


def test_new_question_is_allowed_alongside_an_answered_one():
    packet, summary, scopes = case(answered=True)
    packet['items'].append(dict(task_id='new-task', work_id='new-work', role='clarification', state='returned',
        reply=dict(ambiguity=dict(question='Which independent observation unit?'))))
    summary['items'].append(dict(task_id='new-task', work_id='new-work', role='clarification', outcome='adopt'))
    assert unanswered_questions(packet, summary, answered=scopes) == [dict(
        task_id='new-task', work_id='new-work', question='Which independent observation unit?')]
    require_new_question(packet, summary, answered=scopes)


def test_other_next_steps_do_not_receive_an_ask_user_rejection():
    packet, summary, scopes = case(answered=True)
    for next_step in ('wait_material', 'stop_round', 'prepare_plan', 'check_internal'):
        summary['next_step'] = next_step
        require_new_question(packet, summary, answered=scopes)
