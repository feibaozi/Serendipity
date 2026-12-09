"""Formal controlled-program runtime; fixed local fixtures, no model or research case."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from app.research_lab import registered_table_execution as runtime
from app.research_lab import execution,table_program,task_experiment
from app.research_lab.planning import seal


def scene(tmp_path):
    source=tmp_path/'source.parquet'
    pq.write_table(pa.table(dict(local_key=list(range(600)),local_value=[float(i) for i in range(600)],
        label=['2026-12-01 09:30:00+08:00']*600)),source)
    cols=[dict(name='order',dtype='number',meaning='input order'),dict(name='value',dtype='number',meaning='input value')]
    program=dict(inputs=['a','b'],steps=[dict(id='joined',operation='keyed_join',operator_version='1',
        inputs=['a','b'],parameters=dict(keys=['order'],mode='left',cardinality='one_to_one',
            right_columns=[dict(source='value',output='other')]))],output='joined')
    artifact=task_experiment.define('method-task','method',dict(name='join_values',**program))
    identity=runtime.snapshot_identity(source)
    spec=dict(schema_version='registered_table_execution_v1',method=runtime.METHOD,tool=artifact,program=program,
        source=dict(dataset_id='registered-local',source_hash='a'*64,**identity),
        inputs={alias:dict(columns=deepcopy(cols),mapping=dict(order='local_key',value='local_value')) for alias in ('a','b')},
        output_schema=[*cols,dict(name='other',dtype='number',meaning='input value')],
        budget=dict(max_rows=1000,max_columns=32,max_tables=8,max_steps=32,
            max_input_bytes=2_000_000,max_output_bytes=2_000_000,sql_vm_steps=1_000_000),
        runtime=table_program.runtime_identity(program))
    return source,spec


@pytest.mark.parametrize('change', [None, 'source', 'dataset'])
def test_formal_plan_binding_uses_registered_spec_without_daily_admission(tmp_path, change):
    _, spec = scene(tmp_path)
    plan = dict(plan_hash='1' * 64, dataset_id=spec['source']['dataset_id'],
        source_hash=spec['source']['source_hash'], execution_spec=spec,
        execution_budget=dict(seconds=30, memory_bytes=2 * 1024**3))
    if change == 'source':
        plan['source_hash'] = '2' * 64
    if change == 'dataset':
        plan['dataset_id'] = 'another-source'
    if change:
        with pytest.raises(ValueError, match='source binding'):
            execution.binding_for_plan(plan, '3' * 32)
        return
    assert execution.binding_for_plan(plan, '3' * 32) == dict(
        plan_hash=plan['plan_hash'], approval_id='3' * 32, source_hash=plan['source_hash'],
        registered_spec_hash=seal(spec), budget_hash=seal(plan['execution_budget']))


@pytest.mark.parametrize('field', ['registered_spec_hash', 'source_hash'])
def test_different_approved_program_never_launches_worker(tmp_path, monkeypatch, field):
    source, spec = scene(tmp_path)
    binding = dict(plan_hash='1' * 64, approval_id='2' * 32, source_hash=spec['source']['source_hash'],
                   registered_spec_hash=seal(spec), budget_hash='3' * 64)
    binding[field] = '4' * 64
    monkeypatch.setattr(execution.subprocess, 'Popen', lambda *a, **k: pytest.fail('Unexpected worker launch'))
    with pytest.raises(ValueError, match='plan binding mismatch'):
        execution.execute(source, spec, tmp_path / 'runs', plan_binding=binding)
    assert not (tmp_path / 'runs').exists()


def test_actual_formal_worker_preserves_full_mapped_program_and_publishes_verified_table(tmp_path):
    source,spec=scene(tmp_path)
    assert runtime.validate_spec(spec).model_dump()==spec
    state=execution.execute(source,spec,tmp_path/'runs',timeout_seconds=30)
    assert state['status']=='succeeded',state
    directory=Path(state['directory'])
    assert set(state['inputs'])=={'snapshot.parquet','resolved.json'}
    assert set(state['artifacts'])=={'result.json','bundle.json','report.html','result_table.parquet'}
    resolved=json.loads((directory/'resolved.json').read_text(encoding='utf-8'))
    result,bundle=runtime.validate_artifacts(directory/'published',resolved)
    table=pq.read_table(directory/'published/result_table.parquet')
    assert table.num_rows==600 and table.column_names==['order','value','other']
    assert table.to_pylist()[-1]==dict(order=599.0,value=599.0,other=599.0)
    assert result['output']['rows']==600 and result['steps'][0]['rows']==600
    assert result['execution_status']=='succeeded' and 'matched' not in result
    assert 'expectation' not in resolved['spec']
    assert bundle==runtime.build_bundle(result)
    assert execution.read_attempt(directory)==state
    repeat=execution.execute(source,spec,tmp_path/'runs',timeout_seconds=30)
    assert repeat['attempt_id']==state['attempt_id']
    (directory/'published/result_table.parquet').write_bytes(b'changed result')
    with pytest.raises(ValueError):runtime.validate_artifacts(directory/'published',resolved)


@pytest.mark.parametrize('change', ['expectation','program','mapping','unknown_alias','tool','runtime','output'])
def test_strict_spec_rejects_extra_fields_and_unbound_semantics(tmp_path,change):
    _,spec=scene(tmp_path)
    if change=='expectation':spec['expectation']={}
    elif change=='program':spec['program']['output']='a'
    elif change=='mapping':spec['inputs']['a']['mapping']['unknown']='label'
    elif change=='unknown_alias':spec['inputs']['extra']=deepcopy(spec['inputs']['a'])
    elif change=='tool':spec['tool']['version']='task_tool:'+'b'*64
    elif change=='runtime':spec['runtime']['code_fingerprint']='c'*64
    else:spec['output_schema'][0]['name']='value'
    with pytest.raises(ValueError):runtime.validate_spec(spec)


def test_source_and_declared_output_mismatches_never_publish_success(tmp_path):
    source,spec=scene(tmp_path)
    changed=deepcopy(spec);changed['source']['snapshot_sha256']='d'*64
    state=execution.execute(source,changed,tmp_path/'changed-source',timeout_seconds=30)
    assert state['status']=='failed' and not (Path(state['directory'])/'published').exists()
    changed=deepcopy(spec);changed['output_schema'][0]['meaning']='Different approved meaning.'
    state=execution.execute(source,changed,tmp_path/'changed-output',timeout_seconds=30)
    assert state['status']=='failed' and not (Path(state['directory'])/'published').exists()


def test_cancel_and_unapproved_binding_do_not_launch_a_program(tmp_path,monkeypatch):
    source,spec=scene(tmp_path)
    monkeypatch.setattr(execution.subprocess,'Popen',lambda *a,**k:pytest.fail('Cancelled program launched a child'))
    state=execution.execute(source,spec,tmp_path/'cancelled',timeout_seconds=30,cancel_requested=lambda:True)
    assert state['status']=='cancelled' and not (Path(state['directory'])/'published').exists()
    with pytest.raises(ValueError,match='plan binding'):
        execution.execute(source,spec,tmp_path/'bad-binding',timeout_seconds=30,plan_binding={'approval_id':'forged'})



def test_archived_success_uses_frozen_runtime_but_cannot_authorize_new_execution(tmp_path,monkeypatch):
    source,spec=scene(tmp_path)
    state=execution.execute(source,spec,tmp_path/'runs',timeout_seconds=30)
    assert state['status']=='succeeded',state
    directory=Path(state['directory'])
    resolved=json.loads((directory/'resolved.json').read_text(encoding='utf-8'))
    before={str(p):execution.digest(p) for p in directory.rglob('*') if p.is_file()}
    actual=table_program.runtime_identity
    monkeypatch.setattr(table_program,'runtime_identity',lambda program:dict(actual(program),code_fingerprint='f'*64))
    with pytest.raises(ValueError):runtime.validate_spec(spec)
    with pytest.raises(ValueError):execution.execute(source,spec,tmp_path/'new-run',timeout_seconds=30)
    result,_=runtime.validate_artifacts(directory/'published',resolved)
    assert result['program_hash']==seal(spec['program'])
    assert before=={str(p):execution.digest(p) for p in directory.rglob('*') if p.is_file()}
    altered=deepcopy(resolved);altered['code']['table_program.py']='e'*64
    with pytest.raises(ValueError):runtime.validate_artifacts(directory/'published',altered)
    altered=deepcopy(resolved);altered['snapshot_sha256']='d'*64
    with pytest.raises(ValueError):runtime.validate_artifacts(directory/'published',altered)
    (directory/'published/result_table.parquet').write_bytes(b'altered archived output')
    with pytest.raises(ValueError):runtime.validate_artifacts(directory/'published',resolved)
