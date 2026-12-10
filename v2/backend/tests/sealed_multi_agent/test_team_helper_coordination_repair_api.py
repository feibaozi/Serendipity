"""A helper's own tool-produced coordination request is repaired by that helper."""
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
import pyarrow as pa
import pyarrow.parquet as pq

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import intraday_catalogue, intraday_selection, project_closure
from app.research_lab import team_coordination as coordination, team_dispatch as dispatch
from app.research_lab import team_rejection as rejection, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_helper_tool_coordination_repair_then_actual_lead_decision_and_parent_poll(env, tmp_path, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核查目录解释、覆盖限制及材料留存。', env.d['dataset_id'])
    monkeypatch.setattr(intraday_catalogue, 'SOURCE_ROOT', tmp_path)
    directory = tmp_path / 'cn_sw_index/index_info/full'
    directory.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=['801780.SI'], index_name=['合成银行'], index_type=['L1'])), directory / 'all.parquet')
    intraday_selection.select(root, project, [('industry_directory', 'all')])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='1' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    parent_entered, parent_release, failure_seen = Event(), Event(), Event()
    calls, parent_inputs, helper_inputs, originals, repairs, summaries = [], [], [], [], [], []
    identities = {}
    private_marker, invalid_ref = 'LOCAL_BAD_HELPER_COORD_REQUIREMENT', 'LOCAL_BAD_HELPER_COORD_REF'
    finding = '工具登记及留存说明均不能证明实际覆盖，覆盖仍未知。'

    def progress(text):
        return dict(task_progress=dict(summary=text, evidence_refs=['intraday_catalogue'], unresolved='仍需接回同事依据。',
            next_action='continue', approach='独立核查已审目录说明。', decision_use='决定口径限制如何交付。', wait_for=None))

    def coord(ref, text):
        return dict(coordination_request=dict(kind='dependency', requirement=text,
            impact='需要留存意见明确工具说明的解释边界。', related_task_ids=[identities['target']], refs=[ref]))

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'lead':
            raw = dict(initial_answer='并行核目录与留存边界。', minimum_delivery='依据与未决限制。',
                assignments=[dict(task_ref=role, role=role, goal=goal, completion_criteria='提交依据和限制。',
                    refs=['intraday_catalogue'], depends_on=[]) for role, goal in
                    [('data', '核查目录及覆盖解释'), ('custodian', '核查留存边界')]])
        elif slot == 'data':
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities['parent'] = current['task_id']
            parent_inputs.append(deepcopy(body))
            if len(parent_inputs) == 1:
                raw = dict(ask_role=dict(role='method', question='目录工具说明能否证明实际覆盖？',
                    decision_use='据此保留覆盖限制。', refs=['intraday_catalogue'],
                    continuation=progress('等待同事时独立核查目录字段。')['task_progress']))
            elif len(parent_inputs) == 2:
                parent_entered.set()
                assert parent_release.wait(25)
                raw = progress('独立字段核查结束，下一步接回同事消息。')
            else:
                assert len(parent_inputs) == 3 and repairs
                old, new = current['peer_messages'][identities['request']]
                assert old['op'] == 'peer_failure' and new['op'] == 'peer_repair_reply'
                assert new['repair_of_failure'] == old['message_id'] and new['reply']['finding'] == finding
                assert private_marker not in json.dumps(body) and invalid_ref not in json.dumps(body)
                raw = sample_reply('data', 'intraday_catalogue')
                raw['limits'][0].update(refs=[new['ref']], text=finding)
        elif slot == 'custodian':
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities['target'] = current['task_id']
            raw = sample_reply('custodian', 'intraday_catalogue')
        elif slot == 'method':
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert current['kind'] == 'assistance'
            identities['helper'], identities['request'] = current['task_id'], current['request_id']
            target, = [item for item in current['team_tasks'] if item['role'] == 'custodian']
            identities['target'] = target['task_id']
            helper_inputs.append(deepcopy(body))
            if len(helper_inputs) == 1:
                raw = dict(tool_request=dict(op='discover'))
            else:
                assert len(helper_inputs) == 2 and len(repairs) == 1 and calls.count('coordination') == 1
                assert current['pending_team_replies'][identities['target']]['work_id']
                ref, = repairs[0]['evidence']['source_scope']
                assert ref in body['materials']
                raw = dict(status='unknown', finding=finding, refs=[ref])
        elif slot == 'tool_method':
            assert parent_entered.wait(15)
            raw = coord(invalid_ref, private_marker)
            originals.append(deepcopy(raw))
        elif slot == 'repair_method':
            assert failure_seen.wait(15)
            repairs.append(deepcopy(body))
            wire = json.dumps(messages, ensure_ascii=False)
            assert private_marker not in wire and invalid_ref not in wire and str(root) not in wire
            evidence = body['evidence']
            assert evidence['kind'] == 'assistance' and evidence['task_id'] == identities['helper']
            assert evidence['action_kind'] == 'coordination_request' and body['stage'] == 'task_action'
            assert evidence['origin_producer']['slot'] == 'tool_method' and evidence['origin_producer']['tool_turn'] == 0
            assert evidence['source_scope'] == evidence['origin_producer']['source_scope']
            ref, = evidence['source_scope']
            raw = coord(ref, '需要负责人安排采用留存任务的具体依据。')
        elif slot == 'coordination':
            assert repairs and not parent_release.is_set()
            raw = dict(action='revise_dependencies', reason='解释边界需要留存依据。',
                dependencies=[dict(task_id=identities['helper'], depends_on=[identities['target']])],
                task_order=[], stopped_task_ids=[])
        else:
            assert slot == 'summary'
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base + suffix, **kwargs)

    def state(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            return dispatch.status(db, version)

    async def wait_for(check, label):
        deadline = monotonic() + 12
        while monotonic() < deadline:
            result = check()
            if result:
                return result
            await asyncio.sleep(.025)
        job, = worker.jobs(root, project)
        raise AssertionError((label, job.state, job.reason, calls))

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            try:
                assert await asyncio.to_thread(parent_entered.wait, 10)

                def failed():
                    current = state(version)
                    helper = current['tasks'].get(identities.get('helper'))
                    parent = current['tasks'][identities['parent']]
                    return current if helper and helper['state'] == 'failed' and identities.get('request') in parent['peer_replies'] else None

                current = await wait_for(failed, 'Tool coordination rejection must be preserved before repair')
                in_flight = current['tasks'][identities['parent']]['binding']
                failure_seen.set()
                current = await wait_for(lambda: (current if (current := state(version))['tasks'][identities['helper']]['state'] == 'returned' else None),
                                         'Helper repair, lead decision and helper final never complete')
                assert current['tasks'][identities['parent']]['binding'] == in_flight
                assert current['tasks'][identities['parent']]['state'] == 'dispatched' and len(parent_inputs) == 2
            finally:
                failure_seen.set()
                parent_release.set()
            job = await wait_for(lambda: next((job for job in worker.jobs(root, project) if job.state == 'completed'), None),
                                 'Parent must poll and submit using repaired helper evidence')
            assert Counter(calls) == Counter(lead=1, data=3, method=2, tool_method=1, repair_method=1, custodian=1, coordination=1, summary=1)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                current = dispatch.status(db, version)
                rows = dispatch._history(db, version)
                helper_sent = next(row['event'] for row in rows if row['event']['op'] == 'dispatch' and row['event']['task_id'] == identities['helper'])
                family = rejection.replay(db, version, 'task_action', transport.task_ticket(project, version, helper_sent['request']))
                case_id, = current['coordinations']
                case = coordination.replay(db, version, case_id)
                notebook = workspace.view(db, current['notebook'])
            assert family['status'] == 'accepted' and len(family['claims']) == 1
            assert case['status'] == 'applied' and case['request']['action_receipt']['repair_binding'] == family['claim']['binding']
            evidence, = summaries
            corrected, = evidence['action_repairs']
            assert corrected == dict(receipt=case['request']['action_receipt'], value=case['request']['request'], application=family['application'])
            helper, = evidence['peer_assistance']
            work = notebook['work'][helper['work_id']]
            assert work['source_scope'] == {} and work['raw'].get('producer') is None
            assert set(family['claim']['evidence']['source_scope']) <= work['packet']['materials'].keys()
            assert helper['messages'][-1]['action_receipt'] == corrected['receipt']
            decision, = [row for row in rows if row['event']['op'] == 'coordination_decision']
            successor, = [row for row in rows if row['event']['op'] == 'dispatch' and row['event']['task_id'] == identities['helper']
                          and row['event']['request']['binding'] != helper_sent['request']['binding']]
            assert rows.index(decision) < rows.index(successor)
            with env.ws.connection() as db:
                receipts = [(row[0], json.loads(row[1])) for row in db.execute('SELECT request_key,result FROM model_receipts ORDER BY rowid')]
            assert len(receipts) == len({ticket for ticket, _ in receipts}) == 11
            original, = [raw for ticket, raw in receipts if ticket == family['claim']['evidence']['origin_producer']['ticket']]
            assert original['status'] == 'returned' and original['understanding'] == originals[0]
            assert all(raw['status'] == 'returned' for _, raw in receipts)
            before = list(calls)
            for _ in range(2):
                assert (await request('GET')).json()['summary']
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.6)
            assert calls == before
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
