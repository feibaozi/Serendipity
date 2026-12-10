"""Owner-parent terminal disposition uses concrete business/notification objects."""
from contextlib import closing
from copy import deepcopy
import sqlite3
import pytest

from app.research_lab import team_owner_work as owner,team_dispatch as dispatch,team_consultation as peer
from app.research_lab import team_action_repair as action,team_rejection as rejection
from app.research_lab import team_stalled_review as stalled,team_stalled_work as stage
from test_team_owner_helper_repair_domain import failed_progress,record_action
from test_team_lead_owner_work import paid


def terminal(db):
    original,tid,_,raw,error=failed_progress(db)
    base,claim,producer=record_action(db,tid,raw,error)
    action.receive(db,'v',tid,packet=claim,raw=dict(hold=True,reason='原办法未解决可答范围。',reopen_when='负责人给出具体职责或办法。'),producer=producer)
    family=rejection.replay(db,'v','task_action',base['origin_ticket'])
    source=dict(stage='task_action',request_binding=base['origin_ticket'],terminal_result_binding=family['result']['binding'],terminal_status='hold')
    return original,tid,base,source


def test_owner_parent_replace_before_publication_notifies_same_owner_and_has_complete_resolution(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        original,tid,base,source=terminal(db)
        assert source in stalled.pending_sources(db,'v')
        selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,'v',wid)
        context=packet['current_business_request']['peer_context']
        assert context['protocol']=='owner_helper_parent_v1' and context['parent_origin']['owner_work_id']==original
        assert packet['minimum_delivery'] is None and dispatch.status(db,'v')['first_reply'] is None
        choice=dict(action='replace_task',reason='由另一职责回应原求助。',new_task=dict(role='challenge',goal='核同一原求助的可答范围。',
            completion_criteria='给出有出处的范围与缺项。',refs=sorted(set(packet['materials'])-{'_question'}),depends_on=[],
            approach='由新承办选择核查路径。',decision_use='回应原负责人已记录的用途。'),redirects=[])
        state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=dict(business_decision=choice),producer=paid(packet))
        assert state['state']=='completed',state
        receipt=owner.require_result(db,'v',wid,packet['binding'])
        notification=stage.complete_owner_notification(db,'v',receipt)
        request=peer.view(db,'v',base['request_id'])
        message=next(item for item in request['messages'] if item['op']=='reassignment')
        assert notification==dict(owner_work_id=original,request_id=base['request_id'],message_id=message['message_id'])
        actual=peer.require_owner_message(db,'v',original,base['request_id'],message['message_id'])
        assert actual['kind']=='owner_control' and actual['source_scope']==dict(materials={},source_versions={})
        assert actual['producer_scope']==actual['proof']['input_scope']
        assert peer.require_terminal_resolution(db,'v',base['request_id'],context['terminal']['message_id']) is not None
        assert peer.pending_owner_terminals(db,'v')==[]
        new_id=request['active_task_id']
        assert new_id!=tid and request['task_id']==tid
        assert dispatch.status(db,'v')['tasks'][new_id]['parent_origin']==base['parent_origin']
        assert not any(row['event']['op']=='peer_reassignment' for row in dispatch._history(db,'v'))
        sent=dispatch.dispatch(db,'v',new_id)
        dispatch.collect(db,'v',new_id,binding=sent['binding'],reply=dict(status='supported',finding='原目录只支持身份说明。',refs=['catalog']))
        assert peer.view(db,'v',base['request_id'])['answer']['task_id']==new_id
        following=owner.prepare(db,'v',original)
        controls=[message for message in following['peer_messages'] if message['message']['op']=='reassignment']
        assert len(controls)==1
        control=controls[0]
        assert set(control)=={'request_id','message_id','owner_step_binding','message','source_scope'}
        assert control['source_scope']==dict(materials={},source_versions={})
        assert not {'source_scope','assignee_scope'} & control['message'].keys()
        assert any(message['message'].get('reply')==peer.view(db,'v',base['request_id'])['answer']['reply'] for message in following['peer_messages'])
        assert 'producer_scope' not in str(following) and "'proof':" not in str(following)


def prepared_disposition(db):
    original,tid,base,source=terminal(db)
    selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
    wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
    packet=owner.prepare(db,'v',wid)
    choice=dict(action='replace_task',reason='按实际原问题改派。',new_task=dict(role='challenge',goal='核原问题。',
        completion_criteria='给出处与缺项。',refs=sorted(set(packet['materials'])-{'_question'}),depends_on=[],
        approach='由新承办选择核查。',decision_use='回应原用途。'),redirects=[])
    return original,tid,base,source,wid,packet,choice


def test_stop_with_wider_owner_opinion_keeps_control_hidden_without_expanding_original_owner(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        original,tid,base,source,wid,first,_=prepared_disposition(db)
        ask=dict(ask_role=dict(role='custodian',question='核当前停滞是否应保留缺口。',decision_use='形成本人具体处置。',refs=sorted(first['materials']),continuation=None))
        owner.receive(db,'v',wid,step_binding=first['binding'],raw=ask,producer=paid(first))
        helper=next((key,job) for key,job in dispatch.status(db,'v')['tasks'].items() if job['kind']=='assistance' and key!=tid)
        sent=dispatch.dispatch(db,'v',helper[0])
        dispatch.collect(db,'v',helper[0],binding=sent['binding'],reply=dict(status='supported',finding='新增意见只用于本停滞裁决。',refs=['catalog']))
        packet=owner.prepare(db,'v',wid)
        extra='peer:'+helper[1]['request_id'];assert extra in packet['materials']
        choice=dict(action='stop_affected',reason='根据仅本裁决见到的同事意见保留缺口。',affected_task_ids=[tid])
        result=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=dict(business_decision=choice),producer=paid(packet))
        assert result['state']=='completed',result
        following=owner.prepare(db,'v',original)
        message=next(m for m in following['peer_messages'] if m['message']['op']=='disposition')
        assert message['message']['reason_visibility']=='outside_parent_scope'
        assert message['message']['decision']==dict(action='stop_affected',affected_task_ids=[tid])
        assert message['source_scope']==dict(materials={},source_versions={}) and extra not in following['materials']
        assert peer.pending_owner_terminals(db,'v')==[]
        assert peer.view(db,'v',base['request_id'])['answer'] is None


def test_half_application_and_missing_parent_notification_cannot_resolve_terminal(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        original,_,base,_,wid,packet,choice=prepared_disposition(db)
        raw=dict(business_decision=choice)
        owner._append(db,'v',wid,dict(op='result',step_binding=packet['binding'],raw=raw,producer=paid(packet),status='accepted'))
        receipt=owner.require_result(db,'v',wid,packet['binding'])
        business=stage.receive_continuation(db,'v',receipt)
        message=next(m for m in peer.view(db,'v',base['request_id'])['messages'] if m['op']=='reassignment')
        terminal_id=packet['current_business_request']['peer_context']['terminal']['message_id']
        assert peer.require_terminal_resolution(db,'v',base['request_id'],terminal_id) is None
        with pytest.raises(ValueError,match='not fully applied'):
            peer.require_owner_message(db,'v',original,base['request_id'],message['message_id'])
        complete=owner.record_application(db,'v',wid,step_binding=packet['binding'],application=dict(kind='business_decision',binding=business))
        assert peer.require_terminal_resolution(db,'v',base['request_id'],terminal_id) is None
        assert peer.require_owner_message(db,'v',original,base['request_id'],message['message_id'])['kind']=='owner_control'
        first=stage.complete_owner_notification(db,'v',complete)
        before=list(db.iterdump())
        assert stage.complete_owner_notification(db,'v',complete)==first and list(db.iterdump())==before
        assert peer.require_terminal_resolution(db,'v',base['request_id'],terminal_id) is not None


def test_failed_notification_rolls_back_replacement_control_and_business_application(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        original,_,_,_,wid,packet,choice=prepared_disposition(db)
        before=list(db.iterdump());notify=owner.record_peer_message
        def fail(db,v,owner_id,*args):
            if owner_id==original:raise RuntimeError('fixed notification interruption')
            return notify(db,v,owner_id,*args)
        monkeypatch.setattr(owner,'record_peer_message',fail)
        with pytest.raises(RuntimeError,match='fixed notification'):
            owner.receive(db,'v',wid,step_binding=packet['binding'],raw=dict(business_decision=choice),producer=paid(packet))
        assert list(db.iterdump())==before
        assert owner.replay(db,'v',wid)['state']=='claimed'


def coordination_parent(db,*,released):
    from app.research_lab import team_coordination as coordination
    from test_team_lead_owner_work import prepared,decision,progress
    from test_team_coordination import decide
    from test_team_coordination_repair import claim as repair_claim
    from test_team_owner_helper_repair_domain import record_action
    lead_id,_,_,_=prepared(db);packet=owner.prepare(db,'v',lead_id)
    first=decision();first['assignments']=[dict(task_ref=key,role='data',goal='核当前材料。',completion_criteria='给出处。',refs=['catalog'],depends_on=[]) for key in ('a','b')]
    owner.receive(db,'v',lead_id,step_binding=packet['binding'],raw=dict(business_decision=first),producer=paid(packet))
    ids={job['task_ref']:key for key,job in dispatch.status(db,'v')['tasks'].items()}
    a=dispatch.dispatch(db,'v',ids['a']);b=dispatch.dispatch(db,'v',ids['b'])
    case=coordination.submit(db,'v',ids['a'],binding=a['binding'],request=dict(kind='dependency',requirement='需负责人统筹当前依赖。',impact='原步骤等待安排。',related_task_ids=[ids['b']],refs=['catalog']))
    original=coordination.prepare(db,'v',case['case_id'])
    bad=decide(dependencies=[dict(task_id=ids['b'],depends_on=[])])
    coordination.receive(db,'v',case['case_id'],binding=original['binding'],raw=bad)
    assert coordination.replay(db,'v',case['case_id'])['status']=='rejected'
    repair,producer=repair_claim(db,case['case_id'],original,bad)
    coordination.receive_repair(db,'v',case['case_id'],packet=repair,raw=dict(hold=True,reason='需实际相关工作。',reopen_when='相关任务有效交件。'),producer=producer)
    family=rejection.replay(db,'v','coordination',original['binding'])
    dispatch.collect(db,'v',ids['b'],binding=b['binding'],reply=dict(observed='目录支持身份说明。',refs=['catalog'],limits=[]))
    work_id=dispatch.status(db,'v')['tasks'][ids['b']]['work_id']
    origin=dict(stage='coordination',case_id=case['case_id'],request_binding=coordination.replay(db,'v',case['case_id'])['request_binding'])
    activation=dict(stage='coordination',request_binding=original['binding'],terminal_result_binding=family['result']['binding'],terminal_status='hold',works=[dict(task_id=ids['b'],work_id=work_id)])
    parent=owner.ensure(db,'v','fixture',origin,activation);packet=owner.prepare(db,'v',parent)
    ask=dict(ask_role=dict(role='observer',question='核具体依赖如何可答。',decision_use='形成原case安排。',refs=sorted(packet['materials']),continuation=None))
    owner.receive(db,'v',parent,step_binding=packet['binding'],raw=ask,producer=paid(packet))
    tid=next(key for key,job in dispatch.status(db,'v')['tasks'].items() if job['kind']=='assistance')
    first_req=dispatch.dispatch(db,'v',tid);value=progress()['task_progress']
    dispatch.checkpoint(db,'v',tid,binding=first_req['binding'],progress=value)
    next_req=dispatch.dispatch(db,'v',tid)
    with pytest.raises(ValueError) as error:dispatch.checkpoint(db,'v',tid,binding=next_req['binding'],progress=value)
    raw=dict(task_progress=value)
    dispatch.collect(db,'v',tid,binding=next_req['binding'],error=str(error.value),rejected_reply=raw)
    base,claim,producer=record_action(db,tid,raw,error.value)
    action.receive(db,'v',tid,packet=claim,raw=dict(hold=True,reason='请负责人选择明确办法。',reopen_when='有实际处置。'),producer=producer)
    family=rejection.replay(db,'v','task_action',base['origin_ticket'])
    source=dict(stage='task_action',request_binding=base['origin_ticket'],terminal_result_binding=family['result']['binding'],terminal_status='hold')
    if released:
        packet=owner.prepare(db,'v',parent)
        owner.receive(db,'v',parent,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        assert owner.replay(db,'v',parent)['state']=='ready'
    selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
    wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
    return parent,ids,tid,wid,owner.prepare(db,'v',wid)


@pytest.mark.parametrize('released',[False,True])
def test_replacement_checks_actual_owner_wait_and_a_later_continue_releases_only_that_edge(tmp_path,released):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        parent,ids,tid,wid,packet=coordination_parent(db,released=released)
        choice=dict(action='replace_task',reason='由其他职责回答当前求助。',new_task=dict(role='challenge',goal='核原依赖安排。',
            completion_criteria='给出可答依据。',refs=sorted(set(packet['materials'])-{'_question'}),depends_on=[ids['a']],
            approach='由承办核其前置。',decision_use='回应原case。'),redirects=[])
        result=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=dict(business_decision=choice),producer=paid(packet))
        if not released:
            assert result['state']=='rejected',result['state']
            assert dispatch.status(db,'v')['tasks'][tid]['state']=='failed'
        else:
            assert result['state']=='completed',result
            row=next(row for row in dispatch._history(db,'v') if row['event']['op']=='assistance_replaced')
            assert row['event']['wait_protocol']=='owner_helper_wait_v1'
            assert any(item['owner_work_id']==parent for item in row['event']['checked_owner_prefixes'])
            assert 'wait_basis' not in row['event']
