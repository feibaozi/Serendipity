"""Append-only plan evidence gates; never recompute a frozen disposition."""
from contextlib import closing
from hashlib import sha256
import getpass
import sqlite3
from typing import Literal

from . import specialist_rounds, team_dispatch_summary, team_disposition, team_supplement
from .planning import seal


class PermissionScope(team_supplement.PermissionScope):
    gate_binding: team_supplement.Digest


class PermissionDocument(team_supplement.PermissionDocument):
    protocol: Literal['team_plan_material_supplement_v1']
    scope: PermissionScope


def gate_subject(project, version, request_id):
    return ['team_plan_material_gate', project, version, request_id]


def pending_subject(scope):
    return ['team_plan_material_resume', scope['gate_binding'], scope['branch']]


def require_gate(db, project, version, binding, previous_summary):
    from .team_plan_material_requests import preview
    from . import team_dispatch
    seed = team_dispatch._history(db, version)
    if not seed or seed[0]['event']['project'] != project:
        raise ValueError('plan material gate belongs to another project')
    saved = team_dispatch_summary.require_owner_summary(db, version, previous_summary)
    requests = preview(project, version, dict(saved['event'], receipt=saved['binding']))
    for request in requests:
        rows = specialist_rounds.history(db, gate_subject(project, version, request['request_id']))
        if rows and rows[0]['binding'] == binding:
            expected = dict(op='plan_material_gate', request=request, authorized_to_execute=False)
            if len(rows) != 1 or rows[0]['event'] != expected:
                raise ValueError('plan material gate differs from its actual summary evidence')
            return request
    raise ValueError('exact historical plan material gate required')


def require_document(db, project, version, raw):
    if (raw.get('confirm_synthetic_projection') is not True
            or raw.get('confirm_official_model') is not True
            or raw.get('authorized_to_execute') is not False):
        raise ValueError('exact plan supplement permission booleans required')
    document = PermissionDocument.model_validate(raw)
    scope = document.scope
    if ((scope.project, scope.review_version) != (project, version)
            or scope.job_id != seal([project, version, scope.chain_id, scope.round_number])
            or sha256(document.value.encode('utf-8')).hexdigest() != document.value_sha256):
        raise ValueError('plan supplement scope or content changed')
    team_supplement._reviewed_value(document.value)
    request = require_gate(db, project, version, scope.gate_binding, scope.previous_summary)
    decisions = specialist_rounds.history(db, ['team_disposition', project, version, scope.previous_summary])
    if not decisions or decisions[0]['binding'] != scope.decision:
        raise ValueError('plan supplement requires the original frozen disposition')
    if (request['branch'], request['prior_work'], request['ref'], request['recheck'], request['question']) != (
            scope.branch, scope.prior_work, scope.ref, scope.recheck, decisions[0]['event']['question']):
        raise ValueError('plan supplement differs from its actual material request')
    rows = specialist_rounds.history(db, pending_subject(scope.model_dump()))
    expected = dict(branch=scope.branch, project=project, version=version, decision=scope.decision,
        prior_work=scope.prior_work, ref=scope.ref, value=document.value,
        content_hash=team_disposition._content(document.value), recheck=scope.recheck,
        gate_binding=scope.gate_binding, authorized_to_execute=False)
    if not rows or rows[0]['binding'] != scope.resume or rows[0]['event'] != expected:
        raise ValueError('plan supplement has no exact original pending content')
    return document


def submit(root, project, *, expected_version, expected_summary, expected_decision,
           branch, ref, value, request_id, confirm_synthetic_projection, confirm_official_model):
    from app.api import research_team_actions as actions, research_team_worker as worker
    from .team_plan_material_requests import preview
    if confirm_synthetic_projection is not True or confirm_official_model is not True:
        raise ValueError('synthetic projection and official use must both be confirmed')
    value = team_supplement._reviewed_value(value)
    if not value.strip() or len(value) > 12000:
        raise ValueError('bounded nonempty synthetic supplement required')
    # Exact retries remain readable after the worker has consumed the pending.
    from app.api import research_team_round as review
    from . import dialogue, project_closure
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed']:
        raise ValueError('project is closed')
    _, _, current, path = review.context(root, project)
    if current != expected_version or not path.is_file():
        raise ValueError('current original review required')
    owner = getpass.getuser()
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        for binding in team_supplement.permissions(db, project, expected_version):
            row = team_supplement.require_permission(db, project, expected_version, binding)
            raw = row['event']['document']
            if raw['protocol'] != 'team_plan_material_supplement_v1':
                continue
            scope = raw['scope']
            request = require_gate(db, project, expected_version, scope['gate_binding'], scope['previous_summary'])
            if request['request_id'] == request_id:
                if (scope['previous_summary'], scope['decision'], scope['branch'], scope['ref'],
                    raw['value'], raw['reviewed_by']) != (
                    expected_summary, expected_decision, branch, ref, value, owner):
                    raise ValueError('conflicting plan supplement permission')
                return dict(binding=binding, resume=scope['resume'], authorized_to_execute=False)
    with actions._current(root, project, expected_version, expected_summary) as (db, saved):
        jobs = [j for j in worker.jobs(root, project) if j.review_version == expected_version]
        if len(jobs) != 1:
            raise ValueError('one original research job required')
        job, = jobs
        if (job.state != 'completed' or (job.decision or {}).get('binding') != expected_decision
                or job.decision.get('action') != 'wait_material'):
            raise ValueError('exact completed material-wait disposition required')
        requests = [r for r in preview(project, expected_version, saved) if r['request_id'] == request_id
                    and r['branch'] == branch and r['ref'] == ref]
        if len(requests) != 1:
            raise ValueError('exact current plan material request required')
        request, = requests
        for binding in team_supplement.permissions(db, project, expected_version):
            raw = team_supplement.require_permission(db, project, expected_version, binding)['event']['document']
            scope = raw['scope']
            if (raw['protocol'] == 'team_plan_material_supplement_v1'
                    and (scope['previous_summary'], scope['decision'], scope['branch'], scope['ref'],
                         raw['value'], raw['reviewed_by']) == (
                         expected_summary, expected_decision, branch, ref, value, owner)):
                gate = require_gate(db, project, expected_version, scope['gate_binding'], expected_summary)
                if gate['request_id'] == request_id:
                    return dict(binding=binding, resume=scope['resume'], authorized_to_execute=False)
        team_supplement.require_unclaimed_branch(db, project, expected_version, expected_summary, branch)
        if team_disposition._content(saved['evidence']['materials'][ref]) == team_disposition._content(value):
            raise ValueError('supplement does not change the requested material')
        subject = gate_subject(project, expected_version, request_id)
        gates = specialist_rounds.history(db, subject)
        gate_binding = gates[0]['binding'] if gates else team_disposition._append(db, subject, gates,
            dict(op='plan_material_gate', request=request, authorized_to_execute=False))
        require_gate(db, project, expected_version, gate_binding, expected_summary)
        identity = dict(gate_binding=gate_binding, branch=branch)
        subject = pending_subject(identity)
        rows = specialist_rounds.history(db, subject)
        pending = dict(branch=branch, project=project, version=expected_version, decision=expected_decision,
            prior_work=request['prior_work'], ref=ref, value=value, content_hash=team_disposition._content(value),
            recheck=request['recheck'], gate_binding=gate_binding, authorized_to_execute=False)
        if rows and (len(rows) != 1 or rows[0]['event'] != pending):
            raise ValueError('conflicting or consumed plan material pending')
        resume = rows[0]['binding'] if rows else team_disposition._append(db, subject, rows, pending)
        scope = PermissionScope(project=project, review_version=expected_version, chain_id=job.chain_id,
            job_id=job.job_id, round_number=job.round_number, previous_summary=expected_summary,
            decision=expected_decision, branch=branch, prior_work=request['prior_work'], ref=ref,
            recheck=request['recheck'], resume=resume, gate_binding=gate_binding)
        document = PermissionDocument(protocol='team_plan_material_supplement_v1', scope=scope, value=value,
            value_sha256=sha256(value.encode('utf-8')).hexdigest(), reviewed_by=owner,
            confirm_synthetic_projection=True, confirm_official_model=True, destination='deepseek_official',
            purpose='same_question_supplement_recheck', authorized_to_execute=False)
        subject = team_supplement._subject(project, expected_version)
        rows = specialist_rounds.history(db, subject)
        for row in rows:
            if row['event']['document'] == document.model_dump():
                return dict(binding=row['binding'], resume=resume, authorized_to_execute=False)
        binding = team_disposition._append(db, subject, rows,
            dict(op='permit_synthetic_supplement', document=document.model_dump()))
        team_supplement.require_permission(db, project, expected_version, binding)
        return dict(binding=binding, resume=resume, authorized_to_execute=False)
