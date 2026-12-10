"""Repair guidance uses the same frozen evidence domain as method collection."""
from copy import deepcopy

import pytest

from app.research_lab import team_rejection as rejection, specialist_pilot as specialist
from app.research_lab.method_validation import MethodEvidenceError


@pytest.fixture
def method():
    materials = {'_question': 'Synthetic design question.', 'metadata': 'Reviewed synthetic metadata.',
                 'context': 'Context only; not a method evidence source.'}
    packet = specialist.packet('method', dict(task=dict(materials=materials, question_version='v',
        question='Synthetic design question.', minimum_delivery='Candidate design only.'), methods=[],
        role_design_refs=['metadata'], data=dict(observed='Synthetic metadata only.', refs=['metadata'], limits=[])))
    raw = dict(disposition='design', method_id=None, pilot=None, reason='Candidate only.',
        decision_use='Decide whether a controlled trial is useful.',
        delivery_change=dict(type='unchanged', affects=[], proposal='', reason='Same question.'),
        research_design=dict(evidence_refs=['metadata'], steps=['Inspect a synthetic fixture.'],
                             output='A candidate design.', stop='Stop on missing evidence.', execution=None))
    base = dict(role='method', kind='primary', materials=materials, reply_packet=packet, schema=packet['schema'])
    return packet, raw, base


@pytest.mark.parametrize('ref', ['_question', 'context'])
def test_actual_collect_rejection_and_both_feedback_layers_share_frozen_domain(method, ref):
    packet, raw, base = method
    raw['research_design']['evidence_refs'] = [ref]
    with pytest.raises(MethodEvidenceError) as caught:
        specialist.finish(packet, packet['binding'], raw)
    assert caught.value.path == ['research_design', 'evidence_refs', 0]
    before = deepcopy(base)
    safe = rejection.safe_primary_errors(base, raw, caught.value)
    assert safe['allowed_refs'] == ['metadata']
    assert rejection._errors(safe, evidence=base, stage='primary') == safe
    assert base == before and raw['research_design']['evidence_refs'] == [ref]
    raw['research_design']['evidence_refs'] = ['metadata']
    assert specialist.finish(packet, packet['binding'], raw)['authorized_to_execute'] is False


def test_normalizer_keeps_narrow_guidance_and_existing_frozen_material_guidance(method):
    _, _, base = method
    issue = dict(path=['research_design', 'evidence_refs', 0], rule='material_references')
    for allowed in (['metadata'], sorted(base['materials'])):
        saved = dict(issues=[issue], allowed_refs=allowed)
        assert rejection._errors(saved, evidence=base, stage='primary') == saved


@pytest.mark.parametrize('allowed', [['outside'], ['metadata', 'metadata'], [None]])
def test_normalizer_rejects_unbound_or_malformed_guidance(method, allowed):
    _, _, base = method
    errors = dict(issues=[dict(path=['refs'], rule='material_references')], allowed_refs=allowed)
    with pytest.raises(ValueError):
        rejection._errors(errors, evidence=base, stage='primary')


def test_other_method_field_keeps_its_material_domain(method):
    _, raw, base = method
    error = MethodEvidenceError(['method_blocked', 'evidence_refs'], 'method_attempts_required')
    safe = rejection.safe_primary_errors(base, raw, error)
    assert safe['allowed_refs'] == sorted(base['materials'])


@pytest.mark.parametrize('stage', ['primary', 'assistance', 'task_action'])
def test_all_role_normalizers_preserve_bound_guidance(stage, method):
    _, _, base = method
    base = dict(base, action_kind='task_progress', existing_peer_requests=[])
    errors = dict(issues=[dict(path=[], rule='contract_rule')], allowed_refs=['metadata'])
    if stage == 'task_action':
        errors.update(allowed_peer_requests=[], allowed_roles=sorted(rejection.team_dispatch.TARGET))
    assert rejection._errors(errors, evidence=base, stage=stage) == errors
