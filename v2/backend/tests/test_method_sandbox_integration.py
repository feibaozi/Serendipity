"""Explicit, opt-in real container probes; never execute untrusted code on host."""
import os

import pytest


@pytest.fixture
def runtime():
    image = os.environ.get('SERENDIPITY_SANDBOX_TEST_IMAGE')
    if not image:
        pytest.skip('Docker deployment not authorized/ready; no test image selected')
    from app.research_lab.method_sandbox import connect_local_engine
    client = connect_local_engine()
    try:
        yield client, image
    finally:
        client.close()


@pytest.fixture
def sandbox(runtime):
    from app.research_lab.method_sandbox import DockerSandbox
    instance = DockerSandbox(*runtime)
    try:
        yield instance
    finally:
        instance.close()


def test_actual_python_scientific_file_roundtrip_and_private_runtime(sandbox):
    code = """import json, os, socket
import pandas as pd
import numpy, scipy, pyarrow
assert os.getuid() == 1000
pd.DataFrame({'synthetic': [1, 2]}).to_parquet('/workspace/sample.parquet')
assert pd.read_parquet('/workspace/sample.parquet')['synthetic'].tolist() == [1, 2]
try:
    open('/not-writable', 'w')
except OSError:
    pass
else:
    raise AssertionError('Root filesystem is writable')
try:
    socket.create_connection(('1.1.1.1', 443), timeout=0.2)
except OSError:
    pass
else:
    raise AssertionError('External network is reachable')
assert not os.path.exists('/var/run/docker.sock')
assert not os.path.exists('/private/real-inputs')
print('synthetic checks passed')
"""
    assert sandbox.write('/workspace/probe.py', code).error is None
    result = sandbox.execute('python /workspace/probe.py')
    assert result.exit_code == 0, result.output
    assert 'synthetic checks passed' in result.output
    assert sandbox.read('/workspace/probe.py').error is None
    assert sandbox.download_files(['/workspace/sample.parquet'])[0].content[:4] == b'PAR1'


def test_actual_tmpfs_capacity_is_enforced(sandbox):
    result = sandbox.execute("python -c \"open('/tmp/full','wb').write(b'x' * (160 * 1024**2))\"")
    assert result.exit_code != 0
    assert 'No space left on device' in result.output


def test_actual_timeout_stops_container_descendants(sandbox):
    result = sandbox.execute('sleep 60', timeout=1)
    assert result.exit_code == 124
    assert sandbox.execute('echo must-not-run').exit_code != 0


def test_actual_output_overflow_stops_the_instance(runtime):
    from app.research_lab.method_sandbox import DockerSandbox, SandboxLimits
    instance = DockerSandbox(*runtime, limits=SandboxLimits(output_bytes=128))
    try:
        result = instance.execute('python -c "print(\'x\' * 100000)"')
        assert result.truncated and result.exit_code != 0
        assert result.output.startswith('x' * 128)
        assert instance.execute('echo must-not-run').exit_code != 0
    finally:
        instance.close()


def test_actual_memory_budget_kills_only_the_test_program(runtime):
    from app.research_lab.method_sandbox import DockerSandbox, SandboxLimits
    limits = SandboxLimits(memory_bytes=128 * 1024**2, workspace_bytes=16 * 1024**2,
                           temporary_bytes=8 * 1024**2)
    instance = DockerSandbox(*runtime, limits=limits)
    try:
        result = instance.execute('python -c "data = bytearray(512 * 1024**2)"')
        assert result.exit_code == 137, result.output
        events = instance.execute('cat /sys/fs/cgroup/memory.events')
        counts = dict(line.split() for line in events.output.splitlines())
        assert int(counts['oom_kill']) >= 1
    finally:
        instance.close()


def test_actual_process_budget_is_enforced(runtime):
    from app.research_lab.method_sandbox import DockerSandbox, SandboxLimits
    instance = DockerSandbox(*runtime, limits=SandboxLimits(pids=16))
    script = """import subprocess, errno
children = []
try:
    for _ in range(40):
        try:
            children.append(subprocess.Popen(['sleep', '5']))
        except OSError as error:
            assert error.errno == errno.EAGAIN
            assert len(children) < 40
            print('process budget enforced')
            break
    else:
        raise AssertionError('Process limit did not stop spawning')
finally:
    for child in children:
        child.terminate()
    for child in children:
        child.wait()
"""
    try:
        assert instance.write('/workspace/pids.py', script).error is None
        result = instance.execute('python /workspace/pids.py')
        assert result.exit_code == 0, result.output
        assert 'process budget enforced' in result.output
    finally:
        instance.close()


def test_actual_sdk_can_receive_failure_and_edit_the_same_project(sandbox):
    from deepagents import HarnessProfile, GeneralPurposeSubagentProfile, register_harness_profile
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from app.research_lab import method_harness
    profile = 'research_lab:real_container_probe'
    register_harness_profile(profile, HarnessProfile(
        general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        excluded_tools=frozenset({'task'})))
    actions = [
        ('write_file', dict(file_path='/workspace/trial.py', content='assert sum([1, 2]) == 99\n')),
        ('execute', dict(command='python /workspace/trial.py')),
        ('edit_file', dict(file_path='/workspace/trial.py', old_string='== 99', new_string='== 3')),
        ('execute', dict(command='python /workspace/trial.py')),
    ]
    turns = []

    def provider(messages, tools):
        turns.append(messages)
        turn = len(turns)
        if turn == 3:
            assert 'exit code 1' in messages[-1]['content']
            assert 'AssertionError' in messages[-1]['content']
        if turn == 5:
            assert 'exit code 0' in messages[-1]['content']
        calls = []
        if turn <= len(actions):
            name, args = actions[turn - 1]
            calls = [dict(name=name, args=args, id=f'probe-{turn}')]
        return AIMessage(content='Synthetic SDK loop complete' if not calls else '',
            tool_calls=calls, additional_kwargs={'reasoning_content': 'fixed provider reasoning'})

    result = method_harness.run(thread_id='real-container-fixed-provider',
        checkpointer=InMemorySaver(), call_model=provider, tools=[],
        system_prompt='Engineering synthetic probe.', profile=profile, backend=sandbox,
        messages=[{'role': 'user', 'content': 'Run the engineering synthetic fixture'}])
    assert result['messages'][-1].content == 'Synthetic SDK loop complete'
    assert len(turns) == 5


def test_actual_current_workspace_reopens_with_its_files(sandbox):
    from app.research_lab.method_sandbox import DockerSandbox
    assert sandbox.write('/workspace/current.txt', 'current synthetic project').error is None
    reopened = DockerSandbox(sandbox.client, sandbox.image_id, container_id=sandbox.id)
    assert reopened.id == sandbox.id
    assert reopened.download_files(['/workspace/current.txt'])[0].content == b'current synthetic project'
    assert reopened.execute('python -c "print(1)"').exit_code == 0
    # The fixture owns this same container and its two memory volumes.
