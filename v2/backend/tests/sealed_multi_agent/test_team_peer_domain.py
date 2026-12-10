from contextlib import closing
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_consultation as peer, team_dispatch as dispatch, team_workspace as workspace
from app.research_lab.planning import seal


def setup(db):
    question = '银行与科技同窗联动：先核可用证据的口径。'
    materials = dict(catalog='Synthetic directory metadata.')
    raw = dict(initial_answer='先查目录口径', minimum_delivery='保留可核事实与缺口', assignments=[
        dict(task_ref='source', role='data', goal='核对目录口径', completion_criteria='引用来源说明可用和未知',
             refs=['catalog'], depends_on=[])])
    first = compile_jobs(question, raw, review_version='version', allowed_refs=materials)
    state = dispatch.start(db, 'version', question=question, materials=materials, first_reply=first)
    task_id = first['assignments'][0]['task_id']
    return task_id, dispatch.dispatch(db, 'version', task_id), state['notebook']


def ask(question='核对目录中的单位说明', continuation=None, role='observer'):
    return dict(role=role, question=question, decision_use='决定口径是否需要保留未决', refs=['catalog'], continuation=continuation)


def reply(db, request, raw=None):
    packet = dispatch.dispatch(db, 'version', request['task_id'])
    answer = raw or dict(status='supported', finding='这是可引用的目录元信息。', refs=['catalog'])
    dispatch.collect(db, 'version', request['task_id'], binding=packet['binding'], reply=answer)
    return packet


def test_idle_registered_role_answers_and_parent_directly_receives_citable_reply(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, packet, notebook = setup(db)
        request = peer.submit_task(db, 'version', packet['binding'], ask())
        assert request == peer.submit_task(db, 'version', packet['binding'], ask())
        state = dispatch.status(db, 'version')
        assert state['tasks'][task_id]['state'] == 'waiting_input'
        assert state['tasks'][request['task_id']]['kind'] == 'assistance'
        assert not dispatch.wake_ready(db, 'version')
        reply(db, request)
        state = dispatch.status(db, 'version')
        assert state['tasks'][task_id]['state'] == 'ready'
        current = dispatch.dispatch(db, 'version', task_id)
        sent = dispatch._sent(dispatch._history(db, 'version'), task_id)
        ref = 'peer:' + request['request_id']
        assert ref in sent['task']['materials']
        assert current['binding'] != packet['binding']
        brief = json.loads(json.loads(current['messages'][1]['content'])['minimum_delivery'])
        assert request['request_id'] in json.loads(brief['assignment'])['peer_replies']
        assert workspace.view(db, notebook)['sources'][ref] == sent['task']['materials'][ref]
        dispatch.collect(db, 'version', task_id, binding=current['binding'],
            reply=dict(observed='同事已核本目录说明。', refs=[ref], limits=[]))
        assert dispatch.status(db, 'version')['tasks'][task_id]['state'] == 'returned'


def test_parent_can_ask_two_different_questions_and_keep_both_answers(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, first, _ = setup(db)
        request1 = peer.submit_task(db, 'version', first['binding'], ask())
        reply(db, request1)
        next_packet = dispatch.dispatch(db, 'version', task_id)
        with pytest.raises(ValueError, match='repeated peer request'):
            peer.submit_task(db, 'version', next_packet['binding'], ask())
        request2 = peer.submit_task(db, 'version', next_packet['binding'], ask('核对覆盖声明的适用范围'))
        assert request1['request_id'] != request2['request_id']
        reply(db, request2)
        sent = dispatch.dispatch(db, 'version', task_id)
        current = dispatch._sent(dispatch._history(db, 'version'), task_id)
        assert {key for key in current['task']['materials'] if key.startswith('peer:')} == {
            'peer:' + request1['request_id'], 'peer:' + request2['request_id']}
        assert sent['task_id'] == task_id


def test_peer_reply_does_not_replace_an_inflight_independent_step(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, packet, _ = setup(db)
        continuation = dict(summary='已识别单位疑点', evidence_refs=['catalog'], unresolved='还需核覆盖',
            next_action='continue', approach='独立检查目录覆盖声明', decision_use='确定覆盖局限', wait_for=None)
        request = peer.submit_task(db, 'version', packet['binding'], ask(continuation=continuation))
        independent = dispatch.dispatch(db, 'version', task_id)
        original = seal(independent)
        reply(db, request)
        state = dispatch.status(db, 'version')
        assert state['tasks'][task_id]['state'] == 'dispatched'
        assert seal(dispatch._sent(dispatch._history(db, 'version'), task_id)['request']) == original
        dispatch.collect(db, 'version', task_id, binding=independent['binding'],
            reply=dict(observed='已核目录范围。', refs=['catalog'], limits=[]))


def test_cited_intent_peer_answer_cannot_become_data_observation(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, packet, _ = setup(db)
        request = peer.submit_task(db, 'version', packet['binding'], ask(role='clarification'))
        reply(db, request, dict(status='supported', finding='原题只要求事后共现。', refs=['_question']))
        current = dispatch.dispatch(db, 'version', task_id)
        ref = 'peer:' + request['request_id']
        with pytest.raises(ValueError, match='intent relayed'):
            dispatch.collect(db, 'version', task_id, binding=current['binding'],
                reply=dict(observed='将题意误作事实。', refs=[ref], limits=[]))
        dispatch.collect(db, 'version', task_id, binding=current['binding'], reply=dict(observed=None, refs=[],
            limits=[dict(kind='missing', text='题意明确，仍缺实际观测。', refs=[ref], recheck='实际材料到货后再核')]))


def test_known_peer_receipt_failure_reaches_parent_without_fabricating_evidence(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, packet, notebook = setup(db)
        request = peer.submit_task(db, 'version', packet['binding'], ask())
        child = dispatch.dispatch(db, 'version', request['task_id'])
        dispatch.collect(db, 'version', request['task_id'], binding=child['binding'], error='Known invalid answer')
        state = dispatch.status(db, 'version')
        assert state['tasks'][task_id]['state'] == 'ready'
        assert state['tasks'][request['task_id']]['state'] == 'failed'
        current = dispatch.dispatch(db, 'version', task_id)
        assert 'Known invalid answer' in current['messages'][1]['content']
        assert 'peer:' + request['request_id'] not in workspace.view(db, notebook)['sources']


@pytest.mark.parametrize('bad', ['role', 'refs', 'continuation'])
def test_peer_request_rejects_expanded_authority(tmp_path, bad):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, packet, _ = setup(db)
        raw = ask()
        if bad == 'role':
            raw['role'] = 'administrator'
        elif bad == 'refs':
            raw['refs'] = ['unreviewed_file']
        else:
            raw['continuation'] = dict(summary='wait', evidence_refs=['catalog'], unresolved='unknown', next_action='wait',
                approach='wait', decision_use='check', wait_for=dict(kind='due', at='2099-01-01T00:00:00Z', purpose='check'))
        with pytest.raises(ValueError):
            peer.submit_task(db, 'version', packet['binding'], raw)
        assert len(dispatch.status(db, 'version')['tasks']) == 1
