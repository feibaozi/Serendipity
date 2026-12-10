"""Only new dispatches reference identical tool receipts already in their wire."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_team_tools as tools
from app.research_lab import specialist_pilot as pilot, specialist_rounds, team_dispatch as dispatch
from app.research_lab.planning import canonical, seal
from app.research_lab.specialist_skills import prepare_skill_messages
from test_team_dispatch import current_primary, inputs


def scene():
    result=dict(status='available',operation='library_metadata',metadata_only=True,
        formal_execution_authorized=False,items=[dict(candidate_id='synthetic',notes='METADATA_CONTENT_ONCE')])
    binding='a'*64;ref='tool:'+binding
    reply=pilot.peer_packet('data',dict(question_version='v',question='Original question.',
        minimum_delivery='Evidence and limits.',materials={'_question':'Original question.',ref:canonical(result)}))
    packet=prepare_skill_messages(reply)
    packet['tool_receipt_wire_protocol']=tools.TOOL_RECEIPT_WIRE_PROTOCOL
    history=[dict(request=dict(intent=dict(op='library_metadata'),purpose='Inspect synthetic metadata'),
        result=result,result_binding=binding,ref=ref)]
    return packet,reply,history


def test_new_continuation_shows_exact_result_once_with_citable_identity():
    packet,reply,history=scene();original=deepcopy((packet,reply,history))
    wire=tools.messages('data',packet,history,reply_packet=reply)
    text=canonical(wire)
    assert text.count('METADATA_CONTENT_ONCE')==1
    assert json.loads(wire[-2]['content'])==dict(tool_request=dict(op='library_metadata'))
    receipt=json.loads(wire[-1]['content'])
    assert receipt==dict(source_ref=history[0]['ref'],local_tool_receipt_ref=history[0]['ref'],
                         result_hash=seal(history[0]['result']))
    assert history[0]['ref'] in json.loads(wire[1]['content'])['materials']
    assert tools.TOOL_RECEIPT_WIRE_PROTOCOL in wire[0]['content']
    assert (packet,reply,history)==original


def test_unmarked_historical_wire_keeps_both_original_copies():
    packet,reply,history=scene();del packet['tool_receipt_wire_protocol']
    before=tools.messages('data',packet,history,reply_packet=reply)
    assert canonical(before).count('METADATA_CONTENT_ONCE')==2
    assert json.loads(before[-1]['content'])==dict(source_ref=history[0]['ref'],local_tool_receipt=history[0]['result'])
    assert tools.messages('data',deepcopy(packet),deepcopy(history),reply_packet=deepcopy(reply))==before


@pytest.mark.parametrize('fault',['content','source_ref','result_binding','operation','same_ref_request'])
def test_new_wire_refuses_content_or_identity_conflict(fault):
    packet,reply,history=scene()
    if fault=='content':
        history[0]['result']=dict(history[0]['result'],metadata_only=False)
    elif fault=='source_ref':history[0]['ref']='tool:'+'b'*64
    elif fault=='result_binding':history[0]['result_binding']='b'*64
    elif fault=='operation':history[0]['request']['intent']['op']='catalogue_discover'
    else:
        history.append(deepcopy(history[0]));history[-1]['request']['purpose']='Conflicting request identity'
    with pytest.raises(ValueError,match='identity|content'):
        tools.messages('data',packet,history,reply_packet=reply)


def test_missing_material_keeps_the_full_result_without_inventing_a_reference():
    packet,reply,history=scene()
    reply['inputs']['materials'].pop(history[0]['ref'])
    reply['binding']=seal({k:v for k,v in reply.items() if k!='binding'})
    wire=tools.messages('data',packet,history,reply_packet=reply)
    assert json.loads(wire[-1]['content'])['local_tool_receipt']==history[0]['result']
    assert canonical(wire).count('METADATA_CONTENT_ONCE')==1


def test_unknown_protocol_is_rejected_before_any_wire_is_built():
    packet,_,_=scene();packet['tool_receipt_wire_protocol']='unreviewed'
    with pytest.raises(ValueError,match='unknown tool receipt wire protocol'):
        tools.messages('data',packet)


def test_normal_dispatch_seals_protocol_once_and_reuses_its_original_request(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        published=current_primary(db,'p',**inputs())
        task_id=published['task_ids']['data']
        packet=dispatch.dispatch(db,'p',task_id)
        assert packet['tool_receipt_wire_protocol']==tools.TOOL_RECEIPT_WIRE_PROTOCOL
        assert dispatch.dispatch(db,'p',task_id)==packet
        sent=dispatch._sent(dispatch._history(db,'p'),task_id)
        assert sent['request']==packet
        assert tools.messages('data',sent['request'])==tools.messages('data',packet)


def test_normal_registered_tool_source_and_completion_keep_scope_without_model_or_rows(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        published=current_primary(db,'p',**inputs());task_id=published['task_ids']['data']
        request=dispatch.dispatch(db,'p',task_id)
        sent=dispatch._sent(dispatch._history(db,'p'),task_id)
        subject=['role_local_tools','p','data',request['binding']]
        intent=dict(op='library_metadata')
        result=dict(operation='library_metadata',status='available',metadata_only=True,rows_read=0,
            observed_coverage_checked=False,formal_execution_authorized=False,
            items=[dict(candidate_id='synthetic',description='REGISTERED_METADATA_CONTENT_ONCE')])
        # A fixed local fixture supplies a completed tool journal, never a provider or data read.
        tools._append(db,subject,[],dict(op='request',request=dict(intent=intent,purpose='Bound specialist tool check'),intent_hash=seal(intent)))
        result_binding=tools._append(db,subject,specialist_rounds.history(db,subject),dict(op='result',result=result))
        ref=tools.source_ref(intent,result_binding)
        dispatch.ws.add_tool_source(db,published['state']['notebook'],task_id=task_id,role='data',
            request_binding=request['binding'],turn=0,result_binding=result_binding,result=result,
            ref=ref,evidence_kind=tools.evidence_kind(intent,result))
        source=deepcopy(tools.validate_source(db,'p',ref))
        reply=tools.completion_packet(db,'p',sent,0)
        history=tools.consumed_history(db,'p',task_id,request['binding'],0)
        before=deepcopy(reply)
        wire=tools.messages('data',request,history,reply_packet=reply)
        assert canonical(wire).count('REGISTERED_METADATA_CONTENT_ONCE')==1
        assert source['evidence_kind']=='material_reference'
        assert json.loads(json.loads(wire[1]['content'])['materials'][ref])['observed_coverage_checked'] is False
        assert json.loads(wire[-1]['content'])['local_tool_receipt_ref']==ref
        assert reply==before and tools.validate_source(db,'p',ref)==source
        assert tools.consumed_sources(db,'p',task_id,request['binding'],0)[ref]['value']==canonical(result)
