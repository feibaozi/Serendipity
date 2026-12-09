"""Fixed normal-entry proof of owner access, selected task scope and actual wire scope."""
import asyncio
import getpass
import json
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.api import research_team_round as rounds
from app.research_lab import method_harness_transport, specialist_pilot
from app.research_lab.planning import canonical, seal
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def _run_task_materials(e, monkeypatch, *, lookup=False, first_dispatch=False):
    root = e.ws.root
    question = ('短期涨得过多是否容易回调，跌得过深是否容易反弹？' if lookup else
        '银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？')
    minimum = ('Initial source limitation note.' if first_dispatch else
        'Continue the same question to an explicit design-gap handoff; formal calculation requires separate approval.')
    unrelated = 'UNRELATED_ASSISTANCE_MATERIAL_ONLY_FOR_OWNER'
    goals = dict(data='DATA_TASK_GOAL inspect only the selected catalogue.',
        method='METHOD_TASK_GOAL identify a candidate or an evidenced method gap.')
    criteria = dict(data='DATA_TASK_DONE preserve selected source limits.',
        method='METHOD_TASK_DONE preserve the question and report candidate limitations.')
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    project = e.f.create(question, commit(e)['dataset_id'])
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode='live', team_authorization='a' * 64, role_design=True)
    calls, scoped_wires, owner_access, lookup_results = [], [], [], []
    submitted = {}

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        wire = messages['messages'] if native_request else messages
        body = json.loads(wire[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot, stage])
        if stage == 'lead':
            if first_dispatch:
                assert body['task_material_protocol'] == 'owner_task_materials_v1'
                assert 'dataset' in body['materials']
                assert 'instruction' not in body['current_business_request']
                assert 'schema' not in body['current_business_request']
                assert 'wire_action_schema_only' not in body
                assert wire[0]['content'].count('JSON Schema: ') == 1
                owner_access.append(dict(material_keys=sorted(body['materials']),
                    source_versions=body['source_versions'], owner_step=body['binding']))
                tasks = [dict(task_ref='first_' + role, role=role, goal=goals[role],
                    completion_criteria=criteria[role], refs=['_question'], depends_on=[],
                    method_delivery='candidate' if role == 'method' else None) for role in ('data', 'method')]
                del tasks[0]['refs']  # Normal lead intake must bind omission to the question only.
                raw = dict(business_decision=dict(initial_answer='Check independently selected source limits.',
                    minimum_delivery=minimum, assignments=tasks))
                return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
            raw = dict(business_decision=dict(initial_answer='Catalogue limitations can be documented first.',
                minimum_delivery='Initial source limitation note.', assignments=[dict(
                    task_ref='initial', role='data', goal='Identify initial supplied source limits.',
                    completion_criteria='Retain uncertainty without market calculation.',
                    refs=sorted(body['materials']), depends_on=[], method_delivery=None)]))
        elif stage == 'summary':
            evidence = body['current_business_request']['evidence']
            if not evidence.get('user_delivery_intents'):
                raw = dict(business_decision=answer(evidence, 'stop_round'))
            elif not any(ref.startswith('peer:') for ref in body['materials']) and not evidence.get('owner_assignments'):
                raw = dict(ask_role=dict(role='custodian', question='Give an ancillary source-retention note.',
                    decision_use='Keep that separate from the small downstream tasks.', refs=['dataset'], continuation=None))
            elif not evidence.get('owner_assignments'):
                assert unrelated in json.dumps(body['materials'])
                assert 'dataset' in body['materials'] and len(body['materials']) > 2
                assert body['confirmed_research_context']['delivery_intents'][-1]['minimum_delivery'] == minimum
                owner_access.append(dict(material_keys=sorted(body['materials']),
                    source_versions=body['source_versions'], owner_step=body['binding']))
                raw = dict(assign_work=dict(reason='The owner has separated the ancillary note from the actual task evidence.',
                    tasks=[dict(task_ref='small_' + role, role=role, goal=goals[role],
                        completion_criteria=criteria[role], refs=['_question'] if lookup else ['dataset'], depends_on=[],
                        method_delivery='candidate' if role == 'method' else None)
                        for role in (('method',) if lookup else ('data', 'method'))]))
            else:
                ids = set(evidence['owner_assignments'][-1]['task_ids'])
                selected = [item for item in evidence['items'] if item['task_id'] in ids]
                assert len(selected) == (1 if lookup else 2) and all(item['state'] == 'returned' and item['work_id'] for item in selected)
                raw = dict(business_decision=answer(evidence, 'stop_round'))
        elif slot == 'custodian':
            raw = dict(status='supported', finding=unrelated, refs=['dataset'])
        else:
            role = 'method' if native_request else slot.removeprefix('tool_')
            task = body['task'] if native_request else body
            selected = first_dispatch or native_request or sum(s == 'data' for s, _ in calls) > 1
            lookup_receipt = None
            if lookup and selected:
                tools = [message for message in wire if message['role'] == 'tool'] if native_request else []
                if not native_request and slot == 'tool_data':
                    tools = [wire[-1]]
                if tools:
                    lookup_receipt = json.loads(tools[-1]['content'])
                    result = lookup_receipt['local_tool_receipt']
                    assert result['operation'] == 'material_lookup' and result['status'] == 'available'
                    assert result['original_ref'] == 'dataset' and result['formal_execution_authorized'] is False
                    assert lookup_receipt['source_ref'].startswith('tool:')
                    lookup_results.append(dict(role=role, source_ref=lookup_receipt['source_ref'], result=result))
                else:
                    assert set(task['materials']) == {'_question'}
                    assert 'dataset' not in task['materials']
                    text = json.dumps(wire, ensure_ascii=False)
                    assert unrelated not in text and goals[role] in text and criteria[role] in text
                    if not first_dispatch:
                        assert minimum in text and submitted['binding'] in text
                    if not native_request:
                        return dict(content=json.dumps(dict(tool_request=dict(op='material_lookup', ref='dataset'))),
                            finish_reason='stop', usage=None)
                    arguments=json.dumps(dict(request=dict(op='material_lookup', ref='dataset')))
                    function_call=dict(id='fetch_catalogue', type='function', function=dict(
                        name='research_method_tool', arguments=arguments))
                    return dict(content='', tool_calls=[function_call], provider_message=dict(
                        role='assistant', content='', tool_calls=[function_call]), finish_reason='tool_calls', usage=None)
            if selected:
                assert role in ('data', 'method')
                if lookup:
                    assert set(task['materials']) <= {'_question', lookup_receipt['source_ref']}
                    assert 'dataset' not in task['materials']
                else:
                    assert set(task['materials']) == {'dataset', '_question'}
                assert task['question'] == question and task['materials']['_question'] == question
                text = json.dumps(wire, ensure_ascii=False)
                assert goals[role] in text and criteria[role] in text
                if not first_dispatch:
                    assert minimum in text and submitted['binding'] in text
                assert unrelated not in text and 'peer:' not in json.dumps(task['materials'])
                scoped_wires.append(dict(role=role, materials=sorted(task['materials']),
                    goal=goals[role], completion_criteria=criteria[role], wire=wire))
            raw = sample_reply(role, lookup_receipt['source_ref'] if lookup_receipt else 'dataset')
            if lookup_receipt and role == 'method':
                source_ref = lookup_receipt['source_ref']
                raw.update(disposition='design', method_id=None, pilot=None, research_design=dict(
                    evidence_refs=[source_ref], steps=['Read the authorized catalogue and identify the remaining design gap.'],
                    output='A candidate design-gap note, without an observational market claim.',
                    stop='No formal calculation without user approval and explicit start.', execution=None))
            if native_request:
                assert slot == 'method_harness'
                content = json.dumps(raw)
                return dict(content=content, tool_calls=[], provider_message=dict(
                    role='assistant', content=content, tool_calls=[]), finish_reason='stop', usage=None)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def until(predicate):
        deadline = monotonic() + 90
        while monotonic() < deadline:
            job, = worker.jobs(root, project)
            if predicate(job):
                return job
            if job.state in ('blocked', 'needs_reconciliation'):
                raise AssertionError((job.model_dump(), calls))
            await asyncio.sleep(.05)
        raise AssertionError((job.model_dump(), calls))

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                initial = await client.get(base)
                assert initial.status_code == 200, initial.text
                version = initial.json()['review_version']
                queued = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert queued.status_code == 202, queued.text
            first = await until(lambda job: job.state == 'completed')
        if first_dispatch:
            final = first
        else:
            assert first.decision['action'] == 'round_stopped' and len(calls) == 3
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                response = await client.post(base + '/delivery-intent', json=dict(
                    review_version=version, summary_receipt=first.decision['summary_receipt'], source_message_id='1' * 64,
                    minimum_delivery=minimum, confirm_official_model=True, source_kind='manual_developer_transcription'))
                assert response.status_code == 201, response.text
                submitted.update(response.json())
            async with app.router.lifespan_context(app):
                final = await until(lambda job: job.state == 'completed'
                    and job.decision['summary_receipt'] != first.decision['summary_receipt'])
        assert final.job_id == first.job_id and final.review_version == version
        assert final.decision['action'] == 'round_stopped' and final.plan is None
        assert not final.decision['authorized_to_execute'] and not final.decision['closed']
        assert len(owner_access) == 1 and {item['role'] for item in scoped_wires} == ({'method'} if lookup and not first_dispatch else {'data', 'method'})
        if lookup:
            assert len(lookup_results) == (2 if first_dispatch else 1)
        before_duplicate = list(calls)
        with e.ws.connection(readonly=True) as db:
            counts_before = [db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                for table in ('model_grants', 'model_receipts')]
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                duplicate = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert duplicate.status_code == 202 and duplicate.json()['job_id'] == final.job_id
                await asyncio.sleep(.4)
                current, = worker.jobs(root, project)
                assert current.model_dump() == final.model_dump()
        assert calls == before_duplicate
        with sqlite3.connect(worker.review.context(root, project)[3].resolve().as_uri() + '?mode=ro', uri=True) as db:
            rows = [dict(binding=binding, **json.loads(body)) for binding, body in
                db.execute('SELECT binding,body FROM specialist_rounds ORDER BY rowid')]
            assignment, = [row for row in rows if row.get('event', {}).get('op') == ('primary_publication' if first_dispatch else 'owner_tasks_assigned')]
            assignments = assignment['event']['first_reply']['assignments'] if first_dispatch else assignment['event']['assignments']
            if first_dispatch:
                lead_claim, = [row['event']['packet'] for row in rows if row.get('event', {}).get('op') == 'claim'
                    and row['event'].get('packet', {}).get('stage_origin', {}).get('stage') == 'lead']
                assert lead_claim['wire_action_schema_only'] is True
                assert 'schema' in lead_claim['current_business_request']
                assert 'instruction' in lead_claim['current_business_request']
            ids = {task['task_id'] for task in assignments}
            assert set(assignment['event']['input_scope']['materials']) == set(owner_access[0]['material_keys'])
            if not first_dispatch:
                assert any(ref.startswith('peer:') for ref in assignment['event']['input_scope']['materials'])
            assert all(task['refs'] == (['_question'] if lookup else ['dataset']) for task in assignments)
            if lookup:
                for task_id in ids:
                    result, = [item for item in lookup_results if item['result']['task_id'] == task_id]
                    dispatched, = [row['event'] for row in rows if row.get('event', {}).get('op') == 'dispatch'
                        and row['event']['task_id'] == task_id]
                    assert set(dispatched['task']['materials']) == {'_question'}
                    assert dispatched['task']['materials']['_question'] == question
                    assert 'material_lookup' in dispatched['request']['tool_instructions']
                    assert result['result']['request_binding'] == dispatched['request']['binding']
                    actual_work, = [row['event'] for row in rows if row.get('event', {}).get('op') == 'work'
                        and row['event']['id'] == final.decision['branches'][task_id]['work_id']]
                    assert result['source_ref'] in actual_work['raw']['basis']
                    if result['role'] == 'method':
                        assert actual_work['raw']['proposal']['research_design']['evidence_refs'] == [result['source_ref']]
                        method_packet = dispatched['method_packet']
                        assert method_packet['progress_protocol'] == 'task_progress_v2'
                        assignment_body = json.loads(json.loads(method_packet['inputs']['task']['minimum_delivery'])['assignment'])
                        assert assignment_body['progress_protocol'] == 'task_progress_v2'
                        schema = method_packet['schema']
                        progress_action, = [node for node in schema['oneOf'] if 'task_progress' in node.get('properties', {})]
                        progress_schema = progress_action['properties']['task_progress']
                        assert set(progress_schema['properties']) == {'summary', 'evidence_refs', 'unresolved', 'next_action', 'wait_for'}
                        assert progress_schema['additionalProperties'] is False
                        producer = actual_work['raw']['producer']
                        method_harness_transport.require_producer(producer, project=project, version=version,
                            task_id=task_id, binding=dispatched['request']['binding'])
                        assert result['source_ref'] in producer['source_scope']
                        sdk_path = rounds._method_sdk_path(root, project, version, dispatched['request'])
                        with sqlite3.connect(sdk_path.resolve().as_uri() + '?mode=ro', uri=True) as checkpoint:
                            assert checkpoint.execute('SELECT document FROM method_task_binding').fetchall() == [(canonical(dispatched['request']),)]
                            assert checkpoint.execute("SELECT count(*) FROM method_runtime_steps WHERE kind='tool'").fetchone()[0] == 1
                            assert checkpoint.execute("SELECT count(*) FROM method_runtime_steps WHERE kind='model'").fetchone()[0] == 2
                        with e.ws.connection(readonly=True) as ledger:
                            paid, = ledger.execute('SELECT result,input_document FROM model_receipts WHERE request_key=?',
                                (producer['ticket'],)).fetchall()
                            saved = json.loads(paid[0])
                            assert saved['status'] == 'returned'
                            assert seal(json.loads(paid[1])) == producer['wire_hash']
                            paid_raw = json.loads(saved['understanding']['content'])
                            normalized = specialist_pilot._method_reply(method_packet['inputs']).model_validate(paid_raw).model_dump()
                            assert normalized == actual_work['raw']['proposal']
            assert all(final.decision['branches'][task_id]['outcome'] == 'adopt'
                and final.decision['branches'][task_id]['work_id'] for task_id in ids)
        with e.ws.connection(readonly=True) as db:
            assert [db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                for table in ('model_grants', 'model_receipts')] == counts_before
            assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
            assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
        (root / 'task-materials-proof.json').write_text(json.dumps(dict(
            kind='fixed_provider_task_materials', calls=calls, owner_access=owner_access, selected_wires=scoped_wires,
            authorized_lookup=lookup, first_dispatch=first_dispatch, lookup_results=lookup_results,
            final=final.model_dump(), formal_approvals=0, formal_starts=0, official_model_calls=0,
            duplicate_notice_new_calls=len(calls) - len(before_duplicate),
            user_input_origin='fixed_engineering_delivery_intent'), ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'task-materials-observation.json').write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')


def test_owner_selects_small_task_scope_without_losing_question_or_confirmed_intent(e, monkeypatch):
    _run_task_materials(e, monkeypatch)


def test_native_method_looks_up_authorized_unselected_material_without_mutating_dispatch(e, monkeypatch):
    _run_task_materials(e, monkeypatch, lookup=True)


def test_first_owner_assigns_question_only_tasks_with_authorized_material_lookup(e, monkeypatch):
    _run_task_materials(e, monkeypatch, lookup=True, first_dispatch=True)
