"""Offline process-death faults; no model, external source or recovery claim."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from app.research_lab.flow import ResearchFlow
from test_atomic_dataset_registration import inputs
from test_research_lab_dialogue_u2 import env, ROUTE, create, grant, invoke


SCRIPT = r'''
from contextlib import contextmanager
import json, os, sys
from types import SimpleNamespace
from pathlib import Path
from app.research_lab.flow import ResearchFlow
from app.research_lab.flow_v2 import ResearchFlowV2
from app.research_lab.planning import ResearchWorkspace
p=json.loads(sys.stdin.readline())
if p['mode'] in ('hold', 'enter'):
    flow=ResearchFlow.__new__(ResearchFlow)
    flow.ws=SimpleNamespace(root=Path(p['root']))
    flow.owner='fixed-owner'
    with flow._write():
        print('entered', flush=True)
        if p['mode']=='hold': sys.stdin.read(1)
else:
    flow=ResearchFlowV2(ResearchWorkspace(p['root']),p['route'])
    original=flow.ws.connection
    @contextmanager
    def connection(readonly=False):
        with original(readonly=readonly) as db:
            if not readonly and p['mode']=='uncommitted':
                def fault(sql):
                    if sql.startswith('INSERT INTO flow_v2_facts'): os._exit(73)
                db.set_trace_callback(fault)
            yield db
        if not readonly and p['mode']=='committed': os._exit(73)
    flow.ws.connection=connection
    flow.create_dataset_with_facts(p['source'],p['facts'])
    print('registered', flush=True)
'''


def child(root, mode, **payload):
    process=subprocess.Popen([sys.executable,'-B','-c',SCRIPT],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,
        cwd=Path(__file__).resolve().parents[1],
        env=dict(os.environ,PYTHONPATH=str(Path(__file__).resolve().parents[1])))
    process.stdin.write(json.dumps(dict(root=str(root),mode=mode,**payload))+'\n')
    # JSON ends at EOF except for the holder, which waits for an external kill.
    if mode=='hold':
        process.stdin.flush()
    else:
        process.stdin.close()
    return process


def finish(process, expected=0):
    process.wait(timeout=15)
    assert process.returncode==expected,process.stderr.read()
    return process.stdout.read()


def bare_flow(root):
    from types import SimpleNamespace
    root.mkdir(parents=True,exist_ok=True)
    flow=ResearchFlow.__new__(ResearchFlow)
    flow.ws=SimpleNamespace(root=root)
    flow.owner='fixed-owner'
    return flow


def test_process_death_releases_mutex_and_workspaces_are_independent(tmp_path):
    flow=bare_flow(tmp_path/'one')
    other=bare_flow(tmp_path/'two')
    holder=child(flow.ws.root,'hold')
    try:
        assert holder.stdout.readline().strip()=='entered'
        with pytest.raises(FileExistsError),flow._write():
            pytest.fail('same workspace must be exclusive')
        with other._write():
            pass
    finally:
        holder.kill()
        holder.wait(timeout=15)
    assert finish(child(flow.ws.root,'enter')).strip()=='entered'


def test_ordinary_exception_releases_mutex(tmp_path):
    flow=bare_flow(tmp_path/'workspace')
    with pytest.raises(RuntimeError,match='fixed fault'),flow._write():
        raise RuntimeError('fixed fault')
    assert finish(child(flow.ws.root,'enter')).strip()=='entered'


def test_normal_understanding_transport_does_not_hold_flow_mutex(env,monkeypatch):
    from app.research_lab.understanding_v2_channel import PROTOCOL
    original=PROTOCOL.send
    def transport(*args,**kwargs):
        with env.f._write():
            pass
        return original(*args,**kwargs)
    monkeypatch.setattr(PROTOCOL,'send',transport)
    project=create(env)
    response=invoke(env,project,grant(env,project))
    assert response.status_code==200,response.text
    assert response.json()['status']=='returned' and len(env.calls)==1


@pytest.mark.parametrize('point',['uncommitted','committed'])
def test_registration_process_exit_preserves_atomic_pair_and_admin_revocation(env,point):
    source,facts=inputs(env)
    payload=dict(route=ROUTE,source=source.model_dump(),facts=facts.model_dump())
    finish(child(env.ws.root,point,**payload),expected=73)
    with env.ws.connection(readonly=True) as db:
        counts=[db.execute('SELECT count(*) FROM '+table+' WHERE dataset_id=?',
            (source.dataset_id,)).fetchone()[0] for table in ('flow_sources','flow_v2_facts')]
    assert counts==([0,0] if point=='uncommitted' else [1,1])
    # A fresh process reuses the existing atomic registration, never half a pair.
    assert finish(child(env.ws.root,'register',**payload)).strip()=='registered'
    original_facts=env.f._dataset_facts(source.dataset_id).model_dump()
    env.f.register_dataset(source.model_copy(update={'research_allowed':False}))
    with pytest.raises(ValueError,match='registration changed'):
        env.f.create_dataset_with_facts(source,facts)
    assert env.f._source(source.dataset_id).research_allowed is False
    with env.ws.connection(readonly=True) as db:
        assert json.loads(db.execute('SELECT document FROM flow_v2_facts WHERE dataset_id=?',
            (source.dataset_id,)).fetchone()[0])==original_facts
