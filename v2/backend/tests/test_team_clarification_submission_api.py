"""A confirmed owner answer returns to the original job through the normal API."""
import asyncio
from collections import Counter
from contextlib import closing
import getpass
import json
import sqlite3
from time import monotonic

import httpx
from jsonschema import Draft202012Validator

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch_summary, team_user_clarification
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_user_clarification import QUESTION


def test_confirmed_submission_wakes_the_same_team_job(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('What does excess turnover establish?', env.d['dataset_id'])
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, continued = [], []
    exact_answer = 'Analyze issuers and the overall market separately.'

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'clarification':
            response = sample_reply('clarification', 'dataset')
            response['ambiguity'] = dict(readings=['issuer', 'market'], boundary_example='Different denominators.',
                                         question=QUESTION)
        elif body['stage_origin']['stage'] == 'lead':
            response = dict(business_decision=dict(initial_answer='Clarify the observation unit.',
                minimum_delivery='Give a basis and limits.', assignments=[dict(task_ref='scope', role='clarification',
                    goal='Identify the unresolved unit.', completion_criteria='Ask one concrete question.',
                    refs=['dataset'], depends_on=[])]))
        else:
            business = body['current_business_request']
            evidence = business['evidence']
            submitted = evidence.get('user_clarifications', [])
            if submitted:
                actual, = submitted
                assert actual['answer'] == exact_answer and actual['question'] == QUESTION
                assert 'reply' not in evidence['items'][0]
                assert 'design.evidence_refs 只填当前 materials 中的原始键' in messages[0]['content']
                assert 'schema' not in business
                continued.append((body['version'], business['previous_summary_receipt'], actual['binding']))
            response = dict(business_decision=answer(evidence, 'stop_round' if submitted else 'ask_user'))
            if submitted:
                schema = json.loads(messages[0]['content'].split('JSON Schema: ', 1)[1])
                validator = Draft202012Validator(schema)
                assert validator.is_valid(response)
                assert not validator.is_valid(response['business_decision'])
        return dict(content=json.dumps(response), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def wait_for(action):
        deadline = monotonic() + 18
        while monotonic() < deadline:
            job, = worker.jobs(root, project)
            if job.state == 'completed' and (job.decision or {}).get('action') == action:
                return job
            assert job.state not in ('blocked', 'needs_reconciliation'), (job.state, job.reason, calls)
            await asyncio.sleep(.05)
        raise AssertionError((job.state, job.reason, calls))

    async def run():
        async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, client=('127.0.0.1', 41000)), base_url='http://127.0.0.1') as client:
            version = (await client.get(base)).json()['review_version']
            assert (await client.post(base+'/jobs', json=dict(review_version=version, allow_role_projection=True))).status_code == 202
            first = await wait_for('ask_user')
            prior = first.decision['summary_receipt']
            panel = (await client.get(base)).json()
            option, = panel['clarification_questions']
            assert option['question'] == QUESTION
            payload = dict(expected_version=version, expected_summary=prior, branch=option['task_id'], answer=exact_answer)
            path = base+'/clarification'
            assert (await client.post(path, json=payload | dict(confirm_official_model=False))).status_code == 422
            assert (await client.post(path, json=payload | dict(confirm_official_model=True, branch='0'*64))).status_code == 409
            assert (await client.post(path, json=payload | dict(confirm_official_model=True, answer=r'C:\raw.csv'))).status_code == 409
            assert (await client.post(path, headers={'Origin':'https://example.test'},
                json=payload | dict(confirm_official_model=True))).status_code == 403
            assert Counter(calls) == Counter(owner_work=2, clarification=1)
            submissions = await asyncio.gather(*(client.post(path, json=payload | dict(confirm_official_model=True))
                                                 for _ in range(2)))
            assert all(item.status_code == 202 for item in submissions), [item.text for item in submissions]
            receipt = submissions[0].json()
            assert receipt == submissions[1].json() and not receipt['authorized_to_execute']
            second = await wait_for('round_stopped')
            assert second.job_id == first.job_id and second.chain_id == chain and second.review_version == version
            assert second.decision['summary_receipt'] != prior
            assert continued == [(version, prior, receipt['binding'])]
            assert not (await client.get(base)).json().get('clarification_questions')
            with closing(sqlite3.connect(worker.review.context(root, project)[3].as_uri()+'?mode=ro', uri=True)) as db:
                assert team_user_clarification.bindings(db, project, version) == [receipt['binding']]
                assert team_dispatch_summary.require_owner_summary(db, version, prior)['binding'] == prior
            with env.ws.connection(readonly=True) as db:
                assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
            assert Counter(calls) == Counter(owner_work=3, clarification=1)

    asyncio.run(run())
