import pytest
from langchain_core.messages import HumanMessage, SystemMessage, convert_to_openai_messages
from app.research_lab import single_agent as agent


def test_flash_default_and_explicit_pro_persist_without_changing_thinking(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda *, thinking=False:
        dict(model='deepseek-v4-pro' if thinking else 'deepseek-flash', max_output=100))
    sent = []
    def send(route, packet, output, *, before_send, **kwargs):
        before_send()
        assert packet['extra_body'] == {'thinking': {'type': 'enabled'}}
        assert packet['reasoning_effort'] == 'high'
        sent.append(route['model'])
        return dict(content='Evidence remains limited.', tool_calls=[],
                    provider_message=dict(reasoning_content='synthetic thought'))
    monkeypatch.setattr(agent.model_channel, 'send_once', send)
    def harness(**kwargs):
        messages = kwargs['select_messages']([SystemMessage(content='rules'), HumanMessage(content='Question')])
        reply = kwargs['call_model'](convert_to_openai_messages(messages), [])
        return {'messages': [reply]}
    monkeypatch.setattr(agent.method_harness, 'run', harness)
    agent.run(tmp_path, 'Question')
    agent.run(tmp_path, 'New question', model='deepseek-v4-pro')
    agent.run(tmp_path, 'Another question')
    assert sent == ['deepseek-flash', 'deepseek-v4-pro', 'deepseek-v4-pro']
    with pytest.raises(ValueError, match='Unsupported research model'):
        agent.run(tmp_path, 'Question', model='unapproved-model')
    assert len(sent) == 3
