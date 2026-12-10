"""Verified table-result reads over an actual fixed worker output.

The plan/approval envelope is an explicit engineering fixture, not a user
research approval, autonomous plan selection, or a formal case computation.
"""
from copy import deepcopy
import getpass
import json
from pathlib import Path
import shutil

import pytest

from app.research_lab import execution
from app.research_lab.flow_v2 import execution_budget, execution_code_ref
from app.research_lab.planning import canonical, seal
from test_registered_table_execution import scene
from test_research_lab_dialogue_u2 import env


@pytest.fixture
def table_result(env,tmp_path):
    e=env
    project=e.f.create('Fixed engineering output verification.')
    source,spec=scene(tmp_path)
    local=e.ws.root/'table_source.parquet'
    shutil.copyfile(source,local)
    registered=e.f._source(e.d['dataset_id']).model_copy(update=dict(dataset_id=spec['source']['dataset_id'],
        snapshot=local.name,sha256=execution.digest(local),external_allowed=False))
    e.f.register_dataset(registered)
    spec['source']['source_hash']=seal(registered.model_dump())
    source=local
    approval='a'*32
    plan=dict(project_id=project,proposal_id='fixed-formal-proposal',intent_proposal_id=None,epoch=0,
        dataset_id=spec['source']['dataset_id'],execution_spec=spec,source_hash=spec['source']['source_hash'],
        analysis_source_hash='b'*64,capability_ref='c'*64,execution_code_ref=execution_code_ref(),
        execution_budget=execution_budget(),program_hash=seal(spec['program']))
    plan['plan_hash']=seal(plan)
    binding=execution.binding_for_plan(plan,approval)
    assert binding['registered_spec_hash']==seal(spec) and 'admission_hash' not in binding
    attempt=execution.execute(source,spec,e.ws.root/'runs',timeout_seconds=120,plan_binding=binding)
    assert attempt['status']=='succeeded',attempt
    approved=dict(project_id=project,epoch=0,plan_hash=plan['plan_hash'],confirmed_by=getpass.getuser(),
        budget_hash=seal(plan['execution_budget']),model_calls_allowed=0,execution_started=False,approval_id=approval)
    record=dict(approval_id=approval,plan_hash=plan['plan_hash'],status='succeeded',run_receipt=attempt)
    with e.ws.connection() as db:
        db.execute('INSERT INTO flow_v2_plans VALUES(?,?,?)',(project,plan['plan_hash'],canonical(plan)))
        db.execute('INSERT INTO flow_v2_approvals VALUES(?,?,?,?)',(approval,project,plan['plan_hash'],canonical(approved)))
        db.execute('INSERT INTO flow_v2_starts VALUES(?,?)',(approval,canonical(record)))
    session=e.f.read(project)
    session.update(status='approved',plan=dict(plan_hash=plan['plan_hash'],source_hash=plan['source_hash'],compiler='v2'))
    e.f._save(session)
    e.project,e.approval,e.plan,e.attempt=project,approval,plan,attempt
    e.directory=Path(attempt['directory'])
    return e


def test_actual_table_output_is_readonly_previewed_and_downloaded_with_original_authority(table_result):
    e=table_result
    before={str(p):execution.digest(p) for p in e.ws.root.rglob('*') if p.is_file()}
    path=f'/projects/{e.project}/runs/{e.approval}'
    response=e.client.get(path+'/result')
    assert response.status_code==200,response.text
    detail=response.json()
    assert detail['dataset']['method']=='registered_table_program_v1'
    assert 'symbols' not in detail['dataset'] and 'lookback' not in detail['dataset']
    assert detail['bundle']['output']['rows']==600
    preview=detail['table_preview']
    assert preview['total_rows']==600 and preview['shown_rows']==50 and preview['truncated']
    assert preview['rows'][49]==dict(order=49.0,value=49.0,other=49.0)
    assert detail['provenance']['plan_hash']==e.plan['plan_hash']
    assert detail['provenance']['artifacts']['result_table.parquet']==execution.digest(e.directory/'published/result_table.parquet')
    downloaded=e.client.get(path+'/artifacts/result_table.parquet')
    assert downloaded.status_code==200 and downloaded.content==(e.directory/'published/result_table.parquet').read_bytes()
    assert e.client.get(path+'/artifacts/snapshot.parquet').status_code==400
    assert before=={str(p):execution.digest(p) for p in e.ws.root.rglob('*') if p.is_file()}
    assert str(e.directory) not in response.text


def test_published_table_remains_readable_after_current_intent_and_runtime_change(table_result,monkeypatch):
    from app.research_lab import table_program
    e=table_result
    original=table_program.runtime_identity
    monkeypatch.setattr(table_program,'runtime_identity',lambda program:dict(original(program),code_fingerprint='f'*64))
    e.f.answer(e.project,'Changed intent after the original run.',expected_epoch=0,targets=['population'])
    response=e.client.get(f'/projects/{e.project}/runs/{e.approval}/result')
    assert response.status_code==200,response.text
    assert response.json()['provenance']['plan_hash']==e.plan['plan_hash']


@pytest.mark.parametrize('target',['table','bundle','program_binding','approval'])
def test_table_artifacts_and_authority_tampering_remain_rejected(table_result,target):
    e=table_result
    if target=='table':
        (e.directory/'published/result_table.parquet').write_bytes(b'changed')
    elif target in ('bundle','program_binding'):
        name='bundle.json' if target=='bundle' else 'result.json'
        path=e.directory/'published'/name
        value=json.loads(path.read_text(encoding='utf-8'))
        if target=='bundle':value['output']['rows']=999
        else:value['program_hash']='d'*64
        execution.write_json(path,value)
        # Re-seal the transport/manifest fixture: semantic consistency must also
        # reject even when a hostile stored manifest repeats the modified hash.
        attempt=deepcopy(e.attempt);attempt['artifacts'][name]=execution.digest(path)
        execution.write_json(e.directory/'attempt.json',attempt)
        with e.ws.connection() as db:
            record=json.loads(db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.approval,)).fetchone()[0])
            record['run_receipt']=attempt
            db.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(canonical(record),e.approval))
    else:
        with e.ws.connection() as db:
            approved=json.loads(db.execute('SELECT document FROM flow_v2_approvals WHERE approval_id=?',(e.approval,)).fetchone()[0])
            approved['budget_hash']='e'*64
            db.execute('UPDATE flow_v2_approvals SET document=? WHERE approval_id=?',(canonical(approved),e.approval))
    path=f'/projects/{e.project}/runs/{e.approval}'
    assert e.client.get(path+'/result').status_code==409
    assert e.client.get(path+'/artifacts/result_table.parquet').status_code==409
