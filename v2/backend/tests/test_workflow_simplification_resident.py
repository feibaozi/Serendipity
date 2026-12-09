"""Fixed-provider handoff on the current policy, including an implicit revision binding."""
import asyncio
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import chain_budget
from app.research_lab.planning import seal
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample


@pytest.mark.parametrize('outcome', ['revised_trial', 'capability_gap', 'named_tool'])
def test_current_resident_revises_trial_without_repeating_design_or_parent(e, monkeypatch, outcome):
    _exercise_resident(e, monkeypatch, outcome)


def test_named_tool_through_deep_agents_resident(e, monkeypatch):
    pytest.importorskip('deepagents')
    from app.research_lab import method_harness

    selected = []

    def harness(self, raw, advance):
        selected.append(self.chain)
        return method_harness.run(raw, advance)

    monkeypatch.setattr(transport._Provider, 'method_tool_harness', harness, raising=False)
    _exercise_resident(e, monkeypatch, 'named_tool')
    assert len(selected) == 1


def _exercise_resident(e, monkeypatch, outcome):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    dataset = commit(e)['dataset_id']
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', dataset)
    chain_budget.ResearchChain(e.ws).create(project, chain_budget.TEAM_OBSERVATION_LIMITS,
        confirmed_by=getpass.getuser(), ttl_seconds=600, mode='live', team_authorization='a' * 64,
        role_design=True)
    assert chain_budget.project_status(root, project)['chain']['dispatch_policy'] == chain_budget.RESEARCH_CONTINUATION_POLICY
    design = dict(evidence_refs=['dataset'], steps=['Check controlled subtraction behaviour.'],
        output='A synthetic method behaviour check.', stop='No formal computation.', execution=None)
    calls, trials, reviews = [], [], []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot, stage])
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Fixed engineering reproduction.',
                minimum_delivery='Review the method trial with its evidence.', assignments=[
                    dict(task_ref='method', role='method', goal='Validate the controlled method.',
                         completion_criteria='An actual matched trial or a documented gap.',
                         refs=sorted(body['materials']), depends_on=[], method_delivery='validated_method')]))
        elif slot == 'method':
            if outcome in ('capability_gap', 'named_tool'):
                raw = dict(tool_request=dict(op='prototype_capabilities'))
            else:
                spec = sample()
                spec['expectation']['table']['rows'][0]['difference'] = 9.0
                raw = dict(tool_request=dict(op='prototype_run', prototype=spec, method_design=design))
        elif slot == 'tool_method':
            receipt = json.loads(messages[-1]['content'])
            trials.append(receipt)
            if outcome == 'capability_gap':
                diagnostic = receipt['local_tool_receipt']
                assert diagnostic['operation'] == 'prototype_capabilities'
                assert diagnostic['operators']
                assert 'execution' not in diagnostic and 'actual_output' not in diagnostic
                raw = sample_reply('method', 'dataset')
                raw.update(disposition='partial', method_id=None, pilot=None, research_design=None,
                    reason='The catalogue was checked; the requested account-level attribution has no controlled operator.',
                    method_blocked=dict(approaches=['Inspect the controlled capability catalogue.'],
                        evidence_refs=[receipt['source_ref']],
                        unresolved='The original capital-transfer interpretation requires unavailable account linkage.',
                        decision_needed='Lead should narrow the claim or retain this documented gap.'))
            elif outcome == 'named_tool' and len(trials) < 5:
                result = receipt['local_tool_receipt']
                if len(trials) == 1:
                    assert result['task_tool_versions'] is True
                    spec = sample()
                    raw = dict(tool_request=dict(op='prototype_define', definition=dict(name='custom_difference',
                        inputs=['sample'], steps=[dict(id='delta', operation='table_query', operator_version='1',
                            inputs=['sample'], parameters=dict(query='SELECT "left", "right", "left" - "right" AS difference FROM input_1',
                                columns=spec['expectation']['table']['columns']))], output='delta')))
                else:
                    saved = trials[1]['local_tool_receipt']['tool']['version']
                    spec = sample()
                    if len(trials) == 2:
                        assert result['status'] == 'defined'
                        spec['expectation']['table']['rows'][0]['difference'] = 9.0
                    elif len(trials) == 3:
                        assert result['status'] == 'mismatched'
                        assert result['task_tool_version'] == saved
                        spec['tables']['sample']['rows'][0]['left'] = 5.0
                        spec['expectation']['table']['rows'][0].update(left=5.0, difference=4.0)
                    else:
                        assert result['status'] == 'matched'
                        assert result['task_tool_version'] == saved
                        assert result['validation_guidance'] == 'exact_tested_design_v1'
                        assert result['tested_method_design'] == design
                        assert result['method_version'] == seal(design)
                        assert receipt['current_method_design'] == design
                        assert 'validation.finding' in receipt['validation_guidance']
                        raw = sample_reply('method', 'dataset')
                        raw.update(disposition='design', method_id=None, pilot=None, research_design=design,
                            validation=dict(method_version=receipt['method_version'], trial_ref=receipt['source_ref'],
                                finding='Same saved definition ran with the revised synthetic input.'))
                        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
                    for key in ('steps', 'output'):
                        spec.pop(key)
                    raw = dict(tool_request=dict(op='prototype_run', tool_version=saved, sample=spec))
                    if len(trials) == 2:
                        raw['tool_request']['method_design'] = design
            elif len(trials) == 1:
                assert receipt['local_tool_receipt']['status'] == 'mismatched'
                revised = sample()
                revised.pop('parent_prototype')
                revised['revision_reason'] = 'Correct the expected arithmetic value using the existing observed output.'
                raw = dict(tool_request=dict(op='prototype_run', prototype=revised))
            else:
                result = receipt['local_tool_receipt']
                assert result['status'] == 'matched'
                assert result['execution']['kind'] == 'reused_output'
                assert result['prototype']['parent_prototype'] == trials[0]['source_ref']
                assert receipt['method_version'] == seal(design)
                raw = sample_reply('method', 'dataset')
                raw.update(disposition='design', method_id=None, pilot=None, research_design=design,
                    validation=dict(method_version=receipt['method_version'], trial_ref=receipt['source_ref'],
                                    finding='The revised expected value matches the original controlled output.'))
        else:
            assert stage == 'summary', (slot, stage)
            evidence = body['current_business_request']['evidence']
            item, = evidence['items']
            assert item['state'] == 'returned'
            if outcome == 'capability_gap':
                assert item['reply']['disposition'] == 'partial'
                assert item['reply']['method_blocked']['evidence_refs'] == [trials[-1]['source_ref']]
                assert item['reply'].get('validation') is None
            else:
                assert item['reply']['validation']['trial_ref'] == trials[-1]['source_ref']
                assert item['reply']['validation']['method_version'] == seal(design)
            reviews.append(deepcopy(evidence))
            raw = dict(business_decision=answer(evidence, 'wait_material'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def run():
        base = f'/api/v2/research-lab/projects/{project}/team-review'
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                version = (await client.get(base)).json()['review_version']
                queued = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert queued.status_code == 202, queued.text
            deadline = monotonic() + 60
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                    break
                await asyncio.sleep(.05)
            assert job.state == 'completed', (job.model_dump(), calls)
            assert len(trials) == {'capability_gap': 1, 'revised_trial': 2, 'named_tool': 4}[outcome]
            assert len(reviews) == 1
            expected = [['owner_work', 'lead'], ['method', None], ['tool_method', None]]
            if outcome == 'revised_trial':
                expected.append(['tool_method', None])
            elif outcome == 'named_tool':
                expected.extend([['tool_method', None]] * 3)
            assert calls == expected + [['owner_work', 'summary']]
            before = deepcopy(calls)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                public = await client.get(base)
                assert public.status_code == 200
                assert public.json()['state'] == 'summarized'
                public_item, = public.json()['summary']['items']
                reviewed_item, = reviews[0]['items']
                assert public_item['outcome'] == 'adopt'
                assert public_item['task_id'] == reviewed_item['task_id']
                assert public_item['work_id'] == reviewed_item['work_id']
                if outcome in ('revised_trial', 'named_tool'):
                    visible_task, = public.json()['tasks']
                    assert any(item['source_ref'] == reviewed_item['reply']['validation']['trial_ref']
                               for item in visible_task['prototypes'])
                else:
                    visible_task, = public.json()['tasks']
                    assert visible_task['prototypes'] == []
                assert (await client.post(base + '/jobs', json=dict(review_version=version,
                    allow_role_projection=True))).json()['job_id'] == job.job_id
            assert calls == before
            with e.ws.connection(readonly=True) as db:
                for table in ('flow_v2_approvals', 'flow_v2_starts'):
                    assert db.execute('select count(*) from ' + table).fetchone()[0] == 0
            attempts = list((root / 'prototype-attempts').glob('*/result.json'))
            assert len(attempts) == {'capability_gap': 0, 'revised_trial': 1, 'named_tool': 2}[outcome]
            with sqlite3.connect(worker.review.context(root, project)[3]) as db:
                events = [json.loads(row[0])['event']
                          for row in db.execute('select body from specialist_rounds order by rowid')]
            dispatched, = [event for event in events if event.get('op') == 'dispatch']
            protocol = 'role_trial_binding_v1'
            assert json.loads(dispatched['task']['assignment'])['trial_binding_protocol'] == protocol
            assert dispatched['method_packet']['trial_binding_protocol'] == protocol
            assert dispatched['request']['manifest']['trial_binding_protocol'] == protocol
            proof = dict(kind='fixed_provider_current_resident', outcome=outcome, calls=calls, trials=trials,
                         owner_review=reviews, job=job.model_dump(), public=public.json(),
                         natural_trial_binding_protocol=protocol,
                         actual_worker_runs=len(attempts), actual_official_calls=0, formal_approvals=0, formal_starts=0)
            (root / 'workflow-simplification-proof.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding='utf-8')

    asyncio.run(run())
