from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3

import pytest

from app.api import research_team_actions as actions, research_team_followup as follow
from app.research_lab import team_dispatch, team_workspace
from test_research_lab_data_registration import e
from test_research_team_actions import saved_round


def setup_task(e, step):
    project, scope, materials = saved_round(e, step)
    decision = actions.apply_summary(e.f, project, **scope)['decision']
    scope.update(expected_decision=decision['binding'])
    return (e.ws.root, project), scope, decision, materials


@pytest.mark.parametrize('step,role,ref', [('ask_user', 'method', 'user_answer'),
                                            ('wait_material', 'data', 'dataset')])
def test_only_new_authorized_branch_is_reviewed(e, step, role, ref):
    args, scope, decision, materials = setup_task(e, step)
    submit = lambda value: actions.submit_supplement(*args, **scope, branch=role, ref=ref, value=value)
    unchanged = materials.get(ref, decision['question'])
    assert submit(unchanged)['state'] == 'unchanged'
    assert follow.next_work(*args, **scope) == []
    run = lambda ticket, reviewer: follow.advance(*args, **scope, ticket=ticket, local_review=reviewer)
    never = lambda *a: pytest.fail('unexpected review')
    with pytest.raises(ValueError, match='ticket'):
        run(decision['binding'], never)

    resume = submit('Use complete calendar days.')['resume']
    task, = follow.next_work(*args, **scope)
    ticket = task['ticket']
    assert run(ticket, never)['state'] == 'awaiting_authorization'
    with pytest.raises(ValueError, match='ticket'):
        follow.authorize_local(*args, **scope, ticket=resume)
    assert follow.authorize_local(*args, **scope, ticket=ticket)['state'] == 'ready'
    calls = []

    def reviewer(branch, key, packet):
        calls.append(branch)
        assert branch == role and key == ticket
        assert packet['prior_work'] == decision['branches'][role]['work_id']
        assert packet['prior_reply'] and packet['resume'] == resume
        assert packet['ref'] == ref and packet['value'] == 'Use complete calendar days.'
        assert not packet['external_allowed'] and not packet['authorized_to_execute']
        return dict(outcome='revise', reason='Recheck coverage using complete days.', ref=ref)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: run(ticket, reviewer), range(2)))
    assert calls == [role]
    returned, = follow.next_work(*args, **scope)
    assert returned == run(ticket, never)
    assert returned['state'] == 'returned' and returned['receipt'] and returned['reply']['ref'] == ref
    assert submit('Use complete calendar days.') == dict(state='already_consumed', resume=resume)
    restored = actions.apply_summary(e.f, args[1], expected_version=scope['expected_version'],
                                     expected_summary=scope['expected_summary'])['decision']
    assert restored['branches'] == decision['branches']


@pytest.mark.parametrize('failure', ['interrupted', 'wrong_ref', 'other_consumer'])
def test_no_replay_or_cross_scope_receipt(e, failure):
    args, scope, _, _ = setup_task(e, 'ask_user')
    pending = actions.submit_supplement(*args, **scope, branch='method', ref='user_answer', value='Per day.')
    task, = follow.next_work(*args, **scope)
    follow.authorize_local(*args, **scope, ticket=task['ticket'])
    def run(fn):
        return follow.advance(*args, **scope, ticket=task['ticket'], local_review=fn)
    def review(*_):
        if failure == 'interrupted':
            raise TimeoutError()
        return dict(outcome='maintain', reason='Different source.', ref='other')
    if failure == 'other_consumer':
        actions.consume_resume(*args, **scope, branch='method', expected_resume=pending['resume'])
        expected = 'consumed_elsewhere'
    else:
        with pytest.raises(TimeoutError if failure == 'interrupted' else ValueError):
            run(review)
        expected = 'claimed'
    assert run(lambda *_: pytest.fail('unexpected replay'))['state'] == expected


def test_authorized_task_is_invalidated_by_late_source_change(e):
    args, scope, _, _ = setup_task(e, 'wait_material')
    actions.submit_supplement(*args, **scope, branch='data', ref='dataset', value='Corrected units.')
    task, = follow.next_work(*args, **scope)
    follow.authorize_local(*args, **scope, ticket=task['ticket'])
    _, _, version, path = actions.context(*args)
    with closing(sqlite3.connect(path)) as db, db:
        book = team_dispatch.status(db, version)['notebook']
        team_workspace.correct_source(db, book, parent=team_workspace.view(db, book)['head'],
                                      ref='dataset', value='Different metadata.', reason='Late edit.')
    with pytest.raises(ValueError, match='current committed summary'):
        follow.advance(*args, **scope, ticket=task['ticket'], local_review=lambda *_: pytest.fail('stale task'))


@pytest.mark.parametrize('cut,expected', [('prepare_write', 'ready'), ('before_claim', 'prepared'),
                                          ('after_claim', 'claimed')])
def test_poll_recovers_only_provably_unsent_work(e, monkeypatch, cut, expected):
    args, scope, _, _ = setup_task(e, 'ask_user')
    calls = []
    def reviewer(branch, ticket, packet):
        calls.append(ticket)
        return dict(outcome='maintain', reason='Clarification consistent.', ref=packet['ref'])
    def tick():
        return follow.consume_next(*args, **scope, local_review=reviewer)
    assert tick() is None
    actions.submit_supplement(*args, **scope, branch='method', ref='user_answer', value='Per day.')
    assert tick() is None
    task, = follow.next_work(*args, **scope)
    follow.authorize_local(*args, **scope, ticket=task['ticket'])
    append, transition = follow.team_disposition._append, follow._transition
    def interrupted_append(db, subject, rows, event):
        binding = append(db, subject, rows, event)
        if cut == 'prepare_write' and event['op'] == 'prepared':
            raise InterruptedError()
        return binding
    def interrupted_transition(*a, **kw):
        if cut == 'before_claim' and kw['new'] == 'claimed':
            raise InterruptedError()
        result = transition(*a, **kw)
        if cut == 'after_claim' and kw['new'] == 'claimed':
            raise InterruptedError()
        return result
    with monkeypatch.context() as patch:
        patch.setattr(follow.team_disposition, '_append', interrupted_append)
        patch.setattr(follow, '_transition', interrupted_transition)
        with pytest.raises(InterruptedError):
            tick()
    snapshot, = follow.next_work(*args, **scope)
    assert snapshot['state'] == expected and calls == []
    result = tick()
    if expected == 'claimed':
        assert result is None and calls == []
    else:
        assert result['state'] == 'returned' and calls == [task['ticket']]
    assert tick() is None


def test_claim_with_untouched_resume_can_be_consumed(e):
    args, scope, _, _ = setup_task(e, 'ask_user')
    actions.submit_supplement(*args, **scope, branch='method', ref='user_answer', value='Per day.')
    task, = follow.next_work(*args, **scope)
    follow.authorize_local(*args, **scope, ticket=task['ticket'])
    with actions._current(*args, scope['expected_version'], scope['expected_summary']) as (db, _):
        subject = ['team_followup', task['ticket']]
        rows = follow.specialist_rounds.history(db, subject)
        follow.team_disposition._append(db, subject, rows, dict(op='claimed'))
    result = follow.consume_next(*args, **scope, local_review=lambda *a: dict(
        outcome='maintain', reason='Confirmed.', ref='user_answer'))
    assert result['state'] == 'returned' and result['ticket'] == task['ticket']


@pytest.mark.parametrize('case', ['adopt', 'maintain', 'unresolved', 'foreign', 'execute', 'interrupted'])
def test_specialist_hands_real_receipt_to_separately_authorized_lead(e, case):
    role, ref, step = ('data', 'dataset', 'wait_material') if case == 'maintain' else (
        'method', 'user_answer', 'ask_user')
    sibling = 'method' if role == 'data' else 'data'
    args, scope, decision, _ = setup_task(e, step)
    actions.submit_supplement(*args, **scope, branch=role, ref=ref, value='Per day.')
    task, = follow.next_work(*args, **scope)
    assert task['lead'] is None
    with actions._current(*args, scope['expected_version'], scope['expected_summary']) as (_, saved):
        original = {i['role']: i for i in saved['evidence']['items']}
    follow.authorize_local(*args, **scope, ticket=task['ticket'])
    branch = follow.advance(*args, **scope, ticket=task['ticket'], local_review=lambda *_: dict(
        outcome='revise', reason='Compare complete days only.', ref=ref))
    lead = branch['lead']
    assert lead['state'] == 'awaiting_authorization' and not lead['receipt']
    assert lead['ticket'] != branch['ticket']
    calls = []
    def reviewer(recipient, ticket, packet):
        calls.append(recipient)
        assert recipient == 'lead' and ticket == lead['ticket']
        assert packet['question'] == decision['question'] and packet['prior_summary'] == saved['summary']
        assert packet['branches'][sibling] == original[sibling]
        changed = dict(packet['branches'][role])
        update = changed.pop('followup')
        assert changed == original[role] and update['receipt'] == branch['receipt']
        assert update['reply'] == branch['reply'] and update['value'] == 'Per day.'
        assert not packet['authorized_to_execute'] and not packet['external_allowed']
        if case == 'interrupted':
            raise TimeoutError()
        return dict(specialist_receipt='other' if case == 'foreign' else branch['receipt'],
                    next_step={'execute':'execute', 'maintain':'recommend_plan_review'}.get(case, 'wait_material'),
                    outcome=case if case in ('adopt', 'maintain') else 'unresolved', reason='Daily unit reviewed.')
    tick = lambda: follow.consume_next(*args, **scope, local_review=reviewer)
    assert tick() is None
    follow.authorize_local(*args, **scope, ticket=lead['ticket'])
    if case in ('adopt', 'maintain', 'unresolved'):
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: tick(), range(2)))
    else:
        with pytest.raises(TimeoutError if case == 'interrupted' else ValueError):
            tick()
    assert tick() is None and calls == ['lead']
    stored, = follow.next_work(*args, **scope)
    assert stored['receipt'] == branch['receipt'] and stored['reply'] == branch['reply']
    result = stored['lead']
    if case in ('adopt', 'maintain', 'unresolved'):
        assert result['receipt'] and result['receipt'] != stored['receipt']
        assert result['reply']['outcome'] == case and result['reply']['specialist_receipt'] == stored['receipt']
    else:
        assert result['state'] == 'claimed' and result['receipt'] is None
    with e.ws.connection(readonly=True) as db:
        for table in ('flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts', 'model_receipts'):
            assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0
