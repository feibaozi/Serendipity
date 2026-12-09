"""A verified platform repair is fresh evidence for the original lead to review."""
import getpass
import re

from . import dialogue, team_dispatch as dispatch, team_dispatch_summary as summary
from . import team_model_authorization as authorization
from .planning import seal


def validate(event):
    keys = {'op','project','review_version','previous_summary_receipt','job_id','chain_id','owner',
        'task_id','task_binding','failed_ticket','failed_grant','failed_step','receipt_hash',
        'repair_code','repair_version','verification_hash','authorized_to_execute'}
    digests = keys - {'op','project','chain_id','owner','failed_step','failed_grant','repair_code','repair_version','authorized_to_execute'}
    if (set(event) != keys or event['op'] != 'technical_repair' or event['repair_code'] != 'sdk_format_feedback'
            or event['authorized_to_execute'] is not False or type(event['failed_step']) is not int
            or event['failed_step'] < 0 or not isinstance(event['repair_version'],str)
            or not re.fullmatch(r'[A-Za-z0-9_.-]{1,120}',event['repair_version'])
            or not event['owner'] or any(not isinstance(event[key],str) or not dispatch._digest(event[key]) for key in digests)
            or event['job_id'] != seal([event['project'],event['review_version'],event['chain_id'],1])):
        raise ValueError('invalid technical repair fact')


def require_record(db, version, row):
    rows = dispatch._history(db,version)
    if row not in rows or row['event'].get('review_version') != version:
        raise ValueError('technical repair requires its exact original journal')
    event = row['event']
    validate(event)
    saved = summary.require_owner_summary(db,version,event['previous_summary_receipt'])
    item = next((item for item in saved['event']['evidence']['items'] if item['task_id'] == event['task_id']),None)
    if item is None or item['state'] != 'failed':
        raise ValueError('technical repair requires an actual failed task in the prior summary')
    from . import method_harness_transport as protocol
    sent = dispatch._sent(rows,event['task_id'])
    packet = sent['request']
    issued = protocol.require_request(db,event['project'],version,event['chain_id'],packet,event['failed_step'])
    requests = [record['event']['step'] for record in protocol.history(db,event['project'],version,event['chain_id'],packet)
        if record['event']['op'] == 'request']
    if (sent['role'] != 'method' or packet['binding'] != event['task_binding']
            or issued['ticket'] != event['failed_ticket'] or max(requests) != event['failed_step']):
        raise ValueError('technical repair differs from the failed SDK task')
    safe = {key:event[key] for key in ('previous_summary_receipt','task_id','task_binding','failed_ticket',
        'repair_code','repair_version','verification_hash')}
    return dict(binding=row['binding'],**safe)


def require_authority(db, root, project, version, row, *, current=False):
    from app.api import research_team_worker as worker, research_role_transport as transport
    from . import method_harness_transport as protocol
    safe = require_record(db,version,row)
    event = row['event']
    jobs = worker._rows(root,'job_id=? AND project_id=? AND review_version=?',(event['job_id'],project,version))
    if len(jobs) != 1 or jobs[0]['chain_id'] != event['chain_id'] or event['project'] != project:
        raise ValueError('technical repair has no original job')
    sent = dispatch._sent(dispatch._history(db,version), event['task_id'])
    issued = protocol.require_request(db, project, version, event['chain_id'], sent['request'], event['failed_step'])
    with dialogue.connection(root) as metadata:
        chain, _ = authorization._scope(metadata,event['chain_id'],project,current=current)
        if chain['owner'] != event['owner']:
            raise ValueError('technical repair changed its original owner')
        from . import method_transport_recovery
        original = method_transport_recovery._record(metadata,project,event['failed_ticket'],event['failed_grant'])
        if (seal(original['result']) != event['receipt_hash']
                or transport._method_format_code(original['result'], issued) is None):
            raise ValueError('technical repair requires the actual paid SDK format failure')
    return safe


def summary_records(db, version, rows):
    return [require_record(db,version,row) for row in rows if row['event']['op'] == 'technical_repair']


def pending(db, version):
    saved = summary._saved(db,version)
    return [] if saved is None else [item for item in summary_records(db,version,dispatch._history(db,version))
        if item['previous_summary_receipt'] == saved['binding']]


def submit(root, project, *, expected_version, expected_summary, task_id, failed_step,
           failed_grant, repair_version, verification_hash):
    from app.api import research_team_round as review, research_team_actions as actions, research_team_worker as worker
    from . import method_harness_transport as protocol
    _, _, version, path = review.context(root,project)
    if version != expected_version:
        raise ValueError('technical repair requires the current review')
    with actions._current(root,project,version,expected_summary) as (db,saved):
        rows = dispatch._history(db,version)
        prior = [row for row in rows if row['event']['op'] == 'technical_repair'
            and row['event']['previous_summary_receipt'] == expected_summary and row['event']['task_id'] == task_id]
        if prior:
            row, = prior
            if (row['event']['repair_version'],row['event']['verification_hash']) != (repair_version,verification_hash):
                raise ValueError('conflicting technical repair')
            require_authority(db,root,project,version,row,current=True)
            return dict(binding=row['binding'],state='recorded',authorized_to_execute=False)
        job, = worker.jobs(root,project)
        if job.state != 'completed' or job.stage != 'plan' or (job.decision or {}).get('summary_receipt') != expected_summary:
            raise ValueError('technical repair waits for the original leader terminal decision')
        packet = dispatch._sent(rows,task_id)['request']
        issued = protocol.require_request(db,project,version,job.chain_id,packet,failed_step)
        from . import method_transport_recovery
        with dialogue.connection(root) as metadata:
            original = method_transport_recovery._record(metadata,project,issued['ticket'],failed_grant)
        event = dict(op='technical_repair',project=project,review_version=version,previous_summary_receipt=expected_summary,
            job_id=job.job_id,chain_id=job.chain_id,owner=getpass.getuser(),task_id=task_id,
            task_binding=packet['binding'],failed_ticket=issued['ticket'],failed_grant=failed_grant,failed_step=failed_step,
            receipt_hash=seal(original['result']),repair_code='sdk_format_feedback',repair_version=repair_version,
            verification_hash=verification_hash,authorized_to_execute=False)
        validate(event)
        dispatch._append(db,version,rows,event)
        row = dispatch._history(db,version)[-1]
        require_authority(db,root,project,version,row,current=True)
        return dict(binding=row['binding'],state='recorded',authorized_to_execute=False)
