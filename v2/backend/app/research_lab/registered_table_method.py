"""Freeze an explicitly selected task tool and matched trial for formal plan review."""
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Literal
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import Field
from . import table_program as core, specialist_rounds, task_experiment, prototype
from .planning import seal, ResearchWorkspace
from .registered_table_execution import METHOD, Spec, snapshot_identity


class RegisteredInput(core.Contract):
    source_ref: str = Field(pattern=r'^tool:[a-f0-9]{64}$')
    mapping: dict[core.Name, str] = Field(min_length=1)


class RegisteredExecution(core.Contract):
    method_id: Literal['registered_table_program_v1']
    tool_version: str = Field(pattern=r'^task_tool:[a-f0-9]{64}$')
    inputs: dict[core.Name, RegisteredInput] = Field(min_length=1)
    budget: core.Budget


def _source_ref(db,version,item,ref,selection):
    from app.api import research_team_tools as tools
    if ref not in item['material_scope']['materials']:
        raise ValueError('registered_input_reference_not_visible')
    event=tools.validate_source(db,version,ref)
    if event['value']!=item['material_scope']['materials'][ref]:
        raise ValueError('registered_input_reference_changed')
    result=json.loads(event['value'])
    if result.get('operation')=='material_lookup' and result.get('status')=='available':
        ref=result['original_ref']
        event=tools.validate_source(db,version,ref)
        if event['value']!=result['value']:raise ValueError('registered_input_reference_changed')
        result=json.loads(event['value'])
    if (ref not in selection['source_selection']['adopt_refs'] or result.get('operation')!='catalogue_adopt'
            or result.get('status')!='available'):
        raise ValueError('registered_input_requires_selected_adoption')
    return ref


def _compatible(dtype,arrow):
    if dtype=='number':return pa.types.is_integer(arrow) or pa.types.is_floating(arrow)
    if dtype=='boolean':return pa.types.is_boolean(arrow)
    return (pa.types.is_string(arrow) or pa.types.is_large_string(arrow)
            or pa.types.is_date(arrow) or pa.types.is_timestamp(arrow))


def freeze(root,project,version,item,design,selection):
    """Read actual journal/attempt artifacts; never execute or authorize research."""
    from app.api import research_team_tools as tools
    chosen=RegisteredExecution.model_validate(design['execution'])
    scope=dict(project=project,review_version=version)
    validation=item['reply'].get('validation')
    if not validation or validation['method_version']!=seal(design):
        raise ValueError('registered_method_requires_exact_trial')
    path=Path(root)/('team-review-'+version+'.sqlite')
    with specialist_rounds.read_snapshot(path) as db:
        trial_event=tools.validate_source(db,version,validation['trial_ref'])
        if (trial_event['task_id']!=item['task_id'] or trial_event['request_binding']!=item['request_binding']
                or item['material_scope']['materials'].get(validation['trial_ref'])!=trial_event['value']):
            raise ValueError('registered_trial_task_mismatch')
        trial=json.loads(trial_event['value'])
        if (trial.get('operation')!='prototype_run' or trial.get('status')!='matched'
                or trial.get('task_tool_version')!=chosen.tool_version or trial.get('tested_method_design')!=design
                or trial.get('method_version')!=seal(design) or trial.get('actual_output') is None):
            raise ValueError('registered_method_requires_exact_trial')
        tools.require_current_result(root,scope,trial)
        if any(trial.get(key)!=value for key,value in prototype.identity(trial['prototype']).items()):
            raise ValueError('registered_trial_runtime_changed')
        sources=tools.consumed_sources(db,version,item['task_id'],item['request_binding'])
        definitions=[]
        for ref,source in sources.items():
            result=json.loads(source['value'])
            if (result.get('operation')=='prototype_define' and result.get('status')=='defined'
                    and result.get('tool',{}).get('version')==chosen.tool_version):
                event=tools.validate_source(db,version,ref)
                if item['material_scope']['materials'].get(ref)!=event['value']:
                    raise ValueError('registered_tool_definition_not_visible')
                definitions.append((ref,event,result['tool']))
        if len(definitions)!=1:raise ValueError('registered_tool_definition_required')
        definition_ref,definition_event,artifact=definitions[0]
        definition=task_experiment.require(item['task_id'],'method',artifact)
        program={key:definition.model_dump()[key] for key in ('inputs','steps','output')}
        actual_program={key:trial['prototype'][key] for key in ('steps','output')}
        if actual_program!={key:program[key] for key in ('steps','output')} or set(trial['prototype']['tables'])!=set(program['inputs']):
            raise ValueError('registered_trial_program_changed')
        if set(chosen.inputs)!=set(program['inputs']):raise ValueError('registered_input_alias_mismatch')
        input_refs={}
        for alias,input in chosen.inputs.items():
            if input.source_ref not in design['evidence_refs']:
                raise ValueError('registered_input_reference_not_cited')
            input_refs[alias]=_source_ref(db,version,item,input.source_ref,selection)
    source=selection['source']
    snapshot=ResearchWorkspace._snapshot(SimpleNamespace(root=Path(root)),source)
    identity=snapshot_identity(snapshot)
    if identity['snapshot_sha256']!=source.sha256:raise ValueError('registered_source_snapshot_changed')
    schema=pq.read_schema(snapshot)
    if pq.read_metadata(snapshot).num_rows>chosen.budget.max_rows:raise ValueError('registered_source_exceeds_row_budget')
    inputs={}
    for alias,input in chosen.inputs.items():
        columns=trial['prototype']['tables'][alias]['columns']
        if set(input.mapping)!={column['name'] for column in columns}:raise ValueError('registered_input_mapping_mismatch')
        for column in columns:
            original=input.mapping[column['name']]
            if original not in schema.names:raise ValueError('registered_source_column_missing')
            if not _compatible(column['dtype'],schema.field(original).type):raise ValueError('registered_source_column_type_mismatch')
        inputs[alias]=dict(columns=columns,mapping=input.mapping)
    if snapshot_identity(snapshot)!=identity:raise ValueError('registered_source_snapshot_or_schema_changed')
    spec=Spec.model_validate(dict(schema_version='registered_table_execution_v1',method=METHOD,tool=artifact,program=program,
        source=dict(dataset_id=source.dataset_id,source_hash=seal(source.model_dump()),**identity),inputs=inputs,
        output_schema=trial['actual_output']['columns'],budget=chosen.budget.model_dump(),runtime=core.runtime_identity(program))).model_dump()
    proof=dict(task_id=item['task_id'],request_binding=item['request_binding'],definition_ref=definition_ref,
        definition_result_binding=definition_event['result_binding'],trial_ref=validation['trial_ref'],
        trial_result_binding=trial_event['result_binding'],method_version=seal(design),input_refs=input_refs)
    return spec,proof


def compile_plan(binding):
    spec=Spec.model_validate(binding['registered_spec']).model_dump()
    if seal(spec)!=binding['registered_spec_hash']:raise ValueError('registered_spec_binding_changed')
    compiled=dict(schema_version='research_plan_v2',status='ready_for_confirmation',understanding_state='clear',
        approval_status='not_requested',approved=False,execution_started=False,
        semantic_values=dict(output=binding['design']['output']),method_binding=METHOD,method_defaults={},
        program_hash=seal(spec['program']),
        issues=[],questions=[],blockers=[],warnings=[],execution_spec=spec,validation_status='exploratory',method_validation_status='synthetic_trial_matched')
    return dict(compiled,plan_hash=seal(dict(compiler='registered_table_plan_v1',binding=binding)))
