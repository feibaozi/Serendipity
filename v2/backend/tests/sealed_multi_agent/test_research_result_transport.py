"""HTTP start and committed success handoff, with fixed worker and transport only."""
import json
import asyncio
import os
import multiprocessing
from pathlib import Path

import pytest

from app.research_lab import model_channel
from app.api.research_result_transport import consume_one
from app.research_lab.chain_budget import ResearchChain
from test_research_lab_dialogue_u2 import env
from test_research_lab_u3_plan import local, preview
from test_research_lab_u3_start import start
import test_result_review_handoff as fixtures
from test_result_review_handoff import fixed


CONSENT = dict(confirm_projection=True, max_calls=3, max_tokens=1281024, max_cost_micros=9639936)


def _abrupt_process(root,project,approval,sha,claimed):
    import getpass
    from fastapi import FastAPI
    import httpx
    from app.api import research_lab as api, research_team_local_reviewer
    from app.main import create_app
    from app.research_lab import execution, result_review_handoff
    from test_research_lab_dialogue_u2 import ROUTE
    getpass.getuser=lambda:"fixture-owner"
    api.WORKSPACE_ROOT=root
    api.configured_route=lambda:ROUTE
    research_team_local_reviewer.configured_reviewer=lambda:None
    model_channel.send_once=lambda *a,**kw:os._exit(79)
    if claimed:
        result_review_handoff.deliver_claimed=lambda *args:os._exit(72)
        async def consume():
            app=create_app()
            async with app.router.lifespan_context(app):
                await asyncio.sleep(12)
        asyncio.run(consume())
        return
    def compute(*args,on_prepared,**kw):
        binding=dict(attempt_id=fixtures.ATTEMPT,fingerprint="1"*64,
                     inputs={"resolved.json":"2"*64,"snapshot.parquet":sha})
        on_prepared(binding)
        return dict(status="succeeded",**binding)
    execution.execute=compute
    async def post():
        app=FastAPI()
        app.include_router(api.router)
        transport=httpx.ASGITransport(app=app,client=("127.0.0.1",9001))
        async with httpx.AsyncClient(transport=transport,base_url="http://127.0.0.1") as client:
            res=await client.post(f"/research-lab/projects/{project}/start",
                                  json=dict(approval_id=approval,confirm_start=True,result_review=CONSENT))
            assert res.status_code==200 and res.json()["status"]=="succeeded",res.text
    asyncio.run(post())
    os._exit(71)


@pytest.mark.parametrize("die_claimed",[False,True])
def test_hard_exit_and_mounted_consumer(fixed,monkeypatch,die_claimed):
    from app.api import research_team_local_reviewer
    from app.main import create_app
    e,p,a,_=fixed
    root=e.ws.root
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    calls=transport(e,monkeypatch)
    monkeypatch.setattr(research_team_local_reviewer,"configured_reviewer",lambda:None)
    def crash(claimed):
        proc=multiprocessing.get_context("spawn").Process(target=_abrupt_process,
            args=(root,p,a,e.f._source(e.d["dataset_id"]).sha256,claimed))
        proc.start()
        try:
            proc.join(35)
            assert proc.exitcode==(72 if claimed else 71)
        finally:
            if proc.is_alive():
                proc.terminate()
                proc.join()
            proc.close()
    def state():
        with e.ws.connection(readonly=True) as db:
            return db.execute("SELECT state FROM result_review_handoffs").fetchone()[0]
    crash(False)
    for _ in range(2):
        assert e.client.get(f"/projects/{p}/runs/{a}/team-result-review").json()["state"]=="pending"
    assert state()=="pending" and not calls
    if die_claimed:
        crash(True)
        assert state()=="claimed"
    async def restart():
        app=create_app()
        async with app.router.lifespan_context(app):
            for _ in range(100):
                await asyncio.sleep(.1)
                if state()=="returned" or die_claimed:
                    break
    asyncio.run(restart())
    assert state()==("claimed" if die_claimed else "returned")
    assert len(calls)==(0 if die_claimed else 3)
    assert not consume_one(root)


@pytest.mark.parametrize("changed",["expired","route","contract","no_upgrade","missing_release"])
def test_pending_release_cannot_be_enlarged(fixed,monkeypatch,changed):
    from app.api import research_lab as api, research_result_transport as result
    from types import SimpleNamespace
    e,p,a,_=fixed
    calls=transport(e,monkeypatch)
    assert start(e,p,a,**({} if changed in ("no_upgrade","missing_release") else {"result_review":CONSENT})).is_success
    assert start(e,p,a,result_review=dict(CONSENT,allow_ref_correction=True,max_calls=7)).is_success
    if changed=="expired":
        now=result.time.time()+601
        monkeypatch.setattr(result,"time",SimpleNamespace(time=lambda:now,monotonic=result.time.monotonic))
    elif changed=="route":
        monkeypatch.setattr(api,"configured_route",lambda:dict(e.f.access.route,max_output=64))
    elif changed=="contract":
        # Simulate a clean restart with a different installed projection and message builder.
        monkeypatch.setattr(result,"_contract_ref",lambda:"f"*64)
        monkeypatch.setattr(result,"_LOADED_CONTRACT","f"*64)
    elif changed=="missing_release":
        with e.ws.connection() as db:
            db.execute("UPDATE result_review_handoffs SET state='pending' WHERE approval_id=?",(a,))
    assert consume_one(e.ws.root)==(changed!="no_upgrade")
    assert not consume_one(e.ws.root) and calls==[]
    view=e.client.get(f"/projects/{p}/runs/{a}/team-result-review").json()
    reason=("未配置角色运输，未派工。" if changed in ("no_upgrade","missing_release")
            else "原复核许可已过期或不再匹配，未派工。")
    assert (view["state"],view["reason"])==("unavailable",reason)


@pytest.mark.parametrize("roles,outcome",[(("data",),"accept"),(("method",),"accept"),(("data","method"),"accept"),
                                          (("data",),"changed"),(("method",),"bad"),(("data",),"retain")])
def test_background_correction_once(fixed,monkeypatch,roles,outcome):
    from app.research_lab import result_team_review as core
    e,p,a,worker=fixed
    calls=[]
    def send(route,packet,output,*,before_send,build_messages):
        before_send()
        calls.append(packet)
        if "choices" in packet:
            reply={k:(["review"] if k=="next_step" else list(v)) for k,v in packet["choices"].items()}
        elif "invalid_positions" in packet:
            role=packet["original"]["opinion"]
            refs=["source","coverage"] if role=="data" else ["statistics","limitations"]
            reply=dict(packet["original"],refs=refs if outcome!="bad" else ["still wrong"])
            if outcome=="changed":reply["opinion"]="different"
        elif "former_issue" in packet:
            assert len(packet["evidence"])==1
            reply={"decision":"retain" if outcome=="retain" else "accept"}
        else:
            role="data" if len(calls)==1 else "method"
            refs=["source","coverage"] if role=="data" else ["statistics","limitations"]
            reply=dict(status="ok",opinion=role,refs=["invalid ref"] if role in roles else refs,unresolved=[])
        return dict(content=json.dumps(reply),finish_reason="stop",usage=dict(prompt_tokens=2,completion_tokens=3))
    monkeypatch.setattr(model_channel,"send_once",send)
    consent=dict(CONSENT,allow_ref_correction=True,max_calls=7,max_tokens=2989056,max_cost_micros=22493184)
    for _ in range(2):
        assert start(e,p,a,result_review=consent).status_code==200
    assert not calls and consume_one(e.ws.root) and not consume_one(e.ws.root)
    assert worker==["execute"] and len(calls)==3+len(roles)*(1 if outcome in ("bad","changed") else 2)
    with e.ws.connection(readonly=True) as db:
        view=core.status(db,e.ws.root,p,a)
        assert view["summary"]
        for role in roles:
            history=core._history(db,["result_ref_correction",p,a,role])
            assert len(history)==2 and history[-1]["event"]["disposition"]=={
                "bad":"invalid","changed":"needs_lead_review"}.get(outcome,"accepted_refs_only")
            assert next(r["status"] for r in view["roles"] if r["role"]==role)==("ok" if outcome=="accept" else "rejected")


def transport(e, monkeypatch, *, fail=False, unmetered=False):
    calls = []
    def send(route, packet, output, *, before_send, build_messages):
        before_send()
        # In particular the role and lead callbacks must not hold the handoff writer.
        with e.ws.connection() as db:
            db.execute("PRAGMA busy_timeout=0")
            db.execute("BEGIN IMMEDIATE")
        wire = build_messages(packet)
        data = json.loads(wire[1]["content"])
        calls.append(data)
        if fail:
            raise TimeoutError()
        if "choices" in data:
            reply = {k:list(v) for k,v in data["choices"].items()}
        else:
            refs = ["source","coverage"] if len(calls)==1 else ["statistics","limitations"]
            reply = dict(status="ok", opinion="Fixed reading.", refs=refs)
        return dict(content=json.dumps(reply), finish_reason="stop",
                    usage=None if unmetered else dict(prompt_tokens=2,completion_tokens=3))
    monkeypatch.setattr(model_channel, "send_once", send)
    return calls


@pytest.mark.parametrize("mode", ["authorized","no_grant","no_budget","failed_run","transport_failed","one_call"])
def test_start_gates_fixed_result_projection(fixed, monkeypatch, mode):
    e, project, approval, worker = fixed
    calls = transport(e, monkeypatch, fail=mode=="transport_failed")
    assert e.f._source(e.d["dataset_id"]).external_allowed is False
    opts = {} if mode=="no_grant" else {"result_review":dict(CONSENT)}
    if mode=="failed_run":
        e.terminal = "failed"
    elif mode=="no_budget":
        opts["result_review"]["max_cost_micros"] = 1
    elif mode=="one_call":
        opts["result_review"]["max_calls"] = 1
    for _ in range(2):
        response = start(e, project, approval, **opts)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == e.terminal
    assert worker == ["execute"]
    assert not calls
    assert consume_one(e.ws.root)==(mode not in ("failed_run","no_grant"))
    assert not consume_one(e.ws.root)
    assert len(calls) == {"authorized":3,"one_call":1,"transport_failed":1}.get(mode,0)
    for projection in calls:
        wire = json.dumps(projection)
        assert all(k not in wire for k in ("original_text","snapshot.parquet","provenance","execution_code_ref"))
        assert e.f.read(project)["original_text"] not in wire
    if mode=="authorized":
        assert calls[1]["findings"]==[dict(value=1.0,unit="percentage_point",interval=None)]
        assert "未形成 95% 探索区间" in calls[2]["choices"]["answered"]["effect"]
        assert calls[2]["required"]["answered"]==["effect"]
    with e.ws.connection(readonly=True) as db:
        rows = db.execute("SELECT document,revoked FROM model_grants WHERE json_extract(document,'$.purpose') "
                          "LIKE 'published_result_review_v1:%'").fetchall()
        assert len(rows) == len(calls) and all(r["revoked"] for r in rows)
        assert all(json.loads(r["document"])["max_calls"] == 1 for r in rows)
    assert e.f._source(e.d["dataset_id"]).external_allowed is False


@pytest.mark.parametrize("change", [dict(confirm_projection=1),dict(max_calls=4),dict(max_tokens=0),
                                     dict(max_cost_micros=9639937),dict(raw_source_allowed=True)])
def test_invalid_projection_consent_does_not_start(fixed, change):
    e,p,a,worker = fixed
    resp = start(e,p,a,result_review=dict(CONSENT, **change))
    assert resp.status_code == 422 and not worker


@pytest.fixture
def chained(monkeypatch, request):
    def approve(e):
        _, project, proposal = local(e)
        e.chain = ResearchChain(e.ws).create(project, dict(model_calls=3, tokens=1281024, cost_micros=9639936,
            compute_attempts=1, rounds=1), confirmed_by=e.f.owner, ttl_seconds=600, mode="live")
        plan = preview(e,project,proposal)
        r = e.client.post(f"/projects/{project}/plan-confirmations", json=dict(expected_epoch=0,
                          plan_hash=plan["plan_hash"], confirm=True))
        assert r.status_code == 200, r.text
        return project,r.json()["approval_id"]
    monkeypatch.setattr(fixtures, "approved", approve)
    return request.getfixturevalue("fixed")


def test_observation_chain_from_review_through_result_readback(monkeypatch, request):
    from app.research_lab.chain_budget import TEAM_OBSERVATION_LIMITS

    def approve(e):
        _, project, proposal = local(e)
        path=f'/projects/{project}/chain'
        scope=e.client.get(path).json()['scope_hash']
        response=e.client.post(path,json=dict(scope_hash=scope,confirm_limits=True,ttl_seconds=600,
            limits=dict(TEAM_OBSERVATION_LIMITS,compute_attempts=1)))
        assert response.status_code==200,response.text
        e.chain=response.json()['chain']['chain_id']
        plan=preview(e,project,proposal)
        response=e.client.post(f'/projects/{project}/plan-confirmations',json=dict(expected_epoch=0,
            plan_hash=plan['plan_hash'],confirm=True))
        assert response.status_code==200,response.text
        return project,response.json()['approval_id']

    monkeypatch.setattr(fixtures,'approved',approve)
    e,p,a,worker=request.getfixturevalue('fixed')
    calls=transport(e,monkeypatch,unmetered=True)
    consent=dict(CONSENT,max_calls=None,max_tokens=None,max_cost_micros=None)
    assert worker==[] and calls==[]
    assert e.client.post(f'/projects/{p}/start',json=dict(approval_id=a,confirm_start=1,
        chain_id=e.chain,round_number=1,result_review=consent)).status_code==422
    assert start(e,p,a,chain_id=e.chain,round_number=1,result_review=CONSENT).status_code==409
    assert worker==[]
    response=start(e,p,a,chain_id=e.chain,round_number=1,result_review=consent)
    assert response.status_code==200,response.text
    assert worker==['execute'] and calls==[]
    assert consume_one(e.ws.root) and not consume_one(e.ws.root)
    assert len(calls)==3
    view=e.client.get(f'/projects/{p}/runs/{a}/team-result-review')
    assert view.status_code==200 and view.json()['summary']
    assert ResearchChain(e.ws).read(e.chain)['usage']['unknown'] is True
    with e.ws.connection(readonly=True) as db:
        rows=db.execute("SELECT document FROM model_grants WHERE json_extract(document,'$.purpose') LIKE 'published_result_review_v1:%'")
        assert all(json.loads(row[0])['output_tokens'] is None for row in rows)


def test_one_charge_per_review_on_original_chain(chained, monkeypatch):
    e,p,a,_ = chained
    calls = transport(e,monkeypatch)
    response = start(e,p,a,chain_id=e.chain,round_number=1,result_review=CONSENT)
    assert response.status_code == 200, response.text
    assert not calls and consume_one(e.ws.root)
    assert len(calls) == 3
    usage = ResearchChain(e.ws).read(e.chain)["usage"]
    assert usage["model_calls"] == 3 and usage["compute_attempts"] == 1 and usage["tokens"] == 15


@pytest.mark.parametrize("policy", [None,False,True])
def test_unmetered_valid_reply_keeps_unknown_and_reservation(fixed, monkeypatch, policy):
    from app.api.research_result_transport import ProjectionConsent, ResultTransport
    from app.research_lab import dialogue, result_team_review
    e,p,a,_ = fixed
    e.f.start(p,a)
    with e.ws.connection() as db:
        request = result_team_review.trigger(db,e.ws.root,p,a)["packets"]["data"]
    chain = None
    if policy is not None:
        # Only model-only chains can opt in; never loosen the calculation chain.
        chain = ResearchChain(e.ws).create(p, dict(model_calls=3,tokens=1281024,cost_micros=9639936,
            compute_attempts=0,rounds=1), confirmed_by=e.f.owner,ttl_seconds=600,mode="live",
            allow_unmetered_receipt=policy)
    flow = dialogue.open_flow(e.ws.root,e.f.access.route)
    provider = ResultTransport(flow,p,a,ProjectionConsent(**CONSENT),chain,1 if chain else None)
    raw = dict(status="ok",opinion="Checked.",refs=["source","coverage"])
    def send(*args,before_send,**kwargs):
        before_send()
        return dict(content=json.dumps(raw),finish_reason="stop",usage=None)
    monkeypatch.setattr(model_channel,"send_once",send)
    assert provider.role("data",request) == raw
    with e.ws.connection(readonly=True) as db:
        token,cost,record = db.execute("SELECT token_charge,cost_charge,result FROM model_receipts "
                                       "ORDER BY rowid DESC LIMIT 1").fetchone()
    receipt=json.loads(record)
    assert receipt["status"]=="returned" and receipt["usage"] is None and receipt["cost_micros"] is None
    assert token == receipt["reserved_tokens"] > 0 and cost == receipt["reserved_cost_micros"] > 0
    if chain:
        state = ResearchChain(e.ws).read(chain)
        assert state["usage"]["unknown"] and state["state"] == "active"


def test_description_method_wire_requires_inclusive_quartile_reading(fixed, monkeypatch):
    from app.api.research_result_transport import ProjectionConsent, ResultTransport
    from app.research_lab import dialogue, result_team_review
    from app.research_lab.admission import DESCRIPTION
    from app.research_lab.planning import seal
    e,p,a,_ = fixed
    e.f.start(p,a)
    with e.ws.connection() as db:
        packet = result_team_review.trigger(db,e.ws.root,p,a)["packets"]["method"]
    provider = ResultTransport(dialogue.open_flow(e.ws.root,e.f.access.route),p,a,ProjectionConsent(**CONSENT),None,None)
    facts = packet["evidence"]["facts"]
    facts["source"]["method"] = DESCRIPTION
    facts.update(coverage=[],statistics=[dict(stock_code="X",q25=.8,q75=1.3,mean=99,median=77)])
    packet["binding"] = seal({k:v for k,v in packet.items() if k!="binding"})
    monkeypatch.setattr(provider,"_send",lambda slot,projection,instruction,schema: (projection,instruction))
    projection,prompt = provider.role("method",packet)
    assert set(projection)=={"limitations","source","coverage","statistics"}
    assert projection["statistics"]==[dict(stock_code="X",q25=.8,q75=1.3)]
    assert set(projection["source"])=={"symbols"}
    summary,_=provider.summary(dict(choices={"answered":{"reading":"private","statistics.0":"interval"},
        "unresolved":{},"limitations":{}},required={"unresolved":[],"limitations":[]}))
    assert summary["choices"]["answered"]=={"statistics.0":"interval"}
    assert all(s in prompt for s in ("逐股","Q25 ≤ 1 ≤ Q75","两端均包含","无有效样本或缺分位数不判定"))

