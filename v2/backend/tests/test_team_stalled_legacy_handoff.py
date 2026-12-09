"""Read-only gate against pinned paid originals; prefixes are engineering projections."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from stalled_owner_fixture import unpack


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path / 'workspace'
    manifest = unpack(root)
    def forbidden(*args, **kwargs):
        raise AssertionError('historical gate must not authorize or send')
    monkeypatch.setattr(transport.ModelAccess, 'authorize', forbidden)
    monkeypatch.setattr(transport.ModelAccess, 'invoke', forbidden)
    monkeypatch.setattr(transport.model_channel, 'send_once', forbidden)
    return root, manifest


def gate(source):
    root, m = source
    path = root / ('team-review-' + m['version'] + '.sqlite')
    with closing(sqlite3.connect(path)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        before = '\n'.join(db.iterdump())
        result = transport._legacy_stalled_handoff(db, root, m['project'], m['version'], m['source'])
        assert '\n'.join(db.iterdump()) == before and db.total_changes == 0
        return result


def prefix(source):
    root, m = source
    with closing(sqlite3.connect(root / ('team-review-' + m['version'] + '.sqlite'))) as db, db:
        db.execute('DELETE FROM specialist_rounds WHERE rowid>?',
                   (m['journal_prefixes']['before_legacy_intake']['keep_through_rowid'],))


def test_original_returned_application_is_settled_without_current_authority(source):
    result = gate(source)
    assert result['settled'] and result['pending'] == []
    assert len(result['legacy_debt']) == 1
    assert result['legacy_debt'][0]['model_status'] == 'returned'


def test_actual_returned_before_intake_blocks_new_owner(source):
    prefix(source)
    result = gate(source)
    assert not result['settled']
    assert [item['reason'] for item in result['pending']] == ['returned_unintaken']
    assert result['legacy_debt'][0]['status'] == 'claimed'


def test_fixed_unknown_ledger_never_becomes_an_unattempted_claim(source):
    # Explicit copied-ledger simulation, not a natural transport incident.
    prefix(source)
    root, m = source
    with closing(sqlite3.connect(root / 'metadata.sqlite')) as db, db:
        row = db.execute('SELECT result FROM model_receipts WHERE request_key=?', (m['legacy_ticket'],)).fetchone()
        raw = json.loads(row[0]); raw['status'] = 'unknown'
        db.execute('UPDATE model_receipts SET result=? WHERE request_key=?', (json.dumps(raw), m['legacy_ticket']))
    result = gate(source)
    assert not result['settled']
    assert 'original_receipt_unknown' in [item['reason'] for item in result['pending']]
    assert result['legacy_debt'][0]['model_status'] == 'unknown'


def test_settled_one_call_grant_does_not_wait_for_revoke_or_ttl(source, monkeypatch):
    # Recreate only the revoke-after-return window in the copied accounting row.
    root, m = source
    with closing(sqlite3.connect(root / 'metadata.sqlite')) as db, db:
        grant_id, = db.execute('SELECT grant_id FROM model_receipts WHERE request_key=?', (m['legacy_ticket'],)).fetchone()
        document, = db.execute('SELECT document FROM model_grants WHERE grant_id=?', (grant_id,)).fetchone()
        grant = json.loads(document)
        assert grant['max_calls'] == 1
        db.execute('UPDATE model_grants SET revoked=0 WHERE grant_id=?', (grant_id,))
    monkeypatch.setattr(transport.time, 'time', lambda: grant['expires_at'] - 1)
    result = gate(source)
    assert result['settled'] and result['pending'] == []
    prefix(source)
    result = gate(source)
    assert [item['reason'] for item in result['pending']] == ['returned_unintaken']
    # An unconsumed live grant still blocks; no new grant or call is made here.
    with closing(sqlite3.connect(root / 'metadata.sqlite')) as db, db:
        db.execute('DELETE FROM model_receipts WHERE grant_id=?', (grant_id,))
        db.execute('DELETE FROM chain_model_links WHERE grant_id=?', (grant_id,))
    result = gate(source)
    assert [item['reason'] for item in result['pending']] == ['active_grant']
    assert result['legacy_debt'][0]['model_status'] == 'unattempted'
