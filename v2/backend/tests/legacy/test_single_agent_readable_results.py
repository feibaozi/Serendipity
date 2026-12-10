"""Real container + native Deep Agents tools; invented data, no live model."""
import hashlib
from pathlib import Path

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from test_method_sandbox_integration import runtime


def test_native_tools_read_results_and_context_but_not_prepared_inputs(runtime, tmp_path, monkeypatch):
    from app.research_lab.single_agent_project import Project
    from app.research_lab import method_harness
    from app.research_lab import single_agent_shared as shared
    monkeypatch.setattr(shared, 'ROOT', tmp_path / 'shared')
    client, image = runtime
    directory = tmp_path / 'research'
    (directory / 'datasets' / 'current').mkdir(parents=True)
    (directory / 'outputs' / 'current').mkdir(parents=True)
    source = directory / 'datasets' / 'current' / 'data.csv'
    result = directory / 'outputs' / 'current' / 'result.csv'
    source.write_text('value\n7\n11\n', encoding='utf-8')
    result.write_text('mean\n9.0\n', encoding='utf-8')
    (directory / 'context').mkdir()
    (directory / 'context' / 'catalogue.json').write_text('{"field":"value"}', encoding='utf-8')
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (source, result)}
    project = Project(directory, client, {'image_id': client.images.get(image).id})
    turns = []
    actions = [
        ('read_file', {'file_path': '/results/current/result.csv'}),
        ('execute', {'command': "python -c \"from pathlib import Path; assert not Path('/inputs').exists(); print(Path('/context/catalogue.json').read_text()); print('9.0')\""}),
    ]
    def provider(messages, tools):
        turns.append(messages)
        index = len(turns) - 1
        if index:
            assert '9.0' in str(messages[-1]['content'])
        if index < len(actions):
            name, args = actions[index]
            return AIMessage(content='', tool_calls=[{'id': str(index), 'name': name, 'args': args}])
        return AIMessage(content='Read computed result: 9.0')
    try:
        outcome = method_harness.run(thread_id='read-results', checkpointer=InMemorySaver(),
            call_model=provider, tools=[], system_prompt='Research fixture',
            messages=[{'role': 'user', 'content': 'Read saved results.'}],
            backend=project.backend, profile=method_harness.RESEARCH_PROFILE)
        assert outcome['messages'][-1].content == 'Read computed result: 9.0'
        assert project.backend.download_files(['/results/current/result.csv'])[0].content == result.read_bytes()
        assert project.backend.download_files(['/inputs/current/data.csv'])[0].content is None
        for path in ('/inputs/current/data.csv', '/results/current/result.csv', '/context/catalogue.json'):
            assert project.backend.execute('rm ' + path).exit_code != 0
            assert project.backend.write(path, 'changed').error
            assert project.backend.upload_files([(path, b'changed')])[0].error
        assert project.backend.execute("test ! -e /var/run/docker.sock && test ! -e /requests && test ! -e /source").exit_code == 0
        reopened = Project(directory, client, project.environment)
        assert reopened.backend.id == project.backend.id
        assert before == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in before}
    finally:
        project.dispose()


def test_prepare_tool_returns_schema_without_materializing_or_exposing_real_rows(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.research_lab import single_agent as agent
    from app.research_lab.method_sandbox import SandboxLimits
    from test_single_agent_dataset import selection
    from app.research_lab import single_agent_dataset as data
    import pyarrow as pa
    import pyarrow.parquet as pq
    root = tmp_path / 'source'
    root.mkdir()
    file = root / 'values.parquet'
    pq.write_table(pa.table({'code': [123], 'day': ['2026-01-02'], 'metric': [7.]}), file)
    item = dict(candidate_id='library_' + 'a'*64, dataset_folder='.',
                partitions=[dict(partition=file.name, bytes=file.stat().st_size)])
    monkeypatch.setattr(data.library_metadata, '_source_root', lambda: root)
    monkeypatch.setattr(data.library_metadata, '_build_catalogue', lambda: ({'version': 'fixture'}, [item]))
    monkeypatch.setattr(data, 'materialize', lambda *a, **kw: (_ for _ in ()).throw(AssertionError('No real input copy before approval')))
    project = SimpleNamespace(environment={}, backend=SimpleNamespace(limits=SandboxLimits()))
    tools = {tool.name: tool for tool in agent.research_tools(tmp_path / 'session', project)}
    response = tools['prepare_dataset'].invoke({'inputs': {'bars': selection(item)}})
    assert response['coverage_status'] == 'metadata_prepared_not_observed'
    assert 'paths' not in response and response['answer_computed'] is False
    assert {field['name'] for field in response['schemas']['bars']} == {'object', 'date', 'value'}
    assert not list((tmp_path / 'session/datasets').glob('*-files'))
    assert not list((tmp_path / 'session').glob('execution-*.json'))


def test_current_work_exposes_result_paths_not_preloaded_tables(tmp_path, monkeypatch):
    import json
    from app.research_lab import single_agent_context as context
    monkeypatch.setattr(context, 'current_state', lambda _: dict(phase='delivered', plan_id='p', reviewed=False))
    monkeypatch.setattr(context, 'plan_facts', lambda _: {})
    plan = dict(dataset_handle='d', dataset={'inputs': {'bars': {}, 'limits': {}}})
    (tmp_path / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
    (tmp_path / 'execution-p.json').write_text(json.dumps({'inputs': ['bars', 'limits'],
        'artifacts': [{'path': 'summary.csv'}]}), encoding='utf-8')
    artifacts = context.CurrentWork(tmp_path).results()['execution_results']
    assert artifacts['location'] == '/results/p'
    assert artifacts['files'] == ['summary.csv']
    assert 'input_paths' not in artifacts
    assert artifacts['access'] == 'read_only'
    assert 'values_visible_to_model' not in artifacts


def test_invalid_native_request_never_reserves_a_send(monkeypatch):
    from app.research_lab import model_channel
    from app.news_policy import model_transport
    import pytest
    route = {'max_output': 100}
    monkeypatch.setattr(model_channel, 'configured_route', lambda **k: route)
    monkeypatch.setattr(model_transport, 'settings', lambda: pytest.fail('no account access for invalid packet'))
    with pytest.raises(ValueError, match='native method request'):
        model_channel.send_once(route, {'messages': [], 'tools': []}, None,
            before_send=lambda: pytest.fail('invalid request must not be reserved'),
            build_messages=lambda value: value, native_request=True)


def test_current_work_is_the_only_context_owner_for_long_sessions(tmp_path):
    from test_method_sandbox import build
    from app.research_lab import method_harness
    from app.research_lab.single_agent_context import CurrentWork
    backend, _, _ = build()
    work = CurrentWork(tmp_path)
    work.receive('Current research question')
    calls = []
    def provider(messages, tools):
        calls.append(messages)
        assert messages[-1]['content'] == 'Current research question'
        assert not any(tool['function']['name'] == 'compact_conversation' for tool in tools)
        return AIMessage(content='Current answer')
    try:
        result = method_harness.run(thread_id='long-current-context', checkpointer=InMemorySaver(),
            call_model=provider, tools=[], system_prompt='Research fixture',
            messages=[{'role': 'user', 'content': 'old history '*1000} for _ in range(500)] +
                     [{'role': 'user', 'content': 'Current research question'}],
            backend=backend, profile=method_harness.RESEARCH_PROFILE, select_messages=work.select)
        assert len(calls) == 1
        assert result['messages'][-1].content == 'Current answer'
    finally:
        backend.close()
