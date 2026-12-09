"""Project closure QA: real ASGI writes, synthetic workspace, no worker or transport."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier, Event

import pytest

from app.research_lab import execution
from test_research_lab_closure_manifest import append, manifest, seed, tree
from test_research_lab_dialogue_u2 import create, env
from test_research_lab_live_result import published
from test_research_lab_process_observations import packet, panel, post
from test_research_lab_u3_start import approved, start


def path(e, suffix, project=None):
    return f'/projects/{project or e.project}/{suffix}'


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def readonly(e, call):
    before = tree(e.ws.root)
    count = len(e.calls)
    response = call()
    assert tree(e.ws.root) == before and len(e.calls) == count
    return response


def status(e):
    return ok(readonly(e, lambda: e.client.get(path(e, 'closure-status'))))


def blocked(e, call):
    response = readonly(e, call)
    assert response.status_code == 409, response.text


def chain_request(e, project):
    endpoint = path(e, 'chain', project)
    scope = ok(e.client.get(endpoint))['scope_hash']
    return lambda: e.client.post(endpoint, json=dict(scope_hash=scope, confirm_limits=True, ttl_seconds=300,
        limits=dict(model_calls=1, tokens=1000, cost_micros=100, compute_attempts=1, rounds=1)))


@pytest.fixture
def pending(env):
    env.project, env.aid = approved(env)
    assert ok(env.client.get(path(env, 'runs')))['can_start']
    with env.ws.connection(readonly=True) as db:
        env.plan = json.loads(db.execute('SELECT document FROM flow_v2_plans WHERE project_id=?',
                                         (env.project,)).fetchone()[0])
    seed(env, env.project, 701, 'failed')  # Real pending approval plus a completed historical start.
    return env


def preview(e, reasons=()):
    choices = [dict(approval_id=e.aid, kind='outside', reason=text) for text in reasons]
    body = dict(manifest_hash=manifest(e)['manifest_hash'], exclusions=choices)
    return ok(readonly(e, lambda: e.client.post(path(e, 'closure-preview'), json=body)))


def intent(review):
    assert review['can_close'], review['blockers']
    return dict(manifest_hash=review['manifest_hash'], exclusions=review['exclusions'],
                preview_hash=review['preview_hash'], confirm_close=True)


def confirm(e, body):
    return e.client.post(path(e, 'closure-confirmation'), json=body)


def non_db_files(e):
    return {p: h for p, h in tree(e.ws.root).items() if e.ws.root/p != e.ws.db_path}


def test_preview_binds_reason_and_requires_explicit_consent(published):
    e = published
    assert status(e)['closed'] is False
    first, second = [preview(e, [r]) for r in ('Outside requested window', 'Outside selected population')]
    assert first['manifest_hash'] == second['manifest_hash']
    assert first['preview_hash'] != second['preview_hash']
    body = intent(first)
    blocked(e, lambda: confirm(e, dict(body, exclusions=second['exclusions'])))
    for invalid in ({k: v for k, v in body.items() if k != 'confirm_close'}, dict(body, confirm_close=False)):
        assert readonly(e, lambda: confirm(e, invalid)).status_code in (409, 422)
    assert not status(e)['closed']


def test_stale_evidence_rejects_without_lock_or_export(published):
    e = published
    body = intent(preview(e))
    append(e, packet(panel(e)))
    blocked(e, lambda: confirm(e, body))
    assert not status(e)['closed']
    current = intent(preview(e))
    assert current['manifest_hash'] != body['manifest_hash'] and current['preview_hash'] != body['preview_hash']


@pytest.mark.parametrize('conflicting', [False, True], ids=['duplicate', 'same-epoch-conflict'])
def test_concurrent_confirmation(published, conflicting):
    e = published
    frozen = manifest(e)
    first = intent(preview(e, ['Outside selected population']))
    second = intent(preview(e, ['Outside requested window'])) if conflicting else first
    before, calls = non_db_files(e), len(e.calls)
    ready = Barrier(2)

    def submit(body):
        ready.wait(timeout=10)
        return confirm(e, body)

    with ThreadPoolExecutor(2) as pool:
        tasks = [pool.submit(submit, body) for body in (first, second)]
        responses = [task.result(timeout=20) for task in tasks]
    assert sorted(r.status_code for r in responses) == ([200, 409] if conflicting else [200, 200])
    winner = next(i for i, r in enumerate(responses) if r.status_code == 200)
    body = (first, second)[winner]
    saved = status(e)
    assert saved['closed'] and saved['manifest'] == frozen
    assert all(r.json() == saved for r in responses if r.status_code == 200)
    receipt = saved['receipt']
    assert receipt['epoch'] == frozen['epoch'] and receipt['project_id'] == e.project
    for key in ('preview_hash', 'exclusions', 'manifest_hash'):
        assert receipt[key] == body[key]
    assert receipt['operator'] == 'fixture-owner' and receipt['at'] and receipt['receipt_hash']
    assert ok(readonly(e, lambda: confirm(e, body))) == saved
    if conflicting:
        blocked(e, lambda: confirm(e, (first, second)[1-winner]))
    with e.ws.connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM project_closures WHERE project_id=?', (e.project,)).fetchone()[0] == 1
    assert non_db_files(e) == before and len(e.calls) == calls


def test_active_registry_blocks_close_until_released(published):
    from app.research_lab.project_closure import project_write
    e = published
    body = intent(preview(e))
    with project_write(e.ws.root, e.project):
        active = preview(e)
        assert not active['can_close'] and 'project_mutation_active' in active['blockers']
        blocked(e, lambda: confirm(e, body))
        assert not status(e)['closed']
    assert ok(confirm(e, body))['closed']


def test_start_first_blocks_close_and_invalidates_old_review(pending, monkeypatch):
    e = pending
    body = intent(preview(e))
    entered, release = Event(), Event()
    calls = []
    def fixed(*args, **kwargs):
        calls.append(True)
        entered.set()
        assert release.wait(20), 'fixed execution was not released'
        return dict(status='cancelled', attempt_id='b' * 32)

    monkeypatch.setattr(execution, 'execute', fixed)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(start, e, e.project, e.aid)
        try:
            assert entered.wait(10), 'approved ASGI start did not reach fixed execution'
            blocked(e, lambda: confirm(e, body))
            assert not status(e)['closed']
        finally:
            release.set()
        assert ok(future.result(timeout=10))['status'] == 'cancelled'
    assert calls == [True]
    blocked(e, lambda: confirm(e, body))
    assert not status(e)['closed']


def test_close_first_blocks_approved_start_before_compute(pending, monkeypatch):
    e = pending
    monkeypatch.setattr(execution, 'execute', lambda *a, **kw: pytest.fail('closed approval reached worker'))
    assert ok(confirm(e, intent(preview(e))))['closed']
    blocked(e, lambda: start(e, e.project, e.aid))
    assert e.aid not in {r['approval_id'] for r in ok(e.client.get(path(e, 'runs')))['items']}


def test_closed_other_writes_blocked_but_reads_and_other_project_work(published):
    e = published
    other = create(e)
    observe = packet(panel(e))
    chain = chain_request(e, e.project)
    before = non_db_files(e)
    count = len(e.calls)
    assert ok(confirm(e, intent(preview(e))))['closed']
    blocked(e, lambda: post(e, observe))
    blocked(e, chain)
    detail = ok(readonly(e, lambda: e.client.get(path(e, 'runs/' + e.aid + '/result'))))
    assert detail['provenance']['attempt_id'] == e.attempt['attempt_id']
    assert non_db_files(e) == before and len(e.calls) == count
    assert ok(chain_request(e, other)())['chain'] is not None
    assert not ok(e.client.get(path(e, 'closure-status', other)))['closed']


def test_closed_old_cancel_and_revocations_stop_before_business_logic(published, monkeypatch):
    from app.api import research_lab as api

    e = published
    with e.ws.connection(readonly=True) as db:
        grant = db.execute('SELECT grant_id FROM flow_grants WHERE project_id=?', (e.project,)).fetchone()[0]
    base = 'runs/' + e.aid
    saved = ok(confirm(e, intent(preview(e))))
    assert saved['closed']

    def unreachable(*args, **kwargs):
        pytest.fail('closed request reached cancel/revocation business logic')

    monkeypatch.setattr(api.run_control, 'cancel', unreachable)
    monkeypatch.setattr(api, '_write', unreachable)
    monkeypatch.setattr(api, '_proposal_status', unreachable)
    # The unguarded live handler returns 403 when disabled, never this guard's 409.
    for suffix, body in (
        (base + '/cancel', dict(attempt_id=e.attempt['attempt_id'],
                                fingerprint=e.attempt['fingerprint'], confirm_cancel=True)),
        (f'understanding-grants/{grant}/revoke', {}),
        (base + '/followup/proposals/live/revoke', dict(request_hash='a' * 64)),
    ):
        response = readonly(e, lambda: e.client.post(path(e, suffix), json=body))
        assert response.status_code == 409, (suffix, response.text)
    assert status(e) == saved


def test_bare_nonsignificance_cannot_exclude_via_api(published):
    from app.research_lab.planning import seal

    e = published
    control = preview(e, ['Outside requested window'])
    assert control['can_close']
    for kind in ('outside', 'duplicate'):
        choices = [dict(approval_id=e.aid, kind=kind, reason='不显著')]
        draft = dict(manifest_hash=control['manifest_hash'], exclusions=choices)
        # Even a self-consistent fingerprint is not authorization to exclude a negative result.
        body = dict(draft, preview_hash=seal(dict(project_id=e.project, **draft)), confirm_close=True)
        for suffix, payload in [('closure-preview', draft), ('closure-confirmation', body)]:
            r = readonly(e, lambda: e.client.post(path(e, suffix), json=payload))
            assert r.status_code in (409, 422), (suffix, r.text)
    assert not status(e)['closed']
