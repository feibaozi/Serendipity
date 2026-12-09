"""A paid tool terminal must return to its author with its actual tool provenance."""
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
from app.api import research_team_tools as tools
from app.main import create_app
from app.research_lab import intraday_catalogue as catalogue, intraday_selection, project_closure
from app.research_lab import team_dispatch as dispatch, team_workspace as workspace, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome', ['normal', 'paid_before_intake', 'unknown', 'rejection_before_family'])
def test_paid_tool_terminal_refs_rejection_repairs_actual_tool_origin(env, tmp_path, monkeypatch, outcome):
    root = env.ws.root
    question = '银行与科技盘中联动：先核登记行业目录的身份与证据边界。'
    project = env.f.create(question, env.d['dataset_id'])
    monkeypatch.setattr(catalogue, 'SOURCE_ROOT', tmp_path)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    directory = tmp_path / 'cn_sw_index/index_info/full'
    directory.mkdir(parents=True)
    private_source_value = 'LOCAL_PRIVATE_COLUMN_NOT_APPROVED_4812'
    pq.write_table(pa.table(dict(index_code=['801780.SI'], index_name=['银行'], index_type=['L1'],
                                private_column=[private_source_value])), directory / 'all.parquet')
    intraday_selection.select(root, project, [('industry_directory', 'all')])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='3' * 64)
    calls, originals, repairs, actual_producers, source_refs, summary_inputs = [], [], [], [], [], []
    identities = {}
    fault_used, parked = Event(), Event()
    reads = []
    invalid_ref, marker = 'LOCAL_BAD_TOOL_FINAL_REF_7018', 'LOCAL_BAD_TOOL_FINAL_TEXT_9926'

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'lead':
            raw = dict(initial_answer='独立核对行业目录及材料留存。', minimum_delivery='提供目录身份、依据和未核限制。',
                assignments=[dict(task_ref=role, role=role, goal='核对已审目录边界。', completion_criteria='保留依据和限制。',
                                  refs=['intraday_catalogue'], depends_on=[]) for role in ('data', 'custodian')])
        elif slot in ('data', 'custodian'):
            assignment = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities[slot] = assignment['task_id']
            raw = dict(tool_request=dict(op='lookup_industry_index', query='银行')) if slot == 'data' else sample_reply('custodian', 'intraday_catalogue')
        elif slot == 'tool_data':
            result = json.loads(messages[-1]['content'])
            assert result['local_tool_receipt']['status'] == 'matched'
            assert result['source_ref'].startswith('tool:')
            source_refs.append(result['source_ref'])
            # Only the registered safe metadata summary reaches this model turn.
            assert str(root) not in json.dumps(messages) and '801780.SI' in json.dumps(result)
            assert private_source_value not in json.dumps(messages) and str(directory) not in json.dumps(messages)
            raw = sample_reply('data', 'intraday_catalogue')
            raw['limits'][0].update(refs=[invalid_ref], text=marker)
            originals.append(deepcopy(raw))
        elif slot == 'repair_data':
            repairs.append(deepcopy(body))
            wire = json.dumps(messages, ensure_ascii=False)
            assert invalid_ref not in wire and marker not in wire and str(root) not in wire
            assert source_refs[0] in wire and actual_producers[0]['ticket'] in wire
            assert body['evidence']['origin_producer'] == actual_producers[0]
            assert any('refs' in issue['path'] for issue in body['safe_errors']['issues'])
            if outcome == 'unknown':
                raise OSError('Controlled interruption of the original repair send')
            raw = sample_reply('data', source_refs[0])
        else:
            assert slot == 'summary'
            summary_inputs.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    original_confirm = transport.confirm_tool_completion

    def observe_actual_tool_completion(*args, **kwargs):
        producer = original_confirm(*args, **kwargs)
        actual_producers.append(deepcopy(producer))
        return producer

    monkeypatch.setattr(transport, 'confirm_tool_completion', observe_actual_tool_completion)
    original_repair = transport._Provider.repair_role

    def paid_before_intake(provider, role, packet, ticket):
        raw = original_repair(provider, role, packet, ticket)
        if provider.project == project and outcome == 'paid_before_intake' and not fault_used.is_set():
            fault_used.set()
            raise worker.review.RoleReceiptPending('Controlled fault after paid tool-origin repair, before local intake')
        return raw

    monkeypatch.setattr(transport._Provider, 'repair_role', paid_before_intake)
    original_mark = worker._mark

    def observe_mark(work_root, row, state, *args, **kwargs):
        result = original_mark(work_root, row, state, *args, **kwargs)
        if row['project_id'] == project and state == 'needs_reconciliation':
            parked.set()
        return result

    monkeypatch.setattr(worker, '_mark', observe_mark)
    original_known = transport._Provider.known_role_repair

    def observe_read(provider, role, packet, ticket):
        raw = original_known(provider, role, packet, ticket)
        if provider.project == project and provider.route is None:
            reads.append((ticket, raw is not None))
        return raw

    monkeypatch.setattr(transport._Provider, 'known_role_repair', observe_read)
    original_record = worker.review._record_role_rejection

    def interrupt_before_family(db, project_id, version, role, packet, raw, *, producer=None):
        if project_id == project and outcome == 'rejection_before_family' and role == 'data' and not fault_used.is_set():
            state = dispatch.status(db, version)
            failed = [row['event'] for row in dispatch._history(db, version) if row['event']['op'] == 'collect'
                      and row['event']['task_id'] == packet['task_id']]
            assert state['tasks'][packet['task_id']]['state'] == 'failed'
            assert failed[-1]['rejected_reply'] == originals[0]
            assert failed[-1]['rejected_producer'] == producer == actual_producers[0]
            key = transport.task_ticket(project_id, version, packet)
            assert rejection.replay(db, version, 'primary', key) is None
            fault_used.set()
            raise worker.review.RoleReceiptPending('Controlled fault after failed tool final committed, before family record')
        return original_record(db, project_id, version, role, packet, raw, producer=producer)

    monkeypatch.setattr(worker.review, '_record_role_rejection', interrupt_before_family)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base + suffix, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            if outcome in ('paid_before_intake', 'rejection_before_family'):
                assert await asyncio.to_thread(parked.wait, 10), calls
                assert fault_used.is_set()
            deadline = monotonic() + 12
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                terminal = ('completed', 'blocked') if outcome in ('paid_before_intake', 'rejection_before_family') else ('completed', 'waiting', 'blocked', 'needs_reconciliation')
                if job.state in terminal:
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                notebook = workspace.view(db, state['notebook'])
                events = dispatch._history(db, version)
                data = state['tasks'][identities['data']]
                independent = state['tasks'][identities['custodian']]
                original_sent = next(row['event'] for row in events if row['event']['op'] == 'dispatch'
                                     and row['event']['task_id'] == data['task_id'])
                consumed = tools.consumed_sources(db, version, data['task_id'], original_sent['request']['binding'])
                family = rejection.replay(db, version, 'primary', transport.task_ticket(project, version, original_sent['request']))
            with env.ws.connection() as db:
                receipts = [(row[0], json.loads(row[1]), json.loads(row[2])['purpose']) for row in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            original, = [item for item in receipts if item[2] == 'precompute_team:tool_data']
            assert original[1]['status'] == 'returned' and original[1]['understanding'] == originals[0]
            origin = actual_producers[0]
            assert origin['slot'] == 'tool_data' and origin['ticket'] == original[0] and origin['tool_turn'] == 0
            assert origin['source_scope'] == consumed and set(consumed) == set(source_refs)
            assert len(consumed) == 1 and all(ref in notebook['sources'] for ref in consumed)
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            independent_work = independent['work_id']
            assert calls.count('data') == calls.count('tool_data') == calls.count('custodian') == 1
            assert any(row['event'].get('rejected_reply') == originals[0] for row in events)
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            assert family is not None and len(family['claims']) == 1
            if outcome == 'unknown':
                assert job.state == 'needs_reconciliation' and family['status'] == 'claimed'
                assert data['state'] == 'failed' and 'summary' not in calls
                assert family['origin']['origin_producer'] == origin
                repair, = [item for item in receipts if item[2] == 'precompute_team:repair_data']
                assert repair[0] == family['claim_ticket'] and repair[1]['status'] == 'unknown'
                assert Counter(calls) == Counter(lead=1, data=1, tool_data=1, custodian=1, repair_data=1)
                before = list(calls)
                for _ in range(2):
                    assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
                    assert (await request('GET')).status_code == 200
                await asyncio.sleep(.8)
                assert calls == before
                assert len(receipts) == len({ticket for ticket, _, _ in receipts}) == 5
                return
            # The paid tool terminal must repair its author before this task completes.
            assert data['state'] == 'returned', (job.state, job.reason, data['state'], data.get('error'), calls,
                origin['ticket'], source_refs[0], independent_work)
            assert job.state == 'completed' and len(repairs) == 1
            assert Counter(calls) == Counter(lead=1, data=1, tool_data=1, custodian=1, repair_data=1, summary=1)
            work = notebook['work'][data['work_id']]
            assert work['source_scope'] == consumed
            assert work['raw']['origin_producer'] == origin
            repaired, = [item for item in receipts if item[2] == 'precompute_team:repair_data']
            assert work['raw']['producer']['slot'] == 'repair_data' and work['raw']['producer']['ticket'] == repaired[0]
            assert work['raw']['origin_request_binding'] == original_sent['request']['binding']
            assert work['raw']['repair_binding'] == work['raw']['request_binding'] != original_sent['request']['binding']
            panel = (await request('GET')).json()
            task_panel = next(item for item in panel['tasks'] if item['task_id'] == data['task_id'])
            assert task_panel['repair']['status'] == family['status'] == 'accepted'
            assert task_panel['repair']['attempts'] == 1
            assert task_panel['repair']['claim_binding'] == family['claim']['binding']
            if outcome == 'paid_before_intake':
                assert (family['claim_ticket'], True) in reads
            evidence, = summary_inputs
            accepted = {item['task_id']: item for item in evidence['items']}
            assert accepted[data['task_id']]['work_id'] == data['work_id']
            assert accepted[independent['task_id']]['work_id'] == independent_work
            before = list(calls)
            for _ in range(2):
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
                assert (await request('GET')).json()['summary']
            await asyncio.sleep(.7)
            assert calls == before
        assert len(receipts) == len({ticket for ticket, _, _ in receipts}) == 6
        assert all(result['status'] == 'returned' for _, result, _ in receipts)
        assert not project_closure.status(root, project)['closed']
        assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0

    asyncio.run(run())
