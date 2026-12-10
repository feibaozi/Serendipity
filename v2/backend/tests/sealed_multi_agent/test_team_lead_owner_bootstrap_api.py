"""Normal first-stage collaboration; fixed replies are not autonomous research."""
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

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_dispatch as dispatch, team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_normal_first_owner_progress_and_helper_precede_real_primary_publication(env, monkeypatch):
    root = env.ws.root
    question = '银行与科技同窗比较：先核目录解释和任务分解，保留计算前的证据缺项。'
    project = env.f.create(question, env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='f' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    progress_seen, release_ask, final_seen, release_final = Event(), Event(), Event(), Event()
    calls, inputs, summaries, identities = [], [], [], {}
    progress = dict(summary='先记录本题未决口径，再请同事检查已有材料的解释边界。', evidence_refs=['dataset'],
        unresolved='题意及目录不能直接证明实际同窗覆盖，需要独立核其解释边界。', next_action='continue',
        approach='先询问观察职责，依据答复再点名主任务。', decision_use='决定具体主任务目标和完成判据。', wait_for=None)
    ask = dict(role='observer', question='题意与已审目录能否证明实际同窗覆盖？应保留哪些解释限制？',
        decision_use='据此写本轮主任务的目标与完成判据。', refs=['dataset'], continuation=None)
    peer_answer = dict(status='supported', finding='题意及目录仅提供设计线索，不能证明实际覆盖；主任务应保留该缺项。', refs=['dataset'])
    decision = {}

    def object_at(schema, value):
        while '$ref' in value:
            value = schema['$defs'][value['$ref'].split('/')[-1]]
        return value

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'owner_work':
            assert body['stage_origin']['stage'] == 'lead' and 'case_id' not in body['stage_origin']
            assert body['minimum_delivery'] is None and body['terminal_context'] is None
            assert body['repair_context'] is None and body['work_resume_context'] is None
            schema = json.loads(messages[0]['content'].rsplit('\nJSON Schema: ', 1)[1])
            branches = [object_at(schema, item) for item in schema.get('oneOf', schema.get('anyOf', []))]
            assert {key for item in branches for key in item['properties']} == {'task_progress', 'ask_role', 'business_decision'}
            business, = [item for item in branches if 'business_decision' in item['properties']]
            business = object_at(schema, business['properties']['business_decision'])
            assert set(business['properties']) == {'initial_answer', 'minimum_delivery', 'assignments'}
            inputs.append(deepcopy(body))
            if len(inputs) == 1:
                identities.update(owner=body['owner_work_id'], origin=deepcopy(body['stage_origin']), activation=deepcopy(body['activation']))
                assert body['prior_progress'] == [] and body['prior_requests'] == [] and body['peer_messages'] == []
                raw = dict(task_progress=deepcopy(progress))
            elif len(inputs) == 2:
                assert body['owner_work_id'] == identities['owner'] and body['prior_progress'] == [progress]
                assert body['peer_messages'] == [] and body['prior_requests'] == []
                progress_seen.set()
                assert release_ask.wait(60), 'Progress-only preparing observation did not release the actual AskRole reply'
                identities['ask_step'] = body['binding']
                raw = dict(ask_role=deepcopy(ask))
            else:
                assert len(inputs) == 3 and body['owner_work_id'] == identities['owner']
                assert body['stage_origin'] == identities['origin'] and body['activation'] == identities['activation']
                assert body['prior_progress'] == [progress]
                assert body['prior_requests'] == [dict(step_binding=identities['ask_step'], ask_role=ask)]
                message, = body['peer_messages']
                assert message['owner_step_binding'] == identities['ask_step'] and message['message']['reply'] == peer_answer
                identities.update(request=message['request_id'], peer='peer:' + message['request_id'])
                assert json.loads(body['materials'][identities['peer']]) == peer_answer
                job_schema = object_at(schema, business['properties']['assignments']['items'])
                assert set(job_schema['properties']['refs']['items']['enum']) >= set(body['materials'])
                decision.update(initial_answer='先核已审目录与解释边界，实际覆盖尚未验证。',
                    minimum_delivery='身份口径、材料依据及计算前未决项。', assignments=[dict(task_ref='identity', role='data',
                    goal='结合目录与真实复查意见核身份口径及证据限制。', completion_criteria='指出有据部分与尚缺的实际观测。',
                    refs=sorted(body['materials']), depends_on=[])])
                final_seen.set()
                assert release_final.wait(60), 'Helper-only preparing observation did not release the actual final decision'
                raw = dict(business_decision=deepcopy(decision))
        elif slot == 'observer':
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert current['kind'] == 'assistance' and current['parent_task_id'] is None
            assert current['parent_origin'] == dict(kind='owner_stage', owner_work_id=identities['owner'],
                step_binding=identities['ask_step'], stage_origin=identities['origin'])
            identities['helper'] = current['task_id']
            raw = deepcopy(peer_answer)
        elif slot == 'data':
            assert calls.count(slot) == 1
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert current['kind'] == 'primary' and current['goal'] == decision['assignments'][0]['goal']
            identities['primary'] = current['task_id']
            assert set(body['materials']) >= set(inputs[-1]['materials'])
            assert peer_answer['finding'] in json.dumps(body, ensure_ascii=False)
            raw = sample_reply('data', 'dataset')
        elif slot == 'summary':
            evidence = body['evidence']
            summaries.append(deepcopy(evidence))
            assert len(evidence['items']) == 1 and len(evidence['peer_assistance']) == 1
            assert evidence['primary_publication']['event']['owner_work_id'] == identities['owner']
            assert evidence['lead_owner_receipt']['producer']['slot'] == 'owner_work'
            assert evidence['lead_owner_receipt']['application']['binding'] == evidence['primary_publication']['binding']
            assert evidence['lead_owner_receipt']['value'] == decision
            assert evidence['lead_input_scope'] == {key: inputs[-1][key] for key in ('materials', 'source_versions', 'input_origins')}
            raw = answer(evidence, 'wait_material')
        else:
            raise AssertionError('No legacy lead/repair/cycle or artificial rejection belongs to this normal first stage: ' + slot)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base + suffix, **kwargs)

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            state = dispatch.status(db, version)
            return state, dispatch.ws.view(db, state['notebook']), owner.records(db, version), dispatch._history(db, version)

    async def run():
        async with app.router.lifespan_context(app):
            empty = (await request('GET')).json()
            version = empty['review_version']
            assert empty['phase'] == 'not_started' and empty['initial_answer'] is None and empty['minimum_delivery'] is None
            assert empty['primary_publication_binding'] is None
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            try:
                assert await asyncio.to_thread(progress_seen.wait, 20), Counter(calls)
                public = (await request('GET')).json()
                state, notebook, records, rows = snapshot(version)
                assert public['phase'] == state['phase'] == 'preparing'
                assert public['initial_answer'] is None and public['minimum_delivery'] is None
                assert not public['can_summarize'] and not public['can_prepare_plan']
                assert state['first_reply'] is None and state['primary_publication'] is None and state['tasks'] == {}
                assert set(notebook['items']) == {'scope'} and notebook['work'] == {}
                record, = records
                assert record['owner_work_id'] == identities['owner'] and record['steps'][0]['receipt']['value'] == progress
                prepare, = rows
                assert prepare['event']['op'] == 'prepare'
                from app.research_lab import specialist_rounds
                with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                    notebook_rows = specialist_rounds.history(db, dispatch.ws._subject(state['notebook']))
                original_seed = deepcopy(notebook_rows[0])
                assert original_seed['event']['version'] == seal(prepare['event'])
                release_ask.set()
                assert await asyncio.to_thread(final_seen.wait, 25), Counter(calls)
                public = (await request('GET')).json()
                state, notebook, records, rows = snapshot(version)
                assert public['phase'] == state['phase'] == 'preparing' and state['first_reply'] is None
                assert public['initial_answer'] is None and public['minimum_delivery'] is None
                assert not public['can_summarize'] and not public['can_prepare_plan']
                helper, = state['tasks'].values()
                assert helper['kind'] == 'assistance' and helper['state'] == 'returned'
                assert helper['task_id'] == identities['helper'] and state['primary_publication'] is None
                helper_work = deepcopy(notebook['work'][helper['work_id']])
                sent = dispatch._sent(rows, helper['task_id'])
                assert set(sent['task']['context']) == {'scope'} and 'delivery' not in notebook['items']
                assert all(row['event']['op'] != 'primary_publication' for row in rows)
                release_final.set()
                deadline, observed = monotonic() + 50, None
                while monotonic() < deadline:
                    state, notebook, records, rows = snapshot(version)
                    job, = worker.jobs(root, project)
                    marker = (state['head'], job.state, job.stage, tuple(item['head'] for item in records))
                    if marker != observed:
                        observed, deadline = marker, monotonic() + 50
                    if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                        break
                    await asyncio.sleep(.1)
                assert job.state == 'completed', (job.state, job.reason, Counter(calls), records)
                assert state['phase'] == 'primary_assigned'
                publications = [row for row in rows if row['event']['op'] == 'primary_publication']
                publication, = publications
                assert publication == state['primary_publication'] and publication['event']['prepare_binding'] == prepare['binding']
                record, = records
                assert record['state'] == 'completed' and len(record['steps']) == 3
                assert [step['receipt']['output_kind'] for step in record['steps']] == ['task_progress', 'ask_role', 'business_decision']
                assert all(step['status'] == 'accepted' and step['receipt']['application'] for step in record['steps'])
                assert record['steps'][-1]['receipt']['application'] == dict(kind='business_decision', binding=publication['binding'])
                assert notebook['work'][helper['work_id']] == helper_work
                primary, = [task for task in state['tasks'].values() if task['kind'] == 'primary']
                assert primary['task_id'] == identities['primary'] and primary['state'] == 'returned'
                assert set(primary['refs']) == set(inputs[-1]['materials'])
                with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                    assert dispatch.require_primary_publication(db, version) == publication
                    assert dispatch.require_primary_origin(db, version, primary['task_id']) == publication
                    assert specialist_rounds.history(db, dispatch.ws._subject(state['notebook']))[0] == original_seed
                    for step in record['steps']:
                        assert owner.require_step(db, version, step['packet'], current=False) == step['packet']
                with env.ws.connection(readonly=True) as ledger:
                    receipts = [dict(ticket=ticket, purpose=json.loads(grant)['purpose'], status=json.loads(result)['status'])
                        for ticket, result, grant in ledger.execute('SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
                assert len(receipts) == len({item['ticket'] for item in receipts}) == 6 and all(item['status'] == 'returned' for item in receipts)
                assert Counter(calls) == Counter(owner_work=3, observer=1, data=1, summary=1)
                assert len(summaries) == 1 and not project_closure.status(root, project)['closed']
                assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
                stable = list(calls)
                for _ in range(2):
                    public = (await request('GET')).json()
                    assert public['phase'] == 'primary_assigned' and public['primary_publication_binding'] == publication['binding']
                    assert public['summary']['next_step'] == 'wait_material' and not public['can_prepare_plan']
                    assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
                await asyncio.sleep(.6)
                assert calls == stable
                print('LEAD_OWNER_BOOTSTRAP_EVIDENCE ' + json.dumps(dict(project=project, version=version,
                    job=job.state, phase=state['phase'], owner_work=identities['owner'], publication=publication['binding'],
                    prepare=prepare['binding'], helper_work=helper['work_id'], primary_work=primary['work_id'],
                    receipts=receipts, real_model_calls=0, formal_compute=0), ensure_ascii=False))
            finally:
                release_ask.set()
                release_final.set()

    asyncio.run(run())
