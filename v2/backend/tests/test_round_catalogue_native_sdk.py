"""Actual Deep Agents tool loop with fixed native model replies and private data."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.append(str(Path(__file__).resolve().parents[3] / '_deepagents_acceptance_deps'))

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.research_lab import dialogue, method_harness_transport, team_dispatch
from app.research_lab import team_research_rounds as research
from app.research_lab.execution import digest
from test_round_catalogue_discovery import env, initial_owner, lead_start, register_alternatives
from test_team_dispatch import sample_reply


@pytest.mark.parametrize('lead_start', [True], indirect=True, ids=['unbound-project'])
@pytest.mark.parametrize('change_intent', [False, True], ids=['current-intent', 'changed-intent'])
def test_native_sdk_discovers_inspects_adopts_and_delivers_once(initial_owner, env, monkeypatch, change_intent):
    pytest.importorskip('deepagents')
    pytest.importorskip('langgraph.checkpoint.sqlite')
    scene = initial_owner
    assert env.f.read(scene['project'])['dataset_id'] is None
    leader_reply = dict(business_decision=dict(initial_answer='Inspect local registered sources.',
        minimum_delivery='A sourced account of metadata and its limits.', assignments=[dict(
            task_ref='method', role='method', goal='Inspect the available local catalogue and select relevant metadata.',
            completion_criteria='Report actual checks, selected sources and remaining coverage gaps.',
            refs=sorted(scene['packet']['materials']), depends_on=[])]))
    scene['outputs'].append(leader_reply)
    actual_leader_reply = scene['provider'].owner_work(scene['packet'],
        transport.owner_work_ticket(scene['project'], scene['version'], scene['packet']))
    with closing(sqlite3.connect(scene['path'])) as db:
        rounds._receive_owner_work(db, scene['root'], scene['project'], scene['version'], scene['packet'], actual_leader_reply)
    with closing(sqlite3.connect(scene['path'])) as db, db:
        task, = team_dispatch.status(db, scene['version'])['tasks'].values()
        packet = team_dispatch.dispatch(db, scene['version'], task['task_id'])
    register_alternatives(env)
    final = sample_reply('method')
    final.update(reason='The selected registered snapshot has a checked footer. Actual date and instrument coverage have not been scanned.',
                 decision_use='Retain the local source choice and its limits for leader review.')
    native_packets = []
    actual_send = transport.model_channel.send_once

    def send(route, wire, output, *, before_send, build_messages, native_request=False):
        assert native_request
        step = len(native_packets)
        serialized = json.dumps(wire)
        assert 'C:/private' not in serialized and 'input.parquet' not in serialized
        assert str(scene['root']) not in serialized
        contract = next(item['function']['parameters'] for item in wire['tools']
                        if item['function']['name'] == 'research_method_tool')
        assert all(op in json.dumps(contract) for op in ('catalogue_discover', 'catalogue_inspect', 'catalogue_adopt'))
        native_packets.append(deepcopy(wire))
        if step == 0:
            action = dict(op='catalogue_discover')
        elif step == 1:
            assert 'local_second' in serialized
            assert 'denied' not in serialized
            action = dict(op='catalogue_inspect', dataset_id='local_second')
        elif step == 2:
            with closing(sqlite3.connect(scene['path'])) as db:
                inspected = tools.consumed_history(db, scene['version'], packet['task_id'], packet['binding'], 1)[-1]
            receipt = inspected['result']
            assert receipt['operation'] == 'catalogue_inspect'
            assert receipt['actual_snapshot']['rows'] == 31
            assert receipt['observed_coverage_checked'] is False and receipt['external_allowed'] is False
            assert receipt['source_version'] and receipt['snapshot_sha256']
            action = dict(op='catalogue_adopt', inspect_refs=[inspected['ref']],
                          reason='The local snapshot footer supports a metadata-only source choice; observed coverage remains unknown.')
        elif step == 3:
            assert 'catalogue_adopt' in serialized and 'snapshot_integrity_and_footer_only' in serialized
            scene['outputs'].append(dict(content=json.dumps(final), tool_calls=[]))
            return actual_send(route, wire, output, before_send=before_send,
                               build_messages=build_messages, native_request=True)
        else:
            pytest.fail('Unexpected native model call after final delivery')
        scene['outputs'].append(dict(content=None, tool_calls=[dict(id=f'catalogue-{step}',
            name='research_method_tool', args=dict(request=action))]))
        return actual_send(route, wire, output, before_send=before_send,
                           build_messages=build_messages, native_request=True)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    raw, producer = rounds._run_method_sdk(scene['root'], scene['project'], scene['version'], scene['provider'], packet)
    assert raw == final and producer['slot'] == 'method_harness'
    assert len(native_packets) == 4
    with closing(sqlite3.connect(scene['path'])) as db:
        history = tools.consumed_history(db, scene['version'], packet['task_id'], packet['binding'], 2)
        assert [row['result']['operation'] for row in history] == ['catalogue_discover', 'catalogue_inspect', 'catalogue_adopt']
        adoption = history[-1]
        selected, = adoption['result']['adopted']
        assert selected['inspect_ref'] == history[1]['ref']
        assert selected['inspection'] == history[1]['result']
        assert json.loads(tools.validate_source(db, scene['version'], adoption['ref'])['value']) == adoption['result']
        harness = method_harness_transport.history(db, scene['project'], scene['version'], scene['chain'], packet)
        assert [r['event']['op'] for r in harness] == ['request', 'response'] * 4
    count = len(scene['calls'])
    assert rounds._run_method_sdk(scene['root'], scene['project'], scene['version'], scene['provider'], packet) == (raw, producer)
    assert len(scene['calls']) == count
    with dialogue.connection(scene['root']) as db:
        paid_before = db.execute('SELECT grant_id,request_key,result,input_document FROM model_receipts ORDER BY rowid').fetchall()
    if change_intent:
        changed = env.client.post(f"/projects/{scene['project']}/answers", json=dict(
            expected_epoch=0, text='Compare a different observation period.', targets=['population']))
        assert changed.status_code == 200, changed.text
        assert changed.json()['epoch'] == 1
        assert rounds.context(scene['root'], scene['project'])[2] != scene['version']
        checkpoint = rounds._method_sdk_path(scene['root'], scene['project'], scene['version'], packet)
        before_read = dict(review=digest(scene['path']), checkpoint=digest(checkpoint))
        assert rounds.known_method_sdk_completion(scene['root'], scene['project'], scene['version'], scene['chain'], packet) == (raw, producer)
        assert dict(review=digest(scene['path']), checkpoint=digest(checkpoint)) == before_read
        assert len(scene['calls']) == count
    with closing(sqlite3.connect(scene['path'])) as db:
        rounds._receive_project_role(db, scene['root'], scene['project'], scene['version'], 'method', packet, raw, producer=producer)
        state = team_dispatch.status(db, scene['version'])
        assert state['tasks'][packet['task_id']]['state'] == 'returned'
        assert len(tools.consumed_history(db, scene['version'], packet['task_id'], packet['binding'], 2)) == 3
        current, = research.rounds(db, scene['version'], scene['project']).values()
        if change_intent:
            assert current['interruption']['reason'] == 'user_intent_changed'
            assert packet['task_id'] in current['late_replies']
            assert current['replies'] == {} and current['ready_binding'] is None and current['review'] is None
            retained = db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall()
            rounds._receive_project_role(db, scene['root'], scene['project'], scene['version'], 'method', packet, raw, producer=producer)
            assert db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall() == retained
        else:
            assert packet['task_id'] in current['replies'] and current['late_replies'] == {}
    assert len(scene['calls']) == count
    assert env.f.read(scene['project'])['dataset_id'] is None
    with dialogue.connection(scene['root']) as db:
        assert db.execute('SELECT grant_id,request_key,result,input_document FROM model_receipts ORDER BY rowid').fetchall() == paid_before
        for table in ('flow_v2_approvals', 'flow_v2_starts', 'chain_compute_links'):
            assert db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0] == 0
