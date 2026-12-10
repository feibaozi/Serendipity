"""Actual fixed-code sample workers, durable reuse, and unresolved-attempt isolation."""
from copy import deepcopy
import importlib.util
import json
import os

import pytest


def sample():
    columns = [dict(name=name, dtype='number', meaning='synthetic input') for name in ('left', 'right')]
    return dict(purpose='check arithmetic', decision_use='choose next check', parent_prototype=None,
        revision_reason='first sample', tables=dict(sample=dict(columns=columns, rows=[dict(left=3.0, right=1.0)])),
        steps=[dict(id='delta', operation='column_arithmetic', operator_version='1', inputs=['sample'],
            parameters=dict(left='left', right='right', math='subtract', output_column='difference',
                missing='error', zero_division=None))], output='delta',
        expectation=dict(table=dict(columns=columns + [dict(name='difference', dtype='number', meaning='subtract(left,right)')],
            rows=[dict(left=3.0, right=1.0, difference=2.0)]), keys=[], order='row',
            comparison=dict(mode='numeric', rtol=0.0, atol=0.0)))


def runner():
    assert importlib.util.find_spec('app.research_lab.prototype_runner') is not None, 'No fixed synthetic worker boundary'
    from app.research_lab import prototype_runner
    return prototype_runner


def test_fixed_worker_executes_and_reuses_exact_published_result(tmp_path, monkeypatch):
    run = runner()
    actual_launch = run.subprocess.Popen
    launches = []
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'LOCAL_TEST_SECRET_NOT_FOR_CHILD')

    def capture(*args, **kwargs):
        assert 'DEEPSEEK_API_KEY' not in kwargs['env']
        assert 'PYTHONPATH' not in kwargs['env']
        assert args[0][1] == '-I'
        process = actual_launch(*args, **kwargs)
        launches.append(process.pid)
        return process

    monkeypatch.setattr(run.subprocess, 'Popen', capture)
    first = run.run(tmp_path / 'sample', sample())
    assert first['status'] == 'succeeded'
    assert first['result']['status'] == 'matched'
    assert first['result']['sample_scope'] == 'synthetic_only'
    assert first['result']['formal_execution_authorized'] is False
    assert first['usage']['worker_pid'] != os.getpid()
    assert first['usage']['elapsed_ms'] > 0 and first['usage']['output_bytes'] > 0
    assert first['usage']['peak_memory_bytes'] > 0
    assert run.run(tmp_path / 'sample', sample()) == first
    assert launches == [first['usage']['worker_pid']]


def test_unpublished_attempt_never_spawns_again_but_other_attempt_can_run(tmp_path, monkeypatch):
    run = runner()
    directory = tmp_path / 'unknown'
    directory.mkdir()
    identity = run.identity(sample())
    run.write_json(directory / 'attempt.json', dict(status='claimed', identity=identity))
    actual_launch = run.subprocess.Popen
    launches = []

    def capture(*args, **kwargs):
        launches.append(args[0])
        return actual_launch(*args, **kwargs)

    monkeypatch.setattr(run.subprocess, 'Popen', capture)
    with pytest.raises(run.PrototypePending, match='original'):
        run.run(directory, sample())
    assert launches == []
    assert run.run(tmp_path / 'independent', sample())['result']['status'] == 'matched'
    assert len(launches) == 1


def test_reused_output_integrity_and_identity_are_checked_without_reexecution(tmp_path, monkeypatch):
    run = runner()
    directory = tmp_path / 'integrity'
    first = run.run(directory, sample())
    assert first['status'] == 'succeeded'

    def forbidden(*args, **kwargs):
        raise AssertionError('A corrupt or conflicting prior attempt must not launch')

    monkeypatch.setattr(run.subprocess, 'Popen', forbidden)
    changed = deepcopy(sample())
    changed['tables']['sample']['rows'][0]['left'] = 9.0
    with pytest.raises(ValueError, match='identity'):
        run.run(directory, changed)
    result_path = directory / 'result.json'
    raw = json.loads(result_path.read_text(encoding='utf-8'))
    raw['attempt']['result']['status'] = 'mismatched'
    run.write_json(result_path, raw)
    with pytest.raises(ValueError, match='integrity'):
        run.run(directory, sample())


def test_published_attempt_retains_original_identity_after_executor_change(tmp_path, monkeypatch):
    run = runner()
    directory = tmp_path / 'original'
    original = run.run(directory, sample())
    assert original['status'] == 'succeeded'
    initial = {path.name: path.read_bytes() for path in directory.iterdir()}

    def current_identity_is_unavailable(*args, **kwargs):
        raise AssertionError('Reading a past attempt cannot use or launch the current executor')

    monkeypatch.setattr(run, 'identity', current_identity_is_unavailable)
    monkeypatch.setattr(run.prototype, 'identity', current_identity_is_unavailable)
    monkeypatch.setattr(run.subprocess, 'Popen', current_identity_is_unavailable)
    assert run.read(directory, sample()) == original
    assert run.run(directory, sample()) == original
    assert {path.name: path.read_bytes() for path in directory.iterdir()} == initial

    (directory / 'attempt.claim').write_text('0' * 64, encoding='utf-8')
    with pytest.raises(ValueError, match='claim integrity'):
        run.read(directory, sample())


def test_invalid_input_is_rejected_before_any_attempt_or_child(tmp_path, monkeypatch):
    run = runner()

    def forbidden(*args, **kwargs):
        raise AssertionError('Invalid input must not start a worker')

    monkeypatch.setattr(run.subprocess, 'Popen', forbidden)
    raw = sample()
    raw['snapshot'] = 'LOCAL_PRIVATE_SOURCE'
    with pytest.raises(ValueError):
        run.run(tmp_path / 'invalid', raw)
    assert not (tmp_path / 'invalid').exists()
