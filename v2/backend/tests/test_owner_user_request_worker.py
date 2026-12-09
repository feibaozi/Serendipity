"""Normal service owner request/answer continuation; fixed providers, no research."""
import asyncio
from copy import deepcopy
import getpass,json,sqlite3
from time import monotonic
from threading import Event
import httpx
from app.api import research_role_transport as transport,research_team_worker as worker
from app.main import create_app
from app.research_lab import team_user_clarification as intake,team_dispatch_summary as summaries
from app.research_lab import specialist_rounds,team_research_rounds
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env,ROUTE,quote,grant,invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_owner_request_returns_to_same_job_without_fake_clarification(env,monkeypatch):
    e=env
    project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    confirmed=e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='A supported scope decision and its limitations.',confirm_intent=True))
    assert confirmed.status_code==200,confirmed.text
    chain=ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls=[];continued=[];release=Event()
    request=dict(kind='permission',question='May the team inspect a private archive outside its current authorized namespace?',
        reason='This decision requires the local user.',refs=['_question'],
        impact='Decide whether any later controlled qualification proposal is relevant.',scope='private_archive.external local qualification; no external raw data or execution')
    exact_answer='Keep the current scope. Do not grant access to the private archive.'
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();assert not native_request
        purpose=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content']);calls.append(purpose)
        stage=body['stage_origin']['stage'] if purpose=='owner_work' else None
        if stage=='lead':
            raw=dict(business_decision=dict(initial_answer='Prepare a scoped limitations statement.',
                minimum_delivery=body['current_business_request']['minimum_delivery'],assignments=[dict(
                    task_ref=role,role=role,goal='Report the available evidence boundary.',
                    completion_criteria='Return a supported limitation.',refs=sorted(body['materials']),
                    depends_on=[],method_delivery=None) for role in ('display','challenge')]))
        elif stage=='summary':
            evidence=body['current_business_request']['evidence']
            replies=evidence.get('user_clarifications',[])
            if replies:
                assert len(replies)==1 and replies[0]['answer']==exact_answer
                assert replies[0]['request_kind']=='permission' and replies[0]['authorized_to_execute'] is False
                continued.append(replies[0]['binding'])
                assert release.wait(12),'Test did not release the original continuation.'
                raw=dict(business_decision=answer(evidence,'stop_round'))
            else:
                raw=dict(business_decision=answer(evidence,'ask_user')|dict(user_request=request))
        else:
            assert purpose in ('display','challenge')
            raw=sample_reply(purpose,'_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    base=f'/api/v2/research-lab/projects/{project}/team-review'
    async def wait_for(action):
        deadline=monotonic()+30
        while monotonic()<deadline:
            job,=worker.jobs(e.ws.root,project)
            if job.state=='completed' and (job.decision or {}).get('action')==action:return job
            assert job.state not in ('blocked','needs_reconciliation'),(job.state,job.reason,calls)
            await asyncio.sleep(.025)
        raise AssertionError((job.model_dump(),calls))
    async def run():
        app=create_app()
        try:
            async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                version=(await client.get(base)).json()['review_version']
                queued=await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))
                assert queued.status_code==202,queued.text
                first=await wait_for('ask_user')
                panel=(await client.get(base)).json()
                option,=panel['owner_user_requests']
                assert option['state']=='pending' and option['answer'] is None and option['answer_receipt'] is None
                assert option['question']==request['question'] and option['kind']=='permission'
                assert not panel.get('clarification_questions')
                assert {task['role'] for task in panel['tasks']}=={'display','challenge'}
                prior=first.decision['summary_receipt']
                journal=worker.review.context(e.ws.root,project)[3]
                with specialist_rounds.read_snapshot(journal) as db:
                    original_rounds=deepcopy(team_research_rounds.rounds(db,version,project))
                assert len(original_rounds)==1
                original_round,=original_rounds.values()
                assert original_round['review']['phase']=='applied' and len(original_round['task_ids'])==2
                payload=dict(expected_version=version,expected_summary=prior,answer=exact_answer,confirm_official_model=True)
                path=base+'/user-requests/'+option['request_id']+'/answer'
                assert (await client.post(path,json=payload|dict(confirm_official_model=False))).status_code==422
                assert (await client.post(path,json=payload|dict(expected_version='0'*64))).status_code==409
                assert (await client.post(path,json=payload|dict(expected_summary='0'*64))).status_code==409
                assert (await client.post(path,json=payload|dict(actor='case_delegate'))).status_code==409
                assert (await client.post(path,json=payload|dict(answer=r'C:\private\rows.csv'))).status_code==409
                assert (await client.post(path.replace(option['request_id'],'0'*64),json=payload)).status_code==409
                assert (await client.post(path,headers={'Origin':'https://untrusted.test'},json=payload)).status_code==403
                responses=await asyncio.gather(*(client.post(path,json=payload) for _ in range(2)))
                assert all(r.status_code==202 for r in responses),[r.text for r in responses]
                receipt=responses[0].json()
                assert receipt==responses[1].json() and receipt['authorized_to_execute'] is False
                durable=(await client.get(base)).json()['owner_user_requests']
                assert len(durable)==1 and durable[0]['state']=='answered'
                assert durable[0]['answer']==exact_answer and durable[0]['answer_receipt']==receipt['binding']
                release.set()
                second=await wait_for('round_stopped')
                assert second.job_id==first.job_id and second.chain_id==chain
                assert second.decision['summary_receipt']!=prior
                assert continued==[receipt['binding']]
                refreshed=(await client.get(base)).json()['owner_user_requests']
                assert refreshed==durable
                assert (await client.post(path,json=payload|dict(answer='A conflicting decision.'))).status_code==409
                assert calls.count('display')==calls.count('challenge')==1 and calls.count('owner_work')==3
                with e.ws.connection(readonly=True) as db:
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
                    assert db.execute('SELECT count(*) FROM flow_sources').fetchone()[0]==1
                with specialist_rounds.read_snapshot(journal) as db:
                    assert intake.bindings(db,project,version)==[receipt['binding']]
                    assert len([x for x in worker.review.team_dispatch._history(db,version) if x['event']['op']=='user_clarification'])==1
                    assert team_research_rounds.rounds(db,version,project)==original_rounds
                    summaries.require_owner_summary(db,version,second.decision['summary_receipt'])
                (e.ws.root.parent/'owner-user-request-proof.json').write_text(json.dumps(dict(
                    project=project,job_id=first.job_id,request=option,receipt=receipt,calls=calls,
                    final=second.model_dump(),continued=continued),indent=2),encoding='utf8')
        finally:release.set()
    asyncio.run(run())
