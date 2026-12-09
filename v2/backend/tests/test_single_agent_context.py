import json
import pytest
from types import SimpleNamespace
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from app.research_lab.single_agent_context import CurrentWork
from app.research_lab import single_agent as agent


class NoHistoryIteration(list):
    def __iter__(self):
        raise AssertionError('history enumeration')


def cycle(name, result):
    return [AIMessage(content='', tool_calls=[dict(id='one', name=name, args={})]),
            ToolMessage(content=json.dumps(result), tool_call_id='one')]


def test_current_work_does_not_enumerate_old_records(tmp_path):
    work = CurrentWork(tmp_path)
    work.receive('600519 January median and maximum')
    work.receive('Change to March')
    system = SystemMessage(content='read only')
    recent = cycle('catalogue', {'items': [{'candidate_id':'chosen', 'table_label':'Metric'}]})
    short = work.select([system, HumanMessage(content='Change to March'), *recent])
    old = []
    for index in range(100):
        old.extend([HumanMessage(content=f'obsolete revision {index}'),
                    *cycle('catalogue', {'items':[{'candidate_id':str(index)}]})])
    work.tool_turn_start = None  # Compare a separate invocation with a longer checkpoint.
    long = work.select(NoHistoryIteration([system, *old, HumanMessage(content='Change to March'), *recent]))
    assert short == long
    assert '600519' in long[1].content
    assert long[2].content == 'Change to March'
    assert len(work.value['facts']) == 1
    work.tool_turn_start = None
    current = work.select([system, *cycle('catalogue', {'status':'invalid_request'})])
    assert 'catalogue.json' in current[1].content
    assert 'invalid_request' in current[1].content
    with pytest.raises(ValueError, match='incomplete'):
        work.select([system, AIMessage(content='', tool_calls=[
            dict(id='one', name='catalogue', args={}),
            dict(id='two', name='catalogue', args={})]),
            ToolMessage(content='{}', tool_call_id='one')])


def test_unknown_original_request_blocks_send_even_after_context_change(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kwargs: {'max_output': 100, 'model': 'deepseek-v4-pro'})
    monkeypatch.setattr(agent.model_channel, 'send_once', lambda *a,**k: pytest.fail('must not send'))
    directory = tmp_path / 'session'
    (directory / 'requests').mkdir(parents=True)
    (directory / 'requests/old.json').write_text(json.dumps({'state':'unknown'}))
    (directory / 'pending-request.json').write_text(json.dumps({'request':'old'}))
    with pytest.raises(RuntimeError, match='unknown'):
        agent.run(directory,'New question')


def test_new_feedback_uses_current_request(tmp_path):
    work = CurrentWork(tmp_path)
    work.receive('Original')
    work.receive('Revise contradictory plan')
    result = work.select([SystemMessage(content='rules'),
                          AIMessage(content='Old plan ready'),
                          HumanMessage(content='Revise contradictory plan')])
    assert 'Revise contradictory plan' in result[-1].content
    assert all(message.type != 'ai' for message in result)


def test_task_and_note_changes_are_visible_without_history(tmp_path):
    work = CurrentWork(tmp_path)
    work.receive('600519 January')
    tools = {tool.name: tool for tool in agent.research_tools(tmp_path, SimpleNamespace())}
    tools['remember'].invoke({'note': 'Use selected source; calendar unknown',
                              'task': '600519 March median and maximum'})
    work.receive('Explain missing values')
    selected = work.select([HumanMessage(content='Explain missing values')])
    message = selected[0]
    assert 'March median and maximum' in message.content
    assert selected[-1].content == 'Explain missing values'
    assert 'calendar unknown' in str(selected)


def test_normal_sender_only_receives_current_work(tmp_path, monkeypatch):
    from langchain_core.messages import convert_to_openai_messages
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kwargs: {'max_output': 100, 'model': 'deepseek-v4-pro'})
    packets = []
    def send(route, packet, output, *, before_send, **kwargs):
        before_send()
        packets.append(packet)
        return {'provider_message': {'reasoning_content':'synthetic reasoning'}, 'content':'Done', 'tool_calls':[]}
    monkeypatch.setattr(agent.model_channel, 'send_once', send)
    old = []
    for index in range(100):
        old.extend([HumanMessage(content=f'old user requirement {index}'),
                    *cycle('catalogue', {'items':[{'candidate_id':str(index)}]})])
    def harness(**kwargs):
        history = NoHistoryIteration([SystemMessage(content='rules'), *old,
                                      HumanMessage(content='New task')])
        selected = kwargs['select_messages'](history)
        reply = kwargs['call_model'](convert_to_openai_messages(selected), [])
        return {'messages':[reply]}
    monkeypatch.setattr(agent.method_harness, 'run', harness)
    agent.run(tmp_path / 'short', 'New task')
    old.clear()
    agent.run(tmp_path / 'long', 'New task')
    assert packets[0] == packets[1]
    assert len(packets[0]['messages']) == 3
    assert packets[0]['messages'][-1]['content'] == 'New task'


def test_note_survives_failed_trial_then_success_without_extra_note_call(tmp_path):
    attempts = iter([{'status': 'failed'}, {'status': 'passed'}])
    project = SimpleNamespace(trial=lambda *a: next(attempts))
    tools = {tool.name: tool for tool in agent.research_tools(tmp_path, project)}
    work = CurrentWork(tmp_path)
    work.receive('Describe synthetic values')
    args = dict(inputs={'sample': '/workspace/samples/input.parquet'}, note='Testing a proposed median')
    failed = tools['trial_method'].invoke(args)
    work.select(cycle('trial_method', failed))
    assert failed['status'] == 'failed'
    args['note'] = 'Corrected median expectation using the synthetic input'
    passed = tools['trial_method'].invoke(args)
    current = work.select(cycle('trial_method', passed))
    assert passed['status'] == 'passed'
    assert 'Corrected median expectation' in str(current)
    assert json.loads((tmp_path / 'note.json').read_text())['note'] == args['note']
