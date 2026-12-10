"""SDK tasks resume through the normal worker without an old role ticket."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_team_round as rounds, research_team_worker as worker
from app.research_lab import team_dispatch as dispatch
from test_team_lead_owner_transport import initial_owner, accept, lead_start, env
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_research_lab_dialogue_u2 import ROUTE


def test_worker_recovers_sdk_checkpoint_without_old_role_projection(initial_owner, monkeypatch):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped method evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Read synthetic capabilities.', completion_criteria='Explain capability scope.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    actual_call = s['provider'].method_harness_call
    s['outputs'].append(dict(content='', tool_calls=[dict(id='cap', name='research_method_tool',
        args=dict(request=dict(op='prototype_capabilities')))]))

    def interrupted(packet, step, *args, **kwargs):
        if step == 1:
            raise RuntimeError('fixed process interruption before next send')
        return actual_call(packet, step, *args, **kwargs)

    monkeypatch.setattr(s['provider'], 'method_harness_call', interrupted)
    with pytest.raises(RuntimeError, match='fixed process interruption'):
        rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    monkeypatch.setattr(s['provider'], 'method_harness_call', actual_call)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'team_provider', lambda *args, **kwargs: s['provider'])
    job = worker.enqueue(s['root'], s['project'], s['version'], lambda **kwargs: s['provider'])
    row = job.model_dump()
    worker._mark(s['root'], row, 'needs_reconciliation', 'begin', 'fixed interrupted task')

    def no_old_role(*args, **kwargs):
        pytest.fail('SDK task asked for the old role projection')

    monkeypatch.setattr(s['provider'], 'role', no_old_role)
    monkeypatch.setattr(s['provider'], 'known_reply', no_old_role)
    with closing(sqlite3.connect(s['path'])) as db:
        assert list(worker._role_claims(db, s['root'], row, s['question'], s['materials'])) == []
        assert len(list(worker._confirmed_tool_tickets(db, s['root'], row))) == 1
    assert worker._wake(s['root'])
    s['outputs'].append(dict(content=json.dumps(sample_reply('method', 'dataset')), tool_calls=[]))
    actual_owner = s['provider'].owner_work

    def review_current(packet, ticket):
        evidence = packet['current_business_request']['evidence']
        item, = evidence['items']
        assert item['state'] == 'returned' and item['producer']['slot'] == 'method_harness'
        s['outputs'].append(dict(business_decision=answer(evidence)))
        return actual_owner(packet, ticket)

    monkeypatch.setattr(s['provider'], 'owner_work', review_current)
    assert worker.consume_one(s['root'], job_id=job.job_id)
    result, = worker.jobs(s['root'], s['project'])
    assert result.state == 'completed', result.model_dump()
    assert s['calls'] == ['owner_work', 'method_harness', 'method_harness', 'owner_work']


def test_sdk_unknown_transport_does_not_create_a_receipt_wake(initial_owner, monkeypatch):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped opinion.', assignments=[dict(task_ref='method', role='method',
            goal='Inspect tools.', completion_criteria='Explain limitations.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    s['unknown'] = True
    with pytest.raises(rounds.RoleReceiptPending):
        rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    row = dict(project_id=s['project'], review_version=s['version'], chain_id=s['chain'], round_number=1)
    from app.research_lab.planning import seal
    row['job_id'] = seal([s['project'], s['version'], s['chain'], 1])
    with closing(sqlite3.connect(s['path'])) as db:
        assert list(worker._confirmed_tool_tickets(db, s['root'], row)) == []
    assert s['calls'] == ['owner_work', 'method_harness']
    from app.research_lab import dialogue, method_harness_transport as protocol, method_transport_recovery as recovery
    with closing(sqlite3.connect(s['path'])) as db:
        issued = protocol.require_request(db,s['project'],s['version'],s['chain'],packet,0)
    with dialogue.connection(s['root']) as db:
        prior = recovery.resolve(db,s['project'],issued['ticket'],chain=s['chain'])
    with pytest.raises(ValueError):
        recovery.submit(s['root'],s['project'],review_version=s['version'],chain=s['chain'],packet=packet,
            step=0,original_grant=prior['link'][1],reason='Remote unknown must stay pending.',provider=s['provider'],
            evidence=dict(before_send_called=False,upstream_send_called=False,diagnosis='Fixed fixture.',artifact_sha256='a'*64))


def test_old_confirmed_tool_request_skips_final_intake_projection(initial_owner, monkeypatch):
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped opinion.', assignments=[dict(task_ref='method', role='method',
            goal='Inspect tools.', completion_criteria='Explain limitations.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    raw = dict(tool_request=dict(op='prototype_capabilities'))
    s['outputs'].append(raw)
    assert s['provider'].role('method', packet) == raw

    def forbidden(*args, **kwargs):
        pytest.fail('known tool request entered final receipt intake')

    monkeypatch.setattr(worker, '_known', forbidden)
    with closing(sqlite3.connect(s['path'])) as db:
        assert list(worker._role_claims(db, s['root'], dict(project_id=s['project'],
            review_version=s['version'], chain_id=s['chain']), s['question'], s['materials'])) == []


def test_dispatched_method_starts_native_stage_without_consuming_old_reply(initial_owner, monkeypatch):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped method evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Read synthetic capabilities.', completion_criteria='Explain capability scope.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    from app.api import research_team_tools as tools
    tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
        s['chain'], 1, {'tool_request': {'op': 'prototype_capabilities'}}, turn=0)
    def forbidden(*args, **kwargs):
        pytest.fail('native stage consumed old role reply')
    monkeypatch.setattr(s['provider'], 'known_reply', forbidden)
    monkeypatch.setattr(s['provider'], 'role', forbidden)
    s['outputs'].extend([dict(content='', tool_calls=[dict(id='new_cap', name='research_method_tool',
        args=dict(request=dict(op='prototype_capabilities')))]),
        dict(content=json.dumps(sample_reply('method', 'dataset')), tool_calls=[])])
    actual_owner = s['provider'].owner_work
    def review_current(packet, ticket):
        evidence = packet['current_business_request']['evidence']
        s['outputs'].append(dict(business_decision=answer(evidence)))
        return actual_owner(packet, ticket)
    monkeypatch.setattr(s['provider'], 'owner_work', review_current)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'team_provider', lambda *args, **kwargs: s['provider'])
    import asyncio
    from time import monotonic
    import httpx
    from app.api import research_lab as api
    from app.main import create_app
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', s['root'])
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    async def execute():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                queued = await client.post(f"/api/v2/research-lab/projects/{s['project']}/team-review/jobs",
                    json=dict(review_version=s['version'], allow_role_projection=True))
                assert queued.status_code == 202, queued.text
            deadline = monotonic() + 60
            while monotonic() < deadline:
                finished, = worker.jobs(s['root'], s['project'])
                if finished.state in ('completed', 'blocked', 'needs_reconciliation'):
                    break
                await asyncio.sleep(.05)
            assert finished.state == 'completed', finished.model_dump()
    asyncio.run(execute())
    with closing(sqlite3.connect(rounds._method_sdk_path(s['root'], s['project'], s['version'], packet))) as db:
        assert db.execute('SELECT tool_start FROM method_stage').fetchone() == (1,)
    with closing(sqlite3.connect(s['path'])) as db:
        assert dispatch.status(db, s['version'])['tasks'][task['task_id']]['state'] == 'returned'
        assert len(tools.consumed_history(db, s['version'], task['task_id'], packet['binding'], 1)) == 2
        from app.research_lab import method_harness_transport as protocol
        first = protocol.require_request(db, s['project'], s['version'], s['chain'], packet, 0)
        context = json.loads(first['messages'][-1]['content'])
        assert context['tool_turn'] is None and context['history'] == []
        old = tools.consumed_history(db, s['version'], task['task_id'], packet['binding'], 0)[0]
        assert old['ref'] not in json.dumps(first['messages'])
    assert s['calls'] == ['owner_work', 'method_harness', 'method_harness', 'owner_work']


def test_native_takeover_preserves_unknown_original_transport(initial_owner):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Inspect tools.', completion_criteria='Explain limits.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    s['unknown'] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].role('method', packet)
    with pytest.raises(rounds.RoleReceiptPending, match='prior method transport'):
        rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    assert s['calls'] == ['owner_work', 'method']
    assert not rounds._has_method_sdk(s['root'], s['project'], s['version'], packet)


@pytest.mark.parametrize('failure_kind', ['guard_rejection', 'reserved_exit'])
def test_sdk_proven_local_send_reconciles_same_step_append_only(initial_owner, monkeypatch, failure_kind):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    from app.api import research_role_transport as transport
    from app.research_lab import dialogue, method_harness_transport as protocol, method_transport_recovery as recovery
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Inspect tools.', completion_criteria='Explain limits.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    original_send = transport.model_channel.send_once
    class ReservedExit(BaseException):
        pass
    def local_failure(*args, **kwargs):
        if failure_kind == 'reserved_exit':
            raise ReservedExit('fixed terminal worker before transport callback')
        raise AssertionError('fixed local projection observer rejection')
    monkeypatch.setattr(transport.model_channel, 'send_once', local_failure)
    with pytest.raises(ReservedExit if failure_kind == 'reserved_exit' else rounds.RoleReceiptPending):
        rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    with closing(sqlite3.connect(s['path'])) as db:
        issued = protocol.require_request(db,s['project'],s['version'],s['chain'],packet,0)
    with dialogue.connection(s['root']) as db:
        prior = recovery.resolve(db,s['project'],issued['ticket'],chain=s['chain'])
    assert prior['result']['transport_phase'] == ('reserved' if failure_kind == 'reserved_exit' else 'local_pre_send_rejected')
    frozen = {key:value for key,value in prior.items() if key != 'pending'}
    evidence = dict(before_send_called=False,upstream_send_called=False,
                    diagnosis='Fixed observer rejected before before_send.',artifact_sha256='a'*64)
    if failure_kind == 'reserved_exit':
        evidence.update(kind='engineering_sdk_reserved_worker_exit_v1',consumer_terminal=True,
                        consumer_session_id=9840,consumer_exit_code=1)
    result = recovery.submit(s['root'],s['project'],review_version=s['version'],chain=s['chain'],
        packet=packet,step=0,original_grant=prior['link'][1],reason='Fixed local observer, before_send never called.',
        provider=s['provider'],evidence=evidence)
    assert result['authorized_to_execute'] is False
    row = dict(project_id=s['project'],review_version=s['version'],chain_id=s['chain'],round_number=1)
    from app.research_lab.planning import seal
    row['job_id'] = seal([s['project'],s['version'],s['chain'],1])
    with closing(sqlite3.connect(s['path'])) as db:
        assert len(list(worker._confirmed_tool_tickets(db,s['root'],row))) == 1
    monkeypatch.setattr(transport.model_channel, 'send_once', original_send)
    s['outputs'].append(dict(content=json.dumps(sample_reply('method','dataset')),tool_calls=[]))
    raw, producer = rounds._run_method_sdk(s['root'],s['project'],s['version'],s['provider'],packet)
    assert raw == sample_reply('method','dataset')
    assert producer['sdk_step'] == 0 and producer['ticket'] == issued['ticket']
    with dialogue.connection(s['root']) as db:
        actual = recovery.resolve(db,s['project'],issued['ticket'],chain=s['chain'])
        assert actual['result']['status'] == 'returned' and actual['pending'] is None
        assert actual['link'][1] != prior['link'][1]
        assert recovery._record(db,s['project'],issued['ticket'],prior['link'][1]) == frozen


def test_sdk_paid_format_failure_returns_to_same_author_with_new_step(initial_owner, monkeypatch):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    from app.api import research_role_transport as transport
    from app.research_lab import dialogue, method_harness_transport as protocol
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Inspect tools.', completion_criteria='Explain limits.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    original_send = transport.model_channel.send_once
    malformed = '{"tool_request":{"op":"prototype_run"'
    wires = []
    def paid_reply(route,messages,output,*,before_send,build_messages):
        if not wires:
            before_send()
            wires.append(messages)
            s['calls'].append('method_harness')
            return dict(content=malformed,finish_reason='stop',usage=None)
        actual_wire = build_messages(messages)
        wires.append(actual_wire)
        return original_send(route,messages,output,before_send=before_send,build_messages=build_messages)
    monkeypatch.setattr(transport.model_channel,'send_once',paid_reply)
    s['outputs'].append(dict(content=json.dumps(sample_reply('method','dataset')),tool_calls=[]))
    raw, producer = rounds._run_method_sdk(s['root'],s['project'],s['version'],s['provider'],packet)
    assert raw == sample_reply('method','dataset') and producer['sdk_step'] == 1
    with closing(sqlite3.connect(s['path'])) as db:
        history = protocol.history(db,s['project'],s['version'],s['chain'],packet)
        assert [row['event']['op'] for row in history] == ['request','failure','request','response']
        first = protocol.require_request(db,s['project'],s['version'],s['chain'],packet,0)
        second = protocol.require_request(db,s['project'],s['version'],s['chain'],packet,1)
    assert first['ticket'] != second['ticket']
    feedback = json.loads(second['messages'][-1]['content'])['format_feedback']
    assert feedback['failures'] == ['invalid_json']
    assert malformed not in json.dumps(second['messages'])
    with dialogue.connection(s['root']) as db:
        original = db.execute('SELECT result FROM model_receipts WHERE request_key=?',(first['ticket'],)).fetchone()[0]
        assert json.loads(original)['content'] == malformed
        assert json.loads(original)['status'] == 'rejected'
    count = len(s['calls'])
    assert rounds._run_method_sdk(s['root'],s['project'],s['version'],s['provider'],packet) == (raw,producer)
    assert len(s['calls']) == count


def test_repeated_sdk_format_diagnosis_reaches_owner_without_blind_retry(initial_owner, monkeypatch):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    from app.api import research_role_transport as transport
    from app.research_lab import dialogue, method_harness_transport as protocol
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Inspect tools.', completion_criteria='Explain limits.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    actual_send = transport.model_channel.send_once
    malformed = '{"content":'
    def repeated_failure(route, messages, output, *, before_send, build_messages):
        if build_messages.__self__.purpose == 'precompute_team:method_harness':
            before_send()
            s['calls'].append('method_harness')
            return dict(content=malformed, finish_reason='stop', usage=None)
        return actual_send(route, messages, output, before_send=before_send, build_messages=build_messages)
    monkeypatch.setattr(transport.model_channel, 'send_once', repeated_failure)
    actual_owner = s['provider'].owner_work
    reviewed = []
    def review_blocked(packet, ticket):
        evidence = packet['current_business_request']['evidence']
        item, = evidence['items']
        assert item['state'] == 'failed'
        assert 'SDK 格式补正受阻' in item['error']
        assert 'invalid_json' in item['error']
        reviewed.append(item)
        decision = answer(evidence)
        from copy import deepcopy
        from app.research_lab import team_dispatch_summary as summary
        invalid = deepcopy(decision)
        invalid['items'][0]['outcome'] = 'adopt'
        with pytest.raises(ValueError, match='failed or blocked task requires unresolved'):
            summary.normalize(evidence, invalid)
        s['outputs'].append(dict(business_decision=decision))
        return actual_owner(packet, ticket)
    monkeypatch.setattr(s['provider'], 'owner_work', review_blocked)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'team_provider', lambda *args, **kwargs: s['provider'])
    job = worker.enqueue(s['root'], s['project'], s['version'], lambda **kwargs: s['provider'])
    assert worker.consume_one(s['root'], job_id=job.job_id)
    final, = worker.jobs(s['root'], s['project'])
    assert final.state == 'completed', final.model_dump()
    assert len(reviewed) == 1
    assert s['calls'].count('method_harness') == 2
    with closing(sqlite3.connect(s['path'])) as db:
        sent = next(row['event'] for row in dispatch._history(db, s['version'])
            if row['event']['op'] == 'dispatch' and row['event']['role'] == 'method')
        events = protocol.history(db, s['project'], s['version'], s['chain'], sent['request'])
    assert [row['event']['op'] for row in events] == ['request', 'failure', 'request', 'failure']
    with dialogue.connection(s['root']) as db:
        assert len([json.loads(row[0]) for row in db.execute('SELECT result FROM model_receipts')
            if json.loads(row[0]).get('content') == malformed]) == 2
    calls = list(s['calls'])
    assert not worker.consume_one(s['root'], job_id=job.job_id)
    assert s['calls'] == calls


def test_sdk_empty_tool_scope_still_requires_actual_paid_completion(initial_owner):
    s = initial_owner
    from app.research_lab import method_harness_transport as protocol, team_dispatch_summary as summary
    from app.research_lab.planning import seal
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Explain limits.', completion_criteria='Return a scoped opinion.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
        fabricated = dict(slot='method_harness', ticket=seal([protocol.PROTOCOL, s['project'], s['version'],
            packet['task_id'], packet['binding'], 0]), wire_hash='a' * 64, sdk_step=0, source_scope={})
        dispatch.collect(db, s['version'], task['task_id'], binding=packet['binding'],
            reply=sample_reply('method', 'dataset'), producer=fabricated)
        with pytest.raises(ValueError, match='SDK completion differs from its actual paid final'):
            summary.facts(db, s['version'])
