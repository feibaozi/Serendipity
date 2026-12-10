"""An in-flight owner reply is retained after a real user stop, without applying it."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_role_transport as transport, research_team_worker as worker
from app.api import research_team_round as review
from app.main import create_app
from app.research_lab import team_research_rounds as research, team_owner_work as owners
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('restart_before_archive,change_intent',[
    pytest.param(False,False,id='False'),
    pytest.param(True,False,id='True'),
    pytest.param(False,True,id='intent-change'),
])
def test_user_stop_archives_inflight_owner_reply_without_applying_it(env, monkeypatch, restart_before_archive, change_intent):
    e = env
    project = e.client.post('/projects', json={'original_text': e.p['original_text']}).json()['project_id']
    assert invoke(e, project, grant(e, project, quote(e, project))).status_code == 200
    alignment = e.client.get('/projects/' + project + '/intent-alignment').json()
    confirmation = e.client.post('/projects/' + project + '/intent-confirmations', json=dict(
        expected_epoch=0, **alignment['proposal'], minimum_delivery='Coverage boundary.', confirm_intent=True))
    assert confirmation.status_code == 200, confirmation.text
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode='live', team_authorization='a'*64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, 'configured_route', lambda: deepcopy(ROUTE))
    inflight, release = Event(), Event()
    calls, owner_reply = [], {}
    version = None
    defer_archive = Event()
    if restart_before_archive:
        from app.research_lab.team_execution_errors import PlatformExecutionBlocked
        defer_archive.set()
        original_receive = review._receive_owner_work
        original_archive = worker._archive_interrupted_owner_receipts

        def receive(connection, root, selected_project, selected_version, packet, raw, **options):
            if defer_archive.is_set() and packet['stage_origin']['stage']=='summary':
                raise PlatformExecutionBlocked('owner_application_failed')
            return original_receive(connection,root,selected_project,selected_version,packet,raw,**options)

        def archive(root,row):
            return False if defer_archive.is_set() else original_archive(root,row)

        # Fixed crash-window injection leaves the actual paid reply and claim intact.
        monkeypatch.setattr(review,'_receive_owner_work',receive)
        monkeypatch.setattr(worker,'_archive_interrupted_owner_receipts',archive)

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
                    completion_criteria='Preserve limitations.', refs=sorted(body['material_directory']),
                    depends_on=[],method_delivery=None) for role in ('data','custodian')]))
        elif stage == 'summary':
            owner_reply['raw'] = dict(business_decision=answer(body['current_business_request']['evidence'],'stop_round'))
            journal = e.ws.root / ('team-review-'+version+'.sqlite')
            with sqlite3.connect(journal.resolve().as_uri()+'?mode=ro',uri=True) as db:
                claims = [json.loads(raw)['event']['packet'] for raw, in db.execute(
                    "SELECT body FROM specialist_rounds WHERE json_extract(body,'$.event.op')='claim' ORDER BY rowid")]
            owner_reply['step_binding'] = claims[-1]['binding']
            owner_reply['owner_work_id'] = claims[-1]['owner_work_id']
            inflight.set()
            assert release.wait(40), 'in-flight reply was not released by the test'
            raw = owner_reply['raw']
        else:
            raw = sample_reply(purpose,'_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)

    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    app = create_app()
    prefix = f'/api/v2/research-lab/projects/{project}'

    def observe():
        path = e.ws.root / ('team-review-'+version+'.sqlite')
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
            rows = [json.loads(raw) for raw, in db.execute('SELECT body FROM specialist_rounds ORDER BY rowid')]
            rounds = research.rounds(db,version,project)
        return rows, list(rounds.values())[-1]

    async def wait_until(predicate, seconds=40):
        deadline = monotonic()+seconds
        while monotonic()<deadline:
            if predicate():
                return
            await asyncio.sleep(.05)
        raise AssertionError(dict(jobs=[j.model_dump() for j in worker.jobs(e.ws.root,project)],calls=calls))

    @asynccontextmanager
    async def resident():
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(app.router.lifespan_context(app))

            async def restart():
                await stack.aclose()
                defer_archive.clear()
                next_app = create_app()
                await stack.enter_async_context(next_app.router.lifespan_context(next_app))

            try:
                yield restart
            finally:
                release.set()

    async def run():
        nonlocal version
        try:
            async with resident() as restart:
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                    panel = await client.get(prefix+'/team-review')
                    assert panel.status_code == 200,panel.text
                    version = panel.json()['review_version']
                    queued = await client.post(prefix+'/team-review/jobs',json=dict(review_version=version,allow_role_projection=True))
                    assert queued.status_code == 202,queued.text
                await wait_until(inflight.is_set)
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                    if change_intent:
                        changed = await client.post(prefix+'/answers',json=dict(
                            expected_epoch=0,text='Please compare a different observation period.',targets=['population']))
                        assert changed.status_code == 200,changed.text
                        assert changed.json()['epoch'] == 1
                        new_version = review.context(e.ws.root,project)[2]
                        assert new_version != version
                    else:
                        state = await client.get(prefix+'/chain')
                        stopped = await client.post(prefix+'/chain/stop',json=dict(
                            state_hash=state.json()['chain']['state_hash'],reason='user_stop',
                            detail='Pause while the original review is in flight.',confirm_stop=True))
                        assert stopped.status_code == 200,stopped.text
                # A busy journal is reconciled by maintenance after the stop
                # metadata commits; HTTP success does not promise that scan ran.
                await wait_until(lambda: observe()[1]['interruption'] is not None)
                rows,current = observe()
                assert current['interruption']['reason'] == ('user_intent_changed' if change_intent else 'user_stop')
                assert current['ready_binding'] is not None
                assert current['review'] is None
                calls_at_stop = len(calls)
                release.set()
                await wait_until(lambda: any(j.state in ('waiting','needs_reconciliation','blocked','completed')
                    for j in worker.jobs(e.ws.root,project)))
                if restart_before_archive:
                    rows,current = observe()
                    assert not current.get('late_owner_replies')
                    journal = e.ws.root / ('team-review-'+version+'.sqlite')
                    with sqlite3.connect(journal.resolve().as_uri()+'?mode=ro',uri=True) as db:
                        assert owners.replay(db,version,owner_reply['owner_work_id'])['state']=='claimed'
                    with e.ws.connection(readonly=True) as db:
                        paid_before_restart = db.execute('SELECT grant_id,request_key,result FROM model_receipts ORDER BY rowid').fetchall()
                    assert json.loads(paid_before_restart[-1]['result'])['status']=='returned'
                    await restart()
                    await wait_until(lambda: bool(observe()[1].get('late_owner_replies')))
                    with e.ws.connection(readonly=True) as db:
                        assert db.execute('SELECT grant_id,request_key,result FROM model_receipts ORDER BY rowid').fetchall()==paid_before_restart
                else:
                    # Job termination and the independent maintenance intake are
                    # separate durable facts; wait for the actual original receipt.
                    await wait_until(lambda: bool(observe()[1].get('late_owner_replies')))
                rows,current = observe()
                proof = dict(restart_before_archive=restart_before_archive,change_intent=change_intent,calls=calls,jobs=[j.model_dump() for j in worker.jobs(e.ws.root,project)],round=current,
                    events=[dict(subject=row['decision']['subject'][0],**{k:v for k,v in row['event'].items()
                        if k in ('op','phase','status','error','step_binding','ticket')}) for row in rows])
                (e.ws.root.parent/'late-owner-stop-proof.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
                assert len(current.get('late_owner_replies',{})) == 1, proof
                journal = e.ws.root / ('team-review-'+version+'.sqlite')
                with sqlite3.connect(journal.resolve().as_uri()+'?mode=ro',uri=True) as db:
                    archived = owners.replay(db,version,owner_reply['owner_work_id'])
                    assert owners.pending(db,version,project) == []
                assert archived['state'] == 'interrupted'
                assert archived['steps'][-1]['raw'] == owner_reply['raw']
                assert archived['steps'][-1]['receipt'] is None
                assert current['review'] is None
                assert len([row for row in rows if row['event'].get('op')=='publish']) == 1
                assert len(calls) == calls_at_stop
                with e.ws.connection(readonly=True) as db:
                    paid = [json.loads(row[0]) for row in db.execute('SELECT result FROM model_receipts')]
                assert any(item.get('status')=='returned' and json.loads(item.get('content','{}'))==owner_reply['raw'] for item in paid)
                packet = archived['claim']
                with sqlite3.connect(journal.resolve().as_uri()+'?mode=rw',uri=True) as db:
                    before = db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall()
                    review._receive_owner_work(db,e.ws.root,project,version,packet,owner_reply['raw'])
                    review._receive_owner_work(db,e.ws.root,project,version,packet,owner_reply['raw'])
                    forged = deepcopy(owner_reply['raw'])
                    forged['business_decision']['reason'] = 'Changed after the original paid response.'
                    with pytest.raises(ValueError,match='exact paid original'):
                        review._receive_owner_work(db,e.ws.root,project,version,packet,forged)
                    assert db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall() == before
                await asyncio.to_thread(worker._maintain_journals,e.ws.root,lambda query: [])
                await asyncio.to_thread(worker._maintain_journals,e.ws.root,lambda query: [])
                with sqlite3.connect(journal.resolve().as_uri()+'?mode=ro',uri=True) as db:
                    assert db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid').fetchall() == before
                assert len(calls) == calls_at_stop
                job, = worker.jobs(e.ws.root, project)
                assert (job.state, job.reason) == ('waiting', 'research_round_interrupted')
        finally:
            release.set()

    asyncio.run(run())
