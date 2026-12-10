"""A duplicate local tool decision returns to its actual author on the same job."""
import asyncio
from copy import deepcopy
import getpass
import json
from time import monotonic
from threading import Event

import httpx
import pytest

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import specialist_rounds, team_dispatch, team_research_rounds
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome',['deliver','hold','repeat','recover'])
def test_repeated_tool_is_reconciled_with_its_author(env,monkeypatch,outcome):
    e=env
    project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get(f'/projects/{project}/intent-alignment').json()
    assert e.client.post(f'/projects/{project}/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='Report source coverage.',confirm_intent=True)).status_code==200
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=1200,
        mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls=[]
    repeated=dict(tool_request=dict(op='catalogue_inspect',dataset_id='absent_synthetic_source'))
    recovered = Event()
    if outcome == 'recover':
        from app.api import research_team_tools as tools
        normal_accept = tools.accept
        normal_known = worker.review.known_role_completion
        def old_accept(*args, **kwargs):
            try:
                return normal_accept(*args, **kwargs)
            except tools.RepeatedToolIntent as error:
                raise ValueError('repeated tool intent without new evidence') from error
        def known_after_upgrade(*args):
            return normal_known(*args) if recovered.is_set() else None
        monkeypatch.setattr(tools, 'accept', old_accept)
        monkeypatch.setattr(worker.review, 'known_role_completion', known_after_upgrade)
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send()
        purpose=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(purpose)
        if purpose=='owner_work':
            stage=body['stage_origin']['stage']
            request=body.get('current_business_request')
            if stage=='lead':
                raw=dict(business_decision=dict(initial_answer='Check coverage.',minimum_delivery=request['minimum_delivery'],
                    assignments=[dict(task_ref='coverage',role='data',goal='Check coverage.',completion_criteria='State the boundary.',
                        refs=sorted(body['material_directory']),depends_on=[],method_delivery=None)]))
            elif stage=='stalled_review':
                assert 'legacy_debt' not in request and 'material_directory' in request
                raw=dict(business_decision=dict(action='stop_affected',reason='Reopen when a different source is available.',
                    affected_task_ids=request['affected_task_ids']))
            else:
                raw=dict(business_decision=answer(request['evidence'],'stop_round'))
        elif purpose in ('data','tool_data'):
            index = body['reference_purposes']['references']
            assert set(index) == set(body['materials'])
            assert index['_question']['observation_allowed'] is False
            raw=repeated
        else:
            assert purpose=='repair_data',purpose
            evidence = body['evidence']
            assert set(evidence['reference_purposes']['references']) == set(evidence['materials'])
            assert evidence['reference_purposes']['references']['_question']['observation_allowed'] is False
            if calls.count(purpose)==1:
                assert body['safe_errors']['issues']==[dict(path=[],rule='repeated_tool_intent')]
                assert 'reply_packet' not in body['evidence'] and 'messages' not in body['evidence']
                assert all(token not in messages[1]['content'] for token in (
                    '"rejected_reply":','"raw":',str(e.ws.root),'absent_synthetic_source'))
                assert 'peer_material_wire_protocol' in body['evidence']
            if outcome in ('deliver','recover'):
                raw=sample_reply('data','_question',e.p['original_text'])
            elif outcome=='hold':
                raw=dict(hold=True,reason='No further admissible evidence.',reopen_when='A new candidate is available.')
            else:
                raw=repeated
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    async def run():
        app=create_app();base=f'/api/v2/research-lab/projects/{project}/team-review'
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            version=(await client.get(base)).json()['review_version']
            assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            path=e.ws.root/('team-review-'+version+'.sqlite')
            until=monotonic()+60
            while monotonic()<until:
                jobs=worker.jobs(e.ws.root,project)
                if outcome == 'recover' and jobs and jobs[0].state == 'waiting' and jobs[0].reason == 'platform_execution_blocked':
                    recovered.set()
                    await asyncio.sleep(.05)
                    continue
                if jobs and jobs[0].state in ('completed','blocked','needs_reconciliation','waiting'):
                    break
                await asyncio.sleep(.05)
            with specialist_rounds.read_snapshot(path) as db:
                events=[r['event'] for r in team_dispatch._history(db,version)]
                failures=[i for i in events if i.get('receipt_kind')=='repeated_tool_intent']
                assert len(failures)==1,(calls,jobs,events[-1])
                f=failures[0]
                assert f['rejected_reply']==repeated and f['work_id'] is None
                assert f['rejected_producer']['slot']=='tool_data'
                history=specialist_rounds.history(db,['role_local_tools',version,'data',f['binding']])
                assert [i['event']['op'] for i in history]==['request','result']
                assert calls.count('data')==calls.count('tool_data')==1
                assert 1<=calls.count('repair_data')<=2,(calls,jobs)
                r,=team_research_rounds.rounds(db,version,project).values()
                if outcome in ('deliver','recover'):
                    assert len(r['replies'])==1 and r['review']['phase']=='applied',(calls,jobs)
                else:
                    assert not r['replies'] and any(i.get('decision',{}).get('action')=='stop_affected' or i['op']=='stop_stalled' for i in events),(calls,jobs,[i['op'] for i in events])
    asyncio.run(run())
    if outcome == 'recover':
        assert recovered.is_set()



def test_only_resolved_non_trial_repetitions_can_be_rejected():
    from app.api.research_team_tools import prior_resolved_tool
    action = dict(op='catalogue_inspect', dataset_id='candidate')
    resolved = dict(request=dict(intent=action), result=dict(status='rejected'))
    assert prior_resolved_tool([resolved], action) == resolved
    assert prior_resolved_tool([resolved], dict(action, dataset_id='other')) is None
    assert prior_resolved_tool([resolved, dict(request=dict(intent=action), result=dict(status='unknown'))], action) is None
    trial = dict(op='prototype_run')
    assert prior_resolved_tool([dict(request=dict(intent=trial), result=dict(status='matched'))], trial) is None
