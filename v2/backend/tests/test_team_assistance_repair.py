"""Helper repair keeps receipt history and wakes only a genuinely new peer message."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_assistance_repair as repair, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_rejection as rejection, team_workspace as workspace
from app.research_lab.planning import seal
from test_team_dispatch import assignment, sample_reply


def setup(db):
    dispatch.start(db, 'v', question='核对目录边界。', materials={'catalog': 'A synthetic catalogue.'},
        first_reply=dict(initial_answer='先核资料。', minimum_delivery='保留依据和缺口。', assignments=[assignment('data')]))
    parent = dispatch.dispatch(db, 'v', 'data')
    request = peer.submit_task(db, 'v', parent['binding'], dict(role='observer', question='目录能否证明覆盖？',
        decision_use='决定覆盖限制。', refs=['catalog'], continuation=None))
    sent = dispatch.dispatch(db, 'v', request['task_id'])
    bad = dict(status='supported', finding='LOCAL_REJECTED_HELPER_2839', refs=['LOCAL_BAD_REF'])
    with pytest.raises(ValueError):
        dispatch.collect(db, 'v', request['task_id'], binding=sent['binding'], reply=bad)
    dispatch.collect(db, 'v', request['task_id'], binding=sent['binding'], error='Peer final rejected', rejected_reply=bad)
    base = repair.base(db, 'v', request['task_id'], project='fixture')
    rejection.record(db, 'v', 'assistance', base['origin_ticket'], raw=bad,
        errors=rejection.safe_assistance_errors(base, bad, ValueError('references outside scope')),
        producer=base['origin_producer'], origin=base)
    packet = rejection.prepare(db, 'v', 'assistance', base['origin_ticket'], base_request=base, project='fixture')
    producer = dict(slot='repair_observer', ticket=rejection.ticket('fixture', packet), wire_hash=seal(packet))
    return request, sent, bad, base, packet, producer


GOOD = dict(status='unknown', finding='Coverage remains unknown', refs=['catalog'])


def task_assignment(packet):
    return json.loads(json.loads(json.loads(packet['messages'][1]['content'])['minimum_delivery'])['assignment'])


def test_parent_inflight_snapshot_stays_frozen_then_next_step_polls_both_messages(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        request, sent, bad, base, packet, producer = setup(db)
        request_id, helper = request['request_id'], request['task_id']
        original = peer.view(db, 'v', request_id)
        failure_id = original['failure']['message_id']
        assert base['repair_of_failure'] == failure_id and original['answer'] is None
        before = dispatch.dispatch(db, 'v', 'data')
        frozen = deepcopy(before)
        old_assignment = task_assignment(before)
        assert len(old_assignment['peer_messages'][request_id]) == 1
        state = repair.receive(db, 'v', helper, packet=packet, raw=GOOD, producer=producer)
        parent = state['tasks']['data']
        assert parent['state'] == 'dispatched' and parent['binding'] == before['binding']
        assert dispatch._sent(dispatch._history(db, 'v'), 'data')['request'] == frozen
        message = peer.view(db, 'v', request_id)
        assert message['failure'] == original['failure'] and message['answer']['reply'] == GOOD
        assert [item['op'] for item in message['messages']] == ['failure', 'repair_answer']
        assert message['answer']['repair_of_failure'] == failure_id
        assert message['answer']['message_id'] != failure_id
        assert len(parent['peer_messages'][request_id]) == 2
        assert parent['peer_replies'][request_id]['message_id'] == message['answer']['message_id']
        progress = dict(summary='独立核查完成', evidence_refs=['catalog'], unresolved='接回新的协助消息',
            next_action='continue', approach='对照目录说明', decision_use='核交付边界', wait_for=None)
        dispatch.checkpoint(db, 'v', 'data', binding=before['binding'], progress=progress)
        next_packet = dispatch.dispatch(db, 'v', 'data')
        current = task_assignment(next_packet)
        assert len(current['peer_messages'][request_id]) == 2
        ref = current['peer_replies'][request_id]['ref']
        assert ref == 'peer:' + request_id
        raw = sample_reply('data')
        raw['limits'][0].update(refs=[ref], text=GOOD['finding'])
        dispatch.collect(db, 'v', 'data', binding=next_packet['binding'], reply=raw)
        evidence = summary.preview(db, 'v')
        auxiliary, = evidence['peer_assistance']
        assert auxiliary['repair_binding'] == packet['binding'] and auxiliary['producer'] == producer
        assert auxiliary['messages'][0]['message_id'] == failure_id
        assert repair.require_base(db, 'v', base, current=False) == base
        head = dispatch.status(db, 'v')['head']
        assert repair.receive(db, 'v', helper, packet=packet, raw=GOOD, producer=producer)['head'] == head


def test_waiting_after_consumed_failure_wakes_once_for_new_message_id(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        request, _, _, base, packet, producer = setup(db)
        parent = dispatch.dispatch(db, 'v', 'data')
        progress = dict(summary='已收到失败诊断', evidence_refs=['catalog'], unresolved='等待同事补正',
            next_action='wait', approach='等待这份协助的实际新消息', decision_use='决定覆盖限制',
            wait_for=dict(kind='peer', request_id=request['request_id']))
        state = dispatch.checkpoint(db, 'v', 'data', binding=parent['binding'], progress=progress)
        assert state['tasks']['data']['wait_basis']['reply_binding'] == base['repair_of_failure']
        assert not dispatch.wake_ready(db, 'v')
        repair.receive(db, 'v', request['task_id'], packet=packet, raw=GOOD, producer=producer)
        assert dispatch.wake_ready(db, 'v')
        state = dispatch.status(db, 'v')
        answer = peer.view(db, 'v', request['request_id'])['answer']
        assert state['tasks']['data']['wake_receipt']['peer_reply_binding'] == answer['message_id']
        assert not dispatch.wake_ready(db, 'v')


def test_returned_parent_keeps_original_work_and_marks_new_message_for_lead(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        request, _, _, _, packet, producer = setup(db)
        parent = dispatch.dispatch(db, 'v', 'data')
        dispatch.collect(db, 'v', 'data', binding=parent['binding'], reply=sample_reply('data'))
        old_work = dispatch.status(db, 'v')['tasks']['data']['work_id']
        state = repair.receive(db, 'v', request['task_id'], packet=packet, raw=GOOD, producer=producer)
        task = state['tasks']['data']
        assert task['state'] == 'returned' and task['work_id'] == old_work
        assert task['peer_review_pending'][request['request_id']] == task['peer_replies'][request['request_id']]['message_id']
        item, = summary.preview(db, 'v')['items']
        assert len(item['peer_messages_at_submission'][request['request_id']]) == 1
        assert len(item['peer_messages'][request['request_id']]) == 2
        assert item['peer_review_pending']


@pytest.mark.parametrize('outcome', ['hold', 'no_progress', 'malformed_hold'])
def test_helper_wait_results_preserve_original_failure_without_source(tmp_path, outcome):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        request, _, bad, base, packet, producer = setup(db)
        raw = (dict(hold=True, reason='Need material', reopen_when='New approved material arrives') if outcome == 'hold'
               else dict(hold=True, reason='Missing reopening condition') if outcome == 'malformed_hold' else deepcopy(bad))
        state = repair.receive(db, 'v', request['task_id'], packet=packet, raw=raw, producer=producer)
        assert state['tasks'][request['task_id']]['state'] == 'failed'
        messages = peer.view(db, 'v', request['request_id'])['messages']
        assert len(messages) == 1 and messages[0]['message_id'] == base['repair_of_failure']
        assert 'peer:' + request['request_id'] not in workspace.view(db, state['notebook'])['sources']
        family = rejection.replay(db, 'v', 'assistance', base['origin_ticket'])
        assert family['status'] == ('rejected' if outcome == 'malformed_hold' else outcome)


def test_helper_work_family_and_repair_message_rollback_together(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        request, _, _, base, packet, producer = setup(db)
        append = dispatch._append

        def interrupt(db, version, rows, event):
            if event['op'] == 'peer_repair_reply':
                raise RuntimeError('Fixed failure before repaired peer message dispatch')
            return append(db, version, rows, event)

        monkeypatch.setattr(dispatch, '_append', interrupt)
        with pytest.raises(RuntimeError):
            repair.receive(db, 'v', request['task_id'], packet=packet, raw=GOOD, producer=producer)
        state = dispatch.status(db, 'v')
        assert state['tasks'][request['task_id']]['state'] == 'failed'
        assert rejection.replay(db, 'v', 'assistance', base['origin_ticket'])['status'] == 'claimed'
        assert len(peer.view(db, 'v', request['request_id'])['messages']) == 1
        notebook = workspace.view(db, state['notebook'])
        assert not notebook['work'] and 'peer:' + request['request_id'] not in notebook['sources']


def test_new_message_before_wait_checkpoint_uses_the_parent_frozen_seen_id(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        request, _, _, base, packet, producer = setup(db)
        parent = dispatch.dispatch(db, 'v', 'data')
        repair.receive(db, 'v', request['task_id'], packet=packet, raw=GOOD, producer=producer)
        # The new reply arrived while this model ticket was in flight. Its wait
        # can only claim to have seen the old failure frozen in its original input.
        progress = dict(summary='保留此前失败诊断', evidence_refs=['catalog'], unresolved='接回同事新消息',
            next_action='wait', approach='按具体协助消息接回', decision_use='核覆盖限制',
            wait_for=dict(kind='peer', request_id=request['request_id']))
        state = dispatch.checkpoint(db, 'v', 'data', binding=parent['binding'], progress=progress)
        assert state['tasks']['data']['wait_basis']['reply_binding'] == base['repair_of_failure']
        assert dispatch.wake_ready(db, 'v') and not dispatch.wake_ready(db, 'v')
        state = dispatch.status(db, 'v')
        assert state['tasks']['data']['wake_receipt']['peer_reply_binding'] == peer.view(db, 'v', request['request_id'])['answer']['message_id']
