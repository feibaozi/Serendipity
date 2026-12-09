"""Synthetic task permission survives only a scoped technical lease expiry."""
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.api import research_team_tools as tools
from app.research_lab import chain_budget, intraday_reads, team_model_authorization as auth, team_dispatch as dispatch
from app.research_lab.planning import canonical, ResearchWorkspace
from test_team_lead_owner_transport import initial_owner, accept, lead_start, env
from test_research_lab_dialogue_u2 import ROUTE
from test_team_prototype_runner import sample


def setup(s, monkeypatch, *, deadline=None, consent=True):
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Inspect a synthetic method.',
        minimum_delivery='Method evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Trial a synthetic method.', completion_criteria='Explain evidence.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    with ResearchWorkspace(s['root']).connection() as ledger:
        document = chain_budget._document(ledger, s['chain'])
        cutoff = document['expires_at']
        if consent:
            ledger.execute('BEGIN IMMEDIATE')
            _, scope = auth._scope(ledger, s['chain'], s['project'], current=True)
            reviewed = auth._consent(scope, auth._destination(ROUTE), 'continuous_same_scope',
                                     cutoff if deadline else None, s['version'])
            auth._record_source_and_consent(ledger, scope, 'authenticated_owner_request',
                dict(request='Engineering scoped authorization fixture'), reviewed)
    clock = SimpleNamespace(time=lambda: cutoff + 1)
    monkeypatch.setattr(chain_budget, 'time', clock)
    monkeypatch.setattr(auth, 'time', clock)
    return packet


def test_expired_technical_lease_runs_original_synthetic_task_but_read_stays_denied(initial_owner, monkeypatch):
    s = initial_owner
    packet = setup(s, monkeypatch)
    with ResearchWorkspace(s['root']).connection() as ledger:
        with pytest.raises(ValueError, match='expired'):
            intraday_reads._check(ledger, s['project'], s['chain'], 1)
    result = tools.accept(s['root'], s['project'], s['version'], packet['task_id'], packet['binding'],
                         s['chain'], 1, dict(tool_request=dict(op='prototype_run', prototype=sample())), turn=0)
    assert result['status'] == 'matched'
    assert result['execution']['kind'] == 'executed'
    assert result['formal_execution_authorized'] is False
    with closing(sqlite3.connect(s['path'])) as db:
        subject = ['role_local_tools', s['version'], 'method', packet['binding']]
        journal = tools.specialist_rounds.history(db, subject)
        basis = journal[-1]['event']['synthetic_authorization']
        assert basis['kind'] == 'continuous_same_scope'
        assert basis['review_version'] == s['version']
        assert basis['consent_binding']


def test_invalid_output_returns_safe_repair_reason():
    spec = sample()
    spec['output'] = 'missing_output'
    result = tools._prototype_result(None, None, None, None, None, None, None, spec)
    assert result['status'] == 'invalid_spec'
    assert any(issue.get('message') == 'output must identify a declared table or step'
               for issue in result['safe_errors'])
    assert 'private' not in json.dumps(result)
    spec['output'] = 'C:/private/hidden-series'
    result = tools._prototype_result(None, None, None, None, None, None, None, spec)
    assert 'private' not in json.dumps(result)


@pytest.mark.parametrize('case', ['deadline', 'no_consent', 'changed_scope', 'stopped', 'revoked'])
def test_expiry_cannot_expand_user_permission_or_changed_scope(initial_owner, monkeypatch, case):
    s = initial_owner
    packet = setup(s, monkeypatch, deadline=case == 'deadline', consent=case != 'no_consent')
    with ResearchWorkspace(s['root']).connection() as ledger:
        if case == 'changed_scope':
            source, raw = ledger.execute('SELECT dataset_id,document FROM flow_sources').fetchone()
            document = json.loads(raw)
            document['volume_unit'] = 'unknown'
            ledger.execute('UPDATE flow_sources SET document=? WHERE dataset_id=?', (canonical(document), source))
        elif case == 'stopped':
            document = chain_budget._document(ledger, s['chain'])
            document.update(state='stopped', reason='user_stop')
            ledger.execute('UPDATE research_chains SET document=? WHERE chain_id=?', (canonical(document), s['chain']))
        elif case == 'revoked':
            ledger.execute('BEGIN IMMEDIATE')
            consent = auth.current_model_consent(ledger, s['chain'], s['project'], s['version'], route=ROUTE)
            auth.revoke_model_consent(ledger, s['chain'], s['project'], consent_binding=consent['binding'])
        with pytest.raises(ValueError):
            tools._require_synthetic_scope(ledger, s['project'], s['chain'], 1, s['version'])
    if case != 'changed_scope':
        result = tools.accept(s['root'], s['project'], s['version'], packet['task_id'], packet['binding'],
            s['chain'], 1, dict(tool_request=dict(op='prototype_run', prototype=sample())), turn=0)
        assert result['code'] == 'synthetic_authorization_not_current'
    assert not list((s['root'] / 'prototype-attempts').glob('*/attempt.json'))
