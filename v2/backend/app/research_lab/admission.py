"""Read-only fixed catalogues and metadata admission, never observation computation."""
from dataclasses import asdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from .metrics import DEFINITIONS

ASSOCIATION = 'daily_volume_association_v1'
DESCRIPTION = 'daily_metric_description_v1'


def _seal(value):
    text=json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def definition_refs(method_id):
    if method_id not in (ASSOCIATION,DESCRIPTION):raise ValueError('unknown method')
    definitions=DEFINITIONS if method_id==ASSOCIATION else DEFINITIONS[:1]
    return [dict(metric_id=d.metric_id,version=d.version,definition_hash=d.definition_hash) for d in definitions]


def calendar_ready(method_id,calendar):
    if method_id not in (ASSOCIATION,DESCRIPTION):raise ValueError('unknown method')
    if calendar!=sorted(set(calendar)):return False
    try:
        if any(date.fromisoformat(d).isoformat()!=d for d in calendar):return False
    except (ValueError,TypeError):return False
    return len(calendar)>=(26 if method_id==ASSOCIATION else 21)


def metric_catalogue():
    code=Path(__file__).with_name('metrics.py')
    code_hash=hashlib.sha256(code.read_bytes()).hexdigest()
    return dict(schema_version='research_metric_catalogue_v1',items=[dict(asdict(d),
        definition_hash=d.definition_hash,code_ref='app.research_lab.metrics:'+d.evaluator_id,
        code_hash=code_hash,test_ref='v2/backend/tests/test_research_lab_metrics.py',
        observations_materialized=False) for d in DEFINITIONS])


def method_catalogue():
    return dict(schema_version='research_method_catalogue_v1',items=[
        dict(method_id=m,purpose='association' if m==ASSOCIATION else 'description',mode='retrospective',
            minimum_calendar_sessions=26 if m==ASSOCIATION else 21,
            execution_available=True,calculation_available=True,plan_entry_available=True,implementation_status='implemented',
            definition_refs=definition_refs(m),sample_policy='ratio_return_intersection' if m==ASSOCIATION else 'ratio_only',
            required_fields=['stock_code','trade_date','volume','close','adj_factor'] if m==ASSOCIATION else ['stock_code','trade_date','volume'])
        for m in (ASSOCIATION,DESCRIPTION)])


def registration_admission(program,spec):
    """Registration keeps the existing complete daily format/quality and source contract."""
    blockers=[]
    if program is None or spec is None:
        blockers.append('diagnostics_missing')
    else:
        if not program['quality_ready']:blockers.append('data_checks_not_ready')
        sem=spec['semantics']
        if not sem['confirmed']:blockers.append('source_semantics_not_confirmed')
        if not sem['research_allowed']:blockers.append('research_not_allowed')
        if sem['volume_unit']=='unknown':blockers.append('volume_unit_unknown')
        if sem['adjustment']=='unknown':blockers.append('adjustment_unknown')
    return dict(ready=not blockers,blockers=blockers,scope='daily_full_format_registration_not_method_admission')


def assess_method(method_id,source,facts,program,spec):
    """Metadata-only structural readiness. Valid observations are deliberately unknown."""
    refs=definition_refs(method_id)
    registration=registration_admission(program,spec)
    blockers=list(registration['blockers']);warnings=[]
    if program is not None and program['sha256']!=source['sha256']:raise ValueError('profile source binding mismatch')
    if facts is None:blockers.append('capability_missing')
    elif (facts['dataset_id']!=source['dataset_id'] or facts['calendar']!=source['calendar'] or
          facts['symbols']!=source['symbols'] or facts['research_allowed']!=source['research_allowed']):
        raise ValueError('capability source binding mismatch')
    if spec is not None and (source['calendar']!=spec['calendar'] or source['symbols']!=spec['symbols']):
        raise ValueError('scope binding mismatch')
    if not source['research_allowed']:blockers.append('research_not_authorized')
    if not calendar_ready(method_id,source['calendar']):blockers.append('insufficient_or_invalid_calendar')
    required={'stock_code','trade_date','volume'}
    numeric={'volume'}
    if method_id==ASSOCIATION:
        required|={'close','adj_factor'};numeric|={'close','adj_factor'}
        if facts is not None and facts['quality_ready'] is not True:blockers.append('association_quality_not_ready')
        if facts is not None and not facts['adjustment_verified']:blockers.append('unverified_adjustment')
    if facts is not None:
        if not required.issubset(facts['fields']):blockers.append('missing_metric_fields')
        if not numeric.issubset(facts['numeric_fields']):blockers.append('unverified_numeric_types')
    if source['available_time']=='unknown':warnings.append('historical_availability_unknown_retrospective_only')
    warnings.append('valid_observations_not_computed')
    scope=dict(symbols=source['symbols'],calendar=source['calendar'])
    value=dict(schema_version='method_admission_v1',method_id=method_id,definition_refs=refs,
        source_ref=_seal(source),profile_ref=_seal(program) if program is not None else None,
        capability_ref=_seal(facts) if facts is not None else None,scope_ref=_seal(scope),
        ready=not blockers,blockers=list(dict.fromkeys(blockers)),warnings=warnings,
        assessment='metadata_structural_only',valid_observations=None,
        potential_observations=len(source['symbols'])*max(0,len(source['calendar'])-(25 if method_id==ASSOCIATION else 20)),
        execution_available=True,sample_policy='ratio_return_intersection' if method_id==ASSOCIATION else 'ratio_only')
    return dict(value,admission_hash=_seal(value))


def project_admissions(source,facts,preview):
    program=preview['program'] if preview else None
    spec=preview['spec'] if preview else None
    return dict(registration_admission=registration_admission(program,spec),
        metric_capabilities=metric_capabilities(source,facts,program,spec),method_admissions=[
        assess_method(m,source,facts,program,spec) for m in (ASSOCIATION,DESCRIPTION)])


def metric_capabilities(source,facts,program,spec):
    result=[]
    for d in DEFINITIONS:
        blockers=list(registration_admission(program,spec)['blockers'])
        is_return=d.metric_id=='adjusted_close_return_5'
        fields={'close','adj_factor'} if is_return else {'volume'}
        minimum=6 if is_return else 21
        if facts is None:blockers.append('capability_missing')
        else:
            if not fields.issubset(facts['numeric_fields']):blockers.append('unverified_numeric_types')
            if is_return and not facts['adjustment_verified']:blockers.append('unverified_adjustment')
        if not source['research_allowed']:blockers.append('research_not_authorized')
        if source['calendar']!=sorted(set(source['calendar'])) or len(source['calendar'])<minimum:
            blockers.append('insufficient_or_invalid_calendar')
        result.append(dict(metric_id=d.metric_id,version=d.version,definition_hash=d.definition_hash,
            ready=not blockers,blockers=list(dict.fromkeys(blockers)),assessment='metadata_structural_only',
            valid_observations=None,potential_observations=len(source['symbols'])*max(0,len(source['calendar'])-minimum+1)))
    return result


def association_observation_refs(artifacts,*,definition_refs=None):
    """Project verified old artifacts without retroactively assigning definition versions."""
    if any(not re.fullmatch('[0-9a-f]{64}',artifacts[n]) for n in ('samples.parquet','result.json')):
        raise ValueError('invalid artifact hash')
    refs=[]
    definitions={d['metric_id']:d for d in definition_refs} if definition_refs is not None else {}
    for name,column,unit,metric_id in [('volume_ratio','ratio','multiple','volume_ratio_20_mean_excl_current'),
            ('adjusted_return','outcome','percent','adjusted_close_return_5'),('event','event','boolean','volume_ratio_ge_2')]:
        definition=definitions.get(metric_id)
        refs.append(dict(name=name,artifact_name='samples.parquet',artifact_sha256=artifacts['samples.parquet'],
            column=column,unit=unit,definition_ref=definition,
            definition_state='frozen_in_execution_spec' if definition is not None else 'not_frozen_in_original_artifact',
            method_id=ASSOCIATION,sample_policy='ratio_return_intersection'))
    for name,pointer in [('mean_difference','/difference_pct'),('interval','/interval_pct')]:
        refs.append(dict(name=name,artifact_name='result.json',artifact_sha256=artifacts['result.json'],
            json_pointer=pointer,unit='percentage_point',definition_ref=None,
            definition_state='method_scoped_statistic',method_id=ASSOCIATION,sample_policy='ratio_return_intersection'))
    return refs


def description_observation_refs(artifacts,definition_ref,scope_ref):
    if any(not re.fullmatch('[0-9a-f]{64}',artifacts[n]) for n in ('observations.parquet','result.json')):
        raise ValueError('invalid artifact hash')
    return [dict(name='volume_ratio',artifact_name='observations.parquet',artifact_sha256=artifacts['observations.parquet'],
        column='value',unit='multiple',definition_ref=definition_ref,scope_ref=scope_ref,
        method_id=DESCRIPTION,sample_policy='ratio_only'),
        dict(name='per_stock_statistics',artifact_name='result.json',artifact_sha256=artifacts['result.json'],
            json_pointer='/statistics',unit='multiple',definition_ref=None,definition_state='method_scoped_statistic',
            scope_ref=scope_ref,method_id=DESCRIPTION,sample_policy='ratio_only')]
