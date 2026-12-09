"""Pure lead recommendations. Inputs come from trusted, already scoped reviews."""
from typing import Annotated, Literal
import json

from pydantic import Field, StringConstraints

from . import specialist_rounds, team_dispatch_summary
from .planning import Contract, canonical, seal


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Step(Contract):
    # Stable semantic action identity, not a work-order or notification ID.
    action: Text
    expected_difference: Text


class Gap(Contract):
    reason: Text
    checked: Text | None = None
    alternatives_insufficient: Text
    # None means the lead knows of no viable supplement.
    supplement: Text | None
    provider: Text | None
    recheck: Text | None


class Branch(Contract):
    judgment_hash: Text
    required: bool
    material_hash: Text
    state: Literal['reviewed', 'propose', 'wait', 'reconcile', 'exhausted']
    condition: Text | None = None
    step: Step | None = None
    attempted: list[str] = Field(default_factory=list)
    gap: Gap | None = None


def step_key(material_hash, action):
    return seal([material_hash, action.strip()])


def decide(round_result, *, question_version, question, minimum_delivery, branches):
    """Aggregate lead_round.decide output; branches are lead assessments, not role votes.

    Required branches are jointly necessary for the minimum. Exhausted means no
    viable in-scope alternative for that branch, not transport or budget failure.
    Pass wait for a previously offered, still unanswered clarification. Retain
    questions alongside ready work; only the dependent branches are suspended.
    """
    items = round_result['branches']
    if (not items or items.keys() != branches.keys()
            or not all(isinstance(x, str) and x.strip() for x in
                       (question_version, question, minimum_delivery))):
        raise ValueError('complete question and branch scope required')
    ready, questions, pending, gaps, retained, materials = {}, {}, {}, {}, {}, {}
    required, met = set(), set()
    for key, item in sorted(items.items()):
        b = Branch.model_validate(branches[key])
        if (b.judgment_hash != item['judgment_hash']
                or (b.state == 'exhausted') != bool(b.gap)
                or (b.state == 'propose') != bool(b.step)
                or (b.state in ('wait', 'reconcile')) != bool(b.condition)):
            raise ValueError('stale or inconsistent branch assessment')
        materials[key] = b.material_hash
        claim = item['claim']
        if b.required:
            required.add(key)
        if claim['finding']:
            retained[key] = dict(finding=claim['finding'], refs=list(claim['refs']))
        route = item['suggestion'] or {}
        if b.condition:
            pending[key] = dict(kind=b.state, reason=b.condition)
        elif route.get('action') == 'ask_user':
            questions[key] = route['reason']
        elif b.gap:
            if len({bool(b.gap.supplement), bool(b.gap.provider), bool(b.gap.recheck)}) != 1:
                raise ValueError('incomplete reopen condition')
            gaps[key] = b.gap.model_dump()
        elif b.step:
            token = step_key(b.material_hash, b.step.action)
            if token in b.attempted:
                pending[key] = dict(kind='no_progress', reason='same action and materials')
            else:
                ready[key] = dict(**b.step.model_dump(), step_key=token)
        elif claim['coverage'] == 'supported' and route.get('action') in (None, 'read_existing'):
            met.add(key)
        else:
            pending[key] = dict(kind='unresolved', reason=claim['open_question'] or route.get('reason'))

    if not required:
        raise ValueError('minimum delivery must have a required branch')
    if ready:
        action = 'continue'
    elif questions:
        action = 'ask_user'
    elif required <= met:
        action = 'limited_delivery'
    elif required.intersection(gaps):
        action = 'exit_brief'
    else:
        action = 'wait'
    result = dict(action=action, subject=list(round_result['subject']), question_version=question_version,
                  question=question, minimum_delivery=minimum_delivery, materials=materials,
                  judgments={k: v['judgment_hash'] for k, v in items.items()},
                  required=sorted(required), unmet=sorted(required - met), retained=retained,
                  ready=ready, questions=questions, pending=pending, gaps=gaps,
                  closed=False, authorized_to_execute=False)
    if action == 'exit_brief':
        result['exit_brief'] = dict(question=question, minimum_delivery=minimum_delivery,
                                    findings=retained, primary_gaps={
            k: dict(reason=gaps[k]['reason'], alternatives_insufficient=gaps[k]['alternatives_insufficient'],
                    tried=gaps[k]['checked'] or 'unknown',
                    minimum_supplement=gaps[k]['supplement'] or 'no_known_path',
                    provider=gaps[k]['provider'], recheck=gaps[k]['recheck'])
            for k in sorted(required.intersection(gaps))
        })
    return dict(**result, binding=seal(result))


def resume(checkpoint, *, binding, subject, question_version, materials):
    """Compare the current validated semantic material snapshot, never an event payload.

    Caller owns source/scope checks and hashes decision-relevant content, not
    receipt IDs. Compare against the latest persisted checkpoint; atomically
    consume supersedes before scheduling review. Never redispatch unknown sends.
    """
    if (binding != checkpoint['binding']
            or binding != seal({k: v for k, v in checkpoint.items() if k != 'binding'})
            or subject != checkpoint['subject'] or question_version != checkpoint['question_version']
            or checkpoint['action'] == 'continue'):
        raise ValueError('not the bound paused decision')
    old = checkpoint['materials']
    if old.keys() != materials.keys() or not all(isinstance(v, str) and v.strip() for v in materials.values()):
        raise ValueError('complete scoped material snapshot required')
    affected = sorted(k for k in old if old[k] != materials[k])
    return dict(action='review' if affected else 'hold', review_branches=affected,
                supersedes=binding if affected else None, closed=False, authorized_to_execute=False)


def _content(value):
    # Structured metadata can be reserialized without becoming new evidence.
    try:
        return seal(json.loads(value))
    except ValueError:
        return seal(value.strip())


def summary_decision(project, version, saved):
    """Use only the committed dispatch summary; each branch is one assigned task."""
    packet, summary = saved['evidence'], saved['summary']
    choices = {i['task_id']: i for i in summary['items']}
    step = summary['next_step']
    gates, branches = {}, {}
    for item in packet['items']:
        task_id, role = item['task_id'], item['role']
        reply = item['reply'] or {}
        choice = choices[task_id]
        delivery = choice.get('delivery')
        branches[task_id] = dict(role=role, task_id=task_id, state=item['state'], outcome=choice['outcome'], basis=choice['basis'],
                              reason=choice['reason'], work_id=item['work_id'],
                              refs=item.get('evidence_refs', []))
        if delivery:
            branches[task_id]['delivery'] = delivery
        if role == 'data' and reply:
            branches[task_id].update(observed=reply['observed'], refs=reply['refs'], limits=reply['limits'])
        if (choice['outcome'] == 'maintain' or item['state'] != 'returned'
                or delivery and delivery['status'] == 'satisfied'):
            continue
        if step == 'ask_user':
            ambiguity = reply.get('ambiguity') or {}
            prompt = ambiguity.get('question') if role == 'clarification' else None
            if role == 'method' and reply['disposition'] == 'clarify':
                prompt = reply['reason']
            if prompt:
                gates[task_id] = {'user_answer': [prompt]}
        elif step in ('wait_material', 'stop_round') and role == 'data':
            limits = reply['limits']
            if summary.get('exit_brief') and summary['exit_request']['data_task_id'] == task_id:
                limits = [limits[summary['exit_request']['limit_index']]]
            for limit in limits:
                if limit['recheck'] and limit['recheck'].strip():
                    for ref in limit['refs']:
                        if ref != '_question' and ref in packet['materials']:
                            gates.setdefault(task_id, {}).setdefault(ref, []).append(limit['recheck'])
    # A summary recommends a next step; adopt/maintain do not certify delivery coverage.
    action = {'stop_round': 'round_stopped', 'wait_material': 'wait_material',
              'ask_user': 'ask_user', 'prepare_plan': 'prepare_plan',
              'check_internal': 'internal_check_pending'}[step]
    from .team_association_handoff import recommended
    if step == 'prepare_plan' and not (team_dispatch_summary.admitted_fixed_spec(packet) or recommended(packet, summary)):
        action = 'plan_review_needed'
    scope = ('branch' if gates else 'unknown') if step in ('ask_user', 'wait_material') else 'round'
    reviews = [c.get('delivery') or {} for c in choices.values()]
    required = [d['status'] for d in reviews if d.get('scope') == 'required']
    delivery_status = 'unknown'
    if 'blocked' in required:
        delivery_status = 'blocked'
    elif required and all(d.get('scope', 'unknown') != 'unknown' for d in reviews) and set(required) == {'satisfied'}:
        delivery_status = 'satisfied'
    brief = summary.get('exit_brief')
    if brief:
        action, scope = 'exit_brief', 'minimum_delivery'
    continuation = {}
    if packet.get('internal_reviews'):
        continuation['internal_reviews'] = packet['internal_reviews']
        continuation['previous_summary_receipt'] = saved['previous_summary_receipt']
    if step == 'check_internal':
        scope = 'branch'
        choice = summary['internal_check']
        items = {item['task_id']: item for item in packet['items']}
        data_item = items[choice['data_task_id']]
        source = items[choice['source_task_id']]
        data = branches[data_item['task_id']]
        via_method = source['role'] == 'method'
        index = choice.get('limit_index')
        purpose = (team_dispatch_summary.method_evidence_need(packet, source['task_id'], data_item['task_id'])['purpose']
                   if via_method else data['limits'][index]['recheck'])
        evidence_refs = sorted({r['result_ref'] for r in data_item.get('local_read_evidence', [])
                                if r.get('status') == 'available' and 'result_ref' in r})
        request = dict(role='data', task_id=data_item['task_id'], work_id=data['work_id'],
                       source_task_id=source['task_id'], source_work_id=source['work_id'], operation=choice['operation'],
                       limit_index=index, purpose=purpose,
                       minimum_endpoints=2 if via_method else None, evidence_refs=evidence_refs,
                       remaining_operations=[op for op, indices in team_dispatch_summary.internal_check_options(
                           packet, data_item['task_id']).items() if op != choice['operation'] and index in indices])
        if via_method and (reuse := choice.get('reuse_result_ref')) is not None:
            request['reuse_result_ref'] = reuse
        continuation['internal_check'] = dict(request, binding=seal([version, saved['receipt'], request]))
    return dict(project=project, version=version, summary_receipt=saved['receipt'], action=action,
                **continuation,
                **({'exit_brief': brief} if brief else {}),
                scope=scope, delivery_status=delivery_status, question=packet['question'],
                minimum_delivery=packet['first_reply']['minimum_delivery'],
                reason=summary['reason'], branches=branches, gates=gates, closed=False, authorized_to_execute=False)


def _append(db, subject, rows, event):
    body = dict(parent=rows[-1]['binding'] if rows else None, decision=dict(subject=subject), event=event)
    binding = seal(body)
    db.execute('INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES (?,?,?,?)',
               (seal(subject), len(rows) + 1, binding, canonical(body)))
    return binding


def record_summary(db, project, version, saved):
    subject = ['team_disposition', project, version, saved['receipt']]
    rows = specialist_rounds.history(db, subject)
    decision = summary_decision(project, version, saved)
    binding = rows[0]['binding'] if rows else _append(db, subject, rows, decision)
    if rows and rows[0]['event'] != decision:
        raise ValueError('saved disposition differs')
    resumes = {}
    for branch in decision['gates']:
        history = specialist_rounds.history(db, ['team_branch_resume', binding, branch])
        if history:
            resumes[branch] = dict(receipt=history[0]['binding'],
                                   state='consumed' if len(history) > 1 else 'pending')
    return dict(decision, binding=binding, resumes=resumes, needs_re_review=bool(resumes))


def branch_resume(db, project, version, saved, *, expected_decision, branch, ref=None,
                  value=None, expected_resume=None):
    """One scoped supplement and one durable consumption per paused branch, in caller transaction."""
    subject = ['team_disposition', project, version, saved['receipt']]
    decisions = specialist_rounds.history(db, subject)
    if not decisions or decisions[0]['binding'] != expected_decision:
        raise ValueError('stale disposition')
    gates = decisions[0]['event']['gates'].get(branch, {})
    subject = ['team_branch_resume', expected_decision, branch]
    rows = specialist_rounds.history(db, subject)
    if expected_resume is not None:
        if not rows or rows[0]['binding'] != expected_resume:
            raise ValueError('resume not bound to branch')
        if len(rows) > 1:
            return dict(state='already_consumed', work=None)
        _append(db, subject, rows, dict(op='consume', resume=expected_resume))
        return dict(state='review', work=rows[0]['event'])
    if ref not in gates or not isinstance(value, str) or not value.strip() or len(value) > 12000:
        raise ValueError('verified supplement for an open branch condition required')
    materials = saved['evidence']['materials']
    digest = _content(value)
    if (ref in materials and digest == _content(materials[ref])
            or ref == 'user_answer' and digest in {_content(s) for s in [*gates[ref], materials['_question']]}):
        return dict(state='unchanged', resume=None)
    if rows:
        old = rows[0]
        if (ref, digest) != (old['event']['ref'], old['event']['content_hash']):
            raise ValueError('branch already has a bound supplement; review it first')
        return dict(state='already_consumed' if len(rows) > 1 else 'pending', resume=old['binding'])
    event = dict(branch=branch, project=project, version=version, decision=expected_decision,
                 prior_work=decisions[0]['event']['branches'][branch]['work_id'],
                 ref=ref, value=value.strip(), content_hash=digest, recheck=gates[ref],
                 authorized_to_execute=False)
    return dict(state='pending', resume=_append(db, subject, rows, event))
