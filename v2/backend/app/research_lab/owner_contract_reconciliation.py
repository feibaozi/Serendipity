"""Local operator settlement of an abandoned, never-authorized reservation.

This retires an obsolete claim, not its immutable receipt. It cannot send or
grant permissions. Original producer ownership requires explicit local evidence.
"""
from contextlib import closing, ExitStack
from copy import deepcopy
import getpass
import json
import sqlite3
import time
import psutil
from . import owner_transport_recovery as recovery, team_owner_work as owner, project_closure
from .planning import seal

KIND='owner_reserved_contract_settlement_v1'
ATTESTATION_FIELDS={'operator','producer_pid','producer_port','ownership_proof_hash','reason'}


def _attestation(value):
    if (not isinstance(value,dict) or set(value)!=ATTESTATION_FIELDS
            or not isinstance(value['operator'],str) or not value['operator'].strip()
            or type(value['producer_pid']) is not int or value['producer_pid']<=0
            or type(value['producer_port']) is not int or not 1<=value['producer_port']<=65535
            or not isinstance(value['ownership_proof_hash'],str) or len(value['ownership_proof_hash'])!=64
            or set(value['ownership_proof_hash'])-set('0123456789abcdef')
            or not isinstance(value['reason'],str) or not value['reason'].strip() or len(value['reason'])>2000):
        raise ValueError('explicit local producer ownership evidence required')


def _dead(value):
    _attestation(value)
    if value['operator']!=getpass.getuser():raise PermissionError('current local operator required')
    # If a PID has been reused, lack of an original OS creation time makes that
    # ambiguous. Reject any extant PID rather than guessing it is another owner.
    if psutil.pid_exists(value['producer_pid']):raise ValueError('original producer PID is still present or ambiguous')
    try:
        if any(item.status==psutil.CONN_LISTEN and item.laddr.port==value['producer_port']
               for item in psutil.net_connections(kind='tcp')):
            raise ValueError('original producer port still has a listener')
    except psutil.Error as error:
        raise ValueError('cannot verify original producer listener absence') from error


def validate_source(source, packet):
    required={'kind','project','version','owner_work_id','step_binding','ticket','chain_id','grant_id',
              'wire_hash','result_hash','grant_hash','checked_at_ns','attestation'}
    if (not isinstance(source,dict) or set(source)!=required or source['kind']!=KIND
            or (source['project'],source['version'],source['owner_work_id'],source['step_binding'],source['ticket']) !=
               (packet['project'],packet['version'],packet['owner_work_id'],packet['binding'],owner.ticket(packet))
            or type(source['checked_at_ns']) is not int or source['checked_at_ns']<=0
            or any(not isinstance(source[key],str) or len(source[key])!=64 or set(source[key])-set('0123456789abcdef')
                   for key in ('wire_hash','result_hash','grant_hash'))):
        raise ValueError('local reservation settlement differs from its exact original owner claim')
    _attestation(source['attestation'])


def _attempt(ledger, project, packet):
    ticket=owner.ticket(packet)
    links=ledger.execute('SELECT grant_id FROM chain_model_links WHERE project_id=? AND request_key=?',(project,ticket)).fetchall()
    receipts=ledger.execute('SELECT grant_id FROM model_receipts WHERE request_key=?',(ticket,)).fetchall()
    if len(links)!=1 or len(receipts)!=1 or links[0][0]!=receipts[0][0]:
        raise ValueError('one exact original reserved attempt required')
    attempt=recovery._record(ledger,project,ticket,links[0][0])
    grants=ledger.execute("SELECT grant_id FROM model_grants WHERE json_extract(document,'$.project_id')=? "
        "AND json_extract(document,'$.purpose')='precompute_team:owner_work' "
        "AND json_extract(document,'$.packet_hash')=?",(project,seal(attempt['wire']))).fetchall()
    if len(grants)!=1 or grants[0][0]!=links[0][0]:
        raise ValueError('original reservation has ambiguous or later grants')
    result=attempt['result']
    if (result.get('status')!='unknown' or result.get('transport_phase')!='reserved'
            or any(result.get(key) is not None for key in
                ('http_status','elapsed_ms','content','request_id','usage','model','understanding','finish_reason','error_type'))):
        raise ValueError('only an abandoned exact reserved pre-send attempt can be settled')
    body=json.loads(attempt['wire'][1]['content'])
    if any(body.get(key)!=packet[key] for key in ('project','version','owner_work_id','binding')):
        raise ValueError('reserved transport belongs to another owner claim')
    if recovery._exists(ledger) and ledger.execute('SELECT 1 FROM owner_transport_recovery_sources WHERE project=? AND ticket=?',
            (project,ticket)).fetchone():raise ValueError('original reservation already has transport recovery ancestry')
    return attempt


def require_record(ledger, project, packet, source):
    """Frozen local proof; never recheck historical process absence as new authority."""
    validate_source(source,packet)
    attempt=_attempt(ledger,project,packet)
    if ((source['chain_id'],source['grant_id'],source['wire_hash'],source['result_hash'],source['grant_hash']) !=
            (attempt['link'][0],attempt['grant']['grant_id'],seal(attempt['wire']),seal(attempt['result']),seal(attempt['grant']))):
        raise ValueError('original reservation ledger differs from its frozen local settlement')
    return source


def reconcile_reserved_contract(root, project, version, owner_work_id, *, attestation):
    """Internal engineering command, deliberately not a public answer/API."""
    from app.api import research_team_worker as worker, research_team_round as review
    _attestation(attestation)
    _,_,current,path=review.context(root,project)
    if current!=version or not path.is_file():raise ValueError('current original owner review required')
    jobs=worker._rows(root,'project_id=? AND review_version=?',(project,version))
    if len(jobs)!=1:raise ValueError('original unique owner job required')
    with ExitStack() as stack:
        for name in ('team-worker-job-'+seal(jobs[0]['job_id'])+'.sqlite','team-worker-maintenance-lock.sqlite'):
            if not stack.enter_context(worker._consumer_lock(root,name)):
                raise ValueError('original job or maintenance still has an active consumer')
        db=stack.enter_context(closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)))
        db.execute('BEGIN IMMEDIATE')
        try:
            with project_closure._transaction(root) as ledger:
                ledger.row_factory=sqlite3.Row
                state=owner.replay(db,version,owner_work_id)
                if state is None:raise ValueError('actual original owner work required')
                previous=[row for row in owner.history(db,version,owner_work_id)
                          if row['event']['op']=='contract_superseded' and 'local_reservation' in row['event']]
                for row in previous:
                    source=row['event']['local_reservation']
                    if source['attestation']==attestation:
                        packet=next(step['packet'] for step in state['steps'] if step['packet']['binding']==source['step_binding'])
                        require_record(ledger,project,packet,source)
                        db.rollback();return row['binding']
                _dead(attestation)
                if state['state']!='claimed' or state['stage_origin']['stage']!='summary':
                    raise ValueError('one outstanding original summary claim required')
                packet=state['claim'];attempt=_attempt(ledger,project,packet)
                source=dict(kind=KIND,project=project,version=version,owner_work_id=owner_work_id,
                    step_binding=packet['binding'],ticket=state['ticket'],chain_id=attempt['link'][0],
                    grant_id=attempt['grant']['grant_id'],wire_hash=seal(attempt['wire']),result_hash=seal(attempt['result']),
                    grant_hash=seal(attempt['grant']),checked_at_ns=time.time_ns(),attestation=deepcopy(attestation))
                candidate=owner.contract_upgrade_candidate(db,root,project,version,owner_work_id,ledger,local_reservation=source)
                if candidate is None:raise ValueError('no actual obsolete summary wire contract to replace')
                _dead(attestation)
                owner._append(db,version,owner_work_id,dict(op='contract_superseded',**candidate))
                binding=owner.history(db,version,owner_work_id)[-1]['binding']
                db.commit()
            worker._apply_wake(root,jobs[0],[seal([KIND,jobs[0]['job_id'],binding])])
            return binding
        finally:
            if db.in_transaction:db.rollback()
