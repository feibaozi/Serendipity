"""Read-only first-send classification; copied accounting vectors are engineering tests."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_tools as tools
from app.research_lab.planning import canonical, seal
from test_team_dispatched_role_resume import env, lead_start, initial_owner, dispatched_role, ledger


def test_role_unattempted_uses_all_ticket_receipts_and_links_without_sending(dispatched_role, monkeypatch):
    s = dispatched_role
    packet = s['role_packet']
    ticket = transport.task_ticket(s['project'], s['version'], packet)
    wire = tools.messages('data', packet)
    provider = s['provider']
    proof = dict(protocol='unreserved_role_transport_v1', request_binding=packet['binding'],
                 ticket=ticket, wire_hash=seal(wire))

    def recovery_unreserved(value=proof):
        with s['workspace'].connection(readonly=True) as db:
            return transport._verify_unreserved_role_recovery(db, s['project'], s['version'], packet, value)

    def forbidden(*args, **kwargs):
        raise AssertionError('first-send classification must be read only')
    monkeypatch.setattr(transport.ModelAccess, 'authorize', forbidden)
    monkeypatch.setattr(transport.ModelAccess, 'invoke', forbidden)
    monkeypatch.setattr(transport.model_channel, 'send_once', forbidden)

    original = ledger(s)
    assert provider.role_unattempted('data', ticket, packet) is True
    assert recovery_unreserved() is True
    with pytest.raises(ValueError, match='original request'):
        recovery_unreserved(dict(proof, wire_hash='0' * 64))
    assert ledger(s) == original and s['resume_calls'] == []
    # Authorize-only is not a transport attempt: ModelAccess must persist its
    # receipt and chain link before executing even the fixed supplier.
    original_grant = json.loads(original['model_grants'][0]['document'])
    grant = dict(original_grant, grant_id='fixed-unused-role-grant', packet_hash=seal(wire),
                 purpose='precompute_team:data', protocol_id='precompute_team:data')
    with closing(sqlite3.connect(s['root'] / 'metadata.sqlite')) as db, db:
        db.execute('INSERT INTO model_grants VALUES (?,?,0)', (grant['grant_id'], canonical(grant)))
    unused = ledger(s)
    assert provider.role_unattempted('data', ticket, packet) is True
    assert ledger(s) == unused

    # Explicit malformed/orphan bookkeeping vectors, not natural incidents.
    # Any reserved receipt blocks a first send even if its link is absent.
    for status in ('unknown', 'rejected', 'returned'):
        with closing(sqlite3.connect(s['root'] / 'metadata.sqlite')) as db, db:
            db.execute('INSERT INTO model_receipts VALUES (?,?,?,?,?,?)',
                       (grant['grant_id'], ticket, 0, 0, canonical(wire), canonical(dict(status=status))))
        before = ledger(s)
        assert provider.role_unattempted('data', ticket, packet) is False
        assert recovery_unreserved() is False
        assert ledger(s) == before
        with closing(sqlite3.connect(s['root'] / 'metadata.sqlite')) as db, db:
            db.execute('DELETE FROM model_receipts WHERE grant_id=?', (grant['grant_id'],))
    # A link whose receipt is missing is not permission to send again either.
    with closing(sqlite3.connect(s['root'] / 'metadata.sqlite')) as db, db:
        db.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,?)',
                   (s['chain'], grant['grant_id'], ticket, s['project'], 1))
    before = ledger(s)
    assert provider.role_unattempted('data', ticket, packet) is False
    assert recovery_unreserved() is False
    assert ledger(s) == before and s['resume_calls'] == []


def test_role_unattempted_rejects_a_ticket_or_packet_not_from_the_real_dispatch(dispatched_role):
    s = dispatched_role
    packet = s['role_packet']
    ticket = transport.task_ticket(s['project'], s['version'], packet)
    before = ledger(s)
    with pytest.raises(ValueError, match='ticket'):
        s['provider'].role_unattempted('data', '0' * 64, packet)
    forged = deepcopy(packet)
    forged['goal'] = 'a caller supplied goal cannot replace the dispatched input'
    with pytest.raises(ValueError):
        s['provider'].role_unattempted('data', transport.task_ticket(s['project'], s['version'], forged), forged)
    assert ledger(s) == before and s['resume_calls'] == []
