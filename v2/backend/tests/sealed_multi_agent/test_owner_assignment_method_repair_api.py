"""New same-topic user intent to resident lead assignment and the next summary.

All role choices are fixed engineering responses. No real research choice,
prototype requirement, formal approval or actual supplier call is asserted.
"""
import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import dialogue, team_dispatch, team_dispatch_summary as summaries
from app.research_lab import team_user_delivery_intent as intent
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_owner_continuation_repairs_and_resumes_method_under_saved_predecessor(env, monkeypatch):
    continue_after_assignment = True
    root = env.ws.root
    question = '短期涨得过多是否容易回调，跌得过深是否容易反弹？'
    stage_minimum = '本轮只交候选设计的材料边界，不执行计算。'
    requested_minimum = '希望沿原题推进到一份具体可审计划；正式计算仍须另行批准并明确启动。'
    project = env.f.create(question, env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode='live', team_authorization='a' * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, 'configured_route', lambda: deepcopy(ROUTE))
    calls, owner_bodies, task_bodies = [], [], []
    client_left = Event()
    submitted = {}

    from test_team_prototype_runner import sample
    from app.research_lab import team_work_assignment, team_primary_repair, team_rejection
    design = dict(evidence_refs=['dataset'], steps=['Validate the controlled arithmetic sample.'],
        output='Controlled sample behavior only.', stop='User permission required for formal computation.', execution=None)
    repair_bases = []

    archived = [sample_reply('data', 'dataset'), sample_reply('custodian', 'dataset')]
    def assert_no_archived_reply(value):
        if isinstance(value, dict):
            assert all(value != reply for reply in archived)
            for item in value.values():
                assert_no_archived_reply(item)
        elif isinstance(value, list):
            for item in value:
                assert_no_archived_reply(item)
        elif isinstance(value, str):
            try:
                decoded = json.loads(value)
            except ValueError:
                return
            assert_no_archived_reply(decoded)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        assert output is None
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        if slot in ('method', 'tool_method', 'repair_method'):
            from app.research_lab.role_opinion_projection import SYNTHETIC_AUTHORITY
            assert SYNTHETIC_AUTHORITY in messages[0]['content']
            assert 'pending_data' not in json.dumps(body)
            assert_no_archived_reply(body)
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot, stage])
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='先盘点候选设计的材料边界。',
                minimum_delivery=stage_minimum, assignments=[dict(task_ref=role, role=role,
                    goal='说明职责内候选设计边界。', completion_criteria='保留已有材料与未决项。',
                    refs=sorted(body['materials']), depends_on=[], method_delivery=None)
                    for role in ('data', 'custodian')]))
        elif stage == 'summary':
            owner_bodies.append(deepcopy(body))
            business = body['current_business_request']
            evidence = business['evidence']
            delivery = evidence.get('user_delivery_intents', [])
            if delivery:
                assert client_left.is_set(), 'ordinary submitting client must already have left'
                assert business['question'] == question
                assert business['minimum_delivery'] == requested_minimum
                assert business['stage_minimum_delivery'] == stage_minimum
                assert business['question_minimum_delivery'] == dict(binding=submitted['binding'], text=requested_minimum)
                assert delivery[-1]['binding'] == submitted['binding']
                if not evidence.get('owner_assignments'):
                    raw = dict(assign_work=dict(reason='用户主动明确了本题新的交付目标。',
                        approach='保留旧盘点，取得独立候选方法工作后再审。',
                        decision_use='判断到具体可审计划还缺什么。', tasks=[dict(
                            task_ref='candidate-method', role='method', goal='为新的本题交付目标梳理候选方法。',
                            completion_criteria='交候选设计和明确限制，不把文字推荐当已验证方法。',
                            refs=sorted(body['materials']), depends_on=sorted(item['task_id'] for item in evidence['items']),
                            method_delivery='validated_method')]))
                    if continue_after_assignment:
                        raw['assign_work']['continuation'] = dict(summary='New task assigned.',
                            evidence_refs=sorted(body['materials']), unresolved='Its method work has not returned.',
                            approach='Review the returned method work.', decision_use='Decide what the plan still needs.',
                            next_action='continue', wait_for=None)
                else:
                    raw = dict(business_decision=answer(evidence, 'stop_round'))
            else:
                assert business['minimum_delivery'] == stage_minimum
                raw = dict(business_decision=answer(evidence, 'stop_round'))
        elif slot == 'repair_method':
            from app.research_lab.team_rejection import allows_task_continuation
            assert allows_task_continuation(body['evidence'])
            repair_bases.append(deepcopy(body['evidence']))
            path = worker.review.context(root, project)[3]
            with closing(sqlite3.connect(path)) as source_db:
                assert team_work_assignment.continues_current_summary(source_db, body['evidence']['version'],
                    body['evidence']['task_id'], body['evidence']['request_binding'])
            raw = dict(task_progress=dict(summary='The first recommendation lacks actual sample evidence.',
                evidence_refs=sorted(body['evidence']['materials']), unresolved='Need a controlled trial.',
                approach='Run the assigned controlled prototype.', decision_use='Recommend only the tested method version.',
                next_action='continue', wait_for=None))
        elif slot in ('method', 'tool_method'):
            task_bodies.append(deepcopy(body))
            if slot == 'method' and calls.count(['method', None]) == 1:
                raw = sample_reply('method', 'dataset')
                raw.update(disposition='design', method_id=None, pilot=None, research_design=design)
            elif slot == 'method':
                raw = dict(tool_request=dict(op='prototype_run', prototype=sample(), method_design=design))
            else:
                receipt = json.loads(messages[-1]['content'])
                assert receipt['local_tool_receipt']['status'] == 'matched'
                raw = sample_reply('method', 'dataset')
                raw.update(disposition='design', method_id=None, pilot=None, research_design=design,
                    validation=dict(method_version=receipt['method_version'], trial_ref=receipt['source_ref'],
                        finding='Actual controlled arithmetic run supports only this synthetic design.'))
        else:
            assert slot in ('data', 'custodian'), (slot, stage)
            task_bodies.append(deepcopy(body))
            raw = sample_reply(slot, 'dataset')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def until(predicate):
        deadline = monotonic() + 600
        while monotonic() < deadline:
            job, = worker.jobs(root, project)
            if predicate(job):
                return job
            if job.state in ('blocked', 'needs_reconciliation'):
                raise AssertionError((job.model_dump(), calls))
            await asyncio.sleep(.05)
        raise AssertionError((worker.jobs(root, project), calls))

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                version = (await client.get(base)).json()['review_version']
                response = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert response.status_code == 202, response.text
            first = await until(lambda job: job.state == 'completed')
        assert len(calls) == 4 and first.decision['action'] == 'round_stopped'
        journal = worker.review.context(root, project)[3]
        with closing(sqlite3.connect(journal)) as db:
            old = summaries.require_owner_summary(db, version, first.decision['summary_receipt'])
            frozen_rows = list(db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid'))
            old_tasks = team_dispatch.status(db, version)['tasks']
        with env.ws.connection(readonly=True) as db:
            frozen_receipts = list(db.execute('SELECT request_key,result,input_document FROM model_receipts ORDER BY rowid'))
            frozen_chain = db.execute('SELECT document FROM research_chains WHERE chain_id=?', (first.chain_id,)).fetchone()[0]
        payload = dict(review_version=version, summary_receipt=first.decision['summary_receipt'],
            source_message_id='1' * 64, minimum_delivery=requested_minimum,
            confirm_official_model=True, source_kind='manual_developer_transcription')
        denied = []
        # No lifespan is running during intake. Saving permission itself cannot send.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            cases = [dict(payload, confirm_official_model=False), dict(payload, confirm_official_model=1),
                {key: value for key, value in payload.items() if key != 'confirm_official_model'},
                dict(payload, summary_receipt='f' * 64), dict(payload, review_version='f' * 64),
                dict(payload, minimum_delivery='C:\\private\\series.parquet'),
                dict(payload, minimum_delivery='{"copied_raw_reply":true}')]
            for case in cases:
                response = await client.post(base + '/delivery-intent', json=case)
                assert response.status_code in (400, 409, 422), response.text
                denied.append(response.status_code)
            assert len(calls) == 4
            response = await client.post(base + '/delivery-intent', json=payload)
            assert response.status_code == 201, response.text
            submitted.update(response.json())
            assert submitted['authorized_to_execute'] is False and submitted['state'] == 'recorded'
            assert (await client.post(base + '/delivery-intent', json=payload)).json() == submitted
            unchanged = await client.post(base + '/delivery-intent', json=dict(payload, source_message_id='2' * 64))
            assert unchanged.status_code == 201 and unchanged.json() == dict(submitted, state='unchanged')
            conflict = await client.post(base + '/delivery-intent', json=dict(payload,
                source_message_id='3' * 64, minimum_delivery='不同的本题要求。'))
            assert conflict.status_code == 409, conflict.text
            assert len(calls) == 4
            current = (await client.get(base)).json()
            assert current['user_delivery_intents'][-1]['binding'] == submitted['binding']
        client_left.set()
        # The existing normal application worker, not an engineering callback,
        # now discovers the pending source and resumes this exact original job.
        async with app.router.lifespan_context(app):
            second = await until(lambda job: job.state == 'completed'
                and (job.decision or {}).get('summary_receipt') != first.decision['summary_receipt'])
            assert second.job_id == first.job_id and second.review_version == version
            assert len(calls) == 10, calls
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                assert (await client.post(base + '/delivery-intent', json=payload)).json() == submitted
                await client.get(base)
                public = (await client.get(base)).json()
                assert public['summary_receipt'] == second.decision['summary_receipt']
            assert len(calls) == 10
        with closing(sqlite3.connect(journal)) as db:
            assert list(db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid LIMIT ?',
                (len(frozen_rows),))) == frozen_rows
            assert summaries.require_owner_summary(db, version, first.decision['summary_receipt']) == old
            saved = summaries.require_owner_summary(db, version, second.decision['summary_receipt'])
            tasks = team_dispatch.status(db, version)['tasks']
            assert saved['event']['previous_summary_receipt'] == old['binding']
            assert all(tasks[key]['work_id'] == item['work_id'] for key, item in old_tasks.items())
            new_tasks = {key: item for key, item in tasks.items() if key not in old_tasks}
            assert len(new_tasks) == 1 and next(iter(new_tasks.values()))['role'] == 'method'
            assert next(iter(new_tasks.values()))['state'] == 'returned'
            assert intent.pending(db, version) == []
        with env.ws.connection(readonly=True) as db:
            receipts = list(db.execute('SELECT request_key,result,input_document FROM model_receipts ORDER BY rowid'))
            assert receipts[:len(frozen_receipts)] == frozen_receipts
            assert len(receipts) == 10 and all(json.loads(row[1])['status'] == 'returned' for row in receipts)
            assert db.execute('SELECT document FROM research_chains WHERE chain_id=?', (first.chain_id,)).fetchone()[0] == frozen_chain
            assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
            assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
        with closing(sqlite3.connect(root / 'team-jobs.sqlite')) as db:
            wake = seal(['user_delivery_intent', first.job_id, submitted['binding'], first.decision['summary_receipt']])
            assert db.execute('SELECT count(*) FROM receipt_wakes WHERE job_id=? AND ticket=?', (first.job_id, wake)).fetchone()[0] == 1
        assert calls.count(['data', None]) == calls.count(['custodian', None]) == 1
        assert calls.count(['method', None]) == 2
        assert calls.count(['repair_method', None]) == calls.count(['tool_method', None]) == 1
        with closing(sqlite3.connect(journal)) as db:
            assert len(repair_bases) == 1
            repair_base = team_rejection.replay(db, version, 'primary', repair_bases[0]['origin_ticket'])['origin']
            assert team_primary_repair.require_base(db, version, repair_base, current=False) == repair_base
            with pytest.raises(ValueError):
                team_primary_repair.require_base(db, version, repair_base, current=True)
            assert not team_work_assignment.continues_current_summary(db, version,
                repair_base['task_id'], repair_base['request_binding'])
            assert not team_work_assignment.continues_current_summary(db, version,
                next(iter(old_tasks)), old_tasks[next(iter(old_tasks))]['binding'])
        (root / 'user-delivery-intent-resident-proof.json').write_text(json.dumps(dict(
            kind='fixed_provider_normal_same_topic_user_delivery_intent', initial=first.model_dump(),
            final=second.model_dump(), intake=submitted, denied_statuses=denied, calls=calls,
            owner_inputs=owner_bodies, second_summary=saved, public=public, original_work_retained=True,
            old_receipts_and_journal_prefix_unchanged=True, submitting_client_left=True,
            actual_official_model_calls=0, formal_approvals=0, formal_starts=0,
            research_choices='fixed_engineering_only', prototype_runs=1, same_role_repair_and_resume=True,
            continue_after_assignment=continue_after_assignment), ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'user-delivery-intent-resident-observation.json').write_text(json.dumps(dict(
            calls=calls, jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')
