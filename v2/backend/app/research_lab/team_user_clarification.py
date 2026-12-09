"""Trusted local answers to exact original role or owner questions."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import getpass
import json
import re
import sqlite3
from typing import Annotated, Literal

from pydantic import StringConstraints

from . import project_closure, specialist_rounds, team_dispatch, team_dispatch_summary, team_disposition
from .planning import Contract, canonical, seal


_SUBJECT = "team_user_clarification_v1"
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=2000)]


class ClarificationScope(Contract):
    project: Text
    job_id: Digest
    chain_id: Text
    review_version: Digest
    previous_summary_receipt: Digest
    task_id: Digest
    work_id: Digest
    question: Text


class OwnerRequestScope(Contract):
    project: Text
    job_id: Digest
    chain_id: Text
    review_version: Digest
    previous_summary_receipt: Digest
    owner_work_id: Digest
    owner_step_binding: Digest
    request_id: Digest
    question: Text
    request_kind: Literal['intent','material','permission']
    request_scope: Text | None


class OwnerAnswer(Contract):
    kind: Literal["user_research_clarification"]
    source_kind: Literal["authenticated_owner_answer", "manual_developer_transcription", "case_delegate_answer"]
    source_message_id: Text
    owner: Text
    scope: ClarificationScope | OwnerRequestScope
    answer: Text
    confirmed_projection: Literal["same_review_research_intent"]
    authorized_to_execute: Literal[False]


def _subject(project, version):
    return [_SUBJECT, project, version]


def _safe_text(value):
    if (not value.strip() or value != value.strip() or value.startswith(("[", "{"))
            or re.search(r"[\x00-\x1f\x7f]|(?:[a-z]:[\\/]|\\\\|(?:https?|file)://)|(?:^|\s)/[^ ]+/", value, re.I)):
        raise ValueError("clarification requires reviewed plain intent text")
    return value


def _scope(db, project, version, job_id, chain_id, summary_receipt, task_id=None,*,request_id=None):
    rows = team_dispatch._history(db, version)
    if (not rows or rows[0]["event"]["project"] != project
            or job_id != seal([project, version, chain_id, 1])):
        raise ValueError("clarification differs from the original review job")
    saved = team_dispatch_summary.require_owner_summary(db, version, summary_receipt)["event"]
    if saved["summary"]["next_step"] not in ("ask_user", "prepare_plan"):
        raise ValueError("summary is not seeking research intent or proposing a review")
    if request_id is not None:
        raw=saved['summary'].get('user_request')
        if raw is None or saved['summary']['next_step']!='ask_user':
            raise ValueError('the actual owner summary contains no explicit user request')
        request=team_dispatch_summary.UserRequest.model_validate(raw)
        actual_id=seal(['owner_user_request',project,version,summary_receipt,
            saved['owner_work_id'],saved['owner_step_binding'],request.model_dump()])
        if request_id!=actual_id:
            raise ValueError('owner request identity differs from its actual applied summary and payload')
        return OwnerRequestScope(project=project,job_id=job_id,chain_id=chain_id,review_version=version,
            previous_summary_receipt=summary_receipt,owner_work_id=saved['owner_work_id'],
            owner_step_binding=saved['owner_step_binding'],request_id=actual_id,
            question=_safe_text(request.question),request_kind=request.kind,request_scope=request.scope)
    item = next((item for item in saved["evidence"]["items"] if item["task_id"] == task_id), None)
    choice = next((item for item in saved["summary"]["items"] if item["task_id"] == task_id), None)
    if (item is None or choice is None or choice["outcome"] != "adopt"
            or item["role"] != "clarification" or item["state"] != "returned"
            or choice["work_id"] != item["work_id"] or not item["reply"].get("ambiguity")):
        raise ValueError("a genuinely adopted clarification question is required")
    return ClarificationScope(project=project, job_id=job_id, chain_id=chain_id, review_version=version,
        previous_summary_receipt=summary_receipt, task_id=task_id, work_id=item["work_id"],
        question=_safe_text(item["reply"]["ambiguity"]["question"]))


def _job(root, project, version, job_id):
    from app.api import research_team_worker

    jobs = research_team_worker._rows(root, "project_id=? AND review_version=? AND job_id=?", (project, version, job_id))
    if len(jobs) != 1 or jobs[0]["round_number"] != 1:
        raise ValueError("clarification requires the original persisted team job")
    return jobs[0]


def scope(root, project, version, job_id, summary_receipt, task_id=None,*,request_id=None):
    """Read the exact scope to put in an authenticated answer or reviewed transcript."""
    from app.api import research_team_round

    _, _, current, path = research_team_round.context(root, project)
    if version != current or not path.is_file() or project_closure.status(root, project)["closed"]:
        raise ValueError("clarification review no longer current")
    job = _job(root, project, version, job_id)
    with specialist_rounds.read_snapshot(path) as db:
        return _scope(db, project, version, job_id, job["chain_id"], summary_receipt, task_id,request_id=request_id).model_dump()


def _actual_scope(db,project,version,job_id,chain_id,stored):
    if isinstance(stored,OwnerRequestScope):
        return _scope(db,project,version,job_id,chain_id,stored.previous_summary_receipt,request_id=stored.request_id)
    return _scope(db,project,version,job_id,chain_id,stored.previous_summary_receipt,stored.task_id)


def _question_identity(scope):
    if isinstance(scope,OwnerRequestScope):
        return ('owner_request',scope.request_kind,scope.question,scope.request_scope)
    return ('role',scope.task_id,scope.work_id,scope.question)


def _parse_source(document, digest):
    if not isinstance(document, str) or sha256(document.encode("utf-8")).hexdigest() != digest:
        raise ValueError("clarification source artifact changed")
    source = OwnerAnswer.model_validate_json(document)
    _safe_text(source.answer)
    if (isinstance(source.scope,OwnerRequestScope) and source.scope.request_kind!='intent'
            and source.source_kind!='authenticated_owner_answer'):
        raise ValueError('delegated case answers cannot decide material or permission requests')
    return source


def _record_confirmed(root, project, version, *, evidence_bytes, evidence_sha256, attach=False):
    """Internal writer. The caller authenticates the source and reviews its exact projection."""
    from app.api import research_team_round

    document = evidence_bytes.decode("utf-8")
    source = _parse_source(document, evidence_sha256)
    argument = source.scope
    if (argument.project, argument.review_version, source.owner) != (project, version, getpass.getuser()):
        raise PermissionError("clarification requires the current project owner's exact scope")
    _, _, current, path = research_team_round.context(root, project)
    if current != version or not path.is_file():
        raise ValueError("clarification review no longer current")
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db, team_dispatch._write(db):
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if research_team_round.context(root, project)[2] != version:
                raise ValueError("clarification review no longer current")
            job = _job(root, project, version, argument.job_id)
            actual = _actual_scope(db,project,version,argument.job_id,job['chain_id'],argument)
            if argument != actual:
                raise ValueError("confirmed clarification scope differs from the actual adopted question")
            rows = specialist_rounds.history(db, _subject(project, version))
            for row in rows:
                prior = _parse_source(row["event"]["evidence_document"], row["event"]["evidence_sha256"])
                if prior.source_message_id == source.source_message_id and prior != source:
                    raise ValueError("conflicting clarification for the exact source message")
                if prior.scope == source.scope:
                    if prior.answer == source.answer:
                        if attach:
                            attached = any(event['event'] == dict(op='user_clarification', clarification_binding=row['binding'])
                                           for event in team_dispatch._history(db, version))
                            if not attached and not _eligible_job(job):
                                raise ValueError('current job is not awaiting a team clarification')
                            team_dispatch.record_user_clarification(db, version, row['binding'])
                        return row["binding"]
                    raise ValueError("conflicting answer for this adopted clarification")
                if attach and _question_identity(prior.scope)==_question_identity(argument):
                    raise ValueError('this exact role question has already received an answer')
            selected = team_dispatch_summary._saved(db, version)
            decision = json.loads(job["decision"] or "null") or {}
            if (job["state"] != "completed" or selected is None
                    or selected["binding"] != actual.previous_summary_receipt
                    or decision.get("summary_receipt") != actual.previous_summary_receipt):
                raise ValueError("clarification requires the previous summary of the original completed job")
            if attach and not _eligible_job(job):
                raise ValueError('current job is not awaiting a team clarification')
            event = dict(op="confirm_owner_answer", evidence_document=document, evidence_sha256=evidence_sha256)
            binding = team_disposition._append(db, _subject(project, version), rows, event)
            if attach:
                team_dispatch.record_user_clarification(db, version, binding)
            return binding


def _eligible_job(job):
    decision = json.loads(job['decision'] or 'null') or {}
    plan = json.loads(job['plan'] or 'null') or {}
    return (job['state'] == 'completed' and job['stage'] == 'plan'
            and (decision.get('action') == 'ask_user' or decision.get('action') == 'plan_review_needed'
                 and plan.get('kind') == 'role_design_preview'))


def options(db, root, project, version, saved):
    """Eligible exact questions from a completed job, with pending responses hidden."""
    from app.api import research_team_worker

    jobs = research_team_worker._rows(root, 'project_id=? AND review_version=?', (project, version))
    if len(jobs) != 1 or not _eligible_job(jobs[0]):
        return []
    job = jobs[0]
    if json.loads(job['decision']).get('summary_receipt') != saved['binding']:
        return []
    answered = [require_evidence(db, project, version, binding)['scope']
                for binding in bindings(db, project, version)]
    result = []
    for item in saved['event']['summary']['items']:
        if item['role'] != 'clarification' or item['outcome'] != 'adopt':
            continue
        try:
            current = _scope(db, project, version, job['job_id'], job['chain_id'], saved['binding'], item['task_id'])
        except ValueError:
            continue
        if any('task_id' in old and (old['task_id'], old['work_id'], old['question']) == (current.task_id, current.work_id, current.question)
               for old in answered):
            continue
        result.append(dict(task_id=current.task_id, question=current.question))
    return result


def owner_request_options(db,root,project,version,saved):
    """Actual owner-authored questions and durable answers, without fake role tasks."""
    if saved is None:return []
    from app.api import research_team_worker
    jobs=research_team_worker._rows(root,'project_id=? AND review_version=?',(project,version))
    if len(jobs)!=1:return []
    job=jobs[0]
    answers=[(binding,require_evidence(db,project,version,binding)) for binding in bindings(db,project,version)]
    result=[]
    for record in specialist_rounds.history(db,team_dispatch_summary._subject(version)):
        raw=(record['event'].get('summary') or {}).get('user_request')
        if raw is None:continue
        actual=team_dispatch_summary.require_owner_summary(db,version,record['binding'])['event']
        request=team_dispatch_summary.UserRequest.model_validate(raw).model_dump()
        request_id=seal(['owner_user_request',project,version,record['binding'],
            actual['owner_work_id'],actual['owner_step_binding'],request])
        matched=[(binding,proof) for binding,proof in answers if proof['scope'].get('request_id')==request_id]
        if len(matched)>1:raise ValueError('owner request has conflicting durable answers')
        if not matched and (record['binding']!=saved['binding'] or not _eligible_job(job)
                or (json.loads(job['decision'] or 'null') or {}).get('summary_receipt')!=record['binding']):
            continue
        result.append(dict(request_id=request_id,owner_work_id=actual['owner_work_id'],
            owner_step_binding=actual['owner_step_binding'],**request,state='answered' if matched else 'pending',
            answer=json.loads(matched[0][1]['projection']['value'])['answer'] if matched else None,
            answer_receipt=matched[0][0] if matched else None))
    return result


def accept_request_answer(root,project,version,summary_receipt,request_id,answer,*,actor='user'):
    from app.api import research_team_worker
    if actor not in ('user','case_delegate'):raise ValueError('unknown local answer actor')
    jobs=research_team_worker._rows(root,'project_id=? AND review_version=?',(project,version))
    if len(jobs)!=1:raise ValueError('owner request requires its original persisted job')
    exact=scope(root,project,version,jobs[0]['job_id'],summary_receipt,request_id=request_id)
    if actor=='case_delegate' and exact['request_kind']!='intent':
        raise ValueError('case delegation is limited to research intent')
    answer=_safe_text(answer)
    document=OwnerAnswer(kind='user_research_clarification',
        source_kind='authenticated_owner_answer' if actor=='user' else 'case_delegate_answer',
        source_message_id=seal([exact,answer]),owner=getpass.getuser(),scope=exact,answer=answer,
        confirmed_projection='same_review_research_intent',authorized_to_execute=False)
    encoded=canonical(document.model_dump()).encode('utf8')
    return _record_confirmed(root,project,version,evidence_bytes=encoded,
        evidence_sha256=sha256(encoded).hexdigest(),attach=True)


def accept_owner_answer(root, project, version, summary_receipt, task_id, answer):
    """A local authenticated user's explicitly reviewed intent, with atomic journal intake."""
    from app.api import research_team_worker

    jobs = research_team_worker._rows(root, 'project_id=? AND review_version=?', (project, version))
    if len(jobs) != 1:
        raise ValueError('clarification requires its original persisted job')
    exact = scope(root, project, version, jobs[0]['job_id'], summary_receipt, task_id)
    answer = _safe_text(answer)
    document = OwnerAnswer(kind='user_research_clarification', source_kind='authenticated_owner_answer',
        source_message_id=seal([exact, answer]), owner=getpass.getuser(), scope=exact, answer=answer,
        confirmed_projection='same_review_research_intent', authorized_to_execute=False)
    encoded = canonical(document.model_dump()).encode('utf-8')
    return _record_confirmed(root, project, version, evidence_bytes=encoded,
                             evidence_sha256=sha256(encoded).hexdigest(), attach=True)


def bindings(db, project, version):
    """List saved clarification identities in durable order."""
    return [row["binding"] for row in specialist_rounds.history(db, _subject(project, version))]


def require_evidence(db, project, version, binding):
    """Prove the exact original source and its scope with the caller's snapshot."""
    memo = getattr(db, 'proofs', None) if db.in_transaction else None
    key = (_SUBJECT, project, version, binding)
    if memo is not None and key in memo:
        return deepcopy(memo[key])
    rows = specialist_rounds.history(db, _subject(project, version))
    row = next((row for row in rows if row["binding"] == binding), None)
    if row is None or set(row["event"]) != {"op", "evidence_document", "evidence_sha256"}:
        raise ValueError("exact confirmed owner clarification required")
    event = row["event"]
    if event["op"] != "confirm_owner_answer":
        raise ValueError("exact confirmed owner clarification required")
    source = _parse_source(event["evidence_document"], event["evidence_sha256"])
    stored = source.scope
    actual = _actual_scope(db,project,version,stored.job_id,stored.chain_id,stored)
    if stored != actual:
        raise ValueError("recorded clarification differs from its original summary")
    value=dict(kind='user_research_clarification',question=actual.question,answer=source.answer)
    if isinstance(actual,OwnerRequestScope):
        value.update(request_kind=actual.request_kind,request_scope=actual.request_scope,
            answer_source=source.source_kind,authorized_to_execute=False)
    projection = dict(ref="user_clarification:" + binding, source_version=binding,value=canonical(value))
    proved = dict(binding=binding, scope=actual.model_dump(), projection=projection)
    if memo is not None:
        memo[key] = deepcopy(proved)
    return proved


def require_projection(db, project, version, binding):
    """Return only the bounded research intent for model projection."""
    return require_evidence(db, project, version, binding)["projection"]


def evidence(db, project, version, binding):
    """Safe summary evidence, tied to its saved predecessor."""
    original = require_evidence(db, project, version, binding)
    return dict(binding=binding, summary_receipt=original['scope']['previous_summary_receipt'],
                **json.loads(original['projection']['value']))
