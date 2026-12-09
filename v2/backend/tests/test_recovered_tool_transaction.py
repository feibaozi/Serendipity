"""A paid recovered role writes its tool journal after coordinator discovery commits."""
from contextlib import closing
from threading import Event
from types import SimpleNamespace
import sqlite3

import pytest

from app.api import research_team_round as rounds, research_team_tools as tools
from app.research_lab import specialist_rounds, team_dispatch as dispatch, team_owner_work as owners
from app.research_lab import team_stalled_review, team_summary_work
from test_team_lead_owner_transport import initial_owner, accept, lead_start, env
from test_team_dispatch import sample_reply


@pytest.mark.parametrize('reconcile_owner,forced_failure', [(False, False), (True, False), (False, True)])
def test_recovered_tool_waits_for_discovery_commit(initial_owner, monkeypatch, caplog, reconcile_owner, forced_failure):
    s = initial_owner
    first = dict(business_decision=dict(initial_answer='Fixed recovery fixture.',
        minimum_delivery='Read the controlled capability catalogue.', assignments=[dict(
            task_ref='method', role='method', goal='Read the synthetic capability catalogue.',
            completion_criteria='Return a scoped method opinion.', refs=sorted(s['packet']['materials']), depends_on=[])]))
    accept(s, s['packet'], first)
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        request = dispatch.dispatch(db, s['version'], task['task_id'])
    raw = dict(tool_request=dict(op='prototype_capabilities'))
    s['outputs'].append(raw)
    assert s['provider'].role('method', request) == raw
    s['outputs'].append(sample_reply('method', 'dataset'))
    entered, discovery, finished = Event(), Event(), Event()
    results, failures = [], []
    actual_accept = tools.accept
    actual_connect = sqlite3.connect

    def short_write_timeout(*args, **kwargs):
        kwargs.setdefault('timeout', .05)
        return actual_connect(*args, **kwargs)

    # Real accept, journal, authorization and provider receipts remain in use.
    monkeypatch.setattr(tools, 'sqlite3', SimpleNamespace(connect=short_write_timeout))

    def accept_after_discovery(*args, **kwargs):
        entered.set()
        assert discovery.wait(2), 'coordinator never reached discovery'
        try:
            if forced_failure:
                raise sqlite3.OperationalError('fixed local database diagnostic')
            value = actual_accept(*args, **kwargs)
            results.append(value)
            return value
        except Exception as error:
            failures.append(type(error).__name__)
            raise
        finally:
            finished.set()

    def slow_discovery(db, version):
        assert db.in_transaction
        discovery.set()
        # Before the fix the already submitted recovery reaches real SQLite
        # accept while this write transaction is held and times out.
        if entered.wait(.1):
            finished.wait(.2)
        return []

    monkeypatch.setattr(tools, 'accept', accept_after_discovery)
    monkeypatch.setattr(team_stalled_review, 'pending_sources', slow_discovery)
    monkeypatch.setattr(team_summary_work, 'select_episode', lambda *args: None)
    monkeypatch.setattr(team_summary_work, 'ready', lambda *args: False)
    if reconcile_owner:
        candidates = [True]
        def pending(*args):
            if candidates:
                candidates.pop()
                return [dict(owner_work_id=s['wid'], packet=s['packet'], ticket='fixture',
                             stage_origin=dict(stage='lead'))]
            return []
        monkeypatch.setattr(owners, 'pending', pending)
        original_known = s['provider'].known_owner_work
        monkeypatch.setattr(s['provider'], 'known_owner_work',
            lambda packet, ticket: first if ticket == 'fixture' else original_known(packet, ticket))
        monkeypatch.setattr(rounds, '_receive_owner_work', lambda *args: None)
    rounds.begin(s['root'], s['project'], s['version'], s['provider'], resume_existing=True)
    if forced_failure:
        assert failures == ['OperationalError']
        record, = [record for record in caplog.records if record.name == rounds.__name__]
        assert record.exc_info and task['task_id'] in record.getMessage()
        assert 'fixed local database diagnostic' in caplog.text
        with closing(sqlite3.connect(s['path'])) as db:
            failure, = [row['event'] for row in dispatch._history(db, s['version'])
                        if row['event']['op'] == 'collect' and row['event'].get('error')]
            assert 'OperationalError' in failure['error']
            assert 'fixed local database diagnostic' not in failure['error']
        return
    assert not failures, failures
    assert len(results) == 1 and results[0]['operation'] == 'prototype_capabilities'
    with closing(sqlite3.connect(s['path'])) as db:
        journal = specialist_rounds.history(db, ['role_local_tools', s['version'], 'method', request['binding']])
        assert [row['event']['op'] for row in journal] == ['request', 'result']
        assert dispatch.status(db, s['version'])['tasks'][task['task_id']]['state'] == 'returned'
