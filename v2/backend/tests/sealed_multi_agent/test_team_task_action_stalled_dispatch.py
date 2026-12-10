"""A terminal action family keeps its stage while its real task kind selects the application."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_action_repair as action, team_dispatch as dispatch, team_consultation as peer
from app.research_lab import team_stalled_review as stalled, team_dispatch_summary as summary
from app.research_lab import team_workspace as workspace, team_rejection as rejection
from app.research_lab.planning import seal
from test_team_action_repair import setup
from test_team_dispatch import sample_reply


def terminal(db,kind):
    task_id,request,bad,base,claim,producer = setup(db,kind)
    action.receive(db,'v',task_id,packet=claim,raw=bad,producer=producer)
    family = rejection.replay(db,'v','task_action',base['origin_ticket'])
    assert family['status']=='no_progress' and family['origin']['kind']==kind
    source = dict(stage='task_action',request_binding=base['origin_ticket'],
        terminal_result_binding=family['result']['binding'],terminal_status='no_progress')
    return task_id,request,base,family,source


@pytest.mark.parametrize('kind',['primary','assistance'])
@pytest.mark.parametrize('choice',['replace_task','stop_affected'])
def test_terminal_action_preserves_real_family_and_applies_owner_decision_by_task_kind(tmp_path,kind,choice):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        old,request,base,family,source = terminal(db,kind)
        first = deepcopy(dispatch.status(db,'v')['first_reply'])
        packet = stalled.prepare(db,'v',source,'fixture')
        assert packet['task_kind']==kind and packet['source']==source
        if choice=='replace_task':
            decision = dict(action=choice,reason='动作补正没有新依据，保留原失败并明确换一种核对办法。',
                new_task=dict(role='data' if kind=='primary' else 'challenge',goal='逐项核对目录声明和实际覆盖的区别',
                    completion_criteria='明确给依据或保留覆盖未知。',refs=['catalog'],depends_on=[],
                    approach='先检查声明本身，避免原来无效的进度引用。',decision_use='决定应保留哪些覆盖限制。'),redirects=[])
        else:
            decision = dict(action=choice,reason='动作合同补正未改变客观问题，保留缺口。',affected_task_ids=[old])
        owner = dict(slot='review_stalled',ticket=stalled.ticket(packet),wire_hash=seal(packet))
        result = stalled.receive(db,'v',source,binding=packet['binding'],raw=decision,producer=owner)
        assert result['status']=='accepted',result
        state = dispatch.status(db,'v')
        assert state['tasks'][old]['state']=='stopped' and state['tasks'][old]['binding']==request['binding']
        assert state['first_reply']==first
        applied = next(row for row in dispatch._history(db,'v') if row['binding']==result['application']['binding'])
        assert applied['event']['task_kind']==kind
        assert (applied['event']['creator']['source'] if choice=='replace_task' else applied['event']['source'])==source
        if choice=='replace_task':
            new_id = state['tasks'][old]['replaced_by']
            require = dispatch.require_successor if kind=='primary' else dispatch.require_assistance_successor
            assert require(db,'v',new_id)==applied
            sent = dispatch.dispatch(db,'v',new_id)
            raw = sample_reply('data') if kind=='primary' else dict(status='unknown',finding='目录不能独立证明实际覆盖。',refs=['catalog'])
            dispatch.collect(db,'v',new_id,binding=sent['binding'],reply=raw)
        if kind=='assistance':
            actual_failure = peer.require_failure(db,'v',base['request_id'],old,request['binding'])
            assert packet['peer_context']['failure_message_id']==actual_failure['message_id']
            record = peer.view(db,'v',base['request_id'])
            if choice=='replace_task':
                assert record['answer']['task_id']==new_id
            else:
                assert peer.require_disposition(db,'v',base['request_id'],record['messages'][-1]['message_id'])
            following = dispatch.dispatch(db,'v',base['parent_task_id'])
            dispatch.collect(db,'v',base['parent_task_id'],binding=following['binding'],reply=sample_reply('data'))
        evidence = summary.preview(db,'v')
        item, = evidence['stalled_reviews']
        assert item['source']==source and item['task_kind']==kind and item['application']==result['application']
        assert not evidence['action_repairs']
        notebook = workspace.view(db,state['notebook'])
        assert not notebook['progress']
        assert rejection.replay(db,'v','task_action',base['origin_ticket'])==family


@pytest.mark.parametrize('boundary',['item','application'])
def test_action_stalled_replacement_item_task_and_acceptance_are_atomic(tmp_path,monkeypatch,boundary):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,_,_,family,source = terminal(db,'primary')
        packet = stalled.prepare(db,'v',source,'fixture')
        before = deepcopy(dispatch.status(db,'v'))
        notebook = deepcopy(workspace.view(db,before['notebook']))
        decision = dict(action='replace_task',reason='由负责人明确按不同办法接续。',new_task=dict(role='data',goal='核查目录声明',
            completion_criteria='给出证据或缺口。',refs=['catalog'],depends_on=[],approach='逐项核查字段。',decision_use='决定保留限制。'),redirects=[])
        add,replace = workspace.add_successor_item,dispatch.replace_stalled

        def after_item(*args,**kwargs):
            result = add(*args,**kwargs)
            if boundary=='item':
                raise RuntimeError('controlled interruption after new item')
            return result

        def after_apply(*args,**kwargs):
            result = replace(*args,**kwargs)
            if boundary=='application':
                raise RuntimeError('controlled interruption before owner application')
            return result

        monkeypatch.setattr(workspace,'add_successor_item',after_item)
        monkeypatch.setattr(dispatch,'replace_stalled',after_apply)
        with pytest.raises(RuntimeError,match='controlled interruption'):
            stalled.receive(db,'v',source,binding=packet['binding'],raw=decision,
                producer=dict(slot='review_stalled',ticket=stalled.ticket(packet),wire_hash=seal(packet)))
        assert dispatch.status(db,'v')==before
        assert workspace.view(db,before['notebook'])==notebook
        assert stalled.replay(db,'v',source)['status']=='claimed'
        assert rejection.replay(db,'v','task_action',source['request_binding'])==family


def test_exact_helper_action_failure_identity_refuses_another_task_or_step(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        task,request,base,_,_ = terminal(db,'assistance')
        failure = peer.require_failure(db,'v',base['request_id'],task,request['binding'])
        assert failure['task_id']==task and failure['binding']==request['binding']
        with pytest.raises(ValueError,match='assignee|task'):
            peer.require_failure(db,'v',base['request_id'],base['parent_task_id'],request['binding'])
        with pytest.raises(ValueError,match='unique'):
            peer.require_failure(db,'v',base['request_id'],task,'0'*64)


def test_application_replay_refuses_a_different_task_kind_and_rolls_back(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,_,_,_,source = terminal(db,'primary')
        packet = stalled.prepare(db,'v',source,'fixture')
        before = deepcopy(dispatch.status(db,'v'))
        notebook = deepcopy(workspace.view(db,before['notebook']))
        decision = dict(action='replace_task',reason='换一种明确办法。',new_task=dict(role='data',goal='核目录说明',
            completion_criteria='有据或未知。',refs=['catalog'],depends_on=[],approach='逐项核。',decision_use='保留限制。'),redirects=[])
        append = dispatch._append

        def wrong_kind(db,version,rows,event):
            append(db,version,rows,dict(event,task_kind='assistance') if event['op']=='task_replaced' else event)

        monkeypatch.setattr(dispatch,'_append',wrong_kind)
        result = stalled.receive(db,'v',source,binding=packet['binding'],raw=decision,
            producer=dict(slot='review_stalled',ticket=stalled.ticket(packet),wire_hash=seal(packet)))
        assert result['status']=='rejected' and result['application'] is None
        assert dispatch.status(db,'v')==before
        assert workspace.view(db,before['notebook'])==notebook
