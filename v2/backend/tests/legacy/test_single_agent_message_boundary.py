"""Exercise selection before the SDK serializes messages for transport."""
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from app.research_lab import method_harness


def test_selection_precedes_openai_conversion(monkeypatch):
    old = HumanMessage(content='obsolete revision')
    current = HumanMessage(content='current question')
    call = AIMessage(content='', tool_calls=[
        dict(name='catalogue', args={}, id='a'),
        dict(name='check_coverage', args={}, id='b')])
    replies = [ToolMessage(content='metadata', tool_call_id='a'),
               ToolMessage(content='coverage', tool_call_id='b')]
    history = [old] * 100 + [current, call, *replies]
    captured = []
    convert = method_harness.convert_to_openai_messages

    def serialize(messages):
        assert not any(message is old for message in messages)
        captured.extend(messages)
        return convert(messages)

    monkeypatch.setattr(method_harness, 'convert_to_openai_messages', serialize)
    model = method_harness.GuardedMethodModel(
        call_model=lambda messages, tools: AIMessage(content='done'),
        select_messages=lambda messages: messages[-4:])
    assert model.invoke(history).content == 'done'
    assert captured == [current, call, *replies]
