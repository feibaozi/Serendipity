"""A lead changes the assignee of one original request; the first valid answer remains real."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_consultation as peer
from app.research_lab import team_stalled_review as stalled, team_workspace as workspace, team_dispatch_summary as summary
from app.research_lab import team_assistance_repair as repair, team_rejection as rejection
from app.research_lab.planning import seal
from test_team_assistance_stalled_dispatch import prepare, assignment
from test_team_dispatch import sample_reply


def replacement():
    return dict(action='replace_task', reason='原引用补正停滞，改派独立反证职责核同一资料边界。',
        new_task=dict(role='challenge', goal='核对同一目录能支持和不能支持的断言', completion_criteria='引用原范围材料给依据或未知。',
            refs=['catalog'], depends_on=[], approach='逐条对照目录声明和待核断言。',
            decision_use='决定父任务应保留哪些覆盖限制。'), redirects=[])


def test_same_request_reassignment_creates_real_helper_and_answer_returns_to_parent(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent_id, request, old, _, source, family = prepare(db)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        decision = replacement()
        new_id = dispatch.assistance_successor_identity('v', old['task_id'], packet['binding'], None, decision)
        owner = dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(packet))
        original_request = deepcopy(peer.view(db, 'v', request['request_id']))
        result = stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=owner)
        assert result['status'] == 'accepted', result
        state = dispatch.status(db, 'v')
        assert state['tasks'][old['task_id']]['state'] == 'stopped' and state['tasks'][old['task_id']]['replaced_by'] == new_id
        new = state['tasks'][new_id]
        assert new['kind'] == 'assistance' and new['role'] == 'challenge'
        assert new['request_id'] == request['request_id'] and new['parent_task_id'] == parent_id
        assert new['predecessor_task_id'] == old['task_id'] and new['successor_spec'] == decision['new_task']
        current = peer.view(db, 'v', request['request_id'])
        assert current['task_id'] == old['task_id'] and current['active_task_id'] == new_id
        assert current['request'] == original_request['request'] and current['failure'] == original_request['failure']
        assert [item['op'] for item in current['messages']] == ['failure', 'reassignment']
        assert peer.require_assignee(db, 'v', request['request_id'], old['task_id'], current=False)['origin_kind'] == 'request'
        with pytest.raises(ValueError, match='active|current'):
            peer.require_assignee(db, 'v', request['request_id'], old['task_id'], current=True)
        registered = peer.require_assignee(db, 'v', request['request_id'], new_id, current=True)
        assert registered['origin_kind'] == 'owner_reassignment' and registered['creator'] == new['creator']
        creation = dispatch.require_assistance_successor(db, 'v', new_id)
        assert result['application'] == dict(kind='assistance_replaced', binding=creation['binding'])
        assert registered['application_binding'] == creation['binding']
        assert dispatch.wake_ready(db, 'v') and not dispatch.wake_ready(db, 'v')
        sent = dispatch.dispatch(db, 'v', new_id)
        answer = dict(status='unknown', finding='目录声明仍不能证明实际覆盖；这是新承办的独立核查。', refs=['catalog'])
        dispatch.collect(db, 'v', new_id, binding=sent['binding'], reply=answer)
        current = peer.view(db, 'v', request['request_id'])
        assert current['answer']['task_id'] == new_id and current['answer']['op'] == 'answer'
        assert current['answer']['reply'] == answer
        parent = dispatch.dispatch(db, 'v', parent_id)
        wire = assignment(parent)
        assert [item['op'] for item in wire['peer_messages'][request['request_id']]] == ['peer_failure','peer_reassignment','peer_reply']
        assert wire['peer_replies'][request['request_id']]['reply'] == answer
        dispatch.collect(db, 'v', parent_id, binding=parent['binding'], reply=sample_reply('data'))
        evidence = summary.preview(db, 'v')
        helpers = {item['task_id']: item for item in evidence['peer_assistance']}
        assert helpers[old['task_id']]['state'] == 'stopped' and helpers[old['task_id']]['work_id'] is None
        assert helpers[new_id]['state'] == 'returned' and helpers[new_id]['work_id']
        assert rejection.replay(db, 'v', 'assistance', source['request_binding']) == family
        assert workspace.view(db, state['notebook'])['sources']['peer:' + request['request_id']]


@pytest.mark.parametrize('boundary', ['message', 'application'])
def test_reassignment_rolls_back_registration_item_and_task_atomically(tmp_path, monkeypatch, boundary):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, request, _, _, source, _ = prepare(db)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        before = deepcopy(dispatch.status(db, 'v'))
        notebook = deepcopy(workspace.view(db, before['notebook']))
        prior = deepcopy(peer.view(db, 'v', request['request_id']))
        append, replace = peer._append, dispatch.replace_stalled_assistance

        def interrupt_message(db, subject, rows, event):
            result = append(db, subject, rows, event)
            if boundary == 'message' and event['op'] == 'reassignment':
                raise RuntimeError('engineering interruption after reassignment registration')
            return result

        def interrupt_application(*args):
            result = replace(*args)
            if boundary == 'application':
                raise RuntimeError('engineering interruption before owner application receipt')
            return result

        monkeypatch.setattr(peer, '_append', interrupt_message)
        monkeypatch.setattr(dispatch, 'replace_stalled_assistance', interrupt_application)
        with pytest.raises(RuntimeError, match='engineering interruption'):
            stalled.receive(db, 'v', source, binding=packet['binding'], raw=replacement(),
                producer=dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(packet)))
        assert dispatch.status(db, 'v') == before
        assert workspace.view(db, before['notebook']) == notebook
        assert peer.view(db, 'v', request['request_id']) == prior
        assert stalled.replay(db, 'v', source)['status'] == 'claimed'


def test_existing_parent_peer_wait_is_part_of_reassignment_dependency_cycle(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent, _, old, _, source, _ = prepare(db)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        decision = replacement()
        decision['new_task']['depends_on'] = [parent]
        result = stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision,
            producer=dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(packet)))
        assert result['status'] == 'rejected' and result['application'] is None
        assert dispatch.status(db, 'v')['tasks'][old['task_id']]['state'] == 'failed'
        assert not any(row['event']['op'] == 'assistance_replaced' for row in dispatch._history(db, 'v'))


def test_unchanged_wait_text_with_new_actual_message_is_new_basis(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent, _, _, _, source, _ = prepare(db)
        original = deepcopy(dispatch.status(db, 'v')['tasks'][parent])
        progress = original['progress']
        packet = stalled.prepare(db, 'v', source, 'fixture')
        stalled.receive(db, 'v', source, binding=packet['binding'], raw=replacement(),
            producer=dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(packet)))
        assert dispatch.wake_ready(db, 'v')
        following = dispatch.dispatch(db, 'v', parent)
        state = dispatch.checkpoint(db, 'v', parent, binding=following['binding'], progress=progress)
        assert state['tasks'][parent]['state'] == 'waiting_input'
        assert state['tasks'][parent]['wait_basis']['reply_binding'] != original['wait_basis']['reply_binding']
        assert not dispatch.wake_ready(db, 'v')


def test_owner_complete_scope_cannot_be_hidden_by_narrow_new_assignee_refs(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, request, old, _, source, _ = prepare(db,wide=True)
        packet = stalled.prepare(db,'v',source,'fixture')
        result = stalled.receive(db,'v',source,binding=packet['binding'],raw=replacement(),
            producer=dict(slot='review_stalled',ticket=stalled.ticket(packet),wire_hash=seal(packet)))
        assert result['status']=='rejected' and result['application'] is None
        assert peer.view(db,'v',request['request_id'])['active_task_id']==old['task_id']
        assert not any(row['event']['op']=='assistance_replaced' for row in dispatch._history(db,'v'))


def test_existing_peer_source_is_never_overwritten_by_reassignment(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent,request,old,_,source,_ = prepare(db)
        packet = stalled.prepare(db,'v',source,'fixture')
        notebook = dispatch.status(db,'v')['notebook']
        # Deliberately add an untrusted registration to prove refusal even before
        # the later summary consistency audit; no fabricated research answer is used.
        workspace.add_peer_source(db,notebook,parent_task_id=parent,parent_origin=request['parent_origin'],request_id=request['request_id'],
            task_id=old['task_id'],work_id='ENGINEERING_UNTRUSTED_SOURCE',reply=dict(status='unknown',finding='engineering sentinel',refs=[]))
        before = deepcopy(workspace.view(db,notebook))
        result = stalled.receive(db,'v',source,binding=packet['binding'],raw=replacement(),
            producer=dict(slot='review_stalled',ticket=stalled.ticket(packet),wire_hash=seal(packet)))
        assert result['status']=='rejected' and result['application'] is None
        assert workspace.view(db,notebook)==before
        assert peer.view(db,'v',request['request_id'])['active_task_id']==old['task_id']


def test_new_assignee_bad_final_is_returned_to_that_assignee_not_the_original_helper(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent, request, old, _, source, old_family = prepare(db)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        decision = replacement()
        stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision,
            producer=dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(packet)))
        new_id = peer.view(db, 'v', request['request_id'])['active_task_id']
        sent = dispatch.dispatch(db, 'v', new_id)
        bad = dict(status='supported', finding='New assignee local bad ref', refs=['UNAVAILABLE_NEW_REF'])
        dispatch.collect(db, 'v', new_id, binding=sent['binding'], error='new helper refs rejected', rejected_reply=bad)
        base = repair.base(db, 'v', new_id, project='fixture')
        assert base['task_id'] == new_id and base['repair_of_failure'] != old_family['origin']['repair_of_failure']
        rejection.record(db, 'v', 'assistance', base['origin_ticket'], raw=bad, origin=base,
            producer=base['origin_producer'], errors=rejection.safe_assistance_errors(base, bad, ValueError('refs')))
        claim = rejection.prepare(db, 'v', 'assistance', base['origin_ticket'], base_request=base, project='fixture')
        good = dict(status='unknown', finding='新承办补正后仍无实际覆盖证明。', refs=['catalog'])
        repair.receive(db, 'v', new_id, packet=claim, raw=good,
            producer=dict(slot='repair_challenge', ticket=rejection.ticket('fixture',claim), wire_hash=seal(claim)))
        current = peer.view(db, 'v', request['request_id'])
        assert current['answer']['task_id'] == new_id and current['answer']['repair_of_failure'] == base['repair_of_failure']
        assert [item['op'] for item in current['messages']] == ['failure','reassignment','failure','repair_answer']
        assert current['answer']['assignee_origin']['origin_kind'] == 'owner_reassignment'
        assert rejection.replay(db,'v','assistance',source['request_binding']) == old_family
        assert dispatch.status(db,'v')['tasks'][old['task_id']]['state'] == 'stopped'
        dispatch.wake_ready(db,'v')
        following = dispatch.dispatch(db,'v',parent)
        dispatch.collect(db,'v',parent,binding=following['binding'],reply=sample_reply('data'))
        assert len(summary.preview(db,'v')['peer_assistance']) == 2


def test_reassigned_helper_own_no_progress_can_receive_real_owner_stop(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent,request,old,_,source,_ = prepare(db)
        packet = stalled.prepare(db,'v',source,'fixture')
        stalled.receive(db,'v',source,binding=packet['binding'],raw=replacement(),
            producer=dict(slot='review_stalled',ticket=stalled.ticket(packet),wire_hash=seal(packet)))
        new_id = peer.view(db,'v',request['request_id'])['active_task_id']
        sent = dispatch.dispatch(db,'v',new_id)
        bad = dict(status='supported',finding='Current assignee invalid reference.',refs=['UNAVAILABLE_CURRENT_REF'])
        dispatch.collect(db,'v',new_id,binding=sent['binding'],error='current helper references rejected',rejected_reply=bad)
        base = repair.base(db,'v',new_id,project='fixture')
        rejection.record(db,'v','assistance',base['origin_ticket'],raw=bad,origin=base,producer=base['origin_producer'],
            errors=rejection.safe_assistance_errors(base,bad,ValueError('refs')))
        claim = rejection.prepare(db,'v','assistance',base['origin_ticket'],base_request=base,project='fixture')
        repair.receive(db,'v',new_id,packet=claim,raw=bad,
            producer=dict(slot='repair_challenge',ticket=rejection.ticket('fixture',claim),wire_hash=seal(claim)))
        family = rejection.replay(db,'v','assistance',base['origin_ticket'])
        assert family['status']=='no_progress'
        next_source = dict(stage='assistance',request_binding=base['origin_ticket'],
            terminal_result_binding=family['result']['binding'],terminal_status='no_progress')
        owner = stalled.prepare(db,'v',next_source,'fixture')
        decision = dict(action='stop_affected',reason='新承办补正仍无新依据，保留两次失败并停止当前协助。',affected_task_ids=[new_id])
        producer = dict(slot='review_stalled',ticket=stalled.ticket(owner),wire_hash=seal(owner))
        result = stalled.receive(db,'v',next_source,binding=owner['binding'],raw=decision,producer=producer)
        assert result['status']=='accepted', result
        record = peer.view(db,'v',request['request_id'])
        assert record['task_id']==old['task_id'] and record['active_task_id']==new_id and record['answer'] is None
        message = record['messages'][-1]
        assert message['op']=='disposition' and message['helper_task_id']==new_id
        assert message['failure_message_id']==base['repair_of_failure']
        assert peer.require_disposition(db,'v',request['request_id'],message['message_id'])==message
        assert dispatch.stop_stalled_assistance(db,'v',owner,decision,producer)==message['stop_binding']
        assert dispatch.status(db,'v')['tasks'][new_id]['state']=='stopped'
        dispatch.wake_ready(db,'v')
        following = dispatch.dispatch(db,'v',parent)
        dispatch.collect(db,'v',parent,binding=following['binding'],reply=sample_reply('data'))
        assert len(summary.preview(db,'v')['stalled_reviews'])==2


@pytest.mark.parametrize('parent_state', ['inflight','returned'])
def test_new_assignee_reply_preserves_parent_inflight_packet_or_completed_work(tmp_path,parent_state):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        parent,request,_,frozen,source,_ = prepare(db,parent_state)
        before = deepcopy(dispatch.status(db,'v')['tasks'][parent])
        packet = stalled.prepare(db,'v',source,'fixture')
        stalled.receive(db,'v',source,binding=packet['binding'],raw=replacement(),
            producer=dict(slot='review_stalled',ticket=stalled.ticket(packet),wire_hash=seal(packet)))
        new_id = peer.view(db,'v',request['request_id'])['active_task_id']
        sent = dispatch.dispatch(db,'v',new_id)
        dispatch.collect(db,'v',new_id,binding=sent['binding'],reply=dict(status='unknown',finding='新承办确认覆盖仍未知。',refs=['catalog']))
        after = dispatch.status(db,'v')['tasks'][parent]
        assert after['state'] == before['state'] and after['binding'] == before['binding']
        if parent_state=='inflight':
            assert dispatch._sent(dispatch._history(db,'v'),parent)['request'] == frozen
            dispatch.checkpoint(db,'v',parent,binding=frozen['binding'],progress=dict(summary='独立核对已完成。',evidence_refs=['catalog'],
                unresolved='接回协助新答。',approach='核对原目录。',decision_use='保留覆盖限制。',next_action='continue',wait_for=None))
            following = dispatch.dispatch(db,'v',parent)
            dispatch.collect(db,'v',parent,binding=following['binding'],reply=sample_reply('data'))
        else:
            assert after['work_id'] == before['work_id']
            assert after['peer_review_pending'][request['request_id']] == peer.view(db,'v',request['request_id'])['answer']['message_id']
        assert len(summary.preview(db,'v')['peer_assistance'])==2
