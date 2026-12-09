"""Append-only permission to reassess an open topic under a new work contract.

This intake neither changes the chain's frozen policy nor starts any role work.
"""
from contextlib import closing
import getpass
import json
import sqlite3
from typing import Literal

from pydantic import Field

from . import dialogue, project_closure, specialist_rounds, team_disposition, team_model_authorization
from .chain_budget import RESEARCH_CONTINUATION_POLICY
from .planning import Contract, canonical, seal


class PermissionScope(Contract):
    project: str = Field(min_length=1)
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    previous_summary: str = Field(pattern=r'^[0-9a-f]{64}$')
    chain_id: str = Field(pattern=r'^[0-9a-f]{32}$')
    job_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    round_number: Literal[1]
    original_policy: str | None = Field(min_length=1)
    target_policy: Literal['research_continuation_v1']
    root_scope: str = Field(pattern=r'^[0-9a-f]{64}$')
    original_authorization: str = Field(pattern=r'^[0-9a-f]{64}$')
    question: str = Field(min_length=1)
    stage_minimum_delivery: str = Field(min_length=1)


def _subject(project, version):
    return ['team-contract-continuation', project, version]


def records(db, project, version):
    return specialist_rounds.history(db, _subject(project, version))


def require_permission(db, project, version, binding):
    matches = [row for row in records(db, project, version) if row['binding'] == binding]
    if len(matches) != 1:
        raise ValueError('contract continuation requires its actual permission')
    row, = matches
    event = row['event']
    scope = event['scope']
    parsed = PermissionScope.model_validate(scope).model_dump()
    if (set(event) != {'op', 'scope', 'reviewed_by', 'confirm_same_scope', 'confirm_contract',
                       'destination', 'purpose', 'authorized_to_execute'}
            or event['op'] != 'permit_contract_continuation'
            or scope['project'] != project or scope['review_version'] != version
            or scope['target_policy'] != RESEARCH_CONTINUATION_POLICY
            or scope['original_policy'] == scope['target_policy']
            or scope != parsed or type(scope['round_number']) is not int
            or scope['job_id'] != seal([project, version, scope['chain_id'], 1])
            or not isinstance(event['reviewed_by'], str) or not event['reviewed_by'].strip()
            or event['confirm_same_scope'] is not True or event['confirm_contract'] is not True
            or event['destination'] != 'deepseek_official'
            or event['purpose'] != 'same_question_contract_reassessment'
            or event['authorized_to_execute'] is not False):
        raise ValueError('contract continuation permission changed')
    from . import team_dispatch_summary
    saved = team_dispatch_summary.require_owner_summary(db, version, scope['previous_summary'])
    evidence = saved['event']['evidence']
    if (scope['question'] != evidence['question']
            or scope['stage_minimum_delivery'] != evidence['first_reply']['minimum_delivery']
            or scope['original_policy'] != json.loads(evidence['materials']['dataset']).get('dispatch_policy')):
        raise ValueError('contract continuation changed its original topic or stage delivery')
    return row


def require_authority(db, root, project, version, binding, *, current=False):
    """Prove historical metadata identity separately from present activation rights."""
    from app.api import research_team_worker as worker

    row = require_permission(db, project, version, binding)
    scope = row['event']['scope']
    with dialogue.connection(root) as metadata:
        chain, original = team_model_authorization._scope(metadata, scope['chain_id'], project, current=current)
        if (chain['owner'] != row['event']['reviewed_by']
                or chain.get('dispatch_policy') != scope['original_policy']
                or original['root_scope'] != scope['root_scope']
                or original['original_authorization'] != scope['original_authorization']):
            raise ValueError('contract continuation differs from the original chain authority')
    jobs = worker._rows(root, 'project_id=? AND review_version=? AND job_id=?',
        (project, version, scope['job_id']))
    if len(jobs) != 1 or jobs[0]['chain_id'] != scope['chain_id'] or jobs[0]['round_number'] != 1:
        raise ValueError('contract continuation differs from its actual persisted job')
    return row


def submit(root, project, *, expected_version, expected_summary, target_policy,
           confirm_same_scope, confirm_contract):
    """Authenticate the original open job and persist a distinct contract permit."""
    from app.api import research_team_actions as actions, research_team_round as review, research_team_worker as worker

    if (target_policy != RESEARCH_CONTINUATION_POLICY
            or confirm_same_scope is not True or confirm_contract is not True):
        raise ValueError('explicit same-scope contract confirmation required')
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed']:
        raise ValueError('contract continuation cannot reopen a closed project')
    _, _, current, path = review.context(root, project)
    if current != expected_version or not path.is_file():
        raise ValueError('contract continuation requires the original current review')
    owner = getpass.getuser()
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        for row in records(db, project, expected_version):
            scope = row['event']['scope']
            if scope['previous_summary'] == expected_summary and scope['target_policy'] == target_policy:
                actual = require_authority(db, root, project, expected_version, row['binding'])
                if actual['event']['reviewed_by'] != owner:
                    raise PermissionError('original contract reviewer required')
                return dict(binding=row['binding'], state='recorded', authorized_to_execute=False)
        if _source_rows(db, expected_version):
            raise ValueError('this review already adopted the requested work contract')
    with actions._current(root, project, expected_version, expected_summary) as (db, saved):
        jobs = [job for job in worker.jobs(root, project) if job.review_version == expected_version]
        if len(jobs) != 1:
            raise ValueError('contract continuation requires one original job')
        job, = jobs
        readonly_stage = ((job.decision or {}).get('action') == 'plan_review_needed'
            and (job.plan or {}).get('kind') == 'role_design_preview')
        if (job.state != 'completed' or job.round_number != 1
                or ((job.decision or {}).get('action') not in ('round_stopped', 'wait_material')
                    and not readonly_stage)):
            raise ValueError('contract continuation requires a stopped stage without a formal plan')
        with dialogue.connection(root) as metadata:
            chain, original_scope = team_model_authorization._scope(metadata, job.chain_id, project, current=True)
            if (chain['owner'] != owner or not chain.get('role_design')
                    or chain.get('dispatch_policy') == target_policy):
                raise ValueError('contract continuation requires the original owner and an older contract')
            if metadata.execute("SELECT 1 FROM sqlite_master WHERE name='chain_model_links'").fetchone():
                unknown = metadata.execute(
                    'SELECT r.result FROM chain_model_links l JOIN model_receipts r '
                    'ON r.grant_id=l.grant_id AND r.request_key=l.request_key '
                    'WHERE l.project_id=? AND l.chain_id=?', (project, job.chain_id)).fetchall()
                if any(json.loads(row[0])['status'] == 'unknown' for row in unknown):
                    raise ValueError('original model transport must be reconciled first')
        scope = dict(project=project, review_version=expected_version, previous_summary=expected_summary,
            chain_id=job.chain_id, job_id=job.job_id, round_number=job.round_number,
            original_policy=chain.get('dispatch_policy'), target_policy=target_policy,
            root_scope=original_scope['root_scope'], original_authorization=original_scope['original_authorization'],
            question=saved['evidence']['question'],
            stage_minimum_delivery=saved['evidence']['first_reply']['minimum_delivery'])
        event = dict(op='permit_contract_continuation', scope=scope, reviewed_by=owner,
            confirm_same_scope=True, confirm_contract=True, destination='deepseek_official',
            purpose='same_question_contract_reassessment', authorized_to_execute=False)
        prior = records(db, project, expected_version)
        for row in prior:
            if row['event']['scope']['previous_summary'] == expected_summary:
                if row['event'] != event:
                    raise ValueError('conflicting concurrent contract continuation')
                return dict(binding=row['binding'], state='recorded', authorized_to_execute=False)
        binding = team_disposition._append(db, _subject(project, expected_version), prior, event)
        require_authority(db, root, project, expected_version, binding)
        return dict(binding=binding, state='recorded', authorized_to_execute=False)


def _source_value(binding):
    return canonical(dict(protocol='team_work_contract_v1', dispatch_policy=RESEARCH_CONTINUATION_POLICY,
        permission_binding=binding, purpose='same_question_contract_reassessment', authorized_to_execute=False))


def _source_rows(db, version, workspace_binding=None):
    from . import team_dispatch as dispatch, team_workspace as workspace
    rows = dispatch._history(db, version)
    if not rows:
        return []
    journal = specialist_rounds.history(db, workspace._subject(rows[0]['event']['notebook']))
    if workspace_binding is not None:
        ends = [i for i,row in enumerate(journal) if row['binding'] == workspace_binding]
        if len(ends) != 1:
            raise ValueError('contract source needs its exact workspace prefix')
        journal = journal[:ends[0]+1]
    return [row for row in journal if row['event']['op'] == 'contract_source']


def pending_permissions(db, project, version):
    registered = {row['event']['permission_binding'] for row in _source_rows(db, version)}
    return [row['binding'] for row in records(db, project, version)
        if row['binding'] not in registered and require_permission(db, project, version, row['binding'])]


def require_registered_source(db, version, ref='work_contract', *, workspace_binding=None):
    from . import team_dispatch as dispatch, team_workspace as workspace
    rows = _source_rows(db, version, workspace_binding)
    if ref != 'work_contract' or len(rows) != 1:
        raise ValueError('work contract needs one actual registered source')
    row, = rows
    event = row['event']
    state = dispatch.status(db, version)
    project = dispatch._history(db, version)[0]['event']['project']
    permission = require_permission(db, project, version, event['permission_binding'])
    expected = dict(op='contract_source', ref=ref, permission_binding=event['permission_binding'],
        value=_source_value(event['permission_binding']))
    notebook = (workspace.view_at(db, state['notebook'], workspace_binding)
        if workspace_binding else workspace.view(db, state['notebook']))
    if (event != expected or notebook['sources'].get(ref) != expected['value']
            or notebook['source_versions'].get(ref) != row['binding']):
        raise ValueError('work contract differs from its actual permitted source')
    return dict(ref=ref, value=expected['value'], version=row['binding'], permission_binding=event['permission_binding'],
        previous_summary_receipt=permission['event']['scope']['previous_summary'])


def register_source(db, root, project, version, binding):
    from . import team_dispatch as dispatch, team_dispatch_summary as summary, team_workspace as workspace
    with dispatch._write(db):
        existing = _source_rows(db, version)
        if existing:
            actual = require_registered_source(db, version)
            if actual['permission_binding'] != binding:
                raise ValueError('a different work contract is already registered')
            return actual
        permission = require_authority(db, root, project, version, binding, current=True)
        scope = permission['event']['scope']
        previous = summary._saved(db, version)
        if previous is None or previous['binding'] != scope['previous_summary']:
            raise ValueError('contract activation requires its original current summary')
        if permission['event']['reviewed_by'] != getpass.getuser():
            raise PermissionError('contract activation requires the original owner')
        notebook = workspace.view(db, dispatch.status(db, version)['notebook'])
        if 'work_contract' in notebook['sources']:
            raise ValueError('work contract cannot overwrite an existing source')
        workspace._append(db, notebook, dict(op='contract_source', ref='work_contract',
            permission_binding=binding, value=_source_value(binding)))
        return require_registered_source(db, version)


def summary_records(db, version, *, workspace_binding=None):
    if not _source_rows(db, version, workspace_binding):
        return []
    return [require_registered_source(db, version, workspace_binding=workspace_binding)]


def pending_summary(db, version, receipt):
    from . import team_dispatch
    project = team_dispatch._history(db, version)[0]['event']['project']
    return any(require_permission(db, project, version, item['permission_binding'])['event']['scope']['previous_summary'] == receipt
        for item in summary_records(db, version))
