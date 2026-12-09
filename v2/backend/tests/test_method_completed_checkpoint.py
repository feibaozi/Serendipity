"""Completion reads use actual SDK snapshots and never resume pending work."""
import pytest


def test_completed_checkpoint_read_and_pending_read_have_no_model_or_tool_calls():
    pytest.importorskip('deepagents')
    from langchain_core.messages import AIMessage
    from langchain_core.tools import tool
    from langgraph.checkpoint.memory import InMemorySaver
    from app.research_lab.method_harness import run, read_completed_checkpoint
    calls=[];executions=[]

    @tool
    def scoped_trial(value:int)->dict:
        """Run one fixed synthetic operation."""
        executions.append(value)
        return dict(output=value+1)

    def complete(messages,schemas):
        calls.append('complete')
        if len(calls)==1:
            return AIMessage(content='',tool_calls=[dict(id='trial',name='scoped_trial',args=dict(value=2))])
        return AIMessage(content='Final fixed method reply.')

    saver=InMemorySaver()
    options=dict(thread_id='completed',checkpointer=saver,call_model=complete,tools=[scoped_trial],system_prompt='Work on this assigned method task.')
    run(**options,messages=[dict(role='user',content='Perform the synthetic operation.')])
    assert executions==[2] and calls==['complete','complete']
    before=(list(calls),list(executions))

    def forbidden(*args,**kwargs):
        raise AssertionError('A checkpoint read must not call the model.')

    read_options=dict(options,call_model=forbidden)
    first=read_completed_checkpoint(**read_options)
    second=read_completed_checkpoint(**read_options)
    assert first['messages'][-1].content=='Final fixed method reply.'
    assert second['messages'][-1].content==first['messages'][-1].content
    assert (calls,executions)==before

    def pending(messages,schemas):
        calls.append('pending')
        raise RuntimeError('Fixed persisted interruption before the model result.')
    pending_options=dict(options,thread_id='pending',call_model=pending)
    with pytest.raises(RuntimeError,match='persisted interruption'):
        run(**pending_options,messages=[dict(role='user',content='Begin work.')])
    before=(list(calls),list(executions))
    assert read_completed_checkpoint(**dict(pending_options,call_model=forbidden)) is None
    assert read_completed_checkpoint(**dict(read_options,thread_id='not-created')) is None
    assert (calls,executions)==before

