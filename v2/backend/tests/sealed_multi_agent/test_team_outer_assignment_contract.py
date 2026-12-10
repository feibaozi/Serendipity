"""A continued owner may dispatch only within its frozen business scope."""
from copy import deepcopy

import pytest

from app.research_lab import team_work_assignment as assignment
from test_team_work_assignment_contract import contract


def coordinated():
    packet, decision, scope = contract()
    original = dict(kind='primary', role='data', refs=['dataset'], binding='sent', work_id='work', state='returned')
    independent = dict(original, binding='independent', work_id='independent-work')
    prefix = dict(tasks={'related': original, 'unrelated': independent})
    packet.update(stage_origin=dict(stage='coordination', case_id='case', request_binding='request'),
                  current_business_request=dict(stage='coordination', binding='business'),
                  assignment_scope_protocol=assignment.SCOPE_PROTOCOL,
                  assignment_action_protocol=assignment.ASSIGNMENT_ACTION_PROTOCOL,
                  progress_protocol=assignment.team.TASK_PROGRESS_PROTOCOL)
    packet['assignment_context'] = dict(stage_origin=deepcopy(packet['stage_origin']),
        business_request_binding='business', dispatch_binding='prefix', visible_tasks={'related': deepcopy(original)})
    decision['tasks'][0]['depends_on'] = ['related']
    decision.pop('approach');decision.pop('decision_use')
    return packet, decision, scope, prefix


def test_non_summary_assignment_preserves_actual_stage_and_replays_exact_visible_dependency():
    packet, decision, scope, prefix = coordinated()
    tasks, signature = assignment.plan('v', packet, decision, scope, prefix)
    event = dict(op=assignment.ASSIGNMENT_EVENT, owner_work_id=packet['owner_work_id'],
        owner_step_binding=packet['binding'], owner_result_binding='result', producer={},
        decision=assignment.AssignWork.model_validate(decision).model_dump(), input_scope=scope,
        assignments=tasks, item_bindings={item['task_id']: 'item' for item in tasks}, signature=signature,
        assignment_context=deepcopy(packet['assignment_context']),
        assignment_action_protocol=assignment.ASSIGNMENT_ACTION_PROTOCOL,
        progress_protocol=assignment.team.TASK_PROGRESS_PROTOCOL)
    jobs, order = deepcopy(prefix['tasks']), list(prefix['tasks'])
    assignment.replay(jobs, order, event, dict(binding='application'), 'v')
    added = jobs[tasks[0]['task_id']]
    assert added['depends_on'] == ['related']
    assert added['owner_assignment'] == 'application'
    assert event['assignment_context']['stage_origin']['stage'] == 'coordination'


@pytest.mark.parametrize('fault', ['hidden_dependency', 'business_identity', 'stage_identity', 'changed_task'])
def test_non_summary_assignment_cannot_expand_or_relabel_frozen_context(fault):
    packet, decision, scope, prefix = coordinated()
    if fault == 'hidden_dependency':
        decision['tasks'][0]['depends_on'] = ['unrelated']
    elif fault == 'business_identity':
        packet['current_business_request']['binding'] = 'different-business'
    elif fault == 'stage_identity':
        packet['stage_origin']['stage'] = 'supplement_review'
        packet['current_business_request']['stage'] = 'supplement_review'
    else:
        prefix['tasks']['related']['binding'] = 'different-execution'
    with pytest.raises(ValueError):
        assignment.plan('v', packet, decision, scope, prefix)


def test_assignment_wait_is_bound_to_its_children_not_unrelated_work(monkeypatch):
    receipt = dict(application=dict(kind='assign_work', binding='application'))
    row = dict(event=dict(assignments=[dict(task_id='child')]))
    monkeypatch.setattr(assignment, 'require_application', lambda *args: row)
    tasks = dict(child=dict(state='returned'), independent=dict(state='working'))
    monkeypatch.setattr(assignment.team, 'status', lambda *args: dict(tasks=tasks))
    assert assignment.results_ready(None, 'v', receipt)
    tasks['child']['state'] = 'dispatched'
    assert not assignment.results_ready(None, 'v', receipt)


def review_case():
    from app.research_lab import team_dispatch_summary as summary
    packet, _, _ = contract()
    packet.update(assignment_context={}, summary_binding_protocol=summary.SUMMARY_BINDING_PROTOCOL)
    packet['current_business_request']['evidence']['items'] = [dict(
        task_id='data', work_id='submitted-version', role='data', state='returned', reply=dict(observed='Synthetic metadata.'))]
    raw = dict(items=[dict(task_id='data', outcome='adopt', reason='Supports the assigned metadata question.',
        basis='The returned synthetic metadata preserves the stated limitations.',
        delivery=dict(scope='required', status='satisfied'))], reason='Review before dispatching further validation.')
    return packet, raw


def test_intermediate_review_binds_current_submission_without_final_step():
    from app.research_lab import team_work_review
    packet, raw = review_case()
    checked = team_work_review.parse(packet, raw)
    assert checked['items'][0]['work_id'] == 'submitted-version'
    assert checked['items'][0]['role'] == 'data'
    assert checked['items'][0]['delivery']['work_id'] == 'submitted-version'
    assert 'next_step' not in checked
    assert 'work_id' not in raw['items'][0]


@pytest.mark.parametrize('fault', ['old_version', 'unknown_task', 'failed_adoption', 'false_satisfaction'])
def test_intermediate_review_cannot_mislabel_submission_or_delivery(fault):
    from app.research_lab import team_work_review
    packet, raw = review_case()
    if fault == 'old_version':
        raw['items'][0]['work_id'] = 'old-version'
    elif fault == 'unknown_task':
        raw['items'][0]['task_id'] = 'unknown'
    elif fault == 'failed_adoption':
        packet['current_business_request']['evidence']['items'][0]['state'] = 'failed'
    else:
        raw['items'][0]['outcome'] = 'unresolved'
    with pytest.raises(ValueError):
        team_work_review.parse(packet, raw)


def test_intermediate_review_application_is_persistent_and_idempotent(monkeypatch):
    import sqlite3
    from app.research_lab import specialist_rounds, team_owner_work as owner, team_work_review
    packet, raw = review_case()
    packet['business_request_binding'] = 'business'
    value = team_work_review.parse(packet, raw)
    receipt = dict(owner_work_id='owner', step_binding='step', result_binding='result',
        output_kind='review_work', value=value, producer=dict(slot='owner_work'), application=None)
    monkeypatch.setattr(owner, 'require_result', lambda *args: receipt)
    monkeypatch.setattr(owner, 'require_known_result', lambda *args: dict(packet=packet))
    monkeypatch.setattr(owner, 'require_step', lambda *args, **kwargs: packet)
    with sqlite3.connect(':memory:') as db:
        specialist_rounds.initialize(db)
        binding = team_work_review.apply(db, 'v', receipt)
        assert team_work_review.apply(db, 'v', receipt) == binding
        rows = specialist_rounds.history(db, ['team-work-review', 'v'])
        assert len(rows) == 1
        assert rows[0]['event']['review']['items'][0]['work_id'] == 'submitted-version'
        assert team_work_review.require_application(db, 'v', receipt, binding) == rows[0]
        with pytest.raises(ValueError):
            team_work_review.require_application(db, 'v', receipt, 'unknown-application')


def test_rewording_rejected_review_does_not_evade_no_progress_detection():
    from app.research_lab import team_owner_work as owner
    packet, raw = review_case()
    packet['peer_messages'] = []
    raw['items'][0]['work_id'] = 'wrong-version'
    errors = dict(issues=[dict(path=['review_work'], rule='work_review_submission')])
    first = owner._objective_signature(packet, dict(review_work=raw), errors)
    raw['reason'] = 'Rephrased explanation.'
    raw['items'][0]['basis'] = 'Another explanation for the same wrong submission.'
    assert owner._objective_signature(packet, dict(review_work=raw), errors) == first


def test_schema_declares_review_only_for_new_explicit_claim_capability():
    from app.research_lab import team_dispatch_summary as summary, team_owner_work as owner
    packet, _, scope = contract()
    business = dict(stage='summary', schema=summary.Summary.model_json_schema(), evidence={})
    old = owner._schema(business, scope['materials'], assignment_scope_protocol=assignment.SCOPE_PROTOCOL,
                        summary_binding_protocol=summary.SUMMARY_BINDING_PROTOCOL)
    current = owner._schema(business, scope['materials'], assignment_scope_protocol=assignment.SCOPE_PROTOCOL,
                            summary_binding_protocol=summary.SUMMARY_BINDING_PROTOCOL,
                            stage=packet['stage_origin']['stage'], allow_review=True)
    assert not any('review_work' in branch.get('properties', {}) for branch in old['oneOf'])
    assert any('review_work' in branch.get('properties', {}) for branch in current['oneOf'])
    assert 'ReviewWork' not in old['$defs']
    assert 'ReviewWork' in current['$defs']


def test_prepare_uses_coordination_origin_when_business_has_no_stage(monkeypatch):
    """Exercise signing against the actual coordination business field shape."""
    import sqlite3
    from types import SimpleNamespace
    from app.research_lab import team_coordination, team_owner_work as owner, team_research_context
    packet, _, scope, _ = coordinated()
    state = dict(owner_work_id='owner', state='ready', project='project', stage_origin=packet['stage_origin'],
                 activation=dict(stage='coordination', request_binding='local-claim', entry='initial'), steps=[])
    business = dict(case_id='case', question='Original question', minimum_delivery='Assigned deliverable',
                    schema=team_coordination.Decision.model_json_schema(), binding='business',
                    dispatch_binding='prefix', tasks=[], **{key: scope[key] for key in ('materials', 'source_versions')})
    parts = dict(**scope, prior_progress=[], prior_requests=[], peer_messages=[], terminal_context=None,
                 repair_context=None, work_resume_context=None)
    monkeypatch.setattr(owner, 'replay', lambda *args: state)
    monkeypatch.setattr(owner, '_runnable', lambda *args: True)
    monkeypatch.setattr(owner, '_business_request', lambda *args: business)
    monkeypatch.setattr(owner, '_require_business_request', lambda *args, **kwargs: business)
    monkeypatch.setattr(owner, '_input_parts', lambda *args, **kwargs: parts)
    monkeypatch.setattr(owner, '_stall', lambda: SimpleNamespace(candidate=lambda *args: None,
                                                                prepare_context=lambda *args: None))
    monkeypatch.setattr(team_research_context, 'capture', lambda *args: None)
    def context(*args):
        signed = args[2]
        assert 'stage' not in signed['current_business_request']
        assert signed['stage_origin']['stage'] == 'coordination'
        return packet['assignment_context']
    monkeypatch.setattr(assignment, 'context', context)
    writes = []
    monkeypatch.setattr(owner, '_append', lambda *args: writes.append(args[-1]))
    with sqlite3.connect(':memory:') as db:
        result = owner.prepare(db, 'v', 'owner')
    assert result['stage_origin']['stage'] == 'coordination'
    assert result['assignment_context'] == packet['assignment_context']
    assert any('assign_work' in branch.get('properties', {}) for branch in result['schema']['oneOf'])
    assert writes[0]['packet'] == result


def test_first_coordination_owner_starts_from_request_without_fake_terminal(monkeypatch):
    import sqlite3
    from app.research_lab import specialist_rounds, team_coordination as coordination, team_owner_work as owner
    record = dict(status='pending', superseded=False, owner_start=None, request_binding='request',
                  claim=None)
    monkeypatch.setattr(coordination, 'replay', lambda *args: record)
    monkeypatch.setattr(coordination.team, '_history', lambda *args: [dict(event=dict(project='project'))])
    def prepare(*args):
        record.update(status='claimed', claim=dict(binding='local-claim'))
        return record['claim']
    monkeypatch.setattr(coordination, 'prepare', prepare)
    markers = []
    monkeypatch.setattr(coordination, '_append', lambda *args: markers.append(args[-1]))
    with sqlite3.connect(':memory:') as db:
        specialist_rounds.initialize(db)
        episode = coordination.select_owner_episode(db, 'v', 'project', 'case')
    assert episode['activation'] == dict(stage='coordination', request_binding='local-claim', entry='initial')
    assert markers[0]['op'] == 'owner_started'
    assert 'terminal_result_binding' not in episode['activation']
    record['owner_start'] = dict(markers[0], binding='activation-marker')
    monkeypatch.setattr(coordination, 'require_owner_origin', lambda *args: record)
    assert owner.require_activation(None, 'v', episode['stage_origin'], episode['activation']) == record['owner_start']
    assert owner.require_terminal_input(None, 'v', episode['stage_origin'], episode['activation']) == dict(
        terminal_context=None, materials={}, source_versions={}, input_origin=None)


def test_first_coordination_does_not_adopt_unmarked_legacy_claim(monkeypatch):
    import sqlite3
    from app.research_lab import team_coordination as coordination
    record = dict(status='claimed', superseded=False, owner_start=None)
    monkeypatch.setattr(coordination, 'replay', lambda *args: record)
    monkeypatch.setattr(coordination.team, '_history', lambda *args: [dict(event=dict(project='project'))])
    monkeypatch.setattr(coordination, 'prepare', lambda *args: pytest.fail('old claim must reconcile its original ticket'))
    with sqlite3.connect(':memory:') as db:
        assert coordination.select_owner_episode(db, 'v', 'project', 'case') is None
