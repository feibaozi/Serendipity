"""Exact source and prefix guards for technical confirmed-intent reassessment.

Summary/answer proofs are stubs here; real paid ancestry is covered separately.
These checks exercise the marker's own binding and derivation boundaries.
"""
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_context_reassessment as context
from app.research_lab.planning import canonical, seal


@pytest.fixture
def source(monkeypatch):
    project, version, receipt = 'project', 'a' * 64, 'b' * 64
    owner, step, binding, task, work = ('c' * 64, 'd' * 64, 'e' * 64, 'f' * 64, '1' * 64)
    fact = dict(binding=binding, summary_receipt='2' * 64, kind='user_research_clarification',
        question='Cross section or own history?', answer='Cross section.')
    body = dict(project=project, version=version, owner_work_id=owner, binding=step,
        current_business_request=dict(evidence=dict(items=[])))
    wire = [dict(role='system', content='Bound owner instructions'),
        dict(role='user', content=canonical(body))]
    packet = dict(project=project, version=version, owner_work_id=owner, binding=step)
    producer = dict(slot='owner_work', ticket='3' * 64, wire_hash=seal(wire))
    event = dict(owner_work_id=owner, owner_step_binding=step, producer=producer,
        summary=dict(next_step='ask_user', items=[dict(task_id=task, work_id=work,
            role='clarification', outcome='adopt')]),
        evidence=dict(round_head='4' * 64, user_clarifications=[fact]))
    saved = dict(binding=receipt, event=event)
    scope = dict(task_id=task, work_id=work, question=fact['question'])
    known = dict(packet=packet)

    def require_summary(db, actual_version, actual_receipt):
        assert actual_version == version and actual_receipt == receipt
        return saved

    def require_owner(db, actual_version, actual_owner, actual_step):
        assert (actual_version, actual_owner, actual_step) == (version, owner, step)
        return known

    def require_answer(db, actual_project, actual_version, actual_binding):
        assert (actual_project, actual_version, actual_binding) == (project, version, binding)
        return dict(scope=scope)

    monkeypatch.setattr(context.summaries, 'require_owner_summary', require_summary)
    monkeypatch.setattr(context.summaries, '_saved', lambda *args, **kwargs: saved)
    monkeypatch.setattr(context.owners, 'require_known_result', require_owner)
    monkeypatch.setattr(context.clarifications, 'require_evidence', require_answer)
    monkeypatch.setattr(context.clarifications, 'evidence', lambda *args: deepcopy(fact))
    rows = [dict(binding='4' * 64, event=dict(op='prepare', project=project))]
    monkeypatch.setattr(context.dispatch, '_history', lambda *args: rows)
    expected = context._expected(None, project, version, receipt, wire)
    marker = dict(binding='5' * 64, event=expected)
    rows.append(marker)
    return dict(project=project, version=version, receipt=receipt, packet=packet, wire=wire,
        producer=producer, fact=fact, event=event, scope=scope, rows=rows, marker=marker)


def derive(s, wire=None):
    return context._expected(None, s['project'], s['version'], s['receipt'], wire or s['wire'])


def reseal_wire(s, mutation):
    wire = deepcopy(s['wire'])
    body = json.loads(wire[1]['content'])
    mutation(body)
    wire[1]['content'] = canonical(body)
    s['producer']['wire_hash'] = seal(wire)
    return wire


def test_exact_marker_preserves_answer_identity_and_has_no_execution_right(source):
    result = context.require_record(None, source['version'], source['marker'])
    assert result == dict(binding=source['marker']['binding'], previous_summary_receipt=source['receipt'],
        clarification_bindings=[source['fact']['binding']], reason=context.REASON)
    assert source['marker']['event']['authorized_to_execute'] is False


def test_changed_wire_without_original_paid_hash_is_rejected(source):
    wire = deepcopy(source['wire'])
    wire[0]['content'] += 'changed'
    with pytest.raises(ValueError, match='original paid owner wire'):
        derive(source, wire)


@pytest.mark.parametrize('field', ['project', 'version', 'owner_work_id', 'binding'])
def test_wrong_owner_step_even_with_matching_wire_hash_is_rejected(source, field):
    wire = reseal_wire(source, lambda body: body.update({field: 'wrong'}))
    with pytest.raises(ValueError, match='another owner step'):
        derive(source, wire)


def test_answer_already_present_in_paid_wire_cannot_trigger_reassessment(source):
    wire = reseal_wire(source, lambda body: body['current_business_request']['evidence'].update(
        user_clarifications=[source['fact']]))
    with pytest.raises(ValueError, match='no adopted answered question'):
        derive(source, wire)


def test_answer_for_a_different_work_cannot_trigger_reassessment(source):
    source['scope']['work_id'] = 'unrelated-work'
    with pytest.raises(ValueError, match='no adopted answered question'):
        derive(source)


@pytest.mark.parametrize('field', ['reason', 'clarification_bindings', 'source_producer', 'authorized_to_execute'])
def test_resealed_event_cannot_change_derived_facts(source, field):
    row = deepcopy(source['marker'])
    row['event'][field] = {'reason': 'different', 'clarification_bindings': ['0' * 64],
        'source_producer': dict(slot='owner_work', ticket='0' * 64, wire_hash='0' * 64),
        'authorized_to_execute': True}[field]
    source['rows'][-1] = row
    with pytest.raises(ValueError):
        context.require_record(None, source['version'], row)


def test_arbitrary_row_binding_is_not_an_actual_dispatch_marker(source):
    forged = deepcopy(source['marker'])
    forged['binding'] = '0' * 64
    with pytest.raises(ValueError):
        context.require_record(None, source['version'], forged)


def test_source_summary_head_must_precede_the_marker(source):
    first, marker = source['rows']
    source['rows'][:] = [dict(binding='6' * 64, event=dict(op='prepare', project=source['project'])),
        marker, first]
    with pytest.raises(ValueError):
        context.require_record(None, source['version'], marker)


def test_plain_clarification_projection_keeps_marker_and_current_internal_review(source):
    from app.research_lab.team_summary_work import outbound_clarification_business
    business = dict(stage='summary', project=source['project'], review_version=source['version'],
        episode_binding='episode', issued_binding='issued', previous_summary_receipt=source['receipt'],
        question='Original topic', minimum_delivery='Original minimum', materials={}, source_versions={},
        schema={}, instruction='Review confirmed intent.', binding='business', previous_design=None,
        evidence=dict(items=[], peer_assistance=[], user_clarifications=[source['fact']],
            context_reassessments=[dict(binding='technical-marker', previous_summary_receipt=source['receipt'],
                clarification_bindings=[source['fact']['binding']], reason=context.REASON)],
            internal_reviews=[dict(summary_receipt=source['receipt'], finding='Current source review'),
                dict(summary_receipt='older-summary', finding='Archived review')]))
    before = deepcopy(business)
    projected = outbound_clarification_business(business)
    assert projected['evidence']['context_reassessments'] == business['evidence']['context_reassessments']
    assert projected['evidence']['user_clarifications'] == business['evidence']['user_clarifications']
    assert projected['evidence']['internal_reviews'] == [business['evidence']['internal_reviews'][0]]
    assert business == before


@pytest.mark.parametrize('fault', ['extra_field', 'project', 'version', 'empty_refs',
    'duplicate_refs', 'wire_hash', 'numeric_false'])
def test_dispatch_replay_rejects_resealed_malformed_context_marker(fault):
    from team_primary_fixture import current_primary
    from test_team_dispatch import inputs
    project, version = 'project', 'a' * 64
    wire = [dict(role='system', content='Instruction'), dict(role='user', content='{}')]
    marker = dict(op='context_reassessment', project=project, review_version=version,
        previous_summary_receipt='b' * 64, clarification_bindings=['c' * 64],
        source_producer=dict(slot='owner_work', ticket='d' * 64, wire_hash=seal(wire)),
        paid_wire=wire, reason=context.REASON, authorized_to_execute=False)
    if fault == 'extra_field':
        marker['unreviewed'] = 'outside contract'
    elif fault == 'project':
        marker['project'] = 'other-project'
    elif fault == 'version':
        marker['review_version'] = '0' * 64
    elif fault == 'empty_refs':
        marker['clarification_bindings'] = []
    elif fault == 'duplicate_refs':
        marker['clarification_bindings'] *= 2
    elif fault == 'wire_hash':
        marker['paid_wire'][0]['content'] = 'Changed without actual paid hash'
    else:
        marker['authorized_to_execute'] = 0
    with sqlite3.connect(':memory:') as db:
        current_primary(db, version, project=project, **inputs())
        rows = context.dispatch._history(db, version)
        context.dispatch._append(db, version, rows, marker)
        with pytest.raises(ValueError):
            context.dispatch._state(context.dispatch._history(db, version))
