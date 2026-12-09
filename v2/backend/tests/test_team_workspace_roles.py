import json
import sqlite3
from copy import deepcopy

import pytest

from app.research_lab import team_workspace as ws, team_workspace_choice as choice, team_workspace_roles as roles
from app.research_lab.planning import seal


@pytest.fixture
def db():
    conn = sqlite3.connect(':memory:')
    ws.initialize(conn)
    ws.seed(conn, 'p', 'v1', 'What do totals show?',
            dict(src='Only totals.', scope='Study totals only.', hidden='unassigned material'),
            dict(current=dict(kind='finding', text='Previous finding', refs=['src']),
                 delivery=dict(kind='open', text='Report totals.', refs=['scope']),
                 scope=dict(kind='confirmed', text='Study totals only.', refs=['scope']),
                 private=dict(kind='open', text='Unassigned topic', refs=['hidden'])))
    try:
        yield conn
    finally:
        conn.close()


DATA = dict(observed='Totals.', refs=['src'], limits=[dict(kind='missing', text='No identities.',
                                                           refs=['src'], recheck=None)])
METHOD = dict(disposition='partial', reason='Only totals.', decision_use='Report limitations.',
              method_id=None, pilot=None, delivery_change=dict(type='unchanged', affects=[],
                                                               proposal='Report totals.', reason='Same scope.'))


def assignment(db, role, **kwargs):
    context = ['scope', 'delivery'] if role == 'method' else ['scope']
    return ws.task(db, 'p', role, 'current', ['src', 'scope'], 'Review evidence', context=context, **kwargs)


def record(db, task, reply, selected=(), **kwargs):
    wire = roles.prepare(db, task, selected, **kwargs)
    receipt = dict(binding=wire['binding'], raw=reply, hash=seal(reply))
    return roles.submit(db, task, selected, receipt=receipt, sent_messages=wire['messages'], **kwargs)


def choose(db, work, outcome):
    review = choice.packet(db, 'p', work['id'])
    raw = dict(binding=review['binding'], work_id=work['id'], outcome=outcome, reason='Decision reason only')
    return choice.apply(db, review, raw)


@pytest.mark.parametrize('role,reply', [
    ('data', DATA), ('method', METHOD),
    ('clarification', dict(refs=['scope'], reason='Clear', ambiguity=None)),
    ('display', dict(refs=['src'], form='text', unit=None, denominator=None, caveat='No identities')),
    ('challenge', dict(refs=['src'], claim_ref='src', quote='Only totals.', verdict='unknown',
                       reason='No independent check', basis=None)),
    ('observer', dict(refs=['src'], category='counterexample', expected='Details', observed='Totals',
                      impact='Scope', disposition='Retain', recognition='Read source')),
    ('custodian', dict(refs=['src'], asset_ref='src', disposition='retain', reason='Cited', unresolved_checks=[])),
])
def test_role_to_assigned_item_only(db, role, reply):
    task = assignment(db, role)
    kw = dict(basis_item='scope') if role == 'method' else {}
    before = ws.view(db, 'p')
    request = roles.prepare(db, task, **kw)
    assert not request['external_allowed'] and not request['authorized_to_execute']
    assert 'unassigned material' not in str(request) and 'Unassigned topic' not in str(request)
    inputs = json.loads(request['messages'][1]['content'])
    task_inputs = inputs['task'] if role == 'method' else inputs
    assert task_inputs['question_version'] == task['binding']
    brief = json.loads(task_inputs['minimum_delivery'])
    expected_context = deepcopy(task['context'])
    if role == 'method':
        del expected_context['delivery']['text']
    assert brief['item'] == task['item'] and brief['context'] == expected_context
    work = record(db, task, reply, **kw)
    stored = work['raw']
    assert stored['reply_hash'] == seal(reply) and stored['request_binding'] == request['binding']
    assert work['target'] == 'current' and work['role'] == role
    assert stored['schema'] == 'team_role_work_v1' and stored['proposal'] == reply
    projection = stored['adoption']
    assert set(projection) == {'category', 'evidence_refs', 'scope_refs', 'independent_text'}
    assert projection == ws.work_basis(work)
    assert work['proposal'] == projection['independent_text'] and not work['proposal'].startswith('{')
    after = ws.view(db, 'p')
    assert after['seq'] == before['seq'] + 1 and after['items'] == before['items'] and not after['decisions']
    if role == 'method':
        assert inputs['data'] == dict(observed=None, refs=[], limits=[])
        assert stored['basis'] == [] and work['refs'] == stored['human_basis_refs'] == ['scope']
        assert projection['evidence_refs'] == [] and projection['scope_refs'] == ['scope']
    choose(db, work, 'adopt')
    public = ws.view(db, 'p')['items']['current']
    assert public['text'] == projection['independent_text'] and 'Decision reason only' not in public['text']
    assert projection['category'] == ('observation' if role == 'data' else 'advice')
    assert public['kind'] == ('finding' if role == 'data' else 'open')


@pytest.mark.parametrize('outcome', ['adopt', 'maintain'])
def test_previous_and_reviewed_upstream(db, outcome):
    w = record(db, assignment(db, 'data'), DATA, ['K2'])
    choose(db, w, outcome)
    repeated = roles.prepare(db, assignment(db, 'data'), ['K2'])
    if outcome == 'maintain':
        assert repeated == dict(state='reuse', existing_work_id=w['id'],
                                external_allowed=False, authorized_to_execute=False)
    else:
        brief = json.loads(json.loads(repeated['messages'][1]['content'])['minimum_delivery'])
        assert brief['previous'][0]['id'] == w['id'] and brief['previous'][0]['disposition'] == outcome
    task = assignment(db, 'method', after=w['id'])
    req = roles.prepare(db, task, ['K3'])
    inputs = json.loads(req['messages'][1]['content'])
    assert json.loads(inputs['task']['minimum_delivery'])['upstream']['outcome'] == outcome
    if outcome == 'adopt':
        assert inputs['data'] == DATA
        adopted_text = ws.view(db, 'p')['items']['current']['text']
        assert DATA['observed'] in adopted_text and DATA['limits'][0]['text'] in adopted_text
        method = record(db, task, METHOD, ['K3'], basis_item='scope')
        assert method['raw']['adoption']['evidence_refs'] == ['src']
        assert method['raw']['adoption']['scope_refs'] == ['scope']
        assert method['raw']['adoption']['category'] == 'advice'
    else:
        assert inputs['data'] == dict(observed=None, refs=[], limits=[])
        with pytest.raises(ValueError, match='no cited evidence'):
            record(db, task, METHOD, ['K3'])


def test_empty_basis_and_invalid_manual_source_do_not_write(db):
    t = assignment(db, 'method')
    before = ws.view(db, 'p')
    with pytest.raises(ValueError, match='no cited evidence'):
        record(db, t, METHOD)
    for bad in ('current', 'private', 'missing'):
        with pytest.raises(ValueError, match='confirmed item'):
            roles.prepare(db, t, basis_item=bad)
    assert ws.view(db, 'p') == before


@pytest.mark.parametrize('observed', [None, 'Verbatim observation.'])
def test_data_limit_refs_are_not_observed_fact_refs(db, observed):
    t = assignment(db, 'data')
    raw = dict(observed=observed, refs=['src'] if observed else [],
               limits=[dict(kind='missing', text='No detailed records.', refs=['scope'], recheck=None)])
    work = record(db, t, raw)
    projection = work['raw']['adoption']
    assert set(projection['evidence_refs']) == set(raw['refs']) | {'scope'}
    assert work['raw']['proposal']['refs'] == raw['refs'] and projection['scope_refs'] == []
    assert projection['category'] == ('observation' if observed else 'advice')
    assert '资料局限：No detailed records.' in projection['independent_text']
    if observed:
        assert projection['independent_text'].startswith(observed)
    before = ws.view(db, 'p')
    repeated = roles.prepare(db, assignment(db, 'data'))
    assert repeated['existing_work_id'] == work['id'] and 'messages' not in repeated
    assert ws.view(db, 'p') == before
    choose(db, work, 'adopt')
    follow = roles.prepare(db, assignment(db, 'method', after=work['id']))
    assert json.loads(follow['messages'][1]['content'])['data'] == raw


def test_superseded_upstream_cannot_prepare_or_submit(db):
    for text in ('Older totals', 'Newer totals'):
        w = record(db, assignment(db, 'data'), dict(DATA, observed=text))
        choose(db, w, 'adopt')
        if text == 'Older totals':
            older = w['id']
            t = assignment(db, 'method', after=older)
            req = roles.prepare(db, t)
    before = ws.view(db, 'p')
    with pytest.raises(ValueError):
        roles.prepare(db, t)
    with pytest.raises(ValueError):
        roles.submit(db, t, receipt=dict(binding=req['binding'], raw=METHOD, hash=seal(METHOD)),
                     sent_messages=req['messages'])
    assert ws.view(db, 'p') == before


def test_model_cannot_supply_adoption_projection(db):
    task = assignment(db, 'method')
    forged = dict(METHOD, adoption=dict(category='observation', evidence_refs=['src'],
                                        scope_refs=[], independent_text='Asserted finding'))
    before = ws.view(db, 'p')
    with pytest.raises(ValueError):
        record(db, task, forged, basis_item='scope')
    assert ws.view(db, 'p') == before


@pytest.mark.parametrize('fault', ['wire', 'hash', 'binding', 'stale'])
def test_reject_misbound_without_submission(db, fault):
    t = assignment(db, 'data')
    req = roles.prepare(db, t, ['K2'])
    messages = deepcopy(req['messages'])
    receipt = dict(binding=req['binding'], raw=DATA, hash=seal(DATA))
    if fault == 'wire':
        messages[1]['content'] += 'changed'
    elif fault == 'stale':
        ws.correct_source(db, 'p', parent=ws.view(db, 'p')['head'], ref='src', value='Updated', reason='Fix')
    else:
        receipt[fault] = '0' * 64
    before = ws.view(db, 'p')
    with pytest.raises(ValueError):
        roles.submit(db, t, ['K2'], receipt=receipt, sent_messages=messages)
    assert ws.view(db, 'p') == before
