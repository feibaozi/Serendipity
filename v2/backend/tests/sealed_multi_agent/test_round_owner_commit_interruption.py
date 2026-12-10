"""Stop committed after intake snapshot must prevent applying the paid owner decision."""
import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_owner_work as owners
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke


def test_user_stop_after_owner_intake_snapshot_prevents_application(env, monkeypatch):
    e = env
    project = e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code == 200
    alignment = e.client.get('/projects/'+project+'/intent-alignment').json()
    confirmed = e.client.post('/projects/'+project+'/intent-confirmations',json=dict(
        expected_epoch=0,**alignment['proposal'],minimum_delivery='Coverage boundary.',confirm_intent=True))
    assert confirmed.status_code == 200,confirmed.text
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=1200,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    entered,release = Event(),Event()
    calls, original = [],{}

    original_receive = owners.receive

    def gated_receive(db, version, owner_work_id, **options):
        state = owners.replay(db, version, owner_work_id)
        if state['claim']['stage_origin']['stage'] == 'summary':
            original['owner_work_id'] = owner_work_id
            original['step_binding'] = options['step_binding']
            entered.set()
            assert release.wait(40), 'Test did not release the paid owner intake.'
        return original_receive(db, version, owner_work_id, **options)

    monkeypatch.setattr(owners, 'receive', gated_receive)

    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        assert not native_request
        purpose = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if purpose=='owner_work' else None
        before_send()
        calls.append(dict(purpose=purpose,stage=stage))
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Check available coverage.',
                minimum_delivery=body['current_business_request']['minimum_delivery'],
                assignments=[dict(task_ref=role,role=role,goal='Report available scope.',
                    completion_criteria='Preserve limitations.',refs=sorted(body['materials']),
                    depends_on=[],method_delivery=None) for role in ('data','custodian')]))
        elif stage == 'summary':
            raw = dict(business_decision=answer(body['current_business_request']['evidence'],'stop_round'))
            original['raw'] = raw
        else:
            assert purpose in ('data', 'custodian'), 'Unexpected new transport.'
            raw = sample_reply(purpose,'_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)

    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    app = create_app()
    prefix = f'/api/v2/research-lab/projects/{project}'

    async def wait(predicate):
        deadline = monotonic()+40
        while monotonic()<deadline:
            if predicate():return
            await asyncio.sleep(.05)
        raise AssertionError([job.model_dump() for job in worker.jobs(e.ws.root,project)])

    @asynccontextmanager
    async def resident():
        async with app.router.lifespan_context(app):
            try:yield
            finally:release.set()

    async def run():
        async with resident():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                panel = await client.get(prefix+'/team-review')
                assert panel.status_code == 200,panel.text
                version = panel.json()['review_version']
                queued = await client.post(prefix+'/team-review/jobs',json=dict(review_version=version,allow_role_projection=True))
                assert queued.status_code == 202,queued.text
            await wait(entered.is_set)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                state = (await client.get(prefix+'/chain')).json()
                stopped = await client.post(prefix+'/chain/stop',json=dict(state_hash=state['chain']['state_hash'],
                    reason='user_stop',detail='Pause after owner intake snapshot, before applying its decision.',confirm_stop=True))
                assert stopped.status_code == 200,stopped.text
            calls_at_stop = list(calls)
            release.set()
            await wait(lambda:any(job.state in ('waiting','needs_reconciliation','blocked','completed')
                for job in worker.jobs(e.ws.root,project)))
            journal = e.ws.root/('team-review-'+version+'.sqlite')
            with sqlite3.connect(journal.resolve().as_uri()+'?mode=ro',uri=True) as db:
                events = [json.loads(raw)['event'] for raw, in db.execute('SELECT body FROM specialist_rounds ORDER BY rowid')]
                states = owners.records(db,version)
            with e.ws.connection(readonly=True) as db:
                paid = [json.loads(raw[0]) for raw in db.execute('SELECT result FROM model_receipts ORDER BY rowid')]
            proof = dict(stopped_status=stopped.status_code, owner_work_id=original['owner_work_id'],
                step_binding=original['step_binding'], calls=calls,jobs=[job.model_dump() for job in worker.jobs(e.ws.root,project)],
                owner_states=[dict(owner_work_id=state['owner_work_id'],state=state['state']) for state in states],
                paid_states=[dict(status=item['status'],phase=item.get('transport_phase'),request_key=item['request_key']) for item in paid],
                events=[{k:event[k] for k in ('op','phase','status','error','output_kind','step_binding') if k in event} for event in events])
            (e.ws.root.parent/'owner-commit-interruption-proof.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
            assert any(item['status']=='returned' and json.loads(item.get('content','{}'))==original['raw'] for item in paid),proof
            assert len([event for event in events if event.get('op')=='primary_publication']) == 1, proof
            assert len([event for event in events if event.get('op')=='publish']) == 1, proof
            # The lead application is valid; the stopped summary may not apply.
            assert not any(event.get('op')=='application' and event.get('step_binding')==original['step_binding'] for event in events), proof
            assert calls == calls_at_stop, proof
            with sqlite3.connect(journal.resolve().as_uri()+'?mode=ro',uri=True) as db:
                saved = owners.replay(db,version,original['owner_work_id'])
            assert saved['steps'][-1]['raw'] == original['raw'], proof
            assert saved['steps'][-1].get('application') is None, proof

    asyncio.run(run())
