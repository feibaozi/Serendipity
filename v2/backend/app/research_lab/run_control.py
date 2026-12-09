"""Cancel only the explicitly bound attempt; never scan/repair runs or kill a PID."""
import getpass
import hashlib
import json
from pathlib import Path
import re
from .assets import _file
from .dialogue import connection,read_dialogue
from . import execution
from .planning import seal


def _bound(root,project,approval_id,observed_record=None):
    read_dialogue(root,project)
    if not re.fullmatch('[0-9a-f]{32}',approval_id):raise ValueError('invalid approval ID')
    with connection(root) as c:
        row=c.execute('SELECT s.document AS run,a.document AS approval,p.document AS plan '
            'FROM flow_v2_starts s JOIN flow_v2_approvals a ON a.approval_id=s.approval_id '
            'JOIN flow_v2_plans p ON p.project_id=a.project_id AND p.plan_hash=a.plan_hash '
            'WHERE a.project_id=? AND a.approval_id=?',(project,approval_id)).fetchone()
    if row is None:raise FileNotFoundError('run unavailable')
    record,approval,plan=(json.loads(row[n]) for n in ['run','approval','plan'])
    if observed_record is not None:
        # GET may span the terminal DB update; keep its original row snapshot.
        if observed_record.get('attempt_binding')!=record.get('attempt_binding'):raise ValueError('run binding changed during read')
        record=observed_record
    expected=dict(project_id=project,epoch=plan['epoch'],plan_hash=plan['plan_hash'],confirmed_by=getpass.getuser(),
        budget_hash=seal(plan['execution_budget']),model_calls_allowed=0,execution_started=False,approval_id=approval_id)
    if (plan['project_id']!=project or seal({k:v for k,v in plan.items() if k!='plan_hash'})!=plan['plan_hash'] or
        approval!=expected or record['approval_id']!=approval_id or record['plan_hash']!=plan['plan_hash']):
        raise ValueError('run approval binding mismatch')
    if record['status']!='dispatching' or not record.get('attempt_binding'):raise ValueError('no cancellable bound dispatch')
    b=record['attempt_binding'];aid=b['attempt_id']
    if not re.fullmatch('[0-9a-f]{32}',aid) or not re.fullmatch('[0-9a-f]{64}',b['fingerprint']):raise ValueError('invalid attempt binding')
    path=_file(Path(root),'runs/'+aid+'/attempt.json');directory=path.parent
    state=execution.read_attempt(directory)
    if (state['attempt_id']!=aid or state['fingerprint']!=b['fingerprint'] or state['inputs']!=b['inputs'] or
        state['status'] not in {'preparing','running',*execution.TERMINAL} or state['model_calls']!=0):raise ValueError('attempt mismatch')
    resolved_path=_file(directory,'resolved.json')
    if set(b['inputs'])!={'snapshot.parquet','resolved.json'} or execution.digest(resolved_path)!=b['inputs']['resolved.json']:
        raise ValueError('execution inputs mismatch')
    resolved=json.loads(resolved_path.read_bytes());budget=plan['execution_budget']
    if resolved['spec']['method']=='daily_metric_description_v1' and resolved.get('plan_binding')!=execution.binding_for_plan(plan,approval_id):
        raise ValueError('description execution plan binding mismatch')
    if (resolved['spec']!=plan['execution_spec'] or seal(resolved['code'])!=plan['execution_code_ref'] or
        resolved['snapshot_sha256']!=b['inputs']['snapshot.parquet'] or
        resolved['limits']!=dict(seconds=budget['seconds'],memory_bytes=budget['memory_bytes'],output_bytes=budget['output_bytes'],threads=budget['threads']) or
        hashlib.sha256(json.dumps(resolved,sort_keys=True,allow_nan=False).encode()).hexdigest()!=b['fingerprint']):
        raise ValueError('execution contract mismatch')
    return b,state,directory


def observe(root,project,approval_id,observed_record=None):
    b,state,directory=_bound(root,project,approval_id,observed_record)
    marker=directory/'cancel.json';requested=False
    if marker.exists():
        doc=json.loads(_file(directory,'cancel.json').read_bytes())
        if doc['attempt_id']!=b['attempt_id'] or doc['fingerprint']!=b['fingerprint']:raise ValueError('cancel binding mismatch')
        requested=True
    return dict(attempt_binding={k:b[k] for k in ['attempt_id','fingerprint']},execution_status=state['status'],
        cancel_requested=requested,can_cancel=state['status'] not in execution.TERMINAL and not requested,
        activity='bound_not_live_verified')


def cancel(root,project,approval_id,attempt_id,fingerprint):
    b,state,directory=_bound(root,project,approval_id)
    if b['attempt_id']!=attempt_id or b['fingerprint']!=fingerprint:raise ValueError('cancel target changed')
    return execution.request_cancel(directory,expected_fingerprint=fingerprint)
