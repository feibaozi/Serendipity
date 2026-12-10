"""Actual isolated fixed workers at resource and publication boundaries."""
import json
from copy import deepcopy
from pathlib import Path

import psutil
import pytest
import pywintypes
import win32job

from app.research_lab import prototype_runner as runner
from test_team_prototype_runner import sample


def capture_children(monkeypatch, *, spy_stdin=False):
    children, writes = [], []
    actual = runner.subprocess.Popen

    class InputSpy:
        def __init__(self, pipe):
            self.pipe = pipe

        def write(self, value):
            writes.append(value)
            return self.pipe.write(value)

        def __getattr__(self, name):
            return getattr(self.pipe, name)

    def launch(*args, **kwargs):
        child = actual(*args, **kwargs)
        children.append(child)
        if spy_stdin:
            child.stdin = InputSpy(child.stdin)
        return child

    monkeypatch.setattr(runner.subprocess, 'Popen', launch)
    return children, writes


def test_job_assignment_denial_is_known_failed_and_never_opens_go(tmp_path, monkeypatch):
    children, writes = capture_children(monkeypatch, spy_stdin=True)

    def deny(job, process):
        raise pywintypes.error(5, 'AssignProcessToJobObject', 'Controlled known host denial')

    monkeypatch.setattr(win32job, 'AssignProcessToJobObject', deny)
    directory = tmp_path / 'denied'
    try:
        result = runner.run(directory, sample())
    finally:
        assert len(children) == 1 and children[0].poll() is not None
        assert writes == [] and (directory / 'worker-output.json').read_bytes() == b''
        if children[0].stdin is not None and not children[0].stdin.closed:
            children[0].stdin.close()
    assert result['status'] == 'failed' and result['result'] is None
    assert runner.read(directory, sample()) == result
    assert runner.run(directory, sample()) == result and len(children) == 1


def test_process_exit_before_resource_observer_keeps_verified_output(tmp_path, monkeypatch):
    children, _ = capture_children(monkeypatch)

    def exited_before_observation(pid):
        child, = children
        assert child.pid == pid
        assert child.wait(timeout=20) == 0
        raise psutil.NoSuchProcess(pid, msg='Controlled normal exit before resource observer')

    monkeypatch.setattr(psutil, 'Process', exited_before_observation)
    result = runner.run(tmp_path / 'observation-race', sample())
    assert result['status'] == 'succeeded' and result['result']['status'] == 'matched'
    assert result['usage']['peak_memory_bytes'] is None
    assert children[0].poll() == 0


@pytest.mark.parametrize('limit', ['time', 'memory', 'output'])
def test_actual_worker_resource_failure_is_terminal_without_relaunch(tmp_path, monkeypatch, limit):
    children, _ = capture_children(monkeypatch)
    memory_configuration = []
    if limit == 'time':
        monkeypatch.setattr(runner, 'TIMEOUT_SECONDS', .001)
    elif limit == 'memory':
        monkeypatch.setattr(runner, 'MEMORY_BYTES', 32 * 1024**2)
        actual_set = win32job.SetInformationJobObject

        def set_memory_boundary(job, info_class, value):
            actual_set(job, info_class, value)
            memory_configuration.append(win32job.QueryInformationJobObject(job, info_class))

        monkeypatch.setattr(win32job, 'SetInformationJobObject', set_memory_boundary)
    else:
        monkeypatch.setattr(runner.prototype, 'MAX_RECEIPT_BYTES', 1)
    directory = tmp_path / limit
    result = runner.run(directory, sample())
    assert result['status'] == 'failed' and result['result'] is None
    assert result['usage']['elapsed_ms'] > 0 and len(children) == 1
    assert children[0].poll() is not None
    if limit == 'memory':
        configuration, = memory_configuration
        assert configuration['ProcessMemoryLimit'] == 32 * 1024**2
        assert configuration['BasicLimitInformation']['LimitFlags'] & win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY
    assert runner.run(directory, sample()) == result and len(children) == 1


def test_published_output_before_attempt_terminal_is_recovered_without_child(tmp_path, monkeypatch):
    children, _ = capture_children(monkeypatch)
    write_json = runner.write_json

    def stop_before_attempt_terminal(path, value):
        if Path(path).name == 'attempt.json' and value['status'] == 'succeeded':
            raise SystemExit('Controlled host exit after original result publication')
        return write_json(path, value)

    monkeypatch.setattr(runner, 'write_json', stop_before_attempt_terminal)
    directory = tmp_path / 'published-before-terminal'
    with pytest.raises(SystemExit, match='original result publication'):
        runner.run(directory, sample())
    assert json.loads((directory / 'attempt.json').read_text(encoding='utf-8'))['status'] == 'claimed'
    assert (directory / 'result.json').is_file()
    result = runner.read(directory, sample())
    assert result['status'] == 'succeeded' and result['result']['status'] == 'matched'
    assert runner.run(directory, sample()) == result and len(children) == 1


def test_raw_worker_output_without_publication_stays_pending_without_relaunch(tmp_path, monkeypatch):
    children, _ = capture_children(monkeypatch)
    write_json = runner.write_json

    def stop_before_result_publication(path, value):
        if Path(path).name == 'result.json':
            raise SystemExit('Controlled exit before original result publication')
        return write_json(path, value)

    monkeypatch.setattr(runner, 'write_json', stop_before_result_publication)
    directory = tmp_path / 'raw-output-only'
    with pytest.raises(SystemExit, match='before original result publication'):
        runner.run(directory, sample())
    assert json.loads((directory / 'worker-output.json').read_text(encoding='utf-8'))['status'] == 'matched'
    assert not (directory / 'result.json').exists() and children[0].poll() == 0
    with pytest.raises(runner.PrototypePending, match='original'):
        runner.run(directory, sample())
    assert len(children) == 1


def test_oversized_published_artifact_is_rejected_before_host_allocation(tmp_path, monkeypatch):
    directory = tmp_path / 'oversized-publication'
    directory.mkdir()
    runner.write_json(directory / 'attempt.json', dict(status='claimed', identity=runner.identity(sample())))
    path = directory / 'result.json'
    path.write_bytes(b'x' * (runner.prototype.MAX_RECEIPT_BYTES + 32769))
    actual_read = Path.read_bytes

    def prohibit_unbounded_read(self):
        if self == path:
            raise AssertionError('An oversized artifact must be rejected before reading its full contents')
        return actual_read(self)

    monkeypatch.setattr(Path, 'read_bytes', prohibit_unbounded_read)
    with pytest.raises(ValueError, match='integrity'):
        runner.read(directory, sample())


def test_large_typed_input_uses_fixed_owned_file_and_only_short_go_pipe(tmp_path, monkeypatch):
    raw = sample()
    table = raw['tables']['sample']
    table['columns'].append(dict(name='label', dtype='label', meaning='Synthetic category label.'))
    table['rows'][0]['label'] = 'X' * 40
    table['rows'] *= runner.prototype.INPUT_LIMITS['max_rows_per_table']
    raw['expectation']['table']['columns'].append(deepcopy(table['columns'][-1]))
    raw['expectation']['table']['rows'][0]['label'] = 'X' * 40
    raw['expectation']['table']['rows'] *= runner.prototype.INPUT_LIMITS['max_rows_per_table']
    for index in range(2):
        raw['tables']['extra' + str(index)] = deepcopy(table)
    size = len(runner.canonical(raw).encode())
    assert 65536 < size <= runner.prototype.INPUT_LIMITS['max_input_bytes']
    children, writes = capture_children(monkeypatch, spy_stdin=True)
    directory = tmp_path / 'large-owned-input'
    result = runner.run(directory, raw)
    assert result['status'] == 'succeeded' and result['result']['status'] == 'matched'
    envelope = json.loads((directory / 'input.json').read_text(encoding='utf-8'))
    assert envelope['prototype'] == raw
    assert writes == [b'GO\n'] and children[0].poll() == 0
    assert runner.run(directory, raw) == result and len(children) == 1


def test_valid_structural_boundary_is_not_rejected_by_input_serialization_expansion(tmp_path, monkeypatch):
    raw = sample()
    names = ['c' + str(index) for index in range(10)]
    table = dict(columns=[dict(name=name, dtype='number', meaning='Synthetic numeric cell.') for name in names],
                 rows=[{name: 1.0 for name in names} for _ in range(runner.prototype.INPUT_LIMITS['max_rows_per_table'])])
    raw['tables'] = {'sample': table, **{'extra' + str(index): deepcopy(table) for index in range(3)}}
    raw['steps'] = [dict(id='counted', operation='group_aggregate', operator_version='1', inputs=['sample'],
        parameters=dict(by=[], aggregations=[dict(stat='count_rows', column=None, output_column='n')],
                        missing='error', null_keys='error'))]
    raw['output'] = 'counted'
    raw['expectation']['table'] = dict(columns=[dict(name='n', dtype='number', meaning='Synthetic row count.')], rows=[dict(n=256)])
    raw_size = len(runner.canonical(raw).encode())
    assert raw_size <= runner.prototype.INPUT_LIMITS['max_input_bytes']
    assert runner.prototype.evaluate(raw)['status'] == 'matched'
    children, writes = capture_children(monkeypatch, spy_stdin=True)
    directory = tmp_path / 'serialization-boundary'
    result = runner.run(directory, raw)
    assert result['status'] == 'succeeded', (raw_size, (directory / 'input.json').stat().st_size, result)
    assert result['result']['status'] == 'matched' and writes == [b'GO\n']
    assert runner.run(directory, raw) == result and len(children) == 1
