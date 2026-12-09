"""User-facing content survives tool calls; old turns and private reasoning do not."""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.research_lab import single_agent as agent


def test_current_reply_keeps_body_before_remember_and_final_tail():
    body = 'Complete current stop explanation. ' * 70
    messages = [HumanMessage(content='old question'), AIMessage(content='OLD ANSWER'),
        HumanMessage(content='current question'),
        AIMessage(content=body, additional_kwargs={'reasoning_content': 'PRIVATE THINKING'},
                  tool_calls=[dict(id='note', name='remember', args={'note': 'PRIVATE TOOL ARGUMENT'})]),
        ToolMessage(content='PRIVATE TOOL RESULT', tool_call_id='note'),
        AIMessage(content='Awaiting your decision.')]
    result = agent.public_reply(messages)
    assert result == body + '\n\nAwaiting your decision.'
    assert 'OLD ANSWER' not in result and 'PRIVATE' not in result


def test_platform_event_starts_its_own_reply_without_replaying_old_plan():
    messages = [HumanMessage(content='initial task'), AIMessage(content='OLD PLAN'),
                SystemMessage(content='execution_completed'), AIMessage(content='Current execution explanation'),
                AIMessage(content='Delivered')]
    assert agent.public_reply(messages) == 'Current execution explanation\n\nDelivered'
