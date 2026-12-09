"""Old-topic contract intake to resident owner work; all research choices are fixed."""
import asyncio
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import chain_budget
from test_research_lab_data_registration import e
from test_team_design_readiness_api import test_current_entry_exposes_checks_and_never_approves_or_starts as run_readiness
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample


@pytest.mark.parametrize('assign', [False, True])
def test_contract_continuation_resident_preserves_original_work(e, monkeypatch, assign, unrecorded_policy=False):
    root = e.ws.root
    monkeypatch.setattr(chain_budget, 'TRIAL_DISPATCH_POLICY', None if unrecorded_policy else 'method_validation_v1')
    run_readiness(e, monkeypatch, False, False, unrecorded_policy=unrecorded_policy)
    original = json.loads((root/'formal-readiness-proof.json').read_text(encoding='utf-8'))['job']
    project, version = original['project_id'], original['review_version']
    path = root/('team-review-'+version+'.sqlite')
    with sqlite3.connect(path) as db:
        prefix = db.execute('SELECT * FROM specialist_rounds ORDER BY rowid').fetchall()
    with e.ws.connection(readonly=True) as db:
        chain = db.execute('SELECT document FROM research_chains WHERE chain_id=?', (original['chain_id'],)).fetchone()[0]
    design = original['plan']['preview']['design']
    client_left = Event()
    calls, old_tasks = [], set()

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'owner_work':
            assert client_left.wait(5), 'owner reply must follow client exit'
            assert body['stage_origin']['stage'] == 'summary'
            evidence = body['current_business_request']['evidence']
            assert evidence['contract_continuations'] and 'work_contract' in body['materials']
            assert json.loads(body['materials']['dataset']).get('dispatch_policy') == (None if unrecorded_policy else 'method_validation_v1')
            if not evidence.get('owner_assignments'):
                old_tasks.update(item['task_id'] for item in evidence['items'])
                assert all('reply' not in item for item in evidence['items'])
                if assign:
                    assert '"assign_work"' in messages[0]['content']
                    raw = dict(assign_work=dict(reason='Method remains unverified after the earlier design stage.',
                        approach='Use a discriminating controlled sample.', decision_use='Recommend only on trial evidence.',
                        tasks=[dict(task_ref='validate', role='method', goal='Validate the earlier candidate.',
                            completion_criteria='Actual trial or evidenced blocker.', refs=sorted(body['materials']),
                            depends_on=sorted(old_tasks), method_delivery='validated_method')]))
                else:
                    raw = dict(business_decision=answer(evidence, 'stop_round'))
            else:
                assert all('reply' not in item for item in evidence['items'] if item['task_id'] in old_tasks)
                raw = dict(business_decision=answer(evidence, 'stop_round'))
        elif slot == 'method':
            raw = dict(tool_request=dict(op='prototype_run', prototype=sample(), method_design=design))
        elif slot == 'tool_method':
            receipt = json.loads(messages[-1]['content'])
            assert receipt['local_tool_receipt']['status'] == 'matched'
            raw = sample_reply('method', 'dataset')
            raw.update(disposition='design', method_id=None, pilot=None, research_design=design,
                validation=dict(method_version=receipt['method_version'], trial_ref=receipt['source_ref'],
                    finding='Controlled sample behaviour only.'))
        else:
            raise AssertionError(('unexpected resend', slot))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    base = f'/api/v2/research-lab/projects/{project}/team-review'
    body = dict(review_version=version, summary_receipt=original['plan']['summary_receipt'],
        target_policy=chain_budget.RESEARCH_CONTINUATION_POLICY, confirm_same_scope=True, confirm_contract=True)

    async def run():
        app = create_app()
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                response = await client.post(base+'/continuation', json=body)
                assert response.status_code == 201, response.text
                binding = response.json()['binding']
            client_left.set()
            deadline = monotonic()+180
            while monotonic()<deadline:
                job, = worker.jobs(root, project)
                if job.state in ('blocked', 'needs_reconciliation') or (
                        job.state == 'completed' and (job.decision or {}).get('summary_receipt') != body['summary_receipt']):
                    break
                await asyncio.sleep(.05)
            assert job.state == 'completed', (job.model_dump(), calls)
            assert job.decision['summary_receipt'] != body['summary_receipt'], (job.model_dump(), calls)
            assert job.job_id == original['job_id'] and job.review_version == version
            assert calls == (['owner_work','method','tool_method','owner_work'] if assign else ['owner_work'])
            before = list(calls)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                duplicate = await client.post(base+'/continuation', json=body)
                assert duplicate.status_code == 201 and duplicate.json()['binding'] == binding
                repeated_upgrade = await client.post(base+'/continuation', json=dict(body,
                    summary_receipt=job.decision['summary_receipt']))
                assert repeated_upgrade.status_code == 409
                await client.get(base)
                assert (await client.post(base+'/jobs', json=dict(review_version=version, allow_role_projection=True))).json()['job_id'] == job.job_id
            assert calls == before
            with sqlite3.connect(path) as db:
                assert db.execute('SELECT * FROM specialist_rounds ORDER BY rowid').fetchall()[:len(prefix)] == prefix
            with e.ws.connection(readonly=True) as db:
                assert db.execute('SELECT document FROM research_chains WHERE chain_id=?', (job.chain_id,)).fetchone()[0] == chain
                assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
            (root/'contract-continuation-resident-proof.json').write_text(json.dumps(dict(
                kind='fixed_provider_resident_contract_continuation', assign=assign, calls=calls,
                client_left_before_owner_reply=client_left.is_set(), original_journal_prefix_unchanged=True,
                original_chain_unchanged=True, job=job.model_dump(), actual_official_model_calls=0,
                controlled_prototype_runs=int(assign), formal_approvals=0, formal_starts=0,
                research_answer_verified=False), ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        asyncio.run(run())
    finally:
        (root/'contract-continuation-resident-observation.json').write_text(json.dumps(dict(
            calls=calls, jobs=[j.model_dump() for j in worker.jobs(root, project)]), ensure_ascii=False, indent=2), encoding='utf-8')


def test_unrecorded_old_policy_can_adopt_explicit_contract_without_rewriting_chain(e, monkeypatch):
    test_contract_continuation_resident_preserves_original_work(e, monkeypatch, True, unrecorded_policy=True)
