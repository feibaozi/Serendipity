"""Same-topic user delivery intent, separate from the lead's stage contract.

An intent is bounded research context. It grants no data access, computation,
formal approval, or start permission, and does not rewrite the original topic.
"""
import getpass
import json
from typing import Literal

from pydantic import Field

from . import dialogue, project_closure, specialist_rounds, team_dispatch as dispatch, team_dispatch_summary as summaries
from . import team_model_authorization as authorization
from .planning import Contract, seal
from .team_user_clarification import _safe_text


class Intent(Contract):
    op: Literal['user_delivery_intent']
    project: str = Field(min_length=1)
    review_version: str = Field(pattern=r'^[a-f0-9]{64}$')
    previous_summary_receipt: str = Field(pattern=r'^[a-f0-9]{64}$')
    job_id: str = Field(pattern=r'^[a-f0-9]{64}$')
    chain_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    round_number: Literal[1]
    owner: str = Field(min_length=1)
    original_question: str = Field(min_length=1)
    stage_minimum_delivery: str = Field(min_length=1)
    source_message_id: str = Field(pattern=r'^[a-f0-9]{64}$')
    source_kind: Literal['authenticated_owner_intent', 'manual_developer_transcription']
    minimum_delivery: str = Field(min_length=1, max_length=2000)
    confirm_official_model: Literal[True]
    authorized_to_execute: Literal[False]


def _validate(event):
    parsed = Intent.model_validate(event)
    if (event['confirm_official_model'] is not True or event['authorized_to_execute'] is not False
            or type(event['round_number']) is not int or event != parsed.model_dump()
            or event['job_id'] != seal([event['project'], event['review_version'], event['chain_id'], 1])):
        raise ValueError('delivery intent has an invalid job identity or permission boundary')
    _safe_text(event['minimum_delivery'])
    return event


def require_record(db, version, row):
    """Prove the actual immutable event against its prior saved topic and stage."""
    history = dispatch._history(db, version)
    positions = [index for index, actual in enumerate(history) if actual['binding'] == row['binding']]
    if len(positions) != 1 or history[positions[0]] != row:
        raise ValueError('delivery intent requires its exact actual dispatch record')
    event = _validate(row['event'])
    if (event['project'] != history[0]['event']['project'] or event['review_version'] != version):
        raise ValueError('delivery intent belongs to another topic or review')
    prior = summaries._saved(db, version, receipt=event['previous_summary_receipt'])
    head = prior['event']['evidence']['round_head'] if prior else None
    heads = [index for index, actual in enumerate(history) if actual['binding'] == head]
    if len(heads) != 1 or heads[0] >= positions[0]:
        raise ValueError('delivery intent must follow its actual prior summary evidence')
    saved = summaries.require_owner_summary(db, version, event['previous_summary_receipt'])
    evidence = saved['event']['evidence']
    if (event['original_question'] != evidence['question']
            or event['stage_minimum_delivery'] != evidence['first_reply']['minimum_delivery']):
        raise ValueError('delivery intent changed the original question or prior stage contract')
    # Each user message has one immutable source. Several messages may inform
    # the same stage; deciding how to reconcile them belongs to the lead.
    duplicates = [actual for actual in history if actual['event']['op'] == 'user_delivery_intent'
        and actual['event'].get('source_message_id') == event['source_message_id']]
    if len(duplicates) != 1 or duplicates[0] != row:
        raise ValueError('delivery intent has a duplicate message source')
    return dict(binding=row['binding'], previous_summary_receipt=event['previous_summary_receipt'],
        minimum_delivery=event['minimum_delivery'], source_kind=event['source_kind'],
        source_message_id=event['source_message_id'], question=event['original_question'],
        stage_minimum_delivery=event['stage_minimum_delivery'])


def require_authority(db, root, version, row, *, current=False):
    """Bind journal identity to the original persisted job and metadata chain."""
    from app.api import research_team_worker as worker
    safe = require_record(db, version, row)
    event = row['event']
    jobs = worker._rows(root, 'project_id=? AND review_version=? AND job_id=?',
        (event['project'], version, event['job_id']))
    if (len(jobs) != 1 or jobs[0]['chain_id'] != event['chain_id']
            or jobs[0]['round_number'] != 1):
        raise ValueError('delivery intent differs from the original persisted research job')
    with dialogue.connection(root) as metadata:
        chain, _ = authorization._scope(metadata, event['chain_id'], event['project'], current=current)
        if chain['owner'] != event['owner']:
            raise ValueError('delivery intent differs from its original chain owner')
    return safe


def summary_records(db, version, rows):
    return [require_record(db, version, row) for row in rows if row['event']['op'] == 'user_delivery_intent']


def pending(db, version):
    saved = summaries._saved(db, version)
    if saved is None:
        return []
    return [item for item in summary_records(db, version, dispatch._history(db, version))
        if item['previous_summary_receipt'] == saved['binding']]


def _matching(db, root, project, version, expected_summary, source_message_id,
              minimum_delivery, source_kind, owner):
    rows = [row for row in dispatch._history(db, version) if row['event']['op'] == 'user_delivery_intent']
    matches = [row for row in rows if row['event'].get('source_message_id') == source_message_id]
    if matches:
        if len(matches) != 1:
            raise ValueError('duplicate source message for user delivery intent')
        row, = matches
        require_authority(db, root, version, row)
        event = row['event']
        if (event['project'], event['previous_summary_receipt'], event['minimum_delivery'],
                event['source_kind'], event['owner']) != (
                project, expected_summary, minimum_delivery, source_kind, owner):
            raise ValueError('conflicting user delivery intent for the exact source message')
        return dict(binding=row['binding'], state='recorded', authorized_to_execute=False)
    stage = [row for row in rows if row['event'].get('previous_summary_receipt') == expected_summary]
    if stage:
        row = stage[-1]
        require_authority(db, root, version, row)
        event = row['event']
        if (event['minimum_delivery'], event['source_kind'], event['owner']) == (minimum_delivery, source_kind, owner):
            return dict(binding=row['binding'], state='unchanged', authorized_to_execute=False)
    latest = summaries._saved(db, version)
    if latest is None or latest['binding'] != expected_summary:
        raise ValueError('new delivery intent requires the current saved summary')
    if rows:
        row = rows[-1]
        require_authority(db, root, version, row)
        event = row['event']
        if (event['minimum_delivery'], event['source_kind'], event['owner']) == (minimum_delivery, source_kind, owner):
            return dict(binding=row['binding'], state='unchanged', authorized_to_execute=False)
    return None


def submit(root, project, *, expected_version, expected_summary, source_message_id,
           minimum_delivery, confirm_official_model, source_kind='authenticated_owner_intent'):
    from app.api import research_team_actions as actions, research_team_round as review, research_team_worker as worker
    if confirm_official_model is not True:
        raise ValueError('explicit official-model purpose permission required')
    if (not isinstance(minimum_delivery, str) or not 1 <= len(minimum_delivery) <= 2000
            or not isinstance(source_message_id, str) or len(source_message_id) != 64
            or any(char not in 'abcdef0123456789' for char in source_message_id)
            or source_kind not in ('authenticated_owner_intent', 'manual_developer_transcription')):
        raise ValueError('bounded plain user intent and exact source identity required')
    minimum_delivery = _safe_text(minimum_delivery)
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed']:
        raise ValueError('project is closed')
    _, _, version, path = review.context(root, project)
    if version != expected_version or not path.is_file():
        raise ValueError('current original review required for user delivery intent')
    owner = getpass.getuser()
    with specialist_rounds.read_snapshot(path) as db:
        existing = _matching(db, root, project, version, expected_summary, source_message_id,
            minimum_delivery, source_kind, owner)
        if existing:
            return existing
    with actions._current(root, project, version, expected_summary, allow_pending_context=True) as (db, saved):
        existing = _matching(db, root, project, version, expected_summary, source_message_id,
            minimum_delivery, source_kind, owner)
        if existing:
            return existing
        jobs = [job for job in worker.jobs(root, project) if job.review_version == version]
        if len(jobs) != 1:
            raise ValueError('user delivery intent requires one original research job')
        job, = jobs
        completed = job.state == 'completed' and job.stage == 'plan'
        working = job.state in ('running', 'waiting') and job.stage == 'begin'
        if (not (completed or working) or job.round_number != 1
                or completed and (job.decision or {}).get('summary_receipt') != expected_summary
                or (job.decision or {}).get('action') == 'prepare_plan'
                or job.plan is not None and job.plan.get('kind') != 'role_design_preview'):
            raise ValueError('user delivery intent requires a completed stage without a formal pending plan')
        with dialogue.connection(root) as metadata:
            chain, _ = authorization._scope(metadata, job.chain_id, project, current=True)
            if chain['owner'] != owner:
                raise PermissionError('original research owner required')
            # Intake records context only. Each execution retains its own
            # original-ticket reconciliation and current send permissions.
        event = dict(op='user_delivery_intent', project=project, review_version=version,
            previous_summary_receipt=expected_summary, job_id=job.job_id, chain_id=job.chain_id,
            round_number=job.round_number, owner=owner, original_question=saved['evidence']['question'],
            stage_minimum_delivery=saved['evidence']['first_reply']['minimum_delivery'],
            source_message_id=source_message_id, source_kind=source_kind, minimum_delivery=minimum_delivery,
            confirm_official_model=True, authorized_to_execute=False)
        _validate(event)
        dispatch._append(db, version, dispatch._history(db, version), event)
        row = dispatch._history(db, version)[-1]
        require_authority(db, root, version, row, current=True)
        from . import team_owner_work
        with dialogue.connection(root) as ledger:
            team_owner_work.replace_unreserved_summary_context(db, ledger, version, project, row['binding'])
        return dict(binding=row['binding'], state='recorded', authorized_to_execute=False)
