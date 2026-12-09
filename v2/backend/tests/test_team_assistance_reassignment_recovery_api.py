"""Original-ticket maintenance recovery for a lead-selected replacement helper."""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, specialist_rounds, team_consultation as consultation
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection, team_stalled_review as stalled
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome', ['owner_paid_before_application', 'helper_paid_before_intake', 'helper_unknown'])
def test_replacement_helper_original_receipt_recovery_never_reassigns_or_resends(env, monkeypatch, outcome):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核目录口径、覆盖限制及必要协助，保留独立成果。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, parent_messages, helper_inputs, summaries, readbacks, identities = [], [], [], [], [], {}
    fault, parked = Event(), Event()
    original_bad = dict(status='supported', finding='LOCAL_REJECTED_HELPER_OPINION', refs=['LOCAL_UNAPPROVED_HELPER_REF'])
    repaired_bad = dict(status='supported', finding='只换说明仍未纠正原引用合同。', refs=['ANOTHER_UNAPPROVED_HELPER_REF'])
    original_ask = dict(role='observer', question='目录声明能否证明本题的实际覆盖？',
        decision_use='决定哪些覆盖限制必须保留及下一步能做什么。', refs=['dataset'], continuation=None)
    helper_answer = dict(status='supported', finding='新承办仅确认目录口径；实际覆盖仍需独立证据。', refs=['dataset'])
    owner_decision = None

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route, messages, output, *, before_send, build_messages):
        nonlocal owner_decision
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='先核目录边界，必要时向同事求助；留存工作独立推进。',
                minimum_delivery='有据的目录口径、覆盖限制及未决项。', assignments=[
                    dict(task_ref='scope', role='data', goal='核资料口径及覆盖依据。',
                         completion_criteria='保留依据、限制和未决项。', refs=['dataset'], depends_on=[]),
                    dict(task_ref='archive', role='custodian', goal='独立核对材料留存。',
                         completion_criteria='保留当前材料与未核事项。', refs=['dataset'], depends_on=[])])
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif slot == 'data':
            current = assignment(body)
            identities['parent'] = current['task_id']
            seen = current['peer_messages'].get(identities.get('request'), [])
            parent_messages.append(deepcopy(seen))
            if len(parent_messages) == 1:
                raw = dict(ask_role=deepcopy(original_ask))
            else:
                assert seen[0]['op'] == 'peer_failure'
                identities['failure'] = seen[0]['message_id']
                answers = [message for message in seen if message.get('reply') == helper_answer]
                if answers:
                    assert outcome != 'helper_unknown'
                    raw = sample_reply('data', 'dataset')
                    raw['limits'][0].update(text='已核同事真实回信，仍不能把目录声明当成实际覆盖观测。',
                                           refs=['peer:' + identities['request']])
                else:
                    reassigned = any(message['op'] == 'peer_reassignment' for message in seen)
                    raw = dict(task_progress=dict(
                        summary='已见负责人改派的新承办，尚待其真实回信。' if reassigned else '已接回原协助明确失败，尚待有据处置。',
                        evidence_refs=['dataset'], unresolved='同一原请求仍无有效答复。', next_action='wait',
                        approach='等待已登记新承办的实际答复，不重发旧票。' if reassigned else '等待这份原协助的实际新消息，不重发失败票。',
                        decision_use='收到有出处回信后核依据并交件，未返回时继续保留覆盖缺口。',
                        wait_for=dict(kind='peer', request_id=identities['request'])))
        elif slot == 'observer':
            current = assignment(body)
            identities.update(helper=current['task_id'], request=current['request_id'])
            raw = deepcopy(original_bad)
        elif slot == 'repair_observer':
            assert body['stage'] == 'assistance' and body['evidence']['request_id'] == identities['request']
            assert 'LOCAL_REJECTED_HELPER_OPINION' not in json.dumps(messages)
            raw = deepcopy(repaired_bad)
        elif slot == 'review_stalled':
            assert body['source']['stage'] == 'assistance' and body['peer_context']['request_id'] == identities['request']
            owner_decision = dict(action='replace_task', reason='保留原协助问题，改请复核职责核对目录声明与实际覆盖的证据边界。',
                new_task=dict(role='challenge', goal=body['peer_context']['question'],
                    completion_criteria='对原求助问题给有出处的边界意见，缺实证时明确未知。', refs=['dataset'], depends_on=[],
                    approach='逐项区分目录声明和实际覆盖证据；引用当前材料能证明的部分。',
                    decision_use=body['peer_context']['decision_use']), redirects=[])
            raw = deepcopy(owner_decision)
        elif slot == 'challenge':
            current = assignment(body)
            identities['successor'] = current['task_id']
            assert current['kind'] == 'assistance' and current['request_id'] == identities['request']
            assert current['parent_task_id'] == identities['parent']
            assert owner_decision['new_task']['approach'] in json.dumps(messages, ensure_ascii=False)
            helper_inputs.append(deepcopy(body))
            if outcome == 'helper_unknown':
                raise OSError('Fixed interruption after the new helper original send began')
            raw = deepcopy(helper_answer)
        else:
            assert slot == 'summary' and outcome != 'helper_unknown'
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    original_review = transport._Provider.review_stalled

    def owner_paid(provider, packet, ticket):
        raw = original_review(provider, packet, ticket)
        if provider.project == project and outcome == 'owner_paid_before_application' and not fault.is_set():
            fault.set()
            identities['fault_ticket'] = ticket
            raise worker.review.RoleReceiptPending('Fixed owner returned before replacement application')
        return raw

    monkeypatch.setattr(transport._Provider, 'review_stalled', owner_paid)
    original_role = transport._Provider.role

    def helper_paid(provider, role, packet):
        raw = original_role(provider, role, packet)
        if provider.project == project and role == 'challenge' and outcome == 'helper_paid_before_intake' and not fault.is_set():
            fault.set()
            identities['fault_ticket'] = transport.task_ticket(project, provider.version, packet)
            raise worker.review.RoleReceiptPending('Fixed new helper returned before its local work intake')
        return raw

    monkeypatch.setattr(transport._Provider, 'role', helper_paid)
    original_known_owner = transport._Provider.known_stalled_review
    original_known_role = transport._Provider.known_reply

    def owner_read(provider, packet, ticket):
        raw = original_known_owner(provider, packet, ticket)
        if provider.project == project and provider.route is None:
            readbacks.append(('review_stalled', ticket, raw is not None))
        return raw

    def role_read(provider, slot, ticket, packet):
        raw = original_known_role(provider, slot, ticket, packet)
        if provider.project == project and provider.route is None and slot == 'challenge':
            readbacks.append((slot, ticket, raw is not None))
        return raw

    monkeypatch.setattr(transport._Provider, 'known_stalled_review', owner_read)
    monkeypatch.setattr(transport._Provider, 'known_reply', role_read)
    original_mark = worker._mark

    def observe_park(work_root, row, state, *args, **kwargs):
        result = original_mark(work_root, row, state, *args, **kwargs)
        if row['project_id'] == project and state == 'needs_reconciliation':
            parked.set()
        return result

    monkeypatch.setattr(worker, '_mark', observe_park)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    url = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, url + suffix, **kwargs)

    async def run():
        # A single lifespan in a single process deliberately proves maintenance, not restart.
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            assert await asyncio.to_thread(parked.wait, 18), calls
            deadline = monotonic() + 22
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if outcome == 'helper_unknown' and job.state == 'needs_reconciliation' or outcome != 'helper_unknown' and job.state in ('completed', 'blocked'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                rows = dispatch._history(db, version)
                old = state['tasks'][identities['helper']]
                parent = state['tasks'][identities['parent']]
                independent, = [task for task in state['tasks'].values() if task['role'] == 'custodian']
                successor, = [task for task in state['tasks'].values() if task['kind'] == 'assistance' and task['task_id'] != old['task_id']]
                old_sent = next(row['event'] for row in rows if row['event']['op'] == 'dispatch' and row['event']['task_id'] == old['task_id'])
                new_sent = next(row['event'] for row in rows if row['event']['op'] == 'dispatch' and row['event']['task_id'] == successor['task_id'])
                old_ticket = transport.task_ticket(project, version, old_sent['request'])
                new_ticket = transport.task_ticket(project, version, new_sent['request'])
                family = rejection.replay(db, version, 'assistance', old_ticket)
                source = dict(stage='assistance', request_binding=old_ticket, terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
                record = stalled.replay(db, version, source)
                conversation = consultation.view(db, version, identities['request'])
                registrations = [row for row in rows if row['event']['op'] == 'assistance_replaced']
                reassignment_mirrors = [row for row in rows if row['event']['op'] == 'peer_reassignment']
                notebook = dispatch.ws.view(db, state['notebook'])
                journal = specialist_rounds.history(db, dispatch.ws._subject(state['notebook']))
                sources = [row for row in journal if row['event']['op'] == 'peer_source' and row['event']['request_id'] == identities['request']]
                assert dispatch.require_assistance_successor(db, version, successor['task_id'])['binding'] == record['application']['binding']
            assert family['status'] == 'no_progress' and len(family['claims']) == 1
            assert old['state'] == 'stopped' and old['replaced_by'] == successor['task_id'] and old['work_id'] is None
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            assert record['status'] == 'accepted' and record['effective_raw'] == owner_decision and record['repair_binding'] is None
            assert len(registrations) == len(reassignment_mirrors) == 1
            registration, = registrations
            assert record['application'] == dict(kind='assistance_replaced', binding=registration['binding'])
            assert conversation['task_id'] == old['task_id'] and conversation['active_task_id'] == successor['task_id']
            assert set(conversation['assignees']) == {old['task_id'], successor['task_id']}
            assert conversation['request'] == original_ask
            messages = conversation['messages']
            assert messages[0]['op'] == 'failure' and messages[0]['message_id'] == identities['failure']
            reassignment, = [message for message in messages if message['op'] == 'reassignment']
            assert reassignment['replacement_binding'] == registration['binding']
            assert reassignment_mirrors[0]['event']['message_id'] == reassignment['message_id']
            assert len(helper_inputs) == 1
            seen = [tuple(message['message_id'] for message in items) for items in parent_messages[1:]]
            assert len(set(seen)) == len(seen), 'The parent must receive actual new messages for every additional step'
            if outcome == 'helper_unknown':
                assert job.state == 'needs_reconciliation' and successor['state'] == 'dispatched' and successor.get('work_id') is None
                assert parent['state'] == 'waiting_input' and parent.get('work_id') is None
                assert not any(work['target'] in ('task/' + successor['task_id'], 'task/' + parent['task_id'])
                               for work in notebook['work'].values())
                assert not sources and not summaries and conversation['answer'] is None
                assert [message['op'] for message in messages] == ['failure', 'reassignment']
                assert len(parent_messages) in (2, 3)
            else:
                assert fault.is_set() and job.state == 'completed', (job.state, job.reason, calls)
                expected_read = 'review_stalled' if outcome == 'owner_paid_before_application' else 'challenge'
                assert (expected_read, identities['fault_ticket'], True) in readbacks
                assert successor['state'] == 'returned' and successor['work_id'] in notebook['work']
                assert parent['state'] == 'returned' and parent['work_id'] in notebook['work']
                assert len(sources) == 1 and sources[0]['event']['task_id'] == successor['task_id']
                assert conversation['answer']['task_id'] == successor['task_id'] and conversation['answer']['work_id'] == successor['work_id']
                assert conversation['answer']['reply'] == helper_answer
                assert [message['op'] for message in messages] == ['failure', 'reassignment', 'answer']
                assert 'peer:' + identities['request'] in notebook['work'][parent['work_id']]['refs']
                assert len(parent_messages) in (3, 4) and len(summaries) == 1
                helper_items = {item['task_id']: item for item in summaries[0]['peer_assistance']}
                assert helper_items[old['task_id']]['state'] == 'stopped' and helper_items[old['task_id']]['work_id'] is None
                assert helper_items[successor['task_id']]['work_id'] == successor['work_id']
            before = list(calls)
            for _ in range(2):
                public = (await request('GET')).json()
                shown = {task['task_id']: task for task in public['tasks']}
                assert shown[old['task_id']]['replaced_by'] == successor['task_id']
                assert shown[successor['task_id']]['predecessor_task_id'] == old['task_id']
                public_review, = public['stalled_reviews']
                assert public_review['successor_task_id'] == successor['task_id']
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.8)
            assert calls == before
            with env.ws.connection() as db:
                receipts = [dict(ticket=key, result=json.loads(result), slot=json.loads(grant)['purpose']) for key, result, grant in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            expected_calls = Counter(lead=1, data=len(parent_messages), custodian=1, observer=1, repair_observer=1, review_stalled=1, challenge=1)
            if outcome != 'helper_unknown':
                expected_calls['summary'] = 1
            assert Counter(calls) == expected_calls
            assert len(receipts) == len({item['ticket'] for item in receipts}) == sum(expected_calls.values())
            assert sum(item['result']['status'] == 'unknown' for item in receipts) == int(outcome == 'helper_unknown')
            owner_receipt, = [item for item in receipts if item['slot'] == 'precompute_team:review_stalled']
            old_receipt, = [item for item in receipts if item['ticket'] == old_ticket]
            helper_receipt, = [item for item in receipts if item['ticket'] == new_ticket]
            assert owner_receipt['ticket'] == record['ticket'] and owner_receipt['result']['status'] == 'returned'
            assert old_receipt['result']['understanding'] == original_bad
            assert helper_receipt['slot'] == 'precompute_team:challenge'
            assert helper_receipt['result']['status'] == ('unknown' if outcome == 'helper_unknown' else 'returned')
            if outcome != 'helper_unknown':
                assert helper_receipt['result']['understanding'] == helper_answer
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
