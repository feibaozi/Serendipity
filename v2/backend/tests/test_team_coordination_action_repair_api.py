"""Rejected coordination actions return to their own author before lead coordination."""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_coordination as coordination, team_dispatch as dispatch
from app.research_lab import team_rejection as rejection, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome', ['normal', 'paid_before_intake', 'unknown'])
def test_rejected_coordination_action_repairs_author_before_lead_decides(env, monkeypatch, outcome):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：分别核查目录解释、覆盖依据与材料留存。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='6' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, inputs, originals, repairs, summaries, coordinator_inputs = [], [], [], [], [], []
    identities = {}
    faults, known_reads = [], []
    bad_ref, marker = 'LOCAL_BAD_COORDINATION_REF_1462', 'LOCAL_REJECTED_REQUIREMENT_5928'
    target_finding = '目录说明存在，但没有足以证明实际覆盖的统计。'

    def action(ref, requirement):
        return dict(coordination_request=dict(kind='dependency', requirement=requirement,
            impact='目录解释需结合覆盖意见，材料留存可独立交付。',
            related_task_ids=[identities['observer']], refs=[ref]))

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'lead':
            raw = dict(initial_answer='并行核查目录、覆盖及留存。', minimum_delivery='交付依据及各自未决项。',
                assignments=[dict(task_ref=role, role=role, goal=goal, completion_criteria='提交依据与限制。',
                    refs=['dataset'], depends_on=[]) for role, goal in
                    [('data', '解释目录口径'), ('observer', '核查覆盖依据'), ('custodian', '核查材料留存')]])
        elif slot in ('data', 'observer', 'custodian'):
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities.setdefault(slot, current['task_id'])
            assert identities[slot] == current['task_id']
            if slot == 'data':
                inputs.append(deepcopy(body))
                if len(inputs) == 1:
                    target, = [task for task in current['team_tasks'] if task['role'] == 'observer']
                    identities['observer'] = target['task_id']
                    raw = action(bad_ref, marker)
                    originals.append(deepcopy(raw))
                else:
                    assert len(inputs) == 2 and len(repairs) == len(coordinator_inputs) == 1
                    target = current['pending_team_replies'][identities['observer']]
                    assert target['work_id'] and target['reply']['observed'] == target_finding
                    assert bad_ref not in json.dumps(body) and marker not in json.dumps(body)
                    raw = sample_reply('data', 'dataset')
            else:
                raw = sample_reply(slot, 'dataset')
                if slot == 'observer':
                    raw['observed'] = target_finding
        elif slot == 'repair_data':
            repairs.append(deepcopy(body))
            wire = json.dumps(messages, ensure_ascii=False)
            assert bad_ref not in wire and marker not in wire and str(root) not in wire
            assert body['stage'] == 'task_action'
            assert body['evidence']['action_kind'] == 'coordination_request'
            assert any('refs' in issue['path'] for issue in body['safe_errors']['issues'])
            if outcome == 'unknown':
                raise OSError('Controlled unknown transport for the original coordination-action repair ticket')
            raw = action('dataset', '目录解释需要覆盖任务已经提交的依据。')
        elif slot == 'coordination':
            coordinator_inputs.append(deepcopy(body))
            assert len(repairs) == 1
            assert bad_ref not in json.dumps(body) and marker not in json.dumps(body)
            raw = dict(action='revise_dependencies', reason='目录解释应采用覆盖任务的具体依据。',
                dependencies=[dict(task_id=identities['data'], depends_on=[identities['observer']])],
                task_order=[], stopped_task_ids=[])
        else:
            assert slot == 'summary'
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    original_repair, original_known = transport._Provider.repair_role, transport._Provider.known_role_repair

    def interrupt_intake(provider, role, packet, ticket):
        result = original_repair(provider, role, packet, ticket)
        if provider.project == project and outcome == 'paid_before_intake' and not faults:
            faults.append(ticket)
            raise worker.review.RoleReceiptPending('Controlled fault after paid coordination-action repair before intake')
        return result

    def observe_known(provider, role, packet, ticket):
        result = original_known(provider, role, packet, ticket)
        if provider.project == project and provider.route is None:
            known_reads.append((ticket, result is not None))
        return result

    monkeypatch.setattr(transport._Provider, 'repair_role', interrupt_intake)
    monkeypatch.setattr(transport._Provider, 'known_role_repair', observe_known)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        # Each HTTP client leaves; the normal application lifespan owns continuation.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base + suffix, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            deadline = monotonic() + 12
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in (('completed', 'blocked') if outcome == 'paid_before_intake' else ('completed', 'waiting', 'blocked', 'needs_reconciliation')):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                notebook = workspace.view(db, state['notebook'])
                history = dispatch._history(db, version)
                sent = next(row['event'] for row in history if row['event']['op'] == 'dispatch'
                            and row['event']['task_id'] == identities['data'])
                origin_ticket = transport.task_ticket(project, version, sent['request'])
                family = rejection.replay(db, version, 'task_action', origin_ticket)
                cases = [coordination.replay(db, version, case_id) for case_id in state['coordinations']]
            with env.ws.connection() as db:
                receipts = [(row[0], json.loads(row[1]), json.loads(row[2])['purpose']) for row in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            original, = [item for item in receipts if item[0] == origin_ticket]
            assert original[1]['status'] == 'returned' and original[1]['understanding'] == originals[0]
            rejected, = [row['event'] for row in history if row['event'].get('rejected_reply') == originals[0]]
            assert rejected['binding'] == sent['request']['binding'] and rejected['work_id'] is None
            assert rejected['error'] == '协调请求未通过任务或材料范围核对。'
            independent = {role: state['tasks'][identities[role]] for role in ('observer', 'custodian')}
            assert all(task['state'] == 'returned' and task['work_id'] in notebook['work'] for task in independent.values())
            assert calls.count('observer') == calls.count('custodian') == 1
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            # This is the missing author-return boundary, not a manually added feedback event.
            assert len(repairs) == 1, dict(job=job.state, reason=job.reason,
                owner=state['tasks'][identities['data']]['state'], calls=calls,
                original_ticket=origin_ticket, rejected=rejected, family=family,
                independent_work={role: task['work_id'] for role, task in independent.items()})
            assert family is not None and len(family['claims']) == 1
            repair, = [item for item in receipts if item[2] == 'precompute_team:repair_data']
            assert repair[0] == family['claim_ticket']
            if outcome == 'unknown':
                assert family['status'] == 'claimed' and family['application'] is None
                assert job.state == 'needs_reconciliation' and repair[1]['status'] == 'unknown'
                assert not cases and state['tasks'][identities['data']]['state'] == 'failed'
                assert Counter(calls) == Counter(lead=1, data=1, observer=1, custodian=1, repair_data=1)
                before = list(calls)
                for _ in range(2):
                    assert (await request('GET')).status_code == 200
                    assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
                await asyncio.sleep(.8)
                assert calls == before and len({ticket for ticket, _, _ in receipts}) == 5
                return
            owner = state['tasks'][identities['data']]
            assert owner['state'] == 'returned' and owner['work_id'] and job.state == 'completed'
            assert family['status'] == 'accepted' and len(cases) == 1 and cases[0]['status'] == 'applied'
            assert Counter(calls) == Counter(lead=1, data=2, observer=1, custodian=1, repair_data=1, coordination=1, summary=1)
            assert len(receipts) == len({ticket for ticket, _, _ in receipts}) == 8
            assert all(raw['status'] == 'returned' for _, raw, _ in receipts)
            summary, = summaries
            record, = cases
            receipt = record['request']['action_receipt']
            assert receipt['action_kind'] == 'coordination_request' and receipt['repair_binding'] == family['claim']['binding']
            assert receipt['origin_request_binding'] == sent['request']['binding']
            assert family['application']['application'] == dict(kind='coordination_request',
                binding=record['request_binding'], case_id=record['case_id'])
            corrected, = summary['action_repairs']
            assert corrected == dict(receipt=receipt, value=record['request']['request'], application=family['application'])
            assert 'progress' not in corrected
            decisions = [row for row in history if row['event']['op'] == 'coordination_decision']
            assert len(decisions) == 1
            successor, = [row for row in history if row['event']['op'] == 'dispatch'
                          and row['event']['task_id'] == owner['task_id']
                          and row['event']['request']['binding'] != sent['request']['binding']]
            assert history.index(decisions[0]) < history.index(successor)
            if outcome == 'paid_before_intake':
                assert faults == [family['claim_ticket']] and (family['claim_ticket'], True) in known_reads
            assert {item['task_id']: item['work_id'] for item in summary['items']}[owner['task_id']] == owner['work_id']
            before = list(calls)
            for _ in range(2):
                assert (await request('GET')).json()['summary']
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.6)
            assert calls == before

    asyncio.run(run())
