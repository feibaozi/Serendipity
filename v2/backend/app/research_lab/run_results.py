"""Verified, read-only access to immutable successful run artifacts."""
import getpass
import hashlib
import json
from pathlib import Path
import re

from .assets import _file
from .dialogue import connection,read_dialogue
from .execution import read_attempt,artifact_names,binding_for_plan
from .planning import seal
from .admission import association_observation_refs,description_observation_refs,DESCRIPTION

PUBLIC_FILES={'report.html':'text/html; charset=utf-8','bundle.json':'application/json','result.json':'application/json',
              'result_table.parquet':'application/vnd.apache.parquet'}


def bound_run(c,root,project,approval_id):
    """Identify the authority actually consumed by this run; never issue authority."""
    if not re.fullmatch('[0-9a-f]{32}',approval_id):raise ValueError('invalid approval ID')
    row=c.execute("""SELECT s.document,p.document FROM flow_v2_starts s JOIN flow_v2_plans p
        ON p.plan_hash=json_extract(s.document,'$.plan_hash') WHERE p.project_id=? AND s.approval_id=?""",
        (project,approval_id)).fetchone()
    if row is None:
        known=c.execute('SELECT 1 FROM flow_v2_approvals a JOIN flow_v2_starts s USING(approval_id) '
                       'WHERE a.project_id=? AND a.approval_id=?',(project,approval_id)).fetchone()
        if known is not None:raise ValueError('run plan binding conflict')
        raise FileNotFoundError('run unavailable')
    record,plan=map(json.loads,row)
    if plan['project_id']!=project or seal({k:v for k,v in plan.items() if k!='plan_hash'})!=plan['plan_hash']:
        raise ValueError('plan integrity failure')
    if record['approval_id']!=approval_id or record['plan_hash']!=plan['plan_hash']:
        raise ValueError('run identity conflict')
    if 'scope_grant' in record:
        from .team_compute_authority import require_grant
        grant=require_grant(c,project,approval_id,getpass.getuser(),Path(root))
        chain=grant['chain_binding']['chain_id']
        link=c.execute('SELECT 1 FROM chain_compute_links WHERE project_id=? AND approval_id=? AND chain_id=? AND round_number=?',
                       (project,approval_id,chain,record['round_number'])).fetchone()
        if (record['scope_grant']!=approval_id or record.get('mode')!='isolated_local' or not link
                or record['chain_id']!=chain or grant['consumed_plan']!=plan['plan_hash']
                or grant['epoch']!=plan['epoch'] or grant['scope']['source_hash']!=plan['source_hash']
                or grant['execution_budget']!=plan['execution_budget']):
            raise ValueError('consumed scope binding failure')
        return record,plan
    row=c.execute('SELECT document FROM flow_v2_approvals WHERE project_id=? AND approval_id=? AND plan_hash=?',
                  (project,approval_id,plan['plan_hash'])).fetchone()
    if not row:raise FileNotFoundError('approved run unavailable')
    expected=dict(project_id=project,epoch=plan['epoch'],plan_hash=plan['plan_hash'],confirmed_by=getpass.getuser(),
        budget_hash=seal(plan['execution_budget']),model_calls_allowed=0,execution_started=False)
    if json.loads(row[0])!=dict(expected,approval_id=approval_id):
        raise ValueError('run approval binding failure')
    return record,plan


def _verified(root,project,approval_id):
    read_dialogue(root,project)
    with connection(root) as c:
        record,plan=bound_run(c,root,project,approval_id)
    if record['status']!='succeeded':raise ValueError('successful run required')
    receipt=record['run_receipt'];attempt_id=receipt['attempt_id']
    if not re.fullmatch('[0-9a-f]{32}',attempt_id):raise ValueError('invalid attempt ID')
    # Locate by trusted workspace and ID, never the stored absolute directory.
    manifest=_file(Path(root),'runs/'+attempt_id+'/attempt.json');directory=manifest.parent
    attempt=read_attempt(directory)
    if attempt!=receipt or attempt['status']!='succeeded' or attempt['model_calls']!=0:
        raise ValueError('run receipt integrity failure')
    if set(attempt['inputs'])!={'snapshot.parquet','resolved.json'}:
        raise ValueError('unexpected artifact contract')
    resolved=json.loads(_file(directory,'resolved.json').read_bytes())
    if 'scope_grant' in record and (resolved.get('plan_binding')!=binding_for_plan(plan,approval_id,archived_code=resolved['code'])
            or record.get('attempt_binding')!={k:attempt[k] for k in ('attempt_id','inputs','fingerprint')}):
        raise ValueError('scope attempt binding failure')
    spec=resolved['spec'];method=spec['method']
    if set(attempt['artifacts'])!=artifact_names(method):raise ValueError('unexpected artifact contract')
    budget=plan['execution_budget']
    if (resolved['spec']!=plan['execution_spec'] or seal(resolved['code'])!=plan['execution_code_ref'] or
        resolved['snapshot_sha256']!=attempt['inputs']['snapshot.parquet'] or
        resolved['limits']!=dict(seconds=budget['seconds'],memory_bytes=budget['memory_bytes'],
            output_bytes=budget['output_bytes'],threads=budget['threads'])):
        raise ValueError('execution source binding failure')
    fingerprint=hashlib.sha256(json.dumps(resolved,sort_keys=True,allow_nan=False).encode()).hexdigest()
    if fingerprint!=attempt['fingerprint']:raise ValueError('execution fingerprint failure')
    contents={name:_file(directory,'published/'+name).read_bytes() for name in ('report.html','bundle.json','result.json')}
    result=json.loads(contents['result.json']);bundle=json.loads(contents['bundle.json'])
    from . import registered_table_execution as table_execution
    preview=None
    if method==table_execution.METHOD:
        import pyarrow.parquet as pq
        if resolved.get('plan_binding')!=binding_for_plan(plan,approval_id,archived_code=resolved['code']):raise ValueError('table program plan binding mismatch')
        result,bundle=table_execution.validate_artifacts(directory/'published',resolved)
        dataset=dict(method=method,dataset_id=plan['dataset_id'],tool_version=result['tool_version'],
            program_hash=result['program_hash'],source=result['source'],inputs=result['inputs'],runtime=result['runtime'])
        path=_file(directory,'published/result_table.parquet')
        parquet=pq.ParquetFile(path)
        batch=next(parquet.iter_batches(batch_size=50),None)
        rows=[] if batch is None else batch.to_pylist()
        preview=dict(columns=[dict(name=field.name,type=str(field.type)) for field in parquet.schema_arrow],
            rows=rows,total_rows=parquet.metadata.num_rows,shown_rows=len(rows),truncated=parquet.metadata.num_rows>len(rows))
        refs=[dict(name='result_table',artifact_name='result_table.parquet',method_id=method,
                   artifact_sha256=attempt['artifacts']['result_table.parquet'])]
    else:
        dataset=dict(symbols=spec['symbols'],start=spec['calendar'][0],end=spec['calendar'][-1],
            calendar_count=len(spec['calendar']),method=method,lookback=spec['lookback'])
    if method==DESCRIPTION:
        from .description_reporting import build_bundle
        if resolved.get('plan_binding')!=binding_for_plan(plan,approval_id,archived_code=resolved['code']):raise ValueError('description plan binding mismatch')
        expected_source=dict(snapshot_sha256=resolved['snapshot_sha256'],execution_code_ref=seal(resolved['code']),availability=spec['availability'])
        if (bundle!=build_bundle(result) or result['source_ref']!=expected_source or
            result['scope']!=dict(symbols=sorted(spec['symbols']),calendar=spec['calendar'])):
            raise ValueError('description result bundle or source mismatch')
        refs=description_observation_refs(attempt['artifacts'],result['definition_ref'],result['scope_ref'])
        dataset['definition_ref']=result['definition_ref']
    elif method!=table_execution.METHOD:
        finding=bundle['findings'][0]
        if (bundle['execution_status']!='succeeded' or bundle['sample_count']!=result['sample_count'] or
            sum(g['n'] for g in result['groups'])!=result['sample_count'] or bundle['groups']!=result['groups'] or
            finding['value']!=result['difference_pct'] or finding['interval']!=result['interval_pct']):
            raise ValueError('result bundle mismatch')
        refs=association_observation_refs(attempt['artifacts'],definition_refs=spec.get('metric_definition_refs'))
        dataset.update(threshold=spec['threshold'],horizon=spec['horizon'])
    detail=dict(bundle=bundle,result=result,metric_observation_refs=refs,dataset=dataset,
        provenance=dict(project_id=project,approval_id=approval_id,plan_hash=plan['plan_hash'],attempt_id=attempt_id,
            fingerprint=fingerprint,source_hash=plan['source_hash'],analysis_source_hash=plan['analysis_source_hash'],
            capability_ref=plan['capability_ref'],snapshot_sha256=resolved['snapshot_sha256'],
            execution_code_ref=plan['execution_code_ref'],reporting_sha256=resolved['code'][
                'registered_table_execution.py' if method==table_execution.METHOD else
                'description_reporting.py' if method==DESCRIPTION else 'reporting.py'],
            execution_budget=budget,inputs=attempt['inputs'],artifacts=attempt['artifacts']))
    if preview is not None:detail['table_preview']=preview
    return detail,contents


def read_result(root,project,approval_id):return _verified(root,project,approval_id)[0]


def artifact_bytes(root,project,approval_id,name):
    if name not in PUBLIC_FILES:raise ValueError('artifact not public')
    detail,contents=_verified(root,project,approval_id)
    if name=='result_table.parquet':
        if detail['dataset']['method']!='registered_table_program_v1':raise ValueError('table artifact unavailable')
        return _file(Path(root),f"runs/{detail['provenance']['attempt_id']}/published/result_table.parquet").read_bytes(),PUBLIC_FILES[name]
    return contents[name],PUBLIC_FILES[name]
