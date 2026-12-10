"""Exact original receipts use their frozen input after renderer changes."""
from copy import deepcopy
import getpass
import json

import pytest

from app.api import research_role_transport as transport
from app.research_lab.model_access import ModelAccess
from app.research_lab.native_method_channel import NativeMethodProtocol
from app.research_lab.planning import canonical, seal
from test_library_metadata_tools import initial_owner, env, lead_start
from test_library_metadata import metadata
from test_team_role_receipt_boundaries import prepare_data
from test_research_lab_dialogue_u2 import ROUTE


@pytest.mark.parametrize('slot',['data','owner_work','method_harness'])
def test_known_reply_reads_frozen_input_and_rejects_wrong_identity(lead_start, monkeypatch, slot):
    s=lead_start
    messages=[dict(role='user',content='A reviewed synthetic original request.')]
    wire=(dict(messages=messages,tools=[dict(type='function',function=dict(name='research_tool',
        parameters=dict(type='object',properties={})))],tool_choice='auto',
        extra_body=dict(thinking=dict(type='disabled')),max_tokens=ROUTE['max_output'])
        if slot=='method_harness' else messages)
    content=json.dumps(dict(done=True))
    expected=dict(content=content,tool_calls=[]) if slot=='method_harness' else dict(done=True)
    calls=[]
    def sender(route,packet,output,*,before_send,**kwargs):
        before_send()
        calls.append('fixed_supplier')
        result=dict(content=content,tool_calls=[],finish_reason='stop',usage=None)
        if slot=='method_harness':
            result['provider_message']=dict(role='assistant',content=content,tool_calls=[])
        return result
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    protocol=NativeMethodProtocol(wire) if slot=='method_harness' else transport._Wire(slot,wire)
    access=ModelAccess(s['workspace'],ROUTE,live_enabled=True,protocol=protocol,
                       chain_id=s['chain'],round_number=1)
    grant=access.authorize(s['project'],wire,approved_by=getpass.getuser(),max_calls=1,
        max_tokens=None,max_cost_micros=None,output_tokens=None,live_authorized=True,external_allowed=True)
    ticket=seal(['fixed-original',s['project'],slot])
    returned=access.invoke(grant,wire,ticket)
    assert returned['status']=='returned',returned
    access.revoke(grant)
    def changed_renderer(*args,**kwargs):
        raise AssertionError('receipt lookup rerendered a historical prompt')
    monkeypatch.setattr(transport._Provider,'_messages',changed_renderer)
    with s['workspace'].connection(readonly=True) as db:
        before=list(db.iterdump())
    assert transport._known_reply(s['root'],s['project'],slot,ticket,s['chain'])==expected
    assert transport._known_reply(s['root'],s['project'],slot,ticket,s['chain'],
                                  expected_wire_hash=seal(wire))==expected
    for bad in (dict(chain='wrong-chain'),dict(expected_wire_hash='wrong-hash')):
        kwargs=dict(chain=s['chain'],**bad) if 'chain' not in bad else bad
        with pytest.raises(ValueError):
            transport._known_reply(s['root'],s['project'],slot,ticket,**kwargs)
    with pytest.raises(ValueError):
        transport._known_reply(s['root'],s['project'],'display',ticket,s['chain'])
    with s['workspace'].connection(readonly=True) as db:
        assert list(db.iterdump())==before
        original=json.loads(db.execute('SELECT result FROM model_receipts WHERE request_key=?',(ticket,)).fetchone()[0])
    for status in ('unknown','rejected'):
        result=deepcopy(original)
        result['status']=status
        with s['workspace'].connection() as db:
            db.execute('UPDATE model_receipts SET result=? WHERE request_key=?',(canonical(result),ticket))
        assert transport._known_reply(s['root'],s['project'],slot,ticket,s['chain']) is None
    with s['workspace'].connection() as db:
        db.execute('UPDATE model_receipts SET result=?,input_document=? WHERE request_key=?',
                   (canonical(original),canonical(['changed-input']),ticket))
    with pytest.raises(ValueError):
        transport._known_reply(s['root'],s['project'],slot,ticket,s['chain'])
    assert calls==['fixed_supplier']


def test_known_owner_step_keeps_original_packet_without_source_reconstruction(initial_owner, monkeypatch):
    s=initial_owner
    packet=s['packet']
    ticket=transport.owner_work_ticket(s['project'],s['version'],packet)
    raw=dict(business_decision=dict(initial_answer='Read synthetic metadata.',minimum_delivery='Explain coverage.',
        assignments=[dict(task_ref='data',role='data',goal='Inspect data.',completion_criteria='Report findings.',
                          refs=['dataset'],depends_on=[],method_delivery=None)]))
    s['outputs'].append(raw)
    assert s['provider'].owner_work(packet,ticket)==raw
    def forbidden(*args,**kwargs):
        raise AssertionError('existing owner reply reconstructed source history')
    monkeypatch.setattr(transport,'_owner_work_projection',forbidden)
    monkeypatch.setattr(transport._Provider,'_messages',forbidden)
    assert s['provider'].known_owner_work(packet,ticket)==raw
    with pytest.raises(ValueError,match='frozen packet'):
        s['provider'].known_owner_work(dict(packet,instruction='A later prompt'),ticket)
    assert s['calls']==['owner_work']


def test_known_role_and_tool_turn_only_read_their_original_records(initial_owner, metadata, monkeypatch):
    from app.api import research_team_tools as tools
    s=initial_owner
    task,packet=prepare_data(s)
    request=dict(tool_request=dict(op='library_metadata'))
    s['outputs'].append(request)
    assert s['provider'].role('data',packet)==request
    result=tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],
                        s['chain'],1,request,turn=0)
    final=dict(observed=None,refs=[],limits=['Only catalogue metadata was checked.'])
    s['outputs'].append(final)
    assert s['provider'].tool_turn('data',packet,0,result)==final
    calls=list(s['calls'])
    def forbidden(*args,**kwargs):
        raise AssertionError('existing role or tool reply entered send projection')
    monkeypatch.setattr(transport._Provider,'_projected',forbidden)
    monkeypatch.setattr(transport._Provider,'_messages',forbidden)
    ticket=transport.task_ticket(s['project'],s['version'],packet)
    assert s['provider'].known_reply('data',ticket,packet)==request
    assert s['provider'].known_tool_reply('data',packet,0,result)==final
    with pytest.raises(ValueError,match='frozen turn'):
        s['provider'].known_tool_reply('data',packet,0,dict(result,reason='Changed later result'))
    with pytest.raises(ValueError):
        s['provider'].known_tool_reply('data',packet,1,result)
    assert s['calls']==calls
