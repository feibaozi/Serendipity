"""Same-topic contract permission preserves old work and does not itself activate transport."""
import asyncio
from copy import deepcopy
import json
import sqlite3

import httpx
import pytest

from app.main import create_app
from app.research_lab import chain_budget
from app.research_lab import team_contract_continuation as continuation
from app.research_lab.planning import canonical, seal
from test_research_lab_data_registration import e
from test_team_design_readiness_api import test_current_entry_exposes_checks_and_never_approves_or_starts as run_readiness


def test_old_topic_records_contract_permission_without_reopening_tickets(e, monkeypatch):
    monkeypatch.setattr(chain_budget, 'TRIAL_DISPATCH_POLICY', 'method_validation_v1')
    run_readiness(e, monkeypatch, False, False)
    root = e.ws.root
    saved = json.loads((root / 'formal-readiness-proof.json').read_text(encoding='utf-8'))
    job = saved['job']
    path = root / ('team-review-' + job['review_version'] + '.sqlite')
    with sqlite3.connect(path) as db:
        before = db.execute('SELECT * FROM specialist_rounds ORDER BY rowid').fetchall()
    with e.ws.connection(readonly=True) as db:
        chain_before = db.execute('SELECT document FROM research_chains WHERE chain_id=?', (job['chain_id'],)).fetchone()[0]
        links_before = db.execute('SELECT count(*) FROM chain_model_links').fetchone()[0]

    async def probe():
        app = create_app()
        # Intake component only; resident processing is covered by the lifecycle test.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            url = f"/api/v2/research-lab/projects/{job['project_id']}/team-review/continuation"
            body = dict(review_version=job['review_version'], summary_receipt=job['plan']['summary_receipt'],
                target_policy=chain_budget.RESEARCH_CONTINUATION_POLICY, confirm_same_scope=True, confirm_contract=True)
            denied = await client.post(url, json=dict(body, confirm_same_scope=False))
            assert denied.status_code == 409
            malformed = await client.post(url, json=dict(body, confirm_contract='true'))
            assert malformed.status_code == 422
            stale = await client.post(url, json=dict(body, summary_receipt='0'*64))
            assert stale.status_code == 409
            response = await client.post(url, json=body)
            assert response.status_code == 201, response.text
            assert response.json()['state'] == 'recorded'
            assert response.json()['authorized_to_execute'] is False
            duplicate = await client.post(url, json=body)
            assert duplicate.json() == response.json()
        return response.status_code

    status = asyncio.run(probe())
    with sqlite3.connect(path) as db:
        after = db.execute('SELECT * FROM specialist_rounds ORDER BY rowid').fetchall()
    assert after[:len(before)] == before and len(after) == len(before)+1
    with e.ws.connection(readonly=True) as db:
        assert db.execute('SELECT document FROM research_chains WHERE chain_id=?', (job['chain_id'],)).fetchone()[0] == chain_before
        assert db.execute('SELECT count(*) FROM chain_model_links').fetchone()[0] == links_before
    with sqlite3.connect(path) as db:
        original = continuation.records(db, job['project_id'], job['review_version'])[0]
        continuation.require_authority(db, root, job['project_id'], job['review_version'], original['binding'])
        for field in ('chain_id', 'job_id', 'round_number', 'root_scope', 'original_authorization', 'original_policy', 'reviewed_by'):
            body = deepcopy({key:value for key,value in original.items() if key != 'binding'})
            if field == 'reviewed_by':
                body['event'][field] = 'other-owner'
            else:
                previous = body['event']['scope'][field]
                body['event']['scope'][field] = 2 if field == 'round_number' else '0'*len(previous)
            binding = seal(body)
            db.execute('SAVEPOINT forged_permission')
            db.execute('UPDATE specialist_rounds SET binding=?,body=? WHERE binding=?',
                (binding, canonical(body), original['binding']))
            with pytest.raises(ValueError):
                continuation.require_authority(db, root, job['project_id'], job['review_version'], binding)
            db.execute('ROLLBACK TO forged_permission')
            db.execute('RELEASE forged_permission')
    (root / 'contract-continuation-reproduction.json').write_text(json.dumps(dict(
        kind='fixed_provider_http_intake_component_contract_permission_only', http_status=status,
        original_review_version=job['review_version'], original_journal_prefix_unchanged=True,
        original_chain_unchanged=True, permission_rows_added=1, autonomous_activation_verified=False,
        previous_fixed_calls=len(saved['calls']), new_provider_calls=0,
        actual_official_model_calls=0, formal_approvals=0, formal_starts=0,
        limitation='Permission recorded only; resident owner activation and new work are not verified.'),
        indent=2), encoding='utf-8')
