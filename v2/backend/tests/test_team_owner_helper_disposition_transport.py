"""Owner-parent controls have paid producing scope and zero receiving material scope."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_owner_work as owner,team_dispatch as dispatch,team_consultation as peer
from app.research_lab import team_rejection as rejection,team_stalled_work as stage
from app.research_lab.planning import seal
from test_team_lead_owner_transport import env,lead_start,initial_owner,accept,prepare
from test_team_owner_helper_repair_transport import rejected_owner_helper,repair,progress


@pytest.fixture
def held_owner_helper(rejected_owner_helper):
    s=rejected_owner_helper
    _,family=repair(s,dict(hold=True,reason='原办法不能补足实际覆盖依据，需本人重新判断具体职责。',reopen_when='有明确不同办法或可核意见时再审。'))
    s['parent_owner']=s['wid'];s['terminal_family']=deepcopy(family)
    with closing(sqlite3.connect(s['path'])) as db,db:
        message=peer.view(db,s['version'],s['rid'])['messages'][-1]
        assert message['op']=='repair_terminal'
        source=dict(stage=message['family']['stage'],request_binding=message['family']['request_binding'],
                    terminal_result_binding=message['result_binding'],terminal_status=message['status'])
        gate=s['provider'].legacy_stalled_handoff(source)
        assert gate==dict(legacy_debt=[],pending=[],settled=False)
        selected=stage.select_episode(db,s['version'],s['project'],source,legacy_debt=gate['legacy_debt'])
        s['wid']=owner.ensure(db,s['version'],s['project'],selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,s['version'],s['wid'])
        assert packet['current_business_request']['minimum_delivery'] is None
        context=packet['current_business_request']['peer_context']
        assert context['protocol']=='owner_helper_parent_v1' and context['parent_origin']==s['base']['parent_origin']
        assert context['terminal']['message_id']==message['message_id']
        assert context['parent_ask']['ask_role']==s['ask']['ask_role']
    s.update(terminal=message,source=source,selected=selected,packet=packet,stalled_owner=s['wid'])
    return s


def replacement(s,packet):
    return dict(action='replace_task',reason='换职责核对同一求助的可答范围，由新承办独立选择具体办法。',
        new_task=dict(role='challenge',goal='回答原求助中已证和未证的边界。',completion_criteria='给出处与保留限制。',
            refs=sorted(packet['current_business_request']['peer_share_scope']['materials']),depends_on=[],
            approach='由新承办独立复核可用解释及反例。',decision_use='帮助原负责人判断同题后续职责。'),redirects=[])


def control(s,receipt):
    with closing(sqlite3.connect(s['path'])) as db:
        db.execute('BEGIN')
        actual=stage.require_owner_review(db,s['version'],s['selected']['activation']['source_binding'],receipt['application']['binding'])
        request=peer.view(db,s['version'],s['rid']);message=request['messages'][-1]
        assert message['op'] in ('disposition','reassignment')
        result=peer.require_owner_message(db,s['version'],s['parent_owner'],s['rid'],message['message_id'])
        assert result['kind']=='owner_control' and result['proof']==actual and result['producer_scope']==actual['input_scope']
        assert result['source_scope']==dict(materials={},source_versions={})
        resolution=peer.require_terminal_resolution(db,s['version'],s['rid'],s['terminal']['message_id'])
        assert resolution==dict(source_binding=s['selected']['activation']['source_binding'],
            owner_result_binding=receipt['application']['binding'],application=actual['application'],control_message_id=message['message_id'])
        assert not any(item['message_id']==s['terminal']['message_id'] for item in peer.pending_owner_terminals(db,s['version']))
        return message,actual


def test_paid_owner_helper_replacement_control_and_same_rid_answer_reach_original_owner(held_owner_helper):
    s=held_owner_helper
    accept(s,s['packet'],progress('本人先重新核原求助的职责、已见限制和可能用途。'))
    packet=prepare(s)
    receipt=accept(s,packet,dict(business_decision=replacement(s,packet)))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    message,actual=control(s,receipt)
    assert message['op']=='reassignment' and message['terminal_message_id']==s['terminal']['message_id']
    with closing(sqlite3.connect(s['path'])) as db,db:
        request=peer.view(db,s['version'],s['rid']);new_id=request['active_task_id']
        assert new_id!=s['helper_id'] and new_id==message['new_helper_task_id']
        assignee=peer.require_assignee(db,s['version'],s['rid'],new_id)
        assert assignee['parent_origin']==s['base']['parent_origin'] and assignee['parent_task_id'] is None
        helper=dispatch.dispatch(db,s['version'],new_id)
    reply=dict(status='supported',finding='可回答材料身份和设计口径，实际覆盖仍须保留未知。',refs=['dataset'])
    s['outputs'].append(reply);assert s['provider'].role('challenge',helper)==reply
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],new_id,binding=helper['binding'],reply=reply)
        assert peer.view(db,s['version'],s['rid'])['answer']['task_id']==new_id
        packet=owner.prepare(db,s['version'],s['parent_owner'])
    projected=next(item for item in packet['peer_messages'] if item['message_id']==message['message_id'])
    assert set(projected)=={'request_id','message_id','owner_step_binding','message','source_scope'}
    assert projected['source_scope']==dict(materials={},source_versions={})
    assert 'producer_scope' not in projected and 'proof' not in projected
    assert 'peer:'+s['rid'] in packet['materials']
    s['wid']=s['parent_owner']
    final=accept(s,packet,progress('本人结合新承办的实际答复继续明确原题可交付边界。'))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],final)
    with closing(sqlite3.connect(s['path'])) as db:
        assert rejection.replay(db,s['version'],'task_action',s['base']['origin_ticket'])==s['terminal_family']
    assert s['calls']==['owner_work','observer','observer','repair_observer','owner_work','owner_work','challenge','owner_work']


def test_local_unpaid_owner_replacement_cannot_authorize_new_assignee_or_receiving_owner(held_owner_helper):
    s=held_owner_helper
    receipt=accept(s,s['packet'],dict(business_decision=replacement(s,s['packet'])) ,paid=False)
    message,_=control(s,receipt)
    with closing(sqlite3.connect(s['path'])) as db,db:
        request=dispatch.dispatch(db,s['version'],message['new_helper_task_id'])
        packet=owner.prepare(db,s['version'],s['parent_owner'])
    before=list(s['calls'])
    with pytest.raises(ValueError,match='paid'):
        s['provider'].role('challenge',request)
    with pytest.raises(ValueError,match='paid'):
        s['provider'].owner_work(packet,owner.ticket(packet))
    assert s['calls']==before


def test_hidden_paid_stop_has_zero_receiver_scope_even_through_owner_stall_basis(held_owner_helper):
    s=held_owner_helper
    # Real original-owner no_progress before the new control, without changing
    # the frozen Ask or using a local reset as a source of permission.
    stalled_owner=s['wid'];s['wid']=s['parent_owner']
    packet=prepare(s);p=progress('原负责人继续核现有可答范围，仍有未解的职责问题。')
    accept(s,packet,p)
    packet=prepare(s);ticket=owner.ticket(packet);s['outputs'].append(p)
    raw=s['provider'].owner_work(packet,ticket)
    producer=dict(slot='owner_work',ticket=ticket,wire_hash=seal(s['provider']._messages(packet)))
    with closing(sqlite3.connect(s['path'])) as db,db:
        assert owner.receive(db,s['version'],s['wid'],step_binding=packet['binding'],raw=raw,producer=producer)['state']=='no_progress'
    s['wid']=stalled_owner
    ask=dict(ask_role=dict(role='challenge',question='请就这次处置独立复核设计口径的解释边界。',
        decision_use='帮助本人决定原helper是否应停止。',refs=sorted(s['packet']['materials']),continuation=None))
    accept(s,s['packet'],ask)
    with closing(sqlite3.connect(s['path'])) as db,db:
        helper=next(job for job in dispatch.status(db,s['version'])['tasks'].values() if job['kind']=='assistance' and job['task_id']!=s['helper_id'])
        request=dispatch.dispatch(db,s['version'],helper['task_id'])
    marker='SECOND_MATTER_PRIVATE_REVIEW_OPINION'
    reply=dict(status='supported',finding=marker+'：设计意见不能补出实际观测。',refs=['dataset'])
    s['outputs'].append(reply);assert s['provider'].role('challenge',request)==reply
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],helper['task_id'],binding=request['binding'],reply=reply)
    packet=prepare(s)
    hidden_ref='peer:'+helper['request_id'];assert hidden_ref in packet['materials']
    receipt=accept(s,packet,dict(business_decision=dict(action='stop_affected',
        reason=marker+'：保留未证限制，停止原受阻helper。',affected_task_ids=[s['helper_id']])))
    message,actual=control(s,receipt)
    assert message['op']=='disposition' and hidden_ref in actual['input_scope']['materials']
    s['wid']=s['parent_owner'];packet=prepare(s)
    assert packet['stall_context'] is not None
    assert any(item==dict(request_id=s['rid'],message_id=message['message_id']) for item in packet['stall_context']['basis']['messages'])
    projected=next(item for item in packet['peer_messages'] if item['message_id']==message['message_id'])
    assert projected['message']['reason_visibility']=='outside_parent_scope'
    assert projected['message']['decision']==dict(action='stop_affected',affected_task_ids=[s['helper_id']])
    assert projected['source_scope']==dict(materials={},source_versions={})
    assert hidden_ref not in packet['materials'] and marker not in json.dumps(packet,ensure_ascii=False)
    final=accept(s,packet,progress('本人已读有出处的停止事实，继续判断原题的独立工作。'))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],final)
