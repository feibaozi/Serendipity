"""Fixed supplier + synthetic source, normal HTTP jobs/lifespan/worker recovery."""
import asyncio
from copy import deepcopy
import getpass
import json
from pathlib import Path
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_role_transport as transport, research_team_tools as tools, research_team_worker as worker
from app.main import create_app
from app.research_lab import library_qualification as q, specialist_rounds, team_dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.execution import digest
from test_library_qualification import library, metadata, env
from test_research_lab_dialogue_u2 import ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('point', ['request_after', 'manifest_before', 'manifest_after', 'snapshot_after',
                                   'original_after', 'result_after', 'register_after', 'independent', 'rejected_result_after'])
def test_original_qualification_and_registration_resume_in_normal_worker(library, monkeypatch, point):
    e, source, source_path, intent, _ = library
    source_hash = digest(source_path)
    q.admit(e.ws.root, source, authority_ref='fixture:qualification-recovery')
    project = e.client.post('/projects', json={'original_text': e.p['original_text']}).json()['project_id']
    assert invoke(e, project, grant(e, project, quote(e, project))).status_code == 200
    aligned = e.client.get('/projects/' + project + '/intent-alignment').json()
    assert e.client.post('/projects/' + project + '/intent-confirmations', json=dict(expected_epoch=0,
        **aligned['proposal'], minimum_delivery='Check and register the synthetic source.', confirm_intent=True)).status_code == 200
    chain = ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a'*64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, 'configured_route', lambda: deepcopy(ROUTE))
    parked, restarted = Event(), Event()
    calls, scans, deliveries, registrations = [], [], [], []
    boundary = {}
    def stop():
        parked.set()
        raise worker.review.RoleReceiptPending('Fixed local action interruption')
    def sender(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        assert not native_request
        purpose = build_messages.__self__.purpose.split(':')[1]
        calls.append(purpose)
        body = json.loads(messages[1]['content'])
        if purpose == 'owner_work':
            if body['stage_origin']['stage'] == 'lead':
                raw = dict(business_decision=dict(initial_answer='Check the synthetic source.',
                    minimum_delivery=body['current_business_request']['minimum_delivery'], assignments=[dict(
                        task_ref='synthetic', role='data', goal='Qualify and register the synthetic source.',
                        completion_criteria='Return the registration and limitations.', refs=sorted(body['material_directory']),
                        depends_on=[], method_delivery=None)]))
            else:
                raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'stop_round'))
            if point == 'independent' and body['stage_origin']['stage'] == 'lead':
                raw['business_decision']['assignments'].append(dict(task_ref='independent',role='display',
                    goal='State the delivery limits.', completion_criteria='Return a layout limitation.',
                    refs=sorted(body['material_directory']),depends_on=[],method_delivery=None))
        elif purpose == 'data':
            raw = dict(tool_request=intent)
        elif purpose == 'display':
            raw = sample_reply('display', '_question', e.p['original_text'])
        else:
            assert purpose == 'tool_data'
            receipt = json.loads(messages[-1]['content'])
            deliveries.append(receipt)
            if point == 'rejected_result_after':
                assert calls.count('tool_data') == 1 and 'operation' not in boundary['rejection']
                raw = sample_reply('data', '_question', e.p['original_text'])
            elif calls.count('tool_data') == 1:
                assert boundary['manifest']['record']['result']['status'] == 'available'
                raw = dict(tool_request=dict(op='library_register', qualification_ref=receipt['source_ref'],
                                            reason='Use this qualified synthetic source.'))
            else:
                assert calls.count('tool_data') == 2 and registrations[-1]['operation'] == 'library_register'
                raw = sample_reply('data', '_question', e.p['original_text'])
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    original_scan, original_write, original_replace = q._scan_file, q._write, q.os.replace
    original_perform, original_accept, original_register = tools._perform, tools.accept, q.register
    def scan(*args, **kwargs):
        scans.append(1)
        return original_scan(*args, **kwargs)
    def write(path, value):
        is_manifest = path.parent.name == 'actions' and path.suffix == '.json'
        if is_manifest and point == 'manifest_before' and not restarted.is_set():
            stop()
        original_write(path, value)
        if is_manifest:
            boundary['manifest'] = deepcopy(value)
            if point == 'manifest_after' and not restarted.is_set():
                stop()
        if (path.parent.name == 'library_qualification' and len(path.stem) == 64
                and point == 'original_after' and not restarted.is_set()):
            stop()
    def replace(src, dst):
        original_replace(src, dst)
        if (Path(src).parent == q._directory(e.ws.root)/'actions'
                and Path(dst).parent == q._directory(e.ws.root) and Path(dst).suffix == '.parquet'):
            if point == 'snapshot_after' and not restarted.is_set():
                action = boundary['manifest']['context']['action']
                manifest, staged = q._action_paths(e.ws.root, action)
                boundary['snapshot_stop'] = dict(manifest_exists=manifest.is_file(),
                    snapshot_exists=Path(dst).is_file(), staged_exists=staged.exists(),
                    original_exists=Path(dst).with_suffix('.json').exists(),
                    snapshot_sha256=digest(dst), qualification_id=Path(dst).stem)
                assert boundary['snapshot_stop']['manifest_exists']
                assert boundary['snapshot_stop']['snapshot_exists']
                assert not boundary['snapshot_stop']['staged_exists']
                assert not boundary['snapshot_stop']['original_exists']
                stop()
    def perform(*args, **kwargs):
        if point == 'rejected_result_after':
            boundary['perform_count'] = boundary.get('perform_count', 0) + 1
            manifest, _ = q._action_paths(args[0], kwargs['action'])
            original_write(manifest, {})
        if args[3]['intent']['op'] == 'library_qualify' and point in ('request_after','independent') and not restarted.is_set():
            stop()
        return original_perform(*args, **kwargs)
    def accept(*args, **kwargs):
        result = original_accept(*args, **kwargs)
        if point == 'rejected_result_after' and not restarted.is_set():
            assert result == dict(status='rejected', reason='library action manifest integrity or scope changed')
            boundary['rejection'] = deepcopy(result)
            stop()
        if result.get('operation') == 'library_qualify' and point == 'result_after' and not restarted.is_set():
            stop()
        return result
    def register(*args, **kwargs):
        result = original_register(*args, **kwargs)
        registrations.append(result)
        if point == 'register_after' and not restarted.is_set():
            stop()
        return result
    for name, value in (('_scan_file', scan), ('_write', write), ('register', register)):
        monkeypatch.setattr(q, name, value)
    monkeypatch.setattr(q.os, 'replace', replace)
    monkeypatch.setattr(tools, '_perform', perform)
    monkeypatch.setattr(tools, 'accept', accept)
    consume = worker._consume_job
    def suspend(*args, **kwargs):
        if parked.is_set() and not restarted.is_set():
            return False
        return consume(*args, **kwargs)
    monkeypatch.setattr(worker, '_consume_job', suspend)
    def ledger():
        with e.ws.connection(readonly=True) as db:
            return {table:[tuple(row) for row in db.execute('SELECT * FROM ' + table + ' ORDER BY rowid')]
                    for table in ('model_grants', 'model_receipts', 'chain_model_links')}
    async def wait(predicate):
        until = monotonic() + 30
        while monotonic() < until:
            jobs = worker.jobs(e.ws.root, project)
            if jobs and predicate(jobs[0]):
                return jobs[0]
            await asyncio.sleep(.025)
        raise AssertionError((jobs, calls, scans))
    async def run():
        app = create_app()
        base = f'/api/v2/research-lab/projects/{project}/team-review'
        async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            version = (await client.get(base)).json()['review_version']
            response = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
            assert response.status_code == 202, response.text
            first = await wait(lambda job: parked.is_set() and job.state in ('waiting', 'needs_reconciliation'))
        before, before_scans = ledger(), len(scans)
        assert before_scans == (0 if point in ('request_after','independent','rejected_result_after') else 1)
        if point == 'independent':
            path = worker.review.context(e.ws.root, project)[3]
            with specialist_rounds.read_snapshot(path) as db:
                tasks = team_dispatch.status(db, version)['tasks'].values()
                independent, = (task for task in tasks if task['role'] == 'display')
                assert independent['state'] == 'returned'
        if point == 'register_after':
            assert len(registrations) == 1
        restarted.set()
        app = create_app()
        async with app.router.lifespan_context(app):
            final = await wait(lambda job: job.state == 'completed')
        assert final.job_id == first.job_id and final.chain_id == chain
        after = ledger()
        for table, rows in before.items():
            assert all(row in after[table] for row in rows), table
        assert calls.count('data') == 1
        assert calls.count('tool_data') == (1 if point == 'rejected_result_after' else 2)
        assert len(scans) == (0 if point == 'rejected_result_after' else 2 if point == 'manifest_before' else 1)
        assert len(deliveries) == (1 if point == 'rejected_result_after' else 2)
        assert digest(source_path) == source_hash
        if point == 'snapshot_after':
            assert len(scans) - before_scans == 0
            assert boundary['snapshot_stop']['snapshot_sha256'] == boundary['manifest']['record']['snapshot_sha256']
            assert boundary['snapshot_stop']['qualification_id'] == boundary['manifest']['record']['result']['qualification_id']
            (e.ws.root.parent/'snapshot-after-proof.json').write_text(json.dumps(dict(
                boundary=boundary['snapshot_stop'], scans_before_restart=before_scans,
                scans_after_restart=len(scans), recovery_decode_scans=0,
                original_model_rows_unchanged=True, initial_data_sends=calls.count('data'),
                fixed_author_continuations=calls.count('tool_data'), calls=calls), indent=2),encoding='utf-8')
        if point == 'rejected_result_after':
            assert boundary['perform_count'] == 1 and registrations == []
        else:
            record = boundary['manifest']['record']
            key = record['result']['qualification_id']
            assert digest(q._directory(e.ws.root)/(key+'.parquet')) == record['snapshot_sha256']
            assert all(row['dataset_id'] == 'library_dataset_' + key for row in registrations)
        if point == 'register_after':
            assert registrations[0] == registrations[1]
        path = worker.review.context(e.ws.root, project)[3]
        with specialist_rounds.read_snapshot(path) as db:
            tasks = team_dispatch.status(db, version)['tasks'].values()
            task, = (task for task in tasks if task['role'] == 'data')
            assert task['state'] == 'returned'
            rows = specialist_rounds.history(db, ['role_local_tools', version, 'data', task['binding']])
            if point == 'rejected_result_after':
                assert [row['event']['op'] for row in rows] == ['request', 'result']
                assert rows[1]['event']['result'] == boundary['rejection']
            else:
                assert [row['event']['op'] for row in rows] == ['request', 'result'] * 2
                assert rows[0]['binding'] == boundary['manifest']['context']['action']['action_id']
    asyncio.run(run())
