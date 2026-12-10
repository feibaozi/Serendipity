"""First specialist claims consume the applied task and task-local evidence."""
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_workspace as workspace
from app.research_lab import team_work_assignment as assignment, team_owner_work as owner
from app.research_lab.planning import seal
from team_primary_fixture import current_primary, prepare_lead
from test_team_dispatch import inputs, DATA
from test_library_metadata_tools import initial_owner, env, lead_start


def modern_primary(db, *, with_display=False):
    values = inputs()
    values['materials']['team_capabilities'] = json.dumps(dict(dispatch_policy='research_continuation_v1',
        role_design=True, authorized_to_execute=False))
    selected = values['decision']['assignments'][1:] if with_display else values['decision']['assignments'][1:2]
    values['decision']['assignments'] = [dict(task, method_delivery=None) for task in selected]
    claim = prepare_lead(db, 'current', question=values['question'], materials=values['materials'])
    result = owner.receive(db, 'current', claim['owner_work_id'], step_binding=claim['packet']['binding'],
        raw=dict(business_decision=values['decision']), producer=claim['producer'])
    assert result['state'] == 'completed'
    return dispatch.status(db, 'current')


def test_applied_material_scope_does_not_reprove_owner_scope(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        task_id, = modern_primary(db)['tasks']
        def forbidden(*args, **kwargs):
            raise AssertionError('first claim reproved the applied owner material scope')
        monkeypatch.setattr(dispatch, 'require_input_scope', forbidden)
        monkeypatch.setattr(assignment, '_selected_scope', forbidden)
        packet = dispatch.dispatch(db, 'current', task_id)
        sent = dispatch.dispatch_record(db, 'current', task_id, packet['binding'])
        assert set(sent['task']['materials']) == {'_question', 'catalog', 'team_capabilities'}


def test_applied_selected_material_change_still_blocks_first_claim():
    with sqlite3.connect(':memory:') as db:
        state = modern_primary(db)
        task_id, = state['tasks']
        book = workspace.view(db, state['notebook'])
        workspace.correct_source(db, state['notebook'], parent=book['head'], ref='catalog',
            value=book['sources']['catalog'] + ' changed', reason='Fixed selected material change.')
        with pytest.raises(ValueError, match='input scope changed'):
            dispatch.dispatch(db, 'current', task_id)
        assert task_id not in dispatch._current(db, 'current')['requests']


def test_dependency_evidence_reads_only_requested_tasks(monkeypatch):
    from app.api import research_team_tools as tools
    with sqlite3.connect(':memory:') as db:
        ids = current_primary(db, 'current', **inputs())['task_ids']
        dispatch.dispatch(db, 'current', ids['display'])
        state = dispatch.status(db, 'current')
        book = workspace.view(db, state['notebook'])
        def forbidden(*args, **kwargs):
            raise AssertionError('dependency lookup read unrelated dispatch or workspace history')
        monkeypatch.setattr(dispatch, '_history', forbidden)
        monkeypatch.setattr(workspace, 'history', forbidden)
        monkeypatch.setattr(tools, 'consumed_sources', forbidden)
        assert dispatch._dependency_peer_refs(db, 'current', state['tasks'][ids['data']], state, book) == set()


def test_pending_parent_review_blocks_first_claim():
    with sqlite3.connect(':memory:') as db:
        ids = current_primary(db, 'current', **inputs())['task_ids']
        parent = dispatch.dispatch(db, 'current', ids['data'])
        dispatch.collect(db, 'current', ids['data'], binding=parent['binding'], reply=DATA)
        current = dispatch._current(db, 'current')
        current['state']['tasks'][ids['data']]['review_pending'] = True
        db.execute('UPDATE dispatch_current SET document=?,digest=?', (json.dumps(current), seal(current)))
        with pytest.raises(ValueError, match='dependency is no longer ready'):
            dispatch.dispatch(db, 'current', ids['method'])
        assert ids['method'] not in dispatch._current(db, 'current')['requests']


def test_parent_old_work_cannot_forward_unassigned_materials():
    with sqlite3.connect(':memory:') as db:
        ids = current_primary(db, 'current', **inputs())['task_ids']
        parent = dispatch.dispatch(db, 'current', ids['data'])
        state = dispatch.collect(db, 'current', ids['data'], binding=parent['binding'], reply=DATA)
        book = workspace.view(db, state['notebook'])
        work = book['work'][state['tasks'][ids['data']]['work_id']]
        book['sources']['outside'] = 'Private material from another task.'
        book['source_versions']['outside'] = 'private-version'
        work['packet']['materials']['outside'] = book['sources']['outside']
        work['packet']['material_versions']['outside'] = book['source_versions']['outside']
        with pytest.raises(ValueError, match='outside assigned material scope'):
            dispatch._dependency_peer_refs(db, 'current', state['tasks'][ids['method']], state, book)


def assert_current_equals_replay(db, version='current'):
    rows = dispatch._history(db, version)
    document = dispatch._current(db, version)
    assert document['state'] == dispatch._state(rows)
    expected = {}
    for task_id in document['state']['tasks']:
        sent = dispatch._sent(rows, task_id)
        if sent is not None:
            expected[task_id] = sent['request']
    assert document['requests'] == expected


def test_first_claim_and_checkpoint_reclaim_use_the_shared_transition(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        task_id, = modern_primary(db)['tasks']
        for step in range(2):
            with monkeypatch.context() as scoped:
                def forbidden(*args, **kwargs):
                    raise AssertionError('normal reservation rebuilt the journal or old author decision')
                scoped.setattr(dispatch, '_history', forbidden)
                scoped.setattr(dispatch, '_state', forbidden)
                scoped.setattr(owner, 'require_known_result', forbidden)
                request = dispatch.dispatch(db, 'current', task_id)
            assert_current_equals_replay(db)
            if step == 0:
                dispatch.checkpoint(db, 'current', task_id, binding=request['binding'], progress=dict(
                    summary='Current source checked.', evidence_refs=['catalog'], unresolved='Need another check.',
                    next_action='continue'))


def test_failed_current_cas_rolls_back_the_new_dispatch_event():
    with sqlite3.connect(':memory:') as db:
        task_id, = modern_primary(db)['tasks']
        before = dispatch._current(db, 'current')
        length = len(dispatch._history(db, 'current'))
        db.execute('CREATE TRIGGER reject_current_cas BEFORE UPDATE ON dispatch_current BEGIN SELECT RAISE(IGNORE); END')
        db.commit()
        with pytest.raises(dispatch.CurrentDispatchRequired, match='changed during reservation'):
            dispatch.dispatch(db, 'current', task_id)
        assert dispatch._current(db, 'current') == before
        assert len(dispatch._history(db, 'current')) == length


class ReadCounter(sqlite3.Cursor):
    def execute(self, sql, parameters=()):
        self.count_read = self.connection.measuring and sql.lstrip().upper().startswith('SELECT')
        if self.count_read:
            self.connection.selects += 1
        return super().execute(sql, parameters)

    def fetchone(self):
        row = super().fetchone()
        if self.count_read and row is not None:
            self.connection.read_rows += 1
        return row

    def fetchall(self):
        rows = super().fetchall()
        if self.count_read:
            self.connection.read_rows += len(rows)
        return rows

    def __iter__(self):
        while (row := self.fetchone()) is not None:
            yield row


class CountedConnection(sqlite3.Connection):
    measuring = False
    selects = 0
    read_rows = 0

    def execute(self, sql, parameters=()):
        return self.cursor(factory=ReadCounter).execute(sql, parameters)


def test_first_claim_returned_read_volume_is_independent_of_other_task_history(tmp_path):
    measurements = []
    for unrelated_steps in (0, 8):
        with sqlite3.connect(':memory:', factory=CountedConnection) as db:
            jobs = modern_primary(db, with_display=True)['tasks']
            ids = {job['role']: task_id for task_id, job in jobs.items()}
            for step in range(unrelated_steps):
                request = dispatch.dispatch(db, 'current', ids['display'])
                dispatch.checkpoint(db, 'current', ids['display'], binding=request['binding'], progress=dict(
                    summary=f'Display check {step}.', evidence_refs=['catalog'], unresolved='Data pending.', next_action='continue'))
            db.measuring = True
            dispatch.dispatch(db, 'current', ids['data'])
            db.measuring = False
            measurements.append((db.selects, db.read_rows))
            assert_current_equals_replay(db)
    assert measurements[0] == measurements[1]
    (tmp_path / 'read-volume.json').write_text(json.dumps(dict(
        extra_unrelated_events=[0, 16], select_queries=[row[0] for row in measurements],
        returned_rows=[row[1] for row in measurements], scope='modern first independent data claim',
        physical_io_measured=False, real_sends=0)), encoding='utf8')


def test_latest_relevant_coordination_is_preserved_after_unrelated_work():
    from app.research_lab import team_coordination as coordination
    with sqlite3.connect(':memory:') as db:
        jobs = modern_primary(db, with_display=True)['tasks']
        ids = {job['role']: task_id for task_id, job in jobs.items()}
        request = dispatch.dispatch(db, 'current', ids['data'])
        case = coordination.submit(db, 'current', ids['data'], binding=request['binding'], request=dict(
            kind='priority', requirement='Put the independent presentation check first.', impact='Determine the queue order.',
            related_task_ids=[ids['display']], refs=['catalog']))
        claim = coordination.prepare(db, 'current', case['case_id'])
        raw = dict(action='set_order', reason='Check the presentation scope first.', dependencies=[],
                   task_order=[ids['display'], ids['data']], stopped_task_ids=[])
        coordination.receive(db, 'current', case['case_id'], binding=claim['binding'], raw=raw)
        first = dispatch.dispatch(db, 'current', ids['display'])
        dispatch.checkpoint(db, 'current', ids['display'], binding=first['binding'], progress=dict(
            summary='Presentation scope checked.', evidence_refs=['catalog'], unresolved='Need data.', next_action='continue'))
        packet = dispatch.dispatch(db, 'current', ids['data'])
        sent = dispatch.dispatch_record(db, 'current', ids['data'], packet['binding'])
        decision, = json.loads(sent['task']['assignment'])['coordination_decisions']
        assert decision['case_id'] == case['case_id'] and decision['reason'] == raw['reason']
        assert_current_equals_replay(db)


def test_first_dependent_claim_publishes_without_replaying_unrelated_history(tmp_path, monkeypatch):
    measurements = []
    for unrelated_steps in (0, 8):
        with sqlite3.connect(':memory:', factory=CountedConnection) as db:
            values = inputs()
            values['materials']['team_capabilities'] = json.dumps(dict(
                dispatch_policy='research_continuation_v1', role_design=True, authorized_to_execute=False))
            values['decision']['assignments'] = [dict(task, method_delivery='candidate' if task['role'] == 'method' else None)
                                                  for task in values['decision']['assignments']]
            claim = prepare_lead(db, 'current', question=values['question'], materials=values['materials'])
            owner.receive(db, 'current', claim['owner_work_id'], step_binding=claim['packet']['binding'],
                          raw=dict(business_decision=values['decision']), producer=claim['producer'])
            ids = {task['role']: task_id for task_id, task in dispatch.status(db, 'current')['tasks'].items()}
            parent = dispatch.dispatch(db, 'current', ids['data'])
            dispatch.collect(db, 'current', ids['data'], binding=parent['binding'], reply=DATA)
            for step in range(unrelated_steps):
                other = dispatch.dispatch(db, 'current', ids['display'])
                dispatch.checkpoint(db, 'current', ids['display'], binding=other['binding'], progress=dict(
                    summary=f'Independent display check {step}.', evidence_refs=['catalog'],
                    unresolved='Need another display check.', next_action='continue'))

            def forbidden(*args, **kwargs):
                raise AssertionError('dependent first claim replayed unrelated history')

            db.measuring = True
            with monkeypatch.context() as guarded:
                guarded.setattr(dispatch, '_history', forbidden)
                guarded.setattr(dispatch, '_state', forbidden)
                guarded.setattr(workspace, 'history', forbidden)
                packet = dispatch.dispatch(db, 'current', ids['method'])
            db.measuring = False
            measurements.append((db.selects, db.read_rows))
            sent = dispatch.dispatch_record(db, 'current', ids['method'], packet['binding'])
            assert any(ref.startswith('submission:') for ref in sent['task']['materials'])
            assert_current_equals_replay(db)
    assert measurements[0] == measurements[1]
    (tmp_path / 'dependent-read-volume.json').write_text(json.dumps(dict(
        extra_unrelated_events=[0, 16], select_queries=[row[0] for row in measurements],
        returned_rows=[row[1] for row in measurements], scope='modern first method claim with initial public parent',
        physical_io_measured=False, real_sends=0)), encoding='utf8')


def test_parent_data_execution_facts_come_from_its_exact_completion():
    with sqlite3.connect(':memory:') as db:
        ids = current_primary(db, 'current', **inputs())['task_ids']
        packet = dispatch.dispatch(db, 'current', ids['data'])
        dispatch.collect(db, 'current', ids['data'], binding=packet['binding'], reply=DATA)
        parent = dispatch.status(db, 'current')['tasks'][ids['data']]
        completion, = [row['event'] for row in dispatch._history(db, 'current')
                       if row['event'].get('work_id') == parent['work_id']]
        packet = dispatch.dispatch(db, 'current', ids['method'])
        sent = dispatch.dispatch_record(db, 'current', ids['method'], packet['binding'])
        forwarded = sent['method_packet']['inputs']['pending_data'][ids['data']]
        assert forwarded['data_tool_counts'] == completion['data_tool_counts']
        assert forwarded['data_batch_facts'] == completion['data_batch_facts']
        assert_current_equals_replay(db)


def test_current_reservation_still_reaches_fixed_supplier_and_normal_collection(initial_owner):
    from app.api import research_team_round as rounds
    from app.research_lab import team_research_rounds
    from test_team_role_receipt_boundaries import prepare_data
    from test_team_dispatch import sample_reply
    s = initial_owner
    task, packet = prepare_data(s)
    with sqlite3.connect(s['path']) as db:
        publication = dispatch.require_primary_publication(db, s['version'])
        team_research_rounds.publish(db, s['version'], s['project'], publication['binding'])
    reply = sample_reply('data', 'dataset')
    s['outputs'].append(reply)
    assert s['provider'].role('data', packet) == reply
    with sqlite3.connect(s['path']) as db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'data', packet, reply)
        assert dispatch.status(db, s['version'])['tasks'][task['task_id']]['state'] == 'returned'
        assert_current_equals_replay(db, s['version'])


def test_technical_redispatch_uses_original_scope_and_shared_transition(monkeypatch):
    from app.research_lab import engineering_transport_reconciliation as reconciliation
    from test_engineering_transport_reconciliation import setup
    with sqlite3.connect(':memory:') as db, sqlite3.connect(':memory:') as ledger:
        args, old, _ = setup(db, ledger)
        binding = reconciliation.reopen(db, ledger, 'p', **args)
        with pytest.raises(ValueError, match='changed reviewed wire'):
            dispatch.dispatch(db, 'p', args['task_id'])
        original = dispatch.prepare_skill_messages
        def new_wire(packet, skills):
            request = original(packet, skills)
            request['messages'][0]['content'] += '\nFixed reviewed protocol change.'
            request['manifest']['wire_hash'] = seal(request['messages'])
            request['binding'] = seal(request['manifest'])
            return request
        monkeypatch.setattr(dispatch, 'prepare_skill_messages', new_wire)
        request = dispatch.dispatch(db, 'p', args['task_id'])
        assert request['binding'] != old['binding'] and request['transport_reconciliation_binding'] == binding
        assert 'transport_reconciliation' not in dispatch.status(db, 'p')['tasks'][args['task_id']]
        assert_current_equals_replay(db, 'p')
