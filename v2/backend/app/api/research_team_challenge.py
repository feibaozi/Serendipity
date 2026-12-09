"""Local K4 child of a committed followup lead receipt, separate from targeted_review.

The trusted intake, not a model or Target, supplies the parent-bound passage index:
origin is the underlying evidence identity (copies keep it); comparison is the
same subject/measure/scope; value is the normalized meaning (paraphrases keep it).
Classify reported caveats/restatements as such. Without this verified provenance
there is no independent challenge. No route, scheduler, provider or execution.
"""
from contextlib import contextmanager
import getpass
import json
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.research_lab import specialist_rounds, team_dispatch, team_disposition
from app.research_lab import team_workspace as ws, team_workspace_choice as choices, team_workspace_roles as roles
from app.research_lab.planning import Contract, canonical, seal
from app.research_lab.specialist_advice import Challenge
from . import research_team_actions as actions, research_team_followup as follow, research_team_successor as successor


Text = Annotated[str, StringConstraints(min_length=1, max_length=1600, strip_whitespace=True)]


class Passage(Contract):
    ref: Text
    digest: Text
    start: int = Field(ge=0, strict=True)
    quote: Text
    kind: Literal['claim', 'observation', 'limitation', 'restatement']
    origin: Text
    comparison: Text
    value: Text


class Index(Contract):
    parent: Text
    passages: dict[str, Passage]


class Target(Contract):
    prior_work: Text
    claim: Text
    observation: Text
    impact: Text


@contextmanager
def _current(root, project, parent_receipt, expected_version, expected_summary, expected_decision):
    with actions._current(root, project, expected_version, expected_summary) as (db, saved):
        works = list(follow._work(db, saved, project, expected_version, expected_decision))
        match = [w for w in works if w['lead'] and w['lead']['receipt'] == parent_receipt]
        if not parent_receipt or len(match) != 1 or len(works) != 1:
            raise ValueError('current joint lead snapshot required')
        yield db, match[0], ['team_k4_challenge', project, expected_version, parent_receipt]


def _norm(text):
    return ' '.join(text.casefold().split())


def register(root, project, *, parent_receipt, target, verified, **scope):
    """Register at most one child. No local or external send is authorized by registration."""
    t, index = Target.model_validate(target), Index.model_validate(verified)
    with _current(root, project, parent_receipt, **scope) as (db, work, subject):
        return _register(db, work, subject, parent_receipt, t, index)


def _register(db, work, subject, parent_receipt, t, index):
    p = work['packet']
    if t.prior_work != p['prior_work'] or index.parent != parent_receipt:
        raise ValueError('unbound K4 intake')
    sent = team_dispatch._sent(team_dispatch._history(db, p['version']), p['branch'])
    docs = {'source:' + k:v for k,v in sent['task']['materials'].items() if k != '_question'}
    docs['supplement'] = p['value']
    docs['prior_reply'] = canonical(p['prior_reply'])
    try:
        claim, obs = index.passages[t.claim], index.passages[t.observation]
    except KeyError as error:
        raise ValueError('unverified locator') from error
    caveats = [v for v in index.passages.values() if v.kind == 'limitation' and v.comparison == claim.comparison]
    for point in (claim, obs, *caveats):
        doc = docs.get(point.ref)
        if doc is None or seal(doc) != point.digest or not doc.startswith(point.quote, point.start):
            raise ValueError('stale or unbound passage')
    if claim.kind != 'claim' or not any(claim.quote in s for s in successor._texts(p['prior_reply'])):
        raise ValueError('not an assertion of the bound original work')
    overlaps = (claim.digest == obs.digest and claim.start < obs.start + len(obs.quote)
                and obs.start < claim.start + len(claim.quote))
    if (obs.kind != 'observation' or obs.ref == 'prior_reply' or overlaps or claim.origin == obs.origin
            or _norm(claim.quote) == _norm(obs.quote) or claim.comparison != obs.comparison
            or _norm(obs.value) in {_norm(x.value) for x in (claim, *caveats)}
            or obs.ref == 'supplement' and p['ref'] == 'user_answer'):
        return dict(state='held', ticket=None)
    record = dict(parent=parent_receipt, branch=p['branch'], prior_work=t.prior_work,
                  impact=t.impact, claim=claim.model_dump(), observation=obs.model_dump())
    rows = specialist_rounds.history(db, subject)
    if rows:
        if rows[0]['event'] != record:
            raise ValueError('different challenge already bound')
        ticket = rows[0]['binding']
    else:
        ticket = team_disposition._append(db, subject, rows, record)
        ws.seed(db, 'k4:'+ticket, ticket, p['question'], dict(claim=claim.quote, observation=obs.quote),
                dict(claim_review=dict(kind='open', text=claim.quote, refs=['claim'])))
    return dict(state=rows[-1]['event'].get('op', 'ready') if rows else 'ready', ticket=ticket)


def _rows(db, subject, ticket):
    rows = specialist_rounds.history(db, subject)
    if not rows or rows[0]['binding'] != ticket:
        raise ValueError('wrong K4 ticket')
    return rows


def authorize_local(root, project, *, parent_receipt, ticket, confirmed_by, **scope):
    """Trusted operator command: authorize this local challenge and its single lead review."""
    if confirmed_by != getpass.getuser():
        raise PermissionError('explicit local operator required')
    with _current(root, project, parent_receipt, **scope) as (db, _, subject):
        _rows(db, subject, ticket)
        subject = ['team_k4_local_release', ticket]
        rows = specialist_rounds.history(db, subject)
        release = dict(owner=confirmed_by, roles=['challenge','lead'], external_allowed=False,
                       authorized_to_execute=False)
        if rows:
            if rows[0]['event'] != release:
                raise ValueError('different local challenge release')
            return rows[0]['binding']
        return team_disposition._append(db, subject, rows, release)


def claim_local(root, project, *, parent_receipt, ticket, authorized_ticket, **scope):
    """Only a separately recorded local release can claim the bound pair."""
    with _current(root, project, parent_receipt, **scope) as (db, _, subject):
        rows = _rows(db, subject, ticket)
        releases = specialist_rounds.history(db, ['team_k4_local_release', ticket])
        if not releases or releases[0]['binding'] != authorized_ticket or releases[0]['event']['owner'] != getpass.getuser():
            raise ValueError('separate local challenge authorization required')
        return _claim_local(db, subject, rows, ticket)


def _claim_local(db, subject, rows, ticket):
    if len(rows) != 1:
        return None
    origin = rows[0]['event']
    task = ws.task(db, 'k4:'+ticket, 'challenge', 'claim_review', ['claim','observation'],
                   canonical(origin))
    request = roles.prepare(db, task, ('K4',))
    team_disposition._append(db, subject, rows, dict(op='claimed', task=task, request=request))
    return dict(role='challenge', ticket=ticket, request=request)


def collect(root, project, *, parent_receipt, ticket, binding, raw, **scope):
    with _current(root, project, parent_receipt, **scope) as (db, _, subject):
        rows = _rows(db, subject, ticket)
        return _collect(db, subject, rows, ticket, binding, raw)


def _collect(db, subject, rows, ticket, binding, raw):
    if len(rows) < 2 or binding != rows[1]['event']['request']['binding']:
        raise ValueError('unbound challenge receipt')
    if len(rows) >= 3:
        if rows[2]['event']['hash'] != seal(raw):
            raise ValueError('conflicting challenge receipt')
        return rows[2]['event']['review']
    origin, claim = rows[0]['event'], rows[1]['event']
    reply = Challenge.model_validate(raw)
    if (reply.claim_ref != 'claim' or reply.quote != origin['claim']['quote']
            or reply.basis and (reply.basis.ref != 'observation' or reply.basis.quote != origin['observation']['quote'])):
        raise ValueError('challenge must address the exact frozen passages')
    work = roles.submit(db, claim['task'], ('K4',), sent_messages=claim['request']['messages'],
                        receipt=dict(binding=binding, raw=raw, hash=seal(raw)))
    review = choices.packet(db, 'k4:'+ticket, work['id'])
    team_disposition._append(db, subject, rows, dict(op='reviewed', hash=seal(raw), verdict=reply.verdict, review=review))
    return review


def dispose(root, project, *, parent_receipt, ticket, choice, **scope):
    """Apply the authorized lead's exact single-work choice, not a rewrite of the old summary."""
    with _current(root, project, parent_receipt, **scope) as (db, _, subject):
        rows = _rows(db, subject, ticket)
        return _dispose(db, subject, rows, choice)


def _dispose(db, subject, rows, choice):
    if len(rows) < 3:
        raise ValueError('challenge receipt required')
    event = rows[2]['event']
    if choice.get('outcome') == 'adopt' and event['verdict'] not in ('withdraw','narrow'):
        raise ValueError('no supported objection to adopt')
    receipt = choices.apply(db, event['review'], choice)
    first = rows[0]['event']
    result = dict(receipt=receipt, parent=first['parent'], prior_work=first['prior_work'],
                  quote=first['claim']['quote'], outcome=choice['outcome'], verdict=event['verdict'],
                  impact=first['impact'] if choice['outcome'] == 'adopt' else None,
                  external_allowed=False, authorized_to_execute=False)
    if len(rows) == 3:
        team_disposition._append(db, subject, rows, dict(op='disposed', result=result))
    return result


_METADATA_FIELDS = ('volume_unit', 'adjustment', 'available_time')


def _registered_assertion(db, p, target, parent):
    """Index only a complete field=value assertion checked against both bound records."""
    prior = p['prior_reply']
    if (p['role'] != 'data' or p['ref'] != 'dataset' or prior['refs'] != ['dataset']
            or prior['observed'] != target['prior_quote'] or target['prior_work'] != p['prior_work']):
        return None
    history = team_dispatch._history(db, p['version'])
    job = team_dispatch._state(history)['tasks'][p['branch']]
    if job['state'] != 'returned' or job['work_id'] != p['prior_work'] or job['reply'] != prior:
        raise ValueError('unbound original assertion')
    sent = team_dispatch._sent(history, p['branch'])
    frozen = sent['task']['materials'].get('dataset')
    if frozen is None:
        return None
    directory = json.loads(frozen)
    registered = json.loads(p['value'])  # Re-read and verified by _transition.
    if directory['dataset_id'] != registered['dataset_id']:
        raise ValueError('foreign original dataset')
    for field in _METADATA_FIELDS:
        value = directory.get(field)
        if (not isinstance(value, str) or not value.strip() or value == 'unknown'
                or prior['observed'] != f'{field}={value}' or registered['semantics'].get(field) != value):
            continue
        quote, text = prior['observed'], canonical(prior)
        member = canonical({'observed': quote})[1:-1]
        if text.count(member) != 1 or canonical(quote)[1:-1] != quote:
            return None
        claim = Passage(ref='prior_reply', digest=seal(text), start=text.index(member)+len('"observed":"'),
                        quote=quote, kind='claim', origin=canonical([registered['preview_hash'], 'semantics', field]),
                        comparison=canonical([directory['dataset_id'], 'semantics', field]), value=value)
        return dict(work=p['prior_work'], request=sent['request']['binding'], material_hash=seal(frozen),
                    index=Index(parent=parent, passages={'original': claim}).model_dump())
    return None


def _registered_pair(work, parent, target, read_index):
    """read_index(parent_receipt) is an optional trusted, local, read-only installation.

    It returns an existing Index (or None), with original assertions anchored to
    prior_reply and comparison=canonical([dataset_id,'semantics',field]).
    Only claims and caveats are accepted from it. Registration supplies the observation.
    """
    p = work['packet']
    prior = p['prior_reply']
    if (not callable(read_index) or p['ref'] != 'dataset' or p['role'] != 'data'
            or prior['observed'] != target['prior_quote'] or 'dataset' not in prior['refs']):
        return None
    # The caller just revalidated this exact document against the project's current registration.
    doc = json.loads(p['value'])
    semantics = doc['semantics']
    fields = {canonical({key:semantics[key]})[1:-1]: key
              for key in _METADATA_FIELDS if isinstance(semantics.get(key), str)}
    quote = target['supplement_quote']
    if quote not in fields or p['value'].count(quote) != 1:
        return None
    key = fields[quote]
    value = semantics[key]
    if not value.strip() or value == 'unknown':
        return None
    # The server-installed reader resolves existing annotations for this receipt.
    # Neither the HTTP request nor the reviewer can contribute provenance annotations.
    raw = read_index(parent)
    if raw is None:
        return None
    index = Index.model_validate(raw)
    if index.parent != parent:
        raise ValueError('foreign challenge index')
    comparison = canonical([doc['dataset_id'], 'semantics', key])
    origin = canonical([doc['preview_hash'], 'semantics', key])
    claims = [k for k,v in index.passages.items() if v.kind == 'claim' and v.ref == 'prior_reply'
              and v.quote == target['prior_quote'] and v.comparison == comparison]
    if len(claims) != 1 or index.passages[claims[0]].origin == origin:
        return None
    # Only the registration can supply this observation; no source labels, user
    # answers or asserted observations from the lookup are promoted to evidence.
    passages = {k:v for k,v in index.passages.items() if v.kind in ('claim','limitation')}
    if 'registered_observation' in passages:
        raise ValueError('reserved passage name')
    passages['registered_observation'] = Passage(ref='supplement', digest=seal(p['value']), quote=quote,
        start=p['value'].index(quote), kind='observation', origin=origin, comparison=comparison, value=value)
    index = Index(parent=parent, passages=passages)
    return Target(prior_work=target['prior_work'], claim=claims[0], observation='registered_observation',
                  impact=target['if_confirmed']), index


def wake_step(db, work, rows, completed, read_index):
    """One step under the successor's checked, attached inbox/review write transaction."""
    p, parent = work['packet'], work['lead']['receipt']
    subject = ['team_k4_challenge', p['project'], p['version'], parent]
    target = rows[0]['event']['target']
    n = len(rows)

    def hold(reason):
        return dict(op='held', stage='independent_challenge', reason=reason), 'held', None

    if completed is None and n == 1:
        if (_norm(target['if_confirmed']) == _norm(target['if_refuted']) or
                _norm(target['check']) in {_norm(s) for s in [p['assignment'], *p['recheck']]}):
            return hold('no_progress')
        assertion = _registered_assertion(db, p, target, parent)
        if assertion is not None:
            # Persist the original locator with the hold. The supplement is the
            # same registration, not a second witness to the original claim.
            event, state, message = hold('missing_independent_source')
            event['registered_assertion'] = assertion
            return event, state, message
        pair = _registered_pair(work, parent, target, read_index)
        if pair is None:
            return hold('missing_independent_source')
        opened = _register(db, work, subject, parent, *pair)
        ticket = opened['ticket']
        if not ticket:
            return hold('no_supported_objection')
        claim = _claim_local(db, subject, _rows(db, subject, ticket), ticket)
        if claim is None:
            return hold('existing_challenge_claim')
        role = 'challenge'
        packet = dict(stage='independent_challenge', **claim['request'])
    else:
        ticket = rows[1]['event']['challenge_ticket']
        records = _rows(db, subject, ticket)
        if completed is not None:
            claim_id, raw = completed
            if n not in (2,4) or claim_id != rows[-1]['binding']:
                raise ValueError('unexpected K4 successor receipt')
            try:
                with team_dispatch._write(db):
                    if n == 2:
                        review = _collect(db, subject, records, ticket, records[1]['event']['request']['binding'], raw)
                        return dict(op='returned', review_binding=review['binding']), 'successor_ready', None
                    if not isinstance(raw, dict):
                        raise ValueError('invalid lead choice')
                    result = _dispose(db, subject, records, raw)
            except ValueError:
                return dict(op='rejected'), 'blocked', None
            return dict(op='returned', reply=dict(result, specialist_receipt=records[2]['binding']),
                        evidence_version=seal([rows[0]['event']['evidence_version'],records[2]['binding']])), 'returned', None
        if n != 3 or len(records) != 3:
            raise ValueError('outstanding K4 claim')
        role = 'lead'
        packet = dict(stage='independent_disposition', review=records[2]['event']['review'],
                      external_allowed=False, authorized_to_execute=False)
    return (dict(op='claim', role=role, stage=packet['stage'], challenge_ticket=ticket, packet_hash=seal(packet)),
            'successor_claimed', (role,packet))
