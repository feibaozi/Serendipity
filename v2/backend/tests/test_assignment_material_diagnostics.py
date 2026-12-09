"""Material feedback identifies dependency closure without selecting references."""
from copy import deepcopy

import pytest

from app.research_lab import team_owner_work as owner, team_work_assignment as assignment


@pytest.fixture
def submission(monkeypatch):
    monkeypatch.setattr(assignment, 'enabled', lambda materials: True)
    packet = dict(stage_origin=dict(stage='summary'),
        current_business_request=dict(evidence={}), schema={},
        materials={'_question': 'question', 'chosen': 'reviewed', 'parent-tool': 'reviewed', 'unrelated': 'reviewed'},
        task_material_protocol=assignment.TASK_MATERIAL_PROTOCOL,
        assignment_action_protocol=assignment.ASSIGNMENT_ACTION_PROTOCOL,
        dependency_protocol=owner.DEPENDENCY_PROTOCOL,
        progress_protocol=owner.team.TASK_PROGRESS_PROTOCOL,
        assignment_context=dict(visible_tasks={'parent': dict(refs=['_question', 'chosen', 'parent-tool'])}))
    raw = dict(assign_work=dict(reason='Continue the original question.', continuation=None, tasks=[dict(
        task_ref='next', role='method', goal='Validate a controlled design.', completion_criteria='Return actual evidence.',
        method_delivery='validated_method', refs=['_question', 'chosen'], depends_on=['parent'])]))
    return packet, raw


def test_feedback_names_only_missing_dependency_materials(submission):
    packet, raw = submission
    before = deepcopy((packet, raw))
    assert owner._safe_errors(packet, raw, ValueError('assigned dependency is not a visible actual primary task')) == dict(
        issues=[dict(path=['assign_work', 'tasks', 0, 'refs'], rule='dependency_material_scope',
                     required_refs=['parent-tool'])])
    assert (packet, raw) == before


def test_selective_refs_are_not_diagnosed_as_missing_unrelated_materials(submission):
    packet, raw = submission
    raw['assign_work']['tasks'][0]['refs'].append('parent-tool')
    errors = owner._safe_errors(packet, raw, ValueError('different assignment contract failure'))
    assert errors == dict(issues=[dict(path=['assign_work'], rule='assignment_contract')])


def test_repair_guidance_is_local_diagnostic_not_a_rewritten_action(submission):
    packet, raw = submission
    before = deepcopy(raw)
    text = assignment.material_repair_guidance(packet, raw)
    assert 'parent-tool' in text and 'unrelated' not in text
    assert 'Continue the original question.' not in text
    assert raw == before
    raw['assign_work']['tasks'][0]['refs'].append('parent-tool')
    assert assignment.material_repair_guidance(packet, raw) == ''


def test_supported_review_dependencies_do_not_mask_the_real_material_error(submission):
    packet, raw = submission
    raw['assign_work']['tasks'][0]['review_dependencies'] = ['parent']
    errors = owner._safe_errors(packet, raw, ValueError('assigned dependency is not a visible actual primary task'))
    assert errors['issues'] == [dict(path=['assign_work', 'tasks', 0, 'refs'],
        rule='dependency_material_scope', required_refs=['parent-tool'])]


def test_diagnostic_does_not_echo_unapproved_references(submission):
    packet, raw = submission
    raw['assign_work']['tasks'][0]['refs'].append('secret unapproved reference')
    text = assignment.material_repair_guidance(packet, raw)
    assert 'secret' not in text
    assert 'material_references' in text
