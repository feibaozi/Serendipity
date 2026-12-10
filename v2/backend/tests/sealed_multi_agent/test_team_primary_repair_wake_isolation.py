"""One denied repair read cannot discard another confirmed original ticket."""
from types import SimpleNamespace
import sqlite3
from contextlib import contextmanager

from app.api import research_team_worker as worker
from app.research_lab import owner_transport_recovery
from app.research_lab import method_harness_transport, method_transport_recovery


def _wake_fixture(path, monkeypatch):
    monkeypatch.setattr(worker, '_binding', lambda *a, **kw: dict(chain_id='chain', owner='owner', effective_state='active'))
    monkeypatch.setattr(worker.transport, '_scope', lambda *a: ('question', {}, 'v', path))
    monkeypatch.setattr(owner_transport_recovery, 'pending_sources', lambda *a: [])
    monkeypatch.setattr(worker.review, 'recover_role_rejections', lambda *a: None)
    monkeypatch.setattr(worker.review, 'panel', lambda *a: dict(review_version='v', state='repairing', phase='not_started',
        tasks=[dict(status='failed', repair=dict(status='claimed'))], coordinations=[]))
    monkeypatch.setattr(worker.team_dispatch, 'status', lambda *a: dict(tasks={}))
    monkeypatch.setattr(worker.team_dispatch, 'wake_ready', lambda *a: None)


def test_primary_wake_keeps_confirmed_sibling_after_scope_denial(tmp_path, monkeypatch):
    path = tmp_path / 'review.sqlite'
    sqlite3.connect(path).close()
    _wake_fixture(path, monkeypatch)
    families = [(str(i), dict(status='claimed', claim_ticket=str(i),
        claim=dict(evidence=dict(role='data')))) for i in (1,2)]
    monkeypatch.setattr(worker.review, '_role_repairs', lambda *a: iter(families))
    reads = []
    def known(role, packet, ticket):
        reads.append(ticket)
        if ticket == '1':
            raise ValueError('the original source is no longer current')
        return dict(observed=None, refs=[], limits=[])
    monkeypatch.setattr(worker, '_Provider', lambda *a: SimpleNamespace(known_role_repair=known))
    row = dict(project_id='p', job_id='job', review_version='v', stage='begin', state='needs_reconciliation')
    assert list(worker._wake_tickets(tmp_path, row)) == ['2']
    assert reads == ['1','2']


def test_recovery_does_not_rebuild_an_existing_frozen_repair(tmp_path, monkeypatch):
    review = worker.review
    path = tmp_path / 'review.sqlite'
    sqlite3.connect(path).close()
    monkeypatch.setattr(review, 'context', lambda *a: ('question', {}, 'v', path))
    state = dict(tasks=dict(t=dict(kind='primary', state='failed', role='data')))
    monkeypatch.setattr(review, '_saved', lambda *a: state)
    monkeypatch.setattr(worker.team_dispatch, 'status', lambda *a: state)
    sent = dict(request=dict(task_id='t', binding='original'))
    monkeypatch.setattr(worker.team_dispatch, '_sent', lambda *a: sent)
    monkeypatch.setattr(worker.team_dispatch, '_history', lambda *a: [
        dict(event=dict(op='collect', task_id='t', binding='original', rejected_reply=dict(refs=['bad'])))])
    monkeypatch.setattr(worker.team_rejection, 'replay', lambda *a: dict(status='claimed'))
    def denied(*a, **kw):
        raise AssertionError('a frozen family must use its original claim, not a newly reconstructed base')
    monkeypatch.setattr(review, '_record_role_rejection', denied)
    review.recover_role_rejections(tmp_path, 'p', 'v')


def test_claimed_role_repair_wakes_only_when_its_ticket_is_unreserved(tmp_path, monkeypatch):
    path = tmp_path / 'review.sqlite'
    sqlite3.connect(path).close()
    _wake_fixture(path, monkeypatch)
    family = dict(status='claimed', claim_ticket='ticket', head='family-head',
        claim=dict(stage='assistance', evidence=dict(role='data')))
    monkeypatch.setattr(worker.review, '_role_repairs', lambda *a: iter([('task', family)]))
    provider = SimpleNamespace(known_role_repair=lambda *a: None, role_repair_unreserved=lambda *a: True)
    monkeypatch.setattr(worker, '_Provider', lambda *a: provider)
    row = dict(project_id='p', job_id='job', review_version='v', stage='begin', state='waiting')

    expected = worker.seal(['role_repair_ready', 'v', 'task', 'family-head'])
    assert list(worker._wake_tickets(tmp_path, row)) == [expected]

    provider.role_repair_unreserved = lambda *a: False
    assert list(worker._wake_tickets(tmp_path, row)) == []


def test_method_repair_waits_on_unknown_sdk_ticket_and_wakes_on_its_receipt(tmp_path, monkeypatch):
    path = tmp_path / 'review.sqlite'
    sqlite3.connect(path).close()
    packet = dict(task_id='task', binding='task-binding')
    request = dict(ticket='sdk-ticket', messages=[dict(role='user', content='frozen request')])
    claim = dict(binding='claim-binding', evidence=dict(task_id='task'))
    monkeypatch.setattr(worker.review, 'context', lambda *a: ('question', {}, 'v', path))
    monkeypatch.setattr(worker.review, '_method_task_for_repair', lambda *a: packet)
    monkeypatch.setattr(method_harness_transport, 'history', lambda *a: [dict(event=dict(op='request', request=request))])
    monkeypatch.setattr(worker.transport, '_known_reply', lambda *a, **kw: None)

    @contextmanager
    def ledger(*a):
        yield object()
    monkeypatch.setattr(worker.dialogue, 'connection', ledger)
    monkeypatch.setattr(method_transport_recovery, 'resolve',
        lambda *a, **kw: dict(result=dict(status='unknown'), pending=None))
    row = dict(project_id='p', review_version='v')
    assert worker._method_repair_wake_ticket(tmp_path, row, 'chain', claim, 'head') is None

    monkeypatch.setattr(worker.transport, '_known_reply', lambda *a, **kw: {'tool_calls': [], 'content': 'paid'})
    expected = worker.seal(['method_sdk_repair_resume', 'v', 'task', 'claim-binding', 'sdk-ticket'])
    assert worker._method_repair_wake_ticket(tmp_path, row, 'chain', claim, 'head') == expected
