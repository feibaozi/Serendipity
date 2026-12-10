"""Reopened targeted reviews keep the real revision source and acknowledge its actual work."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_workspace as workspace, team_consultation as peer
from app.research_lab import team_stalled_review as stalled, team_peer_update_review as review, team_dispatch_summary as summary
from app.research_lab.planning import seal
from test_team_assistance_stalled_decision import terminal
from test_team_assistance_reassignment_decision import replacement
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def producer(packet):
    return dict(slot='review_peer_update',ticket=review.ticket(packet),wire_hash=seal(packet))


def request_revision(packet):
    return dict(action='request_revision',reason='新消息需原角色核对其影响。',focus='核对声明依据和仍需保留的覆盖限制。',
        decision_use='决定当前阶段成果怎样更新。',refs=sorted(set(packet['materials'])-{'_question'}))


def role_revision(db,task_id,request_id):
    sent = dispatch.dispatch(db,'v',task_id)
    raw = sample_reply('data')
    # Before the helper really replies, the assignment contains only the actual
    # reassignment business message; no peer observation source is fabricated.
    if 'peer:'+request_id in dispatch._sent(dispatch._history(db,'v'),task_id)['task']['materials']:
        raw['limits'][0]['refs']=['peer:'+request_id]
    raw['limits'][0]['text']='已按负责人要求核具体新意见，实际覆盖仍需证据。'
    dispatch.collect(db,'v',task_id,binding=sent['binding'],reply=raw)
    return dispatch.status(db,'v')['tasks'][task_id]['work_id']


def held_batch(db,targeted):
    tasks,old,request,source,parent,_ = terminal(db,parent_mode='inflight')
    dispatch.collect(db,'v',tasks['data'],binding=parent['binding'],reply=sample_reply('data'))
    owner = stalled.prepare(db,'v',source,'fixture')
    stalled.receive(db,'v',source,binding=owner['binding'],raw=replacement(),
        producer=dict(slot='review_stalled',ticket=stalled.ticket(owner),wire_hash=seal(owner)))
    first, = review.pending_sources(db,'v')
    initial = review.prepare(db,'v',first,'fixture')
    original_revision = None
    actual_work = first['old_work_id']
    if targeted:
        applied = review.receive(db,'v',first,binding=initial['binding'],raw=request_revision(initial),producer=producer(initial))
        original_revision = applied['application']['binding']
        actual_work = role_revision(db,tasks['data'],request['request_id'])
        initial = review.prepare(db,'v',first,'fixture',phase='targeted',new_work_id=actual_work)
    hold = dict(action='hold',reason='已有改派处置但仍缺实际协助答复。',reopen_when='本请求的合法实际回信到达。')
    record = review.receive(db,'v',first,binding=initial['binding'],raw=hold,producer=producer(initial))
    assert record['status']=='hold' and record['application'] is None
    assert review.pending_sources(db,'v')==[]
    new_helper = dispatch.status(db,'v')['tasks'][old]['replaced_by']
    sent = dispatch.dispatch(db,'v',new_helper)
    dispatch.collect(db,'v',new_helper,binding=sent['binding'],reply=dict(status='supported',finding='实际回信确认声明边界，覆盖尚未知。',refs=['catalog']))
    return tasks,request,first,initial,deepcopy(record),actual_work,original_revision


@pytest.mark.parametrize('targeted',[False,True])
def test_actual_new_fact_reopens_same_phase_and_acknowledges_the_reviewed_work(tmp_path,targeted):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,request,first,initial,held,actual_work,original_revision = held_batch(db,targeted)
        state = dispatch.status(db,'v')
        notebook = workspace.view(db,state['notebook'])
        old_work = deepcopy(notebook['work'][first['old_work_id']])
        current_work = deepcopy(notebook['work'][actual_work])
        following, = review.pending_sources(db,'v')
        assert following['old_work_id']==first['old_work_id']
        assert following['updates'][:len(first['updates'])]==first['updates'] and len(following['updates'])==len(first['updates'])+1
        packet = review.prepare_pending(db,'v',following,'fixture')
        assert packet['phase']==initial['phase']
        assert packet['reopen']['from']['source']==first
        assert packet['reopen']['from']['claim_binding']==initial['binding']
        assert packet['reopen']['from']['hold_result_binding']==held['results'][-1]['result_binding']
        assert packet['reopen']['facts']['updates']==following['updates'][len(first['updates']):]
        assert review.prepare_pending(db,'v',following,'fixture')==packet
        if targeted:
            assert packet['new_work_id']==actual_work and packet['revision_binding']==original_revision
            original = review.require_revision_source(db,'v',packet,original_revision)
            assert original['event']['source']==first
            assert json.loads(current_work['packet']['assignment'])['peer_revision']['source']==first
        else:
            requested = review.receive(db,'v',following,binding=packet['binding'],raw=request_revision(packet),producer=producer(packet))
            assert requested['status']=='accepted',requested
            actual_work = role_revision(db,tasks['data'],request['request_id'])
            packet = review.prepare_pending(db,'v',following,'fixture')
            assert packet['phase']=='targeted' and packet['new_work_id']==actual_work
        accepted = review.receive(db,'v',following,binding=packet['binding'],raw=dict(action='accept_revision',reason='已结合确切新事实审核实际阶段成果。'),producer=producer(packet))
        assert accepted['status']=='accepted',accepted
        assert dispatch.pending_peer_updates(db,'v')==[] and review.pending_sources(db,'v')==[]
        assert review.replay(db,'v',first)['raw']==held['raw'] and review.replay(db,'v',first)['status']=='hold'
        assert workspace.view(db,state['notebook'])['work'][first['old_work_id']]==old_work
        applied = dispatch.require_peer_update_application(db,'v',packet,accepted['decision'],accepted['effective_producer'])
        assert applied['event']['revision_binding']==packet['revision_binding']
        assert applied['event']['reopen']==packet['reopen']
        evidence = summary.preview(db,'v')
        assert evidence['pending_peer_updates']==[]
        summary.submit(db,'v',binding=evidence['binding'],reply=answer(evidence))


def test_reopened_targeted_revision_returns_the_latest_actual_submission_to_its_author(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,_,_,_,_,latest,_ = held_batch(db,True)
        source, = review.pending_sources(db,'v')
        packet = review.prepare_pending(db,'v',source,'fixture')
        assert packet['phase']=='targeted' and packet['new_work']['work_id']==latest
        result = review.receive(db,'v',source,binding=packet['binding'],raw=request_revision(packet),producer=producer(packet))
        assert result['status']=='accepted',result
        dispatch.dispatch(db,'v',tasks['data'])
        task = dispatch._sent(dispatch._history(db,'v'),tasks['data'])['task']
        revision = json.loads(task['assignment'])['peer_revision']
        assert revision['prior_submission']['work_id']==latest
        assert revision['prior_submission']==packet['new_work']
