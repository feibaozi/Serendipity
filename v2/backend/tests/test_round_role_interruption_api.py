"""Retain paid main-role originals after stop or changed user intent."""
import asyncio
from copy import deepcopy
import getpass
import json
from pathlib import Path
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_role_transport as transport, research_team_round as review, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch, team_research_rounds as research
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply


@pytest.mark.parametrize('change_intent', [False, True], ids=['stop', 'intent-change'])
def test_interrupted_main_role_original_is_late_and_idempotent(env, monkeypatch, change_intent):
    e = env
    project = e.client.post('/projects', json=dict(original_text=e.p['original_text'])).json()['project_id']
    assert invoke(e, project, grant(e, project, quote(e, project))).status_code == 200
    alignment = e.client.get(f'/projects/{project}/intent-alignment').json()
    confirmed = e.client.post(f'/projects/{project}/intent-confirmations', json=dict(
        expected_epoch=0, **alignment['proposal'], minimum_delivery='Coverage boundary.', confirm_intent=True))
    assert confirmed.status_code == 200, confirmed.text
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode='live', team_authorization='a'*64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, 'configured_route', lambda: deepcopy(ROUTE))
    inflight, release = Event(), Event()
    calls, original = [], {}
    version = None

    def journal():
        return e.ws.root / ('team-review-' + version + '.sqlite')

    def observe():
        with sqlite3.connect(journal().resolve().as_uri()+'?mode=ro', uri=True) as db:
            rows = [json.loads(body) for body, in db.execute('SELECT body FROM specialist_rounds ORDER BY rowid')]
            rounds = list(research.rounds(db, version, project).values())
            state = team_dispatch.status(db, version)
        return rows, rounds[-1], state

    def sender(route, messages, output, *, before_send, build_messages, native_request=False):
        assert not native_request
        purpose = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if purpose == 'owner_work' else None
        before_send()
        calls.append(dict(purpose=purpose, stage=stage))
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Check scope.',
                minimum_delivery=body['current_business_request']['minimum_delivery'],
                assignments=[dict(task_ref=role, role=role, goal='Report available scope.',
                    completion_criteria='Preserve limitations.', refs=sorted(body['materials']),
                    depends_on=[], method_delivery=None) for role in ('data', 'custodian')]))
        elif purpose == 'data':
            with sqlite3.connect(journal().resolve().as_uri()+'?mode=ro', uri=True) as db:
                dispatched = [json.loads(body)['event'] for body, in db.execute(
                    "SELECT body FROM specialist_rounds WHERE json_extract(body,'$.event.op')='dispatch' ORDER BY rowid")]
            sent, = [row for row in dispatched if row['role'] == 'data']
            original.update(task_id=sent['task_id'], packet=sent['request'],
                            raw=sample_reply('data', '_question', e.p['original_text']))
            inflight.set()
            assert release.wait(40), 'The test did not release the actual in-flight role reply'
            raw = original['raw']
        else:
            assert purpose == 'custodian', 'Unexpected new send after interruption'
            raw = sample_reply(purpose, '_question', e.p['original_text'])
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    app = create_app()
    prefix = f'/api/v2/research-lab/projects/{project}'

    async def wait_until(predicate, seconds=30):
        deadline = monotonic() + seconds
        while monotonic() < deadline:
            if predicate():
                return True
            await asyncio.sleep(.05)
        return False

    async def run():
        nonlocal version
        try:
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                    panel = await client.get(prefix+'/team-review')
                    assert panel.status_code == 200, panel.text
                    version = panel.json()['review_version']
                    queued = await client.post(prefix+'/team-review/jobs', json=dict(review_version=version, allow_role_projection=True))
                    assert queued.status_code == 202, queued.text
                    assert await wait_until(inflight.is_set), calls
                    assert await wait_until(lambda: len(observe()[1]['replies']) == 1), calls
                    if change_intent:
                        changed = await client.post(prefix+'/answers', json=dict(expected_epoch=0,
                            text='Compare a different observation period.', targets=['population']))
                        assert changed.status_code == 200, changed.text
                        assert changed.json()['epoch'] == 1
                    else:
                        state = await client.get(prefix+'/chain')
                        stopped = await client.post(prefix+'/chain/stop', json=dict(
                            state_hash=state.json()['chain']['state_hash'], reason='user_stop',
                            detail='Pause while a main-role reply is in flight.', confirm_stop=True))
                        assert stopped.status_code == 200, stopped.text
                _, current, _ = observe()
                assert current['interruption']['reason'] == ('user_intent_changed' if change_intent else 'user_stop')
                assert current['ready_binding'] is None and current['review'] is None
                calls_at_interruption = len(calls)
                release.set()
                await wait_until(lambda: bool(observe()[1]['late_replies']), seconds=15)
                rows, current, state = observe()
                with e.ws.connection(readonly=True) as db:
                    paid = db.execute('SELECT grant_id,request_key,result,input_document FROM model_receipts ORDER BY rowid').fetchall()
                matches = [row for row in paid if json.loads(row['result']).get('status') == 'returned'
                           and json.loads(json.loads(row['result']).get('content') or '{}') == original['raw']]
                proof = dict(change_intent=change_intent, calls=calls, round=current,
                    task=state['tasks'][original['task_id']], paid_matching_original=len(matches),
                    jobs=[job.model_dump() for job in worker.jobs(e.ws.root, project)],
                    events=[dict(subject=row['decision']['subject'][0], **{k:v for k,v in row['event'].items()
                        if k in ('op','phase','status','error','task_id','binding')}) for row in rows])
                folder = Path(__file__).resolve().parents[3] / '_tmp/round-collaboration'
                folder.mkdir(parents=True, exist_ok=True)
                (folder/f'role-interruption-{change_intent}.json').write_text(json.dumps(proof, indent=2), encoding='utf-8')
                assert len(matches) == 1, proof
                assert original['task_id'] in current['late_replies'], proof
                assert original['task_id'] not in current['replies']
                assert state['tasks'][original['task_id']]['state'] == 'returned'
                assert current['ready_binding'] is None and current['review'] is None
                assert len(calls) == calls_at_interruption
                packet = original['packet']
                with sqlite3.connect(journal().resolve().as_uri()+'?mode=rw', uri=True) as db:
                    from app.research_lab import team_peer_update_review
                    actual = team_peer_update_review.work_record(db, version, original['task_id'],
                        state['tasks'][original['task_id']]['work_id'])
                    producer = actual['work']['raw'].get('producer')
                    before = db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall()
                    for _ in range(2):
                        review._receive_project_role(db,e.ws.root,project,version,'data',packet,original['raw'],producer=producer)
                    assert db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall() == before
                with e.ws.connection(readonly=True) as db:
                    assert db.execute('SELECT grant_id,request_key,result,input_document FROM model_receipts ORDER BY rowid').fetchall() == paid
                assert len(calls) == calls_at_interruption
        finally:
            release.set()

    asyncio.run(run())
