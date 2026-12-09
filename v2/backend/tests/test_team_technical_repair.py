"""Fixed supplier repair fact reaches the lead after its previous decision."""
import asyncio
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import chain_budget, dialogue, method_harness_transport as protocol, team_dispatch as dispatch
from app.research_lab import method_transport_recovery, team_model_authorization, team_technical_repair
from app.research_lab.planning import canonical
from test_team_lead_owner_transport import initial_owner, lead_start, env, accept
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_research_lab_dialogue_u2 import ROUTE


def test_technical_repair_authority_checks_format_against_exact_issued_request(monkeypatch):
    from contextlib import contextmanager

    project, version, chain, owner = 'project', 'a' * 64, 'chain', 'operator'
    task_id, task_binding, ticket, grant_id = 'task', 'b' * 64, 'c' * 64, 'grant'
    result = dict(status='rejected', transport_phase='provider_returned')
    event = dict(project=project, review_version=version, chain_id=chain, owner=owner, task_id=task_id,
        task_binding=task_binding, failed_ticket=ticket, failed_grant=grant_id, failed_step=3,
        job_id='job', receipt_hash=team_technical_repair.seal(result))
    row = dict(event=event)
    issued = dict(ticket=ticket, context=dict(reply_protocol=protocol.NATIVE_REPLY_PROTOCOL))
    packet = dict(binding=task_binding)
    calls = []

    monkeypatch.setattr(team_technical_repair, 'require_record', lambda *a: dict(binding='repair-binding'))
    monkeypatch.setattr(dispatch, '_history', lambda *a: [row])
    monkeypatch.setattr(dispatch, '_sent', lambda *a: dict(request=packet))
    monkeypatch.setattr(protocol, 'require_request', lambda *a: issued)
    monkeypatch.setattr(worker, '_rows', lambda *a: [dict(chain_id=chain)])
    monkeypatch.setattr(team_model_authorization, '_scope', lambda *a, **kw: (dict(owner=owner), None))
    monkeypatch.setattr(method_transport_recovery, '_record', lambda *a: dict(result=result))

    @contextmanager
    def connection(*a):
        yield object()
    monkeypatch.setattr(dialogue, 'connection', connection)
    monkeypatch.setattr(transport, '_method_format_code',
        lambda actual, frozen: calls.append((actual, frozen)) or 'invalid_json')

    assert team_technical_repair.require_authority(None, 'workspace', project, version, row) == dict(binding='repair-binding')
    assert calls == [(result, issued)]


@pytest.fixture(autouse=True)
def enable_scoped_owner_dispatch(monkeypatch):
    from app.research_lab.chain_budget import ResearchChain
    original = ResearchChain.create
    def create(self,*args,**kwargs):
        kwargs['role_design'] = True
        return original(self,*args,**kwargs)
    monkeypatch.setattr(ResearchChain,'create',create)


def grant_fixture_model_consent(s):
    objective = 'Engineering fixture for a model-only technical repair handoff.'
    evidence = canonical(dict(kind='user_goal_instruction_evidence', thread_id='technical-repair-fixture',
        objective=objective, objective_sha256=sha256(objective.encode()).hexdigest(),
        effective_grant=False, ui_approval=False, external_material=False)).encode()
    scope = chain_budget.project_status(s['root'],s['project'])['scope_hash']
    reviewed = dict(mode='continuous_same_scope', model_purpose='team_research', project=s['project'],
        review_version=s['version'], root_scope=scope, endpoint=ROUTE['endpoint'], model=ROUTE['model'],
        user_valid_until=None, formal_compute=False)
    with s['workspace'].connection() as db:
        db.execute('BEGIN IMMEDIATE')
        team_model_authorization.record_standing_consent(db,s['chain'],s['project'],s['version'],
            evidence_bytes=evidence,evidence_sha256=sha256(evidence).hexdigest(),
            reviewed_consent=reviewed,route=ROUTE)


@pytest.mark.parametrize('discover_tools',[False,True])
def test_technical_repair_http_client_leaves_lead_decides_new_sdk_work(initial_owner, monkeypatch, discover_tools):
    s = initial_owner
    grant_fixture_model_consent(s)
    original_send = transport.model_channel.send_once
    accept(s,s['packet'],dict(business_decision=dict(initial_answer='Synthetic task.',minimum_delivery='Scoped evidence.',
        assignments=[dict(task_ref='method',role='method',goal='Inspect tools.',completion_criteria='Explain limits.',
            refs=sorted(s['packet']['materials']),depends_on=[],method_delivery='candidate')])))
    original_owner = s['provider'].owner_work
    def initial_review(packet,ticket):
        s['outputs'].append(dict(business_decision=answer(packet['current_business_request']['evidence'],'stop_round')))
        return original_owner(packet,ticket)
    monkeypatch.setattr(s['provider'],'owner_work',initial_review)
    def malformed(route,messages,output,*,before_send,build_messages,native_request=False):
        if build_messages.__self__.purpose == 'precompute_team:method_harness':
            before_send()
            s['calls'].append('method_harness')
            content = '{"content":'
            if native_request:
                provider_message = dict(role='assistant',content=content,tool_calls=None)
                return dict(content=content,tool_calls=None,provider_message=provider_message,
                    finish_reason='stop',usage=None)
            return dict(content=content,finish_reason='stop',usage=None)
        return original_send(route,messages,output,before_send=before_send,build_messages=build_messages,
            native_request=native_request)
    monkeypatch.setattr(transport.model_channel,'send_once',malformed)
    monkeypatch.setattr(worker,'configured_route',lambda: ROUTE)
    monkeypatch.setattr(worker,'team_provider',lambda *args,**kwargs:s['provider'])
    job = worker.enqueue(s['root'],s['project'],s['version'],lambda **kwargs:s['provider'])
    assert worker.consume_one(s['root'],job_id=job.job_id)
    first, = worker.jobs(s['root'],s['project'])
    with closing(sqlite3.connect(s['path'])) as db:
        old_rows = dispatch._history(db,s['version'])
        sent = next(row['event'] for row in old_rows if row['event']['op'] == 'dispatch')
        issued = protocol.require_request(db,s['project'],s['version'],s['chain'],sent['request'],1)
        assignment = json.loads(sent['task']['assignment'])
    with dialogue.connection(s['root']) as db:
        original_grant = db.execute('SELECT grant_id FROM model_receipts WHERE request_key=?',(issued['ticket'],)).fetchone()[0]
        frozen_receipts = db.execute('SELECT request_key,result FROM model_receipts ORDER BY rowid').fetchall()
    monkeypatch.setattr(transport.model_channel,'send_once',original_send)
    # Use the normal guarded owner model, with fixed engineering decisions.
    owner_call = transport._Provider.owner_work.__get__(s['provider'])
    owner_inputs = []
    def lead(packet,ticket):
        business = packet['current_business_request']
        evidence = business['evidence']
        assert evidence['technical_repairs'][-1]['failed_ticket'] == issued['ticket']
        owner_inputs.append(evidence)
        if not evidence.get('owner_assignments'):
            raw = dict(assign_work=dict(reason='Platform format feedback is now available.',
                approach='Ask the method specialist to continue the original requirement.',
                decision_use='Review the resulting scoped evidence.',tasks=[dict(task_ref='resume-method',role='method',
                    goal=assignment['goal'],completion_criteria=assignment['completion_criteria'],
                    refs=sorted(packet['materials']),depends_on=[],method_delivery='candidate')]))
        else:
            raw = dict(business_decision=answer(evidence,'stop_round'))
        s['outputs'].append(raw)
        return owner_call(packet,ticket)
    monkeypatch.setattr(s['provider'],'owner_work',lead)
    actual_sdk = s['provider'].method_harness_call
    def method(*args,**kwargs):
        if discover_tools and args[1] == 0:
            s['outputs'].append(dict(content='',tool_calls=[dict(id='current_capability',name='research_method_tool',
                args=dict(request=dict(op='prototype_capabilities')))]))
        else:
            s['outputs'].append(dict(content=json.dumps(sample_reply('method','dataset')),tool_calls=[]))
        return actual_sdk(*args,**kwargs)
    monkeypatch.setattr(s['provider'],'method_harness_call',method)
    monkeypatch.setattr(api,'WORKSPACE_ROOT',s['root'])
    monkeypatch.setattr(api,'configured_route',lambda: ROUTE)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    submitted = {}
    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                body = dict(review_version=s['version'],summary_receipt=first.decision['summary_receipt'],
                        task_id=sent['task_id'],failed_step=1,failed_grant=original_grant,
                        repair_version='fixed-sdk-envelope-feedback-v2',verification_hash='a'*64)
                endpoint = f"/api/v2/research-lab/projects/{s['project']}/team-review/technical-repairs"
                denied = await client.post(endpoint,json=dict(body,failed_step=0))
                assert denied.status_code == 409,denied.text
                response = await client.post(endpoint,json=body)
                assert response.status_code == 201,response.text
                submitted.update(response.json())
            deadline = monotonic()+60
            while monotonic() < deadline:
                current, = worker.jobs(s['root'],s['project'])
                if current.state == 'completed' and (current.decision or {}).get('summary_receipt') != first.decision['summary_receipt']:
                    break
                if current.state in ('blocked','needs_reconciliation'):
                    pytest.fail(str(current.model_dump()))
                await asyncio.sleep(.05)
            assert current.state == 'completed' and len(owner_inputs) == 2,current.model_dump()
    asyncio.run(run())
    with closing(sqlite3.connect(s['path'])) as db:
        rows = dispatch._history(db,s['version'])
        assert rows[:len(old_rows)] == old_rows
        tasks = dispatch.status(db,s['version'])['tasks']
        assert tasks[sent['task_id']]['state'] == 'failed'
        assert any(task['state'] == 'returned' for task in tasks.values())
    with dialogue.connection(s['root']) as db:
        assert db.execute('SELECT request_key,result FROM model_receipts ORDER BY rowid').fetchall()[:len(frozen_receipts)] == frozen_receipts
    assert submitted['authorized_to_execute'] is False
