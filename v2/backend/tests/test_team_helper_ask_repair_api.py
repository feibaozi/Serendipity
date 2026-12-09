"""A tool-origin helper ask repair creates real child assistance and forwards its answer to the parent."""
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
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import intraday_catalogue, intraday_selection, team_workspace as workspace, project_closure, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('helper_role,continued', [('data', False), ('method', True)])
def test_tool_origin_helper_ask_repair_creates_child_and_parent_polls(env, tmp_path, monkeypatch, helper_role, continued):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：先核目录边界并向同事核查覆盖依据。', env.d['dataset_id'])
    monkeypatch.setattr(intraday_catalogue, 'SOURCE_ROOT', tmp_path)
    directory = tmp_path / 'cn_sw_index/index_info/full'
    directory.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=['801780.SI'], index_name=['合成银行'], index_type=['L1'])), directory / 'all.parquet')
    intraday_selection.select(root, project, [('industry_directory', 'all')])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='1' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    parent_entered, release_parent, repair_sent, failure_observed = Event(), Event(), Event(), Event()
    helper_step_entered, release_helper_step = Event(), Event()
    calls, data_inputs, bad_originals, repairs, identities = [], [], [], [], {}
    failure_errors, summary_inputs, helper_inputs = [], [], []
    invalid_ref = 'LOCAL_UNAPPROVED_HELPER_REF_2834'
    private_marker = 'LOCAL_REJECTED_HELPER_ANSWER_9457'
    finding = '目录声明不能证明实际覆盖，仍需保留覆盖未知。'

    def progress(summary):
        return dict(task_progress=dict(summary=summary, evidence_refs=['intraday_catalogue'], unresolved='仍需同事的覆盖意见。',
            next_action='continue', approach='先独立核查已审目录的字段说明。', decision_use='决定保留哪些口径限制。', wait_for=None))

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'lead':
            raw = dict(initial_answer='先核目录并请具体同事核查来源。', minimum_delivery='口径、覆盖依据与未决限制。',
                assignments=[dict(task_ref='scope', role='data', goal='核查目录口径及覆盖限制。',
                    completion_criteria='提交依据和缺口。', refs=['intraday_catalogue'], depends_on=[])])
        elif slot == 'tool_' + helper_role:
            assert parent_entered.wait(15), 'Parent independent step never became in-flight'
            raw = dict(ask_role=dict(role='custodian', question=private_marker, decision_use='决定工具说明的覆盖限制。',
                refs=[invalid_ref], continuation=None))
            bad_originals.append(deepcopy(raw))
        elif slot == 'repair_' + helper_role:
            assert failure_observed.wait(15), 'Original tool final failure was not visible before repair'
            repairs.append(deepcopy(body))
            visible = json.dumps(messages, ensure_ascii=False)
            assert identities['helper'] in visible and identities['request'] in visible
            assert private_marker not in visible and invalid_ref not in visible and str(root) not in visible
            evidence = body['evidence']
            assert evidence['origin_producer']['slot'] == 'tool_' + helper_role
            assert evidence['origin_producer']['tool_turn'] == 0
            assert evidence['source_scope'] == evidence['origin_producer']['source_scope']
            assert evidence['reply_packet']['kind'] == 'assistance'
            ref, = evidence['source_scope']
            assert ref in evidence['materials'] and ref in evidence['source_versions']
            assert body['stage'] == 'task_action' and evidence['action_kind'] == 'ask_role'
            continuation = progress('等待同事期间继续核工具登记说明。')['task_progress'] if continued else None
            raw = dict(ask_role=dict(role='custodian', question='请核工具登记说明与实际覆盖之间的边界。',
                decision_use='据此保留覆盖未知。', refs=[ref], continuation=continuation))
            repair_sent.set()
        elif slot in ('data', 'method'):
            current = assignment(body)
            if current['kind'] == 'assistance':
                assert slot == helper_role
                identities['helper'] = current['task_id']
                identities['request'] = current['request_id']
                helper_inputs.append(deepcopy(body))
                if len(helper_inputs) == 1:
                    raw = dict(tool_request=dict(op='lookup_industry_index', query='801780.SI') if helper_role == 'data'
                               else dict(op='discover'))
                elif continued and len(helper_inputs) == 2:
                    helper_step_entered.set()
                    assert release_helper_step.wait(25), 'Independent helper step was not released'
                    raw = progress('独立工具口径核查完成，下一步接回子协助。')
                else:
                    assert len(helper_inputs) == (3 if continued else 2) and repair_sent.is_set()
                    subreply = current['peer_replies'][identities['subrequest']]
                    assert subreply['reply']['finding'] == '工具登记不能替代实际覆盖证据。'
                    assert subreply['ref'] in body['materials']
                    raw = dict(status='unknown', finding=finding, refs=[subreply['ref']])
            else:
                assert slot == 'data'
                data_inputs.append(deepcopy(body))
                identities['parent'] = current['task_id']
                if len(data_inputs) == 1:
                    raw = dict(ask_role=dict(role=helper_role, question='目录声明能否证明实际覆盖？',
                        decision_use='据此决定覆盖限制如何表述。', refs=['intraday_catalogue'],
                        continuation=progress('已核目录定义，等待同事时继续独立核字段。')['task_progress']))
                elif len(data_inputs) == 2:
                    parent_entered.set()
                    assert release_parent.wait(25), 'Controlled parent step was not released'
                    raw = progress('独立字段核查完成，下一步接回协助消息。')
                else:
                    assert len(data_inputs) == 3 and repair_sent.is_set()
                    visible = json.dumps(body, ensure_ascii=False)
                    assert failure_errors[0] in visible and finding in visible
                    assert private_marker not in visible and invalid_ref not in visible
                    history = current['peer_messages'][identities['request']]
                    assert [message['op'] for message in history] == ['peer_failure', 'peer_repair_reply']
                    assert history[1]['repair_of_failure'] == history[0]['message_id']
                    ref = 'peer:' + identities['request']
                    assert ref in body['materials']
                    raw = sample_reply('data', 'intraday_catalogue')
                    raw['limits'][0].update(refs=[ref], text=finding)
        elif slot == 'custodian':
            current = assignment(body)
            assert current['kind'] == 'assistance'
            identities['subhelper'] = current['task_id']
            identities['subrequest'] = current['request_id']
            refs = [ref for ref in body['materials'] if ref.startswith('tool:')]
            assert len(refs) == 1
            raw = dict(status='unknown', finding='工具登记不能替代实际覆盖证据。', refs=refs)
        else:
            assert slot == 'summary'
            summary_inputs.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, path, **kwargs)

    def current(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            return dispatch.status(db, version)

    async def wait_for(check, label, timeout=12):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            result = check()
            if result:
                return result
            await asyncio.sleep(.025)
        job, = worker.jobs(root, project)
        raise AssertionError((label, job.state, job.reason, tuple(calls), dict(identities)))

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET', base)).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            response = await request('POST', base + '/jobs', json=submit)
            assert response.status_code == 202, response.text
            try:
                assert await asyncio.to_thread(parent_entered.wait, 10), calls

                def failed_helper():
                    state = current(version)
                    helper = state['tasks'].get(identities.get('helper'))
                    parent = state['tasks'][identities['parent']]
                    failure = parent['peer_replies'].get(identities.get('request'))
                    return (state, failure) if helper and helper['state'] == 'failed' and failure else None

                state, failure = await wait_for(failed_helper, 'Paid helper rejection not published to parent')
                assert failure['op'] == 'peer_failure' and failure['ref'] is None
                failure_errors.append(failure['error'])
                failure_observed.set()
                in_flight = state['tasks'][identities['parent']]['binding']
                assert state['tasks'][identities['parent']]['state'] == 'dispatched'
                with env.ws.connection() as db:
                    original, = db.execute('SELECT r.result FROM model_receipts r JOIN model_grants g USING(grant_id) '
                        "WHERE json_extract(g.document,'$.purpose')=?", ("precompute_team:tool_" + helper_role,)).fetchone()
                original = json.loads(original)
                assert original['status'] == 'returned' and original['understanding'] == bad_originals[0]

                def repaired_helper():
                    state = current(version)
                    return state if state['tasks'][identities['helper']]['state'] == 'returned' else None

                if continued:
                    def independent_and_child_done():
                        state = current(version)
                        child = state['tasks'].get(identities.get('subhelper'))
                        return child and child['state'] == 'returned' and helper_step_entered.is_set()
                    await wait_for(independent_and_child_done, 'Helper continuation or child assistance never proceeds')
                    release_helper_step.set()
                # The same helper receives the tool producer rejection through its real new repair ticket.
                state = await wait_for(repaired_helper, 'Original helper never receives its paid rejection for repair')
                assert repair_sent.is_set() and len(repairs) == 1
                assert state['tasks'][identities['parent']]['binding'] == in_flight
                assert state['tasks'][identities['parent']]['state'] == 'dispatched'
                assert len(data_inputs) == 2, 'Repair must not withdraw or resend the parent in-flight ticket'
            finally:
                release_helper_step.set()
                release_parent.set()

            def completed():
                job, = worker.jobs(root, project)
                return job if job.state == 'completed' else None

            job = await wait_for(completed, 'Parent never polls the repaired peer message')
            expected = Counter(lead=1, data=3, summary=1)
            expected[helper_role] += 3 if continued else 2
            expected['custodian'] = 1
            expected['tool_' + helper_role] = expected['repair_' + helper_role] = 1
            assert Counter(calls) == expected
            evidence, = summary_inputs
            assert len(evidence['items']) == 1 and evidence['items'][0]['task_id'] == identities['parent']
            assert len(evidence['peer_assistance']) == 2
            helper = next(item for item in evidence['peer_assistance'] if item['task_id'] == identities['helper'])
            child = next(item for item in evidence['peer_assistance'] if item['task_id'] == identities['subhelper'])
            assert child['state'] == 'returned' and child['work_id'] and child['parent_task_id'] == identities['helper']
            assert helper['task_id'] == identities['helper'] and helper['state'] == 'returned' and helper['work_id']
            panel = (await request('GET', base)).json()
            parent_panel = next(item for item in panel['tasks'] if item['task_id'] == identities['parent'])
            helper_panel = next(item for item in panel['tasks'] if item['task_id'] == identities['helper'])
            old_message, new_message = parent_panel['peer_messages']
            assert old_message['kind'] == 'peer_failure' and old_message['message_id'] == failure['message_id']
            assert new_message['kind'] == 'peer_repair_reply'
            assert new_message['request_id'] == old_message['request_id'] == identities['request']
            assert new_message['message_id'] != old_message['message_id']
            assert new_message['repair_of_failure'] == old_message['message_id']
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                helper_sent = next(row['event'] for row in dispatch._history(db, version)
                    if row['event']['op'] == 'dispatch' and row['event']['task_id'] == identities['helper'])
                family = rejection.replay(db, version, 'task_action', transport.task_ticket(project, version, helper_sent['request']))
            assert family['status'] == 'accepted' and family['application']
            assert len(family['claims']) == 1
            origin = family['claim']['evidence']['origin_producer']
            assert origin['slot'] == 'tool_' + helper_role and origin['tool_turn'] == 0
            assert family['rejections'][0]['producer'] == {key: origin[key] for key in ('slot', 'ticket', 'wire_hash')}
            assert family['request_binding'] != origin['ticket']
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                final_state = dispatch.status(db, version)
                notebook = workspace.view(db, final_state['notebook'])
                work = notebook['work'][final_state['tasks'][identities['helper']]['work_id']]
            assert work['raw'].get('producer') is None and work['source_scope'] == {}
            assert work['raw']['request_binding'] != family['claim']['binding']
            assert helper['producer'] is None
            assert set(origin['source_scope']) <= work['packet']['materials'].keys()
            assert set(origin['source_scope']) <= helper['material_scope']['materials'].keys()
            applied, = evidence['action_repairs']
            assert applied['receipt']['task_id'] == identities['helper']
            assert applied['receipt']['producer']['slot'] == 'repair_' + helper_role
            assert applied['application'] == family['application']
            final_message = helper['messages'][-1]
            assert final_message['repair_stage'] == 'task_action'
            assert final_message['action_receipt'] == applied['receipt']
            assert final_message['binding'] == work['raw']['request_binding']
            assert applied['receipt']['action_kind'] == 'ask_role'
            assert applied['value'] == family['result']['raw']['ask_role']
            assert applied['application']['application']['request_id'] == identities['subrequest']
            assert applied['application']['application']['assistance_task_id'] == identities['subhelper']
            if continued:
                checkpoint, = helper_panel['progress_repairs']
                assert checkpoint['action_kind'] == 'ask_role'
                assert checkpoint['repair_binding'] == family['claim']['binding']
                assert checkpoint['progress_binding'] == family['application']['application']['progress_binding']
            else:
                assert helper_panel['progress_repairs'] == []
                assert family['application']['application']['checkpoint_binding'] is None
            before = list(calls)
            for _ in range(3):
                assert (await request('GET', base)).json()['summary']
                assert (await request('POST', base + '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.7)
            assert calls == before
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute('SELECT request_key,result FROM model_receipts')]
        assert len(receipts) == len({key for key, _ in receipts}) == (11 if continued else 10)
        assert all(result['status'] == 'returned' for _, result in receipts)
        assert not project_closure.status(root, project)['closed']
        assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
