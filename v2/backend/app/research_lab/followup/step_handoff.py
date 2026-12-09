"""Explicit single-step navigation handoff, never completion or execution."""
from datetime import datetime, timezone
import getpass
import json
from typing import Literal

from pydantic import Field
from ..planning import Contract, canonical, seal
from ..dialogue import connection
from .action_history import targets
from .round_preview import read_preview
from . import scope_review


class Selection(Contract):
    decision_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    target_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    confirm_handoff: Literal[True]


def _records(conn, project, approval):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_step_handoffs'").fetchone():
        return []
    result = [json.loads(r['document']) for r in conn.execute(
        'SELECT document FROM research_step_handoffs WHERE project_id=? AND approval_id=? ORDER BY rowid',
        (project, approval))]
    for record in result:
        if seal({k:v for k,v in record.items() if k!='record_hash'}) != record['record_hash']:
            raise ValueError('handoff record integrity failure')
    return result


def _options(root, project, approval, preview):
    all_targets = targets(root, project, approval)
    recommendations = {a['action_key']:a['recommendation'] for a in preview['actions']}
    allowed = {'read_existing_evidence','wait_for_user','wait_for_new_plan'}
    return [dict(t, recommendation=recommendations[t['action_key']]) for t in all_targets
            if t['current'] and recommendations.get(t['action_key']) in allowed]


def panel(root, project, approval):
    preview = read_preview(root, project, approval)
    options = _options(root, project, approval, preview)
    scope = scope_review.status(root, project, approval)
    checked = [dict(t,scope_assessment=scope_review.gate(root,project,approval,t)) for t in options]
    preview = _bound_preview(preview, checked, scope)
    options = [t for t in checked if t['scope_assessment']['can_handoff']]
    with connection(root) as conn:
        records = _records(conn, project, approval)
    return dict(preview=preview,options=options,scope_status=scope,
                handoffs=[dict(record=r,current=r['decision_hash']==preview['decision_hash']
                               and any(t['target_hash']==r['target_hash'] for t in options)) for r in records],
                authorized_to_execute=False,external_allowed=False,automatic_next_round=False)


def _bound_preview(preview, options, scope):
    value=dict(preview, scope_record_hash=scope['review']['record_hash'] if scope['review'] else None,
               scope_valid=scope['valid'],scope_checks=[dict(target_hash=t['target_hash'],assessment=t['scope_assessment']) for t in options])
    return dict(value,decision_hash=seal(value))


def _selection(root, project, approval, body):
    state = panel(root, project, approval)
    preview = state['preview']
    if preview['decision_hash'] != body.decision_hash:
        raise ValueError('decision preview changed; review again')
    selected = [t for t in state['options'] if t['target_hash']==body.target_hash]
    if len(selected)!=1:
        raise ValueError('action is unavailable, stale or already handled')
    return preview, selected[0]


def handoff(workspace, project, approval, body, *, operator):
    if operator != getpass.getuser():
        raise PermissionError('local operator required')
    body = Selection.model_validate(body)
    _selection(workspace.root, project, approval, body)
    with workspace.connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        preview, target = _selection(workspace.root, project, approval, body)
        prior = next((r for r in _records(conn,project,approval) if r['decision_hash']==body.decision_hash),None)
        if prior:
            if prior['target_hash']!=body.target_hash:
                raise ValueError('a different action was already selected for this preview')
            return prior
        kind = target['action']['kind']
        candidate = None
        if kind=='review_evidence':
            destination = dict(kind='existing_result',project_id=project,approval_id=approval,
                               evidence_refs=target['evidence_refs'])
        elif kind=='clarify':
            destination = dict(kind='manual_dialogue',project_id=project,
                               question=target['action']['target_question'],auto_fill=False,auto_send=False)
        elif kind=='new_experiment':
            from .candidates import preview_candidate
            result = preview_candidate(workspace.root,project,approval,target['request_hash'],target['action_index'],
                expected_handoff_hash=target['handoff_hash'],reviewed_by=operator)
            candidate = result['candidate']
            if candidate is None:
                raise ValueError('no eligible new candidate preview')
            destination = dict(kind='candidate_review',project_id=project,approval_id=approval,
                               request_hash=target['request_hash'],action_index=target['action_index'])
        else:
            raise ValueError('unsupported handoff action')
        record = dict(schema_version='research_step_handoff_v1',project_id=project,approval_id=approval,
            decision_hash=body.decision_hash,input_hash=preview['input_hash'],target_hash=body.target_hash,
            target=target,destination=destination,candidate_preview=candidate,
            scope_record_hash=target['scope_assessment']['scope_record_hash'],
            operator=operator,at=datetime.now(timezone.utc).isoformat(),
            action_completed=False,candidate_registered=False,plan_approved=False,
            authorized_to_execute=False,external_allowed=False,automatic_next_round=False)
        record['record_hash']=seal(record)
        conn.execute('''CREATE TABLE IF NOT EXISTS research_step_handoffs (
            record_hash TEXT PRIMARY KEY, project_id TEXT NOT NULL, approval_id TEXT NOT NULL,
            decision_hash TEXT NOT NULL, document TEXT NOT NULL,
            UNIQUE(project_id,approval_id,decision_hash))''')
        conn.execute('INSERT INTO research_step_handoffs VALUES (?,?,?,?,?)',
                     (record['record_hash'],project,approval,body.decision_hash,canonical(record)))
    return record
