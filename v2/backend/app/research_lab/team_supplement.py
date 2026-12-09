"""Owner permission for one synthetic supplement, separate from local intake."""
from contextlib import closing
from hashlib import sha256
import getpass
import sqlite3
from typing import Annotated, Literal

from pydantic import Field

from . import dialogue, project_closure, specialist_rounds, team_dispatch_summary, team_disposition
from .planning import Contract, seal
from .team_user_clarification import _safe_text


Digest = Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]
Text = Annotated[str, Field(min_length=1)]
RESUMABLE_ACTIONS = frozenset(('wait_material', 'round_stopped', 'exit_brief'))


class PermissionScope(Contract):
    project: Text
    review_version: Digest
    chain_id: Text
    job_id: Digest
    round_number: int = Field(ge=1, strict=True)
    previous_summary: Digest
    decision: Digest
    branch: Digest
    prior_work: Digest
    ref: Text
    recheck: list[str] = Field(min_length=1)
    resume: Digest


class PermissionDocument(Contract):
    protocol: Literal['team_synthetic_supplement_v1']
    scope: PermissionScope
    value: str = Field(min_length=1, max_length=12000)
    value_sha256: Digest
    reviewed_by: Text
    confirm_synthetic_projection: Literal[True]
    confirm_official_model: Literal[True]
    destination: Literal['deepseek_official']
    purpose: Literal['same_question_supplement_recheck']
    authorized_to_execute: Literal[False]


def _subject(project, version):
    return ['team_synthetic_supplement_permissions', project, version]


def permissions(db, project, version):
    return [row['binding'] for row in specialist_rounds.history(db, _subject(project, version))]


def _reviewed_value(value):
    try:
        return _safe_text(value)
    except ValueError as error:
        raise ValueError('supplement requires reviewed plain synthetic projection text') from error


def require_permission(db, project, version, binding):
    """Prove the exact permitted content against the historical gate and pending."""
    matches = [row for row in specialist_rounds.history(db, _subject(project, version))
               if row['binding'] == binding]
    if len(matches) != 1:
        raise ValueError('exact supplement permission required')
    row, = matches
    event = row['event']
    if set(event) != {'op', 'document'} or event['op'] != 'permit_synthetic_supplement':
        raise ValueError('invalid supplement permission record')
    if event['document'].get('protocol') == 'team_plan_material_supplement_v1':
        from .team_plan_material_supplement import require_document
        require_document(db, project, version, event['document'])
        return row
    document = PermissionDocument.model_validate(event['document'])
    scope = document.scope
    if ((scope.project, scope.review_version) != (project, version)
            or scope.job_id != seal([project, version, scope.chain_id, scope.round_number])
            or sha256(document.value.encode('utf-8')).hexdigest() != document.value_sha256):
        raise ValueError('supplement permission scope or content changed')
    _reviewed_value(document.value)
    saved = team_dispatch_summary.require_owner_summary(db, version, scope.previous_summary)
    decisions = specialist_rounds.history(db, ['team_disposition', project, version, scope.previous_summary])
    if not decisions or decisions[0]['binding'] != scope.decision:
        raise ValueError('supplement permission has no exact original disposition')
    decision = decisions[0]['event']
    if (decision['gates'].get(scope.branch, {}).get(scope.ref) != scope.recheck
            or decision['branches'].get(scope.branch, {}).get('work_id') != scope.prior_work):
        raise ValueError('supplement permission differs from its original branch gate')
    if saved['event']['evidence']['question'] != decision['question']:
        raise ValueError('supplement permission changed the original question')
    pending = specialist_rounds.history(db, ['team_branch_resume', scope.decision, scope.branch])
    if not pending or pending[0]['binding'] != scope.resume:
        raise ValueError('supplement permission has no original pending record')
    source = pending[0]['event']
    expected = dict(branch=scope.branch, project=project, version=version, decision=scope.decision,
        prior_work=scope.prior_work, ref=scope.ref, value=document.value,
        content_hash=team_disposition._content(document.value), recheck=scope.recheck,
        authorized_to_execute=False)
    if source != expected:
        raise ValueError('supplement permission differs from the pending content')
    return row


def pending_subject(db, project, version, binding):
    """Return the pending identity proven by the explicit permission protocol."""
    document = require_permission(db, project, version, binding)['event']['document']
    scope = document['scope']
    if document['protocol'] == 'team_plan_material_supplement_v1':
        from .team_plan_material_supplement import pending_subject as plan_pending_subject
        return plan_pending_subject(scope)
    return ['team_branch_resume', scope['decision'], scope['branch']]


def require_unclaimed_branch(db, project, version, previous_summary, branch):
    """One supplement review per returned work; serialize competing gate refs."""
    for binding in permissions(db, project, version):
        scope = require_permission(db, project, version, binding)['event']['document']['scope']
        if (scope['previous_summary'], scope['branch']) == (previous_summary, branch):
            raise ValueError('branch supplement already accepted; await its owner review')


def projection(db, project, version, binding):
    """Only reviewed research content and provenance enter a role packet."""
    row = require_permission(db, project, version, binding)
    document = row['event']['document']
    scope = document['scope']
    return dict(binding=binding, resume=scope['resume'], previous_summary=scope['previous_summary'],
        decision=scope['decision'], task_id=scope['branch'], prior_work=scope['prior_work'],
        ref=scope['ref'], value=document['value'], value_sha256=document['value_sha256'],
        recheck=scope['recheck'], material_kind='owner_confirmed_synthetic_statement',
        purpose=document['purpose'], authorized_to_execute=False)


def submit(root, project, *, expected_version, expected_summary, expected_decision,
           branch, ref, value, confirm_synthetic_projection, confirm_official_model):
    """Persist explicit permission and the original branch pending atomically."""
    from app.api import research_team_actions as actions, research_team_round as review, research_team_worker as worker

    if confirm_synthetic_projection is not True or confirm_official_model is not True:
        raise ValueError('synthetic content and official model use must both be confirmed')
    value = _reviewed_value(value)
    if len(value) > 12000:
        raise ValueError('supplement exceeds its bounded intake contract')
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed']:
        raise ValueError('project is closed')
    _, _, current, path = review.context(root, project)
    if current != expected_version or not path.is_file():
        raise ValueError('supplement requires its original current review')
    owner = getpass.getuser()
    requested = dict(previous_summary=expected_summary, decision=expected_decision, branch=branch, ref=ref)
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        for binding in permissions(db, project, expected_version):
            row = require_permission(db, project, expected_version, binding)
            document = row['event']['document']
            if document['protocol'] != 'team_synthetic_supplement_v1':
                continue
            scope = document['scope']
            if all(scope[key] == item for key, item in requested.items()):
                if document['reviewed_by'] != owner or document['value'] != value:
                    raise ValueError('conflicting permission for the exact supplement scope')
                return dict(binding=binding, resume=scope['resume'], authorized_to_execute=False)
    with actions._current(root, project, expected_version, expected_summary) as (db, saved):
        matching = [job for job in worker.jobs(root, project) if job.review_version == expected_version]
        if len(matching) != 1:
            raise ValueError('supplement requires one original research job')
        job, = matching
        if (job.state != 'completed' or (job.decision or {}).get('binding') != expected_decision
                or (job.decision or {}).get('action') not in RESUMABLE_ACTIONS):
            raise ValueError('supplement requires its exact completed disposition')
        for binding in permissions(db, project, expected_version):
            document = require_permission(db, project, expected_version, binding)['event']['document']
            if (document['protocol'] == 'team_synthetic_supplement_v1'
                    and all(document['scope'][key] == item for key, item in requested.items())
                    and document['reviewed_by'] == owner and document['value'] == value):
                return dict(binding=binding, resume=document['scope']['resume'], authorized_to_execute=False)
        require_unclaimed_branch(db, project, expected_version, expected_summary, branch)
        pending = team_disposition.branch_resume(db, project, expected_version, saved,
            expected_decision=expected_decision, branch=branch, ref=ref, value=value)
        if pending.get('resume') is None:
            raise ValueError('supplement does not change the registered gate')
        disposition, = specialist_rounds.history(db,
            ['team_disposition', project, expected_version, expected_summary])
        event = disposition['event']
        scope = PermissionScope(project=project, review_version=expected_version, chain_id=job.chain_id,
            job_id=job.job_id, round_number=job.round_number, previous_summary=expected_summary, decision=expected_decision,
            branch=branch, prior_work=event['branches'][branch]['work_id'], ref=ref,
            recheck=event['gates'][branch][ref], resume=pending['resume'])
        document = PermissionDocument(protocol='team_synthetic_supplement_v1', scope=scope, value=value,
            value_sha256=sha256(value.encode('utf-8')).hexdigest(), reviewed_by=owner,
            confirm_synthetic_projection=True, confirm_official_model=True,
            destination='deepseek_official', purpose='same_question_supplement_recheck',
            authorized_to_execute=False)
        rows = specialist_rounds.history(db, _subject(project, expected_version))
        for row in rows:
            prior = row['event']['document']
            if prior['scope'] == scope.model_dump():
                if prior != document.model_dump():
                    raise ValueError('conflicting concurrent supplement permission')
                return dict(binding=row['binding'], resume=scope.resume, authorized_to_execute=False)
        binding = team_disposition._append(db, _subject(project, expected_version), rows,
            dict(op='permit_synthetic_supplement', document=document.model_dump()))
        require_permission(db, project, expected_version, binding)
        return dict(binding=binding, resume=scope.resume, authorized_to_execute=False)
