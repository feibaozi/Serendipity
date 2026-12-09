"""Narrow wiring checks; actual paid helper chain is covered separately."""
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_dispatch_summary as summary


@pytest.mark.parametrize('slot', ['tool_method', 'method_harness', 'repair_method'])
def test_peer_answer_preserves_operation_context_and_rejections(monkeypatch, slot):
    reply = {'refs': ['catalog'], 'finding': 'Bound opinion.'}
    producer = dict(slot=slot, ticket='paid', wire_hash='wire', tool_turn=0, sdk_step=0)
    sent = dict(op='dispatch', task_id='helper', role='method', task={'id': 'actual'},
                request=dict(kind='assistance', binding='request'))
    work = dict(packet=sent['task'], raw=dict(receipt=dict(raw=reply), producer=producer))
    request = dict(request_id='peer-request', answer=dict(task_id='helper', binding='request', work_id='work', reply=reply))
    monkeypatch.setattr(transport.team_dispatch, '_history', lambda *a: [dict(event=sent)])
    monkeypatch.setattr(transport.team_dispatch, 'status', lambda *a: dict(notebook='notebook'))
    monkeypatch.setattr(transport.team_dispatch.ws, 'view', lambda *a: dict(work={'work': work}))
    seen = []
    fail = [False]
    def leaf(*args, visiting, owner_memo, scope_memo):
        seen.append((visiting, owner_memo, scope_memo))
        if fail[0]:
            raise ValueError('changed exact paid source')
        return producer
    for name in ('_verify_helper_action_origin', '_verify_peer_revision_origin',
                 '_confirm_tool_completion', '_confirm_method_harness_completion', '_verify_role_repair_completion'):
        monkeypatch.setattr(transport, name, leaf)
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE evidence(value TEXT)')
        db.commit()
        db.execute('BEGIN')
        with summary.proof_scope(db):
            owner_memo = transport._owner_history_memo(db, 'fixture-root', None)
            scope_memo = {}
            visiting = frozenset({'actual-ancestor'})
            transport._verify_peer_answer(db, 'fixture-root', 'project', 'v', 'chain', request,
                visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            assert len(seen) == 3
            assert all(v is visiting and o is owner_memo and s is scope_memo for v, o, s in seen)
            fail[0] = True
            with pytest.raises(ValueError, match='changed exact paid source'):
                transport._verify_peer_answer(db, 'fixture-root', 'different-project', 'v', 'chain', request,
                    visiting=visiting, owner_memo=owner_memo, scope_memo=scope_memo)
            db.execute("INSERT INTO evidence VALUES ('changed')")
            after_write = transport._owner_history_memo(db, 'fixture-root', owner_memo)
            assert after_write is not owner_memo
        db.rollback()
        db.execute('BEGIN')
        with summary.proof_scope(db):
            assert transport._owner_history_memo(db, 'fixture-root', None) is not owner_memo


def test_completed_peer_proof_is_owned_versioned_and_never_caches_failure(monkeypatch):
    reply = dict(status='unknown', finding='A returned but uncertain opinion.', refs=['catalog'])
    producer = dict(slot='repair_data', ticket='paid', wire_hash='wire')
    request = dict(request_id='peer-request', answer=dict(task_id='helper', binding='bound', work_id='work', reply=reply))
    sent = dict(op='dispatch', task_id='helper', role='data', task={'id': 'actual'}, request=dict(kind='assistance', binding='bound'))
    work = dict(packet=sent['task'], raw=dict(receipt=dict(raw=reply), producer=producer))
    monkeypatch.setattr(transport.team_dispatch, '_history', lambda *a: [dict(event=sent)])
    monkeypatch.setattr(transport.team_dispatch, 'status', lambda *a: dict(notebook='notebook'))
    monkeypatch.setattr(transport.team_dispatch.ws, 'view', lambda *a: dict(work={'work': work}))
    monkeypatch.setattr(transport, '_verify_helper_action_origin', lambda *a, **k: None)
    monkeypatch.setattr(transport, '_verify_peer_revision_origin', lambda *a, **k: None)
    calls = []
    rejected = [False]
    def paid(*args, **kwargs):
        calls.append(kwargs)
        if rejected[0]:
            raise ValueError('unproven or unknown original transport')
    monkeypatch.setattr(transport, '_verify_role_repair_completion', paid)
    def check(db, *, value=request, project='project', memo=None, visiting=frozenset()):
        return transport._verify_peer_answer(db, 'fixture-root', project, 'v', 'chain', value,
            owner_memo=memo, visiting=visiting)
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE evidence(value TEXT)')
        db.commit()
        db.execute('BEGIN')
        with summary.proof_scope(db):
            memo = transport._owner_history_memo(db, 'fixture-root', None)
            check(db, memo=memo)
            check(db, memo=memo)
            assert len(calls) == 1
            with pytest.raises(ValueError, match='cyclic peer'):
                check(db, memo=memo, visiting=frozenset({'peer:peer-request'}))
            changed = dict(request, answer=dict(request['answer'], reply=dict(reply, finding='Different reply.')))
            with pytest.raises(ValueError, match='exact actual producing'):
                check(db, value=changed, memo=memo)
            rejected[0] = True
            for _ in range(2):
                with pytest.raises(ValueError, match='unknown original transport'):
                    check(db, project='different-project', memo=memo)
            assert len(calls) == 3
            rejected[0] = False
            db.execute("INSERT INTO evidence VALUES ('changed')")
            check(db, memo=memo)
            assert len(calls) == 4
        db.rollback()
        db.execute('BEGIN')
        with summary.proof_scope(db):
            check(db, memo=memo)
            assert len(calls) == 5
        # An old provided dictionary cannot enable memo outside an owned scope.
        check(db, memo=memo)
        check(db, memo=memo)
        assert len(calls) == 7
