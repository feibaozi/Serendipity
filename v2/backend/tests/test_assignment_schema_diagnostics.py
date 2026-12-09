"""Cross-field assignment errors reach the next wire without rejected prose."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_role_transport import _Provider
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
from app.research_lab import team_work_assignment as assignment
from test_team_summary_owner_work import opened, paid


def invalid_assignment():
    return dict(assign_work=dict(reason='REJECTED_REASON_PRIVATE', tasks=[dict(task_ref='followup', role='data',
        goal='REJECTED_GOAL_PRIVATE', completion_criteria='REJECTED_CRITERIA_PRIVATE', refs=['dataset'],
        depends_on=[], method_delivery='candidate')], continuation=dict(summary='REJECTED_PROGRESS_PRIVATE',
        unresolved='REJECTED_UNRESOLVED_PRIVATE', evidence_refs=['dataset'], next_action='wait', wait_for=None)))


def packet():
    return dict(stage_origin=dict(stage='summary'), current_business_request=dict(evidence={}),
        materials=dict(dataset=json.dumps(dict(dispatch_policy='research_continuation_v1'))),
        assignment_action_protocol=assignment.ASSIGNMENT_ACTION_PROTOCOL, progress_protocol=dispatch.TASK_PROGRESS_PROTOCOL,
        assignment_scope_protocol=assignment.SCOPE_PROTOCOL, task_material_protocol=assignment.TASK_MATERIAL_PROTOCOL,
        schema=assignment.AssignWork.model_json_schema())


@pytest.mark.parametrize('delivery', ['candidate', 'validated_method'])
def test_non_method_delivery_is_diagnosed_at_its_actual_field(delivery):
    raw=invalid_assignment(); raw['assign_work']['tasks'][0]['method_delivery']=delivery
    errors=owner._safe_errors(packet(), raw, ValueError())
    assert errors['issues'][0] == dict(path=['assign_work','tasks',0,'method_delivery'],
        rule='method_delivery_role', expected=None)
    assert len(errors['issues']) == 1
    assert 'REJECTED_' not in json.dumps(errors)


def test_method_delivery_remains_the_authors_choice_between_supported_deliveries():
    raw=invalid_assignment()
    raw['assign_work']['tasks'][0].update(role='method',method_delivery=None)
    raw['assign_work']['continuation']=None
    errors=owner._safe_errors(packet(),raw,ValueError())
    assert errors==dict(issues=[dict(path=['assign_work','tasks',0,'method_delivery'],
        rule='method_delivery_role',expected=['candidate','validated_method'])])


@pytest.mark.parametrize('wait_for', [None, dict(kind='due',at='2026-12-03T00:00:00Z',purpose='Recheck')])
def test_waiting_assignment_uses_its_children_and_does_not_ignore_a_different_wait_target(wait_for):
    raw=invalid_assignment();raw['assign_work']['tasks'][0]['method_delivery']=None
    raw['assign_work']['continuation']['wait_for']=wait_for
    if wait_for is None:
        assert assignment.AssignWork.model_validate(raw['assign_work']).continuation.next_action=='wait'
    else:
        errors=owner._safe_errors(packet(),raw,ValueError())
        assert errors['issues']==[dict(path=['assign_work','continuation','wait_for'],rule='schema_validation')]


def test_new_guidance_preserves_original_and_does_not_echo_unrecognized_errors():
    raw=invalid_assignment();before=deepcopy(raw)
    guidance=assignment.material_repair_guidance(packet(),raw)
    assert 'method_delivery_role' in guidance and 'assignment_continuation_requires_continue' not in guidance
    assert raw==before and 'REJECTED_' not in guidance
    raw['assign_work']['tasks'][0]['method_delivery']=None
    raw['assign_work']['continuation']=None
    raw['assign_work']['tasks'][0]['PRIVATE_UNKNOWN_FIELD']='REJECTED_SECRET'
    assert assignment.material_repair_guidance(packet(),raw)==''


def test_actual_new_owner_claim_and_wire_carry_specific_repair_without_rewriting_old_receipt(tmp_path,monkeypatch):
    from test_assignment_children_wait import opened
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,original=opened(db)
        bad=invalid_assignment()
        bad['assign_work']['tasks'][0]['refs']=['catalog']
        bad['assign_work']['continuation']['evidence_refs']=['catalog']
        result=owner.receive(db,'v',wid,step_binding=original['binding'],raw=bad,producer=paid(original))
        assert result['state']=='rejected'
        known=deepcopy(owner.require_known_result(db,'v',wid,original['binding']))
        repaired=owner.prepare(db,'v',wid)
        assert owner.require_known_result(db,'v',wid,original['binding'])==known
    wire=_Provider._messages(repaired)
    text=json.dumps(wire,ensure_ascii=False)
    assert 'method_delivery_role' in text and 'assignment_continuation_requires_continue' not in text
    assert 'REJECTED_' not in text
    assert repaired['repair_context']['safe_errors']==known['safe_errors']
