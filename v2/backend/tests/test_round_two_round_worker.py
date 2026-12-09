"""Two genuine service publications, using fixed provider replies only."""
import asyncio
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_resident_applies_first_round_before_publishing_second(env, monkeypatch):
    e = env
    project = e.client.post('/projects', json={'original_text': e.p['original_text']}).json()['project_id']
    assert invoke(e, project, grant(e, project, quote(e, project))).status_code == 200
    alignment = e.client.get('/projects/' + project + '/intent-alignment').json()
    confirmation = e.client.post('/projects/' + project + '/intent-confirmations', json=dict(
        expected_epoch=0, **alignment['proposal'], minimum_delivery='Coverage and access boundary.', confirm_intent=True))
    assert confirmation.status_code == 200, confirmation.text
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode='live', team_authorization='a'*64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, 'configured_route', lambda: deepcopy(ROUTE))
    calls = []
    release = [Event(), Event()]
    gates_seen = set()

    def sender(route, messages, output, *, before_send, build_messages, native_request=False):
        purpose = build_messages.__self__.purpose.split(':')[1]
        assert not native_request
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if purpose == 'owner_work' else None
        before_send()
        calls.append(dict(purpose=purpose, stage=stage))
        if purpose == 'custodian':
            index = sum(item['purpose'] == 'custodian' for item in calls) - 1
            assert index < 2 and release[index].wait(45)
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Check available scope.',
                minimum_delivery=body['current_business_request']['minimum_delivery'],
                assignments=[dict(task_ref=role, role=role, goal='Report scope.',
                    completion_criteria='Preserve missing-material limitations.', refs=sorted(body['materials']),
                    depends_on=[], method_delivery=None) for role in ('data', 'custodian')]))
        elif stage == 'summary':
            number = sum(item['stage'] == 'summary' for item in calls)
            if number == 1:
                raw = dict(assign_work=dict(reason='Compare the two remaining coverage boundaries.', tasks=[dict(
                    task_ref='second-'+role, role=role, goal='Resolve the remaining scope boundary.',
                    completion_criteria='Report the boundary or a justified blockage.',
                    refs=sorted(body['materials']), depends_on=[], method_delivery=None)
                    for role in ('data', 'custodian')]))
            else:
                assert number == 2
                raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'stop_round'))
        else:
            raw = sample_reply(purpose, '_question', e.p['original_text'])
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    def observe():
        events = []
        for path in e.ws.root.glob('team-review-*.sqlite'):
            with sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
                    events.extend(json.loads(raw)['event'] for raw, in db.execute('SELECT body FROM specialist_rounds ORDER BY rowid'))
        return events

    def proof(events):
        value = dict(jobs=[j.model_dump() for j in worker.jobs(e.ws.root, project)], calls=calls,
            gates_seen=sorted(gates_seen), events=[{k:event[k] for k in (
                'op','phase','status','error','round_id','previous_round','task_ids','output_kind') if k in event} for event in events])
        (e.ws.root.parent/'two-round-worker-proof.json').write_text(json.dumps(value, indent=2), encoding='utf-8')
        return value

    async def run():
        try:
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                    panel = await client.get(base)
                    assert panel.status_code == 200, panel.text
                    response = await client.post(base+'/jobs', json=dict(
                        review_version=panel.json()['review_version'], allow_role_projection=True))
                    assert response.status_code == 202, response.text
                deadline = monotonic()+120
                while monotonic() < deadline:
                    events = observe()
                    collected = [event for event in events if event.get('op')=='collect']
                    for index in range(2):
                        if len(collected) == index*2+1 and index not in gates_seen:
                            assert sum(call['stage']=='summary' for call in calls) == index
                            assert sum(event.get('op')=='ready' for event in events) == index
                            gates_seen.add(index)
                            release[index].set()
                    job, = worker.jobs(e.ws.root, project)
                    if (job.state in ('completed','blocked','needs_reconciliation')
                            or job.state == 'waiting' and job.reason == 'platform_execution_blocked'):
                        saved = proof(events)
                        assert job.state == 'completed', saved
                        assert gates_seen == {0,1}, saved
                        assert [call['purpose'] for call in calls].count('data') == 2
                        assert [call['purpose'] for call in calls].count('custodian') == 2
                        assert sum(call['stage']=='lead' for call in calls) == 1
                        assert sum(call['stage']=='summary' for call in calls) == 2
                        publications = [(i,event) for i,event in enumerate(events) if event.get('op')=='publish']
                        assert len(publications) == 2, saved
                        assert publications[1][1]['previous_round'] == publications[0][1]['round_id']
                        for _, publication in publications:
                            history = [event for event in events if event.get('round_id') == publication['round_id']]
                            assert sum(event['op']=='ready' for event in history) == 1
                            assert [event['phase'] for event in history if event['op']=='review'] == ['returned','accepted','applied']
                        applied = next(i for i,event in enumerate(events) if event.get('op')=='review'
                            and event.get('round_id')==publications[0][1]['round_id'] and event.get('phase')=='applied')
                        assert applied < publications[1][0], saved
                        # A duplicate first-round receipt stays idempotent after a later round exists.
                        from app.api import research_team_round as review
                        task_id = publications[0][1]['task_ids'][0]
                        sent = next(event for event in events if event.get('op') == 'dispatch'
                                    and event.get('task_id') == task_id)
                        received = next(event for event in events if event.get('op') == 'collect'
                                        and event.get('task_id') == task_id)
                        _, _, version, journal = review.context(e.ws.root, project)
                        with sqlite3.connect(journal) as db:
                            count = db.execute('SELECT COUNT(*) FROM specialist_rounds').fetchone()[0]
                            review._receive_role(db, version, sent['role'], sent['request'], received['reply'])
                            assert db.execute('SELECT COUNT(*) FROM specialist_rounds').fetchone()[0] == count
                        return
                    await asyncio.sleep(.05)
                raise AssertionError(proof(observe()))
        finally:
            for gate in release:
                gate.set()

    asyncio.run(run())
