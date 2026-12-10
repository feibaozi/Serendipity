"""Model authorization continuations are independent of legacy chain and compute records."""
from hashlib import sha256
import getpass
import json
from types import SimpleNamespace

import pytest

from app.api import research_team_round as rounds
from app.research_lab import chain_budget, team_model_authorization as auth
from app.research_lab.planning import canonical, seal
from test_research_lab_dialogue_u2 import ROUTE, env


def make_chain(env, *, duration=None):
    project = env.f.create('E：银行持续上翘时大科技同一时期走弱吗？', env.d['dataset_id'])
    request = dict(scope_hash=chain_budget.project_status(env.ws.root, project)['scope_hash'],
                   ttl_seconds=60, confirm_limits=True, limits=chain_budget.TEAM_OBSERVATION_LIMITS)
    if duration:
        request.update(team_model_duration=duration, model_user_valid_until=None)
    chain = chain_budget.ResearchChain(env.ws).create(project, request['limits'],
        confirmed_by=getpass.getuser(), ttl_seconds=request['ttl_seconds'], mode='live',
        expected_binding=request['scope_hash'], role_design=True,
        team_authorization=seal(dict(action='team_deepseek_observation', project=project, request=request)))
    version = rounds.context(env.ws.root, project)[2]
    return chain, project, version, request


def clock(monkeypatch, instant):
    monkeypatch.setattr(auth, 'time', SimpleNamespace(time=lambda: instant))


def issue(conn, chain, project, version, consent, previous=None):
    return auth.issue_model_version(conn, chain, project, version, 1,
        consent_binding=consent['binding'], expected_previous_binding=previous, technical_ttl=20)


def check(conn, chain, project, version, receipt, *, current=True, route=ROUTE, purpose='precompute_team:data'):
    return auth.require_model_version(conn, chain, project, version, 1, receipt['binding'],
                                      purpose=purpose, route=route, current=current)


def legacy_rows(conn):
    tables = ('research_chains', 'chain_members', 'model_grants', 'model_receipts', 'chain_model_links',
              'chain_compute_links', 'flow_v2_approvals', 'flow_v2_starts')
    return {table: list(conn.execute('SELECT * FROM '+table)) for table in tables}


def test_explicit_request_deadline_remains_bounded(env, monkeypatch):
    chain, project, version, request = make_chain(env)
    cutoff = chain_budget.project_status(env.ws.root, project)['chain']['expires_at']
    clock(monkeypatch, cutoff - 5)
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        before = legacy_rows(db)
        with pytest.raises(ValueError, match='original'):
            auth.record_owner_consent(db, chain, project, request=dict(request,
                team_model_duration='continuous_same_scope', model_user_valid_until=None), route=ROUTE)
        consent = auth.record_owner_consent(db, chain, project, request=request, route=ROUTE)
        receipt = issue(db, chain, project, version, consent)
        assert receipt['event']['expires_at'] == cutoff
        assert check(db, chain, project, version, receipt) == receipt
        clock(monkeypatch, cutoff + 1)
        with pytest.raises(ValueError, match='deadline'):
            issue(db, chain, project, version, consent, receipt['binding'])
        assert check(db, chain, project, version, receipt, current=False) == receipt
        assert legacy_rows(db) == before


def test_explicit_continuous_mode_renews_without_changing_the_chain_or_old_version(env, monkeypatch):
    chain, project, version, request = make_chain(env, duration='continuous_same_scope')
    cutoff = chain_budget.project_status(env.ws.root, project)['chain']['expires_at']
    clock(monkeypatch, cutoff + 1)
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        before = legacy_rows(db)
        consent = auth.record_owner_consent(db, chain, project, request=request, route=ROUTE)
        first = issue(db, chain, project, version, consent)
        with pytest.raises(ValueError, match='head'):
            issue(db, chain, project, version, consent)
        clock(monkeypatch, first['event']['expires_at'] + 1)
        with pytest.raises(ValueError, match='head'):
            issue(db, chain, project, version, consent)
        second = issue(db, chain, project, version, consent, first['binding'])
        assert second['event']['previous_binding'] == first['binding']
        assert check(db, chain, project, version, first, current=False) == first
        assert check(db, chain, project, version, second) == second
        assert legacy_rows(db) == before


def manual_evidence():
    objective = 'Engineering test fixture for an explicitly reviewed model-only scope.'
    return canonical(dict(kind='user_goal_instruction_evidence', thread_id='engineering-fixture',
        objective=objective, objective_sha256=sha256(objective.encode()).hexdigest(),
        effective_grant=False, ui_approval=False, external_material=False)).encode()


def test_reviewed_manual_source_and_version_reject_substitution(env, monkeypatch):
    chain, project, version, request = make_chain(env)
    cutoff = chain_budget.project_status(env.ws.root, project)['chain']['expires_at']
    clock(monkeypatch, cutoff + 1)
    evidence = manual_evidence()
    reviewed = dict(mode='continuous_same_scope', model_purpose='team_research',
        project=project, review_version=version, root_scope=request['scope_hash'], endpoint=ROUTE['endpoint'],
        model=ROUTE['model'], user_valid_until=None, formal_compute=False)
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        def record(typed=reviewed, digest=sha256(evidence).hexdigest()):
            return auth.record_standing_consent(db, chain, project, version, evidence_bytes=evidence,
                evidence_sha256=digest, reviewed_consent=typed, route=ROUTE)

        with pytest.raises(ValueError, match='evidence'):
            record(digest='0'*64)
        with pytest.raises(ValueError, match='scope'):
            record(typed=dict(reviewed, formal_compute=True))
        consent = record()
        # Re-importing the same reviewed source does not create new authority.
        assert record() == consent
        receipt = issue(db, chain, project, version, consent)
        with pytest.raises(ValueError, match='review'):
            issue(db, chain, project, 'f'*64, consent, receipt['binding'])
        for purpose in ('news_policy', 'formal_compute', 'published_result_review_v1:reviewer'):
            with pytest.raises(ValueError, match='purpose'):
                check(db, chain, project, version, receipt, purpose=purpose)
        with pytest.raises(ValueError, match='destination'):
            check(db, chain, project, version, receipt, route=dict(ROUTE, endpoint='https://example.com/v1'))
        auth.revoke_model_consent(db, chain, project, consent_binding=consent['binding'])
        with pytest.raises(ValueError, match='revoked'):
            check(db, chain, project, version, receipt)
        assert check(db, chain, project, version, receipt, current=False) == receipt


@pytest.mark.parametrize('change', ['user_stop', 'material', 'close'])
def test_original_authorization_change_blocks_current_but_keeps_history(env, change):
    chain, project, version, request = make_chain(env, duration='continuous_same_scope')
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        consent = auth.record_owner_consent(db, chain, project, request=request, route=ROUTE)
        receipt = issue(db, chain, project, version, consent)
    if change == 'user_stop':
        chain_budget.ResearchChain(env.ws).stop(chain, 'user_stop', '显式停止')
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        if change == 'material':
            source_id, raw = db.execute('SELECT dataset_id,document FROM flow_sources').fetchone()
            raw = json.loads(raw)
            raw['volume_unit'] = 'unknown'
            db.execute('UPDATE flow_sources SET document=? WHERE dataset_id=?', (canonical(raw), source_id))
        elif change == 'close':
            db.execute('CREATE TABLE project_closures(project_id TEXT PRIMARY KEY)')
            db.execute('INSERT INTO project_closures VALUES(?)', (project,))
        with pytest.raises(ValueError):
            check(db, chain, project, version, receipt)
        assert check(db, chain, project, version, receipt, current=False) == receipt


def test_consent_cannot_move_to_a_new_review_with_same_root_scope(env):
    chain, project, version, request = make_chain(env, duration='continuous_same_scope')
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        assert auth.latest_model_version(db, chain, project, version, 1) is None
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='team_model_authorizations'").fetchone()
        consent = auth.record_owner_consent(db, chain, project, request=request, route=ROUTE)
        receipt = issue(db, chain, project, version, consent)
        session, = db.execute('SELECT document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
        session = json.loads(session)
        session['epoch'] += 1
        db.execute('UPDATE flow_sessions SET document=? WHERE project_id=?', (canonical(session), project))
    changed = rounds.context(env.ws.root, project)[2]
    assert changed != version
    assert chain_budget.project_status(env.ws.root, project)['scope_hash'] == request['scope_hash']
    with env.ws.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        with pytest.raises(ValueError, match='different review'):
            issue(db, chain, project, changed, consent)
        with pytest.raises(ValueError, match='review changed'):
            check(db, chain, project, version, receipt)
        assert check(db, chain, project, version, receipt, current=False) == receipt
