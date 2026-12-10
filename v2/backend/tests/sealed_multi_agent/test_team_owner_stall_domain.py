"""Stall matter facts remain in the original owner journal; no provider claims."""
from copy import deepcopy
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_owner_stall as stall
from app.research_lab.planning import seal
from app.research_lab import team_owner_work as owner,team_dispatch as dispatch
from test_team_lead_owner_work import prepared,paid,progress


def test_pure_open_keeps_the_actual_owner_np_source_without_central_state_changes():
    wid='a'*64; step='b'*64; result='c'*64
    state=dict(owner_work_id=wid,version='v',state='no_progress',stall=None,
               steps=[dict(packet=dict(binding=step),result_binding=result,status='no_progress',safe_errors={'issues':[]})])
    before=deepcopy(state)
    source=dict(owner_work_id=wid,step_binding=step,result_binding=result)
    event=dict(op='stall_open',case_id=seal(['v',wid,result]),source=source)
    stall.replay_event(state,dict(binding='d'*64,event=event))
    assert state['stall']['source']==source
    assert {key:value for key,value in state.items() if key!='stall'}=={key:value for key,value in before.items() if key!='stall'}


def initial_np(db):
    wid,_,_,_=prepared(db)
    packet=owner.prepare(db,'v',wid)
    first=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
    duplicate=owner.prepare(db,'v',wid)
    state=owner.receive(db,'v',wid,step_binding=duplicate['binding'],raw=progress(),producer=paid(duplicate))
    assert state['state']=='no_progress'
    return wid,packet,duplicate,state


def pause(packet,*,action='pause'):
    return dict(stall_disposition=dict(action=action,reason='已审材料不足以完成当前具体交付，先保留缺口。',known=[],
        gaps=['还需可核证据。'],attempted_steps=[item['step_binding'] for item in packet['stall_context']['known_steps']],
        reopen_when='有相关真实回信或角色明确新办法。',wait_for=None,user_need=None))


def test_actual_np_source_registers_a_real_matter_and_read_without_fabricating_work(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,_,np,state=initial_np(db)
        choice=stall.candidate(db,'v',state)
        context=stall.prepare_context(db,'v',state)
        assert context['source']==choice['source']
        assert context['source']['step_binding']==np['binding']
        events=owner.history(db,'v',wid)
        assert events[-2]['event']['op']=='stall_open' and events[-1]['binding']==context['read_binding']
        with pytest.raises(ValueError,match='following owner claim'):
            stall.require_stall(db,'v',wid,choice['case_id'])
        assert context['basis']['works']==[] and dispatch.status(db,'v')['tasks']=={}


def test_no_new_work_allows_same_matter_b_then_c_and_real_prepublication_pause(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,_,root_np,state=initial_np(db)
        choice=stall.candidate(db,'v',state)
        assert choice is not None and choice['basis']['works']==[]
        packet=owner.prepare(db,'v',wid)
        context=packet['stall_context'];case=context['case_id']
        assert context['source']['step_binding']==root_np['binding']
        assert packet['minimum_delivery'] is None and dispatch.status(db,'v')['tasks']=={}
        method_b=progress()
        method_b['task_progress'].update(summary='改用办法B核摘要范围。',approach='B：先核定义再列未决。',decision_use='判断是否能交原阶段。')
        state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=method_b,producer=paid(packet))
        assert state['state']=='ready'
        duplicate=owner.prepare(db,'v',wid)
        assert duplicate['stall_context']['read_binding']==context['read_binding']
        state=owner.receive(db,'v',wid,step_binding=duplicate['binding'],raw=method_b,producer=paid(duplicate))
        assert state['state']=='no_progress'
        again=owner.prepare(db,'v',wid)
        assert again['stall_context']['case_id']==case
        assert again['stall_context']['source']==context['source']
        assert again['parent_step_binding']==state['steps'][-1]['result_binding']
        assert any(item['step_binding']==packet['binding'] for item in again['stall_context']['basis']['proposals'])
        assert again['stall_context']['read_binding']!=context['read_binding']
        state=owner.receive(db,'v',wid,step_binding=again['binding'],raw=pause(again),producer=paid(again))
        assert state['state']=='paused',state
        actual=stall.require_disposition(db,'v',wid,again['binding'])
        assert actual['receipt']['application']==dict(kind='stall_disposition',binding=actual['row']['binding'])
        assert dispatch.status(db,'v')['phase']=='preparing' and dispatch.status(db,'v')['tasks']=={}
        assert stall.candidate(db,'v',state) is None
        assert len([r for r in owner.history(db,'v',wid) if r['event']['op']=='stall_open'])==1
        assert stall.require_context(db,'v',packet)==context


def test_disposition_schema_and_parser_only_use_actual_context_and_known_sources(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,old,_,_=initial_np(db)
        with pytest.raises(ValueError):
            stall.parse_disposition(old,{'stall_disposition':{}})
        packet=owner.prepare(db,'v',wid)
        schema=stall.disposition_schema(packet['stall_context'],packet['materials'])
        assert schema['$defs']['OwnerDisposition']['properties']['action']['enum']==['pause','exit_brief']
        assert stall.parse_disposition(packet,pause(packet))['wait_for'] is None
        invalid=pause(packet);invalid['stall_disposition']['attempted_steps']=['invented']
        with pytest.raises(ValueError,match='actual known steps'):
            stall.parse_disposition(packet,invalid)
        invalid=pause(packet);invalid['stall_disposition']['known']=[dict(text='Invalid source.',refs=['private'])]
        with pytest.raises(ValueError,match='actual complete input'):
            stall.parse_disposition(packet,invalid)


def test_same_bad_business_without_a_new_proposal_does_not_make_a_recursive_case(tmp_path):
    from test_team_lead_owner_work import decision
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,_,_,_=initial_np(db)
        packet=owner.prepare(db,'v',wid)
        case=packet['stall_context']['case_id']
        raw=dict(business_decision=decision(refs=['not-approved']))
        state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert state['state']=='rejected'
        retry=owner.prepare(db,'v',wid)
        state=owner.receive(db,'v',wid,step_binding=retry['binding'],raw=raw,producer=paid(retry))
        assert state['state']=='no_progress'
        assert state['stall']['case_id']==case and stall.candidate(db,'v',state) is None
        with pytest.raises(ValueError,match='no runnable'):
            owner.prepare(db,'v',wid)
        assert len([row for row in owner.history(db,'v',wid) if row['event']['op']=='stall_open'])==1


def test_pause_does_not_consume_a_real_helper_message_that_arrives_after_its_packet(tmp_path):
    from app.research_lab import team_consultation as peer
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,_,_,_=prepared(db)
        initial=owner.prepare(db,'v',wid)
        ask=dict(ask_role=dict(role='observer',question='核合成口径边界。',decision_use='帮助负责人决定范围。',
            refs=['catalog'],continuation=progress()['task_progress']))
        state=owner.receive(db,'v',wid,step_binding=initial['binding'],raw=ask,producer=paid(initial))
        request_id=seal(['v',dict(kind='owner_stage',owner_work_id=wid,step_binding=initial['binding'],stage_origin=initial['stage_origin']),ask['ask_role']])
        request=peer.view(db,'v',request_id)
        helper=dispatch.dispatch(db,'v',request['task_id'])
        for _ in range(2):
            packet=owner.prepare(db,'v',wid)
            state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        assert state['state']=='no_progress'
        pending_pause=owner.prepare(db,'v',wid)
        original_context=deepcopy(pending_pause['stall_context'])
        assert original_context['basis']['messages']==[] and original_context['basis']['works']==[]
        # This callback is real domain completion, deliberately after the pause packet.
        dispatch.collect(db,'v',request['task_id'],binding=helper['binding'],
            reply=dict(status='supported',finding='合成目录只给解释范围。',refs=['catalog']))
        message=peer.view(db,'v',request_id)['answer']['message_id']
        raw=pause(pending_pause)
        raw['stall_disposition']['wait_for']=dict(kind='peer',request_id=request_id)
        state=owner.receive(db,'v',wid,step_binding=pending_pause['binding'],raw=raw,producer=paid(pending_pause))
        assert state['state']=='paused',state
        actual=stall.require_disposition(db,'v',wid,pending_pause['binding'])
        assert actual['row']['event']['consumed_basis']['messages']==[]
        next_choice=stall.candidate(db,'v',state)
        assert next_choice['case_id']==original_context['case_id']
        assert next_choice['basis']['messages']==[dict(request_id=request_id,message_id=message)]
        following=owner.prepare(db,'v',wid)
        assert following['stall_context']['case_id']==original_context['case_id']
        assert following['stall_context']['basis']['messages']==[dict(request_id=request_id,message_id=message)]
        assert stall.require_context(db,'v',pending_pause)==original_context
        assert stall.require_disposition(db,'v',wid,pending_pause['binding'])==actual


def test_malformed_wait_identity_is_a_stable_rejection_signature_instead_of_a_technical_crash():
    packet=dict(materials={'catalog':'Approved synthetic scope.'},stall_context=dict(
        known_steps=[dict(step_binding='known')],wait_requests=[dict(request_id='own')]))
    errors=dict(issues=[dict(path=['stall_disposition','wait_for','request_id'],rule='schema_validation')])
    signatures=[]
    for invalid in ({'private':'first'},['second'],{'private':'changed'}):
        value=dict(action='pause',attempted_steps=['known'],known=[],wait_for=dict(kind='peer',request_id=invalid))
        signatures.append(stall.signature(packet,value,errors))
    assert signatures[0]==signatures[1]==signatures[2]
    assert signatures[0]['wait_for']==dict(kind='peer',request_id='<invalid>')
