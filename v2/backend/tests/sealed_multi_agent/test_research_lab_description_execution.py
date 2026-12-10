"""Actual synthetic workers plus a fixed local receipt for the read-only consumer."""
import asyncio
import json
from pathlib import Path
import uuid

from fastapi import FastAPI
import httpx
import pandas as pd
import pytest

from app.api import research_lab as api
from app.research_lab import execution,run_results
from app.research_lab.flow_v2 import ResearchFlowV2,execution_budget
from app.research_lab.planning import ResearchWorkspace,seal,canonical
from test_research_lab_description import material,desc_spec
from test_research_lab_dialogue_u2 import ROUTE


@pytest.fixture(scope='module')
def worker_results(tmp_path_factory):
    root=tmp_path_factory.mktemp('m3-description-workers');items=[]
    for n,invalid in [(21,False),(25,True),(25,False)]:
        folder=root/f'{n}-{invalid}';folder.mkdir()
        f,days=material(n)
        if invalid:f['volume']=0.
        path=folder/'input.parquet';f.to_parquet(path,index=False)
        spec=desc_spec(days)
        attempt=execution.execute(path,spec,folder/'runs')
        assert attempt['status']=='succeeded',attempt
        items.append(dict(path=path,spec=spec,attempt=attempt))
    return items


def test_synthetic_worker_publication_reuse_and_zero_one(worker_results):
    for item,count in zip(worker_results,[2,0,10]):
        a=item['attempt'];directory=Path(a['directory'])
        assert a['model_calls']==0 and a['peak_rss_bytes']<2*1024**3
        assert set(a['artifacts'])==execution.artifact_names(item['spec']['method'])
        assert execution.read_attempt(directory)==a
        result=json.loads((directory/'published/result.json').read_bytes())
        assert result['observation_count']==count
        assert result['source_ref']['snapshot_sha256']==execution.digest(item['path'])
        assert execution.execute(item['path'],item['spec'],directory.parent)==a
        assert not (directory/'staging').exists() and not (directory.parent/'execution.lock').exists()


def test_description_cancel_never_publishes(tmp_path):
    frame,days=material(21);path=tmp_path/'input.parquet';frame.to_parquet(path,index=False)
    a=execution.execute(path,desc_spec(days),tmp_path/'runs',cancel_requested=lambda:True)
    assert a['status']=='cancelled' and not (Path(a['directory'])/'published').exists()


def test_description_failed_snapshot_is_execution_failure(tmp_path):
    _,days=material(21);path=tmp_path/'broken.parquet';path.write_bytes(b'not parquet')
    a=execution.execute(path,desc_spec(days),tmp_path/'runs')
    assert a['status']=='failed' and not (Path(a['directory'])/'published').exists()


def test_unbound_description_receipt_is_rejected_readonly(worker_results,monkeypatch):
    item=worker_results[0];attempt=item['attempt'];directory=Path(attempt['directory']);root=directory.parent.parent
    ws=ResearchWorkspace(root)
    flow=ResearchFlowV2(ws,ROUTE)
    source=dict(dataset_id='synthetic-description',snapshot='input.parquet',sha256=execution.digest(item['path']),
        symbols=item['spec']['symbols'],calendar=item['spec']['calendar'],available_time='unknown',
        volume_unit='lot',adjustment='close_times_factor',research_allowed=True,external_allowed=False)
    flow.register_dataset(source)
    project=flow.create('描述量比分布：合成固定交接回执，不是正式批准。',source['dataset_id'])
    resolved=json.loads((directory/'resolved.json').read_bytes());aid=uuid.uuid4().hex
    plan=dict(project_id=project,epoch=0,execution_spec=item['spec'],execution_budget=execution_budget(),
        execution_code_ref=seal(resolved['code']),source_hash=seal(source),analysis_source_hash=seal(source),capability_ref='a'*64)
    plan['plan_hash']=seal(plan)
    approval=dict(project_id=project,epoch=0,plan_hash=plan['plan_hash'],confirmed_by=flow.owner,
        budget_hash=seal(plan['execution_budget']),model_calls_allowed=0,execution_started=False,approval_id=aid)
    record=dict(approval_id=aid,plan_hash=plan['plan_hash'],status='succeeded',run_receipt=attempt)
    with ws.connection() as c:
        c.execute('INSERT INTO flow_v2_plans VALUES (?,?,?)',(project,plan['plan_hash'],canonical(plan)))
        c.execute('INSERT INTO flow_v2_approvals VALUES (?,?,?,?)',(aid,project,plan['plan_hash'],canonical(approval)))
        c.execute('INSERT INTO flow_v2_starts VALUES (?,?)',(aid,canonical(record)))
    monkeypatch.setattr(execution,'execute',lambda *a,**k:pytest.fail('GET must not execute'))
    monkeypatch.setattr(pd,'read_parquet',lambda *a,**k:pytest.fail('GET must not read observation rows'))
    monkeypatch.setattr(api,'WORKSPACE_ROOT',root)
    app=FastAPI();app.include_router(api.router,prefix='/api/v2')
    before={p.relative_to(root).as_posix():execution.digest(p) for p in root.rglob('*') if p.is_file()}
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('127.0.0.1',1)),base_url='http://127.0.0.1') as client:
            base=f'/api/v2/research-lab/projects/{project}/runs/{aid}'
            response=await client.get(base+'/result');assert response.status_code==409,response.text
            for name in ['report.html','result.json','bundle.json']:
                r=await client.get(base+'/artifacts/'+name)
                assert r.status_code==409
            assert (await client.get(base+'/artifacts/observations.parquet')).status_code==400
    asyncio.run(check())
    assert before=={p.relative_to(root).as_posix():execution.digest(p) for p in root.rglob('*') if p.is_file()}
