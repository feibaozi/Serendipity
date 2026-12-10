import asyncio
import json
from datetime import date, timedelta
from types import SimpleNamespace

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab.admission import ASSOCIATION
from app.research_lab.execution import execute as execute_fixture
from app.research_lab.understanding_v2 import method_contract
from test_research_lab_data_registration import commit, e, snapshot, spec
from test_research_lab_dialogue_u2 import ROUTE
from test_research_role_transport import chain
from test_team_dispatch_summary import answer


def test_role_designed_question_reaches_reviewed_run_on_the_same_project(e, monkeypatch):
    from app.api.research_result_transport import consume_one
    from app.research_lab import execution, project_closure
    from app.research_lab.chain_budget import TEAM_OBSERVATION_LIMITS

    days = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(95)]
    snapshot(e.path, [dict(stock_code='000001', trade_date=day, volume=500. if i % 7 == 0 else 100.,
                           close=10. + i / 10, adj_factor=1.) for i, day in enumerate(days)])
    dataset = commit(e, spec(calendar=days))['dataset_id']
    question = 'For the registered sample, compare the retrospective means of event and control days.'
    calls, starts = [], []
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', e.ws.root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)

    contract = method_contract(ASSOCIATION)
    design = dict(evidence_refs=['dataset'], steps=['Compare the admitted event and control cohorts.'],
                  output='Retrospective mean difference in percentage points.', stop='Stop if comparisons are unavailable.',
                  execution=dict(method_id=ASSOCIATION, symbols='registered_source', signal=contract['supported_signal'],
                                 outcome=contract['supported_outcome'], decision_time=contract['decision_time']))

    def fixed_model(route, payload, output, *, before_send, build_messages):
        assert output is None
        before_send()
        purpose = build_messages.__self__.purpose
        calls.append(purpose)
        _, slot = purpose.split(':')
        messages = build_messages(payload)
        body = json.loads(messages[1]['content'])
        assert str(e.ws.root) not in str(messages) and 'snapshot.parquet' not in str(messages)
        if purpose.startswith('published_result_review_v1:'):
            assert question not in str(messages)
            if slot == 'summary':
                result = {key: list(values) for key, values in body['choices'].items()}
            else:
                result = dict(status='ok', opinion='Synthetic fixed review.',
                              refs=['source','coverage'] if slot=='data' else ['statistics','limitations'])
        elif slot == 'lead':
            assert body['question']==question and json.loads(body['materials']['dataset'])['role_design'] is True
            result = dict(delivery_ref='_question', assignments=[dict(role=r,refs=['dataset'],
                checks=['source_scope' if r=='data' else 'method_fit'], depends_on=['data'] if r=='method' else [])
                for r in ('data', 'method')])
        elif slot == 'data':
            result = dict(observed='Registered source has structural admission.',refs=['dataset'],limits=[])
        elif slot == 'method':
            assert 'research_design' in messages[0]['content'] and '"000001"' not in str(messages)
            result = dict(disposition='design',method_id=None,pilot=None,reason='Registered comparison.',
                decision_use='Compare cohort means.',research_design=design,
                delivery_change=dict(type='unchanged',affects=[],proposal='Keep.',reason='Same scope.'))
        else:
            assert slot=='summary' and body['evidence']['question']==question
            result = answer(body['evidence'],'prepare_plan')
            for item in result['items']:
                item['plan_readiness']='ready'
        return dict(content=json.dumps(result),finish_reason='stop',usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', fixed_model)

    def run_synthetic(*args, **kwargs):
        starts.append(True)
        return execute_fixture(*args, **kwargs)

    monkeypatch.setattr(execution, 'execute', run_synthetic)
    local = httpx.ASGITransport(app=create_app(), client=('127.0.0.1',12000))
    async def request(method, path, body=None):
        async with httpx.AsyncClient(transport=local,base_url='http://127.0.0.1') as client:
            return await client.request(method,'/api/v2/research-lab'+path,json=body)

    created = asyncio.run(request('POST','/projects',dict(original_text=question,dataset_id=dataset)))
    created.raise_for_status()
    project = created.json()['project_id']

    def get(path):
        response = asyncio.run(request('GET',f'/projects/{project}/'+path))
        response.raise_for_status()
        return response.json()

    def post(path, body):
        return asyncio.run(request('POST',f'/projects/{project}/'+path,body))

    scope = get('chain')['scope_hash']
    chain_response = post('chain',dict(scope_hash=scope,confirm_limits=True,ttl_seconds=600,
                          limits=dict(TEAM_OBSERVATION_LIMITS,compute_attempts=1)))
    chain_response.raise_for_status()
    binding = dict(chain_id=chain_response.json()['chain']['chain_id'],round_number=1)
    assert get('team-review/association-selection')['selection_hash'] is None
    version = get('team-review')['review_version']
    queued = dict(review_version=version,allow_role_projection=True)
    assert post('team-review/jobs',queued).status_code==202
    assert worker.consume_one(e.ws.root)
    job, = get('team-review/jobs')
    view = get('plan')
    plan = view['plan']
    assert job['state']=='completed' and view['current'] and view['approval'] is None, job
    assert plan['project_id']==project and plan['plan_hash']==job['plan']['plan_hash']
    assert plan['understanding_provenance']['design']==design
    assert post('start',dict(approval_id='0'*32,confirm_start=True,**binding)).status_code==409
    approved = post('plan-confirmations',dict(expected_epoch=0,plan_hash=plan['plan_hash'],confirm=True))
    approved.raise_for_status()
    assert starts==[] and get('runs')['items']==[]
    approval = approved.json()['approval_id']
    launch = dict(approval_id=approval,confirm_start=True,**binding,
                  result_review=dict(confirm_projection=True,max_calls=None,max_tokens=None,max_cost_micros=None))
    started = post('start',launch)
    assert started.status_code==200 and started.json()['status']=='succeeded', started.text
    assert starts==[True] and consume_one(e.ws.root) and not consume_one(e.ws.root)
    result = get(f'runs/{approval}/result')
    review = get(f'runs/{approval}/team-result-review')
    assert review['state']=='reviewed' and review['summary']
    assert review['plan_hash']==result['provenance']['plan_hash']==plan['plan_hash']
    assert review['attempt_id']==result['provenance']['attempt_id']
    assert not project_closure.status(e.ws.root,project)['closed']
    assert post('start',launch).json()==started.json() and starts==[True]
    assert post('team-review/jobs',queued).json()==job and not worker.consume_one(e.ws.root)
    assert calls==[f'precompute_team:{r}' for r in ('lead','data','method','summary')]+[
        f'published_result_review_v1:{r}' for r in ('data','method','summary')]


def test_confirmed_selection_to_current_same_project_plan(e, monkeypatch):
    project = e.f.create("Compare the retrospective event and control means.", commit(e)["dataset_id"])
    chain(e, project, model_calls=4)
    monkeypatch.setattr(api, "WORKSPACE_ROOT", e.ws.root)
    monkeypatch.setattr(api, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    # No lifespan: the test consumes exactly the durable job created by ASGI.
    local = httpx.ASGITransport(app=create_app(), client=("127.0.0.1",12000))
    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=local,base_url="http://127.0.0.1") as client:
            return await client.request(method,path,**kwargs)
    c = SimpleNamespace(get=lambda path:asyncio.run(request("GET",path)),
                        post=lambda path,**kw:asyncio.run(request("POST",path,**kw)))
    base = f"/api/v2/research-lab/projects/{project}"
    panel = base+"/team-review"
    selection = panel+"/association-selection"
    before = c.get(panel).json()["review_version"]
    state = c.get(selection).json()
    assert state["available"] and state["selection_hash"] is None
    fields = state["fields"]
    body = {"fields":fields}
    draft = c.post(selection+"/draft", json=body).json()
    assert draft["selection"] == fields and c.get(panel).json()["review_version"] == before
    with e.ws.connection(readonly=True) as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='association_selections'").fetchone()
    command = dict(body, expected_draft=draft["draft_hash"], confirm_selection=True)
    assert c.post(selection+"/confirm",json=dict(command,confirm_selection=1)).status_code == 422
    assert c.post(selection+"/confirm",json=dict(command,expected_draft="0"*64)).status_code == 409
    assert c.post(selection+"/confirm",json=command,headers={"origin":"https://other.invalid"}).status_code == 403
    ok = c.post(selection+"/confirm",json=command)
    assert ok.status_code == 200, ok.text
    human = ok.json()
    assert c.post(selection+"/confirm",json=command).json() == human
    assert c.get(selection).json()["selection_hash"] == human["selection_hash"]
    version = c.get(panel).json()["review_version"]
    assert version != before and c.get(base+"/plan").json()["plan"] is None
    calls = []
    def wire(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        payload = json.loads(messages[1]["content"])
        assert human["selection_hash"] not in str(messages) and draft["draft_hash"] not in str(messages)
        assert "confirmed_by" not in str(messages) and '"000001"' not in str(messages)
        calls.append(slot)
        if slot == "lead":
            directory = json.loads(payload["materials"]["dataset"])
            assert set(payload["materials"]) == {"dataset"}
            assert directory["confirmed_association"] == dict(method_id=ASSOCIATION,unit="stock_trading_day",
                population="registered_symbols",minimum_delivery=fields["minimum_delivery"],authorized_to_execute=False)
            raw = dict(delivery_ref="_question",assignments=[dict(role=r,refs=["dataset"],
                checks=["source_scope" if r=="data" else "method_fit"],depends_on=["data"] if r=="method" else [])
                for r in ("data","method")])
        elif slot == "data":
            raw = dict(observed="Structural admission only.",refs=["dataset"],limits=[])
        elif slot == "method":
            raw = dict(disposition="design",method_id=ASSOCIATION,reason="Registered comparison.",decision_use="Compare cohort means.",
                       pilot=dict(unit="Stock day",uncertainty="Pair coverage",stop="No pairs"),
                       delivery_change=dict(type="unchanged",affects=[],proposal="Keep.",reason="Same scope."))
        else:
            assert slot == "summary"
            assert "plan_readiness" in messages[0]["content"]
            assert "尚未执行时" in messages[0]["content"]
            raw = answer(payload["evidence"],"prepare_plan")
        return dict(content=json.dumps(raw),finish_reason="stop",usage=dict(prompt_tokens=10,completion_tokens=15))
    monkeypatch.setattr(transport.model_channel,"send_once",wire)
    job_body = dict(review_version=version,allow_role_projection=True)
    assert c.post(panel+"/jobs",json=dict(job_body,review_version=before)).status_code == 409
    assert c.post(panel+"/jobs",json=job_body).status_code == 202
    assert worker.consume_one(e.ws.root)
    job, = c.get(panel+"/jobs").json()
    assert job["state"] == "completed" and job["decision"]["action"] == "prepare_plan", job
    view = c.get(panel).json()
    assert view["can_prepare_plan"] and view["summary_receipt"] == job["plan"]["summary_receipt"]
    current = c.get(base+"/plan").json()
    plan = current["plan"]
    assert current["current"] and current["approval"] is None and plan["project_id"] == project
    assert plan["plan_hash"] == job["plan"]["plan_hash"] and plan["method_binding"] == ASSOCIATION
    assert plan["understanding_provenance"]["selection_hash"] == human["selection_hash"]
    assert plan["status"] == "ready_for_confirmation" and not plan["approved"] and not plan["execution_started"]
    replay = dict(review_version=version,summary_receipt=view["summary_receipt"])
    assert c.post(panel+"/plan",json=replay).json() == plan
    assert c.post(panel+"/jobs",json=job_body).json() == job and not worker.consume_one(e.ws.root)
    assert calls == ["lead","data","method","summary"]
    with e.ws.connection(readonly=True) as db:
        for table,n in (("projects",1),("flow_proposals",1),("flow_v2_plans",1),("flow_v2_approvals",0),("flow_v2_starts",0)):
            assert db.execute("SELECT count(*) FROM "+table).fetchone()[0] == n
