"""One real native Provider repair call reuses its own full P0 proof."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.research_lab import dialogue, team_dispatch as team, team_primary_repair as primary
from app.research_lab import team_rejection as rejection, method_harness_transport as protocol
from app.research_lab import team_workspace as ws, team_research_rounds as research
from app.research_lab import specialist_rounds, team_dispatch_summary as summary
from app.research_lab import library_metadata
from app.research_lab.planning import canonical, seal
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import initial_owner, env, accept
from test_team_dispatch import sample_reply


@pytest.fixture
def native_repair(initial_owner, request):
    s = initial_owner
    config = getattr(request, 'param', {})
    assignments = [dict(task_ref='method', role='method',
        goal='Design a candidate from the authorized context.', completion_criteria='Explain evidence and limits.',
        refs=[] if config.get('public') or config.get('lookup') else ['dataset'], depends_on=['parent'] if config.get('public') else [],
        method_delivery='candidate')]
    if config.get('public'):
        assignments.insert(0, dict(task_ref='parent', role='data', goal='Review metadata.',
            completion_criteria='Explain evidence and limits.', refs=['dataset']))
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Review a candidate method.',
        minimum_delivery='Method evidence and limits.', assignments=assignments)))
    if config.get('public'):
        with closing(sqlite3.connect(s['path'])) as db, db:
            research.publish(db, s['version'], s['project'], team.require_primary_publication(db, s['version'])['binding'])
            parent = next(t for t in team.status(db, s['version'])['tasks'].values() if t['task_ref'] == 'parent')
            parent_request = team.dispatch(db, s['version'], parent['task_id'])
        reply = sample_reply('data', 'dataset')
        s['outputs'].append(reply)
        assert s['provider'].role('data', parent_request) == reply
        with closing(sqlite3.connect(s['path'])) as db, db:
            rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'data', parent_request, reply)
        s.update(parent_task=parent, parent_request=parent_request)
    with closing(sqlite3.connect(s['path'])) as db, db:
        task = next(t for t in team.status(db, s['version'])['tasks'].values() if t['task_ref'] == 'method')
        packet = team.dispatch(db, s['version'], task['task_id'])
        sent = team._sent(team._history(db, s['version']), task['task_id'])
    ref = next(ref for ref in sent['task']['materials'] if ref.startswith('submission:')) if config.get('public') else 'dataset'
    # Isolated platform checkpoint state, matching the normal _run_method_sdk
    # initialization. No graph/SDK runtime is started; all Provider guards run.
    path = rounds._method_sdk_path(s['root'], s['project'], s['version'], packet)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE method_stage (tool_start INTEGER NOT NULL)')
        db.execute('INSERT INTO method_stage VALUES (0)')
    schemas = [dict(name='read_file', parameters=dict(type='object', properties={}))]
    transcript, step = [], 0
    if config.get('lookup'):
        schemas.append(dict(name='research_method_tool', parameters=dict(type='object', properties={})))
        intent = dict(op='material_lookup', ref='dataset')
        call = dict(content='', tool_calls=[dict(id='lookup', name='research_method_tool', args=dict(request=intent))])
        s['outputs'].append(call)
        assert s['provider'].method_harness_call(packet, 0, [], schemas,
            verify_workspace_result=lambda *args: None) == call
        result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
            s['chain'], 1, dict(tool_request=intent), turn=0)
        assert result['status'] == 'available'
        with closing(sqlite3.connect(s['path'])) as db:
            ref, = tools.consumed_sources(db, s['version'], task['task_id'], packet['binding'])
        transcript = [dict(role='assistant', **call), dict(role='tool', tool_call_id='lookup',
            name='research_method_tool', content=json.dumps(result))]
        step = 1
    bad = sample_reply('method', ref)
    del bad['decision_use']
    first = dict(content=json.dumps(bad), tool_calls=[])
    s['outputs'].append(first)
    assert s['provider'].method_harness_call(packet, step, transcript, schemas,
        verify_workspace_result=lambda *args: None) == first
    producer = transport.confirm_method_harness_completion(s['root'], s['project'], s['version'],
        s['chain'], packet, step, bad)
    assert producer['slot'] == 'method_harness'
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'method', packet, bad, producer=producer)
        assert team.status(db, s['version'])['tasks'][task['task_id']]['state'] == 'failed'
        base = primary.base(db, s['version'], task['task_id'], project=s['project'])
        claim = rejection.prepare(db, s['version'], 'primary', base['origin_ticket'], base_request=base, project=s['project'])
    s.update(method_packet=packet, method_claim=claim, method_schemas=schemas,
             method_transcript=transcript + [dict(role='assistant', **first)], method_step=step+1,
             method_ref=ref, method_task=task, method_stage_path=path)
    return s


@pytest.mark.parametrize('native_repair', [{}, {'lookup': True}, {'public': True}], indirect=True,
                         ids=['ordinary', 'lookup', 'public'])
def test_native_repair_call_has_one_full_projection_and_two_fresh_checks(native_repair, monkeypatch):
    s = native_repair
    actual = s['provider']._projected
    projections = []
    fresh, replayed = [], []
    inside_projection, full_inside_projection = [], []
    lookup_replayed, lookup_fresh = [], []
    actual_state = transport._require_current_role_repair_state
    actual_full = transport._role_repair_projection
    actual_lookup, actual_lookup_current = tools._prove_material_lookup, tools._require_current_material_lookup

    def lookup(*args, **kwargs):
        if projections:
            lookup_replayed.append(1)
        return actual_lookup(*args, **kwargs)

    def lookup_current(*args, **kwargs):
        if projections:
            lookup_fresh.append(1)
        return actual_lookup_current(*args, **kwargs)

    def state(*args, **kwargs):
        if projections:
            fresh.append(1)
        return actual_state(*args, **kwargs)

    def full(*args, **kwargs):
        if inside_projection:
            full_inside_projection.append(1)
        if projections:
            replayed.append(1)
        return actual_full(*args, **kwargs)

    def projected(*args, **kwargs):
        inside_projection.append(1)
        try:
            value = actual(*args, **kwargs)
        finally:
            inside_projection.pop()
        projections.append(value)
        return value

    monkeypatch.setattr(s['provider'], '_projected', projected)
    monkeypatch.setattr(transport, '_require_current_role_repair_state', state)
    monkeypatch.setattr(transport, '_role_repair_projection', full)
    monkeypatch.setattr(tools, '_prove_material_lookup', lookup)
    monkeypatch.setattr(tools, '_require_current_material_lookup', lookup_current)
    raw = dict(content=json.dumps(sample_reply('method', s['method_ref'])), tool_calls=[])
    s['outputs'].append(raw)
    before = list(s['calls'])
    assert s['provider'].method_harness_call(s['method_packet'], s['method_step'], s['method_transcript'], s['method_schemas'],
        verify_workspace_result=lambda *args: None, repair_claim=s['method_claim']) == raw
    assert s['calls'] == before + ['method_harness']
    assert len(projections) == 1
    assert len(full_inside_projection) == 1
    assert len(fresh) == 2 and replayed == []
    assert lookup_replayed == []
    assert len(lookup_fresh) == (2 if s['method_ref'].startswith('tool:') else 0)
    with closing(sqlite3.connect(s['path'])) as db:
        issued = protocol.require_request(db, s['project'], s['version'], s['chain'], s['method_packet'], s['method_step'])
    with dialogue.connection(s['root']) as db:
        saved, = db.execute('SELECT input_document FROM model_receipts WHERE request_key=?', (issued['ticket'],)).fetchall()
    assert json.loads(saved[0]) == issued['native_payload']
    calls = list(s['calls'])
    assert s['provider']._call('method_harness', dict(packet=s['method_packet'], step=s['method_step']),
                               claim=issued['ticket']) == raw
    assert len(projections) == 2 and s['calls'] == calls


def ledger(s):
    with dialogue.connection(s['root']) as db:
        return tuple(tuple(tuple(row) for row in db.execute(sql)) for sql in (
            'SELECT grant_id,revoked FROM model_grants ORDER BY grant_id',
            'SELECT grant_id,request_key FROM model_receipts ORDER BY grant_id,request_key',
            'SELECT grant_id,request_key FROM chain_model_links ORDER BY grant_id,request_key'))


def change_source(s):
    with closing(sqlite3.connect(s['path'])) as db, db:
        notebook = ws.view(db, team.status(db, s['version'])['notebook'])
        value = json.loads(notebook['sources']['dataset'])
        value['engineering_revision'] = 'Actual isolated source correction after P0.'
        ws.correct_source(db, notebook['project'], parent=notebook['head'], ref='dataset',
            value=canonical(value), reason='Exercise the existing current-source gate.')


@pytest.mark.parametrize('change', ['source', 'journal_tail', 'claim_hold', 'carrier', 'payload'])
def test_native_fresh_gate_rejects_changes_before_invoke(native_repair, monkeypatch, change):
    s = native_repair
    before, sends = ledger(s), list(s['calls'])
    actual_projected, actual_authorize = s['provider']._projected, transport.ModelAccess.authorize
    held, invoked = [], []

    def projected(*args, **kwargs):
        result = actual_projected(*args, **kwargs)
        held.append(result)
        return result

    def authorize(*args, **kwargs):
        grant = actual_authorize(*args, **kwargs)
        if change == 'source':
            change_source(s)
        elif change == 'journal_tail':
            # Engineering journal injection, not a currently dispatchable tool.
            with closing(sqlite3.connect(s['path'])) as db, db:
                subject = ['role_local_tools', s['version'], 'method', s['method_packet']['binding']]
                tools._append(db, subject, specialist_rounds.history(db, subject), dict(op='request'))
        elif change == 'claim_hold':
            # Contract-state injection through receive; no paid concurrent author is claimed.
            packet = s['method_claim']
            with closing(sqlite3.connect(s['path'])) as db, db:
                rejection.receive(db, s['version'], 'primary', packet['evidence']['origin_ticket'],
                    binding=packet['binding'], raw=dict(hold=True, reason='Fixed state change.', reopen_when='Review.'),
                    producer=dict(slot='repair_method_sdk', ticket=rejection.ticket(s['project'], packet),
                                  wire_hash=seal(transport._Provider._messages(packet))), status='hold')
        elif change == 'carrier':
            held[0].repair.failure['private_mutation'] = True
        else:
            held[0].wire_projection['native_payload']['messages'][0]['content'] += '\nChanged after P0.'
        return grant

    def invoke(*args, **kwargs):
        invoked.append(1)
        raise AssertionError('Fresh validation must reject before invoke')

    monkeypatch.setattr(s['provider'], '_projected', projected)
    monkeypatch.setattr(transport.ModelAccess, 'authorize', authorize)
    monkeypatch.setattr(transport.ModelAccess, 'invoke', invoke)
    with pytest.raises(PlatformExecutionBlocked):
        s['provider'].method_harness_call(s['method_packet'], s['method_step'], s['method_transcript'],
            s['method_schemas'], verify_workspace_result=lambda *args: None, repair_claim=s['method_claim'])
    after = ledger(s)
    added = {row[0]: row[1] for row in after[0] if row[0] not in {item[0] for item in before[0]}}
    assert len(held) == 1 and invoked == [] and s['calls'] == sends
    assert len(added) == 1 and all(value == 1 for value in added.values())
    assert after[1:] == before[1:]


@pytest.mark.parametrize('native_repair', [{'lookup': True}], indirect=True)
def test_lookup_current_gate_rejects_changed_unattached_original(native_repair, monkeypatch):
    s = native_repair
    actual = transport.ModelAccess.authorize
    before, sends = ledger(s), list(s['calls'])
    seen = []
    current = tools._require_current_material_lookup

    def lookup(*args):
        seen.append(1)
        return current(*args)

    def authorize(*args, **kwargs):
        grant = actual(*args, **kwargs)
        change_source(s)
        return grant

    monkeypatch.setattr(tools, '_require_current_material_lookup', lookup)
    monkeypatch.setattr(transport.ModelAccess, 'authorize', authorize)
    with pytest.raises(PlatformExecutionBlocked) as blocked:
        s['provider'].method_harness_call(s['method_packet'], s['method_step'], s['method_transcript'],
            s['method_schemas'], verify_workspace_result=lambda *args: None, repair_claim=s['method_claim'])
    assert 'material lookup' in str(blocked.value.__cause__)
    after = ledger(s)
    assert seen and after[1:] == before[1:] and s['calls'] == sends


def test_native_before_send_rechecks_actual_source_after_reservation(native_repair, monkeypatch):
    s = native_repair
    actual = transport.model_channel.send_once
    before, sends = ledger(s), list(s['calls'])

    def sender(*args, **kwargs):
        change_source(s)
        return actual(*args, **kwargs)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].method_harness_call(s['method_packet'], s['method_step'], s['method_transcript'],
            s['method_schemas'], verify_workspace_result=lambda *args: None, repair_claim=s['method_claim'])
    after = ledger(s)
    assert len(after[1]) == len(before[1]) + 1 and len(after[2]) == len(before[2]) + 1
    assert s['calls'] == sends
    new_ticket = next(row[1] for row in after[1] if row not in before[1])
    with dialogue.connection(s['root']) as db:
        result, = db.execute('SELECT result FROM model_receipts WHERE request_key=?', (new_ticket,)).fetchone()
    assert json.loads(result)['transport_phase'] == 'local_pre_send_rejected'


@pytest.mark.parametrize('native_repair', [{'public': True}], indirect=True)
def test_native_fresh_gate_rejects_real_reopened_public_parent(native_repair, monkeypatch):
    s = native_repair
    actual = transport.ModelAccess.authorize
    before, sends = ledger(s), list(s['calls'])

    def authorize(*args, **kwargs):
        grant = actual(*args, **kwargs)
        change_source(s)
        with closing(sqlite3.connect(s['path'])) as db, db:
            state = team.status(db, s['version'])
            result = team.feedback(db, s['version'], s['parent_task']['task_id'], expected_head=state['head'],
                binding=s['parent_request']['binding'], issue='new-source', kind='progress', evidence_ref='dataset',
                note='Recheck after the registered metadata correction.')
            assert result['action'] == 'continue'
            assert team.status(db, s['version'])['tasks'][s['method_task']['task_id']]['state'] == 'failed'
        return grant

    monkeypatch.setattr(transport.ModelAccess, 'authorize', authorize)
    with pytest.raises(PlatformExecutionBlocked) as blocked:
        s['provider'].method_harness_call(s['method_packet'], s['method_step'], s['method_transcript'],
            s['method_schemas'], verify_workspace_result=lambda *args: None, repair_claim=s['method_claim'])
    assert 'role repair dependency is no longer ready' in str(blocked.value.__cause__)
    after = ledger(s)
    assert after[1:] == before[1:] and s['calls'] == sends
    added = {row[0]: row[1] for row in after[0] if row[0] not in {item[0] for item in before[0]}}
    assert len(added) == 1 and all(value == 1 for value in added.values())


def test_current_tool_metadata_still_verifies_at_scope_exit(tmp_path, monkeypatch):
    path = tmp_path / 'metadata-boundary.sqlite'
    with sqlite3.connect(path) as db:
        specialist_rounds.initialize(db)
    checked = []
    monkeypatch.setattr(library_metadata, '_source_root', lambda: tmp_path)

    def reject(result):
        checked.append(result)
        raise ValueError('Fixed metadata current verification failure')

    monkeypatch.setattr(library_metadata, 'verify', reject)
    result = dict(operation='library_metadata', status='available')
    with specialist_rounds.read_snapshot(path) as db:
        with pytest.raises(ValueError, match='metadata current verification failure'):
            with summary.proof_scope(db) as scope:
                transport._require_current_tool_result(db, tmp_path, 'project', 'version', 'chain', result)
                assert scope['metadata_results'] and checked == []
                assert db._metadata_proof_dependencies
    assert checked == [result] and summary._summary_proof_call.get() is None


def test_no_tool_preparation_proves_same_claim_once_in_one_snapshot(native_repair, monkeypatch):
    s = native_repair
    actual = transport._role_repair_projection
    calls = []
    original_initial = transport._original_method_task_messages
    initial_snapshots = []

    class Prepared(Exception):
        pass

    def proof(db, root, project, version, chain, role, packet, ticket, **kwargs):
        calls.append((db, packet['evidence']['task_id'], packet['evidence']['request_binding'],
                      packet['binding'], kwargs['for_send']))
        return actual(db, root, project, version, chain, role, packet, ticket, **kwargs)

    def stop_before_call(*args, **kwargs):
        raise Prepared

    def initial(db, *args):
        initial_snapshots.append(db)
        return original_initial(db, *args)

    monkeypatch.setattr(transport, '_role_repair_projection', proof)
    monkeypatch.setattr(s['provider'], '_call', stop_before_call)
    monkeypatch.setattr(transport, '_original_method_task_messages', initial)
    with pytest.raises(Prepared):
        s['provider'].method_harness_call(s['method_packet'], s['method_step'], s['method_transcript'],
            s['method_schemas'], verify_workspace_result=lambda *args: None, repair_claim=s['method_claim'])
    current = [call for call in calls if call[3] == s['method_claim']['binding'] and call[4]]
    assert len(current) == 1
    assert initial_snapshots == [current[0][0]]
    with closing(sqlite3.connect(s['path'])) as db:
        issued = protocol.require_request(db, s['project'], s['version'], s['chain'], s['method_packet'], s['method_step'])
    assert issued['context']['repair'] == protocol.repair_context(s['project'], s['method_claim'])


def test_no_tool_change_after_preparation_full_is_rejected_by_call_p0(native_repair, monkeypatch):
    s = native_repair
    actual = transport._original_method_task_messages
    changed = []
    before, sends = ledger(s), list(s['calls'])

    def initial(*args):
        value = actual(*args)
        if not changed:
            change_source(s)
            changed.append(1)
        return value

    monkeypatch.setattr(transport, '_original_method_task_messages', initial)
    for expected in (PlatformExecutionBlocked, ValueError):
        with pytest.raises(expected):
            s['provider'].method_harness_call(s['method_packet'], s['method_step'], s['method_transcript'],
                s['method_schemas'], verify_workspace_result=lambda *args: None, repair_claim=s['method_claim'])
    assert ledger(s) == before and s['calls'] == sends
    with closing(sqlite3.connect(s['path'])) as db:
        rows = [row for row in protocol.history(db, s['project'], s['version'], s['chain'], s['method_packet'])
                if row['event']['op'] == 'request' and row['event']['step'] == s['method_step']]
    assert len(rows) == 1 and rows[0]['event']['request']['context']['repair']['claim_binding'] == s['method_claim']['binding']
