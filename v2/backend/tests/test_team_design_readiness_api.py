"""Current resident entry: independent checks and a concrete unapproved plan.

All research choices are fixed engineering inputs. This is not a true research answer.
"""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch_summary
from app.research_lab.admission import DESCRIPTION
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.understanding_v2 import method_contract
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample


@pytest.mark.parametrize('execution_present,validate_method', [(False,False),(True,False),(True,True)])
def test_current_entry_exposes_checks_and_never_approves_or_starts(e, monkeypatch, execution_present, validate_method, assign_validation=False, unrecorded_policy=False, simplified_summary=False):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    dataset = commit(e)['dataset_id']
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', dataset)
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a'*64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    design = dict(evidence_refs=['dataset'], steps=['Check controlled sample behaviour; describe registered volume ratios.'],
        output='An engineering partial-plan handoff, not an answer to the original mechanism question.',
        stop='No calculation before actual user approval and explicit start.', execution=None)
    if execution_present:
        design['execution'] = dict(method_id=DESCRIPTION, symbols='registered_source',
            metric=method_contract(DESCRIPTION)['supported_metric'])
    calls = []
    owner_summaries = []

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        wire_messages = messages['messages'] if native_request else messages
        body = json.loads(wire_messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot,stage])
        if native_request:
            method_turn = sum(call[0] == 'method_harness' for call in calls)
            if not validate_method or assign_validation and method_turn == 1:
                selected = sample_reply('method','dataset')
                selected.update(disposition='design',method_id=None,pilot=None,research_design=design)
                raw = dict(content=json.dumps(selected),tool_calls=[])
            elif assign_validation and method_turn == 2 or not assign_validation and method_turn == 1:
                raw = dict(content='',tool_calls=[dict(id='trial',name='research_method_tool',args=dict(request=dict(
                    op='prototype_run',prototype=sample(),method_design=design)))])
            else:
                tool_message = next(message for message in reversed(wire_messages) if message['role'] == 'tool')
                receipt = json.loads(tool_message['content'])
                choice, = receipt['tested_method_choices']
                selected = sample_reply('method','dataset')
                selected.update(disposition='design',method_id=None,pilot=None,research_design=choice['method_design'],
                    validation=dict(method_version=choice['method_version'],trial_ref=choice['trial_ref'],
                        finding='The selected synthetic trial matched the exact method design.'))
                raw = dict(content=json.dumps(selected),tool_calls=[])
        elif stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Engineering preflight only.',
                minimum_delivery='Verify the plan handoff; no claim to answer the whole research question.',
                assignments=[dict(task_ref=role, role=role, goal='Check the assigned partial deliverable.',
                    completion_criteria='Preserve provenance and remaining gaps.', refs=sorted(body['materials']),
                    depends_on=[], method_delivery=('validated_method' if validate_method and not assign_validation else 'candidate')
                        if role=='method' else None) for role in ('data','method')]))
            if unrecorded_policy:
                for task in raw['business_decision']['assignments']:
                    del task['method_delivery']
        elif slot == 'data':
            raw = sample_reply('data','dataset')
            raw.update(observed='Registered metadata only; observations and mechanism are not computed.',refs=['dataset'])
        elif slot in ('method','tool_method'):
            first_candidate = assign_validation and calls.count(['method',None]) == 1
            if slot == 'method' and validate_method and not first_candidate:
                raw = dict(tool_request=dict(op='prototype_run',prototype=sample(),method_design=design))
            else:
                raw = sample_reply('method','dataset')
                raw.update(disposition='design',method_id=None,pilot=None,research_design=design)
                if slot == 'tool_method':
                    receipt = json.loads(messages[-1]['content'])
                    assert receipt['local_tool_receipt']['status'] == 'matched'
                    raw['validation'] = dict(method_version=receipt['method_version'],trial_ref=receipt['source_ref'],
                        finding='Controlled prototype behaviour only; this does not establish the original research result.')
        else:
            assert stage == 'summary', (slot,stage)
            evidence = body['current_business_request']['evidence']
            if assign_validation and not evidence.get('owner_assignments'):
                raw = dict(assign_work=dict(reason='候选已交，方法验证仍是独立未决任务。',
                    approach='由方法专员在候选基础上自主设计区分样例。', decision_use='决定能否采纳为正式待审方法。',
                    tasks=[dict(task_ref='validate_candidate',role='method',goal='验证或修订已交候选方法。',
                        completion_criteria='附实际试跑与受试版本，或具体受阻证据。',
                        refs=sorted(body['materials']),depends_on=[item['task_id'] for item in evidence['items']],
                        method_delivery='validated_method')]))
                return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
            decision = answer(evidence,'wait_material' if assign_validation else 'prepare_plan')
            if assign_validation:
                decision['next_step'] = 'prepare_plan'
                data, = [item for item in evidence['items'] if item['role'] == 'data']
                selected = evidence['owner_assignments'][-1]['task_ids']
                method, = [item for item in evidence['items'] if item['task_id'] in selected]
                decision['plan_selection'] = dict(data_task_id=data['task_id'],data_work_id=data['work_id'],
                    method_task_id=method['task_id'],method_work_id=method['work_id'])
            for item in decision['items']:
                item['plan_readiness'] = 'ready'
            if simplified_summary:
                for item in decision['items']:
                    del item['role']
                    del item['work_id']
                del decision['plan_selection']['data_task_id']
                del decision['plan_selection']['method_task_id']
            raw = dict(business_decision=decision)
            owner_summaries.append(dict(evidence=evidence, raw=raw))
        if native_request:
            provider_calls = [dict(id=call['id'], type='function', function=dict(
                name=call['name'], arguments=json.dumps(call['args']))) for call in raw['tool_calls']]
            provider_message = dict(role='assistant', content=raw['content'], tool_calls=provider_calls)
            return dict(content=raw['content'], tool_calls=provider_calls, provider_message=provider_message,
                finish_reason='tool_calls' if provider_calls else 'stop', usage=None)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                initial = await client.get(base)
                assert initial.status_code == 200, initial.text
                version = initial.json()['review_version']
                assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code == 202
                deadline = monotonic()+90
                while monotonic()<deadline:
                    job, = worker.jobs(root,project)
                    if job.state in ('completed','blocked','needs_reconciliation'):
                        break
                    await asyncio.sleep(.05)
                assert job.state == 'completed', (job.model_dump(),calls)
                assert job.decision['action'] == 'plan_review_needed'
                plan = job.plan
                if validate_method:
                    assert plan['status'] == 'ready_for_confirmation'
                    assert plan['method_binding'] == DESCRIPTION
                    assert not plan['approved'] and not plan['execution_started']
                else:
                    assert plan['kind'] == 'role_design_preview' and plan['preview']['design'] == design
                    checks = plan['preview']['readiness']
                    assert checks['data_registration']['status'] == 'ready'
                    assert checks['method_validation']['status'] == ('not_checked' if unrecorded_policy else 'blocked')
                    assert checks['execution']['status'] == ('ready' if execution_present else 'blocked')
                    assert checks['method_admission']['status'] == ('ready' if execution_present else 'not_checked')
                    assert 'method_validation_required' in plan['preview']['blockers']
                before = list(calls)
                public_response = await client.get(base)
                assert public_response.status_code == 200, public_response.text
                public = public_response.json()
                assert (await client.post(base+'/jobs',json=dict(review_version=version,
                    allow_role_projection=True))).json()['job_id'] == job.job_id
                assert calls == before and len(calls) == (7 if assign_validation else 5 if validate_method else 4)
                with e.ws.connection(readonly=True) as db:
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                (root/'formal-readiness-proof.json').write_text(json.dumps(dict(
                    kind='fixed_provider_registered_synthetic_preflight',job=job.model_dump(),calls=calls,public=public,
                    independent_owner_assignment=assign_validation,controlled_prototype_runs=int(validate_method),actual_official_model_calls=0,
                    formal_approvals=0,formal_starts=0,research_answer_verified=False),
                    ensure_ascii=False,indent=2),encoding='utf-8')
                if simplified_summary:
                    (root/'simplified-summary-inputs.json').write_text(json.dumps(owner_summaries,
                        ensure_ascii=False,indent=2),encoding='utf-8')
    try:
        asyncio.run(run())
    finally:
        (root/'formal-readiness-observation.json').write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root,project)]),ensure_ascii=False,indent=2),encoding='utf-8')
