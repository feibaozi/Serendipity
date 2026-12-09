"""Each new grant receives its own technical lifetime under the same user consent."""
import json

import pytest

from app.research_lab import team_model_authorization as auth, chain_budget
from test_team_model_authorization import env, make_chain, issue, check, ROUTE
from test_team_versioned_model_access import access, authorize, set_clock, PACKET, fixed_reply, snapshot


def test_new_grant_does_not_inherit_nearly_expired_shared_lease(env, monkeypatch):
    chain, project, review, request = make_chain(env, duration='continuous_same_scope')
    now = chain_budget.project_status(env.ws.root, project)['chain']['expires_at'] + 1
    set_clock(monkeypatch, now)
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        consent = auth.record_owner_consent(db, chain, project, request=request, route=ROUTE)
        first = issue(db, chain, project, review, consent)
    calls = []
    def send(packet, before_send):
        before_send()
        calls.append(packet)
        return fixed_reply()
    provider = access(env, chain, send)
    first_grant = authorize(provider, project, review_version=review,
                            model_authorization_binding=first['binding'])
    set_clock(monkeypatch, now + 19)
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        second = issue(db, chain, project, review, consent, first['binding'])
        assert second['binding'] != first['binding']
        assert second['event']['expires_at'] == now + 39
        assert check(db, chain, project, review, first) == first
        assert check(db, chain, project, review, second) == second
    second_grant = authorize(provider, project, review_version=review,
                             model_authorization_binding=second['binding'])
    grants = {row[0]: json.loads(row[1]) for row in snapshot(env, 'model_grants')}
    assert grants[first_grant]['expires_at'] == now + 20
    assert grants[second_grant]['expires_at'] == now + 39
    first_result = provider.invoke(first_grant, PACKET, 'first-original-request')
    second_result = provider.invoke(second_grant, PACKET, 'second-original-request')
    assert first_result['status'] == second_result['status'] == 'returned'
    assert len(calls) == 2
    assert provider.invoke(first_grant, PACKET, 'first-original-request') == first_result
    assert len(calls) == 2
    assert snapshot(env, 'chain_compute_links') == []


def test_same_instant_new_leases_are_distinct_without_invalidating_older_versions(env, monkeypatch):
    chain, project, review, request = make_chain(env, duration='continuous_same_scope')
    now = chain_budget.project_status(env.ws.root, project)['chain']['expires_at'] + 1
    set_clock(monkeypatch, now)
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        consent = auth.record_owner_consent(db, chain, project, request=request, route=ROUTE)
        first = issue(db, chain, project, review, consent)
        second = issue(db, chain, project, review, consent, first['binding'])
        assert second['event']['previous_binding'] == first['binding']
        assert second['binding'] != first['binding']
        assert first['event']['expires_at'] == second['event']['expires_at'] == now + 20
        assert check(db, chain, project, review, first) == first
        with pytest.raises(ValueError, match='head'):
            issue(db, chain, project, review, consent, first['binding'])
        auth.revoke_model_consent(db, chain, project, consent_binding=consent['binding'])
        for version in (first, second):
            with pytest.raises(ValueError, match='revoked'):
                check(db, chain, project, review, version)
            assert check(db, chain, project, review, version, current=False) == version


def test_every_fresh_lease_remains_clipped_to_the_user_deadline(env, monkeypatch):
    chain, project, review, request = make_chain(env)
    cutoff = chain_budget.project_status(env.ws.root, project)['chain']['expires_at']
    set_clock(monkeypatch, cutoff - 10)
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        consent = auth.record_owner_consent(db, chain, project, request=request, route=ROUTE)
        first = issue(db, chain, project, review, consent)
        set_clock(monkeypatch, cutoff - 1)
        second = issue(db, chain, project, review, consent, first['binding'])
        assert first['binding'] != second['binding']
        assert first['event']['expires_at'] == second['event']['expires_at'] == cutoff
        set_clock(monkeypatch, cutoff + 1)
        with pytest.raises(ValueError, match='deadline'):
            issue(db, chain, project, review, consent, second['binding'])
        assert check(db, chain, project, review, first, current=False) == first
