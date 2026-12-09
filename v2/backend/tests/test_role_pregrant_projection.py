"""Normal fixed Provider receipts for the pre-grant duplicate projection boundary."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import dialogue, team_dispatch as team, team_workspace as ws
from app.research_lab.planning import canonical, seal
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import initial_owner, env, accept
from test_team_dispatch import sample_reply


@pytest.fixture
def dispatched(initial_owner):
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(
        initial_answer='Check the authorized metadata.', minimum_delivery='Evidence and limits.',
        assignments=[dict(role='data', goal='Review the attached metadata.',
                          completion_criteria='Explain actual evidence and limitations.', refs=['dataset'])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = team.status(db, s['version'])['tasks'].values()
        packet = team.dispatch(db, s['version'], task['task_id'])
    return s, task, packet


def ledger(s):
    with dialogue.connection(s['root']) as db:
        grants = {row[0]: row[1] for row in db.execute('SELECT grant_id,revoked FROM model_grants')}
        receipts = {tuple(row) for row in db.execute('SELECT grant_id,request_key FROM model_receipts')}
        links = {tuple(row) for row in db.execute('SELECT grant_id,request_key FROM chain_model_links')}
    return grants, receipts, links


def count_projections(s, monkeypatch, after_initial=None):
    actual = s['provider']._projected
    calls = []

    def counted(slot, packet, claim=None):
        result = actual(slot, packet, claim)
        if slot == 'data':
            calls.append(result)
            if len(calls) == 1 and after_initial is not None:
                after_initial()
        return result

    monkeypatch.setattr(s['provider'], '_projected', counted)
    return calls


def test_one_normal_send_uses_three_full_projections(dispatched, monkeypatch):
    s, _, packet = dispatched
    projections = count_projections(s, monkeypatch)
    before = ledger(s)
    sends = len(s['calls'])
    raw = sample_reply('data', 'dataset')
    s['outputs'].append(raw)
    assert s['provider'].role('data', packet) == raw
    after = ledger(s)
    assert len(projections) == 3
    assert len(s['calls']) == sends + 1
    assert len(set(after[0]) - set(before[0])) == 1
    assert len(after[1] - before[1]) == len(after[2] - before[2]) == 1
    assert all(value == projections[0] for value in projections)
    grant = next(iter(set(after[0]) - set(before[0])))
    with dialogue.connection(s['root']) as db:
        saved = json.loads(db.execute('SELECT input_document FROM model_receipts WHERE grant_id=?', (grant,)).fetchone()[0])
        doc = json.loads(db.execute('SELECT document FROM model_grants WHERE grant_id=?', (grant,)).fetchone()[0])
    assert saved == s['provider']._messages(projections[0])
    assert doc['packet_hash'] == seal(saved)


def test_source_change_after_initial_projection_revokes_unused_grant_before_invoke(dispatched, monkeypatch):
    s, task, packet = dispatched
    before = ledger(s)
    sends = list(s['calls'])
    ticket = transport.task_ticket(s['project'], s['version'], packet)

    def change_source():
        with closing(sqlite3.connect(s['path'])) as db, db:
            notebook = ws.view(db, team.status(db, s['version'])['notebook'])
            value = json.loads(notebook['sources']['dataset'])
            value['engineering_revision'] = 'changed after first projection'
            ws.correct_source(db, notebook['project'], parent=notebook['head'], ref='dataset',
                              value=canonical(value), reason='Fixed current-input change for a permission boundary test.')

    invoked = []
    actual_invoke = transport.ModelAccess.invoke

    def counted_invoke(*args, **kwargs):
        invoked.append(1)
        return actual_invoke(*args, **kwargs)

    monkeypatch.setattr(transport.ModelAccess, 'invoke', counted_invoke)
    projections = count_projections(s, monkeypatch, change_source)
    with pytest.raises(PlatformExecutionBlocked):
        s['provider'].role('data', packet)
    after = ledger(s)
    added = set(after[0]) - set(before[0])
    assert len(added) == 1, 'failure should occur after creating an unused grant, before invoke'
    assert all(after[0][grant] == 1 for grant in added)
    assert after[1] == before[1] and after[2] == before[2] and invoked == []
    assert s['calls'] == sends and len(projections) == 1
    with closing(sqlite3.connect(s['path'])) as db:
        job = team.status(db, s['version'])['tasks'][task['task_id']]
        assert job['binding'] == packet['binding'] and job['state'] == 'dispatched'
    assert ticket == transport.task_ticket(s['project'], s['version'], packet)


@pytest.mark.parametrize('failure', ['route', 'writer'])
def test_cheap_current_invariants_still_fail_before_authorize(dispatched, monkeypatch, failure):
    s, _, packet = dispatched
    before = ledger(s)
    sends = list(s['calls'])

    def change():
        if failure == 'route':
            changed = dict(s['provider'].route, model='unapproved-route')
            monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(changed))
        else:
            def reject(*args):
                raise PlatformExecutionBlocked('role_preflight_invalid')
            monkeypatch.setattr(s['provider'], '_require_current_writer', reject)

    count_projections(s, monkeypatch, change)
    with pytest.raises((ValueError, PlatformExecutionBlocked)):
        s['provider'].role('data', packet)
    assert ledger(s) == before and s['calls'] == sends


def test_original_unknown_ticket_is_not_reauthorized_or_resent(dispatched, monkeypatch):
    s, _, packet = dispatched
    count_projections(s, monkeypatch)
    s['unknown'] = True
    with pytest.raises(transport.research_team_round.RoleReceiptPending):
        s['provider'].role('data', packet)
    before = ledger(s)
    sends = list(s['calls'])
    s['unknown'] = False
    with pytest.raises(transport.research_team_round.RoleReceiptPending):
        s['provider'].role('data', packet)
    assert ledger(s) == before and s['calls'] == sends
