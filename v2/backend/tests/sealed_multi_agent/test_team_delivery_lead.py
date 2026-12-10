"""Offline delivery review at the journal, group and single-choice boundaries."""
import sqlite3
from contextlib import closing

import pytest

from app.research_lab import team_workspace as ws, team_workspace_choice as choice
from app.research_lab import team_workspace_lead as lead, team_workspace_roles as roles
from app.research_lab.planning import seal


@pytest.fixture
def db():
    with closing(sqlite3.connect(':memory:')) as conn:
        ws.initialize(conn)
        ws.seed(conn, 'p', 'v1', 'Compare funds', {'q': 'User request', 'm': 'Method note'},
                {'delivery': dict(text='Five-day price return', kind='open', refs=['q']),
                 'scope': dict(text='Funds only', kind='confirmed', refs=['q']),
                 'data': dict(text='Original data note', kind='open', refs=['m']),
                 'method': dict(text='Current method', kind='open', refs=['m'])})
        yield conn


def submit(db, change='alternative_metric', *, after=None):
    task = ws.task(db, 'p', 'method', 'method', ['q', 'm'], change, context=['scope'], after=after)
    wire = roles.prepare(db, task, basis_item='scope')
    delta = dict(type=change, affects=[] if change == 'unchanged' else ['outcome'],
                 proposal='Total return', reason='Reinvest dividends')
    reply = dict(disposition='partial', reason='Different measure', decision_use='Compare definitions',
                 method_id=None, pilot=None, delivery_change=delta)
    work = roles.submit(db, task, basis_item='scope', sent_messages=wire['messages'],
                        receipt=dict(binding=wire['binding'], raw=reply, hash=seal(reply)))
    return work['id']


def test_auto_context_does_not_expand_visibility(db):
    with pytest.raises(ValueError, match='outside visible'):
        ws.task(db, 'p', 'method', 'method', ['m'], 'Assess')
    task = ws.task(db, 'p', 'method', 'method', ['m', 'q'], 'Assess')
    assert set(task['context']) == {'delivery'}
    assert not ws.task(db, 'p', 'data', 'method', ['m'], 'Assess')['context']
    assert not ws.task(db, 'p', 'method', 'delivery', ['q'], 'Assess')['context']


@pytest.mark.parametrize('option', ['keep_original', 'side_by_side', 'ask_user'])
def test_choice_is_metadata_not_adoption_or_confirmation(db, option):
    wid = submit(db)
    state = ws.view(db, 'p')
    review = choice.packet(db, 'p', wid)
    row, = review['changes']
    assert row['delivery_contract'] == state['work'][wid]['raw']['delivery_contract']
    assert row['delivery_contract']['text'] == 'Five-day price return'
    assert row['delivery_change'] == state['work'][wid]['raw']['proposal']['delivery_change']
    raw = dict(binding=review['binding'], work_id=wid, outcome='defer', reason='Not user confirmed')
    for extra in [{}, {'delivery_decision': 'replace'}, dict(delivery_decision=option, reason=' '),
                  dict(delivery_decision=option, outcome='adopt')]:
        with pytest.raises(ValueError):
            choice.apply(db, review, raw | extra)
        assert ws.view(db, 'p') == state
    raw.update(delivery_decision=option)
    receipt = choice.apply(db, review, raw)
    assert choice.apply(db, review, raw) == receipt
    with pytest.raises(ValueError, match='historical'):
        choice.apply(db, review, raw | dict(reason='Changed reason'))
    after = ws.view(db, 'p')
    assert after['decisions'][wid]['delivery_decision'] == option
    assert after['seq'] == state['seq'] + 1
    for key in ('items', 'work', 'sources', 'user_refs'):
        assert after[key] == state[key]


def test_direct_guard_and_group_rollback(db):
    first, second = submit(db, 'calculation_fix'), submit(db)
    review = lead.packet(db, 'p', [first, second])
    d = dict(outcome='maintain', reason='Reviewed')
    with pytest.raises(ValueError, match='delivery_decision'):
        ws.decide(db, 'p', parent=review['parent'], work_id=second, **d)
    with pytest.raises(ValueError, match='delivery_decision'):
        lead.apply(db, review, dict(binding=review['binding'], decisions={first: d, second: d}))
    assert ws.view(db, 'p')['head'] == review['parent']
    lead.apply(db, review, dict(binding=review['binding'],
                                decisions={first: d, second: d | dict(delivery_decision='ask_user')}))
    assert 'delivery_decision' not in ws.view(db, 'p')['decisions'][first]


def test_lead_can_override_unchanged_without_rewriting_specialist(db):
    wid = submit(db, 'unchanged')
    review = lead.packet(db, 'p', [wid])
    args = dict(parent=review['parent'], work_id=wid, reason='Reinvestment changes the outcome',
                outcome='defer', delivery_decision='side_by_side')
    receipt = ws.decide(db, 'p', **args)
    assert ws.decide(db, 'p', **args) == receipt
    with pytest.raises(ValueError, match='stale'):
        ws.decide(db, 'p', **(args | dict(delivery_decision='ask_user')))
    state = ws.view(db, 'p')
    assert state['work'][wid]['raw']['delivery_change']['type'] == 'unchanged'
    assert state['decisions'][wid]['delivery_decision'] == 'side_by_side'


def test_old_low_level_record_without_delivery(db):
    ws.seed(db, 'old', 'v', 'Question', {'m': 'Note'},
            {'method': dict(text='Original', kind='open', refs=['m'])})
    task = ws.task(db, 'old', 'method', 'method', ['m'], 'Review')
    with pytest.raises(ValueError, match='delivery'):
        roles.prepare(db, task)
    work = ws.submit(db, task, {'origin': 'fixed_fixture'}, refs=['m'], proposal='Ordinary advice')
    review = choice.packet(db, 'old', work['id'])
    assert 'delivery_change' not in review['changes'][0]
    choice.apply(db, review, dict(binding=review['binding'], work_id=work['id'],
                                  outcome='adopt', reason='Ordinary review'))


@pytest.mark.parametrize('revision,outcome', [('source', 'reject'), ('delivery', 'defer')])
def test_changed_basis_allows_archiving_but_not_new_delivery_choices(db, revision, outcome):
    wid = submit(db)
    other = submit(db, 'unchanged')
    prior = choice.packet(db, 'p', other)
    signed = dict(binding=prior['binding'], work_id=other, outcome='defer',
                  reason='Keep the original visible', delivery_decision='side_by_side')
    receipt = choice.apply(db, prior, signed)
    if revision == 'source':
        ws.correct_source(db, 'p', parent=receipt, ref='m', value='Corrected note', reason='Revision')
    else:
        task = ws.task(db, 'p', 'data', 'delivery', ['q'], 'Revise proposed delivery')
        work = ws.submit(db, task, {}, refs=['q'], proposal='Revised delivery')
        ws.decide(db, 'p', parent=ws.view(db, 'p')['head'], work_id=work['id'], outcome='adopt',
                  reason='Lead revision', text=work['proposal'], kind='open')
    before = ws.view(db, 'p')
    assert choice.apply(db, prior, signed) == receipt
    direct = {k: v for k, v in signed.items() if k != 'binding'}
    assert ws.decide(db, 'p', parent=prior['parent'], **direct) == receipt

    review = choice.packet(db, 'p', wid)
    archive = dict(binding=review['binding'], work_id=wid, outcome=outcome, reason='Superseded basis')
    for option in ('keep_original', 'side_by_side', 'ask_user'):
        with pytest.raises(ValueError, match='stale'):
            choice.apply(db, review, archive | dict(delivery_decision=option))
        assert ws.view(db, 'p') == before
    archived = choice.apply(db, review, archive)
    assert choice.apply(db, review, archive) == archived
    state = ws.view(db, 'p')
    assert 'delivery_decision' not in state['decisions'][wid]
    assert state['items'] == before['items']


def test_only_upstream_changed_can_archive_but_not_sign(db):
    def data_work(note):
        task = ws.task(db, 'p', 'data', 'data', ['m'], note)
        w = ws.submit(db, task, {}, refs=['m'], proposal=note)
        ws.decide(db, 'p', parent=ws.view(db, 'p')['head'], work_id=w['id'],
                  outcome='adopt', reason='Reviewed', text=note, kind='open')
        return w['id']

    wid = submit(db, after=data_work('Original observation'))
    data_work('Corrected observation')
    review = choice.packet(db, 'p', wid)
    row, = review['changes']
    assert row['upstream_changed'] and not row['source_changed'] and not row['context_changed']
    raw = dict(binding=review['binding'], work_id=wid, outcome='reject', reason='Stale observation')
    with pytest.raises(ValueError, match='stale'):
        choice.apply(db, review, raw | dict(delivery_decision='ask_user'))
    choice.apply(db, review, raw)
    assert 'delivery_decision' not in ws.view(db, 'p')['decisions'][wid]
