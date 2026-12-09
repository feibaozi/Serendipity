"""A stopped helper sends a business disposition, never a fabricated peer answer."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_dispatch as dispatch, team_consultation as peer
from app.research_lab import team_assistance_repair as repair, team_rejection as rejection
from app.research_lab import team_stalled_review as stalled, team_dispatch_summary as summary, team_workspace as workspace
from app.research_lab.planning import seal
from test_team_dispatch import sample_reply


def prepare(db, parent_state='waiting', wide=False):
    question = '银行与科技盘中联动：核对目录支持的范围，保留实际覆盖未知。'
    materials = dict(catalog='Approved synthetic catalogue.')
    if wide:
        materials['owner_only'] = 'OWNER_WIDE_APPROVED_TEXT_3859'
    first = compile_jobs(question, dict(initial_answer='先核目录。', minimum_delivery='目录口径及缺口。', assignments=[
        dict(task_ref='source', role='data', goal='核对目录与实际覆盖边界', completion_criteria='依据或明确未知。',
             refs=['catalog'], depends_on=[])]), review_version='v', allowed_refs=materials)
    parent_id = first['assignments'][0]['task_id']
    dispatch.start(db, 'v', question=question, materials=materials, first_reply=first)
    parent = dispatch.dispatch(db, 'v', parent_id)
    request = peer.submit_task(db, 'v', parent['binding'], dict(role='observer', question='目录声明能证明实际覆盖吗？',
        decision_use='决定是否保留覆盖未知。', refs=['catalog'], continuation=None))
    helper = dispatch.dispatch(db, 'v', request['task_id'])
    bad = dict(status='supported', finding='LOCAL_BAD_HELPER_TEXT', refs=['LOCAL_BAD_HELPER_REF'])
    dispatch.collect(db, 'v', request['task_id'], binding=helper['binding'], error='Known helper reference rejection', rejected_reply=bad)
    base = repair.base(db, 'v', helper['task_id'], project='fixture')
    rejection.record(db, 'v', 'assistance', base['origin_ticket'], raw=bad, origin=base,
        producer=base['origin_producer'], errors=rejection.safe_assistance_errors(base, bad, ValueError('refs')))
    claim = rejection.prepare(db, 'v', 'assistance', base['origin_ticket'], base_request=base, project='fixture')
    family = rejection.receive(db, 'v', 'assistance', base['origin_ticket'], binding=claim['binding'], raw=bad,
        producer=dict(slot='repair_observer', ticket=rejection.ticket('fixture', claim), wire_hash=seal(claim)),
        status='rejected', errors=rejection.safe_assistance_errors(base, bad, ValueError('refs')))
    assert family['status'] == 'no_progress'
    parent = dispatch.dispatch(db, 'v', parent_id)
    if parent_state == 'waiting':
        dispatch.checkpoint(db, 'v', parent_id, binding=parent['binding'], progress=dict(summary='已见协助失败，等待真正新处置。',
            evidence_refs=['catalog'], unresolved='协助是否仍能补正？', approach='先等待明确业务处置。', decision_use='据新消息决定下一步。',
            next_action='wait', wait_for=dict(kind='peer', request_id=request['request_id'])))
    elif parent_state == 'returned':
        dispatch.collect(db, 'v', parent_id, binding=parent['binding'], reply=sample_reply('data'))
    source = dict(stage='assistance', request_binding=base['origin_ticket'],
        terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
    return parent_id, request, helper, parent, source, family


def assignment(packet):
    return json.loads(json.loads(json.loads(packet['messages'][1]['content'])['minimum_delivery'])['assignment'])


def test_helper_disposition_entry_is_a_distinct_stop_application():
    assert callable(getattr(dispatch, 'stop_stalled_assistance', None)), 'No helper-specific stalled application'


@pytest.mark.parametrize('parent_state', ['waiting', 'inflight', 'returned'])
def test_stopped_helper_keeps_failure_and_delivers_one_real_message_without_changing_parent_work(tmp_path, parent_state):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent_id, request, helper, frozen, source, family = prepare(db, parent_state)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        decision = dict(action='stop_affected', reason='引用补正未改变可核依据，停止此协助任务，保留缺口。', affected_task_ids=[helper['task_id']])
        producer = dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(packet))
        before = dispatch.status(db, 'v')
        old_message = peer.view(db, 'v', request['request_id'])['failure']
        result = stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer)
        assert result['status'] == 'accepted', result
        state = dispatch.status(db, 'v')
        assert state['tasks'][helper['task_id']]['state'] == 'stopped'
        assert state['tasks'][parent_id]['state'] == before['tasks'][parent_id]['state']
        assert state['tasks'][parent_id]['binding'] == before['tasks'][parent_id]['binding']
        assert rejection.replay(db, 'v', 'assistance', source['request_binding']) == family
        record = peer.view(db, 'v', request['request_id'])
        assert record['answer'] is None and record['failure'] == old_message
        assert [item['op'] for item in record['messages']] == ['failure', 'disposition']
        message = record['messages'][-1]
        assert message['failure_message_id'] == old_message['message_id'] and message['message_id'] != old_message['message_id']
        assert peer.require_disposition(db, 'v', request['request_id'], message['message_id']) == message
        assert result['application'] == dict(kind='assistance_stop', binding=message['stop_binding'])
        assert 'peer:' + request['request_id'] not in workspace.view(db, state['notebook'])['sources']
        count = len(dispatch._history(db, 'v'))
        assert dispatch.stop_stalled_assistance(db, 'v', packet, decision, producer) == message['stop_binding']
        assert len(dispatch._history(db, 'v')) == count and len(peer.view(db, 'v', request['request_id'])['messages']) == 2
        if parent_state == 'waiting':
            assert dispatch.wake_ready(db, 'v') and not dispatch.wake_ready(db, 'v')
        elif parent_state == 'inflight':
            assert dispatch._sent(dispatch._history(db, 'v'), parent_id)['request'] == frozen
            dispatch.checkpoint(db, 'v', parent_id, binding=frozen['binding'], progress=dict(summary='独立核查已完成。',
                evidence_refs=['catalog'], unresolved='接回协助处置。', approach='对照目录。', decision_use='保留覆盖缺口。', next_action='continue', wait_for=None))
        else:
            assert state['tasks'][parent_id]['work_id'] == before['tasks'][parent_id]['work_id']
            assert state['tasks'][parent_id]['peer_review_pending'][request['request_id']] == message['message_id']
        if parent_state != 'returned':
            following = dispatch.dispatch(db, 'v', parent_id)
            current = assignment(following)
            disposition = current['peer_messages'][request['request_id']][-1]
            assert disposition['op'] == 'peer_disposition' and disposition['decision']['reason'] == decision['reason']
            assert disposition['reason_visibility'] == 'visible'
            assert 'source_scope' not in disposition and disposition['scope_fingerprint'] == seal(message['source_scope'])
            dispatch.collect(db, 'v', parent_id, binding=following['binding'], reply=sample_reply('data'))
        evidence = summary.preview(db, 'v')
        assist, = evidence['peer_assistance']
        assert assist['state'] == 'stopped' and assist['work_id'] is None
        assert assist['messages'][-1]['message_id'] == message['message_id']
        assert evidence['stalled_reviews'][0]['application'] == result['application']


def test_owner_wide_reason_never_leaks_into_narrow_parent_snapshot(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent_id, request, helper, _, source, _ = prepare(db, wide=True)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        decision = dict(action='stop_affected', reason='OWNER_WIDE_APPROVED_TEXT_3859 changes the owner disposition.', affected_task_ids=[helper['task_id']])
        producer = dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(packet))
        result = stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer)
        assert result['status'] == 'accepted', result
        assert dispatch.wake_ready(db, 'v')
        following = dispatch.dispatch(db, 'v', parent_id)
        wire = json.dumps(following, ensure_ascii=False)
        assert 'OWNER_WIDE_APPROVED_TEXT_3859' not in wire
        current = assignment(following)
        latest = current['peer_replies'][request['request_id']]
        assert latest['reason_visibility'] == 'outside_parent_scope' and 'reason' not in latest['decision']
        assert latest['decision'] == dict(action='stop_affected', affected_task_ids=[helper['task_id']])
        assert current['peer_messages'][request['request_id']][-1] == latest
        actual = peer.require_disposition(db, 'v', request['request_id'], latest['message_id'])
        assert actual['decision'] == decision and actual['source_scope']['materials']['owner_only'] == 'OWNER_WIDE_APPROVED_TEXT_3859'


@pytest.mark.parametrize('boundary', ['message', 'application'])
def test_helper_stop_and_disposition_message_rollback_with_owner_application(tmp_path, monkeypatch, boundary):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, request, helper, _, source, family = prepare(db)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        decision = dict(action='stop_affected', reason='保留协助失败原因并停止该协助。', affected_task_ids=[helper['task_id']])
        producer = dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(packet))
        before, original_request = dispatch.status(db, 'v'), peer.view(db, 'v', request['request_id'])
        append, stop = peer._append, dispatch.stop_stalled_assistance

        def interrupt_message(db, subject, rows, event):
            result = append(db, subject, rows, event)
            if boundary == 'message' and event['op'] == 'disposition':
                raise RuntimeError('Controlled interruption after actual consult disposition before mirror')
            return result

        def interrupt_application(*args, **kwargs):
            result = stop(*args, **kwargs)
            if boundary == 'application':
                raise RuntimeError('Controlled interruption after actual stop/message before owner application')
            return result

        monkeypatch.setattr(peer, '_append', interrupt_message)
        monkeypatch.setattr(dispatch, 'stop_stalled_assistance', interrupt_application)
        with pytest.raises(RuntimeError):
            stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer)
        assert dispatch.status(db, 'v') == before
        assert peer.view(db, 'v', request['request_id']) == original_request
        assert stalled.replay(db, 'v', source)['status'] == 'claimed'
        assert rejection.replay(db, 'v', 'assistance', source['request_binding']) == family


def test_disposition_proof_rejects_tampered_source_and_never_becomes_observation(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent_id, request, helper, _, source, _ = prepare(db)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        decision = dict(action='stop_affected', reason='停止此协助，保留资料缺口。', affected_task_ids=[helper['task_id']])
        producer = dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(packet))
        stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer)
        message = peer.view(db, 'v', request['request_id'])['messages'][-1]
        scope = message['source_scope']
        changed_values = dict(scope['materials'], catalog='A different material under the same reference')
        projected = peer.disposition_projection(message, changed_values, scope['source_versions'])
        assert projected['reason_visibility'] == 'outside_parent_scope' and 'reason' not in projected['decision']
        assert dispatch.wake_ready(db, 'v')
        sent = dispatch.dispatch(db, 'v', parent_id)
        with pytest.raises(ValueError):
            dispatch.collect(db, 'v', parent_id, binding=sent['binding'],
                reply=dict(observed='Claimed observation from a stopped helper', refs=['peer:' + request['request_id']], limits=[]))
        assert 'peer:' + request['request_id'] not in workspace.view(db, dispatch.status(db, 'v')['notebook'])['sources']
        original_view = peer.view

        def tampered(*args, **kwargs):
            record = deepcopy(original_view(*args, **kwargs))
            record['messages'][-1]['source_scope']['materials']['catalog'] = 'Fake narrower owner scope'
            return record

        monkeypatch.setattr(peer, 'view', tampered)
        with pytest.raises(ValueError, match='disposition'):
            peer.require_disposition(db, 'v', request['request_id'], message['message_id'])
