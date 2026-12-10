import json
from app.research_lab import single_agent as agent


def test_paid_malformed_arguments_are_returned_as_tool_feedback_without_editing(tmp_path,monkeypatch):
    monkeypatch.setattr(agent,'require_runtime',lambda:None)
    monkeypatch.setattr(agent.model_channel,'configured_route',lambda **kw:dict(model='deepseek-flash',max_output=1000))
    args=dict(name='own_method',program=dict(inputs=['x'],steps=[dict(id='out',operation='table_query',operator_version='1',inputs=['x'],parameters=dict(query='SELECT count(*) AS n FROM input_1',columns=[dict(name='n',dtype='number',meaning='count')]))],output='out'))
    malformed=json.dumps(args)+' {}'
    calls=[]
    def send(route,packet,output,*,before_send,**kw):
        before_send();calls.append(json.loads(json.dumps(packet)))
        n=len(calls)
        if n==2:
            assert packet['messages'][-2]['tool_calls'][0]['function']['arguments']==malformed
            assert packet['messages'][-2]['reasoning_content']=='original thinking'
            feedback=json.loads(packet['messages'][-1]['content'])
            assert feedback['error_type']=='invalid_json_arguments' and feedback['executed'] is False
        tool_calls=[] if n==3 else [dict(id='bad' if n==1 else 'fixed',type='function',function=dict(name='save_method',arguments=malformed if n==1 else json.dumps(args)))]
        return dict(provider_message={'reasoning_content':'original thinking'},content='Done' if n==3 else '',tool_calls=tool_calls)
    monkeypatch.setattr(agent.model_channel,'send_once',send)
    directory=tmp_path/'session'
    assert agent.run(directory,'Build a synthetic method')=='Done'
    assert len(calls)==3
    saved=[json.loads(p.read_text(encoding="utf-8")) for p in (directory/'requests').glob('*.json')]
    assert len(saved)==3 and all(x['state']=='returned' for x in saved)
    assert any(x['reply'].get('tool_calls',[{}])[0].get('function',{}).get('arguments')==malformed for x in saved if x['reply']['tool_calls'])
    assert (directory/'methods/own_method.json').exists()



def test_unchanged_bad_arguments_with_new_call_ids_stop_without_blind_retry(tmp_path,monkeypatch):
    import pytest
    monkeypatch.setattr(agent,'require_runtime',lambda:None)
    monkeypatch.setattr(agent.model_channel,'configured_route',lambda **kw:dict(model='deepseek-flash',max_output=1000))
    calls=[]
    def send(route,packet,output,*,before_send,**kw):
        before_send();calls.append(packet)
        assert len(calls)<=2,'unchanged arguments are not progress even with new call ID'
        return dict(provider_message={'reasoning_content':'fixed'},content='',tool_calls=[dict(id='new'+str(len(calls)),type='function',function=dict(name='save_method',arguments='{} {}'))])
    monkeypatch.setattr(agent.model_channel,'send_once',send)
    with pytest.raises(RuntimeError,match='unchanged malformed'):
        agent.run(tmp_path/'session','Define a method')
    assert len(calls)==2
