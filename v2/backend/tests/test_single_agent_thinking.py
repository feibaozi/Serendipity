import json
import sqlite3
from langgraph.checkpoint.sqlite import SqliteSaver
from app.research_lab import single_agent as agent, method_harness
from app.research_lab.native_method_channel import validate_request


def test_thinking_survives_sdk_tools_and_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kwargs:
        dict(max_output=100, model='deepseek-v4-pro'))
    directory = tmp_path / 'conversation'
    packets = []
    def send(route, packet, output, *, before_send, **kwargs):
        validate_request(packet)
        before_send()
        packets.append(packet)
        number = len(packets)
        if number in (2, 3):
            previous = [message for message in packet['messages'] if message['role'] == 'assistant']
            assert previous[-1]['reasoning_content'] == 'synthetic-' + str(number - 1)
            assert [message['reasoning_content'] for message in previous] == [
                'synthetic-' + str(n) for n in range(1, number)]
        if number < 3:
            return dict(content='', provider_message=dict(reasoning_content='synthetic-' + str(number)),
                tool_calls=[dict(id='note-' + str(number), type='function',
                    function=dict(name='remember', arguments=json.dumps(
                        dict(note='Synthetic research judgment ' + str(number)))))])
        return dict(content='Evidence remains limited.',
            provider_message=dict(reasoning_content='synthetic-3'), tool_calls=[])
    monkeypatch.setattr(agent.model_channel, 'send_once', send)
    assert agent.run(directory, 'Explain the evidence boundary') == 'Evidence remains limited.'
    assert len(packets) == 3
    assert 'synthetic-3' not in (directory / 'current.json').read_text(encoding='utf-8')
    with sqlite3.connect(directory / 'checkpoint.sqlite', check_same_thread=False) as db:
        saved = method_harness.read_completed_checkpoint(
            thread_id=directory.name, checkpointer=SqliteSaver(db), call_model=lambda *args: None,
            tools=agent.research_tools(directory), system_prompt=agent.PROMPT)
    thoughts = [m.additional_kwargs['reasoning_content'] for m in saved['messages'] if m.type == 'ai']
    assert thoughts == ['synthetic-1', 'synthetic-2', 'synthetic-3']
    receipts = [json.loads(path.read_text(encoding='utf-8')) for path in (directory / 'requests').glob('*.json')]
    assert all(receipt['reply']['provider_message']['reasoning_content'] for receipt in receipts)
