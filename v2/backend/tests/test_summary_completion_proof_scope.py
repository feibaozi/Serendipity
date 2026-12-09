"""Plan-stage read snapshots own only their existing transaction-local proof memo."""
from contextlib import contextmanager
import sqlite3
from types import SimpleNamespace

import pytest
from app.api import research_team_actions as actions,research_role_transport as transport
from app.research_lab import specialist_rounds,team_dispatch_summary as summary,team_owner_work as owner


def database(tmp_path):
    path=tmp_path/'review.sqlite'
    with sqlite3.connect(path) as db:specialist_rounds.initialize(db)
    return path


def scope_for(db):
    scope=summary._summary_proof_call.get()
    assert scope is not None and scope['db'] is db
    assert db.in_transaction
    return scope


def test_current_summary_snapshot_has_its_own_scope_and_rechecks_current_project(tmp_path,monkeypatch):
    path=database(tmp_path);scopes=[];version=['v'];checks=[];allowed=[True]
    monkeypatch.setattr(actions,'context',lambda *a:('Question?',{},version[0],path))
    @contextmanager
    def transaction(*a):yield object()
    monkeypatch.setattr(actions.project_closure,'_transaction',transaction)
    def require_open(*a):
        checks.append('permission')
        if not allowed[0]:raise PermissionError('revoked current project')
    monkeypatch.setattr(actions.project_closure,'require_open',require_open)
    monkeypatch.setattr(actions.chain_budget,'project_status',lambda *a:dict(chain=dict(chain_id='chain')))
    saved=dict(state='summarized',receipt='receipt',evidence=dict(question='Question?',materials={'_question':'Question?'}))
    def status(db,*a):
        scope=scope_for(db);assert db.execute('PRAGMA query_only').fetchone()[0]==1
        scopes.append(scope);assert 'prior_call' not in scope['memo'];scope['memo']['prior_call']=True
        return saved
    monkeypatch.setattr(summary,'status',status)
    monkeypatch.setattr(transport,'verify_summary_completion',lambda *a:None)
    for _ in range(2):
        with actions._current(tmp_path,'project','v','receipt') as (db,current):
            scope_for(db);assert current==saved
        assert summary._summary_proof_call.get() is None
    assert scopes[0] is not scopes[1] and len(checks)==2
    allowed[0]=False
    with pytest.raises(PermissionError,match='revoked current project'):
        with actions._current(tmp_path,'project','v','receipt'):pass
    assert summary._summary_proof_call.get() is None
    version[0]='new-version'
    with pytest.raises(ValueError,match='current team review'):
        with actions._current(tmp_path,'project','v','receipt'):pass


def test_summary_completion_scope_is_local_and_permissions_are_never_memoized(tmp_path,monkeypatch):
    path=database(tmp_path);scopes=[];allowed=[True];permission_checks=[]
    def current(*a):
        permission_checks.append(True)
        if not allowed[0]:raise PermissionError('revoked')
        return None,None,'v',path
    monkeypatch.setattr(transport,'_scope',current)
    receipt=dict(owner_work_id='owner',step_binding='step')
    def require(db,*a):
        scope=scope_for(db);assert db.execute('PRAGMA query_only').fetchone()[0]==1
        scopes.append(scope);return dict(event=dict(owner_work_id='owner',owner_step_binding='step'))
    monkeypatch.setattr(summary,'require_owner_summary',require)
    monkeypatch.setattr(owner,'require_result',lambda *a:receipt)
    monkeypatch.setattr(transport,'_verify_owner_work_completion',lambda db,*a:scope_for(db))
    for _ in range(2):
        transport.verify_summary_completion(tmp_path,'project','v','chain','receipt')
        assert summary._summary_proof_call.get() is None
    assert scopes[0] is not scopes[1]
    allowed[0]=False
    with pytest.raises(PermissionError,match='revoked'):
        transport.verify_summary_completion(tmp_path,'project','v','chain','receipt')
    assert len(permission_checks)==3
