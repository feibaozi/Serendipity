"""An unavailable directory check returns to the role as a local tool receipt."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.research_lab import team_dispatch, team_primary_repair as primary, team_rejection as rejection, team_stalled_review
from app.research_lab.planning import seal
from test_team_lead_owner_transport import accept, decision, env, initial_owner, lead_start


def test_missing_directory_discovery_can_continue_to_synthetic_capabilities(initial_owner):
    scene = initial_owner
    accept(scene, scene['packet'], decision(scene['packet']))
    version = scene['version']
    with closing(sqlite3.connect(scene['path'])) as db, db:
        task, = team_dispatch.status(db, version)['tasks'].values()
        packet = team_dispatch.dispatch(db, version, task['task_id'])

    discover = dict(tool_request=dict(op='discover'))
    scene['outputs'].append(discover)
    provider = scene['provider']
    assert provider.role('data', packet) == discover

    def run_tool(raw, turn):
        return tools.accept(scene['root'], scene['project'], version, task['task_id'], packet['binding'],
                            scene['chain'], 1, raw, turn=turn)

    rejected = run_tool(discover, 0)
    assert rejected['status'] == 'rejected' and 'no selected intraday directory' in rejected['reason']
    assert run_tool(discover, 0) == rejected

    capability_request = dict(tool_request=dict(op='prototype_capabilities'))
    scene['outputs'].append(capability_request)
    returned = provider.tool_turn('data', packet, 0, rejected)
    assert returned == capability_request
    capabilities = run_tool(returned, 1)
    assert capabilities['sample_scope'] == 'synthetic_only'
    assert capabilities['operators'] and not capabilities['formal_execution_authorized']
    with closing(sqlite3.connect(scene['path'])) as db:
        history = tools.consumed_history(db, version, task['task_id'], packet['binding'], 1)
        state = team_dispatch.status(db, version)
        assert state['tasks'][task['task_id']]['state'] == 'dispatched'
        assert [item['result'] for item in history] == [rejected, capabilities]
    with scene['workspace'].connection(readonly=True) as ledger:
        assert ledger.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
        purposes = [json.loads(row['document'])['purpose'] for row in ledger.execute('SELECT document FROM model_grants')]
    assert purposes.count('precompute_team:tool_data') == 1


def test_tool_intake_cannot_use_project_catalogue_outside_frozen_dispatch(initial_owner, monkeypatch):
    scene = initial_owner
    root, project, version, chain = (scene[key] for key in ('root', 'project', 'version', 'chain'))
    accept(scene, scene['packet'], decision(scene['packet']))
    provider = scene['provider']
    with closing(sqlite3.connect(scene['path'])) as db, db:
        task_id, = team_dispatch.status(db, version)['tasks']
        packet = team_dispatch.dispatch(db, version, task_id)
        sent = team_dispatch._sent(team_dispatch._history(db, version), task_id)
        assert set(sent['task']['materials']) == {'_question', 'dataset'}
    intent = dict(tool_request=dict(op='discover'))
    scene['outputs'].append(intent)
    assert provider.role('data', packet) == intent

    question, materials, _, path = rounds.context(root, project)
    project_only = dict(materials, intraday_catalogue=json.dumps(dict(partitions=[
        dict(table='industry_directory', partition='all', source_version='a' * 64)])))
    # Simulate a broader project projection without changing the version so
    # the intake must prove dispatch scope independently of the version guard.
    monkeypatch.setattr(rounds, 'context', lambda *args: (question, project_only, version, path))

    def no_read(*args, **kwargs):
        raise AssertionError('A project catalogue outside the task must not reach the read implementation')

    monkeypatch.setattr(tools, '_perform', no_read)
    result = tools.accept(root, project, version, task_id, packet['binding'], chain, 1, intent, turn=0)
    assert result['status'] == 'rejected' and 'no selected intraday directory' in result['reason']
    assert tools.accept(root, project, version, task_id, packet['binding'], chain, 1, intent, turn=0) == result


def test_prototype_wait_cannot_use_another_receipt_or_an_already_available_operation(initial_owner):
    scene = initial_owner
    accept(scene, scene['packet'], decision(scene['packet']))
    version = scene['version']
    with closing(sqlite3.connect(scene['path'])) as db, db:
        task_id, = team_dispatch.status(db, version)['tasks']
        packet = team_dispatch.dispatch(db, version, task_id)
    raw = dict(tool_request=dict(op='prototype_capabilities'))
    scene['outputs'].append(raw)
    assert scene['provider'].role('data', packet) == raw
    tools.accept(scene['root'], scene['project'], version, task_id, packet['binding'], scene['chain'], 1, raw, turn=0)

    with closing(sqlite3.connect(scene['path'])) as db, db:
        ref, = tools.consumed_sources(db, version, task_id, packet['binding'])
        before = team_dispatch.status(db, version)
        for catalogue_ref, operation, error in (
            ('tool:' + 'a' * 64, 'new_window', 'outside assigned materials'),
            (ref, 'group_trailing_window', 'already present'),
        ):
            wait = dict(kind='prototype_capability', catalogue_ref=catalogue_ref, operation=operation, version='1')
            progress = dict(summary='Read the catalogue.', evidence_refs=[catalogue_ref], unresolved='A capability is needed.',
                next_action='wait', approach='Check availability.', decision_use='Decide whether to design a sample.', wait_for=wait)
            with pytest.raises(ValueError, match=error):
                team_dispatch.checkpoint(db, version, task_id, binding=packet['binding'], progress=progress)
        assert team_dispatch.status(db, version) == before


def test_repeated_diagnostic_citation_stops_repair_despite_changes_to_limits(initial_owner):
    scene = initial_owner
    accept(scene, scene['packet'], decision(scene['packet']))
    root, project, version, chain = (scene[key] for key in ('root', 'project', 'version', 'chain'))
    with closing(sqlite3.connect(scene['path'])) as db, db:
        task_id, = team_dispatch.status(db, version)['tasks']
        packet = team_dispatch.dispatch(db, version, task_id)
    provider = scene['provider']
    intent = dict(tool_request=dict(op='discover'))
    scene['outputs'].append(intent)
    assert provider.role('data', packet) == intent
    result = tools.accept(root, project, version, task_id, packet['binding'], chain, 1, intent, turn=0)
    with closing(sqlite3.connect(scene['path'])) as db:
        ref, = tools.consumed_sources(db, version, task_id, packet['binding'])

    limit = dict(kind='missing', text='The catalogue was unavailable.', refs=[ref], recheck='Check for a selected directory.')
    original = dict(observed='The diagnostic proves coverage.', refs=['dataset', ref], limits=[limit])
    scene['outputs'].append(original)
    actual = provider.tool_turn('data', packet, 0, result)
    producer = transport.confirm_tool_completion(root, project, version, chain, packet, 0, actual)
    with closing(sqlite3.connect(scene['path'])) as db, db:
        rounds._receive_project_role(db, root, project, version, 'data', packet, actual, producer=producer)
        base = primary.base(db, version, task_id, project=project)
        first = rejection.replay(db, version, 'primary', base['origin_ticket'])
        assert first['rejections'][0]['errors']['issues'] == [dict(path=['refs', 1], rule='observation_basis')]
        claim = rejection.prepare(db, version, 'primary', base['origin_ticket'], base_request=base, project=project)
        assert ref in claim['instruction'] and 'observed=null' in claim['instruction']

    revised = dict(original, refs=[ref, 'dataset'], limits=[limit, dict(limit, kind='quality', text='A new warning.')])
    scene['outputs'].append(revised)
    ticket = transport.role_repair_ticket(project, version, claim)
    raw = provider.repair_role('data', claim, ticket)
    producer = dict(slot='repair_data', ticket=ticket, wire_hash=seal(provider._messages(claim)))
    with closing(sqlite3.connect(scene['path'])) as db, db:
        primary.receive(db, version, task_id, packet=claim, raw=raw, producer=producer)
        state = rejection.replay(db, version, 'primary', base['origin_ticket'])
        assert state['status'] == 'no_progress' and state['result']['errors']['issues'] == [dict(path=['refs', 0], rule='observation_basis')]
        assert rejection.prepare(db, version, 'primary', base['origin_ticket'], base_request=base, project=project) is None
        pending, = team_stalled_review.pending_sources(db, version)
        assert pending == dict(stage='primary', request_binding=base['origin_ticket'],
            terminal_result_binding=state['result']['binding'], terminal_status='no_progress')
