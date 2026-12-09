"""HTTP projection over fixed paid B facts; never a new business execution.

The closure row and operational diagnostic below are labelled engineering
fixtures. They prove only read projection, not user closure or fault recovery.
"""
import asyncio
from contextlib import closing
import json
import sqlite3
from datetime import datetime, timezone

import httpx

from app.api import research_lab as api, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner, team_summary_work
from app.research_lab import team_transport_state, chain_budget
from app.research_lab.planning import canonical, seal
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_lead_owner_transport import accept
from test_team_owner_execution_boundaries import decision
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_scheduling_status import snapshot
from test_research_lab_dialogue_u2 import ROUTE


def test_http_status_reuses_paid_facts_diagnostics_and_frozen_engineering_closure(initial_owner, env, monkeypatch):
    s = initial_owner
    root, project, version = s['root'], s['project'], s['version']
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    accept(s, s['packet'], decision())
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, version)['tasks'].values()
        sent = dispatch.dispatch(db, version, task['task_id'])
    other = s['workspace']
    # Another real project must never inherit the first project's queue or ledger.
    sibling = env.f.create('银行与科技盘中联动：fixed-engineering 只读封存投影。', env.d['dataset_id'])
    manifest = dict(project_id=sibling, evidence_level='fixed-engineering-read-projection', runs=[])
    manifest['manifest_hash'] = seal(manifest)
    closure_decision = dict(project_id=sibling, manifest_hash=manifest['manifest_hash'], exclusions=[])
    receipt = dict(closure_decision, preview_hash=seal(closure_decision),
        evidence_level='fixed-engineering-read-projection-no-user-confirmation')
    receipt['receipt_hash'] = seal(receipt)
    with other.connection() as db:
        db.execute('CREATE TABLE IF NOT EXISTS project_closures(project_id TEXT PRIMARY KEY,manifest TEXT NOT NULL,receipt TEXT NOT NULL)')
        db.execute('INSERT INTO project_closures VALUES(?,?,?)', (sibling, canonical(manifest), canonical(receipt)))

    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'
    observations = []

    async def observe(client, expected_task, *, expected_project='open', diagnostic=None):
        before, calls = snapshot(root), list(s['calls'])
        response = await client.get(base + '/scheduling-status')
        assert response.status_code == 200, response.text
        assert response.headers['cache-control'] == 'no-store'
        value = response.json()
        assert value['project_id'] == project and value['review_version'] == version
        assert value['project']['state'] == expected_project
        chain = chain_budget.project_status(root, project)['chain']
        assert value['authorization']['state'] == chain['effective_state']
        assert value['authorization']['team_authorization_present'] is bool(chain.get('team_authorization'))
        assert value['authorization']['description']
        actual, = value['tasks']
        assert actual['task_id'] == task['task_id'] and actual['state'] == expected_task
        assert actual['goal'] == task['goal'] and actual['completion_criteria'] == task['completion_criteria']
        jobs = await client.get(base + '/jobs')
        diagnostics = await client.get(base + '/scheduling-diagnostics')
        assert jobs.status_code == diagnostics.status_code == 200
        assert value['jobs'] == jobs.json() == [job.model_dump() for job in worker.jobs(root, project)]
        assert value['diagnostics'] == diagnostics.json() == worker.wake_diagnostics(root, project)
        assert value['transport'] == team_transport_state.project_status(root, project)
        assert value['transport'] and all(item['state'] == 'known_reply' for item in value['transport'])
        if diagnostic:
            item, = value['diagnostics']
            assert item['status'] == diagnostic and item['category'] == 'platform_execution'
            assert item['rule'] == 'role_preflight_invalid' and item['responsible'] == 'platform'
            assert 'private-platform-exception' not in json.dumps(value)
        assert (await client.get(base + '/scheduling-status')).json() == value
        sibling_response = await client.get(f'/api/v2/research-lab/projects/{sibling}/team-review/scheduling-status')
        assert sibling_response.status_code == 200 and sibling_response.headers['cache-control'] == 'no-store'
        sibling_view = sibling_response.json()
        assert sibling_view['project']['state'] == sibling_view['project']['closure_state'] == 'closed'
        assert chain_budget.project_status(root, sibling)['chain'] is None
        assert sibling_view['authorization']['state'] == 'missing'
        assert sibling_view['authorization']['team_authorization_present'] is False
        assert sibling_view['authorization']['description']
        assert not any(sibling_view[key] for key in ('jobs', 'tasks', 'owner_works', 'diagnostics', 'transport', 'attention'))
        assert (await client.get(f'/api/v2/research-lab/projects/{sibling}/team-review/scheduling-status')).json() == sibling_view
        assert snapshot(root) == before and s['calls'] == calls
        observations.append(dict(task_state=expected_task, project_state=expected_project,
            diagnostic=diagnostic, status=value, closed_projection=sibling_view))

    async def run():
        # No lifespan: these HTTP GETs must observe, never consume, the queue.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            queued = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
            assert queued.status_code == 202, queued.text
            row, = worker._rows(root, 'project_id=?', (project,))
            error = PlatformExecutionBlocked('role_preflight_invalid')
            error.__cause__ = RuntimeError('private-platform-exception')
            worker._record_wake_diagnostic(root, row, 'execution:' + task['task_id'], error)
            await observe(client, 'dispatched', diagnostic='active')
            worker._record_wake_diagnostic(root, row, 'execution:' + task['task_id'])
            with closing(sqlite3.connect(s['path'])) as db, db:
                dispatch.checkpoint(db, version, task['task_id'], binding=sent['binding'], progress=dict(
                    summary='Metadata checked; wait for new evidence before selecting another action.',
                    unresolved='Actual observations remain absent.', evidence_refs=['dataset'], next_action='wait',
                    wait_for=dict(kind='due', at='2099-01-01T00:00:00Z', purpose='Review updated source evidence.')))
            await observe(client, 'waiting_input', diagnostic='resolved')
            with closing(sqlite3.connect(s['path'])) as db, db:
                dispatch.wake_ready(db, version, now=datetime(2100, 1, 1, tzinfo=timezone.utc))
                continued = dispatch.dispatch(db, version, task['task_id'])
            raw = sample_reply('data', 'dataset')
            s['outputs'].append(raw)
            assert s['provider'].role('data', continued) == raw
            with closing(sqlite3.connect(s['path'])) as db, db:
                dispatch.collect(db, version, task['task_id'], binding=continued['binding'], reply=raw)
                episode = team_summary_work.select_episode(db, version, project)
                s['wid'] = owner.ensure(db, version, project, episode['stage_origin'], episode['activation'])
                packet = owner.prepare(db, version, s['wid'])
            final = answer(packet['current_business_request']['evidence'], 'stop_round')
            for item in final['items']:
                item.update(plan_readiness='blocked', delivery=dict(scope='required', status='blocked', work_id=item['work_id']))
            accept(s, packet, dict(business_decision=final))
            await observe(client, 'returned', expected_project='round_stopped', diagnostic='resolved')

    asyncio.run(run())
    with other.connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
    (root / 'scheduling-status-http-proof.json').write_text(json.dumps(dict(
        evidence_level='fixed-paid-source-and-http-projection-only', observations=observations,
        closure_evidence='fixed-engineering-frozen-row-no-user-confirmation', calls=s['calls'],
        formal_approvals=0, formal_starts=0, official_model_calls=0), ensure_ascii=False, indent=2), encoding='utf-8')
