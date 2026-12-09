"""Behavior baselines for existing primary current checks through the full reader."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import intent_alignment, team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_owner_work as owner, team_primary_repair as primary, team_rejection as rejection
from app.research_lab import team_workspace as workspace
from app.research_lab.planning import canonical, seal
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import initial_owner, env


@pytest.fixture
def failed_primary(initial_owner):
    s = initial_owner
    minimum = intent_alignment.read(s['root'], s['project'])['confirmation']['minimum_delivery']
    decision = dict(business_decision=dict(initial_answer='Inspect metadata limits.', minimum_delivery=minimum,
        assignments=[dict(role='data', goal='Inspect attached metadata.', completion_criteria='Cite actual limits.',
                          refs=sorted(s['materials']), depends_on=[])]))
    ticket = transport.owner_work_ticket(s['project'], s['version'], s['packet'])
    s['outputs'].append(decision)
    actual = s['provider'].owner_work(s['packet'], ticket)
    producer = dict(slot='owner_work', ticket=ticket, wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        result = owner.receive(db, s['version'], s['wid'], step_binding=s['packet']['binding'], raw=actual, producer=producer)
        assert result['state'] not in ('rejected', 'no_progress')
        task, = dispatch.status(db, s['version'])['tasks'].values()
        request = dispatch.dispatch(db, s['version'], task['task_id'])
    s['outputs'].append(dict(unexpected='Retain this fixed malformed original.'))
    raw = s['provider'].role('data', request)
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'data', request, raw)
        evidence = primary.base(db, s['version'], task['task_id'], project=s['project'])
        claim = rejection.prepare(db, s['version'], 'primary', evidence['origin_ticket'], base_request=evidence, project=s['project'])
    s.update(task=task, request=request, evidence=evidence, claim=claim)
    return s


def read_full(s, current):
    with closing(sqlite3.connect(s['path'])) as db:
        return primary.require_base(db, s['version'], s['evidence'], current=current)


@pytest.mark.parametrize('current', [False, True])
def test_original_full_reader_accepts_current_and_history(failed_primary, current):
    s = failed_primary
    assert read_full(s, current) == s['evidence']
    assert s['calls'] == ['owner_work', 'data']


@pytest.mark.parametrize('current', [False, True])
@pytest.mark.parametrize('change', ['value', 'version_only'])
def test_notebook_material_checks_also_run_for_history(failed_primary, current, change):
    s = failed_primary
    with closing(sqlite3.connect(s['path'])) as db, db:
        notebook = workspace.view(db, dispatch.status(db, s['version'])['notebook'])
        original = notebook['sources']['dataset']
        changed = dict(json.loads(original), fixed_current_boundary_revision=True)
        workspace.correct_source(db, notebook['project'], parent=notebook['head'], ref='dataset',
                                 value=canonical(changed), reason='Fixed source correction.')
        if change == 'version_only':
            latest = workspace.view(db, notebook['project'])
            workspace.correct_source(db, notebook['project'], parent=latest['head'], ref='dataset',
                                     value=original, reason='Restore value with a new source version.')
            restored = workspace.view(db, notebook['project'])
            assert restored['sources']['dataset'] == original
            assert restored['source_versions']['dataset'] != notebook['source_versions']['dataset']
    with pytest.raises(ValueError, match='primary original task material changed'):
        read_full(s, current)
    assert s['calls'] == ['owner_work', 'data']


@pytest.mark.parametrize('field,value', [('state', 'stopped'), ('binding', 'different-request')])
def test_current_job_identity_rejected_by_original_full_reader(failed_primary, monkeypatch, field, value):
    s = failed_primary
    original = primary._origin
    def changed(*args, **kwargs):
        state, sent, failure = original(*args, **kwargs)
        state = deepcopy(state)
        state['tasks'][s['task']['task_id']][field] = value
        return state, sent, failure
    monkeypatch.setattr(primary, '_origin', changed)
    assert read_full(s, False) == s['evidence']
    with pytest.raises(ValueError, match='no longer awaiting its original failed step'):
        read_full(s, True)


@pytest.mark.parametrize('continues', [False, True])
def test_summary_gate_keeps_its_explicit_continuation(failed_primary, monkeypatch, continues):
    s = failed_primary
    monkeypatch.setattr(summary, '_saved', lambda *args: dict(binding='fixed-summary'))
    monkeypatch.setattr(primary, 'continues_current_summary', lambda *args: continues)
    assert read_full(s, False) == s['evidence']
    if continues:
        assert read_full(s, True) == s['evidence']
    else:
        with pytest.raises(ValueError, match='summarized role cannot be repaired'):
            read_full(s, True)


def test_current_role_checker_still_rejects(failed_primary, monkeypatch):
    s = failed_primary
    def reject(*args, **kwargs):
        raise ValueError('Fixed current role permission rejection')
    monkeypatch.setattr(dispatch.roles, '_require_current', reject)
    with pytest.raises(ValueError, match='Fixed current role permission rejection'):
        read_full(s, True)
