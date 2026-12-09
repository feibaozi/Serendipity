import sqlite3
from contextlib import closing

import pytest

from app.research_lab import team_workspace as ws
from app.research_lab import team_workspace_lead as lead, team_workspace_roles as roles


@pytest.fixture
def db(request):
    conn = sqlite3.connect(':memory:')
    ws.initialize(conn)
    sources = dict(a='A', b='B', user='original', private='private data')
    items = {k: dict(kind='confirmed' if k == 'user' else 'open', text=v, refs=[k])
             for k, v in sources.items() if k != 'private'}
    if getattr(request, 'param', None) == 'method_delivery':
        items['delivery'] = dict(kind='open', text='Report totals.', refs=['a'])
    ws.seed(conn, 'p', 'v1', 'question', sources, items)
    yield conn
    conn.close()


def head(db):
    return ws.view(db, 'p')['head']


def task(db, role='data', target='a', refs=('a',), **kw):
    return ws.task(db, 'p', role, target, refs, 'review', **kw)


def work(db, packet, note='private suggestion'):
    return ws.submit(db, packet, note, refs=[packet['target']], proposal=note)


def decide(db, w, outcome, **kw):
    return ws.decide(db, 'p', parent=head(db), work_id=w['id'], outcome=outcome,
                     reason='reviewed', **kw)


def role_work(db, role, reply):
    t = task(db, role=role)
    wire = roles.prepare(db, t)
    receipt = dict(binding=wire['binding'], raw=reply, hash=ws.seal(reply))
    return roles.submit(db, t, receipt=receipt, sent_messages=wire['messages'])


@pytest.mark.parametrize('role,reply,kind', [
    ('data', dict(observed='A', refs=['a'], limits=[]), 'finding'),
    ('data', dict(observed=None, refs=[], limits=[
        dict(kind='missing', text='not measured', refs=['a'], recheck=None)]), 'open'),
    ('display', dict(refs=['a'], form='text', unit=None, denominator=None, caveat='limited'), 'open'),
])
def test_verified_adoption_same_boundary_for_direct_and_lead(db, role, reply, kind):
    w = role_work(db, role, reply)
    review = lead.packet(db, 'p', [w['id']])
    before = ws.view(db, 'p')
    for text, bad_kind in [(w['proposal'], 'finding' if kind == 'open' else 'open'),
                           ('reviewer replacement', kind)]:
        change = dict(outcome='adopt', reason='checked', text=text, kind=bad_kind)
        with pytest.raises(ValueError):
            ws.decide(db, 'p', parent=before['head'], work_id=w['id'], **change)
        with pytest.raises(ValueError):
            lead.apply(db, review, dict(binding=review['binding'], decisions={w['id']: change}))
        assert ws.view(db, 'p') == before
    receipt = decide(db, w, 'adopt', text=w['proposal'])
    assert ws.view(db, 'p')['items']['a']['kind'] == kind
    assert decide(db, w, 'adopt', text=w['proposal']) == receipt


def test_legacy_role_work_requires_new_projection_but_keeps_historical_receipt(db):
    db.execute('SAVEPOINT sample')
    verified = role_work(db, 'data', dict(observed='A', refs=['a'], limits=[]))
    db.execute('ROLLBACK TO sample')
    db.execute('RELEASE sample')
    raw = {k: v for k, v in verified['raw'].items() if k not in ('schema', 'adoption')}
    legacy = ws.submit(db, verified['packet'], raw, refs=['a'], proposal=ws.canonical(raw['proposal']))
    parent = head(db)
    with pytest.raises(ValueError):
        decide(db, legacy, 'adopt', text='historical wording')
    assert head(db) == parent
    historical = dict(op='decision', work_id=legacy['id'], outcome='adopt', reason='reviewed',
                      text='historical wording', kind='open')
    receipt = ws._append(db, ws.view(db, 'p'), historical)
    manual = ws.submit(db, task(db), dict(role='data', reviewer='human'), refs=['a'], proposal='draft')
    assert ws.work_basis(manual) == dict(category='manual', evidence_refs=[], scope_refs=[],
                                         independent_text=None)
    latest = decide(db, manual, 'adopt', text='independently reviewed', kind='finding')
    assert ws.decide(db, 'p', parent=parent, work_id=legacy['id'], outcome='adopt',
                     text='historical wording', reason='reviewed') == receipt
    assert head(db) == latest


def test_observation_keeps_limits_and_does_not_inherit_unrelated_item_refs(db):
    t = task(db, refs=('a', 'b', 'private'))
    reply = dict(observed='B observed', refs=['b'], limits=[
        dict(kind='missing', text='limited coverage', refs=['private'], recheck=None)])
    wire = roles.prepare(db, t)
    receipt = dict(binding=wire['binding'], raw=reply, hash=ws.seal(reply))
    w = roles.submit(db, t, receipt=receipt, sent_messages=wire['messages'])
    basis = ws.work_basis(w)
    assert basis == dict(category='observation', evidence_refs=['b', 'private'],
                         scope_refs=[], independent_text=w['proposal'])
    assert 'limited coverage' in w['proposal']
    with pytest.raises(ValueError):
        decide(db, w, 'adopt', text=reply['observed'])
    decide(db, w, 'adopt', text=w['proposal'])
    assert ws.view(db, 'p')['items']['a']['refs'] == ['b', 'private']
    original = ws.view(db, 'p')['items']['a']
    ws.correct_source(db, 'p', parent=head(db), ref='a', value='uncited correction', reason='source update')
    assert ws.view(db, 'p')['items']['a'] == original
    ws.correct_source(db, 'p', parent=head(db), ref='private', value='revised limit', reason='new coverage')
    assert ws.view(db, 'p')['items']['a']['needs_review']


@pytest.mark.parametrize('db', ['method_delivery'], indirect=True)
def test_scope_only_method_is_not_evidence(db):
    t = task(db, role='method', refs=('a', 'user'), context=['user'])
    reply = dict(disposition='partial', reason='scope only', decision_use='review',
                 method_id=None, pilot=None, delivery_change=dict(type='unchanged',affects=[],
                     proposal='Report totals.',reason='No new measure.'))
    wire = roles.prepare(db, t, basis_item='user')
    receipt = dict(binding=wire['binding'], raw=reply, hash=ws.seal(reply))
    w = roles.submit(db, t, receipt=receipt, sent_messages=wire['messages'], basis_item='user')
    assert ws.work_basis(w) == dict(category='advice', evidence_refs=[], scope_refs=['user'],
                                    independent_text=w['proposal'])
    with pytest.raises(ValueError):
        decide(db, w, 'adopt', text=w['proposal'], kind='finding')
    decide(db, w, 'adopt', text=w['proposal'])
    item = ws.view(db, 'p')['items']['a']
    assert item['kind'] == 'open' and item['refs'] == [] and item['scope_refs'] == ['user']
    with pytest.raises(ValueError, match='outside visible'):
        task(db)


def test_multiple_issues_coexist_and_failed_work_preserves_adoption(db):
    accepted = work(db, task(db))
    receipt = decide(db, accepted, 'adopt', text='accepted finding', issue='fact_conflict')
    item = ws.view(db, 'p')['items']['a']
    expected = {accepted['id']: ('adopt', 'fact_conflict')}
    for issue in ('method_disagreement', 'user_choice', 'missing_evidence'):
        packet = ws.task(db, 'p', 'method', 'a', ['a'], issue)
        failed = issue == 'missing_evidence'
        w = ws.submit(db, packet, 'review', refs=['a'], proposal='objection',
                      status='failed' if failed else 'ok')
        if failed:
            before = head(db)
            with pytest.raises(ValueError, match='failed or stale'):
                decide(db, w, 'adopt', text='replacement', issue=issue)
            assert head(db) == before
        decide(db, w, 'defer', issue=issue)
        expected[w['id']] = ('defer', issue)
    state = ws.view(db, 'p')
    assert {k: (d['outcome'], d['issue']) for k, d in state['decisions'].items()} == expected
    assert state['decision_receipts'][accepted['id']] == receipt
    assert state['items']['a'] == item


def test_optional_issue_preserves_unclassified_receipt(db):
    w = work(db, task(db))
    args = dict(parent=head(db), work_id=w['id'], outcome='defer', reason='missing evidence')
    for invalid in ('unknown', '', []):
        with pytest.raises(ValueError, match='invalid decision issue'):
            ws.decide(db, 'p', **args, issue=invalid)
    assert head(db) == args['parent']
    receipt = ws.decide(db, 'p', **args)
    assert 'issue' not in ws.view(db, 'p')['decisions'][w['id']]
    assert ws.decide(db, 'p', **args, issue=None) == receipt
    with pytest.raises(ValueError, match='stale review'):
        ws.decide(db, 'p', **args, issue='missing_evidence')
    assert head(db) == receipt


@pytest.mark.parametrize('outcome,text', [('adopt', 'edited finding'), ('maintain', 'A')])
def test_downstream_uses_public_decision_and_rechecks_it(db, outcome, text):
    w = work(db, task(db))
    decide(db, w, outcome, **({'text': text} if outcome == 'adopt' else {}))
    def dependent():
        return task(db, 'method', 'b', ('a', 'b'), after=w['id'])
    packet = dependent()
    assert packet['upstream']['proposal'] == text
    child = work(db, packet)
    replacement = work(db, task(db, 'method'))
    decide(db, replacement, 'adopt', text='replacement')
    before = head(db)
    with pytest.raises(ValueError):
        dependent()
    for action in ('adopt', 'maintain'):
        with pytest.raises(ValueError):
            decide(db, child, action, **({'text': 'stale'} if action == 'adopt' else {}))
    assert head(db) == before


def test_no_new_evidence_and_no_cross_scope_previous(db):
    p = task(db, refs=('a', 'private'))
    w = work(db, p)
    decide(db, w, 'defer')
    same = task(db, refs=('a', 'private'))
    assert same['existing_work_id'] == w['id']
    before = head(db)
    assert work(db, same) == w
    with pytest.raises(ValueError):
        work(db, same, 'paraphrased')
    assert not task(db)['previous']
    assert head(db) == before


def test_corrected_previous_discloses_only_visible_revision_metadata(db):
    refs = ('a', 'b', 'private')
    original = work(db, task(db, refs=refs, context=['b']))
    for value in ('replacement', 'private data'):
        ws.correct_source(db, 'p', parent=head(db), ref='private', value=value, reason='correct')
    packet = task(db, refs=refs, context=['b'])
    assert packet['previous'] == [dict(id=original['id'], status='ok', stale=True,
                                       corrected_refs=['private'])]
    assert not task(db, refs=('a', 'b'), context=['b'])['previous']
    assert not task(db, refs=refs)['previous']
    assert not task(db, role='method', refs=refs, context=['b'])['previous']
    assert not task(db, target='b', refs=refs, context=['b'])['previous']
    assert work(db, packet, 'rechecked')['id'] != original['id']


def test_corrected_previous_requires_same_visible_upstream(db):
    parent = work(db, task(db))
    decide(db, parent, 'maintain')
    refs = ('a', 'b')
    child = work(db, task(db, 'method', 'b', refs, after=parent['id']))
    ws.correct_source(db, 'p', parent=head(db), ref='b', value='updated', reason='correct')
    assert task(db, 'method', 'b', refs, after=parent['id'])['previous'] == [
        dict(id=child['id'], status='ok', stale=True, corrected_refs=['b'])]
    assert not task(db, 'method', 'b', refs)['previous']
    with pytest.raises(ValueError, match='out-of-scope prerequisite'):
        task(db, 'method', 'b', ('b',), after=parent['id'])


def test_source_aba_and_context_invalidate_maintain(db):
    p = task(db, refs=('a', 'private', 'user'), context=['user'])
    w = work(db, p)
    for v in ('changed', 'private data'):
        ws.correct_source(db, 'p', parent=head(db), ref='private', value=v, reason='update')
    with pytest.raises(ValueError):
        decide(db, w, 'maintain')
    fresh = work(db, task(db, refs=('a', 'private', 'user'), context=['user']))
    ws.clarify(db, 'p', parent=head(db), target='user', answer='new', ref='turn2', affected=[])
    with pytest.raises(ValueError):
        decide(db, fresh, 'maintain')


def test_replay_returns_original_event_and_old_user_source_is_immutable(db):
    w = work(db, task(db))
    parent = head(db)
    decision = decide(db, w, 'maintain')
    clarification = dict(parent=decision, target='user', answer='new', ref='turn2', affected=['a'])
    user_receipt = ws.clarify(db, 'p', **clarification)
    latest = ws.correct_source(db, 'p', parent=user_receipt, ref='b', value='B2', reason='update')
    assert ws.clarify(db, 'p', **clarification) == user_receipt
    assert ws.decide(db, 'p', parent=parent, work_id=w['id'], outcome='maintain',
                     reason='reviewed') == decision
    with pytest.raises(ValueError):
        ws.correct_source(db, 'p', parent=latest, ref='user', value='overwrite', reason='bad')
    assert head(db) == latest


def test_adopted_dependency_reopens_only_affected_items(db):
    w = work(db, task(db))
    decide(db, w, 'maintain')
    child = work(db, task(db, 'method', 'b', ('a', 'b'), after=w['id']))
    decide(db, child, 'adopt', text='combined finding')
    before = ws.view(db, 'p')
    new = work(db, task(db, 'method'))
    decide(db, new, 'adopt', text='updated public finding')
    after = ws.view(db, 'p')
    assert after['items']['b']['needs_review']
    assert after['items']['user'] == before['items']['user']
    with pytest.raises(ValueError):
        task(db, refs=('a','b'), context=['b'])


def test_two_connections_reject_stale_parent_and_replay_original_decision(db):
    uri = 'file:workspace-cas?mode=memory&cache=shared'
    with closing(sqlite3.connect(uri, uri=True)) as first, closing(sqlite3.connect(uri, uri=True)) as second:
        db.commit()
        db.backup(first)
        w = work(first, task(first))
        first.commit()
        parent = head(second)
        args = dict(parent=parent, work_id=w['id'], outcome='maintain', reason='checked')
        original = ws.decide(first, 'p', **args)
        first.commit()
        with pytest.raises(ValueError):
            ws.correct_source(second, 'p', parent=parent, ref='b', value='B2', reason='update')
        last = ws.correct_source(second, 'p', parent=original, ref='b', value='B2', reason='update')
        second.commit()
        assert ws.decide(first, 'p', **args) == original
        assert head(first) == last


def test_attachment_invalidates_adopted_dependency_chain_only(db):
    sources = {k: k.upper() for k in ('a', 'b', 'c', 'separate')}
    items = {k: dict(kind='open', text=v, refs=[k]) for k,v in sources.items()}
    ws.seed(db, 'chain', 'v1', 'question', sources, items)
    for target, parent in [('b', 'a'), ('c', 'b'), ('separate', None)]:
        context = [parent] if parent else []
        packet = ws.task(db, 'chain', 'method', target, [target, *context], 'review', context=context)
        w = work(db, packet)
        ws.decide(db, 'chain', parent=ws.view(db, 'chain')['head'], work_id=w['id'],
                  outcome='adopt', text='checked ' + target, reason='reviewed')
    before = ws.view(db, 'chain')
    args = dict(parent=before['head'], ref='E1', value='new evidence', targets=['a'], reason='arrived')
    receipt = ws.attach_source(db, 'chain', **args)
    after = ws.view(db, 'chain')
    assert after['items']['a']['refs'] == ['E1', 'a']
    for key in ('a', 'b', 'c'):
        assert after['items'][key]['needs_review'] and after['items'][key]['revision'] == receipt
    for key in ('b', 'c'):
        assert after['items'][key]['refs'] == before['items'][key]['refs']
    assert after['items']['separate'] == before['items']['separate']
    assert ws.attach_source(db, 'chain', **args) == receipt
    assert ws.view(db, 'chain') == after
