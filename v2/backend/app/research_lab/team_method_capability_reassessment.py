"""Frozen synthetic capability arrival for an already reviewed method branch."""
from contextlib import closing
import getpass
import json
import re
import sqlite3

from . import dialogue, prototype, team_dispatch as dispatch, team_dispatch_summary as summaries
from . import team_model_authorization
from .planning import seal


OP = 'method_capability_reassessment'
PROTOCOL = 'method_capability_reassessment_v1'
DESCRIBED_PROTOCOL = 'method_capability_reassessment_v2'
_RELEASE_FIELDS = {'operation', 'operator_version', 'executor_version', 'task_tool_versions',
                   'sample_scope', 'formal_execution_authorized'}
_BINDINGS = ('previous_summary_receipt', 'job_id', 'method_task_id', 'method_work_id',
             'previous_catalogue_hash')


def _matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def validate_event(event, project, version):
    """Check only event shape during dispatch replay."""
    release = event.get('release')
    described = event.get('protocol') == DESCRIBED_PROTOCOL
    extra = {'previous_announcement_binding'} if described else set()
    if (set(event) != {'op', 'protocol', 'project', 'review_version', 'chain_id', 'previous_catalogue_ref',
                       'release', 'authorized_to_execute', *_BINDINGS, *extra}
            or event['protocol'] not in {PROTOCOL, DESCRIBED_PROTOCOL}
            or (event['op'], event['project'], event['review_version']) != (OP, project, version)
            or any(not _matches(r'[a-f0-9]{64}', event[key]) for key in _BINDINGS)
            or not _matches(r'[a-f0-9]{32}', event['chain_id'])
            or event['job_id'] != seal([project, version, event['chain_id'], 1])
            or not _matches(r'tool:[a-f0-9]{64}', event['previous_catalogue_ref'])
            or not isinstance(release, dict)
            or set(release) != _RELEASE_FIELDS | ({'descriptor', 'descriptor_hash'} if described else set())
            or not _matches(r'[a-z_][a-z_0-9]{0,63}', release['operation'])
            or not _matches(r'[A-Za-z0-9_.-]{1,40}', release['operator_version'])
            or not _matches(r'[A-Za-z0-9_.-]{1,64}', release['executor_version'])
            or type(release['task_tool_versions']) is not bool
            or release['sample_scope'] != 'synthetic_only'
            or release['formal_execution_authorized'] is not False
            or event['authorized_to_execute'] is not False):
        raise ValueError('invalid method capability reassessment')
    if described:
        predecessor = event['previous_announcement_binding']
        descriptor = release['descriptor']
        if (predecessor is not None and not _matches(r'[a-f0-9]{64}', predecessor)
                or not isinstance(descriptor, dict) or release['descriptor_hash'] != seal(descriptor)
                or not isinstance(descriptor.get('input_schema'), dict)
                or not isinstance(descriptor.get('semantics'), dict)
                or not isinstance(descriptor.get('limits'), dict)):
            raise ValueError('invalid capability descriptor or predecessor')
        try:
            expected = _release(descriptor, release['operation'], release['operator_version'])
            operator, = [item for item in descriptor['operators']
                         if (item['operation'], item['version']) == (release['operation'], release['operator_version'])]
            if (any(release[key] != value for key, value in expected.items())
                    or not isinstance(operator.get('input_schema'), dict)
                    or not isinstance(operator.get('output_kind'), str)
                    or 'input_count' not in operator
                    or operator['input_count'] is not None and type(operator['input_count']) is not int
                    or not isinstance(descriptor['semantics'].get(release['operation']), str)):
                raise ValueError('invalid capability descriptor contents')
        except (KeyError, TypeError) as exc:
            raise ValueError('invalid capability descriptor contents') from exc


def _release(catalogue, operation, operator_version):
    """Frozen v1 projection: never compare historical v1 receipts to the v2 schema."""
    if (catalogue.get('sample_scope') != 'synthetic_only'
            or catalogue.get('formal_execution_authorized') is not False
            or sum((item['operation'], item['version']) == (operation, operator_version)
                   for item in catalogue['operators']) != 1):
        raise ValueError('current synthetic operator release is unavailable')
    return dict(operation=operation, operator_version=operator_version, executor_version=catalogue['version'],
                task_tool_versions=catalogue.get('task_tool_versions', False),
                sample_scope='synthetic_only', formal_execution_authorized=False)


def _described_release(catalogue, operation, operator_version):
    # JSON round-trip detaches the frozen announcement from mutable live metadata.
    descriptor = json.loads(json.dumps(catalogue))
    return dict(_release(descriptor, operation, operator_version),
                descriptor=descriptor, descriptor_hash=seal(descriptor))


def _upgrade_proof(saved, predecessor, release):
    """An information upgrade cannot select another method or overturn its disposition."""
    previous = predecessor['event']
    if ((previous['release']['operation'], previous['release']['operator_version']) !=
            (release['operation'], release['operator_version'])
            or previous['release'].get('descriptor_hash') == release['descriptor_hash']):
        raise ValueError('capability description upgrade requires new information for the same release')
    summary = saved['event']['summary']
    selected = (previous['method_task_id'], previous['method_work_id'])
    adopted = [item for item in summary['items'] if item['role'] == 'method' and item['outcome'] == 'adopt'
               and (item['task_id'], item['work_id']) == selected]
    returned = [item for item in saved['event']['evidence']['items'] if item['role'] == 'method'
                and (item['task_id'], item['work_id']) == selected and item['state'] == 'returned']
    if (summary['next_step'] not in {'prepare_plan', 'stop_round'} or len(adopted) != 1 or len(returned) != 1
            or not isinstance(returned[0]['reply'].get('method_blocked'), dict)
            or returned[0]['reply'].get('validation') is not None):
        raise ValueError('capability description upgrade requires the exact still-adopted blocked method')
    return {key: previous[key] for key in
            ('method_task_id', 'method_work_id', 'previous_catalogue_ref', 'previous_catalogue_hash')}


def _previous_catalogue(db, version, saved, operation, operator_version):
    from app.api import research_team_tools

    event = saved['event']
    summary = event['summary']
    selection = summary.get('plan_selection')
    if summary['next_step'] != 'prepare_plan' or not selection:
        raise ValueError('method capability reassessment requires a selected method plan preview')
    selected = (selection['method_task_id'], selection['method_work_id'])
    adopted = [item for item in summary['items'] if item['role'] == 'method' and item['outcome'] == 'adopt'
               and (item['task_id'], item['work_id']) == selected]
    matches = [item for item in event['evidence']['items'] if item['role'] == 'method'
               and (item['task_id'], item['work_id']) == selected and item['state'] == 'returned']
    if len(adopted) != 1 or len(matches) != 1:
        raise ValueError('selected method must match the exact adopted work')
    item, = matches
    reply = item['reply']
    blocked = reply.get('method_blocked')
    if not isinstance(blocked, dict) or reply.get('validation') is not None:
        raise ValueError('selected method has no unvalidated capability gap')
    refs = set(blocked['evidence_refs']) & set(item['evidence_refs'])
    materials = item['material_scope']['materials']
    candidates = []
    for ref in sorted(refs & materials.keys()):
        if not _matches(r'tool:[a-f0-9]{64}', ref):
            continue
        value = json.loads(materials[ref])
        if value.get('operation') != 'prototype_capabilities':
            continue
        source = research_team_tools.validate_source(db, version, ref)
        if (source['value'] != materials[ref] or source['role'] != 'method'
                or source['evidence_kind'] != 'capability_diagnostic'
                or value.get('sample_scope') != 'synthetic_only'
                or value.get('formal_execution_authorized') is not False):
            raise ValueError('prior synthetic capability diagnostic differs from its exact source')
        if any((op['operation'], op['version']) == (operation, operator_version) for op in value['operators']):
            raise ValueError('operator release is already present in the reviewed method catalogue')
        candidates.append((ref, seal(value)))
    if len(candidates) != 1:
        raise ValueError('one adopted prior synthetic capability diagnostic is required')
    ref, fingerprint = candidates[0]
    return dict(method_task_id=selected[0], method_work_id=selected[1],
                previous_catalogue_ref=ref, previous_catalogue_hash=fingerprint)


def require_record(db, version, row):
    event = row['event']
    history = dispatch._history(db, version)
    project = history[0]['event']['project']
    validate_event(event, project, version)
    positions = [index for index, actual in enumerate(history) if actual['binding'] == row['binding']]
    if len(positions) != 1 or history[positions[0]] != row:
        raise ValueError('method capability reassessment requires its exact dispatch record')
    saved = summaries.require_owner_summary(db, version, event['previous_summary_receipt'])
    head = saved['event']['evidence']['round_head']
    if head not in {entry['binding'] for entry in history[:positions[0]]}:
        raise ValueError('method capability reassessment must follow its prior summary evidence')
    predecessor = event.get('previous_announcement_binding')
    if predecessor is not None:
        earlier = [entry for entry in history[:positions[0]] if entry['binding'] == predecessor
                   and entry['event']['op'] == OP]
        if len(earlier) != 1:
            raise ValueError('capability description predecessor must be an exact earlier announcement')
        prior, = earlier
        require_record(db, version, prior)
        if any(entry['event']['op'] == OP and entry['event'].get('previous_announcement_binding') == predecessor
               for entry in history[:positions[0]]):
            raise ValueError('capability description predecessor already has an upgrade')
        if any(event[key] != prior['event'][key] for key in ('project', 'review_version', 'job_id', 'chain_id')):
            raise ValueError('capability description upgrade changed its original research job')
        required = _upgrade_proof(saved, prior, event['release'])
    else:
        required = _previous_catalogue(db, version, saved, event['release']['operation'],
                                      event['release']['operator_version'])
    if any(event[key] != value for key, value in required.items()):
        raise ValueError('method capability reassessment changed the selected method or catalogue')
    safe = dict(binding=row['binding'], previous_summary_receipt=event['previous_summary_receipt'],
                method_task_id=event['method_task_id'], method_work_id=event['method_work_id'],
                previous_catalogue_ref=event['previous_catalogue_ref'], release=event['release'])
    if event['protocol'] == DESCRIBED_PROTOCOL:
        safe.update(protocol=DESCRIBED_PROTOCOL, previous_announcement_binding=predecessor)
    return safe


def require_authority(db, root, project, version, row, *, current=False):
    from app.api import research_team_worker as worker

    safe = require_record(db, version, row)
    event = row['event']
    jobs = worker._rows(root, 'project_id=? AND review_version=? AND job_id=?',
                        (project, version, event['job_id']))
    if (event['project'] != project or len(jobs) != 1 or jobs[0]['chain_id'] != event['chain_id']
            or jobs[0]['round_number'] != 1):
        raise ValueError('capability reassessment is outside its original research job')
    with dialogue.connection(root) as metadata:
        team_model_authorization._scope(metadata, event['chain_id'], project, current=current)
    if current:
        release = safe['release']
        # Current authority checks the protocol's own exact projection; replay above
        # validates frozen evidence without comparing it to a later live catalogue.
        build = _described_release if event['protocol'] == DESCRIBED_PROTOCOL else _release
        if release != build(prototype.capabilities(), release['operation'], release['operator_version']):
            raise ValueError('capability reassessment release changed before send')
    return safe


def summary_records(db, version, rows):
    return [require_record(db, version, row) for row in rows if row['event']['op'] == OP]


def pending(db, version):
    saved = summaries._saved(db, version)
    if saved is None:
        return []
    rows = [row for row in dispatch._history(db, version) if row['event']['op'] == OP]
    superseded = {row['event'].get('previous_announcement_binding') for row in rows}
    return [require_record(db, version, row) for row in rows
            if row['event']['previous_summary_receipt'] == saved['binding'] and row['binding'] not in superseded]


def request(root, project, *, expected_version, expected_summary, operation, operator_version, upgrade_from=None):
    """Record new technical evidence without selecting a next task or granting execution."""
    from app.api import research_team_actions as actions, research_team_round as review, research_team_worker as worker

    _, _, version, path = review.context(root, project)
    if version != expected_version or not path.is_file():
        raise ValueError('current original review required for capability reassessment')
    if upgrade_from is not None and not _matches(r'[a-f0-9]{64}', upgrade_from):
        raise ValueError('exact prior capability announcement binding required')

    def existing(db):
        matches = [row for row in dispatch._history(db, version) if row['event']['op'] == OP
                   and row['event']['previous_summary_receipt'] == expected_summary]
        if upgrade_from is not None:
            matches = [row for row in matches if row['event'].get('previous_announcement_binding') == upgrade_from]
        else:
            superseded = {row['event'].get('previous_announcement_binding') for row in matches}
            matches = [row for row in matches if row['binding'] not in superseded]
        if not matches:
            return None
        if len(matches) != 1:
            raise ValueError('duplicate method capability reassessment')
        row, = matches
        release = row['event']['release']
        if (release['operation'], release['operator_version']) != (operation, operator_version):
            raise ValueError('the prior summary already has a different pending capability reassessment')
        require_authority(db, root, project, version, row)
        return dict(binding=row['binding'], state='recorded', authorized_to_execute=False)

    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        prior = existing(db)
        if prior is not None:
            return prior
    with actions._current(root, project, version, expected_summary) as (db, _):
        prior = existing(db)
        if prior is not None:
            return prior
        jobs = [job for job in worker.jobs(root, project) if job.review_version == version]
        if len(jobs) != 1:
            raise ValueError('capability reassessment requires one original research job')
        job, = jobs
        decision = job.decision or {}
        preview = (job.stage == 'plan' and decision.get('action') == 'plan_review_needed'
                   and (job.plan or {}).get('kind') == 'role_design_preview')
        stopped = upgrade_from is not None and decision.get('action') == 'round_stopped'
        if ((job.state, job.round_number) != ('completed', 1)
                or decision.get('summary_receipt') != expected_summary
                or not (preview or stopped)):
            raise ValueError('capability reassessment requires the completed original method design preview')
        with dialogue.connection(root) as metadata:
            chain, _ = team_model_authorization._scope(metadata, job.chain_id, project, current=True)
            if chain['owner'] != getpass.getuser():
                raise PermissionError('original research owner required')
        release = _described_release(prototype.capabilities(), operation, operator_version)
        saved = summaries.require_owner_summary(db, version, expected_summary)
        history = dispatch._history(db, version)
        if upgrade_from is None:
            proof = _previous_catalogue(db, version, saved, operation, operator_version)
        else:
            predecessors = [row for row in history if row['binding'] == upgrade_from and row['event']['op'] == OP]
            if len(predecessors) != 1:
                raise ValueError('exact prior capability announcement required')
            prior, = predecessors
            require_authority(db, root, project, version, prior)
            if any(row['event']['op'] == OP and row['event'].get('previous_announcement_binding') == upgrade_from
                   for row in history):
                raise ValueError('capability description predecessor already has an upgrade')
            if any(row['event']['op'] == OP and row['event']['previous_summary_receipt'] == expected_summary
                   and row['binding'] != upgrade_from for row in history):
                raise ValueError('the prior summary already has a different pending capability reassessment')
            proof = _upgrade_proof(saved, prior, release)
        event = dict(op=OP, protocol=DESCRIBED_PROTOCOL, project=project, review_version=version,
                     previous_summary_receipt=expected_summary, job_id=job.job_id, chain_id=job.chain_id,
                     release=release, authorized_to_execute=False,
                     previous_announcement_binding=upgrade_from, **proof)
        validate_event(event, project, version)
        dispatch._append(db, version, dispatch._history(db, version), event)
        row = dispatch._history(db, version)[-1]
        require_authority(db, root, project, version, row, current=True)
        return dict(binding=row['binding'], state='recorded', authorized_to_execute=False)
