"""Method SDK entry exercises real dispatch, paid packets and controlled tools."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_team_round as rounds
from app.research_lab import team_dispatch as dispatch
from app.research_lab.planning import seal
from test_team_lead_owner_transport import initial_owner, accept, lead_start, env
from test_team_dispatch import sample_reply
from test_team_prototype_runner import sample
from test_research_lab_data_registration import commit, e


def test_method_sdk_actual_execution_and_checkpoint_reopen(initial_owner):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic method task.',
        minimum_delivery='Return an evidence-based method opinion.', assignments=[dict(
            task_ref='method', role='method', goal='Inspect controlled tools.',
            completion_criteria='Explain tool availability.', refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    s['outputs'].extend([
        dict(content='', tool_calls=[dict(id='notes', name='write_file',
            args=dict(file_path='/notes.md', content='Inspect synthetic tools before selecting a method.'))]),
        dict(content='', tool_calls=[dict(id='capabilities', name='research_method_tool',
            args=dict(request=dict(op='prototype_capabilities')))]),
        dict(content='', tool_calls=[dict(id='run', name='research_method_tool',
            args=dict(request=dict(op='prototype_run', prototype=sample())))]),
        dict(content=json.dumps(sample_reply('method', 'dataset')), tool_calls=[]),
    ])
    raw, producer = rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    assert raw == sample_reply('method', 'dataset')
    from app.api import research_team_tools
    with closing(sqlite3.connect(s['path'])) as db:
        trials = research_team_tools.consumed_history(db, s['version'], packet['task_id'], packet['binding'], 1)
    actual = trials[-1]['result']
    assert actual['status'] == 'matched'
    assert actual['execution']['kind'] == 'executed'
    assert actual['actual_output'] is not None
    assert rounds._has_method_sdk(s['root'], s['project'], s['version'], packet)
    call_count = len(s['calls'])
    assert rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet) == (raw, producer)
    assert len(s['calls']) == call_count
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'method', packet, raw, producer=producer)
        assert dispatch.status(db, s['version'])['tasks'][task['task_id']]['state'] == 'returned'


def test_resident_sdk_trial_and_leader_review_after_client_leaves(e, monkeypatch):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    import asyncio
    import getpass
    from time import monotonic
    import httpx
    from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
    from app.main import create_app
    from app.research_lab import chain_budget
    from test_research_lab_dialogue_u2 import ROUTE
    from test_team_dispatch_summary import answer

    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    for module in (api, worker):
        monkeypatch.setattr(module, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    project = e.f.create('Inspect and trial a synthetic method.', commit(e)['dataset_id'])
    chain_budget.ResearchChain(e.ws).create(project, chain_budget.TEAM_OBSERVATION_LIMITS,
        confirmed_by=getpass.getuser(), ttl_seconds=600, mode='live', team_authorization='a' * 64,
        role_design=True)
    calls, reviewed = [], []
    design = dict(evidence_refs=['dataset'], steps=['Check subtraction on a controlled synthetic sample.'],
        output='A tested subtraction method.', stop='No formal computation.', execution=None)

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        assert native_request is (slot == 'method_harness')
        calls.append(slot)
        wire_messages = messages['messages'] if native_request else messages
        body = json.loads(wire_messages[1]['content'])
        if slot == 'owner_work' and body.get('stage_origin', {}).get('stage') == 'lead':
            raw = dict(business_decision=dict(initial_answer='Fixed synthetic engineering fixture.',
                minimum_delivery='Deliver method evidence and limitations.', assignments=[dict(
                    task_ref='method', role='method', goal='Inspect tools and trial a synthetic method.',
                    completion_criteria='Explain trial evidence.', refs=sorted(body['materials']), depends_on=[],
                    method_delivery='validated_method')]))
        elif slot == 'method_harness':
            method_tool = next(item['function'] for item in messages['tools']
                if item['function']['name'] == 'research_method_tool')
            operation_schemas = method_tool['parameters']['properties']['request']['oneOf']
            assert {item['properties']['op']['const'] for item in operation_schemas} == {
                'prototype_capabilities', 'prototype_define', 'prototype_run'}
            named = next(item for item in operation_schemas if 'tool_version' in item['properties'])
            assert 'method_design' not in named['required']
            assert named['properties']['sample']['properties']['expectation']
            definition_schema = next(item for item in operation_schemas if 'definition' in item['properties'])
            assert definition_schema['properties']['definition']['properties']['steps']
            assert 'Exploration may omit method_design' in method_tool['description']
            history, pending = [], {}
            for message in wire_messages:
                if message['role'] == 'assistant':
                    for call in message.get('tool_calls', []):
                        pending[call['id']] = call['function']['name']
                elif message['role'] == 'tool':
                    history.append(dict(name=pending[message['tool_call_id']], value=message['content']))
            if not history:
                raw = dict(content='', tool_calls=[dict(id='notes', name='write_file',
                    args=dict(file_path='/notes.md', content='Check synthetic subtraction.'))])
            elif history[-1]['name'] == 'write_file':
                raw = dict(content='', tool_calls=[dict(id='capabilities', name='research_method_tool',
                    args=dict(request=dict(op='prototype_capabilities')))])
            else:
                evidence = json.loads(history[-1]['value'])['local_tool_receipt']
                if evidence.get('operation') == 'prototype_capabilities':
                    assert evidence['task_tool_versions'] is True
                    spec = sample()
                    definition = dict(name='difference', inputs=['sample'], steps=spec['steps'], output=spec['output'])
                    raw = dict(content='', tool_calls=[dict(id='define', name='research_method_tool',
                        args=dict(request=dict(op='prototype_define', definition=definition)))])
                elif evidence.get('operation') == 'prototype_define':
                    spec = sample()
                    for key in ('steps', 'output'):
                        del spec[key]
                    raw = dict(content='', tool_calls=[dict(id='trial', name='research_method_tool',
                        args=dict(request=dict(op='prototype_run', tool_version=evidence['tool']['version'],
                            sample=spec, method_design=design)))])
                else:
                    assert evidence['status'] == 'matched' and evidence['execution']['kind'] == 'executed'
                    assert evidence['actual_output'] is not None
                    receipt = json.loads(history[-1]['value'])
                    choices = receipt['tested_method_choices']
                    choice, = choices
                    assert choice == dict(trial_ref=receipt['source_ref'],
                        method_version=seal(design), method_design=design)
                    schema_text = wire_messages[0]['content'].rsplit(
                        '严格按 JSON Schema 只返回一个 JSON 对象：', 1)[1].lstrip()
                    schema, _ = json.JSONDecoder().raw_decode(schema_text)
                    method_schema = schema['oneOf'][0]
                    pairing, = [item for item in method_schema['allOf'] if
                        item.get('if', {}).get('properties', {}).get('validation', {}).get(
                            'properties', {}).get('trial_ref', {}).get('const') == choice['trial_ref']]
                    assert pairing['then']['properties']['research_design']['const'] == choice['method_design']
                    assert pairing['then']['properties']['validation']['properties']['method_version']['const'] == choice['method_version']
                    selected = sample_reply('method', 'dataset')
                    selected.update(disposition='design', method_id=None, pilot=None,
                        research_design=choice['method_design'], validation=dict(
                            method_version=choice['method_version'], trial_ref=choice['trial_ref'],
                            finding='The selected synthetic trial matched the exact method design.'))
                    raw = dict(content=json.dumps(selected), tool_calls=[])
        else:
            assert slot == 'owner_work' and body['stage_origin']['stage'] == 'summary'
            evidence = body['current_business_request']['evidence']
            item, = evidence['items']
            assert item['state'] == 'returned' and item['producer']['slot'] == 'method_harness'
            reviewed.append(item)
            raw = dict(business_decision=answer(evidence))
        if native_request:
            provider_calls = [dict(id=call['id'], type='function', function=dict(
                name=call['name'], arguments=json.dumps(call['args']))) for call in raw['tool_calls']]
            provider_message = dict(role='assistant', content=raw['content'], tool_calls=provider_calls)
            return dict(content=raw['content'], tool_calls=provider_calls, provider_message=provider_message,
                finish_reason='tool_calls' if provider_calls else 'stop', usage=None)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def execute():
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
            assert len(reviewed) == 1
            assert calls == ['owner_work'] + ['method_harness'] * 5 + ['owner_work']
            assert len(list((root / 'prototype-attempts').glob('*/result.json'))) == 1
    asyncio.run(execute())


def test_resident_sdk_business_repair_uses_original_checkpoint_and_leader_reviews(e, monkeypatch):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    import getpass
    from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
    from app.research_lab import chain_budget, team_rejection
    from test_research_lab_dialogue_u2 import ROUTE
    from test_team_dispatch_summary import answer

    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    for module in (api, worker):
        monkeypatch.setattr(module, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    project = e.f.create('Repair one rejected synthetic method task.', commit(e)['dataset_id'])
    chain_budget.ResearchChain(e.ws).create(project, chain_budget.TEAM_OBSERVATION_LIMITS,
        confirmed_by=getpass.getuser(), ttl_seconds=600, mode='live', team_authorization='b' * 64,
        role_design=True)
    calls, tool_calls, reviewed, native_wires, owner_stages, sdk_errors = [], [], [], [], [], []
    sentinel = 'OLD_REJECTED_REPLY_MUST_STAY_LOCAL_83a1'
    actual_run_method_sdk = rounds._run_method_sdk

    def track_method_sdk(*args, **kwargs):
        try:
            return actual_run_method_sdk(*args, **kwargs)
        except Exception as error:
            import traceback
            sdk_errors.append((type(error).__name__, str(error), traceback.format_exc().splitlines()[-8:]))
            raise

    monkeypatch.setattr(rounds, '_run_method_sdk', track_method_sdk)

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        assert native_request is (slot == 'method_harness')
        calls.append(slot)
        wire_messages = messages['messages'] if native_request else messages
        if native_request:
            native_wires.append(messages)
            state_message = next(message for message in reversed(wire_messages) if message['role'] == 'user')
            sdk_state = json.loads(state_message['content'])
            history, pending = [], {}
            for message in wire_messages:
                if message['role'] == 'assistant':
                    for call in message.get('tool_calls', []):
                        pending[call['id']] = call['function']['name']
                elif message['role'] == 'tool':
                    history.append(dict(name=pending[message['tool_call_id']], value=message['content']))
            repair = sdk_state.get('repair')
            if repair is None:
                if not history:
                    raw = dict(content='', tool_calls=[dict(id='notes', name='write_file', args=dict(
                        file_path='/notes.md', content='Method task note: inspect the controlled capability first.'))])
                    tool_calls.append('write_file')
                else:
                    rejected = sample_reply('method', 'dataset')
                    rejected['reason'] = sentinel
                    del rejected['decision_use']
                    raw = dict(content=json.dumps(rejected), tool_calls=[])
            else:
                assert repair['protocol'] == 'deepagents_method_repair_v1'
                assert len(repair['safe_errors']['issues']) > 0
                assert sentinel not in json.dumps(messages)
                if not any(item['name'] == 'read_file' for item in history):
                    raw = dict(content='', tool_calls=[dict(id='read-notes', name='read_file',
                        args=dict(file_path='/notes.md'))])
                    tool_calls.append('read_file')
                else:
                    assert 'Method task note' in str(history[-1]['value'])
                    raw = dict(content=json.dumps(sample_reply('method', 'dataset')), tool_calls=[])
        elif slot == 'owner_work':
            body = json.loads(wire_messages[1]['content'])
            owner_stages.append(body.get('stage_origin', {}).get('stage'))
            if body.get('stage_origin', {}).get('stage') == 'lead':
                assignment = dict(task_ref='method', role='method',
                    goal='Inspect tools and return a scoped method opinion.',
                    completion_criteria='Cite the original task material and state limits.',
                    refs=sorted(body['materials']), depends_on=[], method_delivery='candidate')
                raw = dict(business_decision=dict(initial_answer='Fixed synthetic method repair fixture.',
                    minimum_delivery='A repaired method opinion and a leader review.', assignments=[assignment]))
            else:
                evidence = body['current_business_request']['evidence']
                item, = evidence['items']
                assert item['state'] == 'returned'
                assert item['producer']['slot'] == 'repair_method_sdk'
                reviewed.append(item)
                raw = dict(business_decision=answer(evidence))
        else:
            pytest.fail(f'unexpected transport slot: {slot}')
        if native_request:
            provider_calls = [dict(id=call['id'], type='function', function=dict(
                name=call['name'], arguments=json.dumps(call['args']))) for call in raw['tool_calls']]
            provider_message = dict(role='assistant', content=raw['content'], tool_calls=provider_calls)
            return dict(content=raw['content'], tool_calls=provider_calls, provider_message=provider_message,
                finish_reason='tool_calls' if provider_calls else 'stop', usage=None)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    provider = transport.team_provider(root, project, confirm_external=True,
        review_version=rounds.context(root, project)[2])
    monkeypatch.setattr(worker, 'team_provider', lambda *args, **kwargs: provider)
    job = worker.enqueue(root, project, rounds.context(root, project)[2], lambda **kwargs: provider)
    assert worker.consume_one(root, job_id=job.job_id)
    result, = worker.jobs(root, project)
    current_panel = rounds.panel(root, project, None)
    panel_tasks = current_panel.get('tasks')
    task_debug = [{key: item.get(key) for key in ('task_id', 'role', 'status', 'error', 'transport_reconciliation')}
        for item in panel_tasks]
    from app.research_lab import method_harness_transport as method_protocol
    with closing(sqlite3.connect(rounds.context(root, project)[3])) as db:
        task, = dispatch.status(db, rounds.context(root, project)[2])['tasks'].values()
        task_events = dispatch._history(db, rounds.context(root, project)[2])
        sent = dispatch._sent(task_events, task['task_id'])
        method_events = [row['event'] for row in method_protocol.history(
            db, project, rounds.context(root, project)[2], provider.chain, sent['request'])]
    assert result.state == 'completed', (result.state, result.stage, result.reason, calls, owner_stages, task_debug,
        [(event['op'], event['step']) for event in method_events], sdk_errors)
    assert len(reviewed) == 1
    assert owner_stages == ['lead', 'summary']
    assert calls == ['owner_work', 'method_harness', 'method_harness',
        'method_harness', 'method_harness', 'owner_work']
    assert tool_calls == ['write_file', 'read_file']
    assert sentinel not in json.dumps(native_wires[2:])

    version, path = rounds.context(root, project)[2:4]
    with closing(sqlite3.connect(path)) as db:
        task, = dispatch.status(db, version)['tasks'].values()
        sent = dispatch._sent(dispatch._history(db, version), task['task_id'])
        family = team_rejection.replay(db, version, 'primary',
            transport.task_ticket(project, version, sent['request']))
        assert family['status'] == 'accepted'
        assert family['result']['producer'] == reviewed[0]['producer']
        assert task['state'] == 'returned'
    assert rounds._has_method_sdk(root, project, version, sent['request'])
    assert rounds._method_sdk_path(root, project, version, sent['request']).is_file()
