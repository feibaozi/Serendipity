"""Exploration executes before design selection but cannot certify a recommendation."""
import asyncio
from copy import deepcopy
import getpass
import json
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.api import research_team_tools as tools
from app.main import create_app
from app.research_lab import chain_budget, method_validation, specialist_rounds
from app.research_lab.planning import seal
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample


def test_explore_then_select_design_execute_and_deliver(e, monkeypatch):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    project = e.f.create('Determine a method using controlled synthetic experiments.', commit(e)['dataset_id'])
    chain_budget.ResearchChain(e.ws).create(project, chain_budget.TEAM_OBSERVATION_LIMITS,
        confirmed_by=getpass.getuser(), ttl_seconds=600, mode='live', team_authorization='a' * 64,
        role_design=True)
    design = dict(evidence_refs=['dataset'], steps=['Check subtraction on a newly selected sample.'],
        output='A synthetic subtraction method.', stop='No formal computation.', execution=None)
    calls, trials, reviews = [], [], []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body.get('stage_origin', {}).get('stage')
        calls.append((slot, stage))
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Fixed engineering test.',
                minimum_delivery='Select and validate a method after exploration.', assignments=[dict(
                    task_ref='method', role='method', goal='Explore before selecting a method.',
                    completion_criteria='Deliver a method supported by its own tested design.',
                    refs=sorted(body['materials']), depends_on=[], method_delivery='validated_method')]))
        elif slot == 'method':
            raw = dict(tool_request=dict(op='prototype_run', prototype=sample()))
        elif slot == 'tool_method':
            receipt = json.loads(messages[-1]['content'])
            trials.append(deepcopy(receipt))
            result = receipt['local_tool_receipt']
            assert result['status'] == 'matched' and result['execution']['kind'] == 'executed'
            assert result['actual_output'] is not None and result['formal_execution_authorized'] is False
            if len(trials) == 1:
                assert result['validation_guidance'] == 'exploratory_trial_v1'
                assert '不能直接作为 validation' in receipt['validation_guidance']
                for key in ('tested_method_design', 'method_version', 'selection_contract'):
                    assert key not in result
                assert 'method_version' not in receipt
                # Exercise the real delivery gate against this actual journaled
                # worker output; neither the source nor its validation is mocked.
                _, _, version, path = worker.review.context(root, project)
                with specialist_rounds.read_snapshot(path) as db:
                    source = tools.validate_source(db, version, receipt['source_ref'])
                    forged = sample_reply('method', 'dataset')
                    forged.update(disposition='design', method_blocked=None, research_design=design,
                        validation=dict(method_version=seal(design), trial_ref=receipt['source_ref'],
                                        finding='Attempt to label exploration as a tested method.'))
                    with pytest.raises(method_validation.MethodEvidenceError) as rejected:
                        method_validation.require_recommendation(db, version, source['task_id'], forged)
                    assert rejected.value.rule == 'method_trial_not_matched'
                selected = sample()
                selected.pop('parent_prototype')
                selected['tables']['sample']['rows'][0]['left'] = 4.0
                selected['expectation']['table']['rows'][0].update(left=4.0, difference=3.0)
                raw = dict(tool_request=dict(op='prototype_run', prototype=selected, method_design=design))
            else:
                assert len(trials) == 2
                assert result['validation_guidance'] == 'exact_tested_design_v1'
                assert result['tested_method_design'] == design
                assert result['prototype']['parent_prototype'] == trials[0]['source_ref']
                raw = sample_reply('method', 'dataset')
                raw.update(disposition='design', method_id=None, pilot=None, research_design=design,
                    validation=dict(method_version=receipt['method_version'], trial_ref=receipt['source_ref'],
                                    finding='The selected design matched the new sample.'))
        else:
            assert stage == 'summary', (slot, stage)
            evidence = body['current_business_request']['evidence']
            item, = evidence['items']
            assert item['state'] == 'returned'
            assert item['reply']['validation']['trial_ref'] == trials[1]['source_ref']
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
            assert calls == [('owner_work', 'lead'), ('method', None), ('tool_method', None),
                             ('tool_method', None), ('owner_work', 'summary')]
            assert len(reviews) == 1
            assert len(list((root / 'prototype-attempts').glob('*/result.json'))) == 2
            with e.ws.connection(readonly=True) as db:
                for table in ('flow_v2_approvals', 'flow_v2_starts'):
                    assert db.execute(f'select count(*) from {table}').fetchone()[0] == 0
    asyncio.run(run())
