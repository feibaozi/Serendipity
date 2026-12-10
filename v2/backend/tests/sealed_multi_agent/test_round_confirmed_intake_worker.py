"""Fixed normal resident intake after user confirmation, without a selected source."""
import asyncio
from copy import deepcopy
import getpass
import json
from pathlib import Path
import sqlite3
from time import monotonic
from threading import Event

import httpx

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_confirmed_question_is_dispatched_by_resident_after_client_exit(env, monkeypatch):
    e = env
    project = e.client.post('/projects', json={'original_text': e.p['original_text']}).json()['project_id']
    authorization = grant(e, project, quote(e, project))
    assert invoke(e, project, authorization).status_code == 200
    alignment = e.client.get('/projects/' + project + '/intent-alignment').json()
    confirmed = e.client.post('/projects/' + project + '/intent-confirmations', json=dict(
        expected_epoch=0, **alignment['proposal'], minimum_delivery='Coverage and access boundary.', confirm_intent=True))
    assert confirmed.status_code == 200, confirmed.text
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode='live', team_authorization='a'*64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, 'configured_route', lambda: deepcopy(ROUTE))
    calls = []
    finish_second = Event()

    def sender(route, messages, output, *, before_send, build_messages, native_request=False):
        purpose = build_messages.__self__.purpose.split(':')[1]
        assert not native_request
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if purpose == 'owner_work' else None
        before_send()
        calls.append(dict(purpose=purpose, stage=stage))
        if purpose == 'custodian':
            assert finish_second.wait(30), 'test did not release the second formal reply'
        if stage == 'lead':
            minimum = body['current_business_request']['minimum_delivery']
            assert minimum == confirmed.json()['minimum_delivery']
            raw = dict(business_decision=dict(initial_answer='Check catalogue availability.',
                minimum_delivery=minimum, assignments=[dict(task_ref=role, role=role,
                    goal='Report available scope.', completion_criteria='Preserve missing material limitations.',
                    refs=sorted(body['materials']), depends_on=[], method_delivery=None) for role in ('data', 'custodian')]))
        elif stage == 'summary':
            raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'stop_round'))
        else:
            raw = sample_reply(purpose, '_question', e.p['original_text'])
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    app = create_app()
    root = e.ws.root
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    def observe():
        journals = list(root.glob('team-review-*.sqlite'))
        events = []
        for journal in journals:
            with sqlite3.connect(journal.resolve().as_uri()+'?mode=ro', uri=True) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
                    events.extend(json.loads(raw)['event'] for raw, in db.execute('SELECT body FROM specialist_rounds ORDER BY rowid'))
        return events

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                panel = await client.get(base)
                assert panel.status_code == 200, panel.text
                version = panel.json()['review_version']
                response = await client.post(base+'/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert response.status_code == 202, response.text
            deadline = monotonic() + 60
            first_reply_seen = False
            while monotonic() < deadline:
                events = observe()
                collected = [event for event in events if event.get('op') == 'collect']
                if len(collected) == 1 and not first_reply_seen:
                    assert not any(call['stage'] == 'summary' for call in calls)
                    assert not any(event.get('op') == 'ready' for event in events)
                    first_reply_seen = True
                    finish_second.set()
                jobs = worker.jobs(root, project)
                if jobs and (jobs[0].state in ('completed', 'blocked', 'needs_reconciliation')
                             or jobs[0].reason == 'platform_execution_blocked'):
                    events = observe()
                    proof = dict(job=jobs[0].model_dump(), calls=calls,
                        events=[{key:event[key] for key in ('op','status','error','ticket','output_kind') if key in event} for event in events])
                    (root.parent/'confirmed-intake-proof.json').write_text(json.dumps(proof, indent=2), encoding='utf-8')
                    assert jobs[0].state == 'completed', proof
                    assert first_reply_seen
                    assert len([call for call in calls if call['stage']=='lead']) == 1
                    assert any(event.get('op')=='application' for event in events)
                    assert len([event for event in events if event.get('op')=='collect']) == 2
                    assert len([event for event in events if event.get('op')=='publish']) == 1
                    assert len([event for event in events if event.get('op')=='ready']) == 1
                    assert [event.get('phase') for event in events if event.get('op') == 'review'] == [
                        'returned', 'accepted', 'applied']
                    return
                await asyncio.sleep(.05)
            raise AssertionError(dict(jobs=[j.model_dump() for j in worker.jobs(root, project)], calls=calls,
                events=[{key:event[key] for key in ('op','status','error','ticket') if key in event} for event in observe()]))

    asyncio.run(run())
