"""Recheck current human scope when candidate parameters or plans are consumed."""
import getpass
import json
from ..dialogue import connection,read_dialogue
from ..planning import seal
from . import scope_review
from .bounded_scope import ResearchScope,StepRequest


def current(root,project):
    with connection(root) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='next_plan_candidates'").fetchone():return None
        row=conn.execute('SELECT owner,document FROM next_plan_candidates WHERE project_id=?',(project,)).fetchone()
    if row is None:return None
    if row['owner']!=getpass.getuser():raise PermissionError('candidate owner required')
    record=json.loads(row['document']);candidate=record['candidate'];parent=candidate['parent']
    if candidate['candidate_hash']!=seal({k:v for k,v in candidate.items() if k!='candidate_hash'}):
        raise ValueError('candidate integrity failure')
    state=scope_review.status(root,parent['project_id'],parent['run_locator'])
    if not state['valid']:raise ValueError('current parent scope confirmation required')
    review=state['review'];p=review['preview'];binding=p['binding']
    _,target,_,_=scope_review._context(root,parent['project_id'],parent['run_locator'],binding['target_hash'],binding['dataset_id'])
    if (target['request_hash']!=parent['request_hash'] or target['action']['kind']!='new_experiment'
            or target['handoff_hash']!=parent['handoff_hash']
            or seal(dict(handoff_hash=target['handoff_hash'],action=target['action']))!=candidate['candidate_key']):
        raise ValueError('scope belongs to another candidate')
    session=read_dialogue(root,project)
    if (binding['dataset_id']!=session['dataset_id'] or record['dataset_id']!=session['dataset_id']
            or binding['source_hash']!=record['source_hash']):
        raise ValueError('candidate source requires new scope review')
    return dict(scope_record_hash=review['record_hash'],scope=p['scope'],round_number=p['round_number'],
                chain_id=binding['chain_id'],target_hash=binding['target_hash'],
                parent_project_id=parent['project_id'],parent_approval_id=parent['run_locator'])


def validate(root,project,understanding):
    binding=current(root,project)
    if binding is None:return None
    scope=ResearchScope.model_validate(binding['scope'])
    # Only numeric range checks belong here. The existing compiler remains the
    # authority for supported definitions, evidence, timing and fixed semantics.
    description='metric' in understanding
    metric=understanding['metric' if description else 'signal']['value']
    values={'lookback_sessions':metric['lookback_sessions']}
    if not description:
        values.update(threshold=metric['threshold'],horizon_sessions=understanding['outcome']['value']['horizon_sessions'])
    request=StepRequest.model_validate(dict(question_hash=seal(understanding['original_text']),source_hash=scope.source_hash,
        symbols=understanding['population']['value'],tool='prepare_plan',
        method=dict(method_id=understanding['method_candidate'],parameters={
            k:dict(minimum=v,maximum=v) for k,v in values.items()})))
    if request.question_hash!=scope.question_hash or not set(request.symbols)<=set(scope.symbols):
        raise ValueError('candidate question or population outside scope')
    allowed=next((m for m in scope.methods if m.method_id==request.method.method_id),None)
    if 'prepare_plan' not in scope.tools or allowed is None or set(allowed.parameters)!=set(values):
        raise ValueError('candidate method or parameter set outside scope')
    if any(not allowed.parameters[k].minimum<=v<=allowed.parameters[k].maximum for k,v in values.items()):
        raise ValueError('candidate parameter outside reviewed range')
    return {k:v for k,v in binding.items() if k!='scope'}


def status(root,project):
    try:
        binding=current(root,project)
        return dict(valid=binding is not None,binding=binding,reason=None)
    except ValueError as exc:
        return dict(valid=False,binding=None,reason=str(exc))


def check_plan(root,project,plan):
    with connection(root) as conn:
        row=conn.execute('SELECT document FROM flow_proposals WHERE project_id=? AND proposal_id=?',
                         (project,plan['proposal_id'])).fetchone()
    if row is None:raise ValueError('plan proposal missing')
    document=json.loads(row['document'])
    binding=validate(root,project,document['understanding'])
    if plan.get('research_scope_binding')!=binding:
        raise ValueError('plan scope confirmation changed')
    if binding is not None and document.get('origin')=='human_candidate_parameters_v1' and document['scope_binding']!=binding:
        raise ValueError('parameters require renewed scope confirmation')
    if binding is not None and document.get('origin')=='human_candidate_parameters_v1' and plan['understanding_provenance']['human_parameters_hash']!=seal(document):
        raise ValueError('plan parameter evidence changed')
    return binding


class StartBlocked(ValueError):
    def __init__(self,code,message):
        super().__init__(message)
        self.code=code


def require_start_handoff(conn,project,binding,chain_id,round_number):
    from .step_handoff import _records

    if chain_id is None or binding['chain_id']!=chain_id:
        raise ValueError('start must use the reviewed parent chain')
    if type(round_number) is not int or binding['round_number']!=round_number:
        raise ValueError('start round does not match the confirmed scope round')
    row=conn.execute('SELECT document FROM next_plan_candidates WHERE project_id=?',(project,)).fetchone()
    candidate=json.loads(row['document'])['candidate']
    records=_records(conn,binding['parent_project_id'],binding['parent_approval_id'])
    if not any(r['scope_record_hash']==binding['scope_record_hash'] and r['target_hash']==binding['target_hash']
               and r['destination']['kind']=='candidate_review' and r['candidate_preview']==candidate for r in records):
        raise StartBlocked('handoff_missing','current step handoff for this candidate and scope is required')


def require_unattempted(conn,project):
    # Candidate project identity survives parameter and approval revisions.
    if conn.execute('''SELECT 1 FROM chain_compute_links l
        LEFT JOIN flow_v2_starts s ON s.approval_id=l.approval_id
        WHERE l.project_id=? AND s.approval_id IS NULL''',(project,)).fetchone():
        raise StartBlocked('reservation_unknown','candidate compute reservation state unknown; inspect before proceeding')
    if conn.execute('''SELECT 1 FROM chain_compute_links WHERE project_id=?
        UNION ALL SELECT 1 FROM flow_v2_starts s JOIN flow_v2_approvals a ON a.approval_id=s.approval_id
        WHERE a.project_id=? LIMIT 1''',(project,project)).fetchone():
        raise StartBlocked('already_attempted','candidate already attempted; inspect the existing run')
