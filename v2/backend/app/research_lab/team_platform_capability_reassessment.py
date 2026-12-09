"""A real library capability change may reopen a completed material question.

The declaration is platform evidence, never a user answer or access grant.
"""
from copy import deepcopy
from . import team_dispatch as dispatch, team_dispatch_summary as summaries, team_owner_work as owners
from . import team_summary_work as work
from .planning import seal

OP = 'platform_capability_reassessment'
PROTOCOL = 'library_material_capability_reassessment_v1'
LIBRARY_OPS = ('library_metadata', 'library_qualify', 'library_register', 'library_key_diagnostics', 'library_batch', 'library_batch_control')


def library_capabilities(manifest):
    """Only installed library research semantics relate to a material question."""
    return dict(library_research=deepcopy(manifest.get('library_research')),
        operations={op:manifest.get('operation_hashes', {}).get(op) for op in LIBRARY_OPS
                    if op in manifest.get('role_operations', {}).get('data', [])})


def _source(db, version, receipt):
    saved = summaries.require_owner_summary(db, version, receipt)
    event = saved['event']
    request = event['summary'].get('user_request')
    if event['summary']['next_step'] != 'ask_user' or not request or request['kind'] != 'material':
        return None
    known = owners.require_known_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    packet = known['packet']
    if known['status'] != 'accepted' or not isinstance(packet.get('platform_capabilities'), dict):
        return None
    return event, packet


def discovery_candidate(db, project, version, receipt):
    """Cheap hint only; a positive result still needs full original proofs."""
    saved=summaries._saved(db,version)
    if saved is None or saved['binding']!=receipt:return False
    event=saved['event'];request=event['summary'].get('user_request')
    if event['summary']['next_step']!='ask_user' or not request or request['kind']!='material':return False
    from . import team_user_clarification as intake
    for binding in intake.bindings(db,project,version):
        scope=intake.require_evidence(db,project,version,binding)['scope']
        if (scope.get('owner_work_id'),scope.get('owner_step_binding')) == (
                event['owner_work_id'],event['owner_step_binding']):return False
    state=owners.replay(db,version,event['owner_work_id'])
    steps=[step for step in state['steps'] if step['packet']['binding']==event['owner_step_binding']]
    if len(steps)!=1 or not isinstance(steps[0]['packet'].get('platform_capabilities'),dict):return False
    before=library_capabilities(steps[0]['packet']['platform_capabilities'])
    after=library_capabilities(work.platform_capabilities(db))
    return before!=after and (after['library_research'] or {}).get('purpose_status')=='installed'


def candidate(db, project, version, receipt):
    if not discovery_candidate(db,project,version,receipt):return None
    source = _source(db, version, receipt)
    if source is None:
        return None
    event, packet = source
    current = work.platform_capabilities(db)
    before, after = library_capabilities(packet['platform_capabilities']), library_capabilities(current)
    if before == after or (after['library_research'] or {}).get('purpose_status') != 'installed':
        return None
    return dict(op=OP, protocol=PROTOCOL, project=project, review_version=version,
        previous_summary_receipt=receipt, owner_work_id=event['owner_work_id'],
        owner_step_binding=event['owner_step_binding'],
        previous_manifest_hash=seal(packet['platform_capabilities']), manifest=deepcopy(current),
        authorized_to_execute=False)


def validate_event(event, project, version):
    keys={'op','protocol','project','review_version','previous_summary_receipt','owner_work_id',
          'owner_step_binding','previous_manifest_hash','manifest','authorized_to_execute'}
    if (set(event)!=keys or event['op']!=OP or event['protocol']!=PROTOCOL
            or (event['project'],event['review_version'])!=(project,version)
            or event['authorized_to_execute'] is not False or not isinstance(event['manifest'],dict)
            or any(not isinstance(event[key],str) or len(event[key])!=64
                   or set(event[key])-set('0123456789abcdef') for key in
                   ('previous_summary_receipt','owner_work_id','owner_step_binding','previous_manifest_hash'))):
        raise ValueError('invalid platform capability reassessment')


def require_record(db, version, row):
    event=row['event'];project=dispatch._history(db,version)[0]['event']['project']
    validate_event(event,project,version)
    if [item for item in dispatch._history(db,version) if item['binding']==row['binding']] != [row]:
        raise ValueError('platform capability requires its actual record')
    source=_source(db,version,event['previous_summary_receipt'])
    if source is None:
        raise ValueError('platform capability requires its original material question')
    original,packet=source
    if ((event['owner_work_id'],event['owner_step_binding'],event['previous_manifest_hash']) !=
            (original['owner_work_id'],original['owner_step_binding'],seal(packet['platform_capabilities']))
            or library_capabilities(packet['platform_capabilities'])==library_capabilities(event['manifest'])
            or (library_capabilities(event['manifest'])['library_research'] or {}).get('purpose_status')!='installed'):
        raise ValueError('platform capability differs from its actual old declaration')
    return dict(binding=row['binding'],previous_summary_receipt=event['previous_summary_receipt'],
        owner_work_id=event['owner_work_id'],owner_step_binding=event['owner_step_binding'],
        previous_manifest_hash=event['previous_manifest_hash'],manifest_hash=seal(event['manifest']),
        capabilities=library_capabilities(event['manifest']),authorized_to_execute=False)


def require_authority(db, root, project, version, row, *, current=False):
    from . import dialogue, team_model_authorization as authorization
    safe=require_record(db,version,row)
    if row['event']['project']!=project:
        raise ValueError('platform capability belongs to another project')
    with dialogue.connection(root) as metadata:
        member=metadata.execute('SELECT chain_id FROM chain_members WHERE project_id=?',(project,)).fetchone()
        if member is None:raise ValueError('actual capability research chain required')
        authorization._scope(metadata,member[0],project,current=current)
    if current and library_capabilities(row['event']['manifest'])!=library_capabilities(work.platform_capabilities(db)):
        raise ValueError('platform library capability changed before use')
    return safe


def summary_records(db, version, rows):
    return [require_record(db,version,row) for row in rows if row['event']['op']==OP]


def pending(db, version):
    saved=summaries._saved(db,version)
    return [] if saved is None else [record for record in summary_records(db,version,dispatch._history(db,version))
        if record['previous_summary_receipt']==saved['binding']]


def ensure(root, project, version, receipt):
    """Record actual installed evidence once; select no research continuation."""
    from app.api import research_team_actions as actions, research_team_worker as worker
    with actions._current(root,project,version,receipt,allow_pending_context=True) as (db,_):
        jobs=[job for job in worker.jobs(root,project) if job.review_version==version]
        if len(jobs)!=1:return None
        job=jobs[0]
        if (job.state,job.stage,(job.decision or {}).get('action'),(job.decision or {}).get('summary_receipt')) != (
                'completed','plan','ask_user',receipt):return None
        expected=candidate(db,project,version,receipt)
        if expected is None:return None
        matches=[row for row in dispatch._history(db,version) if row['event']['op']==OP
                 and row['event']['previous_summary_receipt']==receipt
                 and library_capabilities(row['event']['manifest'])==library_capabilities(expected['manifest'])]
        if matches:
            if len(matches)!=1 or any(matches[0]['event'][key]!=value for key,value in expected.items() if key!='manifest'):
                raise ValueError('conflicting platform capability')
            return require_authority(db,root,project,version,matches[0],current=True)
        dispatch._append(db,version,dispatch._history(db,version),expected)
        return require_authority(db,root,project,version,dispatch._history(db,version)[-1],current=True)
