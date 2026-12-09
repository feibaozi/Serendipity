"""Durable fixed-code synthetic attempts, separate from formal research execution."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil
import pywintypes

from . import prototype
from .execution import digest, write_json, worker_python
from .planning import canonical, seal

TIMEOUT_SECONDS = 15
MEMORY_BYTES = 512 * 1024**2


class PrototypePending(RuntimeError):
    """An original local attempt has no verifiable terminal output; never duplicate it."""


def identity(raw):
    return dict(core=prototype.identity(raw), request_hash=seal(prototype.validate(raw).model_dump()), runtime=seal({
        name: digest(Path(__file__).with_name(name))
        for name in ('prototype_runner.py', 'prototype_worker.py', 'execution.py')}))


def _environment(directory):
    return dict({name: os.environ[name] for name in ('SYSTEMROOT', 'WINDIR') if name in os.environ},
        TEMP=str(directory), TMP=str(directory), OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', OMP_NUM_THREADS='1')


def _published(directory, expected, state):
    path = directory / 'result.json'
    if not path.is_file():
        raise PrototypePending('original synthetic attempt requires reconciliation')
    if path.stat().st_size > prototype.MAX_RECEIPT_BYTES + 32768:
        raise ValueError('prototype result integrity mismatch')
    raw = path.read_bytes()
    if len(raw) > prototype.MAX_RECEIPT_BYTES + 32768:
        raise ValueError('prototype result integrity mismatch')
    value = json.loads(raw)
    if (value.get('identity') != expected or value.get('publication_hash') != seal(value['attempt'])
            or (state.get('result_hash') is not None and digest(path) != state['result_hash'])):
        raise ValueError('prototype result integrity mismatch')
    return value['attempt']


def read(directory, raw):
    """Verify an original terminal artifact without creating or starting anything."""
    directory = Path(directory).absolute()
    if directory.is_symlink() or any(parent.is_symlink() for parent in directory.parents):
        raise ValueError('prototype directory must be a local owned directory')
    state = json.loads((directory / 'attempt.json').read_text(encoding='utf-8'))
    expected = state['identity']
    spec, _ = prototype.require_original_identity(raw, expected['core'])
    if (set(expected) != {'core','request_hash','runtime'}
            or expected['request_hash'] != seal(spec.model_dump())):
        raise ValueError('prototype attempt identity conflict')
    attempt = _published(directory, expected, state)
    if (directory / 'attempt.claim').read_text(encoding='utf-8') != seal(expected):
        raise ValueError('prototype original claim integrity mismatch')
    result = attempt.get('result')
    if result is not None and any(result.get(key) != value for key, value in expected['core'].items()):
        raise ValueError('prototype original result identity mismatch')
    return attempt


def run(directory, raw):
    """One local attempt per caller-bound directory; repeated calls only reconcile it."""
    directory = Path(directory).absolute()
    if directory.is_symlink() or any(parent.is_symlink() for parent in directory.parents):
        raise ValueError('prototype directory must be a local owned directory')
    state_path = directory / 'attempt.json'
    if state_path.is_file():
        return read(directory, raw)
    spec = prototype.validate(raw)
    expected = identity(spec)
    directory.mkdir(parents=True, exist_ok=True)
    try:
        with (directory / 'attempt.claim').open('x', encoding='utf-8') as claim:
            claim.write(seal(expected))
    except FileExistsError as exc:
        raise PrototypePending('original synthetic attempt requires reconciliation') from exc
    state = dict(status='claimed', identity=expected)
    write_json(state_path, state)
    process, job = None, None
    start = time.monotonic()
    usage = dict(worker_pid=None, elapsed_ms=None, peak_memory_bytes=None, output_bytes=0)
    try:
        import win32api
        import win32job
        job = win32job.CreateJobObject(None, '')
        limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        limits['BasicLimitInformation']['LimitFlags'] = (
            win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            | win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
        limits['BasicLimitInformation']['ActiveProcessLimit'] = 1
        limits['ProcessMemoryLimit'] = MEMORY_BYTES
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
        envelope = dict(prototype=spec.model_dump(), core_identity=expected['core'], request_hash=expected['request_hash'])
        input_temp = directory / 'input.json.tmp'
        with input_temp.open('wb') as stream:
            stream.write(canonical(envelope).encode('utf-8'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(input_temp, directory / 'input.json')
        output_path = directory / 'worker-output.json'
        executable, environment = worker_python(_environment(directory))
        with output_path.open('wb') as output:
            process = subprocess.Popen([executable, '-I', str(Path(__file__).with_name('prototype_worker.py'))],
                cwd=directory, env=environment, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL)
            usage['worker_pid'] = process.pid
            handle = win32api.OpenProcess(0x0100 | 0x0001, False, process.pid)
            try:
                win32job.AssignProcessToJobObject(job, handle)
            finally:
                win32api.CloseHandle(handle)
            process.stdin.write(b'GO\n')
            process.stdin.close()
            try:
                observed = psutil.Process(process.pid)
            except psutil.Error:
                observed = None
            while process.poll() is None:
                if time.monotonic() - start > TIMEOUT_SECONDS:
                    raise TimeoutError('prototype resource time limit')
                if output_path.stat().st_size > prototype.MAX_RECEIPT_BYTES:
                    raise ValueError('prototype resource output limit')
                try:
                    if observed is not None:
                        usage['peak_memory_bytes'] = max(usage['peak_memory_bytes'] or 0, observed.memory_info().rss)
                except psutil.Error:
                    pass
                time.sleep(.02)
            if process.returncode != 0:
                raise ValueError('fixed synthetic worker failed')
        encoded = output_path.read_bytes()
        if len(encoded) > prototype.MAX_RECEIPT_BYTES:
            raise ValueError('prototype resource output limit')
        result = json.loads(encoded)
        if (result['kernel_fingerprint'] != expected['core']['kernel_fingerprint']
                or result['prototype_hash'] != expected['core']['prototype_hash']
                or result['sample_scope'] != 'synthetic_only' or result['formal_execution_authorized'] is not False):
            raise ValueError('prototype worker result identity mismatch')
        usage['output_bytes'] = len(encoded)
        attempt = dict(status='succeeded', result=result, usage=usage)
    except (OSError, ValueError, RuntimeError, TimeoutError, pywintypes.error, psutil.Error):
        # A known host failure is diagnostic, never an observed research result.
        attempt = dict(status='failed', result=None, error='Fixed synthetic attempt failed within its resource boundary.', usage=usage)
    finally:
        if job is not None:
            import win32api
            win32api.CloseHandle(job)
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            if process.stdin is not None and not process.stdin.closed:
                process.stdin.close()
    usage['elapsed_ms'] = round((time.monotonic() - start) * 1000, 3)
    write_json(directory / 'result.json', dict(identity=expected, attempt=attempt, publication_hash=seal(attempt)))
    state.update(status=attempt['status'], result_hash=digest(directory / 'result.json'))
    write_json(state_path, state)
    return attempt
