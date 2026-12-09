"""Frozen registered table programs over one trusted Parquet snapshot; no authorization writer."""
import hashlib
import html
import json
from pathlib import Path
from typing import Literal

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import Field, ValidationInfo, model_validator

from . import table_program as core, task_experiment
from .planning import seal

METHOD = 'registered_table_program_v1'
ARTIFACTS = {'result.json','bundle.json','report.html','result_table.parquet'}
Digest = str


class Source(core.Contract):
    dataset_id: str = Field(min_length=1)
    source_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    snapshot_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    schema_hash: str = Field(pattern=r'^[a-f0-9]{64}$')


class Tool(core.Contract):
    task_id: str = Field(min_length=1)
    author: Literal['method']
    definition: task_experiment.Definition
    version: str = Field(pattern=r'^task_tool:[a-f0-9]{64}$')


class Input(core.Contract):
    columns: list[core.Column] = Field(min_length=1)
    mapping: dict[core.Name,str]

    @model_validator(mode='after')
    def exact_columns(self):
        names=[column.name for column in self.columns]
        if len(set(names))!=len(names) or set(self.mapping)!=set(names) or any(not name for name in self.mapping.values()):
            raise ValueError('input column mapping differs from declared columns')
        return self


class Runtime(core.Contract):
    operator_versions: dict[str,str]
    code_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    dependency_versions: dict[str,str]


class Spec(core.Contract):
    schema_version: Literal['registered_table_execution_v1']
    method: Literal['registered_table_program_v1']
    tool: Tool
    program: core.Program
    source: Source
    inputs: dict[core.Name,Input]
    output_schema: list[core.Column] = Field(min_length=1)
    budget: core.Budget
    runtime: Runtime

    @model_validator(mode='after')
    def binding(self,info:ValidationInfo):
        artifact=self.tool.model_dump()
        body={key:value for key,value in artifact.items() if key!='version'}
        if artifact['version']!='task_tool:'+seal(body):raise ValueError('tool artifact version mismatch')
        definition=self.tool.definition.model_dump()
        current=(info.context or {}).get("current_runtime",True)
        program=core.validate_program(self.program) if current else self.program
        if program.model_dump()!={key:definition[key] for key in ('inputs','steps','output')}:
            raise ValueError('program differs from registered tool')
        if set(self.inputs)!=set(program.inputs):raise ValueError('program input aliases differ from mapping')
        if current and self.runtime.model_dump()!=core.runtime_identity(program):raise ValueError('registered program runtime changed')
        if self.runtime.operator_versions!={step.operation:step.operator_version for step in program.steps}:
            raise ValueError('frozen runtime does not match program operators')
        names=[column.name for column in self.output_schema]
        if len(set(names))!=len(names):raise ValueError('duplicate output column')
        if len(self.inputs)>self.budget.max_tables or len(program.steps)>self.budget.max_steps:
            raise ValueError('program exceeds frozen budget')
        if any(len(value.columns)>self.budget.max_columns for value in self.inputs.values()) or len(names)>self.budget.max_columns:
            raise ValueError('declared columns exceed frozen budget')
        return self


def validate_spec(raw):
    return Spec.model_validate(raw,context={'current_runtime':True})


def archived_spec(raw,*,code):
    """Verify a frozen artifact without authorizing or invoking an old executable."""
    value=Spec.model_validate(raw,context={'current_runtime':False})
    if (not isinstance(code,dict) or value.runtime.code_fingerprint!=code.get('table_program.py')
            or any(not isinstance(name,str) or Path(name).name!=name or not isinstance(digest,str)
                   or len(digest)!=64 or set(digest)-set('0123456789abcdef') for name,digest in code.items())):
        raise ValueError('frozen program runtime differs from resolved code')
    return value


def _digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def snapshot_identity(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file():raise ValueError('snapshot must be a real local file')
    return dict(snapshot_sha256=_digest(path),schema_hash=hashlib.sha256(pq.read_schema(path).serialize().to_pybytes()).hexdigest())


def _arrow_schema(columns):
    types={'number':pa.float64(),'label':pa.string(),'boolean':pa.bool_()}
    return pa.schema([pa.field(column['name'],types[column['dtype']]) for column in columns])


def resolve_inputs(snapshot,spec):
    spec=validate_spec(spec)
    actual=snapshot_identity(snapshot)
    if any(actual[key]!=getattr(spec.source,key) for key in actual):raise ValueError('snapshot or schema identity changed')
    metadata=pq.read_metadata(snapshot)
    if metadata.num_rows>spec.budget.max_rows:raise ValueError('source rows exceed frozen budget')
    schema=pq.read_schema(snapshot)
    requested={name for value in spec.inputs.values() for name in value.mapping.values()}
    if requested-set(schema.names):raise ValueError('input maps an unknown source column')
    selected=pq.read_table(snapshot,columns=sorted(requested)).to_pydict()
    tables={}
    for alias,value in spec.inputs.items():
        rows=[]
        for index in range(metadata.num_rows):
            row={}
            for column in value.columns:
                original=selected[value.mapping[column.name]][index]
                # Dates remain labelled ISO values; there is no timezone or unit inference.
                source_type=schema.field(value.mapping[column.name]).type
                if original is not None and column.dtype=='label' and (pa.types.is_date(source_type) or pa.types.is_timestamp(source_type)):
                    original=original.isoformat()
                row[column.name]=original
            rows.append(row)
        tables[alias]=core.Table.model_validate(dict(columns=[column.model_dump() for column in value.columns],rows=rows))
    return tables


def build_bundle(result):
    return dict(schema_version='registered_table_bundle_v1',execution_status=result['execution_status'],
        **{key:result[key] for key in ('method','tool_version','program_hash','source','output','runtime','budget','steps')},
        summary=f"{result['output']['rows']} rows in {result['output']['name']}.",limitations=[])


def render_report(bundle):
    rows=''.join('<tr><td>'+html.escape(column['name'])+'</td><td>'+html.escape(column['dtype'])+'</td></tr>'
        for column in bundle['output']['columns'])
    return '<!doctype html><html><meta charset="utf-8"><title>Research result</title><h1>Research result</h1><p>'+html.escape(bundle['summary'])+'</p><table><tr><th>Column</th><th>Type</th></tr>'+rows+'</table></html>'


def run(snapshot,spec,stage,*,code_ref,plan_binding=None):
    spec=validate_spec(spec)
    tables=resolve_inputs(snapshot,spec)
    calculated=core.execute(spec.program,tables,budget=spec.budget)
    columns=[column.model_dump() for column in spec.output_schema]
    if calculated['table']['columns']!=columns:raise ValueError('actual output differs from approved schema')
    stage=Path(stage)
    table=pa.Table.from_pylist(calculated['table']['rows'],schema=_arrow_schema(columns))
    pq.write_table(table,stage/'result_table.parquet')
    result=dict(schema_version='registered_table_result_v1',method=METHOD,execution_status='succeeded',
        tool_version=spec.tool.version,program_hash=seal(spec.program.model_dump()),runtime=spec.runtime.model_dump(),
        source=spec.source.model_dump(),inputs={key:value.model_dump() for key,value in spec.inputs.items()},
        budget=spec.budget.model_dump(),output=dict(name=spec.program.output,columns=columns,rows=table.num_rows,
            sha256=_digest(stage/'result_table.parquet')),steps=calculated['steps'],
        execution_code_ref=code_ref,plan_binding=plan_binding)
    validate_result(result,spec,snapshot_hash=spec.source.snapshot_sha256,code_ref=code_ref,plan_binding=plan_binding)
    bundle=build_bundle(result)
    from .execution import write_json
    write_json(stage/'result.json',result);write_json(stage/'bundle.json',bundle)
    (stage/'report.html').write_text(render_report(bundle),encoding='utf-8')
    return result


def validate_result(result,spec,*,snapshot_hash,code_ref,plan_binding,archived_code=None):
    spec=validate_spec(spec) if archived_code is None else archived_spec(spec,code=archived_code)
    keys={'schema_version','method','execution_status','tool_version','program_hash','runtime','source','inputs','budget','output','steps','execution_code_ref','plan_binding'}
    if not isinstance(result,dict) or set(result)!=keys:raise ValueError('invalid registered result fields')
    expected=dict(schema_version='registered_table_result_v1',method=METHOD,execution_status='succeeded',
        tool_version=spec.tool.version,program_hash=seal(spec.program.model_dump()),runtime=spec.runtime.model_dump(),
        source=spec.source.model_dump(),inputs={key:value.model_dump() for key,value in spec.inputs.items()},
        budget=spec.budget.model_dump(),execution_code_ref=code_ref,plan_binding=plan_binding)
    if any(result[key]!=value for key,value in expected.items()) or snapshot_hash!=spec.source.snapshot_sha256:
        raise ValueError('registered result provenance differs from approved program')
    output=result['output']
    if (not isinstance(output,dict) or set(output)!={'name','columns','rows','sha256'}
            or output['name']!=spec.program.output or output['columns']!=[c.model_dump() for c in spec.output_schema]
            or type(output['rows']) is not int or not 0<=output['rows']<=spec.budget.max_rows
            or not isinstance(output['sha256'],str) or len(output['sha256'])!=64 or set(output['sha256'])-set('0123456789abcdef')):
        raise ValueError('registered output manifest mismatch')
    if not isinstance(result['steps'],list) or len(result['steps'])!=len(spec.program.steps):raise ValueError('incomplete program steps')
    for step,actual in zip(spec.program.steps,result['steps'],strict=True):
        if (not isinstance(actual,dict) or set(actual)!={'id','operation','operator_version','rows','columns'}
                or any(actual[key]!=getattr(step,key) for key in ('id','operation','operator_version'))
                or type(actual['rows']) is not int or not 0<=actual['rows']<=spec.budget.max_rows
                or type(actual['columns']) is not int or not 1<=actual['columns']<=spec.budget.max_columns):
            raise ValueError('program step manifest mismatch')
    return result


def validate_artifacts(directory,resolved):
    directory=Path(directory)
    if directory.is_symlink() or {p.name for p in directory.iterdir()}!=ARTIFACTS:
        raise ValueError('registered artifact set mismatch')
    if any(p.is_symlink() or not p.is_file() for p in directory.iterdir()):raise ValueError('invalid registered artifact path')
    result=json.loads((directory/'result.json').read_text(encoding='utf-8'))
    bundle=json.loads((directory/'bundle.json').read_text(encoding='utf-8'))
    spec=archived_spec(resolved['spec'],code=resolved['code'])
    validate_result(result,spec,snapshot_hash=resolved['snapshot_sha256'],code_ref=seal(resolved['code']),plan_binding=resolved.get('plan_binding'),archived_code=resolved['code'])
    path=directory/'result_table.parquet'
    if _digest(path)!=result['output']['sha256']:raise ValueError('result table hash mismatch')
    if pq.read_metadata(path).num_rows!=result['output']['rows'] or pq.read_schema(path)!=_arrow_schema(result['output']['columns']):
        raise ValueError('result table schema or row count mismatch')
    if bundle!=build_bundle(result) or (directory/'report.html').read_text(encoding='utf-8')!=render_report(bundle):
        raise ValueError('registered bundle or report mismatch')
    return result,bundle
