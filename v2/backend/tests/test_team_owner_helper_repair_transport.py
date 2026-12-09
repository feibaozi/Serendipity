"""Owner-parent helper repairs preserve both actual producers and the original ask."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_owner_work as owner,team_dispatch as dispatch,team_consultation as peer
from app.research_lab import team_action_repair as action,team_rejection as rejection
from app.research_lab.planning import seal
from test_team_lead_owner_transport import env,lead_start,initial_owner,accept,prepare


def progress(method):
    return dict(task_progress=dict(summary='已核合成目录的说明范围，实际覆盖仍未知。',evidence_refs=['dataset'],
        unresolved='资料描述不能替代实际覆盖观测。',next_action='continue',approach=method,
        decision_use='决定原求助应保留哪些资料限制。',wait_for=None))


@pytest.fixture
def rejected_owner_helper(initial_owner):
    s=initial_owner
    ask=dict(ask_role=dict(role='observer',question='复核合成目录的说明与未证部分。',
        decision_use='帮助本人明确原题后续职责及局限。',refs=sorted(s['packet']['materials']),continuation=None))
    ask_packet=deepcopy(s['packet']);accept(s,ask_packet,ask)
    with closing(sqlite3.connect(s['path'])) as db,db:
        helper,=dispatch.status(db,s['version'])['tasks'].values()
        sent=dispatch.dispatch(db,s['version'],helper['task_id'])
    a=progress('方法A：逐项核目录中的身份和已列限制。')
    s['outputs'].append(a);assert s['provider'].role('observer',sent)==a
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.checkpoint(db,s['version'],helper['task_id'],binding=sent['binding'],progress=a['task_progress'])
        rejected_request=dispatch.dispatch(db,s['version'],helper['task_id'])
    s['outputs'].append(a);assert s['provider'].role('observer',rejected_request)==a
    with closing(sqlite3.connect(s['path'])) as db,db:
        with pytest.raises(ValueError) as caught:
            dispatch.checkpoint(db,s['version'],helper['task_id'],binding=rejected_request['binding'],progress=a['task_progress'])
        dispatch.collect(db,s['version'],helper['task_id'],binding=rejected_request['binding'],error=str(caught.value),rejected_reply=a)
        base=action.base(db,s['version'],helper['task_id'],project=s['project'])
        assert base['protocol']=='team_role_origin_v2'
        assert base['parent_task_id'] is None and base['parent_origin']==dict(kind='owner_stage',
            owner_work_id=s['wid'],step_binding=ask_packet['binding'],stage_origin=ask_packet['stage_origin'])
        rejection.record(db,s['version'],'task_action',base['origin_ticket'],raw=a,
            errors=rejection.safe_action_errors(base,a,caught.value),producer=base['origin_producer'],origin=base)
        family=rejection.replay(db,s['version'],'task_action',base['origin_ticket'])
        assert family['origin_protocol']=='team_role_origin_v2'
        claim=rejection.prepare(db,s['version'],'task_action',base['origin_ticket'],base_request=base,project=s['project'])
        consultation=peer.view(db,s['version'],helper['request_id'])
        failure=peer.require_failure(db,s['version'],helper['request_id'],helper['task_id'],rejected_request['binding'])
        assert failure['protocol']=='owner_helper_failure_v2'
        assert failure['failure_code']=='helper_reply_rejected'
    s.update(helper_id=helper['task_id'],rid=helper['request_id'],ask_packet=ask_packet,ask=ask,
        rejected_request=rejected_request,base=base,claim=claim,failure=failure,progress_a=a,
        original_ask=deepcopy({k:consultation[k] for k in ('parent_origin','parent_task_id','parent_binding','request','materials','material_versions')}))
    return s


def repair(s,raw,*,paid=True):
    ticket=rejection.ticket(s['project'],s['claim'])
    if paid:
        s['outputs'].append(raw)
        actual=s['provider'].repair_role('observer',s['claim'],ticket)
    else:
        actual=raw
    producer=dict(slot='repair_observer',ticket=ticket,wire_hash=seal(s['provider']._messages(s['claim'])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        action.receive(db,s['version'],s['helper_id'],packet=s['claim'],raw=actual,producer=producer)
        family=rejection.replay(db,s['version'],'task_action',s['base']['origin_ticket'])
    return producer,family


def test_paid_owner_helper_action_repair_and_final_peer_answer_have_two_actual_producers(rejected_owner_helper):
    s=rejected_owner_helper
    b=progress('方法B：按可回答问题与仍缺证据分组，核清每类意见的用途。')
    producer,family=repair(s,b)
    assert family['status']=='accepted'
    with closing(sqlite3.connect(s['path'])) as db,db:
        final_request=dispatch.dispatch(db,s['version'],s['helper_id'])
    assert final_request['binding']!=s['rejected_request']['binding']
    reply=dict(status='supported',finding='目录仅支持口径和身份说明，实际覆盖仍未被观测证实。',refs=['dataset'])
    s['outputs'].append(reply);assert s['provider'].role('observer',final_request)==reply
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],s['helper_id'],binding=final_request['binding'],reply=reply)
        request=peer.view(db,s['version'],s['rid']);message=request['answer']
        assert message['op']=='repair_answer' and message['repair_stage']=='task_action'
        assert message['binding']==final_request['binding'] and message['repair_of_failure']==s['failure']['message_id']
        receipt=message['action_receipt']
        assert receipt['producer']==producer and receipt['origin_request_binding']==s['rejected_request']['binding']
        assert {k:request[k] for k in s['original_ask']}==s['original_ask']
        record=peer.require_repaired_action(db,s['version'],s['helper_id'],final_request['binding'])
        assert record['receipt']==receipt and record['value']==b['task_progress']
        packet=owner.prepare(db,s['version'],s['wid'])
    assert 'peer:'+s['rid'] in packet['materials']
    actual_messages=[item for item in packet['peer_messages'] if item['message_id']==message['message_id']]
    assert len(actual_messages)==1 and actual_messages[0]['owner_step_binding']==s['ask_packet']['binding']
    response=progress('本人结合实际同事答复，重新明确可交付的边界。')
    receipt=accept(s,packet,response)
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    assert s['provider'].known_role_repair('observer',s['claim'],producer['ticket'])==b
    assert s['calls']==['owner_work','observer','observer','repair_observer','observer','owner_work']


def test_local_unpaid_action_application_cannot_authorize_final_helper_send(rejected_owner_helper):
    s=rejected_owner_helper
    repair(s,progress('方法B：重组可答内容和明确缺口。'),paid=False)
    with closing(sqlite3.connect(s['path'])) as db,db:
        request=dispatch.dispatch(db,s['version'],s['helper_id'])
    before=list(s['calls'])
    s['outputs'].append(dict(status='supported',finding='保留未证覆盖。',refs=['dataset']))
    with pytest.raises(ValueError,match='paid'):
        s['provider'].role('observer',request)
    assert s['calls']==before and 'repair_observer' not in s['calls']


def test_unknown_owner_helper_repair_preserves_original_ticket_and_has_no_successor(rejected_owner_helper):
    s=rejected_owner_helper;s['unknown']=True
    ticket=rejection.ticket(s['project'],s['claim']);before=list(s['calls'])
    for _ in range(2):
        with pytest.raises(transport.research_team_round.RoleReceiptPending):
            s['provider'].repair_role('observer',s['claim'],ticket)
    assert s['calls']==before+['repair_observer']
    with closing(sqlite3.connect(s['path'])) as db:
        family=rejection.replay(db,s['version'],'task_action',s['base']['origin_ticket'])
        assert family['status']=='claimed' and family['claim']==s['claim'] and family['result'] is None
        assert dispatch.status(db,s['version'])['tasks'][s['helper_id']]['state']=='failed'
        assert peer.view(db,s['version'],s['rid'])['answer'] is None


def test_paid_owner_helper_hold_is_a_terminal_fact_without_an_observation(rejected_owner_helper):
    s=rejected_owner_helper
    hold=dict(hold=True,reason='当前解释不能补足实际覆盖依据，原意见需保留边界。',reopen_when='有可核不同办法或新同事意见时由本人再判断。')
    producer,family=repair(s,hold)
    assert family['status']=='hold'
    with closing(sqlite3.connect(s['path'])) as db:
        db.execute('BEGIN')
        request=peer.view(db,s['version'],s['rid'])
        message=request['messages'][-1]
        assert message['op']=='repair_terminal' and message['protocol']=='owner_helper_terminal_v1'
        terminal=peer.require_repair_terminal(db,s['version'],s['rid'],message['message_id'])
        assert set(terminal)=={'message','claim','result','source_scope'}
        assert terminal['result']['binding']==family['result']['binding']
        assert message['producer']==producer and message['hold_opinion']=={key:hold[key] for key in ('reason','reopen_when')}
        state=dispatch.status(db,s['version'])
        assert state['tasks'][s['helper_id']]['state']=='failed' and request['answer'] is None
        assert 'peer:'+s['rid'] not in dispatch.ws.view(db,state['notebook'])['sources']
    packet=prepare(s)
    assert any(item['message_id']==message['message_id'] for item in packet['peer_messages'])
    receipt=accept(s,packet,progress('本人已读真实暂留条件，继续判断独立工作及所需具体依据。'))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    assert s['calls']==['owner_work','observer','observer','repair_observer','owner_work']


def test_local_unpaid_terminal_label_cannot_authorize_owner_input(rejected_owner_helper):
    s=rejected_owner_helper
    _,family=repair(s,dict(hold=True,reason='保留当前缺口。',reopen_when='有可核不同办法时接回。'),paid=False)
    assert family['status']=='hold'
    packet=prepare(s);before=list(s['calls'])
    s['outputs'].append(progress('本人根据同事暂留判断继续处理。'))
    with pytest.raises(ValueError,match='paid'):
        s['provider'].owner_work(packet,owner.ticket(packet))
    assert s['calls']==before and 'repair_observer' not in before
