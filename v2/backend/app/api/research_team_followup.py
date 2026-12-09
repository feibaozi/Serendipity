"""Local-only handoff. A returned branch exposes work['lead'] with its own ticket.

Inbox must obtain local lead consent before authorize_local(lead ticket). Advance
or poll once per stage. Only lead['receipt'] is a lead disposition, never a plan.
No reviewer is installed here; callers supply the trusted local implementation.
"""
from typing import Literal

from pydantic import Field, model_validator

from app.research_lab import specialist_rounds, team_disposition
from app.research_lab.planning import Contract, seal
from . import research_team_actions as actions
from . import research_team_successor as successor


class Review(Contract):
    outcome: Literal['maintain', 'revise', 'unresolved']
    reason: str = Field(min_length=1, max_length=1600)
    ref: str


class LeadReview(Contract):
    specialist_receipt: str
    outcome: Literal['adopt', 'maintain', 'unresolved']
    reason: str = Field(min_length=1, max_length=1600)
    next_step: Literal['ask_user', 'wait_material', 'stop_round', 'recommend_plan_review', 'targeted_review']
    target: successor.Target | None = None

    @model_validator(mode='after')
    def target_required(self):
        if (self.next_step == 'targeted_review') != bool(self.target):
            raise ValueError('one scoped check required only for targeted review')
        return self


def _lead(db, saved, work):
    p = work['packet']
    branches = {i['task_id']: dict(i) for i in saved['evidence']['items']}
    branches[p['branch']]['followup'] = dict(ticket=work['ticket'], receipt=work['receipt'],
            reply=work['reply'], ref=p['ref'], value=p['value'], recheck=p['recheck'])
    packet = dict(project=p['project'], version=p['version'], decision=p['decision'], summary=p['summary'],
                  resume=p['resume'], branch='lead', role='lead', affected_branch=p['branch'],
                  affected_role=p['role'], question=p['question'],
                  minimum_delivery=saved['evidence']['first_reply']['minimum_delivery'],
                  prior_summary=saved['summary'], branches=branches, specialist_receipt=work['receipt'],
                  external_allowed=False, authorized_to_execute=False)
    ticket = seal(['local_team_followup_lead', packet])
    rows = specialist_rounds.history(db, ['team_followup', ticket])
    last = rows[-1] if rows else None
    state = last['event']['op'] if last else 'awaiting_authorization'
    extra = ({'successor': successor.status(db, last['binding'])} if state == 'returned'
             and last['event']['reply']['next_step'] == 'targeted_review' else {})
    return dict(ticket=ticket, packet=packet, state=state, **extra,
                receipt=last['binding'] if state == 'returned' else None,
                reply=last['event']['reply'] if state == 'returned' else None)


def _work(db, saved, project, version, decision):
    decisions = specialist_rounds.history(db, ['team_disposition', project, version, saved['receipt']])
    if not decisions or decisions[0]['binding'] != decision:
        raise ValueError('current disposition required')
    items = {i['task_id']: i for i in saved['evidence']['items']}
    for branch, gates in decisions[0]['event']['gates'].items():
        resumes = specialist_rounds.history(db, ['team_branch_resume', decision, branch])
        if not resumes:
            continue
        resume, source = resumes[0]['binding'], resumes[0]['event']
        item = items[branch]
        if (source['project'] != project or source['version'] != version or source['branch'] != branch
                or source['decision'] != decision or source['ref'] not in gates
                or source['recheck'] != gates[source['ref']] or not item['work_id']
                or source['prior_work'] != item['work_id']):
            raise ValueError('supplement outside original work scope')
        packet = dict(project=project, version=version, summary=saved['receipt'], decision=decision,
                      branch=branch, task_id=branch, role=item['role'], resume=resume,
                      prior_work=item['work_id'], prior_reply=item['reply'],
                      assignment=item['assignment'], question=saved['evidence']['question'],
                      ref=source['ref'], value=source['value'], recheck=source['recheck'],
                      external_allowed=False, authorized_to_execute=False)
        ticket = seal(['local_team_followup', packet])
        rows = specialist_rounds.history(db, ['team_followup', ticket])
        state = rows[-1]['event']['op'] if rows else 'awaiting_authorization'
        # A claim with an untouched resume cannot have reached the reviewer.
        if state == 'claimed' and len(resumes) == 1:
            state = 'ready'
        if len(resumes) > 1 and state in ('ready', 'awaiting_authorization'):
            state = 'consumed_elsewhere'
        work = dict(ticket=ticket, state=state, packet=packet,
                   receipt=rows[-1]['binding'] if state == 'returned' else None,
                   reply=rows[-1]['event']['reply'] if state == 'returned' else None)
        work['lead'] = _lead(db, saved, work) if state == 'returned' else None
        yield work


def _stages(work):
    yield work
    if work['lead']:
        yield work['lead']


def next_work(root, project, *, expected_version, expected_summary, expected_decision):
    """Read the durable tasks for this disposition, including outstanding claims."""
    with actions._current(root, project, expected_version, expected_summary) as (db, saved):
        return list(_work(db, saved, project, expected_version, expected_decision))


def _transition(root, project, expected_version, expected_summary, expected_decision, ticket, old, new, **fields):
    with actions._current(root, project, expected_version, expected_summary) as (db, saved):
        work = next((stage for w in _work(db, saved, project, expected_version, expected_decision)
                     for stage in _stages(w) if stage['ticket'] == ticket), None)
        if work is None:
            raise ValueError('unbound follow-up ticket')
        if work['state'] != old:
            return work, False
        subject = ['team_followup', ticket]
        rows = specialist_rounds.history(db, subject)
        if new == 'prepared' and work['packet']['branch'] != 'lead':
            packet = work['packet']
            taken = team_disposition.branch_resume(db, project, expected_version, saved,
                        expected_decision=expected_decision, branch=packet['branch'], expected_resume=packet['resume'])
            if taken['state'] != 'review':
                raise ValueError('follow-up resume not available')
        binding = team_disposition._append(db, subject, rows, dict(op=new, **fields))
        work.update(state=new)
        if new == 'returned':
            work.update(receipt=binding, reply=fields['reply'])
            if work['packet']['branch'] == 'lead' and fields['reply']['next_step'] == 'targeted_review':
                work['successor'] = successor.register(db, work, binding, fields['reply']['target'])
            if work['packet']['branch'] != 'lead':
                work['lead'] = _lead(db, saved, work)
        return work, True


def authorize_local(root, project, *, ticket, expected_version, expected_summary, expected_decision):
    """Trusted approval for this exact local task only; no prior release is consulted."""
    work, _ = _transition(root, project, expected_version, expected_summary, expected_decision,
                          ticket, 'awaiting_authorization', 'ready')
    return work


def advance(root, project, *, ticket, expected_version, expected_summary, expected_decision, local_review):
    """Consume one approved task using a trusted offline reviewer. Never replay a claim."""
    scope = dict(expected_version=expected_version, expected_summary=expected_summary,
                 expected_decision=expected_decision)
    if not callable(local_review):
        raise ValueError('local reviewer required')
    work, _ = _transition(root, project, **scope, ticket=ticket, old='ready', new='prepared')
    if work['state'] != 'prepared':
        return work
    work, claimed = _transition(root, project, **scope, ticket=ticket, old='prepared', new='claimed')
    if not claimed:
        return work
    packet = work['packet']
    role = packet['role']
    if role == 'lead':
        receipt = packet['specialist_receipt']
        reply = LeadReview.model_validate(local_review(role, ticket, packet))
        if not reply.reason.strip() or reply.specialist_receipt != receipt:
            raise ValueError('lead must address the bound specialist receipt')
    else:
        ref = packet['ref']
        reply = Review.model_validate(local_review(role, ticket, packet))
        if not reply.reason.strip() or reply.ref != ref:
            raise ValueError('review must address the verified supplement')
    work, _ = _transition(root, project, **scope, ticket=ticket, old='claimed', new='returned',
                          reply=reply.model_dump(exclude_none=True))
    return work


def consume_next(root, project, *, expected_version, expected_summary, expected_decision, local_review):
    """One polling tick per bound disposition; idle returns None. Never authorizes work."""
    scope = dict(expected_version=expected_version, expected_summary=expected_summary,
                 expected_decision=expected_decision)
    for work in next_work(root, project, **scope):
        for stage in _stages(work):
            if stage['state'] in ('ready', 'prepared'):
                return advance(root, project, **scope, ticket=stage['ticket'], local_review=local_review)
    return None
