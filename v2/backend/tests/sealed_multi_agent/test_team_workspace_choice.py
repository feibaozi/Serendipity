"""Synthetic single-receipt choices; no model calls or production receipts."""
import sqlite3
from contextlib import closing
from copy import deepcopy

import pytest

from app.research_lab import team_workspace as ws, team_workspace_choice as choice
from app.research_lab import team_workspace_lead as lead, team_workspace_roles as roles
from app.research_lab.planning import seal


@pytest.fixture
def notebook():
    with closing(sqlite3.connect(':memory:')) as db:
        ws.initialize(db)
        ids = []
        items = {k: dict(kind='finding', text=k, refs=[k]) for k in ('a', 'b')}
        ws.seed(db, 'p', 'v1', 'Synthetic question', {'a': 'first source', 'b': 'second source'}, items)
        for key, role in [('a', 'data'), ('b', 'method')]:
            task = ws.task(db, 'p', role, key, [key], 'Inspect only ' + key)
            full = f'{role} proposal\nLimitation: applies only to {key}.'
            ids.append(ws.submit(db, task, {'origin': 'fixed_fixture'}, refs=[key], proposal=full)['id'])
        yield db, ids


def selection(review, outcome):
    return dict(binding=review['binding'], work_id=review['changes'][0]['work_id'],
                outcome=outcome, reason='Lead explanation only')


@pytest.mark.parametrize('outcome', ['adopt', 'maintain', 'reject', 'defer'])
def test_only_selected_full_proposal_can_become_public(notebook, outcome):
    db, (wid, other) = notebook
    before = ws.view(db, 'p')
    review = choice.packet(db, 'p', wid)
    raw = selection(review, outcome)
    receipt = choice.apply(db, review, raw)
    after = ws.view(db, 'p')
    assert after['decisions'][wid]['reason'] == raw['reason']
    assert after['sources'] == before['sources']
    assert after['items']['b'] == before['items']['b'] and other not in after['decisions']
    if outcome == 'adopt':
        assert after['items']['a']['kind'] == 'open'
        assert after['items']['a']['text'] == before['work'][wid]['proposal']
        assert after['items']['a']['refs'] == ['a']
    else:
        assert after['items'] == before['items']
    assert choice.apply(db, review, raw) == receipt


def test_wrong_binding_cross_branch_and_rewrite_are_rejected(notebook):
    db, (wid, other) = notebook
    review = choice.packet(db, 'p', wid)
    raw = selection(review, 'adopt')
    count = db.total_changes
    for bad in [dict(raw, binding=choice.packet(db, 'p', other)['binding']),
                dict(raw, work_id=other), dict(raw, text='without limitations'),
                dict(raw, target='b'), dict(raw, refs=['b'])]:
        with pytest.raises(ValueError):
            choice.apply(db, review, bad)
    forged = deepcopy(review)
    forged['changes'][0]['proposal'] = 'without limitations'
    with pytest.raises(ValueError):
        choice.apply(db, forged, raw)
    assert db.total_changes == count


def test_stale_preview_and_stale_work_not_adopted(notebook):
    db, (wid, _) = notebook
    old = choice.packet(db, 'p', wid)
    ws.correct_source(db, 'p', parent=old['parent'], ref='a', value='revised', reason='correction')
    for review in [old, choice.packet(db, 'p', wid)]:
        with pytest.raises(ValueError):
            choice.apply(db, review, selection(review, 'adopt'))
    assert not ws.view(db, 'p')['decisions']


def test_unmarked_manual_requires_explicit_review(notebook):
    db, _ = notebook
    task = ws.task(db, 'p', 'data', 'a', ['a'], 'Separate manual assessment')
    w = ws.submit(db, task, {}, refs=['a'], proposal='Unmarked work')
    review = choice.packet(db, 'p', w['id'])
    assert review['changes'][0]['category'] == 'manual'
    with pytest.raises(ValueError, match='manual review'):
        choice.apply(db, review, selection(review, 'adopt'))
    decision = dict(outcome='adopt', reason='Reviewed separately', text='Manual wording', kind='finding')
    lead.apply(db, review, dict(binding=review['binding'], decisions={w['id']: decision}))
    assert ws.view(db, 'p')['items']['a']['text'] == 'Manual wording'


@pytest.mark.parametrize('role', ['data', 'method', 'observer'])
def test_verified_projection_separates_scope_from_evidence(notebook, role):
    db, _ = notebook
    ws.seed(db, 'typed', 'v', 'Question', {'table': 'Totals only', 'brief': 'Study totals'},
            {'item': dict(kind='open', text='Pending', refs=['table']),
             'delivery': dict(kind='open', text='Review totals.', refs=['table']),
             'scope': dict(kind='confirmed', text='Study totals', refs=['brief'])})
    task = ws.task(db, 'typed', role, 'item', ['table', 'brief'], 'Review', context=['scope'])
    replies = {
        'data': dict(observed='Totals only', refs=['table'], limits=[
            dict(kind='missing', text='No individual records', refs=['table'], recheck=None)]),
        'method': dict(disposition='partial', reason='Totals only', decision_use='Check grain',
                       method_id=None, pilot=None, delivery_change=dict(type='unchanged',affects=[],
                           proposal='Review totals.',reason='Same target.')),
        'observer': dict(refs=['table'], category='counterexample', expected='Details', observed='Totals',
                         impact='Scope', disposition='Retain', recognition='Read source'),
    }
    opts = dict(basis_item='scope') if role == 'method' else {}
    wire = roles.prepare(db, task, **opts)
    reply = replies[role]
    w = roles.submit(db, task, receipt=dict(binding=wire['binding'], raw=reply, hash=seal(reply)),
                     sent_messages=wire['messages'], **opts)
    review = choice.packet(db, 'typed', w['id'])
    row, = review['changes']
    assert 'materials' not in row
    assert row['refs'] == {ref: task['materials'][ref] for ref in w['refs']}
    assert row['category'] == ('observation' if role == 'data' else 'advice')
    if role == 'method':
        assert row['scope_refs'] == ['brief'] and row['evidence_refs'] == []
    if role == 'data':
        assert row['evidence_refs'] == ['table'] and 'No individual records' in row['independent_text']
    if row['independent_text'] is None:
        assert role != 'data'
        with pytest.raises(ValueError):
            choice.apply(db, review, selection(review, 'adopt'))
        assert not ws.view(db, 'typed')['decisions']
    else:
        choice.apply(db, review, selection(review, 'adopt'))
        public = ws.view(db, 'typed')['items']['item']
        assert public['text'] == row['independent_text']
        assert public['kind'] == ('finding' if role == 'data' else 'open')
        if public['kind'] == 'finding':
            assert public['refs'] == row['evidence_refs']


def test_advice_without_independent_text_has_no_proposal_fallback(notebook, monkeypatch):
    db, (_, wid) = notebook
    monkeypatch.setattr(ws, 'work_basis', lambda w: dict(category='advice', evidence_refs=[],
                                                        scope_refs=['b'], independent_text=None))
    review = choice.packet(db, 'p', wid)
    assert review['changes'][0]['proposal']
    with pytest.raises(ValueError, match='independently adoptable text'):
        choice.apply(db, review, selection(review, 'adopt'))
    assert not ws.view(db, 'p')['decisions']
