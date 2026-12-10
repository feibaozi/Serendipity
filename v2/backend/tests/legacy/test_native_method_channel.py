"""Native SDK tool calls retain original evidence behind normal model grants."""
from contextlib import contextmanager
from copy import deepcopy
import json
import sys
from types import SimpleNamespace

import pytest

from app.research_lab import model_channel
from app.research_lab.model_access import ModelAccess
from app.research_lab.native_method_channel import NativeMethodProtocol, normalize_response
from app.research_lab.planning import ResearchWorkspace
from test_research_lab_model_access import ROUTE


def packet():
    return dict(messages=[dict(role='system',content='Use the approved native tools.'),dict(role='user',content='Inspect capabilities.')],
        tools=[dict(type='function',function=dict(name='research_method_tool',parameters=dict(type='object',properties={}),description='Controlled tool.'))],
        tool_choice='auto',extra_body=dict(thinking=dict(type='disabled')),max_tokens=ROUTE['max_output'])


def tool_reply():
    message = dict(role='assistant',content=None,tool_calls=[dict(id='call-cap',type='function',
        function=dict(name='research_method_tool',arguments='{"request":{"op":"prototype_capabilities"}}'))])
    return dict(content=message['content'],tool_calls=deepcopy(message['tool_calls']),provider_message=message,
        finish_reason='tool_calls',usage=dict(prompt_tokens=100,completion_tokens=80),model='deepseek-flash',http_status=200)


def access(tmp_path, monkeypatch, reply):
    calls = []
    def send(self, route, body, output, *, before_send):
        self.packet_hash(body)
        before_send()
        calls.append(deepcopy(body))
        if isinstance(reply,Exception):
            raise reply
        return deepcopy(reply)
    monkeypatch.setattr(NativeMethodProtocol,'send',send)
    body = packet()
    workspace = ResearchWorkspace(tmp_path/'w')
    project = workspace.create_project()
    client = ModelAccess(workspace,ROUTE,live_enabled=True,protocol=NativeMethodProtocol(body))
    grant = client.authorize(project,body,approved_by='fixed-engineering-owner',max_calls=1,
        max_tokens=100000,max_cost_micros=1000000,output_tokens=ROUTE['max_output'],
        live_authorized=True,external_allowed=True)
    return client,grant,body,calls


def test_native_tool_outcome_preserves_paid_fields_and_parses_only_argument_strings(tmp_path,monkeypatch):
    reply = tool_reply()
    client,grant,body,calls = access(tmp_path,monkeypatch,reply)
    actual = client.invoke(grant,body,'native-step')
    assert actual['status'] == 'returned' and actual['finish_reason'] == 'tool_calls'
    assert actual['content'] is None and actual['provider_message'] == reply['provider_message']
    assert actual['tool_calls'] == reply['tool_calls']
    assert actual['understanding'] == dict(content=None,tool_calls=reply['tool_calls'])
    assert actual['usage'] == reply['usage'] and actual['cost_micros'] == 340
    normalized = normalize_response(actual['understanding'],body['tools'])
    assert normalized == dict(content='',tool_calls=[dict(id='call-cap',name='research_method_tool',args=dict(request=dict(op='prototype_capabilities')))])
    assert isinstance(actual['tool_calls'][0]['function']['arguments'],str)
    with client.workspace.connection(readonly=True) as db:
        assert json.loads(db.execute('SELECT input_document FROM model_receipts').fetchone()[0]) == body
    assert client.invoke(grant,body,'native-step') == actual and len(calls) == 1


def test_native_unknown_transport_keeps_original_reservation(tmp_path,monkeypatch):
    client,grant,body,calls = access(tmp_path,monkeypatch,TimeoutError('private payload'))
    result = client.invoke(grant,body,'native-unknown')
    assert result['status'] == 'unknown' and result['transport_phase'] == 'transport_authorized'
    assert client.invoke(grant,body,'native-unknown') == result and len(calls) == 1


def test_native_final_content_is_retained_without_an_extra_json_envelope(tmp_path,monkeypatch):
    content = '{"method_delivery":"candidate"}'
    reply = dict(content=content,tool_calls=None,provider_message=dict(role='assistant',content=content,tool_calls=None),
        finish_reason='stop',usage=None)
    client,grant,body,_ = access(tmp_path,monkeypatch,reply)
    actual = client.invoke(grant,body,'native-final')
    assert actual['status'] == 'returned' and actual['content'] == content and actual['finish_reason'] == 'stop'
    assert actual['provider_message'] == reply['provider_message']
    assert actual['understanding'] == dict(content=content,tool_calls=[])


def test_native_truncated_tool_call_keeps_actual_finish_reason(tmp_path,monkeypatch):
    reply = tool_reply()
    reply['finish_reason'] = 'length'
    client,grant,body,_ = access(tmp_path,monkeypatch,reply)
    actual = client.invoke(grant,body,'native-truncated')
    assert actual['status'] == 'rejected' and actual['finish_reason'] == 'length'
    assert actual['provider_message'] == reply['provider_message'] and actual['usage'] == reply['usage']


@pytest.mark.parametrize('change',['tools','messages','thinking','max_tokens'])
def test_native_whole_request_is_frozen_before_reservation(tmp_path,monkeypatch,change):
    client,grant,body,calls = access(tmp_path,monkeypatch,tool_reply())
    if change == 'tools':
        body['tools'][0]['function']['description'] = 'Changed tool.'
    elif change == 'messages':
        body['messages'][1]['content'] = 'Changed task.'
    elif change == 'thinking':
        body['extra_body']['thinking']['type'] = 'enabled'
    else:
        body['max_tokens'] -= 1
    with pytest.raises(ValueError):
        client.invoke(grant,body,'native-changed')
    assert client.ledger(grant) == [] and calls == []


def test_native_bad_tool_arguments_are_rejected_without_rewriting_provider_evidence(tmp_path,monkeypatch):
    reply = tool_reply()
    reply['provider_message']['tool_calls'][0]['function']['arguments'] = '{'
    reply['tool_calls'] = deepcopy(reply['provider_message']['tool_calls'])
    client,grant,body,_ = access(tmp_path,monkeypatch,reply)
    actual = client.invoke(grant,body,'native-bad')
    assert actual['status'] == 'rejected' and actual['error_type'] == 'JSONDecodeError'
    assert actual['finish_reason'] == 'tool_calls' and actual['provider_message'] == reply['provider_message']


def test_native_official_sender_uses_tools_and_existing_account_rotation(monkeypatch):
    from app.news_policy import model_transport
    route = dict(ROUTE,key_env='DEEPSEEK_API_KEY')
    body = packet()
    returned = tool_reply()
    checked, sent, guarded = [], [], []
    @contextmanager
    def lease(*,timeout,excluded):
        yield str(next(index for index in range(2) if str(index) not in excluded))
    class Client:
        def __init__(self,**kwargs):
            assert kwargs['base_url'] == 'https://api.deepseek.com/v1' and kwargs['max_retries'] == 0
            self.chat = SimpleNamespace(completions=SimpleNamespace(with_raw_response=SimpleNamespace(create=self.create)))
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def create(self,**kwargs):
            sent.append(kwargs)
            message = SimpleNamespace(content=None,model_dump=lambda **kwargs:deepcopy(returned['provider_message']))
            response = SimpleNamespace(choices=[SimpleNamespace(message=message,finish_reason='tool_calls')],
                model='deepseek-flash',usage=SimpleNamespace(model_dump=lambda:returned['usage']),_request_id='fixed-native-request')
            return SimpleNamespace(parse=lambda:response,status_code=200)
    monkeypatch.setitem(sys.modules,'openai',SimpleNamespace(OpenAI=Client))
    monkeypatch.setattr(model_channel,'configured_route',lambda:route)
    monkeypatch.setattr(model_transport,'settings',lambda:{'DEEPSEEK_API_KEY':'fixed-first','DEEPSEEK_API_KEY_2':'fixed-second'})
    monkeypatch.setattr(model_transport,'account_pool',lambda *_:SimpleNamespace(lease=lease))
    monkeypatch.setattr(model_channel,'available_account',lambda key:checked.append(key) or key == 'fixed-second')
    result = model_channel.send_once(route,body,None,before_send=lambda:guarded.append(True),
        build_messages=lambda value:value,native_request=True)
    assert checked == ['fixed-first','fixed-second'] and guarded == [True]
    assert len(sent) == 1 and sent[0]['tools'] == body['tools'] and sent[0]['messages'] == body['messages']
    assert sent[0]['extra_body'] == {'thinking':{'type':'disabled'}}
    assert sent[0]['max_tokens'] == route['max_output']
    assert 'response_format' not in sent[0] and route['extra_params']['thinking']['type'] == 'enabled'
    assert result['finish_reason'] == 'tool_calls' and result['provider_message'] == returned['provider_message']
