"""Paid-history memo boundaries; leaf lineage is stubbed, full fixture profile is separate."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import specialist_rounds, team_dispatch_summary as summary, team_owner_work as owner
from app.research_lab.planning import seal


@pytest.fixture
def lineage(monkeypatch, tmp_path):
    path = tmp_path / 'journal.sqlite'
    with closing(sqlite3.connect(path)) as db:
        db.execute('CREATE TABLE writes (value INTEGER)')
    packet = dict(project='project', version='version', owner_work_id='owner', binding='step')
    wire = [dict(role='user', content='fixed approved wire')]
    raw = dict(task_progress=dict(summary='fixed local progress'))
    ticket = transport.owner_work_ticket('project', 'version', packet)
    known = dict(packet=packet, status='accepted', raw=raw,
                 producer=dict(slot='owner_work', ticket=ticket, wire_hash=seal(wire)),
                 result_binding='result', safe_errors=None)
    state = dict(lookups=0, transport_returned=True, applied=True)
    monkeypatch.setattr(owner, 'require_known_result', lambda *args: deepcopy(known))
    monkeypatch.setattr(owner, 'require_result', lambda *args: dict(application=dict(kind='task_progress') if state['applied'] else None))
    monkeypatch.setattr(transport, '_owner_work_projection', lambda *args, **kwargs: dict(messages=wire))
    def paid(*args, **kwargs):
        state['lookups'] += 1
        return deepcopy(raw) if state['transport_returned'] else None
    monkeypatch.setattr(transport, '_known_reply', paid)
    def prove(db, root='root', **kwargs):
        return transport._owner_known_step_paid(db, root, 'project', 'version', 'chain', 'owner', 'step', **kwargs)
    return path, state, prove


def test_same_view_merges_lost_helper_memos_and_keeps_cycle_guard(lineage):
    path, state, prove = lineage
    with specialist_rounds.read_snapshot(path) as db:
        first = prove(db, owner_memo={})
        first['raw']['task_progress']['summary'] = 'Caller mutation'
        assert prove(db, owner_memo={})['raw']['task_progress']['summary'] == 'fixed local progress'
        assert state['lookups'] == 1
        with pytest.raises(ValueError, match='cyclic'):
            prove(db, visiting=frozenset({('owner_step', 'owner', 'step')}))
        prove(db, root='different-root')
        assert state['lookups'] == 2
    with specialist_rounds.read_snapshot(path) as db:
        prove(db)
    assert state['lookups'] == 3


def test_failed_or_unknown_paid_reply_is_not_cached(lineage):
    path, state, prove = lineage
    with specialist_rounds.read_snapshot(path) as db:
        state['transport_returned'] = False
        for _ in range(2):
            with pytest.raises(ValueError, match='paid reply'):
                prove(db)
        state['transport_returned'] = True
        prove(db)
        prove(db)
    assert state['lookups'] == 3


def test_unapplied_accepted_result_never_becomes_shared_terminal_proof(lineage):
    path, state, prove = lineage
    state['applied'] = False
    with specialist_rounds.read_snapshot(path) as db:
        prove(db)
        prove(db)
        assert state['lookups'] == 2


def test_write_scope_changes_discard_even_a_supplied_old_memo(lineage):
    path, state, prove = lineage
    with closing(sqlite3.connect(path)) as db:
        db.execute('BEGIN IMMEDIATE')
        with summary.proof_scope(db):
            stale = transport._owner_history_memo(db, 'root', None)
            prove(db, owner_memo=stale)
            prove(db, owner_memo={})
            assert state['lookups'] == 1
            db.execute('INSERT INTO writes VALUES (1)')
            prove(db, owner_memo=stale)
            assert state['lookups'] == 2
        prove(db)
        assert state['lookups'] == 3


def test_plain_connection_does_not_gain_an_implicit_persistent_cache(lineage):
    path, state, prove = lineage
    with closing(sqlite3.connect(path)) as db:
        db.execute('BEGIN')
        prove(db)
        prove(db)
    assert state['lookups'] == 2


@pytest.mark.parametrize('entry', ['tool', 'role_repair', 'action_repair', 'known_role_repair'])
def test_public_completion_entry_rechecks_current_review_before_paid_lookup(lineage, monkeypatch, entry):
    path, state, _ = lineage
    scope_calls = []
    def current_scope(*args):
        scope_calls.append(1)
        return 'question', {}, 'changed-review', path
    monkeypatch.setattr(transport, '_scope', current_scope)
    for _ in range(2):
        with pytest.raises(ValueError, match='current|open review'):
            if entry == 'tool':
                transport.confirm_tool_completion('root', 'project', 'version', 'chain', {}, 0, {})
            elif entry == 'role_repair':
                transport.verify_role_repair_completion('root', 'project', 'version', 'chain', 'task', 'request', {}, {})
            elif entry == 'known_role_repair':
                provider = transport._Provider('root', 'project', 'version', 'chain', 'owner', None, False)
                provider.known_role_repair('method', {}, 'ticket')
            else:
                transport.verify_action_repair_completion('root', 'project', 'version', 'chain', {}, {})
    assert len(scope_calls) >= 2
    assert state['lookups'] == 0


def test_known_role_repair_reads_exact_claim_without_send_projection(lineage, monkeypatch):
    path, _, _ = lineage
    monkeypatch.setattr(transport, '_scope', lambda *args: ('question', {}, 'version', path))
    from app.research_lab import team_rejection
    from app.research_lab.planning import canonical
    packet=dict(version='version',stage='primary',request_binding='original',
                binding='fixed-claim',evidence=dict(role='method'))
    ticket=team_rejection.ticket('project',packet)
    subject=team_rejection._subject('version','primary','original')
    body=dict(parent=None,decision=dict(subject=subject),event=dict(op='claim',packet=packet,ticket=ticket))
    with closing(sqlite3.connect(path)) as db, db:
        specialist_rounds.initialize(db)
        db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)',(seal(subject),1,seal(body),canonical(body)))
    def project(*args,**kwargs):
        raise AssertionError('known repair lookup entered send projection')
    monkeypatch.setattr(transport, '_role_repair_projection', project)
    monkeypatch.setattr(transport, '_known_reply', lambda *args, **kwargs: dict(fixed='returned'))
    provider = transport._Provider(path.parent, 'project', 'version', 'chain', 'owner', None, False)
    assert provider.known_role_repair('method',packet,ticket) == dict(fixed='returned')
    assert provider.known_role_repair('method',packet,ticket) == dict(fixed='returned')
    with pytest.raises(ValueError,match='exact task claim'):
        provider.known_role_repair('data',packet,ticket)
    changed=dict(packet,instruction='Changed later renderer')
    with pytest.raises(ValueError,match='frozen packet'):
        provider.known_role_repair('method',changed,ticket)
