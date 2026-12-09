"""Typed model releases use the original chain and durable send guards."""
from copy import deepcopy
import getpass
import json
from types import SimpleNamespace

import pytest

from app.research_lab import chain_budget, model_access, team_model_authorization as auth
from app.research_lab.planning import seal
from test_team_model_authorization import ROUTE, env, issue, make_chain

PACKET = [{'role': 'user', 'content': 'Synthetic acceptance question only.'}]


def set_clock(monkeypatch, now):
    clock = SimpleNamespace(time=lambda: now)
    for module in (chain_budget, auth, model_access):
        monkeypatch.setattr(module, 'time', clock)


class FixedProtocol:
    prompt = 'Fixed engineering reply'

    def __init__(self, purpose, on_send):
        self.protocol_id = self.purpose = purpose
        self.on_send = on_send

    def send(self, route, packet, output, *, before_send):
        return self.on_send(packet, before_send)

    packet_hash = staticmethod(seal)
    messages = staticmethod(list)
    parse_response = staticmethod(lambda content, packet: json.loads(content))


def access(env, chain, send, purpose='precompute_team:data'):
    return model_access.ModelAccess(env.ws, ROUTE, protocol=FixedProtocol(purpose, send),
                                    live_enabled=True, chain_id=chain, round_number=1)


def authorize(provider, project, **kwargs):
    params = dict(approved_by=getpass.getuser(), max_calls=1, max_tokens=None, max_cost_micros=None,
                  output_tokens=None, live_authorized=True, external_allowed=True)
    return provider.authorize(project, PACKET, **dict(params, **kwargs))


def denied(*args, **kwargs):
    pytest.fail('the provider must not have started')


def fixed_reply():
    return dict(content='{"status":"ready"}', finish_reason='stop', http_status=200)


def snapshot(env, table):
    with env.ws.connection(readonly=True) as db:
        return [tuple(row) for row in db.execute('SELECT * FROM '+table)]


def issue_after_expiry(env, monkeypatch):
    chain, project, review, request = make_chain(env, duration='continuous_same_scope')
    original_deadline = chain_budget.project_status(env.ws.root, project)['chain']['expires_at']
    set_clock(monkeypatch, original_deadline+1)
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        consent = auth.record_owner_consent(db, chain, project, request=request, route=ROUTE)
        version = issue(db, chain, project, review, consent)
    return chain, project, review, consent, version


def test_expired_chain_uses_typed_version_for_durable_reservation_and_send(env, monkeypatch):
    chain, project, review, consent, version = issue_after_expiry(env, monkeypatch)
    original = snapshot(env, 'research_chains')
    calls = []

    def send(packet, before_send):
        before_send()
        assert len(snapshot(env, 'chain_model_links')) == 1
        assert json.loads(snapshot(env, 'model_receipts')[0][-1])['status'] == 'unknown'
        calls.append(deepcopy(packet))
        return fixed_reply()

    provider = access(env, chain, send)
    grant_id = authorize(provider, project, review_version=review, model_authorization_binding=version['binding'])
    stored = json.loads(snapshot(env, 'model_grants')[0][1])
    assert stored['authorization_protocol'] == auth.PROTOCOL
    assert stored['model_authorization_binding'] == version['binding']
    assert stored['review_version'] == review and stored['expires_at'] == version['event']['expires_at']
    output = provider.invoke(grant_id, PACKET, 'original-ticket')
    assert output['status'] == 'returned' and calls == [PACKET]
    assert output['usage'] is None
    assert chain_budget.project_status(env.ws.root, project)['chain']['effective_state'] == 'expired'
    set_clock(monkeypatch, stored['expires_at']+1)
    with env.ws.connection(readonly=True) as db:
        assert chain_budget.require_model_grant_version(db, chain, stored, 1, current=False) == version
        with pytest.raises(ValueError, match='version'):
            chain_budget.require_model_grant_version(db, chain, dict(stored, authorization_protocol='old'), 1,
                                                     current=False)
    assert provider.invoke(grant_id, PACKET, 'original-ticket') == output
    assert calls == [PACKET] and snapshot(env, 'research_chains') == original
    assert snapshot(env, 'chain_compute_links') == []


def test_versioned_chain_cannot_authorize_untyped_or_substituted_permissions(env, monkeypatch):
    chain, project, review, _, version = issue_after_expiry(env, monkeypatch)
    provider = access(env, chain, denied)
    with pytest.raises(ValueError, match='version'):
        authorize(provider, project)
    for binding, target in (('f'*64, review), (version['binding'], 'f'*64)):
        with pytest.raises(ValueError, match='version|review'):
            authorize(provider, project, model_authorization_binding=binding, review_version=target)
    with pytest.raises(ValueError, match='owner'):
        authorize(provider, project, approved_by='someone else',
                  model_authorization_binding=version['binding'], review_version=review)
    for purpose in ('published_result_review_v1:reviewer', 'formal_compute', 'news'):
        with pytest.raises(ValueError, match='purpose'):
            authorize(access(env, chain, denied, purpose=purpose), project,
                      model_authorization_binding=version['binding'], review_version=review)
    assert snapshot(env, 'model_grants') == []


@pytest.mark.parametrize('moment', ['before-reserve', 'before-send', 'during-provider-guard'])
def test_withdrawal_prevents_network_at_both_model_gates(env, monkeypatch, moment):
    chain, project, review, consent, version = issue_after_expiry(env, monkeypatch)
    original = snapshot(env, 'research_chains')

    def withdraw():
        with env.ws.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            auth.revoke_model_consent(db, chain, project, consent_binding=consent['binding'])

    def send(packet, before_send):
        assert moment != 'before-reserve'
        if moment == 'before-send':
            withdraw()
        before_send()
        pytest.fail('the provider must not have started')

    provider = access(env, chain, send)
    if moment == 'during-provider-guard':
        # Reservation already has its own local guard. Only the full
        # projection immediately before transport observes this withdrawal.
        provider.reservation_guard = lambda conn, grant: None
        provider.guard = lambda grant: withdraw()
    grant_id = authorize(provider, project, review_version=review, model_authorization_binding=version['binding'])
    if moment == 'before-reserve':
        withdraw()
        with pytest.raises(ValueError, match='revoked'):
            provider.invoke(grant_id, PACKET, 'original-ticket')
        assert snapshot(env, 'chain_model_links') == []
    else:
        result = provider.invoke(grant_id, PACKET, 'original-ticket')
        assert result['status'] == 'unknown' and result['error_type'] == 'ValueError'
        assert len(snapshot(env, 'chain_model_links')) == 1
    assert snapshot(env, 'research_chains') == original


def test_legacy_receipt_keeps_its_original_grant_after_native_consent_is_recorded(env, monkeypatch):
    chain, project, review, request = make_chain(env, duration='continuous_same_scope')
    calls = []

    def send(packet, before_send):
        before_send()
        calls.append(packet)
        return fixed_reply()

    provider = access(env, chain, send)
    grant_id = authorize(provider, project)
    unopened = authorize(provider, project)
    first = provider.invoke(grant_id, PACKET, 'legacy-ticket')
    old_grants = snapshot(env, 'model_grants')
    assert all('authorization_protocol' not in json.loads(row[1]) for row in old_grants)
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        auth.record_owner_consent(db, chain, project, request=request, route=ROUTE)
    deadline = chain_budget.project_status(env.ws.root, project)['chain']['expires_at']
    set_clock(monkeypatch, deadline+1)
    with env.ws.connection(readonly=True) as db:
        assert chain_budget.require_model_grant_version(db, chain, json.loads(old_grants[0][1]), 1, current=False) is None
    assert provider.invoke(grant_id, PACKET, 'legacy-ticket') == first
    with pytest.raises(ValueError, match='version'):
        provider.invoke(unopened, PACKET, 'unused-old-grant')
    assert snapshot(env, 'model_grants') == old_grants
    assert len(snapshot(env, 'chain_model_links')) == 1 and calls == [PACKET]
