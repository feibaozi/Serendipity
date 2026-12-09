"""Maintained local execution boundary. No production DB, model, or network access."""
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
from stat import S_ISREG
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import date
from threading import RLock
from .admission import calendar_ready, definition_refs, ASSOCIATION, DESCRIPTION

FIXED = dict(method='daily_volume_association_v1', lookback=20, horizon=5, threshold=2,
             block_days=10, bootstrap=1000, seed=20261116,
             metric_definition_refs=definition_refs(ASSOCIATION), sample_policy='ratio_return_intersection')
DESCRIPTION_FIXED = dict(method=DESCRIPTION,purpose='description',research_mode='retrospective',lookback=20,
    quantile_interpolation='linear',metric_definition_refs=definition_refs(DESCRIPTION),sample_policy='ratio_only')
TERMINAL = {'succeeded', 'failed', 'cancelled'}
_STATE_IO_LOCK = RLock()


def worker_python(environment):
    """Use CPython's Windows venv spawn mode without its redirector process."""
    environment = dict(environment)
    environment.pop('__PYVENV_LAUNCHER__', None)
    executable = sys.executable
    if sys.platform == 'win32' and os.path.normcase(executable) != os.path.normcase(sys._base_executable):
        # Same pattern as multiprocessing/popen_spawn_win32.py (bpo-35797).
        environment['__PYVENV_LAUNCHER__'] = executable
        executable = sys._base_executable
    return executable, environment


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def _output_bytes(directory):
    total = 0
    for path in directory.rglob('*'):
        try:
            info = path.stat()
        except FileNotFoundError:
            # The worker can atomically rename a temporary file between enumeration and stat.
            continue
        if S_ISREG(info.st_mode):
            total += info.st_size
    return total


def write_json(path, value):
    with _STATE_IO_LOCK:
        path = Path(path)
        descriptor, name = tempfile.mkstemp(prefix='.tmp-', dir=path.parent)
        temp = Path(name)
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8') as f:
                json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
                f.flush(); os.fsync(f.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def validate_spec(spec):
    method=spec.get('method')
    from . import registered_table_execution as registered
    if method==registered.METHOD:
        registered.validate_spec(spec)
        return
    if method not in (ASSOCIATION,DESCRIPTION):raise ValueError('unsupported method')
    fixed=FIXED if method==ASSOCIATION else DESCRIPTION_FIXED
    if method==DESCRIPTION and set(spec)!=set(fixed)|{'symbols','calendar','availability'}:
        raise ValueError('unsupported description spec fields')
    for key, value in fixed.items():
        if spec.get(key) != value:
            raise ValueError('unsupported ' + key)
    days = spec.get('calendar', [])
    if not calendar_ready(method,days) or not spec.get('symbols'):
        raise ValueError('invalid calendar or symbols')
    if len(set(spec['symbols'])) != len(spec['symbols']):
        raise ValueError('duplicate population')
    for day in days:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError('noncanonical date')
    if method==DESCRIPTION and (not isinstance(spec['availability'],str) or not spec['availability'].strip()):
        raise ValueError('description availability declaration required')


def artifact_names(method):
    from . import registered_table_execution as registered
    if method==registered.METHOD:return set(registered.ARTIFACTS)
    if method not in (ASSOCIATION,DESCRIPTION):raise ValueError('unsupported method')
    return {'bundle.json','result.json','report.html','samples.parquet' if method==ASSOCIATION else 'observations.parquet'}


def read_attempt(directory):
    directory = Path(directory)
    # The API and execution parent share a process; avoid Windows rename/read conflicts.
    with _STATE_IO_LOCK:
        value = json.loads((directory/'attempt.json').read_text(encoding='utf-8'))
    if value['status'] == 'succeeded':
        for name, sha in value.get('inputs', {}).items():
            path = directory/name
            if path.parent.resolve() != directory.resolve() or path.is_symlink() or not path.is_file() or digest(path) != sha:
                raise ValueError('input integrity failure')
        for name, sha in value['artifacts'].items():
            path = directory/'published'/name
            if path.parent.resolve() != (directory/'published').resolve() or path.is_symlink() or not path.is_file() or digest(path) != sha:
                raise ValueError('artifact integrity failure')
    return value


def request_cancel(directory,*,expected_fingerprint=None):
    directory = Path(directory)
    state = read_attempt(directory)
    if state['status'] in TERMINAL:
        raise ValueError('cannot cancel terminal attempt')
    if expected_fingerprint is not None and state['fingerprint']!=expected_fingerprint:
        raise ValueError('attempt changed')
    marker=dict(requested_at=time.time(),attempt_id=state['attempt_id'],fingerprint=state['fingerprint'])
    path=directory/'cancel.json'
    try:
        with path.open('x',encoding='utf-8') as f:
            json.dump(marker,f);f.flush();os.fsync(f.fileno())
    except FileExistsError:
        if path.is_symlink():raise ValueError('linked cancel marker')
        old=json.loads(path.read_bytes())
        if old['attempt_id']!=marker['attempt_id'] or old['fingerprint']!=marker['fingerprint']:
            raise ValueError('cancel marker mismatch')
    return {'status': 'cancel_requested', 'attempt_id': state['attempt_id']}


def _stage_files(directory,method):
    stage = directory/'staging'
    if stage.is_symlink() or not stage.is_dir():raise ValueError('invalid staging directory')
    if set(p.name for p in stage.iterdir())!=artifact_names(method):raise ValueError('unexpected or incomplete artifacts')
    if any(p.is_symlink() or not p.is_file() for p in stage.iterdir()):raise ValueError('invalid artifact file')
    if sum(p.stat().st_size for p in stage.iterdir())>256*1024**2:raise ValueError('artifact quota exceeded')
    return stage


def _publish(directory, state,*,method=ASSOCIATION):
    stage = _stage_files(directory,method)
    artifacts = {p.name: digest(p) for p in stage.iterdir() if p.is_file()}
    # Readers trust only the terminal manifest, written after same-volume rename.
    stage.rename(directory/'published')
    state.update(status='succeeded', artifacts=artifacts)


def binding_for_plan(plan,approval_id,*,archived_code=None):
    from .planning import seal
    from .registered_table_execution import METHOD, validate_spec as validate_program, archived_spec
    if (plan.get('execution_spec') or {}).get('method') == METHOD:
        spec = (validate_program(plan['execution_spec']) if archived_code is None
                else archived_spec(plan['execution_spec'],code=archived_code))
        if spec.source.source_hash != plan['source_hash'] or spec.source.dataset_id != plan['dataset_id']:
            raise ValueError('registered program source binding mismatch')
        return dict(plan_hash=plan['plan_hash'], approval_id=approval_id, source_hash=plan['source_hash'],
                    registered_spec_hash=seal(spec.model_dump()), budget_hash=seal(plan['execution_budget']))
    admission=plan['method_admission']
    if (not admission['ready'] or admission['source_ref']!=plan['source_hash'] or
        admission['admission_hash']!=seal({k:v for k,v in admission.items() if k!='admission_hash'})):
        raise ValueError('method admission binding mismatch')
    return dict(plan_hash=plan['plan_hash'],approval_id=approval_id,source_hash=plan['source_hash'],
        admission_hash=admission['admission_hash'],budget_hash=seal(plan['execution_budget']))


def execute(snapshot, spec, root, *, cancel_requested=lambda: False, timeout_seconds=120,on_prepared=lambda attempt:None,plan_binding=None):
    validate_spec(spec)
    if not 0 < timeout_seconds <= 120:
        raise ValueError('timeout outside approved range')
    snapshot, root = Path(snapshot).resolve(), Path(root).resolve()
    code = {p.name: digest(p) for p in Path(__file__).parent.glob('*.py')}
    versions = {n: importlib.metadata.version(n) for n in ('numpy','pandas','scipy','pyarrow','psutil','pywin32')}
    resolved = dict(spec=spec, snapshot_sha256=digest(snapshot), code=code, environment=versions,
                    python=sys.version, limits=dict(memory_bytes=2*1024**3, output_bytes=256*1024**2, seconds=timeout_seconds, threads=1))
    if plan_binding is not None:
        import re
        from .registered_table_execution import METHOD
        method_key = 'registered_spec_hash' if spec['method'] == METHOD else 'admission_hash'
        keys={'plan_hash','approval_id','source_hash',method_key,'budget_hash'}
        if set(plan_binding)!=keys or any(not isinstance(v,str) or not re.fullmatch(
            '[0-9a-f]{32}' if k=='approval_id' else '[0-9a-f]{64}',v) for k,v in plan_binding.items()):
            raise ValueError('invalid plan binding')
        if spec['method'] == METHOD:
            from .planning import seal
            if (plan_binding['registered_spec_hash'] != seal(spec)
                    or plan_binding['source_hash'] != spec['source']['source_hash']):
                raise ValueError('registered program plan binding mismatch')
        resolved['plan_binding']=dict(plan_binding)
    fingerprint = hashlib.sha256(json.dumps(resolved, sort_keys=True, allow_nan=False).encode()).hexdigest()
    root.mkdir(parents=True, exist_ok=True)
    # One execution at a time. A crash leaves an explicit lock; never steal it.
    lock = root/'execution.lock'
    with lock.open('x') as f:
        f.write(str(os.getpid()))
    directory = None
    try:
        for previous in root.glob('*/attempt.json'):
            state = read_attempt(previous.parent)
            if state.get('fingerprint') == fingerprint and state['status'] == 'succeeded':
                return state
        directory = root/uuid.uuid4().hex
        directory.mkdir(); (directory/'staging').mkdir()
        state = dict(attempt_id=directory.name, directory=str(directory), fingerprint=fingerprint,
                     status='preparing', started_at=time.time(), model_calls=0, peak_rss_bytes=0)
        write_json(directory/'attempt.json', state)
        start = time.monotonic(); process = None; job = None
        try:
            shutil.copyfile(snapshot, directory/'snapshot.parquet')
            if digest(directory/'snapshot.parquet') != resolved['snapshot_sha256']:
                raise ValueError('snapshot changed during copy')
            write_json(directory/'resolved.json', resolved)
            state['inputs'] = {name: digest(directory/name) for name in ('snapshot.parquet', 'resolved.json')}
            write_json(directory/'attempt.json',state)
            on_prepared(dict(attempt_id=state['attempt_id'],fingerprint=state['fingerprint'],inputs=dict(state['inputs'])))
            if cancel_requested() or (directory/'cancel.json').exists():
                state['status'] = 'cancelled'
            else:
                import psutil
                import win32api
                import win32job
                job = win32job.CreateJobObject(None, '')
                info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
                info['BasicLimitInformation']['LimitFlags'] = win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS | win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                info['BasicLimitInformation']['ActiveProcessLimit'] = 1
                info['ProcessMemoryLimit'] = 2*1024**3
                win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
                env = dict(os.environ, OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', OMP_NUM_THREADS='1')
                env['PYTHONPATH'] = str(Path(__file__).resolve().parents[2])
                executable, env = worker_python(env)
                with (directory/'worker.log').open('w', encoding='utf-8') as log:
                    process = subprocess.Popen([executable, '-m', 'app.research_lab.worker', str(directory)],
                                               cwd=Path(__file__).resolve().parents[2], env=env, stdout=log, stderr=log)
                    handle = win32api.OpenProcess(0x0100 | 0x0001, False, process.pid)
                    try:
                        win32job.AssignProcessToJobObject(job, handle)
                    finally:
                        win32api.CloseHandle(handle)
                    state.update(status='running', worker_pid=process.pid)
                    write_json(directory/'attempt.json', state)
                    (directory/'go').touch()
                    while True:
                        if cancel_requested() or (directory/'cancel.json').exists():
                            state['status'] = 'cancelled'; break
                        if time.monotonic()-start > timeout_seconds:
                            raise TimeoutError('execution timeout')
                        if _output_bytes(directory) > 256*1024**2:
                            raise RuntimeError('output quota exceeded')
                        try:
                            state['peak_rss_bytes'] = max(state['peak_rss_bytes'], psutil.Process(process.pid).memory_info().rss)
                        except psutil.NoSuchProcess:
                            pass
                        if process.poll() is not None:
                            if process.returncode:
                                raise RuntimeError('worker failed; see worker.log')
                            if _output_bytes(directory) > 256*1024**2:
                                raise RuntimeError('output quota exceeded')
                            _validate_stage(directory,method=spec['method'])
                            if cancel_requested() or (directory/'cancel.json').exists():
                                state['status'] = 'cancelled'
                            else:
                                _publish(directory, state,method=spec['method'])
                            break
                        time.sleep(.05)
        except KeyboardInterrupt:
            state.update(status='cancelled', error='operator interrupt')
        except Exception as exc:
            state.update(status='failed', error=f'{type(exc).__name__}: {exc}')
        finally:
            if job is not None:
                import win32api
                win32api.CloseHandle(job)
            if process is not None:
                if process.poll() is None: process.kill()
                process.wait()
            (directory/'go').unlink(missing_ok=True)
            state.update(finished_at=time.time(), elapsed_seconds=round(time.monotonic()-start, 3))
            write_json(directory/'attempt.json', state)
        return state
    finally:
        lock.unlink(missing_ok=True)


def _validate_stage(directory,*,method=ASSOCIATION):
    import pandas as pd
    from .reporting import build_bundle
    stage = _stage_files(directory,method)
    from . import registered_table_execution as registered
    if method==registered.METHOD:
        resolved=json.loads((directory/'resolved.json').read_text(encoding='utf-8'))
        if digest(directory/'snapshot.parquet')!=resolved['snapshot_sha256']:raise ValueError('registered source changed')
        registered.validate_artifacts(stage,resolved)
        return
    result = json.loads((stage/'result.json').read_text(encoding='utf-8'))
    bundle = json.loads((stage/'bundle.json').read_text(encoding='utf-8'))
    if method==DESCRIPTION:
        from .description import validate_observations
        from .description_reporting import build_bundle as describe_bundle, render_report
        from .planning import seal
        resolved=json.loads((directory/'resolved.json').read_bytes());spec=resolved['spec']
        validate_spec(spec)
        if spec['method']!=method or result['scope']!=dict(symbols=sorted(spec['symbols']),calendar=spec['calendar']):
            raise ValueError('description scope binding mismatch')
        expected_source=dict(snapshot_sha256=resolved['snapshot_sha256'],execution_code_ref=seal(resolved['code']),
            availability=spec['availability'])
        if result['source_ref']!=expected_source or digest(directory/'snapshot.parquet')!=resolved['snapshot_sha256']:
            raise ValueError('description source binding mismatch')
        frame=pd.read_parquet(stage/'observations.parquet')
        validate_observations(result,frame)
        if bundle!=describe_bundle(result) or (stage/'report.html').read_text(encoding='utf-8')!=render_report(bundle):
            raise ValueError('description bundle or report inconsistent')
        return
    if bundle != build_bundle(result):
        raise ValueError('bundle inconsistent')
    frame = pd.read_parquet(stage/'samples.parquet')
    if len(frame) != result['sample_count'] or frame.duplicated(['stock_code','trade_date']).any():
        raise ValueError('samples inconsistent')
    for g in result['groups']:
        values = frame.loc[(frame.stock_code == g['stock_code']) & (frame.event == g['event']), 'outcome']
        if len(values) != g['n'] or abs(values.mean()-g['mean_pct']) > 1e-9:
            raise ValueError('group sample values inconsistent')


def reuse_receipt(source, root):
    """One-time explicit import of a frozen receipt; never reruns computation."""
    from .reporting import build_bundle, render_report
    import pandas as pd
    source, root = Path(source).resolve(), Path(root).resolve()
    manifest = json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    if manifest['status'] != 'succeeded': raise ValueError('source not successful')
    for name, sha in manifest['artifacts'].items():
        if Path(name).name != name or (source/name).is_symlink() or digest(source/name) != sha:
            raise ValueError('source integrity failure')
    identity = digest(source/'manifest.json')
    presentation = digest(Path(__file__).with_name('reporting.py'))
    directory = root/('receipt-' + hashlib.sha256((identity+presentation).encode()).hexdigest()[:20])
    if directory.exists(): return read_attempt(directory)
    directory.mkdir(parents=True); (directory/'staging').mkdir()
    state = dict(attempt_id=directory.name, directory=str(directory), status='preparing',
                 mode='reuse_receipt', source_manifest_sha256=identity, reporting_sha256=presentation, model_calls=0, calculation_calls=0)
    write_json(directory/'attempt.json', state)
    try:
        for name in ('result.json','samples.parquet'):
            shutil.copyfile(source/name, directory/'staging'/name)
        shutil.copyfile(source/'resolved.json', directory/'source-resolved.json')
        shutil.copyfile(source/'manifest.json', directory/'source-manifest.json')
        state.update(source_directory=str(source), inputs={name: digest(directory/name) for name in ('source-resolved.json','source-manifest.json')})
        result = json.loads((directory/'staging/result.json').read_text(encoding='utf-8'))
        frame = pd.read_parquet(directory/'staging/samples.parquet')
        bundle = build_bundle(result)
        write_json(directory/'staging/bundle.json', bundle)
        (directory/'staging/report.html').write_text(render_report(bundle, frame), encoding='utf-8')
        _validate_stage(directory)
        _publish(directory, state)
    except Exception as exc:
        state.update(status='failed', error=f'{type(exc).__name__}: {exc}')
    write_json(directory/'attempt.json', state)
    return state
