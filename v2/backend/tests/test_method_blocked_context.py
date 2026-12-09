"""Blocked-method context is distinct from a task's verified tool evidence."""
import json

import pytest

from app.api import research_metadata_jobs as jobs, research_team_tools as tools
from app.research_lab import method_validation as validation, team_dispatch as dispatch
from app.research_lab import team_rejection


TASK = 'method-task'
TOOL = 'tool:' + 'a' * 64


@pytest.fixture
def evidence(monkeypatch):
    materials = dict(dataset=json.dumps(dict(dispatch_policy=jobs.METHOD_VALIDATION_POLICY)),
        work_contract=json.dumps(dict(protocol='team_work_contract_v1', dispatch_policy=jobs.RESEARCH_CONTINUATION_POLICY,
            permission_binding='b' * 64, purpose='same_question_contract_reassessment', authorized_to_execute=False)))
    sent = dict(role='method', request=dict(kind='primary', binding='request'),
        task=dict(materials=materials, assignment=json.dumps(dict(
            assignment=json.dumps(dict(method_delivery='validated_method'))))))
    monkeypatch.setattr(dispatch, '_history', lambda *_: [])
    monkeypatch.setattr(dispatch, '_sent', lambda *_: sent)
    monkeypatch.setattr(tools, 'consumed_sources', lambda *_: {TOOL: {'value': 'fixed diagnostic'}})
    verified = []

    def source(_, version, ref):
        verified.append(ref)
        return dict(task_id=TASK, evidence_kind='capability_diagnostic')

    monkeypatch.setattr(tools, 'validate_source', source)
    return materials, verified


def reply(refs):
    return dict(disposition='partial', validation=None, method_blocked=dict(
        approaches=['Checked the assigned synthetic operator catalogue.'], evidence_refs=refs,
        unresolved='Required operation remains unavailable.', decision_needed='Lead reviews the capability gap.'))


def test_mixed_context_uses_only_actual_tool_refs_as_attempt_evidence(evidence):
    _, verified = evidence
    validation.require_recommendation(None, 'review', TASK, reply([TOOL, 'dataset', 'work_contract']))
    assert verified == [TOOL]


@pytest.mark.parametrize('refs,rule', [(['dataset'], 'method_attempts_required'),
    (['dataset', 'work_contract'], 'method_attempts_required'),
    ([TOOL, 'unknown-material'], 'material_references'),
    ([TOOL, TOOL], 'material_references')])
def test_context_alone_unknown_and_duplicate_refs_do_not_support_attempts(evidence, refs, rule):
    with pytest.raises(validation.MethodEvidenceError) as caught:
        validation.require_recommendation(None, 'review', TASK, reply(refs))
    assert caught.value.path == ['method_blocked', 'evidence_refs']
    assert caught.value.rule == rule


@pytest.mark.parametrize('fault', ['foreign_task', 'wrong_kind', 'invalid_source'])
def test_bad_tool_source_retains_exact_safe_field_diagnostic(evidence, monkeypatch, fault):
    def source(*_):
        if fault == 'invalid_source':
            raise ValueError('PRIVATE_MATERIAL_AND_PATH')
        return dict(task_id='other-task' if fault == 'foreign_task' else TASK,
                    evidence_kind='availability_evidence' if fault == 'wrong_kind' else 'capability_diagnostic')

    monkeypatch.setattr(tools, 'validate_source', source)
    raw = reply(['dataset', TOOL])
    with pytest.raises(validation.MethodEvidenceError) as caught:
        validation.require_recommendation(None, 'review', TASK, raw)
    safe = team_rejection.safe_primary_errors(dict(materials=evidence[0]), raw, caught.value)
    assert safe['issues'] == [dict(path=['method_blocked', 'evidence_refs', 1], rule='material_references')]
    assert 'PRIVATE_' not in json.dumps(safe)


def test_design_recommendation_still_requires_trial_validation(evidence):
    with pytest.raises(validation.MethodEvidenceError) as caught:
        validation.require_recommendation(None, 'review', TASK, dict(disposition='design', method_blocked=None))
    assert caught.value.path == ['validation']
    assert caught.value.rule == 'method_trial_required'
