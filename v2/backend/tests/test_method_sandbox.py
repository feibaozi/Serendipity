"""Offline Docker API contract tests. These do not prove container isolation."""
import io
import tarfile
import threading
from types import SimpleNamespace

import pytest


class Container:
    id = 'synthetic-container'

    def __init__(self):
        self.started = self.killed = self.removed = False
        self.release = threading.Event()
        self.output = [b'synthetic output']
        self.uploads = []

    def start(self):
        self.started = True

    def reload(self):
        pass

    def kill(self):
        self.killed = True
        self.release.set()

    def put_archive(self, path, data):
        if self.root_readonly and path not in self.memory_mounts:
            raise RuntimeError('container rootfs is marked read-only')
        self.uploads.append((path, data))
        return True

    def get_archive(self, path, **kwargs):
        return iter([self.archive]), {}

    def remove(self, force):
        self.removed = force


def build(**limits):
    from app.research_lab.method_sandbox import DockerSandbox, SandboxLimits
    container = Container()
    options = {}
    created_volumes = []
    removed_volumes = []

    def create_volume(**kwargs):
        name = f'private-memory-{len(created_volumes)}'
        volume = SimpleNamespace(name=name, options=kwargs,
                                 attrs={'Driver': kwargs['driver'], 'Options': kwargs['driver_opts'],
                                        'Labels': kwargs['labels']},
                                 remove=lambda: removed_volumes.append(name))
        created_volumes.append(volume)
        return volume

    def create(image, **kwargs):
        options.update(image=image, **kwargs)
        container.root_readonly = kwargs.get('read_only')
        container.memory_mounts = {x['bind'] for x in kwargs.get('volumes', {}).values()}
        container.attrs = {
            'State': {'Running': True},
            'Config': {'Image': image, 'User': kwargs['user'], 'Labels': kwargs.get('labels', {})},
            'HostConfig': {'ReadonlyRootfs': kwargs['read_only'], 'NetworkMode': kwargs['network_mode'],
                           'Privileged': False, 'CapDrop': kwargs['cap_drop'],
                           'SecurityOpt': kwargs['security_opt'], 'IpcMode': kwargs['ipc_mode'],
                           'Memory': kwargs['mem_limit'], 'MemorySwap': kwargs['memswap_limit'],
                           'NanoCpus': kwargs['nano_cpus'], 'PidsLimit': kwargs['pids_limit'],
                           'Binds': [name + ':' + v['bind'] + ':' + v['mode'] for name, v in kwargs['volumes'].items()]},
            'Mounts': [{'Type': 'bind' if value['mode'] == 'ro' else 'volume', 'Name': name,
                        'Destination': value['bind'], 'Source': name, 'RW': value['mode'] != 'ro'}
                       for name, value in kwargs['volumes'].items()],
        }
        return container

    def exec_create(container_id, command, **kwargs):
        container.command = command
        return {'Id': 'command'}

    client = SimpleNamespace(info=lambda: {'OSType': 'linux'},
        images=SimpleNamespace(get=lambda name: SimpleNamespace(id='sha256:fixed')),
        containers=SimpleNamespace(create=create, get=lambda identity: container),
        volumes=SimpleNamespace(create=create_volume, created=created_volumes, removed=removed_volumes,
                                get=lambda name: next(x for x in created_volumes if x.name == name)),
        api=SimpleNamespace(exec_create=exec_create,
            exec_start=lambda *a, **kw: iter(container.output),
            exec_inspect=lambda *a: {'ExitCode': 0}))
    sandbox = DockerSandbox(client, 'local-research-image', limits=SandboxLimits(**limits))
    return sandbox, container, options


def test_linux_runtime_has_no_host_mounts_network_or_privileges():
    sandbox, container, options = build()
    assert container.started and sandbox.id == container.id
    assert options['image'] == 'sha256:fixed'
    assert options['read_only'] and options['network_mode'] == 'none'
    assert options['user'] == '1000:1000'
    assert options['cap_drop'] == ['ALL']
    assert options['security_opt'] == ['no-new-privileges:true']
    assert not {'mounts', 'devices', 'privileged', 'tmpfs'} & options.keys()
    assert {x['bind'] for x in options['volumes'].values()} == {'/workspace', '/tmp'}
    assert set(options['volumes']) == {v.name for v in sandbox.client.volumes.created}
    for volume in sandbox.client.volumes.created:
        assert volume.options['driver'] == 'local'
        assert volume.options['driver_opts']['type'] == 'tmpfs'
        assert volume.options['driver_opts']['device'] == 'tmpfs'
        assert 'size=' in volume.options['driver_opts']['o']
    assert options['memswap_limit'] == options['mem_limit']
    assert options['pids_limit'] > 0 and options['nano_cpus'] > 0
    sandbox.close()
    assert container.removed
    assert set(sandbox.client.volumes.removed) == set(options['volumes'])


def test_container_creation_failure_cleans_up_its_managed_memory_volumes():
    from app.research_lab.method_sandbox import DockerSandbox
    sandbox, _, _ = build()
    client = sandbox.client
    sandbox.close()

    def fail(*args, **kwargs):
        raise RuntimeError('creation failed')

    client.containers.create = fail
    with pytest.raises(RuntimeError, match='creation failed'):
        DockerSandbox(client, 'local-research-image')
    assert len(client.volumes.created) == 4
    assert set(client.volumes.removed) == {v.name for v in client.volumes.created}


def test_current_synthetic_workspace_can_be_reused_without_creating_a_second_container():
    from app.research_lab.method_sandbox import DockerSandbox
    original, container, _ = build()
    client = original.client
    client.containers.create = lambda *a, **kw: pytest.fail('reuse must not create another container')
    resumed = DockerSandbox(client, 'local-research-image', container_id=original.id)
    try:
        assert resumed.id == original.id
        assert resumed.execute('echo current files').exit_code == 0
        assert len(client.volumes.created) == 2
    finally:
        resumed.close()
    assert container.removed


@pytest.mark.parametrize('change', ['readonly', 'image', 'stopped'])
def test_reuse_rejects_changed_or_stopped_workspace_without_deleting_it(change):
    from app.research_lab.method_sandbox import DockerSandbox
    original, container, _ = build()
    if change == 'readonly':
        container.attrs['HostConfig']['ReadonlyRootfs'] = False
    elif change == 'image':
        container.attrs['Config']['Image'] = 'other-image'
    else:
        container.attrs['State']['Running'] = False
    try:
        with pytest.raises(ValueError, match='workspace'):
            DockerSandbox(original.client, 'local-research-image', container_id=original.id)
        assert not container.removed
        assert len(original.client.volumes.created) == 2
    finally:
        original.close()


def test_readonly_public_data_can_be_given_to_agent_tools(tmp_path):
    from app.research_lab.method_sandbox import DockerSandbox
    from app.research_lab import method_harness
    from langgraph.checkpoint.memory import InMemorySaver
    from langchain_core.messages import AIMessage
    original, _, options = build()
    inputs, outputs = tmp_path / 'data', tmp_path / 'results'
    inputs.mkdir(); outputs.mkdir()
    instance = DockerSandbox(original.client, 'local-research-image',
        read_only_inputs=inputs, read_only_results=outputs)
    try:
        assert options['volumes'][str(inputs.resolve())] == {'bind': '/inputs', 'mode': 'ro'}
        assert options['volumes'][str(outputs.resolve())] == {'bind': '/results', 'mode': 'ro'}
        result = method_harness.run(thread_id='public-data', checkpointer=InMemorySaver(),
            call_model=lambda *a: AIMessage(content='ready'), tools=[], system_prompt='Research test',
            messages=[{'role': 'user', 'content': 'hello'}], backend=instance,
            profile=method_harness.RESEARCH_PROFILE)
        assert result['messages'][-1].content == 'ready'
        assert instance.upload_files([('/results/change.txt', b'x')])[0].error
        assert instance.upload_files([('/inputs/change.txt', b'x')])[0].error
        resumed = DockerSandbox(original.client, 'local-research-image', container_id=instance.id,
            read_only_inputs=inputs, read_only_results=outputs)
        assert resumed.id == instance.id
    finally:
        instance.close()
        original.close()


def test_execute_streams_bounded_output_without_host_shell():
    sandbox, container, _ = build(output_bytes=8)
    container.output = [b'12345678', b'overflow']
    result = sandbox.execute('python method.py')
    assert container.command == ['/bin/sh', '-c', 'python method.py']
    assert result.truncated and result.output.startswith('12345678')
    assert container.killed
    assert sandbox.execute('echo again').exit_code != 0
    sandbox.close()


def test_command_timeout_terminates_the_container_not_just_the_caller():
    sandbox, container, _ = build(timeout_seconds=0.03)

    def blocked():
        container.release.wait(2)
        yield b''

    container.output = blocked()
    result = sandbox.execute('sleep 100')
    assert container.killed and result.exit_code == 124
    assert 'timeout' in result.output.lower()
    sandbox.close()


def test_timeout_waits_for_kill_acknowledgement_after_the_stream_closes():
    sandbox, container, _ = build(timeout_seconds=0.01)

    def slow_kill_ack():
        container.killed = True
        container.release.set()
        threading.Event().wait(0.05)

    def blocked():
        container.release.wait(2)
        yield b''

    container.kill = slow_kill_ack
    container.output = blocked()
    try:
        result = sandbox.execute('sleep 100')
        assert result.exit_code == 124
        assert 'unconfirmed' not in result.output
    finally:
        sandbox.close()


def test_file_transfer_cannot_write_outside_private_workspace_or_follow_links():
    sandbox, container, _ = build()
    assert sandbox.upload_files([('/etc/config', b'x')])[0].error
    assert sandbox.upload_files([('/workspace/../escape', b'x')])[0].error
    assert not container.uploads
    assert sandbox.upload_files([('/workspace/method.py', b'print(1)')])[0].error is None
    with tarfile.open(fileobj=io.BytesIO(container.uploads[0][1])) as archive:
        assert archive.getnames() == ['method.py']
        assert archive.extractfile('method.py').read() == b'print(1)'
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w') as archive:
        member = tarfile.TarInfo('method.py')
        member.type = tarfile.SYMTYPE
        member.linkname = '/private/input.parquet'
        archive.addfile(member)
    container.archive = data.getvalue()
    assert sandbox.download_files(['/workspace/method.py'])[0].error
    sandbox.close()


def test_regular_download_and_file_size_budget():
    sandbox, container, _ = build(output_bytes=16)
    content = b'synthetic'
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w') as archive:
        member = tarfile.TarInfo('method.py')
        member.size = len(content)
        archive.addfile(member, io.BytesIO(content))
    container.archive = data.getvalue()
    assert sandbox.download_files(['/workspace/method.py'])[0].content == content
    assert sandbox.upload_files([('/workspace/large', b'x' * 17)])[0].error
    sandbox.close()


def test_invalid_resource_budget_is_rejected_before_creating_container():
    from app.research_lab.method_sandbox import SandboxLimits
    with pytest.raises(ValueError):
        SandboxLimits(memory_bytes=0)


def test_transport_failure_stops_further_commands_without_blind_retry():
    sandbox, container, _ = build()

    def failed_stream(*args, **kwargs):
        raise OSError('private host endpoint')

    sandbox.client.api.exec_start = failed_stream
    result = sandbox.execute('python method.py')
    assert container.killed
    assert result.exit_code != 0
    assert 'private host endpoint' not in result.output
    sandbox.client.api.exec_start = lambda *a, **kw: pytest.fail('must not retry an uncertain command')
    assert sandbox.execute('python method.py').exit_code != 0
    sandbox.close()


def test_nonzero_program_exit_is_not_reported_as_success():
    sandbox, _, _ = build()
    sandbox.client.api.exec_inspect = lambda *args: {'ExitCode': 3}
    assert sandbox.execute('python failing.py').exit_code == 3
    sandbox.close()


def test_failed_container_termination_stays_unknown_and_never_reexecutes():
    sandbox, container, _ = build(output_bytes=1)
    container.output = [b'overflow']

    def unavailable():
        raise OSError('daemon unavailable')

    container.kill = unavailable
    first = sandbox.execute('python method.py')
    second = sandbox.execute('python method.py')
    assert first.exit_code is None and second.exit_code is None
    assert 'unconfirmed' in first.output and 'unconfirmed' in second.output
    sandbox.close()


def test_native_sdk_uses_supplied_sandbox_and_returns_command_failure_without_host_execution():
    from deepagents import HarnessProfile, GeneralPurposeSubagentProfile, register_harness_profile
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from app.research_lab import method_harness

    # Fixed provider + fake Docker API only; the command never actually runs Python.
    profile = 'research_lab:offline_sandbox_contract'
    register_harness_profile(profile, HarnessProfile(
        general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        excluded_tools=frozenset({'task'})))
    sandbox, container, _ = build()
    container.output = [b'Synthetic sample assertion failed']
    sandbox.client.api.exec_inspect = lambda *args: {'ExitCode': 1}
    packets = []

    def provider(messages, tools):
        packets.append(messages)
        assert 'execute' in {tool['function']['name'] for tool in tools}
        turn = len(packets)
        if turn > 1:
            tool = messages[-1]
            assert tool['role'] == 'tool'
            assert tool['tool_call_id'] == f'execute-{turn - 1}'
            assert 'exit code 1' in tool['content'] if turn == 2 else 'exit code 0' in tool['content']
            assert messages[-2]['reasoning_content'] == f'original-{turn - 1}'
        if turn == 2:
            container.output = [b'Synthetic sample passed']
            sandbox.client.api.exec_inspect = lambda *args: {'ExitCode': 0}
        calls = [] if turn == 3 else [dict(name='execute', id=f'execute-{turn}',
                args={'command': f'python /workspace/trial-{turn}.py'})]
        return AIMessage(content='Finished' if turn == 3 else '', tool_calls=calls,
                         additional_kwargs={'reasoning_content': f'original-{turn}'})

    try:
        result = method_harness.run(thread_id='offline-sandbox', checkpointer=InMemorySaver(),
            call_model=provider, tools=[], system_prompt='Use the synthetic workspace.',
            messages=[{'role': 'user', 'content': 'Test a synthetic method'}],
            profile=profile, backend=sandbox)
        assert result['messages'][-1].content == 'Finished'
        assert len(packets) == 3
        assert container.command == ['/bin/sh', '-c', 'python /workspace/trial-2.py']
    finally:
        sandbox.close()


def test_remote_docker_host_is_rejected_before_sdk_connects(monkeypatch):
    import sys
    from app.research_lab import method_sandbox
    monkeypatch.setenv('DOCKER_HOST', 'ssh://remote-engine')
    monkeypatch.setitem(sys.modules, 'docker', SimpleNamespace(
        from_env=lambda **kwargs: pytest.fail('must reject remote endpoint before connecting')))
    with pytest.raises(ValueError, match='local'):
        method_sandbox.connect_local_engine()


@pytest.mark.parametrize('host', [None, 'unix:///var/run/docker.sock',
                                'npipe:////./pipe/dockerDesktopLinuxEngine'])
def test_local_engine_factory_delegates_to_official_sdk(monkeypatch, host):
    import sys
    from app.research_lab import method_sandbox
    if host is None:
        monkeypatch.delenv('DOCKER_HOST', raising=False)
    else:
        monkeypatch.setenv('DOCKER_HOST', host)
    client = object()
    calls = []
    monkeypatch.setitem(sys.modules, 'docker', SimpleNamespace(
        from_env=lambda **kwargs: calls.append(kwargs) or client))
    assert method_sandbox.connect_local_engine() is client
    assert calls == [{}]
