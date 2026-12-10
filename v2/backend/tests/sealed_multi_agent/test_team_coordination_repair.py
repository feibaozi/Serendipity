"""Coordination repair reuses the original decision application guards atomically."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_coordination as coordination, team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary, team_rejection as rejection
from app.research_lab.planning import seal
from test_team_coordination import setup, open_case, decide


def rejected(db, *, wide=False):
    ids, first = setup(db, wide=wide)
    target = dispatch.dispatch(db, 'v', ids['b'])
    case, original = open_case(db, ids, first)
    raw = decide(dependencies=[dict(task_id='LOCAL_BAD_TASK_9382', depends_on=[])])
    coordination.receive(db, 'v', case['case_id'], binding=original['binding'], raw=raw)
    return ids, target, case['case_id'], original, raw


def claim(db, case_id, original, raw):
    base = coordination.repair_base(db, 'v', case_id)
    rejection.record(db, 'v', 'coordination', original['binding'], raw=raw,
        errors=rejection.safe_coordination_errors(base, raw, ValueError('fixture rejection')),
        producer=dict(slot='coordination', ticket='1' * 64, wire_hash='2' * 64))
    packet = rejection.prepare(db, 'v', 'coordination', original['binding'], base_request=base, project='fixture')
    producer = dict(slot='repair_coordination', ticket=rejection.ticket('fixture', packet), wire_hash=seal(packet))
    return packet, producer


def test_repaired_coordination_keeps_original_and_uses_current_real_work(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, target, case_id, original, bad = rejected(db)
        independent = dispatch.dispatch(db, 'v', ids['c'])
        before = dispatch.status(db, 'v')['head']
        base = coordination.repair_base(db, 'v', case_id)
        assert base['original_claim_binding'] == original['binding']
        assert dispatch.status(db, 'v')['head'] == before
        dispatch.collect(db, 'v', ids['c'], binding=independent['binding'],
            reply=dict(observed='Independent scope checked', refs=['catalog'], limits=[]))
        assert coordination.repair_base(db, 'v', case_id) == base
        packet, producer = claim(db, case_id, original, bad)
        good = decide(dependencies=[dict(task_id=ids['a'], depends_on=[ids['b']])])
        state = coordination.receive_repair(db, 'v', case_id, packet=packet, raw=good, producer=producer)
        assert state['tasks'][ids['a']]['depends_on'] == [ids['b']]
        assert state['tasks'][ids['b']]['state'] == 'dispatched'
        record = coordination.replay(db, 'v', case_id)
        assert record['claim'] == original and record['raw'] == bad
        assert record['effective_raw'] == record['decision'] == good
        assert record['effective_producer'] == producer and record['repair_binding'] == packet['binding']
        head = state['head']
        assert coordination.receive_repair(db, 'v', case_id, packet=packet, raw=good, producer=producer)['head'] == head
        with pytest.raises(ValueError):
            coordination.receive_repair(db, 'v', case_id, packet=packet, raw=dict(good, reason='Other reply'), producer=producer)
        dispatch.collect(db, 'v', ids['b'], binding=target['binding'],
            reply=dict(observed='Target actual stage evidence', refs=['catalog'], limits=[]))
        resumed = dispatch.dispatch(db, 'v', ids['a'])
        assignment = json.loads(json.loads(json.loads(resumed['messages'][1]['content'])['minimum_delivery'])['assignment'])
        assert assignment['pending_team_replies'][ids['b']]['work_id']
        assert assignment['coordination_decisions'][0]['repair_binding'] == packet['binding']
        dispatch.collect(db, 'v', ids['a'], binding=resumed['binding'],
            reply=dict(observed='Owner used target stage', refs=['catalog'], limits=[]))
        effective, = summary.preview(db, 'v')['coordination_decisions']
        assert effective['repair_binding'] == packet['binding'] and effective['decision'] == good


@pytest.mark.parametrize('outcome', ['hold', 'no_progress', 'malformed_hold'])
def test_repair_wait_or_reject_keeps_requester_and_original(tmp_path, outcome):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, target, case_id, original, bad = rejected(db)
        packet, producer = claim(db, case_id, original, bad)
        raw = (dict(hold=True, reason='Need more approved evidence', reopen_when='New scope arrives')
               if outcome == 'hold' else dict(hold=True, reason='Missing reopen condition')
               if outcome == 'malformed_hold' else dict(bad, reason='Same bad identity, new wording'))
        state = coordination.receive_repair(db, 'v', case_id, packet=packet, raw=raw, producer=producer)
        assert state['tasks'][ids['a']]['state'] == 'awaiting_coordination'
        record = coordination.replay(db, 'v', case_id)
        assert record['raw'] == bad and record['repair_binding'] is None and record['decision'] is None
        family = rejection.replay(db, 'v', 'coordination', original['binding'])
        assert family['status'] == ('rejected' if outcome == 'malformed_hold' else outcome)
        if outcome == 'malformed_hold':
            assert dict(path=['reopen_when'], rule='schema_validation') in family['rejections'][-1]['errors']['issues']


@pytest.mark.parametrize('fault', ['inflight_edit', 'cycle', 'foreign_scope', 'wrong_case', 'changed_source'])
def test_repair_keeps_original_application_guards(tmp_path, fault):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, target, case_id, original, bad = rejected(db, wide=fault == 'foreign_scope')
        packet, producer = claim(db, case_id, original, bad)
        raw = decide(dependencies=[dict(task_id=ids['a'], depends_on=[ids['b']])])
        if fault == 'inflight_edit':
            raw['dependencies'].append(dict(task_id=ids['b'], depends_on=[]))
        elif fault == 'cycle':
            raw['dependencies'] = [dict(task_id=ids['a'], depends_on=[ids['a']])]
        elif fault == 'wrong_case':
            packet = deepcopy(packet)
            packet['evidence']['case_id'] = 'wrong-case'
        elif fault == 'changed_source':
            from app.research_lab import team_workspace as workspace
            notebook = workspace.view(db, dispatch.status(db, 'v')['notebook'])
            workspace.correct_source(db, notebook['project'], parent=notebook['head'], ref='catalog',
                value='Changed reviewed material', reason='Engineering source guard fixture')
        if fault == 'wrong_case':
            with pytest.raises(ValueError):
                coordination.receive_repair(db, 'v', case_id, packet=packet, raw=raw, producer=producer)
        else:
            state = coordination.receive_repair(db, 'v', case_id, packet=packet, raw=raw, producer=producer)
            assert state['tasks'][ids['a']]['depends_on'] == []
            assert state['tasks'][ids['b']]['state'] == 'dispatched'
            assert coordination.replay(db, 'v', case_id)['repair_binding'] is None


def test_application_and_accepted_result_roll_back_together(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, _, case_id, original, bad = rejected(db)
        packet, producer = claim(db, case_id, original, bad)
        good = decide(dependencies=[dict(task_id=ids['a'], depends_on=[ids['b']])])
        real_append = dispatch._append

        def fail_apply(db, version, rows, event):
            if event['op'] == 'coordination_repair_decision':
                raise RuntimeError('Fixed local failure at application journal append')
            return real_append(db, version, rows, event)

        monkeypatch.setattr(dispatch, '_append', fail_apply)
        with pytest.raises(RuntimeError):
            coordination.receive_repair(db, 'v', case_id, packet=packet, raw=good, producer=producer)
        assert rejection.replay(db, 'v', 'coordination', original['binding'])['status'] == 'claimed'
        assert coordination.replay(db, 'v', case_id)['repair_binding'] is None
        assert dispatch.status(db, 'v')['tasks'][ids['a']]['depends_on'] == []


def test_returned_dependency_is_usable_without_editing_or_resending_it(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, target, case_id, original, bad = rejected(db)
        packet, producer = claim(db, case_id, original, bad)
        dispatch.collect(db, 'v', ids['b'], binding=target['binding'],
            reply=dict(observed='Actual target evidence arrived after claim', refs=['catalog'], limits=[]))
        work_id = dispatch.status(db, 'v')['tasks'][ids['b']]['work_id']
        state = coordination.receive_repair(db, 'v', case_id, packet=packet,
            raw=decide(dependencies=[dict(task_id=ids['a'], depends_on=[ids['b']])]), producer=producer)
        assert state['tasks'][ids['b']]['state'] == 'returned' and state['tasks'][ids['b']]['work_id'] == work_id
        assert coordination.replay(db, 'v', case_id)['repair_binding'] == packet['binding']
        resumed = dispatch.dispatch(db, 'v', ids['a'])
        assignment = json.loads(json.loads(json.loads(resumed['messages'][1]['content'])['minimum_delivery'])['assignment'])
        assert assignment['pending_team_replies'][ids['b']]['work_id'] == work_id


def test_late_repair_does_not_revive_requester_stopped_by_another_case(tmp_path):
    from test_team_coordination import ask

    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, target, case_id, original, bad = rejected(db)
        packet, producer = claim(db, case_id, original, bad)
        second = coordination.submit(db, 'v', ids['b'], binding=target['binding'], request=ask(ids, related=('a',)))
        second_claim = coordination.prepare(db, 'v', second['case_id'])
        coordination.receive(db, 'v', second['case_id'], binding=second_claim['binding'],
            raw=decide('stop_affected', stopped=[ids['a']]))
        state = coordination.receive_repair(db, 'v', case_id, packet=packet,
            raw=decide(dependencies=[dict(task_id=ids['a'], depends_on=[ids['b']])]), producer=producer)
        assert state['tasks'][ids['a']]['state'] == 'stopped'
        assert coordination.replay(db, 'v', case_id)['repair_binding'] is None
        assert rejection.replay(db, 'v', 'coordination', original['binding'])['status'] == 'rejected'
        record = coordination.replay(db, 'v', case_id)
        assert record['superseded'] and record['superseded_reason'] == 'requester_no_longer_waiting_for_case'
        for task_id in (ids['b'], ids['c']):
            ready = dispatch.dispatch(db, 'v', task_id)
            dispatch.collect(db, 'v', task_id, binding=ready['binding'],
                reply=dict(observed='Remaining independent scope checked', refs=['catalog'], limits=[]))
        packet = summary.preview(db, 'v')
        superseded, = packet['coordination_superseded']
        assert superseded['case_id'] == case_id and superseded['claim_binding'] == original['binding']
        assert case_id not in {item['case_id'] for item in packet['coordination_decisions']}
        assert bad['reason'] not in json.dumps(superseded)
        from test_team_dispatch_summary import answer
        result = summary.submit(db, 'v', binding=packet['binding'], reply=answer(packet, 'wait_material'))
        assert result['state'] == 'summarized'


def test_superseded_original_claim_has_explicit_frozen_read_path(tmp_path):
    from test_team_coordination import ask

    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, first = setup(db)
        case, original = open_case(db, ids, first)
        target = dispatch.dispatch(db, 'v', ids['b'])
        second = coordination.submit(db, 'v', ids['b'], binding=target['binding'], request=ask(ids, related=('a',)))
        second_claim = coordination.prepare(db, 'v', second['case_id'])
        coordination.receive(db, 'v', second['case_id'], binding=second_claim['binding'],
            raw=decide('stop_affected', stopped=[ids['a']]))
        with pytest.raises(ValueError, match='no longer waiting'):
            coordination.require_current_claim(db, 'v', original)
        assert coordination.require_current_claim(db, 'v', original, current=False) == original
        raw = decide(dependencies=[dict(task_id=ids['a'], depends_on=[ids['b']])])
        state = coordination.receive(db, 'v', case['case_id'], binding=original['binding'], raw=raw)
        record = coordination.replay(db, 'v', case['case_id'])
        assert record['superseded'] and record['status'] == 'rejected' and record['raw'] == raw
        assert state['tasks'][ids['a']]['state'] == 'stopped'
