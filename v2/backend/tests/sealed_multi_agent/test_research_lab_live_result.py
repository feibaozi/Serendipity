from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from app.research_lab import execution
from app.research_lab.reporting import build_bundle
from test_research_lab_dialogue_u2 import env,create
from test_research_lab_u3_start import approved,start


@pytest.fixture
def published(env):
    e=env;project,aid=approved(e)
    with e.ws.connection(readonly=True) as c:
        p=json.loads(c.execute('SELECT document FROM flow_v2_plans WHERE project_id=?',(project,)).fetchone()[0])
    directory=e.ws.root/'runs'/('a'*32);directory.mkdir(parents=True)
    (directory/'published').mkdir();shutil.copyfile(e.ws.root/'input.parquet',directory/'snapshot.parquet')
    resolved=dict(spec=p['execution_spec'],snapshot_sha256=execution.digest(directory/'snapshot.parquet'),
        code={f.name:execution.digest(f) for f in Path(execution.__file__).parent.glob('*.py')},
        environment={'fixture':'fixed-only'},python='fixture',
        limits=dict(seconds=120,memory_bytes=2147483648,output_bytes=268435456,threads=1))
    execution.write_json(directory/'resolved.json',resolved)
    result=dict(sample_count=2,groups=[dict(stock_code='X',event=False,n=1,mean_pct=0.),
        dict(stock_code='X',event=True,n=1,mean_pct=1.)],difference_pct=1.,interval_pct=[-1.,2.],limitations=[])
    bundle=build_bundle(result)
    execution.write_json(directory/'published/result.json',result)
    execution.write_json(directory/'published/bundle.json',bundle)
    (directory/'published/samples.parquet').write_bytes(b'fixed-artifact-not-computed')
    (directory/'published/report.html').write_text('<html><body>Fixed report</body></html>',encoding='utf-8')
    attempt=dict(status='succeeded',attempt_id=directory.name,directory=str(directory),model_calls=0,
        fingerprint=hashlib.sha256(json.dumps(resolved,sort_keys=True,allow_nan=False).encode()).hexdigest(),
        inputs={n:execution.digest(directory/n) for n in ['snapshot.parquet','resolved.json']},
        artifacts={f.name:execution.digest(f) for f in (directory/'published').iterdir()})
    execution.write_json(directory/'attempt.json',attempt)
    e.monkeypatch.setattr(execution,'execute',lambda *a,**kw:deepcopy(attempt))
    assert start(e,project,aid).status_code==200
    e.monkeypatch.setattr(execution,'execute',lambda *a,**kw:pytest.fail('GET must not execute'))
    e.project=project;e.aid=aid;e.plan=p;e.directory=directory;e.attempt=attempt;e.result=result;e.bundle=bundle
    return e


def url(e):return f'/projects/{e.project}/runs/{e.aid}'


def test_live_result_is_bound_readonly_and_returns_original_report(published):
    e=published;before={str(p):execution.digest(p) for p in e.ws.root.rglob('*') if p.is_file()};calls=len(e.calls)
    r=e.client.get(url(e)+'/result');assert r.status_code==200,r.text
    body=r.json();assert body['result']==e.result and body['bundle']==e.bundle
    assert body['provenance']['plan_hash']==e.plan['plan_hash']
    assert body['provenance']['approval_id']==e.aid and body['provenance']['attempt_id']=='a'*32
    assert 'directory' not in body['provenance']
    report=e.client.get(url(e)+'/artifacts/report.html')
    assert report.status_code==200 and report.content==(e.directory/'published/report.html').read_bytes()
    assert 'sandbox' in report.headers['content-security-policy'] and report.headers['cache-control']=='no-store'
    for name in ['bundle.json','result.json']:
        assert e.client.get(url(e)+'/artifacts/'+name).content==(e.directory/'published'/name).read_bytes()
    assert len(e.calls)==calls
    assert before=={str(p):execution.digest(p) for p in e.ws.root.rglob('*') if p.is_file()}


def test_live_result_remains_readable_after_current_plan_or_code_changes(published):
    e=published;e.f.answer(e.project,'A different scope',expected_epoch=0,targets=['signal'])
    e.monkeypatch.setattr('app.research_lab.dialogue.execution_code_ref',lambda:'changed')
    r=e.client.get(url(e)+'/result');assert r.status_code==200,r.text
    assert r.json()['provenance']['plan_hash']==e.plan['plan_hash']


def test_live_result_uses_id_not_stored_absolute_directory(published):
    e=published;a=deepcopy(e.attempt);a['directory']='private-other-workspace-not-authority'
    execution.write_json(e.directory/'attempt.json',a)
    with e.ws.connection() as c:
        r=json.loads(c.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.aid,)).fetchone()[0])
        r['run_receipt']=a;c.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(json.dumps(r),e.aid))
    response=e.client.get(url(e)+'/result')
    assert response.status_code==200 and 'private-other-workspace' not in response.text


def test_live_result_rejects_attempt_path_injection(published):
    e=published
    with e.ws.connection() as c:
        r=json.loads(c.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.aid,)).fetchone()[0])
        r['run_receipt']['attempt_id']='../outside'
        c.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(json.dumps(r),e.aid))
    assert e.client.get(url(e)+'/result').status_code==409


@pytest.mark.parametrize('target',['report','snapshot','manifest','plan','approval','binding','fingerprint','spec','bundle'])
def test_live_result_rejects_tampering(published,target):
    e=published
    if target in ['report','snapshot']:
        path=e.directory/('published/report.html' if target=='report' else 'snapshot.parquet');path.write_bytes(b'changed')
    elif target=='manifest':
        a=deepcopy(e.attempt);a['attempt_id']='b'*32;execution.write_json(e.directory/'attempt.json',a)
    elif target in ['fingerprint','spec','bundle']:
        a=deepcopy(e.attempt)
        if target=='fingerprint':a['fingerprint']='0'*64
        elif target=='spec':
            v=json.loads((e.directory/'resolved.json').read_text(encoding='utf-8'));v['spec']['threshold']=9
            execution.write_json(e.directory/'resolved.json',v);a['inputs']['resolved.json']=execution.digest(e.directory/'resolved.json')
        else:
            b=deepcopy(e.bundle);b['sample_count']=100;execution.write_json(e.directory/'published/bundle.json',b)
            a['artifacts']['bundle.json']=execution.digest(e.directory/'published/bundle.json')
        execution.write_json(e.directory/'attempt.json',a)
        with e.ws.connection() as c:
            rec=json.loads(c.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.aid,)).fetchone()[0])
            rec['run_receipt']=a;c.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(json.dumps(rec),e.aid))
    else:
        with e.ws.connection() as c:
            table='flow_v2_plans' if target=='plan' else 'flow_v2_approvals' if target=='approval' else 'flow_v2_starts'
            key='project_id' if target=='plan' else 'approval_id';value=e.project if target=='plan' else e.aid
            v=json.loads(c.execute(f'SELECT document FROM {table} WHERE {key}=?',(value,)).fetchone()[0])
            if target=='plan':v['execution_spec']['threshold']=9
            if target=='approval':v['budget_hash']='0'*64
            if target=='binding':v['plan_hash']='0'*64
            c.execute(f'UPDATE {table} SET document=? WHERE {key}=?',(json.dumps(v),value))
    assert e.client.get(url(e)+'/result').status_code==409
    assert e.client.get(url(e)+'/artifacts/report.html').status_code==409


def test_live_result_scope_whitelist_failure_and_no_bootstrap(published,tmp_path):
    e=published
    for name in ['snapshot.parquet','resolved.json','worker.log','attempt.json']:
        assert e.client.get(url(e)+'/artifacts/'+name).status_code==400
    other=create(e)
    assert e.client.get(f'/projects/{other}/runs/{e.aid}/result').status_code==404
    e.monkeypatch.setattr('app.research_lab.dialogue.getpass.getuser',lambda:'other-owner')
    assert e.client.get(url(e)+'/result').status_code==403
    e.monkeypatch.setattr('app.research_lab.dialogue.getpass.getuser',lambda:'fixture-owner')
    with e.ws.connection() as c:
        r=json.loads(c.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.aid,)).fetchone()[0]);r['status']='failed'
        c.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(json.dumps(r),e.aid))
    assert e.client.get(url(e)+'/result').status_code==409
    e.monkeypatch.setattr('app.api.research_lab.WORKSPACE_ROOT',tmp_path/'missing')
    assert e.client.get(url(e)+'/result').status_code==404 and not (tmp_path/'missing').exists()
