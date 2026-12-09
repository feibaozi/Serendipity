"""Explicit append-only scope review, not an execution or export grant."""
from datetime import datetime, timezone
import getpass
import json
from typing import Literal
from pydantic import Field
from ..planning import Contract, canonical, seal
from ..dialogue import connection, read_dialogue
from . import read_handoff
from .action_history import targets
from . import proposal_context
from .bounded_scope import ResearchScope, assess
from .scope_state import budget_state, candidate_attempt


class Preview(Contract):
    target_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    dataset_id: str = Field(min_length=1,max_length=200)
    scope: ResearchScope
    round_number: int = Field(ge=1)


class Confirmation(Preview):
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    previous_record_hash: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    confirm_scope: Literal[True]


def _latest(conn,project,approval):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='research_scope_reviews'").fetchone():return None
    row=conn.execute('SELECT document FROM research_scope_reviews WHERE project_id=? AND approval_id=? ORDER BY rowid DESC LIMIT 1',
                     (project,approval)).fetchone()
    if row is None:return None
    record=json.loads(row['document'])
    if seal({k:v for k,v in record.items() if k!='record_hash'})!=record['record_hash']:
        raise ValueError('scope review integrity failure')
    if record['operator']!=getpass.getuser():raise PermissionError('scope review owner mismatch')
    return record


def _context(root,project,approval,target_hash,dataset_id):
    handoff=read_handoff(root,project,approval)
    selected=[t for t in targets(root,project,approval) if t['target_hash']==target_hash and t['current']]
    if len(selected)!=1:raise ValueError('current proposal target required')
    target=selected[0]
    session=read_dialogue(root,project)
    with connection(root) as conn:
        row=conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(session['dataset_id'],)).fetchone()
    if row is None:raise ValueError('registered source required')
    evidence_source=json.loads(row['document'])
    if seal(evidence_source)!=handoff['provenance']['source_hash']:raise ValueError('source changed since evidence')
    with connection(root) as conn:
        selected_source=conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(dataset_id,)).fetchone()
    if selected_source is None:raise ValueError('registered scope source required')
    source=json.loads(selected_source['document'])
    if not source['research_allowed']:raise ValueError('source research use not allowed')
    if target['action']['kind']!='new_experiment' and dataset_id!=session['dataset_id']:
        raise ValueError('only a new candidate may select another source')
    source_hash=seal(source)
    context=proposal_context.status(root,project,approval)
    if context['review'] and not context['valid']:raise ValueError('question context changed')
    budget=budget_state(root,project)
    if budget['state']=='scope_changed':raise ValueError('chain member binding changed')
    binding=dict(project_id=project,approval_id=approval,target_hash=target_hash,
        handoff_hash=handoff['handoff_hash'],context_hash=(context['review'] or {}).get('context_hash'),
        session_hash=seal(session),dataset_id=dataset_id,source_hash=source_hash,
        evidence_source_hash=handoff['provenance']['source_hash'],question_hash=seal(target['action']['target_question']),
        chain_id=budget['chain_id'],member_binding=budget['binding'],
        limits_hash=budget.get('limits_hash'),expires_at=budget.get('expires_at'))
    return binding,target,source,budget


def prepare(root,project,approval,body):
    body=Preview.model_validate(body)
    binding,target,source,budget=_context(root,project,approval,body.target_hash,body.dataset_id)
    scope=body.scope
    if scope.question_hash!=binding['question_hash'] or scope.source_hash!=binding['source_hash']:
        raise ValueError('scope question or source mismatch')
    if not set(scope.symbols)<=set(source['symbols']):raise ValueError('scope exceeds registered population')
    round_limit = budget['limits']['rounds']
    if budget['chain_id'] is None or body.round_number<1 or (round_limit is not None and body.round_number>round_limit):
        raise ValueError('explicit chain and valid round required')
    document=dict(binding=binding,scope=scope.model_dump(),round_number=body.round_number,
                  authorized_to_execute=False,external_allowed=False)
    return dict(document,preview_hash=seal(document))


def confirm(workspace,project,approval,body,*,operator):
    if operator!=getpass.getuser():raise PermissionError('local scope reviewer required')
    body=Confirmation.model_validate(body)
    with workspace.connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        preview=prepare(workspace.root,project,approval,body.model_dump(include={'target_hash','dataset_id','scope','round_number'}))
        if preview['preview_hash']!=body.preview_hash:raise ValueError('scope preview changed')
        old=_latest(conn,project,approval)
        request_hash=seal(body.model_dump())
        if old and old['request_hash']==request_hash:return old
        if (old['record_hash'] if old else None)!=body.previous_record_hash:
            raise ValueError('scope confirmation changed; review again')
        record=dict(project_id=project,approval_id=approval,preview=preview,request_hash=request_hash,
                    operator=operator,at=datetime.now(timezone.utc).isoformat(),
                    previous_record_hash=body.previous_record_hash,authorized_to_execute=False,external_allowed=False)
        record['record_hash']=seal(record)
        conn.execute('''CREATE TABLE IF NOT EXISTS research_scope_reviews (
            record_hash TEXT PRIMARY KEY,project_id TEXT NOT NULL,approval_id TEXT NOT NULL,document TEXT NOT NULL)''')
        conn.execute('INSERT INTO research_scope_reviews VALUES (?,?,?,?)',
                     (record['record_hash'],project,approval,canonical(record)))
        return record


def status(root,project,approval):
    with connection(root) as conn:record=_latest(conn,project,approval)
    valid=False
    if record:
        p=record['preview']
        try:
            current=prepare(root,project,approval,dict(target_hash=p['binding']['target_hash'],dataset_id=p['binding']['dataset_id'],scope=p['scope'],round_number=p['round_number']))
            valid=current==p
        except ValueError:pass
    return dict(review=record,valid=valid,authorized_to_execute=False,external_allowed=False)


def gate(root,project,approval,target):
    state=status(root,project,approval)
    record=state['review']
    if not state['valid'] or record['preview']['binding']['target_hash']!=target['target_hash']:
        return dict(can_handoff=False,blockers=['scope_confirmation_required'],scope_record_hash=None)
    p=record['preview']
    binding,current,source,budget=_context(root,project,approval,target['target_hash'],p['binding']['dataset_id'])
    action=current['action'];pending=action['kind']=='new_experiment'
    method=None
    ready=False
    if pending:
        from ..data_catalogue import read_capability
        cap=read_capability(root,p['binding']['dataset_id'])
        ready=cap.get('facts_state')=='current' and any(m['method_id']==action['method_id'] and m['ready']
                                                      for m in cap['method_admissions'])
        method=dict(method_id=action['method_id'],parameters={})
    request=dict(question_hash=binding['question_hash'],source_hash=binding['source_hash'],symbols=p['scope']['symbols'],
        tool={'review_evidence':'read_evidence','clarify':'ask_user','new_experiment':'prepare_plan'}[action['kind']],method=method)
    attempt=candidate_attempt(root,project,current)
    result=assess(p['scope'],request,expected_scope_hash=seal(p['scope']),budget=budget,
        round_number=p['round_number'],method_ready=ready,attempt_state=attempt['state'],parameters_pending=pending)
    return dict(result,scope_record_hash=record['record_hash'],budget=budget,attempt=attempt)


def form(root,project,approval):
    """Public read-only inputs; no client-side hashing or guessed source semantics."""
    from .candidate_portal import sources
    handoff=read_handoff(root,project,approval)
    state=status(root,project,approval)
    session=read_dialogue(root,project)
    from .action_history import completed_keys
    handled=completed_keys(root,project,approval)
    return dict(**state,targets=[dict(target_hash=t['target_hash'],question=t['action']['target_question'],
        question_hash=seal(t['action']['target_question']),kind=t['action']['kind'],method_id=t['action']['method_id'])
        for t in targets(root,project,approval) if t['current'] and t['action_key'] not in handled],sources=sources(root)['items'],
        original_dataset_id=session['dataset_id'],budget=budget_state(root,project),
        evidence_source_hash=handoff['provenance']['source_hash'])
