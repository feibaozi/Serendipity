"""Local footer checks and explicit per-task adoption retain actual versions."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_team_tools as tools
from app.research_lab import team_dispatch
from app.research_lab.planning import DatasetCapability
from test_round_catalogue_discovery import env, initial_owner, lead_start, register_alternatives
from test_team_lead_owner_transport import accept, decision


def dispatch(scene):
    accept(scene, scene['packet'], decision(scene['packet']))
    with closing(sqlite3.connect(scene['path'])) as db, db:
        task, = team_dispatch.status(db, scene['version'])['tasks'].values()
        return task, team_dispatch.dispatch(db, scene['version'], task['task_id'])


def test_normal_role_inspects_and_adopts_selected_versions(initial_owner, env):
    scene = initial_owner
    task, request = dispatch(scene)
    register_alternatives(env)
    project_source = env.f.read(scene['project'])['dataset_id']

    def invoke(intent, turn):
        raw = dict(tool_request=intent)
        scene['outputs'].append(raw)
        if turn == 0:
            returned = scene['provider'].role('data', request)
        else:
            returned = scene['provider'].tool_turn('data', request, turn - 1, result)
        assert returned == raw
        return tools.accept(scene['root'], scene['project'], scene['version'], task['task_id'],
                            request['binding'], scene['chain'], 1, returned, turn=turn)

    result = invoke(dict(op='catalogue_discover'), 0)
    assert len(result['items']) == 2
    result = invoke(dict(op='catalogue_inspect', dataset_id='local_second'), 1)
    assert result['actual_snapshot']['rows'] == 31
    assert {c['name'] for c in result['actual_snapshot']['columns']} == {'stock_code', 'trade_date', 'volume', 'close', 'adj_factor'}
    assert result['rows_read'] == 0 and not result['observed_coverage_checked']
    with closing(sqlite3.connect(scene['path'])) as db:
        first = tools.consumed_history(db, scene['version'], task['task_id'], request['binding'], 1)[-1]['ref']
    result = invoke(dict(op='catalogue_inspect', dataset_id=env.d['dataset_id']), 2)
    with closing(sqlite3.connect(scene['path'])) as db:
        second = tools.consumed_history(db, scene['version'], task['task_id'], request['binding'], 2)[-1]['ref']
    intent = dict(op='catalogue_adopt', inspect_refs=[first, second], reason='Both registered sources have the required declared scope; coverage remains to be checked.')
    result = invoke(intent, 3)
    assert result['operation'] == 'catalogue_adopt' and result['status'] == 'available'
    assert [x['inspection']['dataset_id'] for x in result['adopted']] == ['local_second', env.d['dataset_id']]
    assert not result['formal_execution_authorized']
    again = tools.accept(scene['root'], scene['project'], scene['version'], task['task_id'], request['binding'],
                          scene['chain'], 1, dict(tool_request=intent), turn=3)
    assert again == result
    assert env.f.read(scene['project'])['dataset_id'] == project_source
    with closing(sqlite3.connect(scene['path'])) as db:
        history = tools.consumed_history(db, scene['version'], task['task_id'], request['binding'], 3)
        assert len(history) == 4
        adopted = tools.validate_source(db, scene['version'], history[-1]['ref'])
        assert json.loads(adopted['value']) == result
    assert 'C:/private' not in json.dumps(result) and 'input.parquet' not in json.dumps(result)
    source = env.f._source('local_second').model_dump()
    env.f.register_dataset(DatasetCapability.model_validate(dict(source, research_allowed=False)))
    env.f.register_data_facts(dict(env.d, dataset_id='local_second', research_allowed=False))
    with pytest.raises(ValueError):
        tools.accept(scene['root'], scene['project'], scene['version'], task['task_id'], request['binding'],
                     scene['chain'], 1, dict(tool_request=intent), turn=3)


def test_adoption_requires_actual_same_task_inspection(env):
    register_alternatives(env)
    with pytest.raises(ValueError, match='this task inspected version'):
        tools._catalogue_adopt(env.ws.root, dict(op='catalogue_adopt', inspect_refs=['tool:'+'a'*64], reason='Select a source'), [])
    inspected = tools._catalogue_inspect(env.ws.root, 'local_second')
    rows = [dict(binding='a'*64, event=dict(op='result', result=inspected))]
    for bad in (dict(op='catalogue_adopt', inspect_refs=['tool:'+'a'*64], reason='C:/private/file'),
                dict(op='catalogue_adopt', inspect_refs=['tool:'+'a'*64]*2, reason='Duplicate')):
        with pytest.raises(ValueError, match='invalid source adoption'):
            tools._catalogue_adopt(env.ws.root, bad, rows)
    source = env.f._source('local_second').model_dump()
    env.f.register_dataset(DatasetCapability.model_validate(dict(source, availability_basis='new declaration')))
    with pytest.raises(ValueError, match='version or research permission changed'):
        tools._catalogue_adopt(env.ws.root, dict(op='catalogue_adopt', inspect_refs=['tool:'+'a'*64], reason='Changed'), rows)


def test_inspection_detects_actual_snapshot_tamper(env):
    register_alternatives(env)
    source = env.f._source('local_second')
    path = env.ws.root / source.snapshot
    with path.open('ab') as stream:
        stream.write(b'changed')
    with pytest.raises(ValueError, match='snapshot integrity'):
        tools._catalogue_inspect(env.ws.root, 'local_second')
