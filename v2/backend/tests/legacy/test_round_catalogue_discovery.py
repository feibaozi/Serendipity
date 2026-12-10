"""Role catalogue discovery uses local permissions, not frozen reference lists."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest
from jsonschema import validate, ValidationError

from app.api import research_team_tools as tools
from app.api.research_internal_check import operation_schema
from app.research_lab import specialist_pilot, team_dispatch
from app.research_lab.planning import DatasetCapability
from test_team_lead_owner_transport import accept, decision, env, initial_owner
from test_team_lead_start_transport import lead_start as original_lead_start
from test_research_lab_flow_v2 import ask


@pytest.fixture(params=[False, True], ids=['bound-project', 'unbound-project'])
def lead_start(env, monkeypatch, request):
    from app.research_lab import intent_alignment
    create = env.f.create

    def create_confirmed(*args, **kwargs):
        if request.param:
            args = (args[0],)
        project = create(*args, **kwargs)
        question = env.f.read(project)['original_text']
        proposal = deepcopy(env.p)
        proposal['original_text'] = question
        for slot in ('population', 'signal', 'outcome', 'decision_time'):
            proposal[slot]['evidence'] = [dict(turn_id='t0', quote=question)]
        proposal['narrative']['evidence'] = {
            key: [dict(turn_id='t0', quote=question)] for key in ('purpose', 'requested_mode')}
        _, response = ask(env.f, project, proposal)
        assert response['status'] == 'returned'
        alignment = intent_alignment.read(env.ws.root, project)
        intent_alignment.confirm(env.f, project, expected_epoch=0,
            **alignment['proposal'], minimum_delivery='Engineering metadata discovery only.')
        return project

    monkeypatch.setattr(env.f, 'create', create_confirmed)
    return original_lead_start.__wrapped__(env, monkeypatch)


def register_alternatives(env):
    original = env.f._source(env.d['dataset_id']).model_dump()
    for dataset_id, allowed in [('local_second', True), ('denied', False)]:
        source = dict(original, dataset_id=dataset_id, research_allowed=allowed, external_allowed=False,
                      availability_basis='C:/private/operator-notes')
        env.f.register_dataset(DatasetCapability.model_validate(source))
        facts = dict(env.d, dataset_id=dataset_id, research_allowed=allowed)
        env.f.register_data_facts(facts)


def test_discovery_contract_is_real_for_ordinary_and_native_method_tools():
    expected = operation_schema('catalogue_discover')
    native = specialist_pilot.sdk_method_tool_contract()['schema']['oneOf']
    assert expected in native
    packet = dict(role='data', schema=dict(oneOf=[], **{'$defs': {}}))
    specialist_pilot.apply_prototype_contract(packet, {})
    choices = packet['schema']['oneOf'][0]['properties']['tool_request']['oneOf']
    assert expected in choices
    validate(dict(op='catalogue_discover'), expected)
    with pytest.raises(ValidationError):
        validate(dict(op='catalogue_discover', path='C:/private'), expected)
    help_text = tools.instructions('method', intraday_selected=False)
    assert 'catalogue_discover' in help_text
    assert 'Only the synthetic tools' not in help_text


def test_project_without_selected_source_can_discover_multiple_local_candidates(env):
    register_alternatives(env)
    project = env.f.create('Which source covers this question?')
    assert env.f.read(project)['dataset_id'] is None
    result = tools._perform(env.ws.root, dict(project=project), 'data',
                            dict(intent=dict(op='catalogue_discover'), purpose='Find available sources'), (), {})
    assert [x['dataset_id'] for x in result['items']] == ['local_second', env.d['dataset_id']]
    assert result['items'][0]['external_allowed'] is False
    assert result['rows_read'] == 0
    assert all(not x['observed_coverage_checked'] for x in result['items'])
    assert env.f.read(project)['dataset_id'] is None
    assert 'snapshot' not in json.dumps(result) and str(env.ws.root) not in json.dumps(result)
    assert 'C:/private' not in json.dumps(result) and 'input.parquet' not in json.dumps(result)


def test_normal_role_receipt_is_idempotent_and_reaches_fixed_continuation(initial_owner, env):
    scene = initial_owner
    accept(scene, scene['packet'], decision(scene['packet']))
    with closing(sqlite3.connect(scene['path'])) as db, db:
        task, = team_dispatch.status(db, scene['version'])['tasks'].values()
        request = team_dispatch.dispatch(db, scene['version'], task['task_id'])
    # The additional source was not present in the leader's frozen materials.
    register_alternatives(env)
    raw = dict(tool_request=dict(op='catalogue_discover'))
    scene['outputs'].append(raw)
    assert scene['provider'].role('data', request) == raw
    args = (scene['root'], scene['project'], scene['version'], task['task_id'], request['binding'], scene['chain'], 1, raw)
    result = tools.accept(*args, turn=0)
    assert tools.accept(*args, turn=0) == result
    assert {x['dataset_id'] for x in result['items']} == {'local_second', env.d['dataset_id']}
    with closing(sqlite3.connect(scene['path'])) as db:
        records = tools.consumed_history(db, scene['version'], task['task_id'], request['binding'], 0)
        assert len(records) == 1 and records[0]['result'] == result
        source = tools.validate_source(db, scene['version'], records[0]['ref'])
        assert source['evidence_kind'] == 'availability_evidence'
    next_request = dict(tool_request=dict(op='prototype_capabilities'))
    scene['outputs'].append(next_request)
    assert scene['provider'].tool_turn('data', request, 0, result) == next_request
    wire = scene['wires'][-1][1]
    assert 'local_second' in json.dumps(wire)
    assert 'snapshot' not in json.dumps(result)
    assert 'C:/private' not in json.dumps(wire) and 'input.parquet' not in json.dumps(wire)
    assert str(scene['root']) not in json.dumps(wire)


def test_discovery_rejects_paths_and_rechecks_local_permission(env):
    register_alternatives(env)
    result = tools._catalogue_result(env.ws.root)
    with pytest.raises(ValueError, match='invalid catalogue discovery fields'):
        tools._perform(env.ws.root, {}, 'data', dict(intent=dict(op='catalogue_discover', path='C:/private'),
                       purpose='Inspect metadata'), (), {})
    source = env.f._source('local_second').model_dump()
    env.f.register_dataset(DatasetCapability.model_validate(dict(source, research_allowed=False)))
    env.f.register_data_facts(dict(env.d, dataset_id='local_second', research_allowed=False))
    with pytest.raises(ValueError, match='permission changed'):
        tools.require_current_result(env.ws.root, {}, result)
