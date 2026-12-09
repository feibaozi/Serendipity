"""Scripted native model decisions, real SDK/tools/execution and normal round handoff."""
import asyncio
from copy import deepcopy
import getpass
import json
from pathlib import Path
import sqlite3
import sys
import traceback
from time import monotonic
import httpx
import pytest

sys.path.append(str(Path(__file__).resolve().parents[3]/'_deepagents_acceptance_deps'))
from app.api import research_role_transport as transport, research_team_worker as worker, research_team_tools as tools
from app.main import create_app
from app.research_lab import team_dispatch as dispatch, team_research_rounds as rounds
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample


def test_native_method_defines_runs_revises_and_hands_off_through_normal_service(env, monkeypatch):
    pytest.importorskip('deepagents')
    pytest.importorskip('langgraph.checkpoint.sqlite')
    e=env
    project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    confirmed=e.client.post('/projects/'+project+'/intent-confirmations',json=dict(
        expected_epoch=0,**alignment['proposal'],minimum_delivery='Tested method with synthetic limits.',confirm_intent=True))
    assert confirmed.status_code==200,confirmed.text
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=1200,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls,receipts,reviewed=[],[],[]
    from app.research_lab import prototype_runner
    actual_run=prototype_runner.run
    def observed_run(*args,**kwargs):
        try:return actual_run(*args,**kwargs)
        except Exception:
            (e.ws.root.parent/'prototype-error.txt').write_text(traceback.format_exc(),encoding='utf-8')
            raise
    monkeypatch.setattr(prototype_runner,'run',observed_run)
    design=dict(evidence_refs=[],steps=['Test controlled subtraction on synthetic rows.'],
        output='A subtraction method with tested synthetic limits.',stop='No formal computation.',execution=None)
    def invoke_tool(name,request):
        return dict(content=None,tool_calls=[dict(id=name,name='research_method_tool',args=dict(request=request))])
    def sender(route,wire,output,*,before_send,build_messages,native_request=False):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        assert native_request is (slot=='method_harness')
        messages=wire['messages'] if native_request else wire
        body=json.loads(messages[1]['content'])
        if not native_request:
            if body['stage_origin']['stage']=='lead':
                raw=dict(business_decision=dict(initial_answer='Fixed engineering method task.',
                    minimum_delivery='Tested method with synthetic limits.',assignments=[dict(task_ref='method',role='method',
                        goal='Define and test a controlled synthetic method.',completion_criteria='Use actual trial evidence.',
                        refs=sorted(body['materials']),depends_on=[],method_delivery='validated_method')]))
            else:
                evidence=body['current_business_request']['evidence']
                item,=evidence['items']
                assert item['state']=='returned' and item['producer']['slot']=='method_harness'
                reviewed.append(deepcopy(item))
                raw=dict(business_decision=answer(evidence,'stop_round'))
            return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
        history=[json.loads(m['content']) for m in messages if m['role']=='tool']
        if not history:
            raw=invoke_tool('capabilities',dict(op='prototype_capabilities'))
        else:
            receipt=history[-1]
            result=receipt['local_tool_receipt']
            receipts.append(deepcopy(receipt))
            if result['operation']=='prototype_capabilities':
                assert result['task_tool_versions'] is True
                design['evidence_refs']=[receipt['source_ref']]
                spec=sample()
                raw=invoke_tool('define',dict(op='prototype_define',definition=dict(name='difference',
                    inputs=['sample'],steps=spec['steps'],output=spec['output'])))
            elif result['operation']=='prototype_define':
                spec=sample()
                spec.pop('steps');spec.pop('output')
                spec['expectation']['table']['rows'][0]['difference']=9.0
                raw=invoke_tool('first-trial',dict(op='prototype_run',tool_version=result['tool']['version'],
                    sample=spec,method_design=design))
            elif result['status']=='mismatched':
                assert result['execution']['kind']=='executed'
                definition=next(r['local_tool_receipt']['tool']['version'] for r in receipts
                    if r['local_tool_receipt'].get('operation')=='prototype_define')
                spec=sample()
                spec.pop('steps');spec.pop('output')
                spec['tables']['sample']['rows'][0]['left']=5.0
                spec['expectation']['table']['rows'][0].update(left=5.0,difference=4.0)
                spec.update(parent_prototype=receipt['source_ref'],revision_reason='Revise the input and expected output after actual mismatch.')
                raw=invoke_tool('revised-trial',dict(op='prototype_run',tool_version=definition,sample=spec,method_design=design))
            else:
                assert result['operation']=='prototype_run' and result['status']=='matched'
                assert result['execution']['kind']=='executed'
                choice=next(c for c in receipt['tested_method_choices'] if c['trial_ref']==receipt['source_ref'])
                final=sample_reply('method','_question')
                final.update(disposition='design',method_id=None,pilot=None,research_design=choice['method_design'],
                    validation=dict(method_version=choice['method_version'],trial_ref=choice['trial_ref'],
                        finding='Revised synthetic input executed and matched; formal data remain untested.'))
                raw=dict(content=json.dumps(final),tool_calls=[])
        provider_calls=[dict(id=c['id'],type='function',function=dict(name=c['name'],arguments=json.dumps(c['args'])))
            for c in raw['tool_calls']]
        message=dict(role='assistant',content=raw['content'],tool_calls=provider_calls or None)
        return dict(content=message['content'],tool_calls=message['tool_calls'],provider_message=message,
            finish_reason='tool_calls' if provider_calls else 'stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    async def run():
        app=create_app()
        base='/api/v2/research-lab/projects/'+project+'/team-review'
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                panel=await client.get(base)
                version=panel.json()['review_version']
                queued=await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))
                assert queued.status_code==202,queued.text
            deadline=monotonic()+50
            while monotonic()<deadline:
                job,=worker.jobs(e.ws.root,project)
                if job.state in ('completed','blocked','needs_reconciliation') or job.reason=='platform_execution_blocked':break
                await asyncio.sleep(.025)
            path=e.ws.root/('team-review-'+version+'.sqlite')
            with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
                task,=dispatch.status(db,version)['tasks'].values()
                current,=rounds.rounds(db,version,project).values()
                sent=dispatch._sent(dispatch._history(db,version),task['task_id'])['request']
                history=tools.consumed_history(db,version,task['task_id'],sent['binding'],1) if job.state!='completed' else tools.consumed_history(db,version,task['task_id'],sent['binding'],3)
            proof=dict(calls=calls,job=job.model_dump(),round=current,task_state=task['state'],tools=history,
                real_model_calls=0,classification='Scripted fixed native model; actual Deep Agents and controlled execution.')
            (e.ws.root.parent/'method-trial-handoff-proof.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
            assert job.state=='completed',proof
        assert len(reviewed)==1 and current['review']['phase']=='applied'
        assert set(current['replies'])=={task['task_id']}
        trials=[row['result'] for row in history if row['result']['operation']=='prototype_run']
        assert [r['status'] for r in trials]==['mismatched','matched']
        assert all(r['execution']['kind']=='executed' for r in trials)
        assert len({r['execution']['attempt_id'] for r in trials})==2
        assert len(list((e.ws.root/'prototype-attempts').glob('*/result.json')))==2
        assert calls==['owner_work']+['method_harness']*5+['owner_work']
        with e.ws.connection(readonly=True) as db:
            for table in ('flow_v2_approvals','flow_v2_starts','chain_compute_links'):
                assert db.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
    asyncio.run(run())
