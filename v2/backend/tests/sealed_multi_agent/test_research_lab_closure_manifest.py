"""P4b read-only manifest QA against the real router and synthetic receipts."""
import json
from hashlib import sha256

import pytest

from app.api import research_lab as api
from app.research_lab.planning import canonical, seal
from test_research_lab_dialogue_u2 import create, env
from test_research_lab_live_result import published
from test_research_lab_process_observations import packet, panel, post


def tree(root):
    return {p.relative_to(root): sha256(p.read_bytes()).digest() if p.is_file() else None
            for p in root.rglob('*')}


def get(e, project=None):
    before = tree(e.ws.root)
    calls = len(e.calls)
    r = e.client.get('/projects/' + (project or e.project) + '/closure-manifest')
    assert tree(e.ws.root) == before and len(e.calls) == calls
    return r


def manifest(e):
    r = get(e)
    assert r.status_code == 200, r.text
    return r.json()


def seed(e, project, index, status):
    aid = f'{index:032x}'
    plan = dict(e.plan, project_id=project, epoch=index)
    plan.pop('plan_hash')
    plan['plan_hash'] = seal(plan)
    ph = plan['plan_hash']
    approval = dict(e.f._approval_fields(project, plan), approval_id=aid)
    with e.ws.connection() as conn:
        conn.execute('INSERT INTO flow_v2_plans VALUES (?,?,?)', (project, ph, canonical(plan)))
        conn.execute('INSERT INTO flow_v2_approvals VALUES (?,?,?,?)', (aid, project, ph, canonical(approval)))
        if status:
            doc = dict(approval_id=aid, plan_hash=ph, status=status)
            if status in ('failed', 'cancelled'):
                doc['run_receipt'] = dict(status=status, attempt_id=f'{index + 1000:032x}')
            conn.execute('INSERT INTO flow_v2_starts VALUES (?,?)', (aid, canonical(doc)))
    return aid


def reverse_start_order(e):
    with e.ws.connection() as db:
        rows = db.execute('SELECT approval_id,document FROM flow_v2_starts ORDER BY rowid DESC').fetchall()
        db.execute('DELETE FROM flow_v2_starts')
        db.executemany('INSERT INTO flow_v2_starts VALUES (?,?)', [tuple(r) for r in rows])


def append(e, body):
    r = post(e, body)
    assert r.status_code == 200, r.text
    return r.json()['entries'][-1]


def test_get_absent_database_does_not_bootstrap(env, tmp_path, monkeypatch):
    root = tmp_path / 'absent-workspace'
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    before = tree(tmp_path)
    response = env.client.get('/projects/nonexistent/closure-manifest')
    assert response.status_code in (404, 409), response.text
    assert tree(tmp_path) == before and not root.exists()


def test_every_start_once_and_only_its_project(published):
    e = published
    initial = manifest(e)
    other = create(e)  # Same text and dataset; different authoritative project ID.
    foreign = seed(e, other, 10000, 'cancelled')
    unused = seed(e, e.project, 10001, None)
    assert manifest(e) == initial
    expected = {e.aid: 'succeeded'}
    for i in range(1, 103):
        status = 'failed' if i % 2 else 'cancelled'
        expected[seed(e, e.project, i, status)] = status
    inactive = manifest(e)
    active = seed(e, e.project, 103, 'dispatching')
    expected[active] = 'dispatching'
    m = manifest(e)
    assert m['project_id'] == e.project
    assert m['run_count'] == len(m['runs']) == len(expected) == 104
    assert {r['approval_id']: r['status'] for r in m['runs']} == expected
    assert foreign not in canonical(m) and unused not in canonical(m)
    for r in m['runs']:
        if r['approval_id'] == e.aid:
            assert r['disposition'] == 'include' and r['evidence'] == e.attempt['artifacts']
        else:
            assert r['disposition'] == 'history' and r['reason'] and not r['evidence']
            assert bool(r['blockers']) == (r['approval_id'] == active)
    assert any(active in blocker for blocker in m['blockers'])
    assert len({doc['manifest_hash'] for doc in (initial, inactive, m)}) == 3
    reverse_start_order(e)
    assert manifest(e) == m


def test_correction_preserves_old_protection_changes_review_hash(published):
    e = published
    base = manifest(e)
    p = panel(e)
    body = packet(p)
    original = append(e, body)
    first = manifest(e)
    new_ref = next(ref for ref in p['allowed_refs'] if ref not in body['protected_refs'])
    corrected = append(e, dict(body, observed='Revised synthetic interpretation',
                               evidence_refs=[new_ref], protected_refs=[new_ref],
                               corrects_hash=original['record_hash']))
    latest = manifest(e)
    run, = latest['runs']
    obs = run['observations']
    assert {entry['record_hash']: entry for entry in obs['entries']} == {
        entry['record_hash']: entry for entry in (original, corrected)}
    assert obs['effective_hashes'] == [corrected['record_hash']]
    assert set(obs['protected_refs']) == {*body['protected_refs'], new_ref}
    assert run['evidence'] == e.attempt['artifacts'] and run['disposition'] == 'include'
    for key, docs in [('manifest_hash', (base, first, latest)),
                      ('review_hash', [m['runs'][0] for m in (base, first, latest)])]:
        assert len({m[key] for m in docs}) == 3
    assert manifest(e) == latest


@pytest.mark.parametrize('fault', ['foreign_attempt', 'broken_parent', 'unresolvable_protection', 'bad_record_hash'])
def test_invalid_observation_blocks_review(published, fault):
    e = published
    entry = append(e, packet(panel(e)))
    clean = manifest(e)
    key = entry.pop('record_hash')
    if fault == 'foreign_attempt':
        entry['binding']['attempt_id'] = 'f' * 32
    elif fault == 'broken_parent':
        entry['corrects_hash'] = '0' * 64
    elif fault == 'unresolvable_protection':
        entry['evidence_refs'] = entry['protected_refs'] = ['result.json#/not-a-real-ref']
    else:
        entry['observed'] = 'Changed without resealing'
    entry['record_hash'] = key if fault == 'bad_record_hash' else seal(entry)
    with e.ws.connection() as db:
        db.execute('UPDATE research_process_observations SET record_hash=?,document=? WHERE record_hash=?',
                   (entry['record_hash'], canonical(entry), key))
    damaged = manifest(e)
    run, = damaged['runs']
    assert 'observation_chain_or_protection_unverified' in run['blockers']
    assert not run.get('observations')
    assert damaged['blockers'] != clean['blockers'] and damaged['manifest_hash'] != clean['manifest_hash']


@pytest.mark.parametrize('fault', ['wrong_start_approval', 'changed_artifact'])
def test_unverified_run_is_not_evidence(published, fault):
    e = published
    before = manifest(e)
    if fault == 'wrong_start_approval':
        with e.ws.connection() as db:
            row = db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?', (e.aid,)).fetchone()
            doc = dict(json.loads(row[0]), approval_id='0' * 32)
            db.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?', (canonical(doc), e.aid))
    else:
        (e.directory/'published'/'report.html').write_bytes(b'different synthetic report')
    after = manifest(e)
    run, = after['runs']
    assert run['approval_id'] == e.aid and run['disposition'] != 'include' and not run['evidence']
    assert run['blockers'] and any(e.aid in b for b in after['blockers'])
    assert before['manifest_hash'] != after['manifest_hash']


def test_audit_index_owner_conflict(published):
    e = published
    other = create(e)
    clean = manifest(e)
    aid = seed(e, e.project, 771, 'failed')
    marker = 'private-history-of-disputed-run'
    with e.ws.connection() as db:
        db.execute("UPDATE flow_v2_starts SET document=json_set(document,'$.error_type',?) WHERE approval_id=?",
                   (marker, aid))
        db.execute('UPDATE flow_v2_approvals SET project_id=? WHERE approval_id=?', (other, aid))
    a = manifest(e)
    b = get(e, other)
    assert b.status_code == 200, b.text
    assert b.json()['blockers'] and marker not in b.text
    assert marker not in canonical(a) and aid not in canonical(a)
    assert {run['approval_id'] for run in a['runs']} == {e.aid}
    assert set(a['blockers']) - set(clean['blockers']), 'body owner silently lost the disputed start'


def test_audit_model_link_missing_matching_receipt(published):
    from app.research_lab.chain_budget import ResearchChain

    e = published
    chain = ResearchChain(e.ws).create(e.project, dict(model_calls=2, tokens=2000, cost_micros=1000,
        compute_attempts=1, rounds=2), confirmed_by='fixture-owner', ttl_seconds=3600, mode='simulation')
    with e.ws.connection() as db:
        grant, key = db.execute("SELECT r.grant_id,r.request_key FROM model_receipts r JOIN model_grants g "
                                "USING(grant_id) WHERE json_extract(g.document,'$.project_id')=?",
                                (e.project,)).fetchone()
        db.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,?)', (chain, grant, key, e.project, 1))
    paired = manifest(e)
    with e.ws.connection() as db:
        db.execute('UPDATE chain_model_links SET request_key=? WHERE grant_id=? AND request_key=?',
                   ('no-paired-receipt', grant, key))
    missing = manifest(e)
    assert set(missing['blockers']) - set(paired['blockers']) & {
        'unknown_consumption', 'unreconciled_model_reservation'}
    assert missing['manifest_hash'] != paired['manifest_hash']


def test_audit_good_protection_after_bad_record(published):
    e = published
    p = panel(e)
    body = packet(p)
    entry = append(e, body)
    key = entry.pop('record_hash')
    invalid = 'result.json#/unverified-private-pointer'
    entry['protected_refs'] = entry['evidence_refs'] = [invalid]
    entry['record_hash'] = seal(entry)
    with e.ws.connection() as db:
        db.execute('UPDATE research_process_observations SET record_hash=?,document=? WHERE record_hash=?',
                   (entry['record_hash'], canonical(entry), key))
    bad_only = manifest(e)
    good_ref = next(ref for ref in p['allowed_refs'] if ref not in body['protected_refs'])
    append(e, dict(body, observed='Independent valid protection', evidence_refs=[good_ref], protected_refs=[good_ref]))
    mixed = manifest(e)
    reason = 'observation_chain_or_protection_unverified'
    for m in (bad_only, mixed):
        assert reason in m['runs'][0]['blockers'] and e.aid + ':' + reason in m['blockers']
    assert mixed['manifest_hash'] != bad_only['manifest_hash']
    assert set(mixed['runs'][0]['observations']['protected_refs']) == {good_ref}
