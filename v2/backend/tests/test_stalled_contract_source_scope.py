"""Typed contract registration in historical owner scope reconstruction.

Workspace events and registration checks are real. The permission validator is
stubbed here; the separately retained real A journal exercises its full proof.
"""
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import specialist_rounds, team_workspace as workspace
from app.research_lab import team_peer_update_review as peer, team_contract_continuation as contract


@pytest.fixture
def scene(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        specialist_rounds.initialize(db)
        workspace.seed(db, 'notebook', 'v', 'Original question.', {'dataset': 'Reviewed catalogue.'},
                       {'scope': dict(kind='confirmed', text='Original scope.', refs=['dataset'])})
        state = dict(notebook='notebook')
        monkeypatch.setattr(peer.team, '_history', lambda *args: [dict(event=dict(project='project', notebook='notebook'))])
        monkeypatch.setattr(peer.team, 'status', lambda *args: state)
        allowed = dict(enabled=True, seen=[])
        def permission(connection, project, version, binding):
            allowed['seen'].append(binding)
            if not allowed['enabled'] or binding != 'a' * 64:
                raise ValueError('actual contract permission missing')
            return dict(event=dict(scope=dict(previous_summary='original-summary')))
        monkeypatch.setattr(contract, 'require_permission', permission)
        yield db, state, allowed


def register(db, **changes):
    event = dict(op='contract_source', ref='work_contract', permission_binding='a' * 64,
                 value=contract._source_value('a' * 64))
    event.update(changes)
    return workspace._append(db, workspace.view(db, 'notebook'), event)


def test_contract_source_uses_exact_registered_permission_and_workspace_version(scene):
    db, state, allowed = scene
    binding = register(db)
    notebook = workspace.view(db, 'notebook')
    actual = peer._scope_at(db, 'v', state, notebook, {'work_contract'})
    assert actual == dict(dataset=dict(value='Reviewed catalogue.', version=notebook['source_versions']['dataset']),
                          work_contract=dict(value=contract._source_value('a' * 64), version=binding))
    assert allowed['seen'] == ['a' * 64]


@pytest.mark.parametrize('change', ['missing_permission', 'foreign_permission', 'changed_value', 'foreign_ref', 'before_registration'])
def test_scope_rejects_unproven_or_outside_prefix_contract_source(scene, change):
    db, state, allowed = scene
    original = workspace.view(db, 'notebook')
    changes = {}
    if change == 'foreign_permission':
        changes['permission_binding'] = 'b' * 64
    elif change == 'changed_value':
        changes['value'] = 'Invented capability or material permission.'
    elif change == 'foreign_ref':
        changes['ref'] = 'unreviewed_material'
    register(db, **changes)
    if change == 'missing_permission':
        allowed['enabled'] = False
    notebook = original if change == 'before_registration' else workspace.view(db, 'notebook')
    with pytest.raises(ValueError):
        peer._scope_at(db, 'v', state, notebook, {changes.get('ref', 'work_contract')})
