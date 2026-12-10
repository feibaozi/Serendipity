"""Fixed local packets and receipts only."""
from copy import deepcopy

import pytest

from app.research_lab import specialist_advice, specialist_pilot
from app.research_lab.planning import seal
from app.research_lab.specialist_skills import prepare_skill_messages
from app.research_lab.team_role_delta import role_delta


TASK = dict(question_version='q1', question='What is observed?', minimum_delivery='List limits',
            materials={'source': 'Only totals.', 'note': 'No individual IDs.'})
DATA = dict(observed='Totals', refs=['source'], limits=[
    dict(kind='missing', text='No identity', refs=['note'], recheck=None)])


def inputs(role):
    if role == 'data':
        return specialist_pilot.packet(role, TASK)
    if role == 'method':
        p = specialist_pilot.packet('data', TASK)
        return specialist_pilot.handoff(p, p['binding'], DATA, [])
    return specialist_advice.prepare(role, TASK)


def captured(p, skills, raw):
    wire = prepare_skill_messages(p, skills)
    return dict(receipt=dict(binding=wire['binding'], raw=deepcopy(raw), hash=seal(raw)),
                sent_messages=wire['messages'])


@pytest.mark.parametrize('role,target,skills,raw', [
    ('data', 'data_evidence', ['K2'], DATA),
    ('method', 'method_design', ['K3'], dict(disposition='partial', reason='Totals only',
        decision_use='Keep identity open', method_id=None, pilot=None)),
    ('clarification', 'question_interpretation', ['K1'], dict(refs=['source'], reason='Clear', ambiguity=None)),
    ('challenge', 'claim_review', ['K4'], dict(refs=['source'], claim_ref='source', quote='Only totals.',
        verdict='no_supported_objection', basis=None, reason='No contrary evidence')),
    ('display', 'evidence_display', ['K4'], dict(refs=['source'], form='text', unit=None,
        denominator=None, caveat='No disaggregation')),
    ('observer', 'process_observation', [], dict(refs=['source'], category='counterexample', expected='Detail',
        observed='Totals', impact='Limited scope', disposition='Retain finding', recognition='Inspect schema')),
    ('custodian', 'asset_review', [], dict(refs=['source'], asset_ref='source', disposition='retain',
        reason='Cited evidence', unresolved_checks=['Verify retention period'])),
])
def test_fixed_specialist_delta(role, target, skills, raw):
    p = inputs(role)
    args = captured(p, skills, raw)
    before = deepcopy((p, args))
    delta = role_delta(p, skills, **args)
    assert delta == dict(role=role, target=target, question_version='q1', proposal=raw,
        basis=['source', 'note'] if role in ('method', 'data') else ['source'],
        source_binding=p['binding'], request_binding=args['receipt']['binding'],
        reply_hash=seal(raw), authorized_to_execute=False)
    assert role_delta(p, skills, **args) == delta
    delta['proposal'].clear()
    assert (p, args) == before


@pytest.mark.parametrize('fault', ['version', 'wire', 'skills', 'raw', 'foreign_ref', 'role', 'lead'])
def test_misbound_or_invalid_reply_is_not_a_delta(fault):
    p, skills = inputs('data'), ['K2']
    args = captured(p, skills, DATA)
    if fault == 'version':
        p = specialist_pilot.packet('data', dict(TASK, question_version='q2'))
    elif fault == 'wire':
        args['sent_messages'][0]['content'] += ' changed'
    elif fault == 'skills':
        skills = []
    elif fault == 'raw':
        args['receipt']['raw']['observed'] = 'Different valid observation'
    elif fault == 'foreign_ref':
        args = captured(p, skills, dict(DATA, refs=['other-task']))
    elif fault == 'role':
        p, skills = inputs('method'), ['K3']
    else:
        p, skills = inputs('lead'), []
        args = captured(p, skills, dict(refs=['source'], next_step='read', reason='Check', open_question=None))
    with pytest.raises(ValueError):
        role_delta(p, skills, **args)
