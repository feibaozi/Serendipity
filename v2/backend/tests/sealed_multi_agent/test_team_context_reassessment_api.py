"""Fixed-provider reproduction of a historically omitted confirmed intent.

Only setup disables the new intake guard and removes a fact from the encoder,
to create the former accepted failure through normal paid service entrances.
The actual reassessment uses unmodified production intake/worker/transport.
This is engineering evidence, not autonomous research or a real user approval.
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

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_context_reassessment as reassessment
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summaries
from app.research_lab import team_owner_work as owners, team_user_clarification as clarifications
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import canonical, seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_user_clarification import QUESTION


def test_omitted_paid_intent_is_reassessed_and_original_owner_repairs_repeated_question(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('Do extreme issuer or market moves precede a reversal?', env.d['dataset_id'])
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=900, mode='live', team_authorization='a' * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, packets = [], []
    client_left = Event()
    exact_answer = 'Analyze issuers and the overall market separately.'
    technical_attempts = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        assert output is None
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append(dict(slot=slot, stage=stage))
        packets.append(deepcopy(body))
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Separate intent from candidate method design.',
                minimum_delivery='Give a candidate design and known evidence limits.', assignments=[dict(
                    task_ref=role, role=role, goal='Review the provided material within this role.',
                    completion_criteria='Return a candidate design, limits, or one necessary intent question.',
                    refs=sorted(body['materials']), depends_on=[],
                    method_delivery='candidate' if role == 'method' else None)
                    for role in ('data', 'method', 'clarification')]))
        elif slot == 'clarification':
            raw = sample_reply('clarification', 'dataset')
            raw['ambiguity'] = dict(readings=['issuer', 'market'], boundary_example='Different denominators.',
                                    question=QUESTION)
        elif slot in ('data', 'method'):
            raw = sample_reply(slot, 'dataset')
        else:
            assert stage == 'summary', (slot, stage)
            evidence = body['current_business_request']['evidence']
            if evidence.get('context_reassessments'):
                assert client_left.wait(timeout=30), 'client must leave before fixed reassessment reply'
                fact, = evidence['user_clarifications']
                assert fact['question'] == QUESTION and fact['answer'] == exact_answer
                technical_attempts.append(dict(owner_work_id=body['owner_work_id'],
                    binding=body['binding'], repair_context=deepcopy(body['repair_context'])))
                if len(technical_attempts) == 1:
                    # Engineering fixture deliberately repeats the answered question.
                    raw = dict(business_decision=answer(evidence, 'ask_user'))
                else:
                    assert len(technical_attempts) == 2
                    assert 'unanswered_adopted_question_required' in json.dumps(body['repair_context'])
                    raw = dict(business_decision=answer(evidence, 'stop_round'))
                    raw['business_decision']['reason'] = 'Confirmed intent is already available; retain limits without asking again.'
            else:
                # Before the technical marker the legacy setup encoder omits the
                # confirmed fact, reproducing the historical accepted ask_user.
                assert not evidence.get('user_clarifications')
                raw = dict(business_decision=answer(evidence, 'ask_user'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'
    original_encoder = transport._Provider._messages

    def historical_omission(projected):
        wire = original_encoder(projected)
        if 'messages' in projected:
            return wire  # Previously paid wires are already immutable facts.
        body = json.loads(wire[1]['content'])
        business = body.get('current_business_request', {})
        if business.get('stage') == 'summary' and not business['evidence'].get('context_reassessments'):
            business['evidence'].pop('user_clarifications', None)
            wire = deepcopy(wire)
            wire[1]['content'] = canonical(body)
        return wire

    async def until(predicate):
        deadline = monotonic() + 180
        while monotonic() < deadline:
            job, = worker.jobs(root, project)
            if predicate(job):
                return job
            assert job.state not in ('blocked', 'needs_reconciliation'), (job.model_dump(), calls)
            await asyncio.sleep(.05)
        raise AssertionError((worker.jobs(root, project), calls))

    async def run():
        # Explicit engineering-only historical scene creation. Neither the
        # reassessment nor its model replies use these patches.
        with monkeypatch.context() as legacy:
            legacy.setattr(reassessment, 'require_new_question', lambda *args, **kwargs: None)
            legacy.setattr(transport._Provider, '_messages', staticmethod(historical_omission))
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                version = (await client.get(base)).json()['review_version']
                response = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert response.status_code == 202, response.text
                first = await until(lambda job: job.state == 'completed')
                assert first.decision['action'] == 'ask_user'
                panel = (await client.get(base)).json()
                option, = panel['clarification_questions']
                assert option['question'] == QUESTION
                response = await client.post(base + '/clarification', json=dict(expected_version=version,
                    expected_summary=first.decision['summary_receipt'], branch=option['task_id'],
                    answer=exact_answer, confirm_official_model=True))
                assert response.status_code == 202, response.text
                answer_receipt = response.json()
                broken = await until(lambda job: job.state == 'completed'
                    and job.decision['summary_receipt'] != first.decision['summary_receipt'])
                assert broken.decision['action'] == 'ask_user'
                panel = (await client.get(base)).json()
                assert panel['clarification_questions'] == []

        # Guard and encoder have been restored, and the setup resident stopped.
        path = worker.review.context(root, project)[3]
        old_summary = broken.decision['summary_receipt']
        with closing(sqlite3.connect(path)) as db:
            frozen_summary = deepcopy(summaries.require_owner_summary(db, version, old_summary))
            assert frozen_summary['event']['evidence']['user_clarifications'][0]['binding'] == answer_receipt['binding']
            frozen_journal = list(db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid'))
        with env.ws.connection(readonly=True) as db:
            frozen_receipts = list(db.execute('SELECT request_key,input_document,result FROM model_receipts ORDER BY rowid'))
            old_wire = json.loads(frozen_receipts[-1][1])
            assert not json.loads(old_wire[1]['content'])['current_business_request']['evidence'].get('user_clarifications')
        before = len(calls)
        payload = dict(review_version=version, summary_receipt=old_summary)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            response = await client.post(base + '/context-reassessment', json=dict(payload, summary_receipt='f' * 64))
            assert response.status_code == 409, response.text
            response = await client.post(base + '/context-reassessment', json=payload)
            assert response.status_code == 201, response.text
            marker = response.json()
            assert marker['state'] == 'recorded' and marker['authorized_to_execute'] is False
            response = await client.post(base + '/context-reassessment', json=payload)
            assert response.status_code == 201 and response.json() == marker, response.text
        assert len(calls) == before
        client_left.set()

        async with app.router.lifespan_context(app):
            final = await until(lambda job: job.state == 'completed'
                and job.decision['summary_receipt'] != old_summary)
            assert final.job_id == first.job_id and final.chain_id == chain
            assert final.decision['action'] == 'round_stopped'
            assert len(technical_attempts) == 2 and technical_attempts[0]['owner_work_id'] == technical_attempts[1]['owner_work_id']
            with closing(sqlite3.connect(path)) as db:
                assert summaries.require_owner_summary(db, version, old_summary) == frozen_summary
                assert list(db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid LIMIT ?',
                    (len(frozen_journal),))) == frozen_journal
                saved = summaries.require_owner_summary(db, version, final.decision['summary_receipt'])
                assert saved['event']['previous_summary_receipt'] == old_summary
                owner = owners.replay(db, version, technical_attempts[0]['owner_work_id'])
                assert [step['status'] for step in owner['steps']] == ['rejected', 'accepted']
                assert owner['steps'][0]['safe_errors']['issues'] == [dict(
                    path=['business_decision', 'next_step'], rule='unanswered_adopted_question_required')]
                assert clarifications.bindings(db, project, version) == [answer_receipt['binding']]
                markers = [row for row in dispatch._history(db, version) if row['event']['op'] == 'context_reassessment']
                assert len(markers) == 1 and markers[0]['binding'] == marker['binding']
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                public = (await client.get(base)).json()
                assert public['summary_receipt'] == final.decision['summary_receipt']
                assert not public.get('clarification_questions')
                # Current summary has moved: the old request cannot create a
                # second reassessment or another model call.
                retried = await client.post(base + '/context-reassessment', json=payload)
                assert retried.status_code in (201, 409), retried.text
            assert len(calls) == before + 2
            with env.ws.connection(readonly=True) as db:
                assert list(db.execute('SELECT request_key,input_document,result FROM model_receipts ORDER BY rowid LIMIT ?',
                    (len(frozen_receipts),))) == frozen_receipts
                receipts = [dict(ticket=row[0], status=json.loads(row[1])['status'])
                    for row in db.execute('SELECT request_key,result FROM model_receipts ORDER BY rowid')]
                assert len(receipts) == len(calls) and all(item['status'] == 'returned' for item in receipts)
                assert db.execute('SELECT COUNT(*) FROM flow_v2_approvals').fetchone()[0] == 0
                assert db.execute('SELECT COUNT(*) FROM flow_v2_starts').fetchone()[0] == 0
            with closing(sqlite3.connect(root / 'team-jobs.sqlite')) as db:
                wake = seal(['context_reassessment', final.job_id, marker['binding'], old_summary])
                assert db.execute('SELECT COUNT(*) FROM receipt_wakes WHERE job_id=? AND ticket=?',
                    (final.job_id, wake)).fetchone()[0] == 1
            (root / 'context-reassessment-resident-proof.json').write_text(json.dumps(dict(
                kind='fixed_provider_historical_projection_omission_and_normal_context_reassessment',
                engineering_setup=['new_guard_disabled_only_during_setup', 'legacy_encoder_omits_confirmed_intent_only_during_setup'],
                first=first.model_dump(), broken=broken.model_dump(), final=final.model_dump(), marker=marker,
                answer_binding=answer_receipt['binding'], technical_attempts=technical_attempts, calls=calls,
                receipts=receipts, saved_summary=saved, public=public, client_left_before_reassessment=client_left.is_set(),
                old_journal_and_paid_receipts_unchanged=True, actual_official_model_calls=0,
                formal_approvals=0, formal_starts=0, autonomous_research_choices=False),
                ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'context-reassessment-resident-observation.json').write_text(json.dumps(dict(calls=calls,
            technical_attempts=technical_attempts, jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')
