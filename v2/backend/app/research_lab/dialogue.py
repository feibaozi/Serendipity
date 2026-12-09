"""Read projections and explicitly opened write coordinator for the local UI."""
from contextlib import contextmanager
import getpass
import json
from pathlib import Path
import sqlite3

from .flow_v2 import ResearchFlowV2,execution_code_ref,execution_budget
from .planning import ResearchWorkspace,seal,digest


@contextmanager
def connection(root):
    root=Path(root);db=root/'metadata.sqlite'
    if root.is_symlink() or db.is_symlink():raise ValueError('symlink workspace')
    db=db.resolve()
    if not db.is_file():raise FileNotFoundError('research workspace unavailable')
    conn=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
    try:
        conn.row_factory=sqlite3.Row
        conn.execute('PRAGMA query_only=ON')
        yield conn
    finally:conn.close()


def list_datasets(root):
    if not (Path(root)/'metadata.sqlite').exists():return dict(initialized=False,items=[])
    with connection(root) as conn:
        rows=conn.execute('SELECT document FROM flow_sources ORDER BY dataset_id').fetchall()
    fields=('dataset_id','symbols','calendar','available_time','volume_unit','adjustment','research_allowed','external_allowed')
    return dict(initialized=True,items=[{k:json.loads(r['document'])[k] for k in fields} for r in rows])


def read_dialogue(root,project):
    with connection(root) as conn:
        row=conn.execute('SELECT * FROM flow_sessions WHERE project_id=?',(project,)).fetchone()
        if row is None:raise FileNotFoundError(project)
        if row['owner']!=getpass.getuser():raise PermissionError('project owner mismatch')
        session=json.loads(row['document']);proposal=None
        if session['proposal_id']:
            row=conn.execute('SELECT * FROM flow_proposals WHERE proposal_id=? AND project_id=?',
                (session['proposal_id'],project)).fetchone()
            if row:
                proposal=dict(proposal_id=row['proposal_id'],epoch=row['epoch'],
                    is_current=row['epoch']==session['epoch'],origin=json.loads(row['document']).get('origin'),
                    understanding=json.loads(row['document'])['understanding'])
        receipts=conn.execute('SELECT r.grant_id,r.result FROM model_receipts r JOIN flow_grants g '
            'ON g.grant_id=r.grant_id WHERE g.project_id=? ORDER BY r.rowid DESC LIMIT 100',(project,)).fetchall()
        return dict(session,proposal=proposal,receipts=[dict(grant_id=r['grant_id'],
            **{k:v for k,v in json.loads(r['result']).items() if k!='content'}) for r in receipts])


def open_flow(root,route):
    # Only POST handlers use this path. Never bootstrap an unregistered store.
    with connection(root) as conn:
        tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required={'projects','revisions','confirmations','flow_sessions','flow_sources','flow_grants',
            'flow_proposals','flow_v2_facts','flow_v2_plans','flow_v2_approvals','flow_v2_starts',
            'model_grants','model_receipts'}
        if not required.issubset(tables):
            raise ValueError('trusted research registration required')
    return ResearchFlowV2(ResearchWorkspace(root),route,live_enabled=True)


def read_plan(root,project):
    session=read_dialogue(root,project)
    if session['plan'] is None:return dict(plan=None,approval=None,current=False,reasons=[])
    with connection(root) as conn:
        row=conn.execute('SELECT document FROM flow_v2_plans WHERE project_id=? AND plan_hash=?',
            (project,session['plan']['plan_hash'])).fetchone()
        if row is None:raise ValueError('reviewed plan missing')
        plan=json.loads(row['document'])
        if seal({k:v for k,v in plan.items() if k!='plan_hash'})!=session['plan']['plan_hash']:
            raise ValueError('plan integrity failure')
        source_row=conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(plan['dataset_id'],)).fetchone()
        if source_row is None:return dict(plan=plan,approval=None,current=False,reasons=['source_missing'])
        source=json.loads(source_row['document'])
        facts=conn.execute('SELECT * FROM flow_v2_facts WHERE dataset_id=?',(plan['dataset_id'],)).fetchone()
        reasons=[]
        if seal(source)!=plan['source_hash']:reasons.append('source_changed')
        if not source['research_allowed']:reasons.append('research_permission_denied')
        if facts is None or facts['source_hash']!=seal(source) or seal(json.loads(facts['document']))!=plan['capability_ref']:
            reasons.append('capability_changed')
        if plan['epoch']!=session['epoch'] or plan['intent_proposal_id']!=session['proposal_id']:reasons.append('dialogue_changed')
        if plan['execution_code_ref']!=execution_code_ref() or plan['execution_budget']!=execution_budget():reasons.append('execution_changed')
        if 'method_admission' in plan:
            from .data_catalogue import read_method_admission
            try:
                if read_method_admission(root,plan['dataset_id'],plan['method_admission']['method_id'])!=plan['method_admission']:
                    reasons.append('method_admission_changed')
            except (ValueError,KeyError,FileNotFoundError):reasons.append('method_admission_changed')
        if 'research_scope_binding' in plan:
            from .followup.candidate_scope import check_plan
            try:check_plan(root,project,plan)
            except (ValueError,KeyError,FileNotFoundError):reasons.append('research_scope_changed')
        if plan.get('understanding_provenance',{}).get('origin')=='archived_description_receipt_v1':
            from .receipt_handoff import validate_handoff
            row=conn.execute('SELECT document,source_hash FROM flow_proposals WHERE project_id=? AND proposal_id=?',
                (project,plan['proposal_id'])).fetchone()
            try:
                if row is None or facts is None or row['source_hash']!=seal(source):raise ValueError('receipt binding changed')
                _,provenance=validate_handoff(json.loads(row['document']),session,seal(source),json.loads(facts['document']),getpass.getuser())
                if (provenance!=plan['understanding_provenance'] or
                    provenance['registration_ref']!=plan['method_admission']['registration_ref']):raise ValueError('receipt provenance changed')
            except (ValueError,KeyError,TypeError,PermissionError):reasons.append('understanding_receipt_changed')
        if plan.get('understanding_provenance',{}).get('origin') in {'local_fixed_description_v1','local_fixed_association_v1'}:
            from .manual_description import validate
            row=conn.execute('SELECT document,source_hash FROM flow_proposals WHERE project_id=? AND proposal_id=?',
                (project,plan['proposal_id'])).fetchone()
            try:
                if row is None or facts is None or row['source_hash']!=seal(source) or source['external_allowed']:
                    raise ValueError('local selection binding changed')
                _,provenance=validate(json.loads(row['document']),session,seal(source),json.loads(facts['document']),getpass.getuser())
                if provenance!=plan['understanding_provenance']:raise ValueError('local selection changed')
            except (ValueError,KeyError,TypeError):reasons.append('local_description_selection_changed')
        from . import team_association_handoff as association
        from . import team_design_handoff as design
        origin=plan.get('understanding_provenance',{}).get('origin')
        if origin in (association.ORIGIN,design.ORIGIN):
            try:
                row=conn.execute('SELECT document FROM flow_proposals WHERE project_id=? AND proposal_id=?',
                                 (project,plan['proposal_id'])).fetchone()
                if row is None:raise ValueError('missing association proposal')
                validator=design if origin==design.ORIGIN else association
                _,proof=validator.validate(root,project,json.loads(row['document']))
                if proof!=plan['understanding_provenance']:raise ValueError('association selection changed')
            except (ValueError,KeyError,TypeError,FileNotFoundError):
                reasons.append('role_design_changed' if origin==design.ORIGIN else 'association_handoff_changed')
        base=Path(root).resolve();path=(base/source['snapshot']).resolve()
        if not path.is_relative_to(base) or path.suffix!='.parquet' or not path.is_file() or digest(path)!=source['sha256']:
            reasons.append('snapshot_changed')
        row=conn.execute('SELECT document FROM flow_v2_approvals WHERE project_id=? AND plan_hash=?',(project,plan['plan_hash'])).fetchone()
        approval=json.loads(row['document']) if row else None
        if approval:
            expected=dict(project_id=project,epoch=plan['epoch'],plan_hash=plan['plan_hash'],confirmed_by=getpass.getuser(),
                budget_hash=seal(plan['execution_budget']),model_calls_allowed=0,execution_started=False)
            if {k:v for k,v in approval.items() if k!='approval_id'}!=expected:raise ValueError('approval integrity failure')
            approval=dict(approval,is_current=not reasons)
        return dict(plan=plan,approval=approval,current=not reasons,reasons=reasons)


def public_run(record):
    status=record['status']
    if status not in {'dispatching','succeeded','failed','cancelled'}:raise ValueError('invalid run status')
    raw=record.get('run_receipt')
    receipt=None if raw is None else {k:raw[k] for k in
        ['attempt_id','status','mode','fingerprint','elapsed_seconds','model_calls','calculation_calls'] if k in raw}
    return dict(approval_id=record['approval_id'],plan_hash=record['plan_hash'],status=status,
        chain_binding=dict(chain_id=record['chain_id'],round_number=record['round_number']) if 'chain_id' in record else None,
        activity='unverified' if status=='dispatching' else 'not_applicable',
        receipt=receipt,error_type=record.get('error_type'),attempt_binding=None,execution_status=None,cancel_requested=False,can_cancel=False)


def read_runs(root,project):
    # History remains readable even after a plan/approval becomes stale.
    view=read_plan(root,project)
    with connection(root) as conn:
        rows=conn.execute('SELECT s.document,a.approval_id,a.plan_hash FROM flow_v2_starts s '
            'JOIN flow_v2_approvals a ON a.approval_id=s.approval_id '
            'WHERE a.project_id=? ORDER BY s.rowid DESC LIMIT 100',(project,)).fetchall()
        items=[]
        for row in rows:
            record=json.loads(row['document'])
            if record['approval_id']!=row['approval_id'] or record['plan_hash']!=row['plan_hash']:
                raise ValueError('run binding integrity failure')
            item=public_run(record)
            if record['status']=='dispatching' and record.get('attempt_binding'):
                from .run_control import observe
                item.update(observe(root,project,row['approval_id'],record))
            items.append(item)
    approval=view['approval'];aid=approval['approval_id'] if approval and approval['is_current'] else None
    consumed=False
    candidate_binding=None
    blocker=None
    scope=(view['plan'] or {}).get('research_scope_binding') if view['current'] else None
    if scope is not None:
        candidate_binding={k:scope[k] for k in ('chain_id','round_number')}
    if aid:
        with connection(root) as conn:
            consumed=conn.execute('SELECT 1 FROM flow_v2_starts WHERE approval_id=?',(aid,)).fetchone() is not None
            if candidate_binding is not None:
                from .chain_budget import require_binding
                from .followup.candidate_scope import StartBlocked,require_start_handoff,require_unattempted
                chain_id,round_number=candidate_binding['chain_id'],candidate_binding['round_number']
                try:
                    require_binding(conn,project,chain_id,round_number)
                except ValueError:
                    blocker='chain_unavailable'
                else:
                    try:
                        require_start_handoff(conn,project,scope,chain_id,round_number)
                        require_unattempted(conn,project)
                    except StartBlocked as exc:
                        blocker=exc.code
    return dict(items=items,active_approval_id=aid,can_start=bool(aid and not consumed and
        blocker is None and view['current'] and view['plan']['status']=='ready_for_confirmation'),
        reasons=view['reasons'],candidate_start_binding=candidate_binding,start_blocker=blocker)
