import hashlib
import json
from pathlib import Path
import threading
from concurrent.futures import ThreadPoolExecutor
import pytest
from app.research_lab import execution
from app.research_lab.planning import canonical,digest
from test_research_lab_dialogue_u2 import env
from test_research_lab_u3_start import approved,start


def fixed_worker(e,entered,release,*,finish='cancelled'):
    def run(snapshot,spec,root,*,timeout_seconds,on_prepared):
        directory=Path(root)/('a'*32);directory.mkdir(parents=True)
        resolved=dict(spec=spec,snapshot_sha256=digest(Path(snapshot)),code={p.name:digest(p) for p in Path(execution.__file__).parent.glob('*.py')},
            limits=dict(seconds=timeout_seconds,memory_bytes=2*1024**3,output_bytes=256*1024**2,threads=1))
        execution.write_json(directory/'resolved.json',resolved)
        fp=hashlib.sha256(json.dumps(resolved,sort_keys=True,allow_nan=False).encode()).hexdigest()
        state=dict(attempt_id=directory.name,directory=str(directory),fingerprint=fp,status='preparing',model_calls=0,
            inputs={'snapshot.parquet':resolved['snapshot_sha256'],'resolved.json':digest(directory/'resolved.json')})
        execution.write_json(directory/'attempt.json',state);on_prepared(state)
        state['status']='running';execution.write_json(directory/'attempt.json',state);entered.set()
        assert release.wait(10)
        state['status']=finish
        execution.write_json(directory/'attempt.json',state);return state
    e.monkeypatch.setattr(execution,'execute',run)


def cancel(e,project,aid,binding,**changes):
    body=dict(attempt_id=binding['attempt_id'],fingerprint=binding['fingerprint'],confirm_cancel=True);body.update(changes)
    return e.client.post(f'/projects/{project}/runs/{aid}/cancel',json=body)


def test_bound_cancel_during_start_is_idempotent_and_not_scientific_failure(env):
    e=env;project,aid=approved(e);entered=threading.Event();release=threading.Event();fixed_worker(e,entered,release)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(start,e,project,aid)
        try:
            assert entered.wait(5)
            before=e.ws.db_path.read_bytes();view=e.client.get(f'/projects/{project}/runs').json()['items'][0]
            assert view['can_cancel'] and view['execution_status']=='running' and view['attempt_binding']['attempt_id']=='a'*32
            assert e.ws.db_path.read_bytes()==before
            first=cancel(e,project,aid,view['attempt_binding']);assert first.status_code==200,first.text
            assert first.json()['status']=='cancel_requested'
            marker=e.ws.root/'runs'/('a'*32)/'cancel.json';old=marker.read_bytes()
            assert cancel(e,project,aid,view['attempt_binding']).json()==first.json() and marker.read_bytes()==old
            pending=e.client.get(f'/projects/{project}/runs').json()['items'][0]
            assert pending['status']=='dispatching' and pending['cancel_requested'] and not pending['can_cancel']
        finally:release.set()
        result=future.result(5);assert result.status_code==200 and result.json()['status']=='cancelled'
    assert start(e,project,aid).json()['status']=='cancelled'
    assert not (e.ws.root/'runs'/('a'*32)/'published').exists()
    assert cancel(e,project,aid,view['attempt_binding']).status_code==409


def test_cancel_rejects_wrong_binding_or_path_and_handles_stale_approval(env):
    e=env;project,aid=approved(e);entered=threading.Event();release=threading.Event();fixed_worker(e,entered,release)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(start,e,project,aid)
        try:
            assert entered.wait(5);b=e.client.get(f'/projects/{project}/runs').json()['items'][0]['attempt_binding']
            assert cancel(e,project,aid,b,fingerprint='0'*64).status_code==409
            assert cancel(e,project,aid,b,attempt_id='b'*32).status_code==409
            assert cancel(e,project,aid,b,path=str(e.ws.root)).status_code==422
            assert cancel(e,project,'c'*32,b).status_code in [404,409]
            with e.monkeypatch.context() as m:
                m.setattr('app.research_lab.dialogue.getpass.getuser',lambda:'foreign')
                assert cancel(e,project,aid,b).status_code==403
            e.monkeypatch.setattr('app.research_lab.dialogue.execution_code_ref',lambda:'changed')
            assert cancel(e,project,aid,b).status_code==200
        finally:release.set()
        assert future.result(5).json()['status']=='cancelled'


def test_unbound_dispatch_is_not_guessed_or_repaired(env):
    e=env;project,aid=approved(e)
    with e.ws.connection() as c:
        ph=json.loads(c.execute('SELECT document FROM flow_v2_approvals').fetchone()[0])['plan_hash']
        c.execute('INSERT INTO flow_v2_starts VALUES (?,?)',(aid,canonical(dict(approval_id=aid,plan_hash=ph,status='dispatching'))))
    before=e.ws.db_path.read_bytes();view=e.client.get(f'/projects/{project}/runs').json()['items'][0]
    assert not view['can_cancel'] and view['attempt_binding'] is None
    assert cancel(e,project,aid,dict(attempt_id='a'*32,fingerprint='0'*64)).status_code==409
    assert e.ws.db_path.read_bytes()==before and not (e.ws.root/'runs').exists()


def test_completed_file_wins_without_get_repair_or_late_cancel(env):
    e=env;project,aid=approved(e);entered=threading.Event();release=threading.Event();fixed_worker(e,entered,release,finish='failed')
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(start,e,project,aid)
        try:
            assert entered.wait(5);row=e.client.get(f'/projects/{project}/runs').json()['items'][0]
            path=e.ws.root/'runs'/('a'*32)/'attempt.json';v=json.loads(path.read_bytes());v['status']='failed';execution.write_json(path,v)
            before=e.ws.db_path.read_bytes();now=e.client.get(f'/projects/{project}/runs').json()['items'][0]
            assert not now['can_cancel'] and now['execution_status']=='failed' and now['status']=='dispatching'
            assert e.ws.db_path.read_bytes()==before
            assert cancel(e,project,aid,row['attempt_binding']).status_code==409
        finally:release.set()
        assert future.result(5).json()['status']=='failed'


def test_synthetic_running_process_is_cancelled_without_analysis(env):
    import subprocess
    import time
    e=env;project,aid=approved(e);real=execution.subprocess.Popen;processes=[]
    def dummy(command,**kwargs):
        proc=real([command[0],'-c','import time; time.sleep(60)'],**kwargs);processes.append(proc);return proc
    e.monkeypatch.setattr(execution.subprocess,'Popen',dummy)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(start,e,project,aid)
        binding=None
        for i in range(100):
            view=e.client.get(f'/projects/{project}/runs').json()
            if view['items'] and view['items'][0].get('execution_status')=='running':
                binding=view['items'][0]['attempt_binding'];break
            if future.done():break
            time.sleep(.05)
        assert binding is not None
        assert cancel(e,project,aid,binding).status_code==200
        result=future.result(10);assert result.json()['status']=='cancelled'
    assert processes and all(p.poll() is not None for p in processes)
    assert not (e.ws.root/'runs'/binding['attempt_id']/'published').exists()


def test_binding_failure_prevents_process_dispatch(env):
    e=env;project,aid=approved(e);contract=e.f.execution_contract(project,aid)
    def fail(binding):raise RuntimeError('binding write failed')
    e.monkeypatch.setattr(execution.subprocess,'Popen',lambda *a,**k:pytest.fail('must not spawn'))
    state=execution.execute(contract['snapshot'],contract['spec'],e.ws.root/'binding-test',on_prepared=fail)
    assert state['status']=='failed' and 'binding write failed' in state['error']


def test_preparing_cancel_prevents_worker_launch(env):
    e=env;project,aid=approved(e);entered=threading.Event();release=threading.Event();real=execution.execute
    def gated(*args,**kwargs):
        bind=kwargs['on_prepared']
        def prepared(value):bind(value);entered.set();assert release.wait(10)
        kwargs['on_prepared']=prepared;return real(*args,**kwargs)
    e.monkeypatch.setattr(execution,'execute',gated)
    e.monkeypatch.setattr(execution.subprocess,'Popen',lambda *a,**k:pytest.fail('cancelled before launch'))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(start,e,project,aid)
        try:
            assert entered.wait(5);view=e.client.get(f'/projects/{project}/runs').json()['items'][0]
            assert view['execution_status']=='preparing'
            assert cancel(e,project,aid,view['attempt_binding']).status_code==200
        finally:release.set()
        assert future.result(5).json()['status']=='cancelled'


def test_tampered_resolved_input_rejects_cancel_without_repair(env):
    e=env;project,aid=approved(e);entered=threading.Event();release=threading.Event();fixed_worker(e,entered,release)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(start,e,project,aid)
        try:
            assert entered.wait(5);b=e.client.get(f'/projects/{project}/runs').json()['items'][0]['attempt_binding']
            path=e.ws.root/'runs'/('a'*32)/'resolved.json';path.write_text('{}')
            assert cancel(e,project,aid,b).status_code==409 and path.read_text()=='{}'
            assert not (path.parent/'cancel.json').exists()
        finally:release.set()
        assert future.result(5).json()['status']=='cancelled'


def test_get_snapshot_survives_terminal_db_transition(env):
    from app.research_lab.run_control import observe
    e=env;project,aid=approved(e);entered=threading.Event();release=threading.Event();fixed_worker(e,entered,release,finish='failed')
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(start,e,project,aid)
        try:
            assert entered.wait(5)
            with e.ws.connection(readonly=True) as c:old=json.loads(c.execute('SELECT document FROM flow_v2_starts').fetchone()[0])
        finally:release.set()
        assert future.result(5).json()['status']=='failed'
    before=e.ws.db_path.read_bytes();v=observe(e.ws.root,project,aid,old)
    assert v['execution_status']=='failed' and not v['can_cancel'] and before==e.ws.db_path.read_bytes()


def test_late_cancel_does_not_relabel_winning_success(env):
    e=env;project,aid=approved(e);contract=e.f.execution_contract(project,aid);real=execution.subprocess.Popen;requests=[]
    e.monkeypatch.setattr(execution.subprocess,'Popen',lambda command,**kwargs:real([command[0],'-c','pass'],**kwargs))
    e.monkeypatch.setattr(execution,'_validate_stage',lambda directory,**kwargs:None)
    def fixed_publication(directory,state,**kwargs):
        (directory/'published').mkdir();state.update(status='succeeded',artifacts={})
        requests.append(execution.request_cancel(directory))
    e.monkeypatch.setattr(execution,'_publish',fixed_publication)
    state=execution.execute(contract['snapshot'],contract['spec'],e.ws.root/'race-test')
    assert requests[0]['status']=='cancel_requested' and state['status']=='succeeded'
    assert execution.read_attempt(Path(state['directory']))['status']=='succeeded'


@pytest.mark.parametrize('inputs',[{}, {'snapshot.parquet':'bad','resolved.json':'0'*64}])
def test_invalid_binding_callback_cannot_continue(env,inputs):
    e=env;project,aid=approved(e)
    def bad(*args,**kwargs):
        kwargs['on_prepared'](dict(attempt_id='a'*32,fingerprint='0'*64,inputs=inputs))
        pytest.fail('invalid binding must stop before dispatch')
    e.monkeypatch.setattr(execution,'execute',bad)
    result=start(e,project,aid);assert result.status_code==200 and result.json()['status']=='failed'
    assert result.json()['error_type']=='ValueError'
