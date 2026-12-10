"""Same-process original-ticket recovery for an assistance owner's stop decision."""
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
from app.research_lab import project_closure, team_consultation as consultation
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection, team_stalled_review as stalled
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome', ['paid_before_intake', 'unknown'])
def test_assistance_owner_original_ticket_recovers_or_remains_unknown_without_republication(env, monkeypatch, outcome):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核目录口径、覆盖限制及必要协助，保留独立成果。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, parent_inputs, decisions, summaries, readbacks, identities = [], [], [], [], [], {}
    fault, parked = Event(), Event()
    original_bad = dict(status='supported', finding='LOCAL_REJECTED_HELPER_OPINION', refs=['LOCAL_UNAPPROVED_HELPER_REF'])
    repaired_bad = dict(status='supported', finding='只改说明仍未核对引用合同。', refs=['ANOTHER_UNAPPROVED_HELPER_REF'])

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='先核目录边界，具体覆盖问题可向同事求助，独立留存。',
                minimum_delivery='目录口径、覆盖依据与未决限制。', assignments=[
                    dict(task_ref='scope', role='data', goal='核资料口径及覆盖依据。',
                         completion_criteria='保留依据、限制和未决项。', refs=['dataset'], depends_on=[]),
                    dict(task_ref='archive', role='custodian', goal='独立核对材料留存。',
                         completion_criteria='保留当前材料与未核事项。', refs=['dataset'], depends_on=[])])
        elif slot == 'data':
            current = assignment(body)
            parent_inputs.append(deepcopy(body))
            identities['parent'] = current['task_id']
            if len(parent_inputs) == 1:
                raw = dict(ask_role=dict(role='observer', question='目录声明能否证明本题的实际覆盖？',
                    decision_use='决定哪些覆盖限制必须保留及下一步能做什么。', refs=['dataset'], continuation=None))
            elif len(parent_inputs) == 2:
                messages_seen, = current['peer_messages'].values()
                failure, = messages_seen
                assert failure['op'] == 'peer_failure' and failure['ref'] is None
                identities['seen_failure'] = failure['message_id']
                raw = dict(task_progress=dict(summary='已接回同事明确失败，保留原资料范围与独立成果。',
                    evidence_refs=['dataset'], unresolved='仍需这条原协助请求的有效答复或负责人的有据处置。',
                    next_action='wait', approach='不重发原失败请求，等待同一协助上下文的可核新消息。',
                    decision_use='若协助停止就保留缺口并交件；若有有效回信则核其依据后继续。',
                    wait_for=dict(kind='peer', request_id=identities['request'])))
            else:
                assert outcome == 'paid_before_intake' and len(parent_inputs) == 3
                old, message = current['peer_messages'][identities['request']]
                assert old['message_id'] == identities['seen_failure']
                assert message['op'] == 'peer_disposition' and message['message_id'] != old['message_id']
                assert message['decision'] == decisions[0] and message['reply'] is None and message['ref'] is None
                assert 'source_scope' not in message
                identities['disposition'] = message['message_id']
                raw = sample_reply('data', 'dataset')
                raw['limits'][0]['text'] = '负责人已处置协助停滞，仍无实际覆盖观测，本任务保留缺口。'
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif slot == 'observer':
            current = assignment(body)
            identities.update(helper=current['task_id'], request=current['request_id'])
            raw = deepcopy(original_bad)
        elif slot == 'repair_observer':
            assert body['stage'] == 'assistance' and body['evidence']['request_id'] == identities['request']
            assert 'LOCAL_REJECTED_HELPER_OPINION' not in json.dumps(messages)
            assert 'LOCAL_UNAPPROVED_HELPER_REF' not in json.dumps(messages)
            raw = deepcopy(repaired_bad)
        elif slot == 'review_stalled':
            assert body['source']['stage'] == 'assistance'
            assert body['peer_context']['helper_task_id'] == identities['helper']
            assert body['peer_context']['request_id'] == identities['request']
            assert body['peer_context']['parent_task_id'] == identities['parent']
            if outcome == 'unknown':
                raise OSError('Fixed interruption after the original assistance review send began')
            helper, = [item for item in body['tasks'] if item['task_id'] == identities['helper']]
            assert helper['state'] == 'failed' and helper['kind'] == 'assistance'
            raw = dict(action='stop_affected', reason='原协助答复与本人补正未纠正来源合同，停止该helper，保留父任务与已有独立成果。',
                       affected_task_ids=[helper['task_id']])
            decisions.append(deepcopy(raw))
        else:
            assert slot == 'summary' and outcome == 'paid_before_intake'
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    original_review = transport._Provider.review_stalled

    def stop_after_paid(provider, packet, ticket):
        value = original_review(provider, packet, ticket)
        if provider.project == project and outcome == 'paid_before_intake' and not fault.is_set():
            fault.set()
            raise worker.review.RoleReceiptPending('Fixed stop after paid helper-owner decision before intake')
        return value

    monkeypatch.setattr(transport._Provider, 'review_stalled', stop_after_paid)
    original_known = transport._Provider.known_stalled_review

    def known_only(provider, packet, ticket):
        value = original_known(provider, packet, ticket)
        if provider.project == project and provider.route is None:
            readbacks.append((ticket, value is not None))
        return value

    monkeypatch.setattr(transport._Provider, 'known_stalled_review', known_only)
    original_mark = worker._mark

    def record_park(work_root, row, state, *args, **kwargs):
        result = original_mark(work_root, row, state, *args, **kwargs)
        if row['project_id'] == project and state == 'needs_reconciliation':
            parked.set()
        return result

    monkeypatch.setattr(worker, '_mark', record_park)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    url = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, url + suffix, **kwargs)

    async def run():
        # One lifespan and one Python process: this proves maintenance recovery, not a restart.
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            assert await asyncio.to_thread(parked.wait, 15), calls
            deadline = monotonic() + 20
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if outcome == 'unknown' and job.state == 'needs_reconciliation' or outcome == 'paid_before_intake' and job.state in ('completed', 'blocked'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                parent, helper = state['tasks'][identities['parent']], state['tasks'][identities['helper']]
                independent, = [item for item in state['tasks'].values() if item['role'] == 'custodian']
                rows = dispatch._history(db, version)
                sent = next(row['event'] for row in rows if row['event']['op'] == 'dispatch' and row['event']['task_id'] == helper['task_id'])
                family_key = transport.task_ticket(project, version, sent['request'])
                family = rejection.replay(db, version, 'assistance', family_key)
                source = dict(stage='assistance', request_binding=family_key, terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
                record = stalled.replay(db, version, source)
                peer = consultation.view(db, version, identities['request'])
                stops = [row for row in rows if row['event']['op'] == 'assistance_stopped']
                mirrors = [row for row in rows if row['event']['op'] == 'peer_disposition']
                messages = [message for message in peer['messages'] if message['op'] == 'disposition']
                notebook = dispatch.ws.view(db, state['notebook'])
            assert family['status'] == 'no_progress' and len(family['claims']) == 1
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            assert parent['wait_basis'] == dict(request_id=identities['request'], reply_binding=identities['seen_failure'])
            failure = peer['messages'][0]
            assert failure['op'] == 'failure' and failure['message_id'] == identities['seen_failure'] and peer['answer'] is None
            assert record['claim']['peer_context']['failure_message_id'] == failure['message_id']
            assert calls.count('lead') == calls.count('custodian') == calls.count('observer') == calls.count('repair_observer') == calls.count('review_stalled') == 1
            assert record is not None and record['source'] == source and record['repair_binding'] is None
            if outcome == 'unknown':
                assert job.state == 'needs_reconciliation' and record['status'] == 'claimed' and record['application'] is None
                assert helper['state'] == 'failed' and helper['work_id'] is None
                assert parent['state'] == 'waiting_input' and len(parent_inputs) == 2
                assert not stops and not mirrors and not messages and not summaries and not decisions
                assert len(peer['messages']) == 1
            else:
                assert fault.is_set() and job.state == 'completed', (job.state, job.reason, calls)
                assert (record['ticket'], True) in readbacks and record['status'] == 'accepted' and record['raw'] == decisions[0]
                assert len(stops) == len(mirrors) == len(messages) == 1
                stop, mirror, message = stops[0], mirrors[0], messages[0]
                assert record['application'] == dict(kind='assistance_stop', binding=stop['binding'])
                assert stop['event']['source'] == source and stop['event']['decision'] == decisions[0]
                assert message['source'] == source and message['claim_binding'] == record['claim']['binding']
                assert message['stop_binding'] == stop['binding'] and message['failure_message_id'] == failure['message_id']
                assert mirror['event']['message_id'] == message['message_id'] == identities['disposition']
                assert parent['state'] == 'returned' and parent['work_id'] in notebook['work'] and len(parent_inputs) == 3
                assert helper['state'] == 'stopped' and helper['work_id'] is None
                assert len(summaries) == 1
                submitted = next(item for item in summaries[0]['items'] if item['task_id'] == parent['task_id'])
                assert submitted['work_id'] == parent['work_id']
                assert submitted['peer_messages_at_submission'][identities['request']][-1]['message_id'] == message['message_id']
            before = list(calls)
            for _ in range(2):
                public = (await request('GET')).json()
                public_record, = public['stalled_reviews']
                assert public_record['source'] == source and public_record['status'] == record['status']
                shown = {task['task_id']: task for task in public['tasks']}
                assert shown[helper['task_id']]['status'] == helper['state']
                assert len(shown[parent['task_id']]['peer_messages']) == (1 if outcome == 'unknown' else 2)
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.8)
            assert calls == before
            with env.ws.connection() as db:
                receipts = [dict(ticket=key, result=json.loads(result), slot=json.loads(grant)['purpose']) for key, result, grant in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert len(receipts) == len({item['ticket'] for item in receipts}) == (7 if outcome == 'unknown' else 9)
            owner, = [item for item in receipts if item['slot'] == 'precompute_team:review_stalled']
            assert owner['ticket'] == record['ticket'] and owner['result']['status'] == ('unknown' if outcome == 'unknown' else 'returned')
            assert sum(item['result']['status'] == 'unknown' for item in receipts) == int(outcome == 'unknown')
            original, = [item for item in receipts if item['ticket'] == family_key]
            repair, = [item for item in receipts if item['ticket'] == family['claim_ticket']]
            assert original['result']['understanding'] == original_bad and repair['result']['understanding'] == repaired_bad
            assert Counter(calls) == Counter(lead=1, data=2 if outcome == 'unknown' else 3, custodian=1,
                observer=1, repair_observer=1, review_stalled=1, **({} if outcome == 'unknown' else dict(summary=1)))
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
