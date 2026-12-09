"""Local human action records. No scientific validation or execution rights."""
import getpass
import json
from datetime import datetime, timezone
from typing import Literal

from pydantic import Field

from ..dialogue import connection
from ..planning import Contract, canonical, seal
from . import read_handoff


class Decision(Contract):
    request_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    action_index: int = Field(ge=0, le=1)
    target_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    history_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    status: Literal['accepted', 'completed', 'needs_clarification', 'deferred', 'not_adopted']
    question_resolution: Literal['unresolved', 'answered_within_scope', 'insufficient_evidence']
    note: str = Field(min_length=1, max_length=2000)
    remaining_question: str = Field(max_length=2000)
    evidence_refs: list[str] = Field(max_length=10)
    confirm_record: Literal[True]


def _entries(conn, project, approval):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='research_action_history' AND type='table'").fetchone():
        return []
    rows = conn.execute('SELECT document FROM research_action_history WHERE project_id=? AND approval_id=? '
                        'ORDER BY rowid', (project, approval)).fetchall()
    entries = [json.loads(r['document']) for r in rows]
    for entry in entries:
        if seal({k: v for k, v in entry.items() if k != 'record_hash'}) != entry['record_hash']:
            raise ValueError('action history integrity failure')
    return entries


def read_history(root, project, approval):
    read_handoff(root, project, approval)
    with connection(root) as conn:
        entries = _entries(conn, project, approval)
    return dict(entries=entries, history_hash=seal(entries))


def action_key(request, action):
    return seal(dict(handoff_hash=request['handoff_hash'], context_hash=request.get('context_hash'), action=action))


def targets(root, project, approval):
    from .proposals import Reply, _read_receipts
    from .proposal_context import status
    handoff = read_handoff(root, project, approval)
    context_state = status(root, project, approval)
    context = context_state['review']
    items = []
    for receipt in _read_receipts(root, project, approval):
        if receipt['origin'] != 'live_channel' or receipt['status'] != 'validated':
            continue
        request = receipt['request']
        applicable = (request['handoff_hash'] == handoff['handoff_hash']
                      and (context is None or context_state['valid'])
                      and request['attempt_id'] == handoff['provenance']['attempt_id']
                      and request.get('context_hash') == (context['context_hash'] if context else None))
        for index, action in enumerate(Reply.model_validate_json(receipt['raw_response']).proposals):
            item = dict(request_hash=request['request_hash'], action_index=index,
                        handoff_hash=request['handoff_hash'],context_hash=request.get('context_hash'),
                        receipt_hash=seal(receipt), action=action.model_dump(),
                        action_key=action_key(request, action.model_dump()), current=applicable,
                        evidence_refs=handoff['evidence']['refs'])
            items.append(dict(item, target_hash=seal(item)))
    return items


def panel(root, project, approval):
    return dict(**read_history(root, project, approval), targets=targets(root, project, approval),
                external_allowed=False, authorized_to_execute=False)


def record(workspace, project, approval, body, *, operator):
    if operator != getpass.getuser():
        raise PermissionError('local operator required')
    body = Decision.model_validate(body)
    matches = [t for t in targets(workspace.root, project, approval)
               if t['request_hash'] == body.request_hash and t['action_index'] == body.action_index]
    if len(matches) != 1 or not matches[0]['current'] or matches[0]['target_hash'] != body.target_hash:
        raise ValueError('action, source or context changed')
    target = matches[0]
    if not body.note.strip() or not set(body.evidence_refs).issubset(target['evidence_refs']):
        raise ValueError('review note and existing evidence references required')
    if body.status == 'completed' and (target['action']['kind'] != 'review_evidence' or not body.evidence_refs):
        raise ValueError('only an evidenced read-only review can be marked completed')
    if body.question_resolution == 'answered_within_scope' and (body.status != 'completed' or not body.evidence_refs):
        raise ValueError('answer requires a completed evidenced review')
    if body.status == 'needs_clarification' and not body.remaining_question.strip():
        raise ValueError('clarification must retain an open question')
    intent = dict(target_hash=body.target_hash, status=body.status,
                  question_resolution=body.question_resolution, note=body.note,
                  remaining_question=body.remaining_question, evidence_refs=body.evidence_refs,
                  operator=operator)
    with workspace.connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        current_targets = targets(workspace.root, project, approval)
        if not any(t['target_hash'] == body.target_hash and t['current'] for t in current_targets):
            raise ValueError('action source changed before commit')
        entries = _entries(conn, project, approval)
        # Exact repeated submission reuses its original record, even if the
        # response was lost. The supplied history fingerprint is part of intent.
        submission = seal(dict(body.model_dump(), operator=operator))
        duplicate = next((e for e in entries if e['submission_hash'] == submission), None)
        if duplicate:
            return duplicate
        if seal(entries) != body.history_hash:
            raise ValueError('action history changed; review again')
        previous = next((e for e in reversed(entries) if e['action_key'] == target['action_key']), None)
        if previous and previous['status'] in ('completed', 'not_adopted'):
            raise ValueError('terminal action cannot be silently reopened')
        document = dict(intent, project_id=project, approval_id=approval,
                        request_hash=body.request_hash, action_index=body.action_index,
                        action_key=target['action_key'], action=target['action'],
                        handoff_hash=target['handoff_hash'],context_hash=target['context_hash'],
                        receipt_hash=target['receipt_hash'], submission_hash=submission,
                        at=datetime.now(timezone.utc).isoformat(),
                        scientific_validation=False, authorized_to_execute=False)
        document['record_hash'] = seal(document)
        conn.execute('''CREATE TABLE IF NOT EXISTS research_action_history (
            record_hash TEXT PRIMARY KEY, project_id TEXT NOT NULL,
            approval_id TEXT NOT NULL, document TEXT NOT NULL)''')
        conn.execute('INSERT INTO research_action_history VALUES (?,?,?,?)',
                     (document['record_hash'], project, approval, canonical(document)))
    return document


def completed_keys(root, project, approval):
    entries = read_history(root, project, approval)['entries']
    return {e['action_key'] for e in entries if e['status'] in ('completed', 'not_adopted')}


def summary(root, project, approval):
    """Caller has verified the handoff; omit free-text notes from model input."""
    with connection(root) as conn:
        entries = _entries(conn, project, approval)
    latest = {}
    for entry in entries:
        latest[entry['action_key']] = dict(action_key=entry['action_key'],
            question=entry['action']['target_question'], kind=entry['action']['kind'],
            handoff_hash=entry['handoff_hash'],context_hash=entry['context_hash'],
            status=entry['status'], question_resolution=entry['question_resolution'])
    return list(latest.values())
