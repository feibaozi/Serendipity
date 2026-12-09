"""One local, evidence-bound successor. No transport, planning or execution capability."""
import getpass
from typing import Annotated, Literal

from pydantic import StringConstraints, model_validator

from app.research_lab import specialist_rounds, team_disposition
from app.research_lab.planning import Contract, canonical, seal
from . import research_team_actions as actions

Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]


class Target(Contract):
    basis: Literal['conflict', 'testable_alternative']
    prior_work: Note
    prior_quote: Note
    supplement_quote: Note
    check: Note
    if_confirmed: Note
    if_refuted: Note


class Finding(Contract):
    ticket: Note
    outcome: Literal['confirmed', 'refuted', 'unresolved']
    reason: Note


class Disposition(Contract):
    specialist_receipt: Note
    outcome: Literal['adopt', 'maintain', 'unresolved']
    next_step: Literal['limited_delivery', 'ask_user', 'wait_material', 'stop_round']
    reason: Note
    condition: Note | None = None

    @model_validator(mode='after')
    def condition_for_pause(self):
        if (self.next_step in ('ask_user', 'wait_material')) != bool(self.condition):
            raise ValueError('a pause requires an explicit question or material condition')
        return self


def _texts(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _texts(v)
    elif isinstance(value, list):
        for v in value:
            yield from _texts(v)
    elif isinstance(value, str):
        yield value


def _norm(s):
    return ' '.join(s.casefold().split())


def register(db, parent, parent_receipt, proposal):
    """Called atomically with the bound lead return. The lead judges materiality."""
    p = parent['packet']
    branch = p['affected_branch']
    item = p['branches'][branch]
    change = item['followup']
    t = Target.model_validate(proposal)
    if (item['work_id'] != t.prior_work or not any(t.prior_quote in s for s in _texts(item['reply']))
            or t.supplement_quote not in change['value']):
        raise ValueError('unbound successor evidence')
    no_progress = ((t.basis == 'conflict' and change['reply']['outcome'] == 'maintain')
                   or _norm(t.prior_quote) == _norm(t.supplement_quote)
                   or _norm(t.if_confirmed) == _norm(t.if_refuted)
                   or _norm(t.check) in {_norm(s) for s in [item['assignment'], *change['recheck']]})
    evidence = dict(version=p['version'], summary=p['summary'], parent_decision=p['decision'],
                    branch_work={r:i['work_id'] for r,i in p['branches'].items()},
                    resume=p['resume'], material_hash=seal(change['value']), specialist_receipt=p['specialist_receipt'])
    event = dict(parent=parent_receipt, branch=branch, evidence=evidence, evidence_version=seal(evidence),
                 target=t.model_dump(), stop_reason='no_progress' if no_progress else None)
    subject = ['team_successor', parent_receipt]
    team_disposition._append(db, subject, [], event)
    return status(db, parent_receipt)


def status(db, parent_receipt):
    rows = specialist_rounds.history(db, ['team_successor', parent_receipt])
    if not rows:
        return None
    first, last = rows[0], rows[-1]
    state = ['proposed', 'branch_claimed', 'branch_returned', 'lead_claimed', 'returned'][len(rows)-1]
    view = dict(state=state, decision=first['binding'], parent=parent_receipt,
                evidence_version=first['event']['evidence_version'], branch=first['event']['branch'])
    if last['event'].get('op') == 'held':
        view.update(state='held', reason=last['event']['reason'])
    elif first['event']['stop_reason'] and len(rows) == 1:
        view.update(state='held', reason=first['event']['stop_reason'])
    elif last['event'].get('op') == 'rejected':
        view.update(state='blocked', reason='invalid_bound_reply')
    elif state == 'returned':
        reply = last['event']['reply']
        view.update(receipt=last['binding'], outcome=reply['outcome'], next_step=reply.get('next_step'),
                    specialist_receipt=reply['specialist_receipt'], final_evidence_version=last['event']['evidence_version'])
        if reply.get('next_step') in ('ask_user', 'wait_material'):
            view['condition'] = reply['condition']
    if len(rows) > 1 and rows[1]['event'].get('stage') == 'independent_challenge':
        view.update(stage='independent_challenge')
        if state == 'returned' and last['event'].get('op') == 'returned':
            view.update(verdict=last['event']['reply']['verdict'], decision_receipt=last['event']['reply']['receipt'])
    return view


def _transition(root, wake, binding, *, completed=None, challenge_index=None):
    # Link wake and review ledgers in the same transaction as each claim/receipt.
    from . import research_team_followup as follow, research_team_inbox as inbox
    project, scope = binding['project'], binding['scope']
    with actions._current(root, project, scope['expected_version'], scope['expected_summary']) as (db, saved):
        inbox.attach(db, root)
        row = db.execute('SELECT binding,state FROM inbox.wakes WHERE wake=? AND owner=? AND project=?',
                         (wake, getpass.getuser(), project)).fetchone()
        if (not row or row[0] != canonical(binding) or seal(binding) != wake
                or binding.get('local_successor_rounds') != 1 or binding.get('allow_local_lead') is not True):
            raise ValueError('no bound local successor consent')
        if row[1] != ('successor_claimed' if completed else 'successor_ready'):
            return None
        works = list(follow._work(db, saved, project, scope['expected_version'], scope['expected_decision']))
        matching = [w for w in works if w['packet']['resume'] == binding['resume']]
        if len(matching) != 1:
            raise ValueError('missing parent followup')
        work, = matching
        p, lead = work['packet'], work['lead']
        if (p['branch'] != binding['branch'] or p['ref'] != binding['ref'] or seal(p['value']) != binding['value_hash']
                or not lead or lead['state'] != 'returned' or lead['reply']['next_step'] != 'targeted_review'):
            raise ValueError('misbound successor')
        if binding['preview_hash'] and inbox._dataset(root, project, binding['preview_hash']) != p['value']:
            raise ValueError('stale registered evidence')
        # This slice cannot merge independently revised siblings into one lead snapshot.
        if any(w['packet']['branch'] != p['branch'] for w in works):
            raise ValueError('sibling evidence changed; fresh joint lead decision required')
        subject = ['team_successor', lead['receipt']]
        rows = specialist_rounds.history(db, subject)
        first = rows[0]
        if binding.get('allow_local_challenge') is True:
            from . import research_team_challenge as challenge
            event, state, message = challenge.wake_step(db, work, rows, completed, challenge_index)
            receipt = team_disposition._append(db, subject, rows, event)
            db.execute('UPDATE inbox.wakes SET state=? WHERE wake=?', (state, wake))
            if message:
                role, packet = message
                return role, receipt, packet
            return None
        if first['event']['stop_reason']:
            raise ValueError('held decision cannot dispatch')
        n = len(rows)
        if completed:
            ticket, raw = completed
            if n not in (2,4) or ticket != rows[-1]['binding']:
                raise ValueError('unexpected successor receipt')
            try:
                reply = (Finding if n == 2 else Disposition).model_validate(raw)
                if (n == 2 and reply.ticket != ticket or
                        n == 4 and reply.specialist_receipt != rows[2]['binding']):
                    raise ValueError('successor reply cites another task')
            except ValueError:
                event, state = dict(op='rejected', ticket=ticket), 'blocked'
            else:
                event = dict(op='returned', ticket=ticket, reply=reply.model_dump())
                state = 'successor_ready' if n == 2 else 'returned'
                if n == 4:
                    event['evidence_version'] = seal([first['event']['evidence_version'], rows[2]['binding']])
        else:
            if n not in (1,3):
                raise ValueError('outstanding successor claim')
            role = p['role'] if n == 1 else 'lead'
            packet = dict(project=project, version=p['version'], question=p['question'], role=role,
                          minimum_delivery=lead['packet']['minimum_delivery'], affected_branch=p['branch'],
                          affected_role=p['role'],
                          parent_receipt=lead['receipt'], decision=first['binding'],
                          evidence_version=first['event']['evidence_version'], target=first['event']['target'],
                          external_allowed=False, authorized_to_execute=False, stage='targeted_review')
            if n == 1:
                packet.update(prior_work=p['prior_work'], prior_reply=p['prior_reply'], ref=p['ref'], value=p['value'],
                              prior_review=work['reply'])
            else:
                packet.update(parent_evidence=lead['packet'], parent_reply=lead['reply'],
                              evidence_version=seal([packet['evidence_version'], rows[2]['binding']]),
                              specialist_receipt=rows[2]['binding'], specialist_reply=rows[2]['event']['reply'])
            event = dict(op='claim', role=role, packet_hash=seal(packet))
            state = 'successor_claimed'
        receipt = team_disposition._append(db, subject, rows, event)
        db.execute('UPDATE inbox.wakes SET state=? WHERE wake=?', (state, wake))
        if not completed:
            return role, receipt, packet
    return None


def consume(root, wake, binding, local_review, *, challenge_index=None):
    claim = _transition(root, wake, binding, challenge_index=challenge_index)
    if claim:
        role, ticket, packet = claim
        raw = local_review(role, ticket, packet)
        _transition(root, wake, binding, completed=(ticket, raw))
