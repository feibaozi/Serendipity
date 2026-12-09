"""Independent owner work cannot extend scope or evade dependency/dedup rules."""
from copy import deepcopy
from graphlib import CycleError
import json

import pytest

from app.research_lab import team_work_assignment as assignment
from app.research_lab.team_summary_work import outbound_assignment_business
from app.research_lab.planning import seal
from app.research_lab.specialist_pilot import WorkspaceMethodReply
from test_team_dispatch import sample_reply


def contract():
    scope = dict(materials=dict(dataset=json.dumps(dict(
        dispatch_policy=assignment.RESEARCH_CONTINUATION_POLICY))),
        source_versions=dict(dataset='source-v1'), input_origins={})
    packet = dict(owner_work_id='owner', binding='step', stage_origin=dict(stage='summary'),
        current_business_request=dict(stage='summary', evidence=dict(items=[])), **deepcopy(scope))
    task = dict(task_ref='validate', role='method', goal='Validate the candidate.',
        completion_criteria='Actual trial or evidenced blocker.', refs=['dataset'],
        depends_on=[], method_delivery='validated_method')
    decision = dict(reason='Method not yet verified.', approach='Test a discriminating sample.',
        decision_use='Choose whether to recommend.', tasks=[task])
    return packet, decision, scope


def test_assignment_identity_cannot_evade_same_work_fingerprint():
    packet, decision, scope = contract()
    original, fingerprint = assignment.plan('v', packet, decision, scope, dict(tasks={}))
    decision['tasks'][0]['task_ref'] = 'renamed'
    decision['reason'] = 'Reworded reason.'
    renamed, same = assignment.plan('v', packet, decision, scope, dict(tasks={}))
    assert original[0]['task_id'] != renamed[0]['task_id']
    assert same == fingerprint


def test_assignment_omitted_refs_bind_exact_owner_scope():
    packet, decision, scope = contract()
    scope['materials']['_question'] = 'Original question'
    scope['source_versions']['_question'] = 'question-v1'
    packet['materials'] = deepcopy(scope['materials'])
    packet['source_versions'] = deepcopy(scope['source_versions'])
    packet['assignment_scope_protocol'] = assignment.SCOPE_PROTOCOL
    explicit, explicit_signature = assignment.plan('v', packet, decision, scope, dict(tasks={}))
    del decision['tasks'][0]['refs']
    automatic, signature = assignment.plan('v', packet, decision, scope, dict(tasks={}))
    assert automatic == explicit and signature == explicit_signature
    assert 'refs' not in decision['tasks'][0]


@pytest.mark.parametrize('fault', ['missing_input', 'extra_input', 'unknown_dependency', 'cycle', 'wrong_policy'])
def test_assignment_rejects_invalid_scope_or_dependency(fault):
    packet, decision, scope = contract()
    task = decision['tasks'][0]
    if fault == 'missing_input':
        task['refs'] = []
    elif fault == 'extra_input':
        task['refs'].append('unapproved')
    elif fault == 'unknown_dependency':
        task['depends_on'] = ['not-a-task']
    elif fault == 'cycle':
        other = dict(deepcopy(task), task_ref='second', depends_on=['validate'])
        task['depends_on'] = ['second']
        decision['tasks'].append(other)
    else:
        scope['materials']['dataset'] = json.dumps(dict(dispatch_policy='method_validation_v1'))
        packet['materials'] = deepcopy(scope['materials'])
    with pytest.raises((ValueError, CycleError)):
        assignment.plan('v', packet, decision, scope, dict(tasks={}))


def test_assignment_summary_omits_archived_role_replies():
    old = dict(task_id='old', role='method', state='returned', work_id='old-work',
        reply=dict(raw_marker='archived reply'), proposal=dict(boundary='candidate only'))
    fresh = dict(task_id='new', role='method', state='returned', work_id='new-work',
        reply=WorkspaceMethodReply.model_validate(sample_reply('method')).model_dump(), proposal=None)
    business = dict(stage='summary', evidence=dict(items=[old, fresh],
        owner_assignments=[dict(task_ids=['new'])], discarded_history='not needed'))
    original = deepcopy(business)
    projected = outbound_assignment_business(business)
    assert projected['evidence']['items'][0] == {key:value for key,value in old.items() if key != 'reply'}
    assert projected['evidence']['items'][1] == dict(
        task_id=fresh['task_id'], role=fresh['role'], state=fresh['state'], work_id=fresh['work_id'],
        proposal=None, source_reply_hash=seal(fresh['reply']), review_opinion=dict(
            position=fresh['reply']['disposition'], basis=fresh['reply']['reason'],
            decision_use=fresh['reply']['decision_use'], candidate_design=None,
            method_blocked=None, validation=None, delivery_change=fresh['reply']['delivery_change']))
    assert all('reply' not in item for item in projected['evidence']['items'])
    assert 'archived reply' not in str(projected)
    assert set(projected['evidence']) == {'items', 'owner_assignments'}
    assert business == original
