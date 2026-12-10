"""Persistent specialist-stall decisions use real local journal objects, not billing proof."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_owner_work as owner,team_stalled_review as stalled,team_stalled_work as stage
from app.research_lab import team_dispatch as dispatch,team_action_repair as action,team_rejection as rejection,team_consultation as peer
from test_team_lead_owner_work import prepared,decision,paid,progress
from test_team_dispatch import sample_reply
from app.research_lab.planning import seal,canonical


def terminal(db,*,helper=False,partial=False):
    wid,_,_,_=prepared(db)
    packet=owner.prepare(db,'v',wid)
    raw=decision()
    data=raw['assignments'][0]
    raw['assignments'].append(dict(task_ref='independent' if partial else 'method',role='custodian' if partial else 'method',goal='复核前置材料边界。',completion_criteria='说明可执行与不可执行部分。',refs=['catalog'],depends_on=[] if partial else [data['task_ref']]))
    owner.receive(db,'v',wid,step_binding=packet['binding'],raw=dict(business_decision=raw),producer=paid(packet))
    tasks={job['role']:key for key,job in dispatch.status(db,'v')['tasks'].items()}
    if partial:
        separate=dispatch.dispatch(db,'v',tasks['custodian'])
        dispatch.collect(db,'v',tasks['custodian'],binding=separate['binding'],reply=sample_reply('custodian'))
    sent=dispatch.dispatch(db,'v',tasks['data'])
    target=tasks['data']
    if helper:
        request=peer.submit_task(db,'v',sent['binding'],dict(role='observer',question='核原资料边界。',decision_use='协助父任务判断缺口。',refs=['catalog'],continuation=None))
        target=request['task_id'];sent=dispatch.dispatch(db,'v',target)
    dispatch.checkpoint(db,'v',target,binding=sent['binding'],progress=progress()['task_progress'])
    sent=dispatch.dispatch(db,'v',target)
    with pytest.raises(ValueError) as caught:
        dispatch.checkpoint(db,'v',target,binding=sent['binding'],progress=progress()['task_progress'])
    bad=dict(task_progress=progress()['task_progress'])
    dispatch.collect(db,'v',target,binding=sent['binding'],error=str(caught.value),rejected_reply=bad)
    base=action.base(db,'v',target,project='fixture')
    rejection.record(db,'v','task_action',base['origin_ticket'],raw=bad,errors=rejection.safe_action_errors(base,bad,caught.value),producer=base['origin_producer'],origin=base)
    repair=rejection.prepare(db,'v','task_action',base['origin_ticket'],base_request=base,project='fixture')
    action.receive(db,'v',target,packet=repair,raw=dict(hold=True,reason='需要采用不同核查办法。',reopen_when='有明确新办法或依据。'),
        producer=dict(slot='repair_'+base['role'],ticket=rejection.ticket('fixture',repair),wire_hash='a'*64))
    family=rejection.replay(db,'v','task_action',base['origin_ticket'])
    source=dict(stage='task_action',request_binding=base['origin_ticket'],terminal_result_binding=family['result']['binding'],terminal_status='hold')
    return tasks,source


def replacement(packet,tasks):
    return dict(action='replace_task',reason='对照必要新意见改用可核办法。',new_task=dict(role='data',goal='区分已审口径与未证覆盖。',
        completion_criteria='列出处与保留缺口。',refs=['catalog'],depends_on=[],approach='由承办角色自行设计核验。',decision_use='确定原交付可答范围。'),
        redirects=[dict(task_id=tasks['method'],refs=['catalog'])])


def test_stalled_owner_uses_helper_and_preserves_full_scope_with_narrow_selected_refs(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,source=terminal(db)
        selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        first=owner.prepare(db,'v',wid)
        owner.receive(db,'v',wid,step_binding=first['binding'],raw=progress(),producer=paid(first))
        ask_packet=owner.prepare(db,'v',wid)
        ask=dict(ask_role=dict(role='observer',question='复核可答边界。',decision_use='帮助本人决定具体改派。',refs=sorted(ask_packet['materials']),continuation=None))
        owner.receive(db,'v',wid,step_binding=ask_packet['binding'],raw=ask,producer=paid(ask_packet))
        rid=__import__('app.research_lab.planning',fromlist=['seal']).seal(['v',dict(kind='owner_stage',owner_work_id=wid,step_binding=ask_packet['binding'],stage_origin=ask_packet['stage_origin']),ask['ask_role']])
        request=peer.view(db,'v',rid)
        helper=dispatch.dispatch(db,'v',request['task_id'])
        dispatch.collect(db,'v',request['task_id'],binding=helper['binding'],reply=dict(status='supported',finding='应保留未证覆盖的限制。',refs=['catalog']))
        packet=owner.prepare(db,'v',wid)
        ref='peer:'+rid
        assert ref in packet['materials']
        state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=dict(business_decision=replacement(packet,tasks)),producer=paid(packet))
        assert state['state']=='completed',state
        receipt=owner.require_result(db,'v',wid,packet['binding'])
        actual=stage.require_owner_review(db,'v',selected['activation']['source_binding'],receipt['application']['binding'])
        new_id=dispatch.status(db,'v')['tasks'][tasks['data']]['replaced_by']
        job=dispatch.status(db,'v')['tasks'][new_id]
        assert job['refs']==['catalog'] and job['input_scope']==actual['input_scope']
        request=dispatch.dispatch(db,'v',new_id)
        sent=dispatch._sent(dispatch._history(db,'v'),new_id)
        assert sent['task']['materials']==actual['input_scope']['materials']
        assert ref in sent['task']['item']['scope_refs']
        dispatch.collect(db,'v',new_id,binding=request['binding'],reply=sample_reply('data'))
        method=dispatch.dispatch(db,'v',tasks['method'])
        method_sent=dispatch._sent(dispatch._history(db,'v'),tasks['method'])
        assert ref in method_sent['task']['materials']
        assert stalled.replay(db,'v',source) is None
        assert not any(row['event']['op']=='claim' for row in stalled._history(db,'v',source))


@pytest.mark.parametrize('kind',['stop','replace'])
def test_task_parent_helper_owner_decision_remains_a_control_message_not_an_observation(tmp_path,kind):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,source=terminal(db,helper=True)
        failed=stalled._family(db,'v',source)['origin']
        selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,'v',wid)
        choice=(dict(action='stop_affected',reason='保留原缺口并由父任务决定后续。',affected_task_ids=[failed['task_id']]) if kind=='stop'
            else dict(action='replace_task',reason='改由另一职责复核原求助。',new_task=dict(role='challenge',goal='复核原求助边界。',
                completion_criteria='给出处与限制。',refs=['catalog'],depends_on=[],approach='由新承办选择合适核查。',decision_use='回应原求助。'),redirects=[]))
        state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=dict(business_decision=choice),producer=paid(packet))
        assert state['state']=='completed',state
        request=peer.view(db,'v',failed['request_id'])
        message=request['messages'][-1]
        assert message['effective_origin']=='owner_work' and message['source_binding']==selected['activation']['source_binding']
        control=dispatch.status(db,'v')['tasks'][tasks['data']]['peer_messages'][failed['request_id']][-1]
        assert control['op'] in ('peer_disposition','peer_reassignment')
        assert control['ref'] is None and control['reply'] is None and control['work_id'] is None
        assert 'peer:'+failed['request_id'] not in dispatch.ws.view(db,dispatch.status(db,'v')['notebook'])['sources']
        if kind=='replace':
            new=dispatch.status(db,'v')['tasks'][failed['task_id']]['replaced_by']
            assert peer.require_assignee(db,'v',failed['request_id'],new)['creator']['effective_origin']=='owner_work'
            sent=dispatch.dispatch(db,'v',new)
            dispatch.collect(db,'v',new,binding=sent['binding'],reply=dict(status='supported',finding='原求助范围只能支持口径核对。',refs=['catalog']))
            assert peer.view(db,'v',failed['request_id'])['answer']['task_id']==new
        else:
            assert peer.require_disposition(db,'v',failed['request_id'],message['message_id'])==message


def test_each_business_snapshot_is_exact_and_independent_head_does_not_change_episode(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,source=terminal(db)
        selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        first=owner.prepare(db,'v',wid)
        owner.receive(db,'v',wid,step_binding=first['binding'],raw=progress(),producer=paid(first))
        askpacket=owner.prepare(db,'v',wid)
        ask=dict(ask_role=dict(role='observer',question='核需要哪些角色意见。',decision_use='决定后续怎样处理。',refs=['catalog'],continuation=None))
        owner.receive(db,'v',wid,step_binding=askpacket['binding'],raw=ask,producer=paid(askpacket))
        assert stage.require_business_request(db,'v',first['stage_origin'],first['current_business_request'],current=False)
        assert stage.select_episode(db,'v','fixture',source,legacy_debt=[])==selected
        altered=deepcopy(first['current_business_request']);altered['tasks'].pop()
        with pytest.raises(ValueError,match='exact actual source snapshot'):
            stage.require_business_request(db,'v',first['stage_origin'],altered,current=False)


def test_half_applied_owner_replacement_is_not_a_public_successor_or_scope_grant(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,source=terminal(db)
        selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,'v',wid)
        raw=dict(business_decision=replacement(packet,tasks))
        owner._append(db,'v',wid,dict(op='result',step_binding=packet['binding'],raw=raw,producer=paid(packet),status='accepted'))
        receipt=owner.require_result(db,'v',wid,packet['binding'])
        business=stage.receive_continuation(db,'v',receipt)
        successor=dispatch.status(db,'v')['tasks'][tasks['data']]['replaced_by']
        for task_id in (successor,tasks['method']):
            with pytest.raises(ValueError,match='not fully applied'):
                dispatch.require_input_scope(db,'v',task_id)
        with pytest.raises(ValueError,match='not fully applied'):
            dispatch.require_successor(db,'v',successor)
        assert stage.require_application_target(db,'v',receipt,business)['binding']==business
        owner.record_application(db,'v',wid,step_binding=packet['binding'],application=dict(kind='business_decision',binding=business))
        assert dispatch.require_successor(db,'v',successor)
        assert dispatch.require_input_scope(db,'v',tasks['method'])


def test_pending_stalled_owner_cannot_become_a_summary_until_actual_stop_is_fully_applied(tmp_path):
    from app.research_lab import team_dispatch_summary as summary
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,source=terminal(db)
        selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,'v',wid)
        assert not summary.facts(db,'v')['eligible']
        decision=dict(action='stop_affected',reason='保留实际缺口，停止本分支。',affected_task_ids=[tasks['data'],tasks['method']])
        owner._append(db,'v',wid,dict(op='result',step_binding=packet['binding'],raw=dict(business_decision=decision),producer=paid(packet),status='accepted'))
        receipt=owner.require_result(db,'v',wid,packet['binding'])
        business=stage.receive_continuation(db,'v',receipt)
        with pytest.raises(ValueError,match='not fully applied'):
            summary.facts(db,'v')
        owner.record_application(db,'v',wid,step_binding=packet['binding'],application=dict(kind='business_decision',binding=business))
        facts=summary.facts(db,'v')
        assert facts['eligible']
        actual,=facts['evidence']['stalled_reviews']
        assert actual['effective_origin']=='owner_work' and 'claim_binding' not in actual
        assert actual['input_scope']==owner.require_input_scope(db,'v',packet)


def test_stalled_invalid_structures_have_safe_objective_signatures(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,source=terminal(db)
        selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,'v',wid)
        errors=dict(issues=[dict(path=['business_decision','new_task','refs'],rule='schema_validation')])
        values=[]
        for bad in ({'private':'one'},['different'],{'private':'another'}):
            value=dict(action='replace_task',new_task=dict(role=bad,refs=[bad],depends_on=[bad]),redirects=[dict(task_id=bad,refs=[bad])])
            values.append(stage.signature(packet,value,errors))
        assert values[0]==values[1]==values[2]


def test_failed_plus_independent_work_still_waits_for_the_real_stalled_owner(tmp_path):
    from app.research_lab import team_dispatch_summary as summary
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,source=terminal(db,partial=True)
        assert dispatch.status(db,'v')['state']=='awaiting_summary'
        assert {job['state'] for job in dispatch.status(db,'v')['tasks'].values()}=={'failed','returned'}
        selected=stage.select_episode(db,'v','fixture',source,legacy_debt=[])
        wid=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        assert not summary.facts(db,'v')['eligible']
        packet=owner.prepare(db,'v',wid)
        assert not summary.facts(db,'v')['eligible']
        state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        same=owner.prepare(db,'v',wid)
        state=owner.receive(db,'v',wid,step_binding=same['binding'],raw=progress(),producer=paid(same))
        assert state['state']=='no_progress' and not summary.facts(db,'v')['eligible']
        pause=owner.prepare(db,'v',wid)
        raw=dict(stall_disposition=dict(action='pause',reason='保留独立工作，待原问题明确不同办法。',known=[],gaps=['原分支未处置。'],
            attempted_steps=[item['step_binding'] for item in pause['stall_context']['known_steps']],reopen_when='出现具体新办法。',wait_for=None,user_need=None))
        state=owner.receive(db,'v',wid,step_binding=pause['binding'],raw=raw,producer=paid(pause))
        assert state['state']=='paused' and not summary.facts(db,'v')['eligible']
        assert dispatch.status(db,'v')['tasks'][tasks['custodian']]['state']=='returned'


def test_settled_original_seven_receipts_are_not_reasked_through_new_owner_capture(tmp_path):
    from stalled_owner_fixture import unpack
    work=tmp_path/'source';manifest=unpack(work)
    path=work/('team-review-'+manifest['version']+'.sqlite')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        original=stalled.replay(db,manifest['version'],manifest['source'])
        assert original['status']=='accepted' and original['application'] is not None
        with pytest.raises(ValueError,match='settled legacy'):
            stalled.require_legacy_debt(db,manifest['version'],manifest['source'],[])
