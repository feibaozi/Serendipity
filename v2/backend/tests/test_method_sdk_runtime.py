"""Real SDK graph tests using fixed model responses and actual state writes."""

import pytest


def test_sdk_tool_feedback_files_and_recreated_graph_resume():
    pytest.importorskip('deepagents')
    from langchain_core.messages import AIMessage
    from langchain_core.tools import tool
    from langgraph.checkpoint.memory import InMemorySaver
    from app.research_lab.method_harness import run

    executions = []
    requests = []
    interrupted = False

    @tool
    def trial(value: int) -> dict:
        """Execute an authorized synthetic trial."""
        executions.append(value)
        return {'observed': value * 2}

    def call_model(messages, tools):
        nonlocal interrupted
        requests.append(messages)
        names = {item['function']['name'] for item in tools}
        assert {'trial', 'write_todos', 'write_file', 'read_file'} <= names
        assert not {'execute', 'task'} & names
        replies = [item for item in messages if item['role'] == 'tool']
        if not replies:
            return AIMessage(content='', tool_calls=[{'id': 'write-1', 'name': 'write_file',
                'args': {'file_path': '/method-notes.md', 'content': 'chosen trial'}}])
        if not executions:
            return AIMessage(content='', tool_calls=[{'id': 'trial-1', 'name': 'trial', 'args': {'value': 3}}])
        assert '6' in str(replies[-1]['content'])
        if not interrupted:
            interrupted = True
            raise RuntimeError('pause after persisted trial')
        return AIMessage(content='Trial yielded six. Ready for leader review.')

    checkpoint = InMemorySaver()
    args = dict(thread_id='original-method-task', checkpointer=checkpoint, call_model=call_model,
        tools=[trial], system_prompt='Perform your assigned method task.')
    with pytest.raises(RuntimeError, match='pause after persisted trial'):
        run(**args, messages=[{'role': 'user', 'content': 'Try the synthetic method.'}])
    result = run(**args)
    assert executions == [3]
    assert result['messages'][-1].content == 'Trial yielded six. Ready for leader review.'
    assert '/method-notes.md' in result['files']
    count = len(requests)
    run(**args)
    assert len(requests) == count


def test_unknown_model_receipt_propagates_without_retry():
    pytest.importorskip('deepagents')
    from langgraph.checkpoint.memory import InMemorySaver
    from app.research_lab.method_harness import run

    calls = []

    def unknown(messages, tools):
        calls.append(messages)
        raise RuntimeError('original ticket unknown')

    with pytest.raises(RuntimeError, match='original ticket unknown'):
        run(thread_id='pending-task', checkpointer=InMemorySaver(), call_model=unknown,
            tools=[], system_prompt='Work.', messages=[{'role': 'user', 'content': 'Begin.'}])
    assert len(calls) == 1


def test_sqlite_checkpoint_survives_a_new_python_process(tmp_path):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    import json
    from pathlib import Path
    import subprocess
    import sys

    script = '''
import json, sqlite3, sys
from contextlib import closing
sys.path[:] = json.loads(sys.argv[1])
sys.modules.pop('app', None)
sys.path.insert(0, sys.argv[4])
from app.research_lab.method_harness import run
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite import SqliteSaver
stage = sys.argv[3]
def model(messages, schemas):
    results = [m for m in messages if m['role'] == 'tool']
    if not results:
        return AIMessage(content='', tool_calls=[dict(id='note', name='write_file',
            args=dict(file_path='/notes.md', content='persisted method decision'))])
    if stage == 'interrupt':
        raise RuntimeError('checkpointed interruption')
    return AIMessage(content='Read persisted file result and finish.')
with closing(sqlite3.connect(sys.argv[2], check_same_thread=False)) as db:
    saver = SqliteSaver(db)
    try:
        result = run(thread_id='persistent-method', checkpointer=saver, call_model=model,
            tools=[], system_prompt='Keep task notes.',
            messages=[dict(role='user', content='Begin.')] if stage == 'interrupt' else None)
    except RuntimeError as error:
        assert str(error) == 'checkpointed interruption'
        print('interrupted')
    else:
        assert '/notes.md' in result['files']
        assert result['messages'][-1].content == 'Read persisted file result and finish.'
        print('resumed')
'''
    checkpoint = str(Path(tmp_path) / 'task.sqlite')
    backend = str(Path(__file__).resolve().parents[1])
    first = subprocess.run([sys.executable, '-c', script, json.dumps(sys.path), checkpoint, 'interrupt', backend],
        capture_output=True, text=True, timeout=30)
    assert first.returncode == 0, first.stderr
    assert first.stdout.strip() == 'interrupted'
    second = subprocess.run([sys.executable, '-c', script, json.dumps(sys.path), checkpoint, 'resume', backend],
        capture_output=True, text=True, timeout=30)
    assert second.returncode == 0, second.stderr
    assert second.stdout.strip() == 'resumed'
