"""All known role input locations select opinions without changing local packets."""
from copy import deepcopy
from contextlib import closing
import json
import sqlite3

import pytest

from app.research_lab import peer_material_wire_projection as projection
from app.research_lab.planning import canonical
from test_owner_assistance_wire_projection import objects


def peer():
    return dict(status='supported', finding='The declared coverage is incomplete.', refs=['catalog'])


def assigned():
    reply = peer()
    return dict(task_id='task', goal='Review the returned scope.', completion_criteria='Keep limits.',
        kind='primary', assignment=canonical(dict(task_id='task', goal='Review.', completion_criteria='Cite.')),
        pending_team_replies={'parent': dict(role='data', kind='assistance', state='returned', work_id='work', reply=reply)},
        peer_messages={'request': [dict(op='answer', request_id='request', message_id='message', reply=reply)]},
        peer_replies={'request': dict(op='answer', request_id='request', message_id='message', reply=reply)},
        peer_requests=['request'], team_tasks=[dict(task_id='task', role='challenge', goal='Review.', state='ready')])


@pytest.mark.parametrize('role', ['data', 'method', 'clarification', 'display', 'challenge', 'observer', 'custodian'])
def test_role_inputs_project_materials_and_every_assignment_peer_location(role):
    task = dict(question_version='version', question='Original question.',
        minimum_delivery=canonical(dict(assignment=canonical(assigned()))),
        materials={'catalog': 'Approved description.', 'peer:source': canonical(peer())})
    original = deepcopy(task)
    value = dict(task=task) if role == 'method' else task
    result = projection.inputs(value, role=role)
    assert task == original
    assert peer() not in list(objects(result))
    text = canonical(result)
    assert peer()['finding'] in text and 'peer:source' in text and 'parent' in text
    assert 'work' in text and 'catalog' in text


def test_actual_tools_message_entry_projects_nested_body_and_preserves_frozen_input():
    from app.api import research_team_tools as tools
    raw = dict(question='Original question.', question_version='v', minimum_delivery=canonical(assigned()),
        materials={'catalog': 'Declared scope.', 'peer:source': canonical(peer())})
    packet = dict(peer_material_wire_protocol=projection.VERSION,
        messages=[dict(role='system', content='Review only the assigned scope.'), dict(role='user', content=canonical(raw))])
    before = deepcopy(packet)
    wire = tools.messages('challenge', packet)
    assert packet == before
    assert peer() not in list(objects(wire))
    assert peer()['finding'] in canonical(wire)


@pytest.mark.parametrize('stage', ['primary', 'assistance', 'task_action'])
def test_repair_wire_projects_both_materials_and_reply_packet_inputs(stage):
    role_inputs = dict(question='Original question.', minimum_delivery=canonical(assigned()),
        materials={'peer:source': canonical(peer())})
    evidence = dict(peer_material_wire_protocol=projection.VERSION, role='data', kind='assistance' if stage == 'assistance' else 'primary',
        materials=role_inputs['materials'], source_scope={'PRIVATE_SCOPE': 'LOCAL_ONLY'}, origin_producer={'raw': 'LOCAL_ONLY'},
        reply_packet=dict(inputs=role_inputs, schema={'type': 'object'}, raw='LOCAL_ONLY'))
    packet = dict(stage=stage, evidence=evidence, instruction='Repair only the same task.', schema={'type': 'object'},
        safe_errors=dict(issues=[dict(path=['refs'], rule='material_references')]))
    before = deepcopy(packet)
    wire = projection.repair_messages(packet)
    assert packet == before
    assert peer() not in list(objects(wire))
    assert 'LOCAL_ONLY' not in canonical(wire) and 'PRIVATE_SCOPE' not in canonical(wire)
    assert peer()['finding'] in canonical(wire)


def test_method_pending_data_has_no_archived_full_data_reply():
    data = dict(observed='Only declared fields are known.', refs=['catalog'], limits=[])
    value = dict(task=dict(question='Original question.', minimum_delivery=canonical(assigned()), materials={'catalog': 'Description.'}),
        pending_data={'data': dict(role='data', kind='primary', state='returned', work_id='work', reply=data)})
    view = projection.inputs(value, role='method')
    assert data not in list(objects(view))
    assert data['observed'] in canonical(view)


def test_method_adopted_data_and_workspace_prior_renderings_are_not_replayed():
    data = dict(observed='Only the declared fields are known.', refs=['catalog'], limits=[])
    brief = dict(assignment=canonical(assigned()), target='task/task',
        item=dict(kind='open', text=canonical(dict(task_id='task', goal='Review.', completion_criteria='Cite.')), refs=['catalog']),
        previous=dict(work_id='old', proposal='LOCAL_ONLY_RENDERED_OLD_REPLY', raw=data),
        upstream=dict(id='source-work', outcome='adopt', adopted_text='LOCAL_ONLY_RENDERED_OLD_REPLY'),
        context={'delivery': dict(kind='confirmed', text='LOCAL_ONLY_RENDERED_OLD_REPLY', refs=['catalog'])})
    value = dict(task=dict(question='Original question.', minimum_delivery=canonical(brief), materials={'catalog': 'Description.'}), data=data)
    before = deepcopy(value)
    view = projection.inputs(value, role='method')
    assert value == before
    assert data not in list(objects(view)) and 'LOCAL_ONLY_RENDERED_OLD_REPLY' not in canonical(view)
    assert data['observed'] in canonical(view) and 'source-work' in canonical(view)


def test_undeclared_input_archive_cannot_bypass_peer_projection():
    with pytest.raises(ValueError, match='unsupported role input'):
        projection.inputs(dict(question='Review.', archive=dict(reply=peer())), role='challenge')


@pytest.mark.parametrize('stage', ['primary', 'assistance', 'task_action'])
@pytest.mark.parametrize('issued_before_reference', [False, True])
def test_current_dispatch_and_repair_origin_freeze_projection_protocol(tmp_path, stage, issued_before_reference):
    from app.research_lab import team_dispatch as dispatch, team_rejection as rejection, team_consultation as peers
    from app.research_lab import team_primary_repair, team_assistance_repair, team_action_repair
    from app.research_lab.planning import seal
    from team_primary_fixture import current_primary
    from test_team_dispatch import assignment
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        setup = current_primary(db, 'v', question='Review declared coverage.', materials={'catalog': 'A synthetic catalogue.'},
            decision=dict(initial_answer='Check the scope.', minimum_delivery='Report limitations.', assignments=[assignment('data')]))
        request = dispatch.dispatch(db, 'v', setup['task_ids']['data'])
        if stage == 'assistance':
            asked = peers.submit_task(db, 'v', request['binding'], dict(role='observer', question='Check limits.',
                decision_use='Review coverage.', refs=['catalog']))
            request = dispatch.dispatch(db, 'v', asked['task_id'])
        task_id = request['task_id']
        bad = dict(task_progress=dict(summary='Checked scope.', evidence_refs=['outside'], unresolved='Coverage unknown.', next_action='continue')) if stage == 'task_action' else dict(invalid_final='Rejected final remains local.')
        dispatch.collect(db, 'v', task_id, binding=request['binding'], error='Fixed contract rejection', rejected_reply=bad)
        adapter = {'primary': team_primary_repair, 'assistance': team_assistance_repair, 'task_action': team_action_repair}[stage]
        base = adapter.base(db, 'v', task_id, project='local-domain-fixture')
        assert base['peer_material_wire_protocol'] == projection.VERSION
        errors = {'primary': rejection.safe_primary_errors, 'assistance': rejection.safe_assistance_errors,
            'task_action': rejection.safe_action_errors}[stage](base, bad, ValueError('fixed test rejection'))
        rejection.record(db, 'v', stage, base['origin_ticket'], raw=bad, errors=errors, producer=base['origin_producer'], origin=base)
        if issued_before_reference:
            origin = base['origin_ticket']
            state = rejection.replay(db, 'v', stage, origin)
            body = rejection._claim_body('local-domain-fixture', 'v', stage, origin, state['rejections'][-1],
                1, base, origin_protocol=state['origin_protocol'])
            old = dict(body, binding=seal(body))
            original_wire = projection.repair_messages(old)
            rows = rejection.history(db, 'v', stage, origin)
            rejection._append(db, 'v', stage, origin, rows, dict(op='claim', packet=old,
                ticket=rejection.ticket('local-domain-fixture', old)))
        claim = rejection.prepare(db, 'v', stage, base['origin_ticket'], base_request=base, project='local-domain-fixture')
        original = deepcopy(claim)
        from app.api.research_role_transport import _Provider
        wire = _Provider._messages(claim)
        body = json.loads(wire[1]['content'])
        view = body['evidence'] if issued_before_reference else body['current']
        task_inputs = view['role_inputs'].get('task', view['role_inputs'])
        if issued_before_reference:
            assert 'repair_materials_protocol' not in claim and claim == old
            assert wire == original_wire and task_inputs['materials'] == view['materials']
        else:
            assert claim['repair_materials_protocol'] == projection.REPAIR_MATERIALS_REF
            assert task_inputs['materials_ref'] == dict(source='current.materials')
            assert 'materials' not in task_inputs and view['materials'] == projection.materials(base['materials'])
        assert rejection.require_current_claim(db, 'v', stage, base['origin_ticket'], claim, base) == claim
        assert claim == original and bad not in list(objects(wire))
        assert adapter.require_base(db, 'v', base, current=False) == base
        assert seal(claim) == seal(original)


def test_shared_reference_requires_identical_scope_and_values_including_nested_task():
    role_inputs = dict(task=dict(materials={'catalog': 'A'}))
    evidence = dict(peer_material_wire_protocol=projection.VERSION, role='observer', materials={'catalog': 'A'},
        reply_packet=dict(inputs=role_inputs, schema={}))
    packet = dict(stage='assistance', evidence=evidence, instruction='Inspect.', schema={}, safe_errors={},
        repair_materials_protocol=projection.REPAIR_MATERIALS_REF)
    wire = projection.repair_messages(packet)
    view = json.loads(wire[1]['content'])['evidence']
    assert view['role_inputs']['task']['materials_ref']['source'] == 'evidence.materials'
    assert view['materials'] == {'catalog': 'A'}
    role_inputs['task']['materials']['different'] = 'B'
    assert not projection.has_shared_repair_materials(evidence)
    with pytest.raises(ValueError, match='no exact shared'):
        projection.repair_messages(packet)
    role_inputs['task']['materials']['catalog'] = 'changed'
    with pytest.raises(ValueError, match='differs from its bound'):
        projection.repair_messages(packet)
    with pytest.raises(ValueError, match='no exact shared'):
        projection.repair_messages(dict(packet, repair_materials_protocol='unknown'))


@pytest.mark.parametrize('fault', ['unknown_assignment', 'local_path', 'bad_dependency', 'missing_protocol'])
def test_unknown_or_unsafe_role_shapes_are_rejected(fault):
    value = assigned()
    if fault == 'unknown_assignment':
        value['future_archive'] = dict(reply=peer())
    elif fault == 'local_path':
        value['pending_team_replies']['parent']['reply']['finding'] = 'See C:/private/series.parquet'
    elif fault == 'bad_dependency':
        value['pending_team_replies']['parent']['work_id'] = None
    else:
        with pytest.raises(ValueError):
            projection.repair_messages(dict(stage='primary', evidence=dict(role='data')))
        return
    with pytest.raises(ValueError):
        projection.inputs(dict(minimum_delivery=canonical(value)), role='challenge')
