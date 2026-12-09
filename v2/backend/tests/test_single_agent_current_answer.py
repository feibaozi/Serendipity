import json
from pathlib import Path
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, convert_to_openai_messages
from app.research_lab import single_agent as agent


def test_normal_followup_uses_current_artifacts_without_history(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kwargs: {'max_output':100, 'model':'deepseek-v4-pro'})
    (tmp_path / 'requests').mkdir()
    (tmp_path / 'requests/old.json').write_text('inaccessible historical reply')
    (tmp_path / 'plan.json').write_text(json.dumps(dict(plan_id='test',
        unit='%', zero_is_valid=True, limitations=['calendar unverified'],
        synthetic_trial=dict(checks={'median':True}, cases={'tied_maximum':False}),
        private_numeric_value=999999)))
    (tmp_path / 'review-test.json').write_text(json.dumps(dict(
        passed=True,checks={'median':True},calendar_verified=False,binding='private-binding')))
    (tmp_path / 'current.json').write_text(json.dumps({'answer':'Current paragraph to edit'}))
    read = Path.read_text
    reads = []
    def guarded(path, *args, **kwargs):
        assert path.name != 'old.json'
        reads.append(path.name)
        return read(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', guarded)
    packets = []
    def send(route, packet, output, *, before_send, **kwargs):
        before_send()
        packets.append(packet)
        return {'provider_message': {'reasoning_content':'synthetic reasoning'}, 'content':'A focused answer', 'tool_calls':[]}
    monkeypatch.setattr(agent.model_channel, 'send_once', send)
    def harness(**kwargs):
        selected = kwargs['select_messages']([
            SystemMessage(content='rules'),
            HumanMessage(content='old text must be inaccessible'),
            HumanMessage(content=kwargs['messages'][0]['content'])])
        return {'messages':[kwargs['call_model'](convert_to_openai_messages(selected), [])]}
    monkeypatch.setattr(agent.method_harness, 'run', harness)
    # Lifecycle checks are tested separately; this captures the ordinary message send boundary.
    monkeypatch.setattr(agent, 'diagnostic', lambda directory: None)
    agent.run(tmp_path, 'What can be confirmed?')
    agent.run(tmp_path, 'Shorten this paragraph to two sentences')
    assert len(packets) == 2
    body = json.dumps(packets)
    assert 'calendar unverified' in body and 'Current paragraph to edit' in body
    assert '999999' not in body and 'private-binding' not in body
    assert 'old text must be inaccessible' not in body
    assert 'current_request' not in body
    assert packets[-1]['messages'][-1]['content'] == 'Shorten this paragraph to two sentences'
    assert 'catalogue' in str(agent.research_tools(tmp_path))


def test_new_evidence_request_can_use_real_sdk_tool_loop(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kwargs: {'max_output':100, 'model':'deepseek-v4-pro'})
    source = tmp_path / 'source'
    (source / '.qdc').mkdir(parents=True)
    (source / '.qdc/marker.json').write_text('{}')
    (source / '数据字典.json').write_text('{}')
    monkeypatch.setattr(agent.library_metadata, '_source_root', lambda: source)
    queries = []
    def discover(*args, **kwargs):
        queries.append(kwargs['query'])
        return dict(items=[], page={}, catalogue_version='synthetic')
    monkeypatch.setattr(agent.library_metadata, 'discover', discover)
    packets = []
    def send(route, packet, output, *, before_send, **kwargs):
        before_send()
        packets.append(packet)
        if len(packets) == 1:
            return dict(provider_message={'reasoning_content': 'synthetic reasoning'}, content='', tool_calls=[dict(id='calendar',type='function',
                function=dict(name='catalogue', arguments='{"query":"calendar"}'))])
        assert any(message.get('role') == 'tool' for message in packet['messages'])
        return dict(provider_message={'reasoning_content': 'synthetic reasoning'}, content='Calendar evidence is unavailable', tool_calls=[])
    monkeypatch.setattr(agent.model_channel, 'send_once', send)
    answer = agent.run(tmp_path / 'session', 'Find independent calendar evidence')
    assert queries == ['calendar']
    assert len(packets) == 2 and 'unavailable' in answer
